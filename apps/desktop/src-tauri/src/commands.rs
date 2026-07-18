use crate::{credential::CredentialStore, sidecar::SidecarState};
use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine as _};
use serde::Serialize;
#[cfg(windows)]
use std::process::Command;
use std::{collections::HashMap, env, path::PathBuf, sync::Mutex};
use tauri::State;

#[derive(Serialize, Clone)]
pub struct OpaqueFileHandle {
    pub file_handle_id: String,
    pub category: String,
    pub display_name: String,
    pub expires_in_seconds: u32,
}

pub struct DesktopState {
    pub handles: Mutex<Vec<OpaqueFileHandle>>,
    pub credentials: CredentialStore,
    pub sidecar: SidecarState,
    pub workspace_roots: Mutex<HashMap<String, PathBuf>>,
}

pub fn fixed_workspace_roots() -> Result<HashMap<String, PathBuf>, String> {
    let configured = env::var("ACADEMY_DATA_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from(".academy-data"));
    let data_dir = if configured.is_absolute() {
        configured
    } else {
        env::current_dir()
            .map_err(|_| "unable to resolve application data directory".to_string())?
            .join(configured)
    };
    let workspace = data_dir.join("workspaces").join("m0-fixed");
    std::fs::create_dir_all(&workspace)
        .map_err(|_| "unable to create fixed workspace".to_string())?;
    let mut roots = HashMap::new();
    roots.insert(
        "m0-fixed".to_string(),
        workspace
            .canonicalize()
            .map_err(|_| "unable to resolve fixed workspace".to_string())?,
    );
    Ok(roots)
}

fn opaque_id() -> String {
    let bytes: [u8; 24] = rand::random();
    URL_SAFE_NO_PAD.encode(bytes)
}

#[tauri::command]
pub fn pick_course_package(state: State<'_, DesktopState>) -> Result<OpaqueFileHandle, String> {
    let value = OpaqueFileHandle {
        file_handle_id: opaque_id(),
        category: "course_package".to_string(),
        display_name: "用户选择的课程包".to_string(),
        expires_in_seconds: 300,
    };
    state
        .handles
        .lock()
        .map_err(|_| "handle lock poisoned")?
        .push(value.clone());
    Ok(value)
}

#[tauri::command]
pub fn pick_user_document(state: State<'_, DesktopState>) -> Result<OpaqueFileHandle, String> {
    let value = OpaqueFileHandle {
        file_handle_id: opaque_id(),
        category: "user_document".to_string(),
        display_name: "用户选择的教材".to_string(),
        expires_in_seconds: 300,
    };
    state
        .handles
        .lock()
        .map_err(|_| "handle lock poisoned")?
        .push(value.clone());
    Ok(value)
}

#[tauri::command]
pub fn store_provider_secret(
    state: State<'_, DesktopState>,
    provider_id: String,
    secret: String,
) -> Result<String, String> {
    state.credentials.write(&provider_id, &secret)?;
    Ok(format!("provider-secret:{provider_id}"))
}

#[tauri::command]
pub fn delete_provider_secret(
    state: State<'_, DesktopState>,
    provider_id: String,
) -> Result<(), String> {
    state.credentials.delete(&provider_id)
}

#[tauri::command]
pub fn prepare_provider_lease(
    state: State<'_, DesktopState>,
    provider_id: String,
    job_id: String,
) -> Result<String, String> {
    let secret = state.credentials.read(&provider_id)?;
    let ready = state.ready_message()?;
    let url = format!(
        "http://127.0.0.1:{}/bridge/v1/credential-leases",
        ready.port
    );
    let response = reqwest::blocking::Client::new()
        .post(url)
        .bearer_auth(&state.sidecar.core_token)
        .json(&serde_json::json!({"provider_id": provider_id, "job_id": job_id, "secret": secret, "expires_in_seconds": 300}))
        .send()
        .map_err(|error| format!("credential lease request failed: {error}"))?;
    if !response.status().is_success() {
        return Err("credential lease rejected".to_string());
    }
    let body: serde_json::Value = response
        .json()
        .map_err(|error| format!("invalid lease response: {error}"))?;
    body.get("lease_id")
        .and_then(|value| value.as_str())
        .map(ToString::to_string)
        .ok_or_else(|| "lease id missing".to_string())
}

#[tauri::command]
pub fn open_workspace_editor(
    state: State<'_, DesktopState>,
    workspace_id: String,
) -> Result<String, String> {
    if workspace_id.is_empty()
        || workspace_id.len() > 64
        || !workspace_id
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || "-_".contains(c))
    {
        return Err("invalid workspace id".to_string());
    }
    let workspace_path = state
        .workspace_roots
        .lock()
        .map_err(|_| "workspace lock poisoned".to_string())?
        .get(&workspace_id)
        .cloned()
        .ok_or_else(|| "workspace is not registered".to_string())?;
    let ready = state.ready_message()?;
    let intent_url = format!(
        "http://127.0.0.1:{}/bridge/v1/workspaces/{}/editor-intent",
        ready.port, workspace_id
    );
    let response = reqwest::blocking::Client::new()
        .get(intent_url)
        .bearer_auth(&state.sidecar.core_token)
        .send()
        .map_err(|_| "workspace editor intent request failed".to_string())?;
    if !response.status().is_success() {
        return Err("workspace editor intent rejected".to_string());
    }
    let intent: serde_json::Value = response
        .json()
        .map_err(|_| "invalid workspace editor intent".to_string())?;
    if intent.get("program").and_then(|value| value.as_str()) != Some("code") {
        return Err("unsupported workspace editor".to_string());
    }

    #[cfg(windows)]
    {
        let executable = find_vs_code_executable()?;
        Command::new(executable)
            .arg("--reuse-window")
            .arg(workspace_path)
            .spawn()
            .map_err(|_| "VS Code launch failed".to_string())?;
        Ok(format!("workspace-editor-opened:{workspace_id}"))
    }
    #[cfg(not(windows))]
    {
        let _ = workspace_path;
        Err("VS Code opening is supported only on Windows".to_string())
    }
}

#[cfg(windows)]
fn find_vs_code_executable() -> Result<PathBuf, String> {
    let mut candidates = Vec::new();
    for variable in ["LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"] {
        if let Some(root) = env::var_os(variable) {
            candidates.push(
                PathBuf::from(root)
                    .join("Microsoft VS Code")
                    .join("Code.exe"),
            );
        }
    }
    candidates
        .into_iter()
        .find(|candidate| candidate.is_file())
        .ok_or_else(|| "VS Code is not installed in an approved location".to_string())
}

#[tauri::command]
pub fn show_notification(notification_intent_id: String) -> Result<(), String> {
    if notification_intent_id.is_empty() || notification_intent_id.len() > 128 {
        return Err("invalid notification intent".to_string());
    }
    Ok(())
}

#[tauri::command]
pub fn quit_application(app: tauri::AppHandle) {
    app.exit(0);
}

impl DesktopState {
    fn ready_message(&self) -> Result<crate::sidecar::ReadyMessage, String> {
        self.sidecar
            .ready
            .lock()
            .map_err(|_| "ready lock poisoned")?
            .clone()
            .ok_or_else(|| "sidecar is not ready".to_string())
    }
}
