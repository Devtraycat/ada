//! Resilient localhost TCP JSON client (127.0.0.1:47291) with frame coalescing,
//! SFX event merging, and 2.8s stale-pose watchdog auto-reconnect.

use std::io::{ErrorKind, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use crate::protocol::{AdaPose, AdaSfxEvent, TelemetryPacket};

struct SharedBridgeState {
    latest_pose: Option<AdaPose>,
    pending_sfx: Vec<AdaSfxEvent>,
    outbound_telemetry: Option<Vec<u8>>,
    connected: bool,
}

pub struct BridgeClient {
    shared: Arc<Mutex<SharedBridgeState>>,
    stop: Arc<AtomicBool>,
}

impl BridgeClient {
    pub fn start(host: &str, port: u16) -> Self {
        let shared = Arc::new(Mutex::new(SharedBridgeState {
            latest_pose: None,
            pending_sfx: Vec::new(),
            outbound_telemetry: None,
            connected: false,
        }));
        let stop = Arc::new(AtomicBool::new(false));

        let addr_str = format!("{host}:{port}");
        let shared_bg = Arc::clone(&shared);
        let stop_bg = Arc::clone(&stop);

        thread::Builder::new()
            .name("ada-bridge".into())
            .spawn(move || {
                Self::worker_loop(&addr_str, shared_bg, stop_bg);
            })
            .ok();

        Self { shared, stop }
    }

    pub fn is_connected(&self) -> bool {
        self.shared.lock().map(|g| g.connected).unwrap_or(false)
    }

    pub fn send(&self, packet: &TelemetryPacket) {
        if let Ok(mut raw) = serde_json::to_vec(packet) {
            raw.push(b'\n');
            if let Ok(mut g) = self.shared.lock() {
                g.outbound_telemetry = Some(raw);
            }
        }
    }

    /// Take the latest coalesced pose (if any new pose arrived since last poll) + all merged SFX events.
    pub fn take_latest(&self) -> (Option<AdaPose>, Vec<AdaSfxEvent>) {
        if let Ok(mut g) = self.shared.lock() {
            let pose = g.latest_pose.take();
            let sfx = std::mem::take(&mut g.pending_sfx);
            (pose, sfx)
        } else {
            (None, Vec::new())
        }
    }

    fn worker_loop(addr_str: &str, shared: Arc<Mutex<SharedBridgeState>>, stop: Arc<AtomicBool>) {
        let addr: SocketAddr = addr_str
            .parse()
            .unwrap_or_else(|_| SocketAddr::from(([127, 0, 0, 1], 47291)));

        let mut read_buf: Vec<u8> = Vec::with_capacity(65_536);
        let mut tmp = [0u8; 32_768];

        while !stop.load(Ordering::Relaxed) {
            let stream = match TcpStream::connect_timeout(&addr, Duration::from_millis(600)) {
                Ok(s) => s,
                Err(_) => {
                    if let Ok(mut g) = shared.lock() {
                        g.connected = false;
                    }
                    thread::sleep(Duration::from_millis(750));
                    continue;
                }
            };

            let _ = stream.set_nodelay(true);
            let _ = stream.set_read_timeout(Some(Duration::from_millis(25)));
            let _ = stream.set_write_timeout(Some(Duration::from_millis(120)));

            let mut stream = stream;
            read_buf.clear();
            let mut last_pose_at = Instant::now();

            if let Ok(mut g) = shared.lock() {
                g.connected = true;
            }

            while !stop.load(Ordering::Relaxed) {
                // 1. Flush latest outbound telemetry if queued
                let pending_out = shared
                    .lock()
                    .ok()
                    .and_then(|mut g| g.outbound_telemetry.take());
                if let Some(bytes) = pending_out {
                    if stream.write_all(&bytes).is_err() {
                        break;
                    }
                }

                // 2. Read inbound pose stream
                match stream.read(&mut tmp) {
                    Ok(0) => break, // server closed
                    Ok(n) => {
                        read_buf.extend_from_slice(&tmp[..n]);
                        if read_buf.len() > 524_288 {
                            let drop_n = read_buf.len() - 65_536;
                            read_buf.drain(..drop_n);
                        }
                        let mut latest_pose: Option<AdaPose> = None;
                        let mut merged_sfx: Vec<AdaSfxEvent> = Vec::new();
                        let mut start = 0usize;
                        for i in 0..read_buf.len() {
                            if read_buf[i] == b'\n' {
                                let line = &read_buf[start..i];
                                start = i + 1;
                                if line.is_empty() {
                                    continue;
                                }
                                if let Ok(pose) = serde_json::from_slice::<AdaPose>(line) {
                                    if let Some(ref sfx) = pose.sfx {
                                        merged_sfx.extend(sfx.iter().cloned());
                                    }
                                    latest_pose = Some(pose);
                                }
                            }
                        }
                        if start > 0 {
                            read_buf.drain(..start);
                        }
                        if let Some(pose) = latest_pose {
                            last_pose_at = Instant::now();
                            if let Ok(mut g) = shared.lock() {
                                g.latest_pose = Some(pose);
                                if !merged_sfx.is_empty() {
                                    g.pending_sfx.extend(merged_sfx);
                                    if g.pending_sfx.len() > 16 {
                                        let excess = g.pending_sfx.len() - 16;
                                        g.pending_sfx.drain(..excess);
                                    }
                                }
                            }
                        }
                    }
                    Err(e)
                        if e.kind() == ErrorKind::WouldBlock
                            || e.kind() == ErrorKind::TimedOut =>
                    {
                        // Stale-pose watchdog (2.8s), matching macOS BridgeClient.swift
                        if last_pose_at.elapsed() > Duration::from_millis(2800) {
                            break;
                        }
                    }
                    Err(_) => break,
                }
            }

            if let Ok(mut g) = shared.lock() {
                g.connected = false;
            }
            thread::sleep(Duration::from_millis(500));
        }
    }
}

impl Drop for BridgeClient {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
    }
}
