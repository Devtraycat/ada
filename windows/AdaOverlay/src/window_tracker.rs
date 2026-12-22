//! Hybrid Windows UI-to-Level Engine (100% feature parity with macOS `WindowTracker.swift`):
//! 1. Windows Taskbar ("dock") via `Shell_TrayWnd` + `MONITORINFO.rcWork`
//! 2. `EnumWindows` (Z-order) + `DwmGetWindowAttribute(DWMWA_CLOAKED & DWMWA_EXTENDED_FRAME_BOUNDS)`:
//!    exact shadow-free window bounds, smoothed drag velocity `(vx, vz)`, Z-order occlusion, and `win_edge` walls!
//! 3. Async Windows UI Automation (`IUIAutomation`, ~4 Hz on background STA thread):
//!    semantic input boxes (`ax_input`) and toolbars/tabs (`ax_bar`) inside the foreground window!
//! 4. Async Visual UI Levelizer (~2.5 Hz on background thread via GDI `BitBlt` + `WDA_EXCLUDEFROMCAPTURE`):
//!    real visible UI cards, chat bubbles, panels, and vertical parkour walls with zero text-line false positives!

#[cfg(windows)]
mod platform {
    use std::collections::{HashMap, HashSet};
    use std::mem::size_of;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::{Arc, Mutex};
    use std::thread;
    use std::time::{Duration, Instant};

    use windows::Win32::Foundation::{HWND, LPARAM, RECT};
    use windows::Win32::Graphics::Dwm::{
        DwmGetWindowAttribute, DWMWA_CLOAKED, DWMWA_EXTENDED_FRAME_BOUNDS,
    };
    use windows::Win32::Graphics::Gdi::{
        BitBlt, CreateCompatibleBitmap, CreateCompatibleDC, DeleteDC, DeleteObject, GetDC,
        GetDIBits, GetMonitorInfoW, MonitorFromWindow, ReleaseDC, SelectObject, SetStretchBltMode,
        StretchBlt, BITMAPINFO, BITMAPINFOHEADER, BI_RGB, COLORONCOLOR, DIB_RGB_COLORS,
        MONITORINFO, MONITOR_DEFAULTTOPRIMARY, SRCCOPY,
    };
    use windows::Win32::System::Com::{
        CoCreateInstance, CoInitializeEx, CoUninitialize, CLSCTX_INPROC_SERVER,
        COINIT_APARTMENTTHREADED,
    };
    use windows::Win32::System::Threading::GetCurrentProcessId;
    use windows::Win32::UI::Accessibility::{
        CUIAutomation, IUIAutomation, IUIAutomationElement, UIA_ButtonControlTypeId,
        UIA_ComboBoxControlTypeId, UIA_EditControlTypeId, UIA_TabControlTypeId,
        UIA_TabItemControlTypeId, UIA_ToolBarControlTypeId,
    };
    use windows::Win32::UI::WindowsAndMessaging::{
        EnumWindows, FindWindowW, GetForegroundWindow, GetWindowLongPtrW, GetWindowRect,
        GetWindowThreadProcessId, IsIconic, IsWindowVisible, GWL_EXSTYLE, WS_EX_TOOLWINDOW,
    };
    use windows_core::{w, BOOL};

    use crate::protocol::{DesktopLedgePayload, DesktopWallPayload};
    use crate::visual_levelizer::{
        deduplicate_ledges, deduplicate_walls, extract_visual_level, merge_collinear_ax_segments,
        subtract_occluded_intervals, subtract_occluded_vertical_intervals, update_ledge_tracks,
        update_wall_tracks, RawAxSegment, Rect2D, VisualLedgeTrack, VisualWallTrack,
    };

    #[derive(Debug, Clone, Copy)]
    pub struct MonitorMetrics {
        pub left: i32,
        pub top: i32,
        pub right: i32,
        pub bottom: i32,
        pub work_left: i32,
        pub work_top: i32,
        #[allow(dead_code)]
        pub work_right: i32,
        pub work_bottom: i32,
        pub dpi_scale: f64,
    }

    impl MonitorMetrics {
        pub fn phys_w(&self) -> i32 {
            (self.right - self.left).max(1)
        }
        pub fn phys_h(&self) -> i32 {
            (self.bottom - self.top).max(1)
        }
        pub fn logical_w(&self) -> f64 {
            (self.phys_w() as f64) / self.dpi_scale
        }
        pub fn logical_h(&self) -> f64 {
            (self.phys_h() as f64) / self.dpi_scale
        }
        /// Convert physical Windows screen point (top-left origin) -> logical bottom-left Y-up coordinates!
        #[inline]
        pub fn phys_to_logical(&self, px: i32, py: i32) -> (f64, f64) {
            let lx = ((px - self.left) as f64) / self.dpi_scale;
            let ly = ((self.bottom - py) as f64) / self.dpi_scale;
            (lx, ly)
        }
    }

    pub struct DesktopLevelSnapshot {
        pub ledges: Vec<DesktopLedgePayload>,
        pub walls: Vec<DesktopWallPayload>,
        pub visual_scanner_active: bool,
        #[allow(dead_code)]
        pub uia_active: bool,
    }

    struct PrevWinState {
        x: f64,
        y: f64,
        vx: f64,
        vz: f64,
        timestamp: Instant,
    }

    #[derive(Clone)]
    struct WinInfo {
        id: i64,
        hwnd_raw: isize,
        rect: Rect2D, // logical bottom-left screen-relative
        vx: f64,
        vz: f64,
    }

    struct SharedAsyncCache {
        // UI Automation semantic cache
        ax_ledges: Vec<DesktopLedgePayload>,
        ax_win_id: i64,
        ax_win_origin: (f64, f64), // (min_x, max_y)
        uia_working: bool,

        // Visual levelizer cache
        visual_ledges: Vec<DesktopLedgePayload>,
        visual_walls: Vec<DesktopWallPayload>,
        visual_working: bool,

        // Live target request for background threads
        front_hwnd: isize,
        front_win_id: i64,
        front_win_rect: Rect2D,
        metrics: MonitorMetrics,
        max_top_y: f64,
    }

    pub struct WindowTracker {
        own_pid: u32,
        prev_by_win: HashMap<i64, PrevWinState>,
        shared: Arc<Mutex<SharedAsyncCache>>,
        visual_enabled: Arc<AtomicBool>,
        uia_enabled: Arc<AtomicBool>,
        stop: Arc<AtomicBool>,
    }

    impl WindowTracker {
        pub fn new(initial_metrics: MonitorMetrics) -> Self {
            let own_pid = unsafe { GetCurrentProcessId() };
            let shared = Arc::new(Mutex::new(SharedAsyncCache {
                ax_ledges: Vec::new(),
                ax_win_id: -1,
                ax_win_origin: (0.0, 0.0),
                uia_working: false,
                visual_ledges: Vec::new(),
                visual_walls: Vec::new(),
                visual_working: false,
                front_hwnd: 0,
                front_win_id: -1,
                front_win_rect: Rect2D {
                    min_x: 0.0,
                    min_y: 0.0,
                    max_x: 0.0,
                    max_y: 0.0,
                },
                metrics: initial_metrics,
                max_top_y: initial_metrics.logical_h() - 44.0,
            }));

            let visual_enabled = Arc::new(AtomicBool::new(true));
            let uia_enabled = Arc::new(AtomicBool::new(true));
            let stop = Arc::new(AtomicBool::new(false));

            // Background Visual UI Levelizer thread (~2.5 Hz)
            {
                let sh = Arc::clone(&shared);
                let en = Arc::clone(&visual_enabled);
                let st = Arc::clone(&stop);
                thread::Builder::new()
                    .name("ada-visual-scan".into())
                    .spawn(move || Self::visual_worker(sh, en, st))
                    .ok();
            }

            // Background UI Automation STA thread (~4 Hz)
            {
                let sh = Arc::clone(&shared);
                let en = Arc::clone(&uia_enabled);
                let st = Arc::clone(&stop);
                thread::Builder::new()
                    .name("ada-uia-scan".into())
                    .spawn(move || Self::uia_worker(sh, en, st))
                    .ok();
            }

            Self {
                own_pid,
                prev_by_win: HashMap::new(),
                shared,
                visual_enabled,
                uia_enabled,
                stop,
            }
        }

        pub fn is_visual_enabled(&self) -> bool {
            self.visual_enabled.load(Ordering::Relaxed)
        }

        pub fn toggle_visual(&self) -> bool {
            let next = !self.is_visual_enabled();
            self.visual_enabled.store(next, Ordering::Relaxed);
            if !next {
                if let Ok(mut g) = self.shared.lock() {
                    g.visual_ledges.clear();
                    g.visual_walls.clear();
                    g.visual_working = false;
                }
            }
            next
        }

        pub fn is_uia_enabled(&self) -> bool {
            self.uia_enabled.load(Ordering::Relaxed)
        }

        pub fn toggle_uia(&self) -> bool {
            let next = !self.is_uia_enabled();
            self.uia_enabled.store(next, Ordering::Relaxed);
            if !next {
                if let Ok(mut g) = self.shared.lock() {
                    g.ax_ledges.clear();
                    g.uia_working = false;
                }
            }
            next
        }

        /// Query monitor metrics for the primary display (or display hosting `hwnd`).
        pub fn query_monitor_metrics(hwnd: HWND, dpi_scale: f64) -> MonitorMetrics {
            let hmon = unsafe { MonitorFromWindow(hwnd, MONITOR_DEFAULTTOPRIMARY) };
            let mut mi = MONITORINFO {
                cbSize: size_of::<MONITORINFO>() as u32,
                ..Default::default()
            };
            unsafe {
                let _ = GetMonitorInfoW(hmon, &mut mi);
            }
            MonitorMetrics {
                left: mi.rcMonitor.left,
                top: mi.rcMonitor.top,
                right: mi.rcMonitor.right,
                bottom: mi.rcMonitor.bottom,
                work_left: mi.rcWork.left,
                work_top: mi.rcWork.top,
                work_right: mi.rcWork.right,
                work_bottom: mi.rcWork.bottom,
                dpi_scale: dpi_scale.max(0.5),
            }
        }

        /// Fingerprint of top visible non-cloaked app windows to detect Windows Virtual Desktop switches!
        pub fn current_desktop_fingerprint(&self) -> String {
            let mut ids = self.enumerate_top_window_ids();
            if ids.is_empty() {
                return "desktop_empty".to_string();
            }
            ids.sort_unstable();
            ids.truncate(4);
            ids.into_iter()
                .map(|id| id.to_string())
                .collect::<Vec<_>>()
                .join(",")
        }

        fn enumerate_top_window_ids(&self) -> Vec<i64> {
            struct Ctx {
                own_pid: u32,
                ids: Vec<i64>,
            }
            unsafe extern "system" fn cb(hwnd: HWND, lparam: LPARAM) -> BOOL {
                let ctx = &mut *(lparam.0 as *mut Ctx);
                if !IsWindowVisible(hwnd).as_bool() || IsIconic(hwnd).as_bool() {
                    return BOOL(1);
                }
                let mut pid = 0u32;
                GetWindowThreadProcessId(hwnd, Some(&mut pid));
                if pid == 0 || pid == ctx.own_pid {
                    return BOOL(1);
                }
                let ex = GetWindowLongPtrW(hwnd, GWL_EXSTYLE) as u32;
                if (ex & WS_EX_TOOLWINDOW.0) != 0 {
                    return BOOL(1);
                }
                if is_window_cloaked(hwnd) {
                    return BOOL(1);
                }
                let mut rc = RECT::default();
                if get_visible_window_rect(hwnd, &mut rc) {
                    if (rc.right - rc.left) >= 120 && (rc.bottom - rc.top) >= 80 {
                        ctx.ids.push(hwnd.0 as isize as i64);
                    }
                }
                BOOL(1)
            }
            let mut ctx = Ctx {
                own_pid: self.own_pid,
                ids: Vec::new(),
            };
            unsafe {
                let _ = EnumWindows(Some(cb), LPARAM(&mut ctx as *mut Ctx as isize));
            }
            ctx.ids
        }

        pub fn snapshot(&mut self, metrics: MonitorMetrics) -> DesktopLevelSnapshot {
            let now = Instant::now();
            let screen_w = metrics.logical_w();
            let screen_h = metrics.logical_h();
            let (_, work_top_y) = metrics.phys_to_logical(metrics.work_left, metrics.work_top);
            let max_walkable_top_y = (work_top_y - 38.0).max(screen_h * 0.5);

            let taskbar_hwnd = unsafe { FindWindowW(w!("Shell_TrayWnd"), None) }.ok();

            // Enumerate all visible, non-cloaked app windows in strict Z-order (top to bottom)
            struct EnumCtx {
                own_pid: u32,
                taskbar_raw: isize,
                raw_wins: Vec<(i64, isize, RECT)>,
            }
            unsafe extern "system" fn enum_proc(hwnd: HWND, lparam: LPARAM) -> BOOL {
                let ctx = &mut *(lparam.0 as *mut EnumCtx);
                if hwnd.0 as isize == ctx.taskbar_raw {
                    return BOOL(1);
                }
                if !IsWindowVisible(hwnd).as_bool() || IsIconic(hwnd).as_bool() {
                    return BOOL(1);
                }
                let mut pid = 0u32;
                GetWindowThreadProcessId(hwnd, Some(&mut pid));
                if pid == 0 || pid == ctx.own_pid {
                    return BOOL(1);
                }
                let ex = GetWindowLongPtrW(hwnd, GWL_EXSTYLE) as u32;
                if (ex & WS_EX_TOOLWINDOW.0) != 0 {
                    return BOOL(1);
                }
                if is_window_cloaked(hwnd) {
                    return BOOL(1);
                }
                let mut rc = RECT::default();
                if get_visible_window_rect(hwnd, &mut rc) {
                    if (rc.right - rc.left) >= 90 && (rc.bottom - rc.top) >= 60 {
                        ctx.raw_wins.push((hwnd.0 as isize as i64, hwnd.0 as isize, rc));
                    }
                }
                BOOL(1)
            }

            let mut enum_ctx = EnumCtx {
                own_pid: self.own_pid,
                taskbar_raw: taskbar_hwnd.map(|h| h.0 as isize).unwrap_or(0),
                raw_wins: Vec::with_capacity(32),
            };
            unsafe {
                let _ = EnumWindows(Some(enum_proc), LPARAM(&mut enum_ctx as *mut EnumCtx as isize));
            }

            let screen_local = Rect2D {
                min_x: 0.0,
                min_y: 0.0,
                max_x: screen_w,
                max_y: screen_h,
            };

            let mut app_windows: Vec<WinInfo> = Vec::new();
            let mut seen_ids: HashSet<i64> = HashSet::new();

            for (win_id, hwnd_raw, rc) in enum_ctx.raw_wins {
                let (min_x, max_y) = metrics.phys_to_logical(rc.left, rc.top);
                let (max_x, min_y) = metrics.phys_to_logical(rc.right, rc.bottom);
                let rect = Rect2D {
                    min_x,
                    min_y,
                    max_x,
                    max_y,
                };
                if rect.width() < 90.0 || rect.height() < 60.0 || !rect.intersects(&screen_local) {
                    continue;
                }
                // Skip full-screen desktop shell wallpaper window (Progman / WorkerW) covering 100% monitor
                if rect.width() >= screen_w - 2.0
                    && rect.height() >= screen_h - 2.0
                    && (rect.min_x.abs() < 2.0 && rect.min_y.abs() < 2.0)
                {
                    // Only ignore if it is behind other windows or looks like desktop wallpaper;
                    // maximized apps usually end at work_bottom (above taskbar).
                    if metrics.work_bottom < metrics.bottom && rc.bottom >= metrics.bottom - 2 {
                        continue;
                    }
                }

                let mut vx = 0.0;
                let mut vz = 0.0;
                if let Some(prev) = self.prev_by_win.get(&win_id) {
                    let dt = now.duration_since(prev.timestamp).as_secs_f64().max(0.008);
                    let raw_vx = (min_x - prev.x) / dt;
                    let raw_vz = (max_y - prev.y) / dt;
                    vx = 0.45 * prev.vx + 0.55 * raw_vx;
                    vz = 0.45 * prev.vz + 0.55 * raw_vz;
                    if vx.abs() < 4.0 {
                        vx = 0.0;
                    }
                    if vz.abs() < 4.0 {
                        vz = 0.0;
                    }
                }
                self.prev_by_win.insert(
                    win_id,
                    PrevWinState {
                        x: min_x,
                        y: max_y,
                        vx,
                        vz,
                        timestamp: now,
                    },
                );
                seen_ids.insert(win_id);
                app_windows.push(WinInfo {
                    id: win_id,
                    hwnd_raw,
                    rect,
                    vx,
                    vz,
                });
            }
            self.prev_by_win.retain(|k, _| seen_ids.contains(k));

            // Publish current monitor & frontmost window to background scanners, read latest cached results
            let (ax_ledges_raw, ax_win_id, ax_win_origin, visual_ledges_raw, visual_walls_raw, vis_active, uia_active) =
                if let Ok(mut g) = self.shared.lock() {
                    g.metrics = metrics;
                    g.max_top_y = max_walkable_top_y;
                    if let Some(fw) = app_windows.first() {
                        g.front_hwnd = fw.hwnd_raw;
                        g.front_win_id = fw.id;
                        g.front_win_rect = fw.rect;
                    } else {
                        g.front_hwnd = 0;
                        g.front_win_id = -1;
                    }
                    (
                        g.ax_ledges.clone(),
                        g.ax_win_id,
                        g.ax_win_origin,
                        g.visual_ledges.clone(),
                        g.visual_walls.clone(),
                        g.visual_working,
                        g.uia_working,
                    )
                } else {
                    (Vec::new(), -1, (0.0, 0.0), Vec::new(), Vec::new(), false, false)
                };

            let mut final_ledges: Vec<DesktopLedgePayload> = Vec::new();
            let mut final_walls: Vec<DesktopWallPayload> = Vec::new();

            // 1. Windows Taskbar ("dock") ledge
            let mut effective_dock_y = ((metrics.bottom - metrics.work_bottom) as f64) / metrics.dpi_scale;
            if let Some(tb) = taskbar_hwnd {
                let mut trc = RECT::default();
                if unsafe { GetWindowRect(tb, &mut trc) }.is_ok() {
                    let (tx1, ty_top) = metrics.phys_to_logical(trc.left, trc.top);
                    let (tx2, _) = metrics.phys_to_logical(trc.right, trc.bottom);
                    if ty_top > 14.0 && ty_top < 140.0 && (tx2 - tx1) > 240.0 {
                        effective_dock_y = ty_top;
                        let lx = tx1.max(4.0);
                        let lw = (tx2.min(screen_w - 4.0) - lx).max(200.0);
                        final_ledges.push(DesktopLedgePayload {
                            id: -100,
                            x: lx,
                            y: ty_top,
                            w: lw,
                            vx: 0.0,
                            vz: 0.0,
                            kind: "dock".to_string(),
                        });
                    }
                }
            }
            if final_ledges.is_empty() && effective_dock_y > 14.0 {
                final_ledges.push(DesktopLedgePayload {
                    id: -100,
                    x: 8.0,
                    y: effective_dock_y,
                    w: (screen_w - 16.0).max(300.0),
                    vx: 0.0,
                    vz: 0.0,
                    kind: "dock".to_string(),
                });
            }

            // 2. Foreground & Background App Windows with exact 2D Z-order occlusion subtraction
            let mut occluders: Vec<Rect2D> = Vec::new();
            for (idx, win) in app_windows.iter().enumerate() {
                let r = win.rect;
                let x1 = (r.min_x + 8.0).max(6.0);
                let x2 = (r.max_x - 8.0).min(screen_w - 6.0);

                // 2a. Window top edge
                let top_y = r.max_y;
                if top_y <= max_walkable_top_y && top_y > effective_dock_y + 34.0 && (x2 - x1) >= 75.0 {
                    for (seg_idx, (sx1, sx2)) in
                        subtract_occluded_intervals(x1, x2, top_y, &occluders)
                            .into_iter()
                            .enumerate()
                    {
                        final_ledges.push(DesktopLedgePayload {
                            id: win.id.wrapping_mul(20).wrapping_add(seg_idx as i64),
                            x: sx1,
                            y: top_y,
                            w: sx2 - sx1,
                            vx: win.vx,
                            vz: win.vz,
                            kind: "win_top".to_string(),
                        });
                    }
                }

                // 2b. Window bottom rim (only if elevated above Taskbar)
                let bot_y = r.min_y;
                if bot_y > effective_dock_y + 46.0 && bot_y <= max_walkable_top_y && (x2 - x1) >= 75.0 {
                    for (seg_idx, (sx1, sx2)) in
                        subtract_occluded_intervals(x1, x2, bot_y, &occluders)
                            .into_iter()
                            .enumerate()
                    {
                        final_ledges.push(DesktopLedgePayload {
                            id: win.id.wrapping_mul(20).wrapping_add(10 + seg_idx as i64),
                            x: sx1,
                            y: bot_y,
                            w: sx2 - sx1,
                            vx: win.vx,
                            vz: win.vz,
                            kind: "win_bottom".to_string(),
                        });
                    }
                }

                // 2c. Visible vertical side edges -> real parkour walls!
                let wy1 = (r.min_y + 10.0).max(effective_dock_y + 12.0);
                let wy2 = (r.max_y - 10.0).min(max_walkable_top_y + 24.0);
                if (wy2 - wy1) >= 120.0 {
                    let left_x = r.min_x;
                    if left_x > 36.0 && left_x < screen_w - 36.0 {
                        for (seg_idx, (sy1, sy2)) in
                            subtract_occluded_vertical_intervals(wy1, wy2, left_x, &occluders)
                                .into_iter()
                                .enumerate()
                        {
                            final_walls.push(DesktopWallPayload {
                                id: win.id.wrapping_mul(10).wrapping_add(seg_idx as i64),
                                x: left_x,
                                y1: sy1,
                                y2: sy2,
                                kind: "win_edge".to_string(),
                            });
                        }
                    }
                    let right_x = r.max_x;
                    if right_x > 36.0 && right_x < screen_w - 36.0 {
                        for (seg_idx, (sy1, sy2)) in
                            subtract_occluded_vertical_intervals(wy1, wy2, right_x, &occluders)
                                .into_iter()
                                .enumerate()
                        {
                            final_walls.push(DesktopWallPayload {
                                id: win.id.wrapping_mul(10).wrapping_add(5 + seg_idx as i64),
                                x: right_x,
                                y1: sy1,
                                y2: sy2,
                                kind: "win_edge".to_string(),
                            });
                        }
                    }
                }

                // 2d. Semantic UIA inner platforms for frontmost window
                if idx == 0 && win.id == ax_win_id {
                    let shift_x = r.min_x - ax_win_origin.0;
                    let shift_y = r.max_y - ax_win_origin.1;
                    for ax_l in &ax_ledges_raw {
                        let ly = ax_l.y + shift_y;
                        let lx = ax_l.x + shift_x;
                        if ly > effective_dock_y + 34.0 && ly <= max_walkable_top_y {
                            let clamped_x = lx.max(r.min_x + 6.0);
                            let clamped_w = ax_l.w.min(r.max_x - clamped_x - 6.0);
                            if clamped_w >= 76.0 {
                                final_ledges.push(DesktopLedgePayload {
                                    id: ax_l.id,
                                    x: clamped_x,
                                    y: ly,
                                    w: clamped_w,
                                    vx: win.vx,
                                    vz: win.vz,
                                    kind: ax_l.kind.clone(),
                                });
                            }
                        }
                    }
                }

                occluders.push(r);
                if idx >= 6 {
                    break;
                }
            }

            // 3. Visually extracted UI shelves/cards/bubbles (attach live window velocity!)
            for vl in visual_ledges_raw {
                if vl.y <= effective_dock_y + 30.0 || vl.y > max_walkable_top_y {
                    continue;
                }
                let mid_x = vl.x + vl.w * 0.5;
                let mut vx = 0.0;
                let mut vz = 0.0;
                for win in &app_windows {
                    if win.rect.contains(mid_x, vl.y) {
                        vx = win.vx;
                        vz = win.vz;
                        break;
                    }
                }
                final_ledges.push(DesktopLedgePayload {
                    id: vl.id,
                    x: vl.x,
                    y: vl.y,
                    w: vl.w,
                    vx,
                    vz,
                    kind: vl.kind,
                });
            }

            // 4. Visually extracted vertical parkour walls
            for vw in visual_walls_raw {
                let y1 = vw.y1.max(effective_dock_y + 8.0);
                let y2 = vw.y2.min(max_walkable_top_y + 24.0);
                if (y2 - y1) >= 105.0 && vw.x > 34.0 && vw.x < screen_w - 34.0 {
                    final_walls.push(DesktopWallPayload {
                        id: vw.id,
                        x: vw.x,
                        y1,
                        y2,
                        kind: vw.kind,
                    });
                }
            }

            DesktopLevelSnapshot {
                ledges: deduplicate_ledges(final_ledges, 20),
                walls: deduplicate_walls(final_walls, 10),
                visual_scanner_active: vis_active,
                uia_active,
            }
        }

        // MARK: - Background Visual UI Levelizer (~2.5 Hz, GDI 1/4-res capture)
        fn visual_worker(
            shared: Arc<Mutex<SharedAsyncCache>>,
            enabled: Arc<AtomicBool>,
            stop: Arc<AtomicBool>,
        ) {
            let mut ledge_tracks: Vec<VisualLedgeTrack> = Vec::new();
            let mut wall_tracks: Vec<VisualWallTrack> = Vec::new();

            while !stop.load(Ordering::Relaxed) {
                if !enabled.load(Ordering::Relaxed) {
                    thread::sleep(Duration::from_millis(250));
                    continue;
                }

                if unsafe { GetForegroundWindow() }.0.is_null() {
                    thread::sleep(Duration::from_millis(500));
                    continue;
                }

                let (metrics, max_top_y) = match shared.lock() {
                    Ok(g) => (g.metrics, g.max_top_y),
                    Err(_) => break,
                };

                let screen_w = metrics.logical_w();
                let screen_h = metrics.logical_h();
                let target_w = ((screen_w / 4.0).round() as i32).max(240);
                let target_h = ((screen_h / 4.0).round() as i32).max(160);

                if let Some(bgra) = capture_monitor_quarter_bgra(metrics, target_w, target_h) {
                    let (new_l, new_w) = extract_visual_level(
                        &bgra,
                        target_w as usize,
                        target_h as usize,
                        true,
                        screen_w,
                        screen_h,
                        max_top_y,
                    );
                    let stable_l = update_ledge_tracks(&mut ledge_tracks, new_l);
                    let stable_w = update_wall_tracks(&mut wall_tracks, new_w);
                    if let Ok(mut g) = shared.lock() {
                        g.visual_ledges = stable_l;
                        g.visual_walls = stable_w;
                        g.visual_working = true;
                    }
                } else if let Ok(mut g) = shared.lock() {
                    g.visual_working = false;
                }

                thread::sleep(Duration::from_millis(650));
            }
        }

        // MARK: - Background Windows UI Automation Scanner (~4 Hz on COM STA thread)
        fn uia_worker(
            shared: Arc<Mutex<SharedAsyncCache>>,
            enabled: Arc<AtomicBool>,
            stop: Arc<AtomicBool>,
        ) {
            unsafe {
                let _ = CoInitializeEx(None, COINIT_APARTMENTTHREADED);
            }

            let uia: Option<IUIAutomation> = unsafe {
                CoCreateInstance(&CUIAutomation, None, CLSCTX_INPROC_SERVER).ok()
            };

            while !stop.load(Ordering::Relaxed) {
                if !enabled.load(Ordering::Relaxed) || uia.is_none() {
                    if let Ok(mut g) = shared.lock() {
                        g.uia_working = false;
                    }
                    thread::sleep(Duration::from_millis(300));
                    continue;
                }

                let (front_hwnd, front_win_id, front_win_rect, metrics, max_top_y) =
                    match shared.lock() {
                        Ok(g) => (
                            g.front_hwnd,
                            g.front_win_id,
                            g.front_win_rect,
                            g.metrics,
                            g.max_top_y,
                        ),
                        Err(_) => break,
                    };

                let mut found_ax: Vec<DesktopLedgePayload> = Vec::new();
                let mut ok_flag = false;

                if front_hwnd != 0
                    && front_win_rect.width() > 200.0
                    && front_win_rect.height() > 200.0
                {
                    if let Some(ref uia_inst) = uia {
                        ok_flag = true;
                        found_ax = scan_uia_window(
                            uia_inst,
                            HWND(front_hwnd as *mut core::ffi::c_void),
                            front_win_rect,
                            metrics,
                            max_top_y,
                        );
                    }
                }

                if let Ok(mut g) = shared.lock() {
                    g.ax_ledges = found_ax;
                    g.ax_win_id = front_win_id;
                    g.ax_win_origin = (front_win_rect.min_x, front_win_rect.max_y);
                    g.uia_working = ok_flag;
                }

                thread::sleep(Duration::from_millis(260));
            }

            drop(uia);
            unsafe {
                CoUninitialize();
            }
        }
    }

    impl Drop for WindowTracker {
        fn drop(&mut self) {
            self.stop.store(true, Ordering::Relaxed);
        }
    }

    unsafe fn is_window_cloaked(hwnd: HWND) -> bool {
        let mut cloaked: u32 = 0;
        let ok = DwmGetWindowAttribute(
            hwnd,
            DWMWA_CLOAKED,
            &mut cloaked as *mut u32 as *mut core::ffi::c_void,
            size_of::<u32>() as u32,
        )
        .is_ok();
        ok && cloaked != 0
    }

    unsafe fn get_visible_window_rect(hwnd: HWND, out: &mut RECT) -> bool {
        if DwmGetWindowAttribute(
            hwnd,
            DWMWA_EXTENDED_FRAME_BOUNDS,
            out as *mut RECT as *mut core::ffi::c_void,
            size_of::<RECT>() as u32,
        )
        .is_ok()
        {
            return true;
        }
        GetWindowRect(hwnd, out).is_ok()
    }

    fn capture_monitor_quarter_bgra(
        metrics: MonitorMetrics,
        target_w: i32,
        target_h: i32,
    ) -> Option<Vec<u8>> {
        unsafe {
            let hdc_screen = GetDC(None);
            if hdc_screen.is_invalid() {
                return None;
            }
            let hdc_mem = CreateCompatibleDC(Some(hdc_screen));
            if hdc_mem.is_invalid() {
                ReleaseDC(None, hdc_screen);
                return None;
            }
            let hbm = CreateCompatibleBitmap(hdc_screen, target_w, target_h);
            if hbm.is_invalid() {
                let _ = DeleteDC(hdc_mem);
                ReleaseDC(None, hdc_screen);
                return None;
            }
            let old = SelectObject(hdc_mem, hbm.into());
            let _ = SetStretchBltMode(hdc_mem, COLORONCOLOR);
            let blt_ok = if target_w == metrics.phys_w() && target_h == metrics.phys_h() {
                BitBlt(
                    hdc_mem,
                    0,
                    0,
                    target_w,
                    target_h,
                    Some(hdc_screen),
                    metrics.left,
                    metrics.top,
                    SRCCOPY,
                )
                .is_ok()
            } else {
                StretchBlt(
                    hdc_mem,
                    0,
                    0,
                    target_w,
                    target_h,
                    Some(hdc_screen),
                    metrics.left,
                    metrics.top,
                    metrics.phys_w(),
                    metrics.phys_h(),
                    SRCCOPY,
                )
                .as_bool()
            };

            let mut out = if blt_ok {
                let mut bmi = BITMAPINFO::default();
                bmi.bmiHeader = BITMAPINFOHEADER {
                    biSize: size_of::<BITMAPINFOHEADER>() as u32,
                    biWidth: target_w,
                    biHeight: -target_h, // Top-down DIB! Row 0 = top of screen
                    biPlanes: 1,
                    biBitCount: 32,
                    biCompression: BI_RGB.0,
                    ..Default::default()
                };
                let mut buf = vec![0u8; (target_w as usize) * (target_h as usize) * 4];
                let lines = GetDIBits(
                    hdc_mem,
                    hbm,
                    0,
                    target_h as u32,
                    Some(buf.as_mut_ptr() as *mut core::ffi::c_void),
                    &mut bmi,
                    DIB_RGB_COLORS,
                );
                if lines > 0 { Some(buf) } else { None }
            } else {
                None
            };

            SelectObject(hdc_mem, old);
            let _ = DeleteObject(hbm.into());
            let _ = DeleteDC(hdc_mem);
            ReleaseDC(None, hdc_screen);

            // Sanity-check that capture wasn't blanked out
            if let Some(ref b) = out {
                if b.is_empty() {
                    out = None;
                }
            }
            out
        }
    }

    fn scan_uia_window(
        uia: &IUIAutomation,
        hwnd: HWND,
        front_rect: Rect2D,
        metrics: MonitorMetrics,
        max_top_y: f64,
    ) -> Vec<DesktopLedgePayload> {
        let Ok(root) = (unsafe { uia.ElementFromHandle(hwnd) }) else {
            return Vec::new();
        };
        let Ok(walker) = (unsafe { uia.ControlViewWalker() }) else {
            return Vec::new();
        };

        let deadline = Instant::now() + Duration::from_millis(120);
        let min_y_bound = front_rect.min_y + 14.0;
        let max_y_bound = max_top_y.min(front_rect.max_y - 10.0);

        let mut queue: std::collections::VecDeque<(IUIAutomationElement, usize)> =
            std::collections::VecDeque::new();
        queue.push_back((root, 0));
        let mut raw_segs: Vec<RawAxSegment> = Vec::new();
        let mut visited = 0usize;

        while let Some((el, depth)) = queue.pop_front() {
            if visited >= 450 || Instant::now() >= deadline {
                break;
            }
            visited += 1;

            if depth >= 1 {
                if let (Ok(ct), Ok(rc)) = unsafe {
                    (el.CurrentControlType(), el.CurrentBoundingRectangle())
                } {
                    let (ex1, ey_top) = metrics.phys_to_logical(rc.left, rc.top);
                    let (ex2, ey_bot) = metrics.phys_to_logical(rc.right, rc.bottom);
                    let ew = ex2 - ex1;
                    let eh = ey_top - ey_bot;
                    let cx1 = ex1.max(front_rect.min_x + 4.0);
                    let cx2 = ex2.min(front_rect.max_x - 4.0);
                    let cw = cx2 - cx1;

                    if cw >= 85.0 && eh >= 22.0 && ew <= front_rect.width() * 0.99 {
                        let is_input = ct == UIA_EditControlTypeId || ct == UIA_ComboBoxControlTypeId;
                        let is_chrome = ct == UIA_ToolBarControlTypeId
                            || ct == UIA_TabControlTypeId
                            || ct == UIA_TabItemControlTypeId
                            || ct == UIA_ButtonControlTypeId;

                        if is_input
                            && ey_top >= min_y_bound
                            && ey_top <= max_y_bound
                            && eh <= 260.0
                        {
                            raw_segs.push(RawAxSegment {
                                x1: cx1,
                                x2: cx2,
                                y: ey_top,
                                kind: "ax_input",
                                priority: 1,
                            });
                        } else if is_chrome && eh <= 110.0 {
                            if ey_top >= min_y_bound && ey_top <= max_y_bound {
                                raw_segs.push(RawAxSegment {
                                    x1: cx1,
                                    x2: cx2,
                                    y: ey_top,
                                    kind: "ax_bar",
                                    priority: 2,
                                });
                            } else if ey_bot >= min_y_bound && ey_bot <= max_y_bound {
                                raw_segs.push(RawAxSegment {
                                    x1: cx1,
                                    x2: cx2,
                                    y: ey_bot,
                                    kind: "ax_bar",
                                    priority: 2,
                                });
                            }
                        }
                    }
                }
            }

            if depth < 12 {
                if let Ok(mut child) = unsafe { walker.GetFirstChildElement(&el) } {
                    let mut count = 0usize;
                    loop {
                        queue.push_back((child.clone(), depth + 1));
                        count += 1;
                        if count >= 24 {
                            break;
                        }
                        match unsafe { walker.GetNextSiblingElement(&child) } {
                            Ok(next) => child = next,
                            Err(_) => break,
                        }
                    }
                }
            }
        }

        merge_collinear_ax_segments(raw_segs)
    }
}

#[cfg(windows)]
pub use platform::{MonitorMetrics, WindowTracker};
