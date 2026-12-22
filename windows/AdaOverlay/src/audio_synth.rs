//! Pure-Rust Procedural Fox-Kitten Audio Synthesizer (44.1 kHz Mono Float32 PCM).
//! Exact 1-to-1 port of all 11 organic vocalizations & foley effects from `AdaSoundEngine.swift`.

use std::f64::consts::PI;

pub const SAMPLE_RATE: u32 = 44_100;
const SR: f64 = 44_100.0;

/// Fast deterministic-structure xorshift64* PRNG for organic noise & pitch jitter.
pub struct FastRng {
    state: u64,
}

impl FastRng {
    pub fn new(seed: u64) -> Self {
        Self {
            state: if seed == 0 { 0x9E37_79B9_7F4A_7C15 } else { seed },
        }
    }

    #[inline]
    pub fn next_u64(&mut self) -> u64 {
        let mut x = self.state;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.state = x;
        x.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    #[inline]
    pub fn next_f64(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64) * (1.0 / ((1u64 << 53) as f64))
    }

    #[inline]
    pub fn range(&mut self, lo: f64, hi: f64) -> f64 {
        lo + (hi - lo) * self.next_f64()
    }
}

pub fn synthesize_sfx(name: &str, intensity: f32, rng: &mut FastRng) -> Option<Vec<f32>> {
    let amp = intensity.clamp(0.08, 1.0);
    let pitch_jitter = rng.range(0.94, 1.06);

    match name {
        "hurt_yelp" => Some(make_fox_hurt_yelp(amp * 0.72, pitch_jitter, rng)),
        "chirp_play" => Some(make_fox_chirp_play(amp * 0.56, pitch_jitter)),
        "alert_trill" => Some(make_alert_trill(amp * 0.52, pitch_jitter)),
        "scruff_eep" => Some(make_scruff_eep(amp * 0.58, pitch_jitter)),
        "yawn" => Some(make_fox_yawn(amp * 0.45, pitch_jitter, rng)),
        "purr" => Some(make_kitten_purr(amp * 0.40, rng)),
        "sniff" => Some(make_sniff(amp * 0.36, rng)),
        "paw_step" => Some(make_paw_step(amp * 0.24, rng.range(0.88, 1.15), rng)),
        "land_thump" => Some(make_land_thump(amp * 0.52, rng)),
        "wall_kick" => Some(make_wall_kick(amp * 0.48, pitch_jitter, rng)),
        "shake" => Some(make_shake_fluff(amp * 0.36, rng)),
        _ => None,
    }
}

fn make_fox_hurt_yelp(amp: f32, pitch_mul: f64, rng: &mut FastRng) -> Vec<f32> {
    let dur = 0.175;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut phase1 = 0.0;
    let mut phase2 = 0.0;
    let mut lp = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let u = t / dur;
        let env = (t / 0.007).min(1.0) * (1.0 - u).max(0.0).powf(1.55);
        let f0 = (1520.0 * 0.46f64.powf(u.powf(0.78)) + 32.0 * (2.0 * PI * 38.0 * t).sin()) * pitch_mul;
        phase1 += 2.0 * PI * f0 / SR;
        phase2 += 2.0 * PI * (f0 * 2.0) / SR;
        let voice = 0.62 * phase1.sin() + 0.28 * phase2.sin() + 0.14 * (phase1 * 3.0).sin();
        let noise = rng.range(-1.0, 1.0) * 0.12 * (-u * 6.0).exp();
        let raw = (voice + noise) * env;
        lp += 0.42 * (raw - lp);
        *sample = (lp as f32) * amp;
    }
    out
}

fn make_fox_chirp_play(amp: f32, pitch_mul: f64) -> Vec<f32> {
    let dur = 0.145;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut phase = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let u = t / dur;
        let env = (PI * u.powf(0.75)).sin() * (-u * 1.2).exp();
        let f0 = (820.0 + 720.0 * (PI * (u * 1.15).min(1.0)).sin()) * pitch_mul;
        phase += 2.0 * PI * f0 / SR;
        let sig = (0.72 * phase.sin() + 0.22 * (phase * 2.0).sin() + 0.08 * (phase * 3.0).sin()) * env;
        *sample = (sig as f32) * amp;
    }
    out
}

fn make_alert_trill(amp: f32, pitch_mul: f64) -> Vec<f32> {
    let dur = 0.18;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut phase = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let u = t / dur;
        let env = (t / 0.014).min(1.0) * (1.0 - u).max(0.0).powf(0.9);
        let trill = 0.72 + 0.28 * (2.0 * PI * 29.0 * t).sin();
        let f0 = (560.0 + 620.0 * u.powf(1.15)) * pitch_mul;
        phase += 2.0 * PI * f0 / SR;
        let sig = (0.76 * phase.sin() + 0.20 * (phase * 2.0).sin()) * env * trill;
        *sample = (sig as f32) * amp;
    }
    out
}

fn make_scruff_eep(amp: f32, pitch_mul: f64) -> Vec<f32> {
    let dur = 0.115;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut phase = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let u = t / dur;
        let env = (t / 0.008).min(1.0) * (1.0 - u).max(0.0).powf(1.4);
        let f0 = (880.0 + 680.0 * u.powf(0.7)) * pitch_mul;
        phase += 2.0 * PI * f0 / SR;
        let sig = (0.70 * phase.sin() + 0.24 * (phase * 2.0).sin() + 0.08 * (phase * 3.0).sin()) * env;
        *sample = (sig as f32) * amp;
    }
    out
}

fn make_fox_yawn(amp: f32, pitch_mul: f64, rng: &mut FastRng) -> Vec<f32> {
    let dur = 0.44;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut phase = 0.0;
    let mut lp = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let u = t / dur;
        let env = (PI * u).sin() * (1.0 - u * 0.45).max(0.0).powf(1.1);
        let f0 = (1040.0 * (1.0 - 0.52 * u)) * pitch_mul;
        phase += 2.0 * PI * f0 / SR;
        let breath = rng.range(-1.0, 1.0) * 0.16;
        let raw = (0.65 * phase.sin() + 0.18 * (phase * 2.0).sin() + breath) * env;
        lp += 0.22 * (raw - lp);
        *sample = (lp as f32) * amp;
    }
    out
}

fn make_kitten_purr(amp: f32, rng: &mut FastRng) -> Vec<f32> {
    let dur = 0.72;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut lp = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let u = t / dur;
        let env = (PI * u).sin();
        let pulse = 0.45 + 0.55 * (2.0 * PI * 26.0 * t).sin().max(0.0);
        let base = 0.55 * (2.0 * PI * 92.0 * t).sin()
            + 0.30 * (2.0 * PI * 184.0 * t).sin()
            + 0.25 * rng.range(-1.0, 1.0);
        let raw = base * pulse * env;
        lp += 0.09 * (raw - lp);
        *sample = (lp as f32) * amp;
    }
    out
}

fn make_sniff(amp: f32, rng: &mut FastRng) -> Vec<f32> {
    let dur = 0.18;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut prev = 0.0;
    let mut lp = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let p1 = if t < 0.055 { (PI * (t / 0.055)).sin() } else { 0.0 };
        let p2 = if t > 0.095 && t < 0.155 {
            (PI * ((t - 0.095) / 0.060)).sin()
        } else {
            0.0
        };
        let env = p1 + 0.85 * p2;
        let w = rng.range(-1.0, 1.0);
        let hp = w - prev * 0.82;
        prev = w;
        lp += 0.38 * (hp - lp);
        *sample = ((lp * env) as f32) * amp;
    }
    out
}

fn make_paw_step(amp: f32, pitch_mul: f64, rng: &mut FastRng) -> Vec<f32> {
    let dur = 0.036;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut phase = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let u = t / dur;
        let env = (t / 0.003).min(1.0) * (-u * 6.5).exp();
        let f0 = (195.0 - 120.0 * u) * pitch_mul;
        phase += 2.0 * PI * f0 / SR;
        let tap = 0.78 * phase.sin() + 0.22 * rng.range(-1.0, 1.0) * (-u * 12.0).exp();
        *sample = ((tap * env) as f32) * amp;
    }
    out
}

fn make_land_thump(amp: f32, rng: &mut FastRng) -> Vec<f32> {
    let dur = 0.095;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut phase = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let u = t / dur;
        let env = (t / 0.005).min(1.0) * (-u * 5.2).exp();
        let f0 = 155.0 - 105.0 * u.powf(0.7);
        phase += 2.0 * PI * f0 / SR;
        let sig = (0.85 * phase.sin() + 0.15 * rng.range(-1.0, 1.0) * (-u * 9.0).exp()) * env;
        *sample = (sig as f32) * amp;
    }
    out
}

fn make_wall_kick(amp: f32, pitch_mul: f64, rng: &mut FastRng) -> Vec<f32> {
    let dur = 0.095;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut phase = 0.0;
    let mut prev = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let u = t / dur;
        let env = (t / 0.004).min(1.0) * (-u * 4.8).exp();
        let f0 = (260.0 + 380.0 * u) * pitch_mul;
        phase += 2.0 * PI * f0 / SR;
        let w = rng.range(-1.0, 1.0);
        let scratch = (w - prev * 0.85) * (-u * 10.0).exp() * 0.45;
        prev = w;
        *sample = (((0.58 * phase.sin() + scratch) * env) as f32) * amp;
    }
    out
}

fn make_shake_fluff(amp: f32, rng: &mut FastRng) -> Vec<f32> {
    let dur = 0.36;
    let n = ((dur * SR) as usize).max(64);
    let mut out = vec![0.0f32; n];
    let mut lp = 0.0;
    for (i, sample) in out.iter_mut().enumerate() {
        let t = (i as f64) / SR;
        let u = t / dur;
        let env = (PI * u).sin() * (0.45 + 0.55 * (2.0 * PI * 14.0 * t).sin().abs());
        let raw = rng.range(-1.0, 1.0) * env;
        lp += 0.20 * (raw - lp);
        *sample = (lp as f32) * amp;
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_all_11_sfx_valid_pcm() {
        let mut rng = FastRng::new(42);
        let names = [
            "hurt_yelp",
            "chirp_play",
            "alert_trill",
            "scruff_eep",
            "yawn",
            "purr",
            "sniff",
            "paw_step",
            "land_thump",
            "wall_kick",
            "shake",
        ];
        for name in names {
            let pcm = synthesize_sfx(name, 0.8, &mut rng).expect("sfx should synthesize");
            assert!(pcm.len() >= 1000, "{name} too short");
            assert!(pcm.iter().all(|s| s.is_finite()), "{name} had non-finite sample");
            let peak = pcm.iter().fold(0.0f32, |m, &s| m.max(s.abs()));
            assert!(peak > 0.01 && peak <= 1.2, "{name} unexpected peak {peak}");
        }
    }
}
