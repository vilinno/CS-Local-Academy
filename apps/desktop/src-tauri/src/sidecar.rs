use serde::Deserialize;
use std::env;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

#[derive(Clone, Debug, Deserialize)]
pub struct ReadyMessage {
    pub event: String,
    pub port: u16,
    pub pid: u32,
    pub api_version: String,
    pub app_version: String,
}

pub struct SidecarState {
    pub child: Arc<Mutex<Option<Child>>>,
    pub ready: Arc<Mutex<Option<ReadyMessage>>>,
    pub ui_token: String,
    pub core_token: String,
}

pub fn default_data_dir() -> PathBuf {
    let base = env::var("LOCALAPPDATA")
        .or_else(|_| env::var("USERPROFILE").map(|path| format!("{path}\\AppData\\Local")))
        .map(PathBuf::from)
        .unwrap_or_else(|_| env::temp_dir());
    base.join("CS Academy Local").join("data")
}

pub fn resolve_data_dir() -> Result<PathBuf, String> {
    if let Ok(configured_data_dir) = env::var("ACADEMY_DATA_DIR") {
        let configured_path = PathBuf::from(configured_data_dir);
        if configured_path.is_absolute() {
            return Ok(configured_path);
        }
        if configured_path == PathBuf::from(".academy-data") {
            return Ok(default_data_dir());
        }
        return env::current_dir()
            .map(|current| current.join(configured_path))
            .map_err(|_| "unable to resolve application data directory".to_string());
    }
    Ok(default_data_dir())
}

impl SidecarState {
    pub fn new(ui_token: String, core_token: String) -> Self {
        Self {
            child: Arc::new(Mutex::new(None)),
            ready: Arc::new(Mutex::new(None)),
            ui_token,
            core_token,
        }
    }

    pub fn start(&self) -> Result<(), String> {
        if env::var("ACADEMY_DISABLE_SIDECAR").ok().as_deref() == Some("1") {
            return Ok(());
        }
        let data_dir = resolve_data_dir()?;
        let configured_packaged = env::var("ACADEMY_PACKAGED_SIDECAR").ok().map(PathBuf::from);
        let installed_packaged = env::current_exe().ok().and_then(|path| {
            path.parent()
                .map(|parent| parent.join("academy-core").join("academy-core.exe"))
        });
        let packaged = configured_packaged
            .or(installed_packaged)
            .filter(|path| path.is_file());
        let mut command = if let Some(sidecar) = packaged {
            let mut packaged_command = Command::new(&sidecar);
            if let Some(directory) = sidecar.parent() {
                packaged_command.current_dir(directory);
            }
            packaged_command
        } else {
            let python = env::var("ACADEMY_PYTHON").unwrap_or_else(|_| "python".to_string());
            let service_root = env::var("ACADEMY_SERVICE_ROOT")
                .map(PathBuf::from)
                .unwrap_or_else(|_| {
                    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                        .join("../../../services/academy-core")
                        .canonicalize()
                        .unwrap_or_else(|_| PathBuf::from("services/academy-core"))
                });
            let mut source_command = Command::new(python);
            source_command
                .args(["-m", "academy_core.main"])
                .current_dir(&service_root)
                .env("PYTHONPATH", &service_root);
            source_command
        };
        command
            .env("ACADEMY_UI_TOKEN", &self.ui_token)
            .env("ACADEMY_CORE_TOKEN", &self.core_token)
            .env("ACADEMY_DATA_DIR", &data_dir)
            .env("ACADEMY_EMIT_READY", "1")
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        let mut child = command
            .spawn()
            .map_err(|error| format!("sidecar spawn failed: {error}"))?;
        let stdout = child
            .stdout
            .take()
            .ok_or_else(|| "sidecar stdout unavailable".to_string())?;
        if let Some(stderr) = child.stderr.take() {
            std::thread::spawn(
                move || {
                    for _line in BufReader::new(stderr).lines().flatten() {}
                },
            );
        }
        let ready_slot = self.ready.clone();
        std::thread::spawn(move || {
            for line in BufReader::new(stdout).lines().flatten() {
                if let Ok(message) = serde_json::from_str::<ReadyMessage>(&line) {
                    if message.event == "ready" {
                        if let Ok(mut slot) = ready_slot.lock() {
                            *slot = Some(message);
                        }
                        break;
                    }
                }
            }
        });
        if let Ok(mut slot) = self.child.lock() {
            *slot = Some(child);
        }
        Ok(())
    }

    pub fn stop(&self) {
        let ready = self.ready.lock().ok().and_then(|message| message.clone());
        if let Some(message) = ready {
            let url = format!(
                "http://127.0.0.1:{}/bridge/v1/system/shutdown",
                message.port
            );
            if let Ok(client) = reqwest::blocking::Client::builder()
                .timeout(Duration::from_secs(2))
                .build()
            {
                let _ = client.post(url).bearer_auth(&self.core_token).send();
            }
        }

        let mut child = self.child.lock().ok().and_then(|mut slot| slot.take());
        if let Some(process) = child.as_mut() {
            let deadline = Instant::now() + Duration::from_secs(5);
            let mut exited = false;
            while Instant::now() < deadline {
                match process.try_wait() {
                    Ok(Some(_)) => {
                        exited = true;
                        break;
                    }
                    Ok(None) => std::thread::sleep(Duration::from_millis(100)),
                    Err(_) => break,
                }
            }
            if !exited {
                force_terminate_process_tree(process);
            }
            let _ = process.wait();
        }
        if let Ok(mut ready_slot) = self.ready.lock() {
            *ready_slot = None;
        }
    }
}

#[cfg(windows)]
fn force_terminate_process_tree(child: &mut Child) {
    let pid = child.id().to_string();
    let _ = Command::new("taskkill")
        .args(["/PID", &pid, "/T", "/F"])
        .status();
    let _ = child.kill();
}

#[cfg(not(windows))]
fn force_terminate_process_tree(child: &mut Child) {
    let _ = child.kill();
}

impl Drop for SidecarState {
    fn drop(&mut self) {
        self.stop();
    }
}
