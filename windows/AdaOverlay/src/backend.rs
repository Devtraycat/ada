//! Self-healing Windows Ada Runtime Engine Supervisor with Job Object lifecycle guarantee.
//! Launches the Ada 60 Hz 3D simulation backend cleanly hidden (`CREATE_NO_WINDOW`) in priority order:
//!   1. Standalone compiled `ada_server.exe` next to `Ada.exe` (PyInstaller / Nuitka native build)
//!   2. Bundled portable `runtime/pythonw.exe` (or `python/pythonw.exe`) + pre-compiled `.pyc` bytecode
//!      archive (`runtime/ada_engine.zip`) — works on ANY Windows 10/11 PC with ZERO Python installed!
//!   3. Workspace `.venv` or system Python 3 with `src/ada/runtime/server.py` (dev mode)
//!
//! Attaches every child process to a `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` Job Object so exiting
//! Ada NEVER leaves orphan background processes!

#[cfg(windows)]
mod platform {
    use std::fs::{self, OpenOptions};
    use std::mem::size_of;
    use std::os::windows::io::AsRawHandle;
    use std::os::windows::process::CommandExt;
    use std::path::{Path, PathBuf};
    use std::process::{Command, Stdio};
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;
    use std::thread;
    use std::time::Duration;

    use windows::Win32::Foundation::{CloseHandle, HANDLE};
    use windows::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    const CREATE_NO_WINDOW: u32 = 0x0800_0000;

    enum LaunchPlan {
        /// Standalone frozen executable (e.g. `ada_server.exe`)
        CompiledExe { exe: PathBuf },
        /// Bundled embeddable Python + pre-compiled `.pyc` bytecode archive (`ada_engine.zip`)
        BundledRuntime { python_exe: PathBuf },
        /// Dev/source Python with `PYTHONPATH=<root>/src`
        SourcePython {
            python_exe: PathBuf,
            pre_args: Vec<String>,
            src_dir: PathBuf,
        },
    }

    /// Resolve the root directory containing `assets/ada_tripo_rigged/rig_manifest.json`.
    pub fn resolve_resource_root() -> PathBuf {
        let mut candidates: Vec<PathBuf> = Vec::new();
        if let Ok(exe) = std::env::current_exe() {
            if let Some(dir) = exe.parent() {
                candidates.push(dir.to_path_buf());
                candidates.push(dir.join("resources"));
                if let Some(p1) = dir.parent() {
                    candidates.push(p1.to_path_buf());
                    if let Some(p2) = p1.parent() {
                        candidates.push(p2.to_path_buf());
                        if let Some(p3) = p2.parent() {
                            candidates.push(p3.to_path_buf());
                        }
                    }
                }
            }
        }
        if let Ok(cwd) = std::env::current_dir() {
            candidates.push(cwd);
        }

        for c in &candidates {
            if c.join("assets/ada_tripo_rigged/rig_manifest.json").exists() {
                return c.clone();
            }
        }
        candidates.into_iter().next().unwrap_or_else(|| PathBuf::from("."))
    }

    fn resolve_launch_plan(root: &Path) -> Option<LaunchPlan> {
        // 1. Standalone frozen executable (`ada_server.exe`)
        for cand in [
            root.join("ada_server.exe"),
            root.join("runtime/ada_server.exe"),
        ] {
            if cand.exists() {
                return Some(LaunchPlan::CompiledExe { exe: cand });
            }
        }

        // 2. Bundled portable embeddable Python + compiled `.pyc` bytecode (`runtime/ada_engine.zip`)
        for dir_name in ["runtime", "python"] {
            let rt_dir = root.join(dir_name);
            let has_compiled = rt_dir.join("ada_engine.zip").exists();
            let has_src = root.join("src/ada/runtime/server.py").exists();
            if has_compiled || has_src {
                for exe_name in ["pythonw.exe", "python.exe"] {
                    let py = rt_dir.join(exe_name);
                    if py.exists() {
                        if has_compiled {
                            return Some(LaunchPlan::BundledRuntime { python_exe: py });
                        } else {
                            return Some(LaunchPlan::SourcePython {
                                python_exe: py,
                                pre_args: Vec::new(),
                                src_dir: root.join("src"),
                            });
                        }
                    }
                }
            }
        }

        // 3. Dev/source mode: workspace `.venv` or system Python 3
        let src_dir = root.join("src");
        if !src_dir.join("ada/runtime/server.py").exists() {
            return None;
        }
        for p in [
            root.join(".venv/Scripts/pythonw.exe"),
            root.join(".venv/Scripts/python.exe"),
        ] {
            if p.exists() {
                return Some(LaunchPlan::SourcePython {
                    python_exe: p,
                    pre_args: Vec::new(),
                    src_dir,
                });
            }
        }
        for (exe, pre_args) in [
            ("pythonw.exe", vec![]),
            ("python.exe", vec![]),
            ("py.exe", vec!["-3".to_string()]),
        ] {
            let mut cmd = Command::new(exe);
            for a in &pre_args {
                cmd.arg(a);
            }
            cmd.arg("--version")
                .creation_flags(CREATE_NO_WINDOW)
                .stdout(Stdio::null())
                .stderr(Stdio::null());
            if let Ok(st) = cmd.status() {
                if st.success() {
                    return Some(LaunchPlan::SourcePython {
                        python_exe: PathBuf::from(exe),
                        pre_args,
                        src_dir,
                    });
                }
            }
        }
        None
    }

    pub struct BackendSupervisor {
        stop: Arc<AtomicBool>,
        job_handle: isize,
    }

    impl BackendSupervisor {
        pub fn start(resource_root: PathBuf, engine: String, ckpt: Option<String>) -> Option<Self> {
            let plan = resolve_launch_plan(&resource_root)?;

            // Create Windows Job Object that kills all child processes when Ada exits!
            let job = unsafe { CreateJobObjectW(None, None) }.ok()?;
            unsafe {
                let mut info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
                info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
                let _ = SetInformationJobObject(
                    job,
                    JobObjectExtendedLimitInformation,
                    &info as *const _ as *const core::ffi::c_void,
                    size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
                );
            }

            let job_raw = job.0 as isize;
            let stop = Arc::new(AtomicBool::new(false));
            let stop_bg = Arc::clone(&stop);

            let log_dir = std::env::var_os("LOCALAPPDATA")
                .map(PathBuf::from)
                .unwrap_or_else(|| resource_root.clone())
                .join("Ada");
            let _ = fs::create_dir_all(&log_dir);
            let log_path = log_dir.join("server.log");
            let _ = fs::write(&log_path, "");

            thread::Builder::new()
                .name("ada-server-supervisor".into())
                .spawn(move || {
                    while !stop_bg.load(Ordering::Relaxed) {
                        let log_out = OpenOptions::new()
                            .create(true)
                            .append(true)
                            .open(&log_path)
                            .ok();
                        let log_err = log_out.as_ref().and_then(|f| f.try_clone().ok());

                        let mut cmd = match &plan {
                            LaunchPlan::CompiledExe { exe } => {
                                let mut c = Command::new(exe);
                                c.arg("--engine").arg(&engine);
                                c
                            }
                            LaunchPlan::BundledRuntime { python_exe } => {
                                let mut c = Command::new(python_exe);
                                c.arg("-u")
                                    .arg("-m")
                                    .arg("ada.runtime.server")
                                    .arg("--engine")
                                    .arg(&engine);
                                c
                            }
                            LaunchPlan::SourcePython {
                                python_exe,
                                pre_args,
                                src_dir,
                            } => {
                                let mut c = Command::new(python_exe);
                                for a in pre_args {
                                    c.arg(a);
                                }
                                c.arg("-u")
                                    .arg("-m")
                                    .arg("ada.runtime.server")
                                    .arg("--engine")
                                    .arg(&engine)
                                    .env("PYTHONPATH", src_dir);
                                c
                            }
                        };

                        if let Some(ref ck) = ckpt {
                            cmd.arg("--ckpt").arg(ck);
                        }

                        cmd.current_dir(&resource_root)
                            .env("ADA_ROOT", &resource_root)
                            .creation_flags(CREATE_NO_WINDOW)
                            .stdin(Stdio::null());

                        if let Some(f) = log_out {
                            cmd.stdout(Stdio::from(f));
                        } else {
                            cmd.stdout(Stdio::null());
                        }
                        if let Some(f) = log_err {
                            cmd.stderr(Stdio::from(f));
                        } else {
                            cmd.stderr(Stdio::null());
                        }

                        match cmd.spawn() {
                            Ok(mut child) => {
                                unsafe {
                                    let proc_h = HANDLE(child.as_raw_handle());
                                    let job_h = HANDLE(job_raw as *mut core::ffi::c_void);
                                    let _ = AssignProcessToJobObject(job_h, proc_h);
                                }
                                while !stop_bg.load(Ordering::Relaxed) {
                                    match child.try_wait() {
                                        Ok(Some(_)) | Err(_) => break,
                                        Ok(None) => thread::sleep(Duration::from_millis(200)),
                                    }
                                }
                                if stop_bg.load(Ordering::Relaxed) {
                                    let _ = child.kill();
                                    let _ = child.wait();
                                    break;
                                }
                                thread::sleep(Duration::from_millis(500));
                            }
                            Err(_) => {
                                thread::sleep(Duration::from_millis(1200));
                            }
                        }
                    }
                })
                .ok();

            Some(Self {
                stop,
                job_handle: job_raw,
            })
        }
    }

    impl Drop for BackendSupervisor {
        fn drop(&mut self) {
            self.stop.store(true, Ordering::Relaxed);
            if self.job_handle != 0 {
                unsafe {
                    let _ = CloseHandle(HANDLE(self.job_handle as *mut core::ffi::c_void));
                }
            }
        }
    }
}

#[cfg(windows)]
pub use platform::{resolve_resource_root, BackendSupervisor};
