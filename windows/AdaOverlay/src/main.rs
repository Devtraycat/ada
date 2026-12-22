#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

mod audio_synth;
mod backend;
mod bridge;
mod math3d;
mod protocol;
mod renderer_d3d11;
mod rig_solver;
mod sound_engine;
mod tray_icon;
mod visual_levelizer;
mod window_tracker;

#[cfg(not(windows))]
fn main() {
    eprintln!("Ada Windows overlay binary must be built and run on Windows (target x86_64-pc-windows-msvc).");
}

#[cfg(windows)]
fn main() {
    win_app::run();
}

#[cfg(windows)]
mod win_app {
    use std::cell::RefCell;
    use std::collections::HashSet;
    use std::mem::size_of;
    use std::time::{Duration, Instant};

    use windows::Win32::Foundation::{
        GetLastError, ERROR_ALREADY_EXISTS, HWND, LPARAM, LRESULT, POINT, WPARAM,
    };
    use windows::Win32::Media::{timeBeginPeriod, timeEndPeriod};
    use windows::Win32::System::LibraryLoader::GetModuleHandleW;
    use windows::Win32::System::Registry::{
        RegCloseKey, RegCreateKeyExW, RegDeleteValueW, RegOpenKeyExW, RegQueryValueExW,
        RegSetValueExW, HKEY, HKEY_CURRENT_USER, KEY_QUERY_VALUE, KEY_SET_VALUE, REG_OPTION_NON_VOLATILE,
        REG_SZ, REG_VALUE_TYPE,
    };
    use windows::Win32::System::Threading::{
        CreateMutexW, GetCurrentProcess, SetPriorityClass, ABOVE_NORMAL_PRIORITY_CLASS,
    };
    use windows::Win32::UI::HiDpi::{
        GetDpiForWindow, SetProcessDpiAwarenessContext, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2,
    };
    use windows::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_LBUTTON};
    use windows::Win32::UI::Shell::{
        Shell_NotifyIconW, NIF_ICON, NIF_MESSAGE, NIF_TIP, NIM_ADD, NIM_DELETE, NIM_MODIFY,
        NOTIFYICONDATAW,
    };
    use windows::Win32::UI::WindowsAndMessaging::{
        AppendMenuW, CreatePopupMenu, CreateWindowExW, DefWindowProcW, DestroyIcon, DestroyMenu,
        DestroyWindow, DispatchMessageW, GetCursorPos, GetWindowLongPtrW, LoadCursorW,
        MsgWaitForMultipleObjectsEx, PeekMessageW, PostQuitMessage, RegisterClassW,
        SetForegroundWindow, SetWindowDisplayAffinity, SetWindowLongPtrW, SetWindowPos,
        ShowWindow, TrackPopupMenu, TranslateMessage, GWL_EXSTYLE, HICON, HTCLIENT,
        HTTRANSPARENT, HWND_TOPMOST, IDC_ARROW, MA_NOACTIVATE, MF_CHECKED, MF_GRAYED,
        MF_SEPARATOR, MF_STRING, MF_UNCHECKED, MWMO_INPUTAVAILABLE, PM_REMOVE, QS_ALLINPUT,
        SWP_FRAMECHANGED, SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, SW_HIDE,
        SW_SHOWNOACTIVATE, TPM_BOTTOMALIGN, TPM_LEFTALIGN, WDA_EXCLUDEFROMCAPTURE, WM_APP,
        WM_COMMAND, WM_DESTROY, WM_DISPLAYCHANGE, WM_DPICHANGED, WM_LBUTTONDOWN, WM_LBUTTONUP,
        WM_MOUSEACTIVATE, WM_MOUSEMOVE, WM_NCHITTEST, WM_RBUTTONUP, WNDCLASSW, WS_EX_LAYERED,
        WS_EX_NOACTIVATE, WS_EX_NOREDIRECTIONBITMAP, WS_EX_TOOLWINDOW, WS_EX_TOPMOST,
        WS_EX_TRANSPARENT, WS_POPUP, WS_VISIBLE,
    };
    use windows_core::{w, PCWSTR};

    use crate::backend::{resolve_resource_root, BackendSupervisor};
    use crate::bridge::BridgeClient;
    use crate::protocol::{AdaPose, DesktopLedgePayload, DesktopWallPayload, TelemetryPacket};
    use crate::renderer_d3d11::AdaD3D11Renderer;
    use crate::sound_engine::AdaSoundEngine;
    use crate::tray_icon::create_fox_tray_icon;
    use crate::window_tracker::{MonitorMetrics, WindowTracker};

    const WM_TRAYICON: u32 = WM_APP + 101;
    const TRAY_ICON_ID: u32 = 1;

    const CMD_CALL_CURSOR: usize = 1001;
    const CMD_TOGGLE_SOUND: usize = 1002;
    const CMD_TOGGLE_DEBUG: usize = 1003;
    const CMD_TOGGLE_FOLLOW: usize = 1004;
    const CMD_TOGGLE_VISUAL: usize = 1005;
    const CMD_TOGGLE_UIA: usize = 1006;
    const CMD_TOGGLE_AUTOSTART: usize = 1009;
    const CMD_TOGGLE_HIDE: usize = 1007;
    const CMD_QUIT: usize = 1008;

    struct AppState {
        hwnd: HWND,
        metrics: MonitorMetrics,
        renderer: AdaD3D11Renderer,
        tracker: WindowTracker,
        bridge: BridgeClient,
        sound: AdaSoundEngine,
        _supervisor: Option<BackendSupervisor>,
        tray_icon: Option<HICON>,

        version: String,
        latest_pose: Option<AdaPose>,
        debug_ledges: Vec<DesktopLedgePayload>,
        debug_walls: Vec<DesktopWallPayload>,

        show_debug: bool,
        is_hidden: bool,
        follow_desktops: bool,
        is_click_through: bool,

        // Direct grab & boop-tap interaction state (zero global hooks!)
        mouse_down_on_ada: bool,
        mouse_down_time: Instant,
        mouse_down_logical: (f32, f32),
        is_grabbing: bool,
        prev_lbutton_down: bool,

        // Pending telemetry events
        pending_call_target: Option<[f64; 2]>,
        pending_click_pos: Option<[f64; 2]>,
        pending_tap_ada: bool,
        pending_space_enter: Option<f64>,

        // Virtual desktop walk-in detector
        known_desktop_order: Vec<String>,
        current_desktop_idx: usize,
        last_desktop_ids: HashSet<String>,
        last_desktop_check: Instant,
        last_space_enter_time: Instant,
        last_connected: bool,
        should_quit: bool,
    }

    thread_local! {
        static APP: RefCell<Option<AppState>> = const { RefCell::new(None) };
    }

    pub fn run() {
        unsafe {
            let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
            let _ = timeBeginPeriod(1);
            let _ = SetPriorityClass(GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS);
        }

        // Single-instance guard
        let _single_mutex = unsafe { CreateMutexW(None, true, w!("Local\\AdaDesktopPetWindowsV1")) };
        if unsafe { GetLastError() } == ERROR_ALREADY_EXISTS {
            unsafe {
                let _ = timeEndPeriod(1);
            }
            return;
        }

        // Parse CLI args
        let args: Vec<String> = std::env::args().collect();
        let show_debug = args.iter().any(|a| a == "--debug");
        let overlay_only = args.iter().any(|a| a == "--overlay-only");
        let engine = if args.iter().any(|a| a == "--rl") {
            "rl".to_string()
        } else if args.iter().any(|a| a == "--procedural") {
            "procedural".to_string()
        } else {
            "catalog".to_string()
        };
        let ckpt = args
            .windows(2)
            .find(|w| w[0] == "--ckpt")
            .map(|w| w[1].clone());

        let resource_root = resolve_resource_root();
        let version = std::fs::read_to_string(resource_root.join("VERSION"))
            .map(|s| s.trim().to_string())
            .unwrap_or_else(|_| "v1.0.3-hardened".to_string());

        // Start self-healing runtime backend unless `--overlay-only` was passed
        let supervisor = if overlay_only {
            None
        } else {
            BackendSupervisor::start(resource_root.clone(), engine, ckpt)
        };

        // Register Win32 overlay window class
        let hinstance = unsafe { GetModuleHandleW(None) }.unwrap();
        let class_name = w!("AdaOverlayWindowClass");
        let wc = WNDCLASSW {
            lpfnWndProc: Some(wnd_proc),
            hInstance: hinstance.into(),
            hCursor: unsafe { LoadCursorW(None, IDC_ARROW) }.unwrap_or_default(),
            lpszClassName: class_name,
            ..Default::default()
        };
        unsafe {
            RegisterClassW(&wc);
        }

        // Query initial primary monitor geometry
        let init_metrics = WindowTracker::query_monitor_metrics(HWND::default(), 1.0);
        // CRITICAL: On Windows, WS_EX_TRANSPARENT ONLY passes mouse clicks through to other
        // processes when WS_EX_LAYERED is ALSO set! Combined with WS_EX_NOREDIRECTIONBITMAP,
        // DirectComposition renders full premultiplied-alpha GPU graphics while 100% of clicks
        // outside Ada pass straight through to Windows apps and the Taskbar!
        let ex_style = WS_EX_TOPMOST
            | WS_EX_TOOLWINDOW
            | WS_EX_NOREDIRECTIONBITMAP
            | WS_EX_NOACTIVATE
            | WS_EX_LAYERED
            | WS_EX_TRANSPARENT;

        let hwnd = unsafe {
            CreateWindowExW(
                ex_style,
                class_name,
                w!("Ada"),
                WS_POPUP | WS_VISIBLE,
                init_metrics.left,
                init_metrics.top,
                init_metrics.phys_w(),
                init_metrics.phys_h(),
                None,
                None,
                Some(hinstance.into()),
                None,
            )
        }
        .expect("Failed to create Ada overlay HWND");

        // Exclude Ada's own transparent overlay from screen capture (so GDI Visual Levelizer NEVER sees Ada!)
        unsafe {
            let _ = SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE);
            let _ = ShowWindow(hwnd, SW_SHOWNOACTIVATE);
        }

        let dpi = unsafe { GetDpiForWindow(hwnd) }.max(96) as f64;
        let metrics = WindowTracker::query_monitor_metrics(hwnd, dpi / 96.0);

        // Initialize D3D11 + DirectComposition renderer
        let tripo_dir = resource_root.join("assets/ada_tripo_rigged");
        let renderer = AdaD3D11Renderer::new(
            hwnd,
            metrics.phys_w() as u32,
            metrics.phys_h() as u32,
            &tripo_dir,
        )
        .expect("Failed to initialize Direct3D 11 + DirectComposition");

        let tracker = WindowTracker::new(metrics);
        let init_fp = tracker.current_desktop_fingerprint();
        let init_ids: HashSet<String> = init_fp
            .split(',')
            .filter(|s| !s.is_empty() && *s != "desktop_empty")
            .map(String::from)
            .collect();

        let bridge = BridgeClient::start("127.0.0.1", 47291);
        let sound = AdaSoundEngine::new();
        let tray_icon = create_fox_tray_icon();

        // Install System Tray icon
        add_tray_icon(hwnd, tray_icon, &format!("Ada {} | Connecting...", version));

        let now = Instant::now();
        let state = AppState {
            hwnd,
            metrics,
            renderer,
            tracker,
            bridge,
            sound,
            _supervisor: supervisor,
            tray_icon,
            version,
            latest_pose: None,
            debug_ledges: Vec::new(),
            debug_walls: Vec::new(),
            show_debug,
            is_hidden: false,
            follow_desktops: true,
            is_click_through: true,
            mouse_down_on_ada: false,
            mouse_down_time: now,
            mouse_down_logical: (0.0, 0.0),
            is_grabbing: false,
            prev_lbutton_down: false,
            pending_call_target: None,
            pending_click_pos: None,
            pending_tap_ada: false,
            pending_space_enter: None,
            known_desktop_order: vec![init_fp],
            current_desktop_idx: 0,
            last_desktop_ids: init_ids,
            last_desktop_check: now,
            last_space_enter_time: now - Duration::from_secs(2),
            last_connected: false,
            should_quit: false,
        };

        APP.with(|cell| {
            *cell.borrow_mut() = Some(state);
        });

        // Main 60 Hz Render + 30 Hz Telemetry loop using MsgWaitForMultipleObjectsEx
        // (zero thread::sleep blocking & zero global mouse hooks -> 100% lag-free Windows input!)
        let frame_dt = Duration::from_micros(16_667);
        let telemetry_dt = Duration::from_millis(33);
        let mut last_frame = Instant::now();
        let mut last_telemetry = Instant::now() - telemetry_dt;

        let mut msg = windows::Win32::UI::WindowsAndMessaging::MSG::default();
        loop {
            while unsafe { PeekMessageW(&mut msg, None, 0, 0, PM_REMOVE) }.as_bool() {
                if msg.message == windows::Win32::UI::WindowsAndMessaging::WM_QUIT {
                    APP.with(|c| {
                        if let Some(ref mut st) = *c.borrow_mut() {
                            st.should_quit = true;
                        }
                    });
                    break;
                }
                unsafe {
                    let _ = TranslateMessage(&msg);
                    DispatchMessageW(&msg);
                }
            }

            let now = Instant::now();
            let do_frame = now.duration_since(last_frame) >= frame_dt;

            let quit_now = APP.with(|c| {
                let mut borrow = c.borrow_mut();
                let Some(st) = borrow.as_mut() else {
                    return true;
                };
                if st.should_quit {
                    return true;
                }

                // 1. Poll global mouse button edge cleanly (NO WH_MOUSE_LL hook!)
                poll_global_mouse_button(st);

                // 2. Check hold-to-grab threshold (220 ms)
                if st.mouse_down_on_ada
                    && !st.is_grabbing
                    && now.duration_since(st.mouse_down_time) >= Duration::from_millis(220)
                {
                    st.is_grabbing = true;
                }

                // 3. Always keep dynamic click-through up to date immediately
                update_click_through(st);

                if do_frame {
                    // 4. Receive latest coalesced pose & play SFX
                    let (new_pose, sfx_list) = st.bridge.take_latest();
                    if let Some(p) = new_pose {
                        st.renderer.on_new_pose(&p);
                        st.latest_pose = Some(p);
                    }
                    for ev in sfx_list {
                        st.sound.play(&ev.name, ev.vol as f32);
                    }

                    // Update tray tooltip on connection status change
                    let conn_now = st.bridge.is_connected();
                    if conn_now != st.last_connected {
                        st.last_connected = conn_now;
                        let tip = if conn_now {
                            format!("Ada {} | {} (60 Hz)", st.version, st.renderer.active_model_label)
                        } else {
                            format!("Ada {} | Waiting for server...", st.version)
                        };
                        update_tray_tooltip(st.hwnd, &tip);
                    }

                    // 5. Check Windows Virtual Desktop switch (~3 Hz)
                    if st.follow_desktops
                        && !st.is_hidden
                        && now.duration_since(st.last_desktop_check) >= Duration::from_millis(320)
                    {
                        st.last_desktop_check = now;
                        check_virtual_desktop_switch(st, now);
                    }

                    // 6. Send 30 Hz desktop telemetry packet
                    if now.duration_since(last_telemetry) >= telemetry_dt {
                        last_telemetry = now;
                        send_telemetry(st);
                    }

                    // 7. Render 60 Hz frame
                    let dt = now.duration_since(last_frame).as_secs_f32().clamp(0.001, 0.05);
                    last_frame = now;
                    if !st.is_hidden {
                        let lw = st.metrics.logical_w() as f32;
                        let lh = st.metrics.logical_h() as f32;
                        let pose_ref = st.latest_pose.as_ref();
                        st.renderer.render_frame(
                            dt,
                            lw,
                            lh,
                            pose_ref,
                            st.show_debug,
                            &st.debug_ledges,
                            &st.debug_walls,
                        );
                    }
                }
                false
            });

            if quit_now {
                break;
            }

            let elapsed = last_frame.elapsed();
            let wait_ms = if elapsed < frame_dt {
                ((frame_dt - elapsed).as_millis() as u32).clamp(1, 16)
            } else {
                1
            };
            unsafe {
                let _ = MsgWaitForMultipleObjectsEx(None, wait_ms, QS_ALLINPUT, MWMO_INPUTAVAILABLE);
            }
        }

        // Cleanup tray icon, window, and timer resolution
        APP.with(|c| {
            if let Some(st) = c.borrow_mut().take() {
                remove_tray_icon(st.hwnd);
                if let Some(ic) = st.tray_icon {
                    unsafe {
                        let _ = DestroyIcon(ic);
                    }
                }
                unsafe {
                    let _ = DestroyWindow(st.hwnd);
                }
            }
        });
        unsafe {
            let _ = timeEndPeriod(1);
        }
    }

    fn cursor_logical(metrics: &MonitorMetrics) -> (f64, f64) {
        let mut pt = POINT::default();
        unsafe {
            let _ = GetCursorPos(&mut pt);
        }
        metrics.phys_to_logical(pt.x, pt.y)
    }

    fn is_point_on_ada(st: &AppState, lx: f64, ly: f64) -> bool {
        if st.latest_pose.is_none() {
            return false;
        }
        let (cx, cy, r) = st.renderer.hit_rect();
        if r <= 1.0 {
            return false;
        }
        let dx = (lx as f32) - cx;
        let dy = (ly as f32) - cy;
        (dx * dx + dy * dy) <= (r * r)
    }

    /// Non-blocking global left-mouse state polling (replaces WH_MOUSE_LL completely!).
    fn poll_global_mouse_button(st: &mut AppState) {
        let lbtn_down = unsafe { (GetAsyncKeyState(VK_LBUTTON.0 as i32) as u16 & 0x8000) != 0 };
        let prev = st.prev_lbutton_down;
        st.prev_lbutton_down = lbtn_down;

        if !lbtn_down && (st.is_grabbing || st.mouse_down_on_ada) {
            if st.is_grabbing {
                st.is_grabbing = false;
                st.mouse_down_on_ada = false;
            }
        }

        // Detect global left click outside Ada -> 3% Click-Curiosity & Triple-Tap "Pspsps!" call
        if lbtn_down && !prev && !st.is_hidden && !st.mouse_down_on_ada {
            let (lx, ly) = cursor_logical(&st.metrics);
            if !is_point_on_ada(st, lx, ly) {
                st.pending_click_pos = Some([lx, ly]);
            }
        }
    }

    fn update_click_through(st: &mut AppState) {
        let should_be_transparent = if st.is_hidden {
            true
        } else if st.is_grabbing || st.mouse_down_on_ada {
            false
        } else {
            let (lx, ly) = cursor_logical(&st.metrics);
            !is_point_on_ada(st, lx, ly)
        };

        if should_be_transparent != st.is_click_through {
            st.is_click_through = should_be_transparent;
            unsafe {
                let cur = GetWindowLongPtrW(st.hwnd, GWL_EXSTYLE);
                let next = if should_be_transparent {
                    cur | (WS_EX_LAYERED.0 as isize) | (WS_EX_TRANSPARENT.0 as isize)
                } else {
                    (cur | (WS_EX_LAYERED.0 as isize)) & !(WS_EX_TRANSPARENT.0 as isize)
                };
                SetWindowLongPtrW(st.hwnd, GWL_EXSTYLE, next);
                let _ = SetWindowPos(
                    st.hwnd,
                    None,
                    0,
                    0,
                    0,
                    0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
                );
            }
        }
    }

    fn check_virtual_desktop_switch(st: &mut AppState, now: Instant) {
        if now.duration_since(st.last_space_enter_time) < Duration::from_millis(850) {
            return;
        }
        let fp = st.tracker.current_desktop_fingerprint();
        let new_ids: HashSet<String> = fp
            .split(',')
            .filter(|s| !s.is_empty() && *s != "desktop_empty")
            .map(String::from)
            .collect();

        let switched = if !st.last_desktop_ids.is_empty() && !new_ids.is_empty() {
            st.last_desktop_ids.is_disjoint(&new_ids)
        } else {
            false
        };

        st.last_desktop_ids = new_ids;
        if !switched {
            return;
        }

        st.last_space_enter_time = now;
        let enter_side = if let Some(idx) = st.known_desktop_order.iter().position(|x| x == &fp) {
            let side = if idx < st.current_desktop_idx {
                1.0
            } else {
                -1.0
            };
            st.current_desktop_idx = idx;
            side
        } else {
            st.known_desktop_order.push(fp);
            st.current_desktop_idx = st.known_desktop_order.len() - 1;
            -1.0
        };
        st.pending_space_enter = Some(enter_side);
    }

    fn send_telemetry(st: &mut AppState) {
        let snap = st.tracker.snapshot(st.metrics);
        st.debug_ledges = snap.ledges.clone();
        st.debug_walls = snap.walls.clone();

        let (cx, cy) = cursor_logical(&st.metrics);
        let call_target = st.pending_call_target.take();
        let click_pos = st.pending_click_pos.take();
        let tap_ada = if st.pending_tap_ada {
            st.pending_tap_ada = false;
            Some(true)
        } else {
            None
        };
        let space_enter = st.pending_space_enter.take();

        let packet = TelemetryPacket {
            screen: [st.metrics.logical_w(), st.metrics.logical_h()],
            cursor: [cx, cy],
            grab: st.is_grabbing,
            sck_active: snap.visual_scanner_active,
            call_target,
            click_pos,
            tap_ada,
            scroll_y: None,
            space_enter,
            ledges: snap.ledges,
            walls: snap.walls,
        };
        st.bridge.send(&packet);
    }

    unsafe extern "system" fn wnd_proc(
        hwnd: HWND,
        msg: u32,
        wparam: WPARAM,
        lparam: LPARAM,
    ) -> LRESULT {
        match msg {
            WM_MOUSEACTIVATE => LRESULT(MA_NOACTIVATE as isize),
            WM_NCHITTEST => {
                let hit = APP.with(|c| {
                    let borrow = c.borrow();
                    let Some(st) = borrow.as_ref() else {
                        return false;
                    };
                    if st.is_hidden {
                        return false;
                    }
                    if st.is_grabbing || st.mouse_down_on_ada {
                        return true;
                    }
                    let sx = (lparam.0 & 0xFFFF) as i16 as i32;
                    let sy = ((lparam.0 >> 16) & 0xFFFF) as i16 as i32;
                    let (lx, ly) = st.metrics.phys_to_logical(sx, sy);
                    is_point_on_ada(st, lx, ly)
                });
                LRESULT(if hit { HTCLIENT as isize } else { HTTRANSPARENT as isize })
            }
            WM_LBUTTONDOWN => {
                APP.with(|c| {
                    if let Some(st) = c.borrow_mut().as_mut() {
                        let (lx, ly) = cursor_logical(&st.metrics);
                        if is_point_on_ada(st, lx, ly) {
                            st.mouse_down_on_ada = true;
                            st.mouse_down_time = Instant::now();
                            st.mouse_down_logical = (lx as f32, ly as f32);
                            st.is_grabbing = false;
                        }
                    }
                });
                LRESULT(0)
            }
            WM_MOUSEMOVE => {
                APP.with(|c| {
                    if let Some(st) = c.borrow_mut().as_mut() {
                        if st.mouse_down_on_ada && !st.is_grabbing {
                            let (lx, ly) = cursor_logical(&st.metrics);
                            let dx = (lx as f32) - st.mouse_down_logical.0;
                            let dy = (ly as f32) - st.mouse_down_logical.1;
                            if (dx * dx + dy * dy).sqrt() >= 8.0 {
                                st.is_grabbing = true;
                            }
                        }
                    }
                });
                LRESULT(0)
            }
            WM_LBUTTONUP => {
                APP.with(|c| {
                    if let Some(st) = c.borrow_mut().as_mut() {
                        if st.is_grabbing {
                            st.is_grabbing = false;
                            st.mouse_down_on_ada = false;
                        } else if st.mouse_down_on_ada {
                            st.mouse_down_on_ada = false;
                            st.renderer.spawn_tap_sparkles();
                            st.pending_tap_ada = true;
                        }
                    }
                });
                LRESULT(0)
            }
            WM_TRAYICON => {
                let ev = (lparam.0 & 0xFFFF) as u32;
                if ev == WM_RBUTTONUP || ev == WM_LBUTTONUP {
                    show_tray_menu(hwnd);
                }
                LRESULT(0)
            }
            WM_COMMAND => {
                let cmd = (wparam.0 & 0xFFFF) as usize;
                APP.with(|c| {
                    if let Some(st) = c.borrow_mut().as_mut() {
                        match cmd {
                            CMD_CALL_CURSOR => {
                                let (cx, cy) = cursor_logical(&st.metrics);
                                st.pending_call_target = Some([cx, cy]);
                            }
                            CMD_TOGGLE_SOUND => {
                                st.sound.toggle_mute();
                            }
                            CMD_TOGGLE_DEBUG => {
                                st.show_debug = !st.show_debug;
                            }
                            CMD_TOGGLE_FOLLOW => {
                                st.follow_desktops = !st.follow_desktops;
                            }
                            CMD_TOGGLE_VISUAL => {
                                st.tracker.toggle_visual();
                            }
                            CMD_TOGGLE_UIA => {
                                st.tracker.toggle_uia();
                            }
                            CMD_TOGGLE_AUTOSTART => {
                                let next = !is_launch_at_startup_enabled();
                                set_launch_at_startup(next);
                            }
                            CMD_TOGGLE_HIDE => {
                                st.is_hidden = !st.is_hidden;
                                let _ = ShowWindow(
                                    st.hwnd,
                                    if st.is_hidden { SW_HIDE } else { SW_SHOWNOACTIVATE },
                                );
                            }
                            CMD_QUIT => {
                                st.should_quit = true;
                                PostQuitMessage(0);
                            }
                            _ => {}
                        }
                    }
                });
                LRESULT(0)
            }
            WM_DISPLAYCHANGE | WM_DPICHANGED => {
                APP.with(|c| {
                    if let Some(st) = c.borrow_mut().as_mut() {
                        let dpi = GetDpiForWindow(hwnd).max(96) as f64;
                        let m = WindowTracker::query_monitor_metrics(hwnd, dpi / 96.0);
                        st.metrics = m;
                        let _ = SetWindowPos(
                            hwnd,
                            Some(HWND_TOPMOST),
                            m.left,
                            m.top,
                            m.phys_w(),
                            m.phys_h(),
                            SWP_NOACTIVATE,
                        );
                        st.renderer.resize(m.phys_w() as u32, m.phys_h() as u32);
                    }
                });
                LRESULT(0)
            }
            WM_DESTROY => {
                PostQuitMessage(0);
                LRESULT(0)
            }
            _ => DefWindowProcW(hwnd, msg, wparam, lparam),
        }
    }

    fn wide_null(s: &str) -> Vec<u16> {
        s.encode_utf16().chain(std::iter::once(0)).collect()
    }

    fn write_tip(dst: &mut [u16; 128], text: &str) {
        dst.fill(0);
        for (i, ch) in text.encode_utf16().take(127).enumerate() {
            dst[i] = ch;
        }
    }

    fn add_tray_icon(hwnd: HWND, icon: Option<HICON>, tip: &str) {
        let mut nid = NOTIFYICONDATAW {
            cbSize: size_of::<NOTIFYICONDATAW>() as u32,
            hWnd: hwnd,
            uID: TRAY_ICON_ID,
            uFlags: NIF_MESSAGE
                | NIF_TIP
                | if icon.is_some() { NIF_ICON } else { Default::default() },
            uCallbackMessage: WM_TRAYICON,
            hIcon: icon.unwrap_or_default(),
            ..Default::default()
        };
        write_tip(&mut nid.szTip, tip);
        unsafe {
            let _ = Shell_NotifyIconW(NIM_ADD, &nid);
        }
    }

    fn update_tray_tooltip(hwnd: HWND, tip: &str) {
        let mut nid = NOTIFYICONDATAW {
            cbSize: size_of::<NOTIFYICONDATAW>() as u32,
            hWnd: hwnd,
            uID: TRAY_ICON_ID,
            uFlags: NIF_TIP,
            ..Default::default()
        };
        write_tip(&mut nid.szTip, tip);
        unsafe {
            let _ = Shell_NotifyIconW(NIM_MODIFY, &nid);
        }
    }

    fn remove_tray_icon(hwnd: HWND) {
        let nid = NOTIFYICONDATAW {
            cbSize: size_of::<NOTIFYICONDATAW>() as u32,
            hWnd: hwnd,
            uID: TRAY_ICON_ID,
            ..Default::default()
        };
        unsafe {
            let _ = Shell_NotifyIconW(NIM_DELETE, &nid);
        }
    }

    unsafe fn show_tray_menu(hwnd: HWND) {
        let Ok(menu) = CreatePopupMenu() else { return };

        let (status_title, sound_title, debug_on, follow_on, vis_on, uia_on, hidden) = APP.with(|c| {
            let borrow = c.borrow();
            if let Some(st) = borrow.as_ref() {
                let status = if st.bridge.is_connected() {
                    format!("Ada {} | {} (60 Hz)", st.version, st.renderer.active_model_label)
                } else {
                    format!("Ada {} | Waiting for server...", st.version)
                };
                let snd = if st.sound.is_muted() {
                    "Unmute Fox-Kitten Sounds"
                } else {
                    "Mute Fox-Kitten Sounds"
                };
                (
                    status,
                    snd.to_string(),
                    st.show_debug,
                    st.follow_desktops,
                    st.tracker.is_visual_enabled(),
                    st.tracker.is_uia_enabled(),
                    st.is_hidden,
                )
            } else {
                (
                    "Ada".to_string(),
                    "Mute Fox-Kitten Sounds".to_string(),
                    false,
                    true,
                    true,
                    true,
                    false,
                )
            }
        });

        let add = |flags, id, text: &str| {
            let w = wide_null(text);
            let _ = AppendMenuW(menu, flags, id, PCWSTR(w.as_ptr()));
        };

        add(MF_STRING | MF_GRAYED, 0, &status_title);
        let _ = AppendMenuW(menu, MF_SEPARATOR, 0, PCWSTR::null());
        add(MF_STRING, CMD_CALL_CURSOR, "Call Ada to Cursor");
        add(MF_STRING, CMD_TOGGLE_SOUND, &sound_title);
        add(
            MF_STRING | if debug_on { MF_CHECKED } else { MF_UNCHECKED },
            CMD_TOGGLE_DEBUG,
            "Toggle Debug Mode (Catalog + Parkour HUD)",
        );
        add(
            MF_STRING | if follow_on { MF_CHECKED } else { MF_UNCHECKED },
            CMD_TOGGLE_FOLLOW,
            "Follow Across Virtual Desktops (Walk-In)",
        );
        let _ = AppendMenuW(menu, MF_SEPARATOR, 0, PCWSTR::null());
        add(
            MF_STRING | if vis_on { MF_CHECKED } else { MF_UNCHECKED },
            CMD_TOGGLE_VISUAL,
            "Visual UI Levelizer (GDI)",
        );
        add(
            MF_STRING | if uia_on { MF_CHECKED } else { MF_UNCHECKED },
            CMD_TOGGLE_UIA,
            "UI Automation Shelves (Input & Bars)",
        );
        let autostart_on = is_launch_at_startup_enabled();
        add(
            MF_STRING | if autostart_on { MF_CHECKED } else { MF_UNCHECKED },
            CMD_TOGGLE_AUTOSTART,
            "Launch at Startup",
        );
        add(
            MF_STRING,
            CMD_TOGGLE_HIDE,
            if hidden { "Show Ada" } else { "Hide Ada" },
        );
        let _ = AppendMenuW(menu, MF_SEPARATOR, 0, PCWSTR::null());
        add(MF_STRING, CMD_QUIT, "Quit Ada");

        let mut pt = POINT::default();
        let _ = GetCursorPos(&mut pt);
        let _ = SetForegroundWindow(hwnd);
        let _ = TrackPopupMenu(menu, TPM_LEFTALIGN | TPM_BOTTOMALIGN, pt.x, pt.y, None, hwnd, None);
        let _ = DestroyMenu(menu);
    }

    const RUN_SUBKEY: PCWSTR = w!("Software\\Microsoft\\Windows\\CurrentVersion\\Run");
    const RUN_VALUE_NAME: PCWSTR = w!("Ada");

    fn is_launch_at_startup_enabled() -> bool {
        unsafe {
            let mut hkey = HKEY::default();
            if RegOpenKeyExW(HKEY_CURRENT_USER, RUN_SUBKEY, Some(0), KEY_QUERY_VALUE, &mut hkey).is_err() {
                return false;
            }
            let mut val_type = REG_VALUE_TYPE(0);
            let mut size = 0u32;
            let ok = RegQueryValueExW(
                hkey,
                RUN_VALUE_NAME,
                None,
                Some(&mut val_type),
                None,
                Some(&mut size),
            )
            .is_ok();
            let _ = RegCloseKey(hkey);
            ok && size > 2
        }
    }

    fn set_launch_at_startup(enable: bool) {
        unsafe {
            let mut hkey = HKEY::default();
            if RegCreateKeyExW(
                HKEY_CURRENT_USER,
                RUN_SUBKEY,
                Some(0),
                None,
                REG_OPTION_NON_VOLATILE,
                KEY_SET_VALUE,
                None,
                &mut hkey,
                None,
            )
            .is_err()
            {
                return;
            }
            if enable {
                if let Ok(exe) = std::env::current_exe() {
                    let cmd_str = format!("\"{}\"", exe.display());
                    let wide = wide_null(&cmd_str);
                    let bytes = std::slice::from_raw_parts(
                        wide.as_ptr() as *const u8,
                        wide.len() * size_of::<u16>(),
                    );
                    let _ = RegSetValueExW(hkey, RUN_VALUE_NAME, Some(0), REG_SZ, Some(bytes));
                }
            } else {
                let _ = RegDeleteValueW(hkey, RUN_VALUE_NAME);
            }
            let _ = RegCloseKey(hkey);
        }
    }
}
