use serde::Deserialize;
use std::env;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};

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
        let python = env::var("ACADEMY_PYTHON").unwrap_or_else(|_| "python".to_string());
        let service_root = env::var("ACADEMY_SERVICE_ROOT")
            .map(PathBuf::from)
            .unwrap_or_else(|_| {
                PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                    .join("../../../services/academy-core")
                    .canonicalize()
                    .unwrap_or_else(|_| PathBuf::from("services/academy-core"))
            });
        let data_dir = resolve_data_dir()?;
        let mut command = Command::new(python);
        command
            .args(["-m", "academy_core.main"])
            .current_dir(&service_root)
            .env("PYTHONPATH", &service_root)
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
        if let Ok(mut slot) = self.child.lock() {
            if let Some(child) = slot.as_mut() {
                let _ = child.kill();
            }
            *slot = None;
        }
    }
}

impl Drop for SidecarState {
    fn drop(&mut self) {
        self.stop();
    }
}
