//! Native Windows low-latency polyphonic procedural Fox-Kitten Sound Engine (`winmm waveOut`).
//! Streams 44.1 kHz 16-bit mono PCM through a triple-buffered mixer thread supporting up to 8
//! simultaneous voices, zero external audio files, instant mute toggle, and automatic device recovery.

#[cfg(windows)]
mod platform {
    use std::mem::size_of;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::{Arc, Mutex};
    use std::thread;
    use std::time::{Duration, SystemTime, UNIX_EPOCH};

    use windows::Win32::Media::Audio::{
        waveOutClose, waveOutOpen, waveOutPrepareHeader, waveOutReset, waveOutUnprepareHeader,
        waveOutWrite, CALLBACK_NULL, HWAVEOUT, WAVEFORMATEX, WAVEHDR, WAVE_FORMAT_PCM,
        WAVE_MAPPER, WHDR_DONE,
    };

    use crate::audio_synth::{synthesize_sfx, FastRng, SAMPLE_RATE};

    const CHUNK_SAMPLES: usize = 512; // ~11.6 ms latency
    const NUM_BUFFERS: usize = 3;
    const MAX_VOICES: usize = 8;

    struct ActiveVoice {
        samples: Vec<f32>,
        cursor: usize,
    }

    pub struct AdaSoundEngine {
        voices: Arc<Mutex<Vec<ActiveVoice>>>,
        muted: Arc<AtomicBool>,
        stop: Arc<AtomicBool>,
        rng: Mutex<FastRng>,
    }

    impl AdaSoundEngine {
        pub fn new() -> Self {
            let seed = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map(|d| d.as_nanos() as u64)
                .unwrap_or(0xADA0_F041);
            let voices = Arc::new(Mutex::new(Vec::<ActiveVoice>::with_capacity(MAX_VOICES)));
            let muted = Arc::new(AtomicBool::new(false));
            let stop = Arc::new(AtomicBool::new(false));

            let v_bg = Arc::clone(&voices);
            let m_bg = Arc::clone(&muted);
            let s_bg = Arc::clone(&stop);

            thread::Builder::new()
                .name("ada-audio".into())
                .spawn(move || Self::mixer_loop(v_bg, m_bg, s_bg))
                .ok();

            Self {
                voices,
                muted,
                stop,
                rng: Mutex::new(FastRng::new(seed)),
            }
        }

        pub fn is_muted(&self) -> bool {
            self.muted.load(Ordering::Relaxed)
        }

        pub fn toggle_mute(&self) -> bool {
            let next = !self.is_muted();
            self.muted.store(next, Ordering::Relaxed);
            next
        }

        pub fn play(&self, name: &str, intensity: f32) {
            if self.is_muted() {
                return;
            }
            let pcm = {
                let Ok(mut rng) = self.rng.lock() else {
                    return;
                };
                synthesize_sfx(name, intensity, &mut rng)
            };
            let Some(samples) = pcm else {
                return;
            };
            if let Ok(mut voices) = self.voices.lock() {
                if voices.len() >= MAX_VOICES {
                    voices.remove(0);
                }
                voices.push(ActiveVoice { samples, cursor: 0 });
            }
        }

        fn mixer_loop(
            voices: Arc<Mutex<Vec<ActiveVoice>>>,
            muted: Arc<AtomicBool>,
            stop: Arc<AtomicBool>,
        ) {
            let fmt = WAVEFORMATEX {
                wFormatTag: WAVE_FORMAT_PCM as u16,
                nChannels: 1,
                nSamplesPerSec: SAMPLE_RATE,
                nAvgBytesPerSec: SAMPLE_RATE * 2,
                nBlockAlign: 2,
                wBitsPerSample: 16,
                cbSize: 0,
            };

            let master_volume: f32 = 0.52;

            while !stop.load(Ordering::Relaxed) {
                let mut hwo = HWAVEOUT::default();
                let open_res = unsafe {
                    waveOutOpen(
                        Some(&mut hwo),
                        WAVE_MAPPER,
                        &fmt,
                        None,
                        None,
                        CALLBACK_NULL,
                    )
                };
                if open_res != 0 {
                    thread::sleep(Duration::from_millis(1500));
                    continue;
                }

                let mut pcm_bufs: Vec<Vec<i16>> = (0..NUM_BUFFERS)
                    .map(|_| vec![0i16; CHUNK_SAMPLES])
                    .collect();
                let mut headers: Vec<WAVEHDR> = (0..NUM_BUFFERS)
                    .map(|i| WAVEHDR {
                        lpData: windows_core::PSTR(pcm_bufs[i].as_mut_ptr() as *mut u8),
                        dwBufferLength: (CHUNK_SAMPLES * size_of::<i16>()) as u32,
                        dwFlags: 0,
                        ..Default::default()
                    })
                    .collect();

                for hdr in &mut headers {
                    unsafe {
                        let _ = waveOutPrepareHeader(hwo, hdr, size_of::<WAVEHDR>() as u32);
                        hdr.dwFlags |= WHDR_DONE;
                    }
                }

                let mut device_ok = true;
                let mut mix_buf = [0.0f32; CHUNK_SAMPLES];

                while !stop.load(Ordering::Relaxed) && device_ok {
                    let mut wrote_any = false;

                    for i in 0..NUM_BUFFERS {
                        if (headers[i].dwFlags & WHDR_DONE) != 0 {
                            let is_muted = muted.load(Ordering::Relaxed);
                            let mut has_audio = false;

                            if !is_muted {
                                mix_buf.fill(0.0);
                                if let Ok(mut vlist) = voices.lock() {
                                    for v in vlist.iter_mut() {
                                        let rem = v.samples.len().saturating_sub(v.cursor);
                                        let take = rem.min(CHUNK_SAMPLES);
                                        if take > 0 {
                                            has_audio = true;
                                            for k in 0..take {
                                                mix_buf[k] += v.samples[v.cursor + k];
                                            }
                                            v.cursor += take;
                                        }
                                    }
                                    vlist.retain(|v| v.cursor < v.samples.len());
                                }
                            } else if let Ok(mut vlist) = voices.lock() {
                                vlist.clear();
                            }

                            if has_audio {
                                for (dst, &src) in pcm_bufs[i].iter_mut().zip(mix_buf.iter()) {
                                    let clamped = (src * master_volume).clamp(-0.98, 0.98);
                                    *dst = (clamped * 32767.0) as i16;
                                }
                            } else {
                                pcm_bufs[i].fill(0);
                            }

                            headers[i].dwFlags &= !WHDR_DONE;
                            let wr = unsafe {
                                waveOutWrite(hwo, &mut headers[i], size_of::<WAVEHDR>() as u32)
                            };
                            if wr != 0 {
                                device_ok = false;
                                break;
                            }
                            wrote_any = true;
                        }
                    }

                    if !wrote_any {
                        thread::sleep(Duration::from_millis(4));
                    }
                }

                unsafe {
                    let _ = waveOutReset(hwo);
                    for hdr in &mut headers {
                        let _ = waveOutUnprepareHeader(hwo, hdr, size_of::<WAVEHDR>() as u32);
                    }
                    let _ = waveOutClose(hwo);
                }
                if !stop.load(Ordering::Relaxed) {
                    thread::sleep(Duration::from_millis(500));
                }
            }
        }
    }

    impl Drop for AdaSoundEngine {
        fn drop(&mut self) {
            self.stop.store(true, Ordering::Relaxed);
        }
    }
}

#[cfg(windows)]
pub use platform::AdaSoundEngine;
