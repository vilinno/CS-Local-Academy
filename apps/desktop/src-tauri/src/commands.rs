use crate::{
    credential::CredentialStore,
    sidecar::{resolve_data_dir, SidecarState},
};
use serde::Serialize;
#[cfg(windows)]
use std::process::Command;
use std::{collections::HashMap, env, path::PathBuf, sync::Mutex};
use tauri::State;
use tauri_plugin_dialog::DialogExt;

#[derive(Serialize, Clone)]
pub struct OpaqueFileHandle {
    pub file_handle_id: String,
    pub category: String,
    pub display_name: String,
    pub expires_in_seconds: u32,
}

#[derive(Serialize, Clone)]
pub struct RuntimeConfig {
    #[serde(rename = "apiBaseUrl")]
    pub api_base_url: String,
    #[serde(rename = "uiToken")]
    pub ui_token: String,
}

pub struct DesktopState {
    pub credentials: CredentialStore,
    pub sidecar: SidecarState,
    pub workspace_roots: Mutex<HashMap<String, PathBuf>>,
}

#[tauri::command]
pub fn get_runtime_config(state: State<'_, DesktopState>) -> Result<RuntimeConfig, String> {
    let ready = state.ready_message()?;
    Ok(RuntimeConfig {
        api_base_url: format!("http://127.0.0.1:{}", ready.port),
        ui_token: state.sidecar.ui_token.clone(),
    })
}

pub fn fixed_workspace_roots() -> Result<HashMap<String, PathBuf>, String> {
    let data_dir = resolve_data_dir()?;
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

fn register_file_handle(
    state: &DesktopState,
    category: &str,
    display_name: &str,
    source_path: &PathBuf,
) -> Result<OpaqueFileHandle, String> {
    let extension = source_path
        .extension()
        .and_then(|value| value.to_str())
        .map(|value| value.to_ascii_lowercase())
        .ok_or_else(|| "selected file type is unsupported".to_string())?;
    let allowed = match category {
        "course_package" => matches!(extension.as_str(), "academy-course" | "zip"),
        "user_document" => matches!(extension.as_str(), "pdf" | "md" | "txt"),
        _ => false,
    };
    let is_symlink = source_path
        .symlink_metadata()
        .map(|metadata| metadata.file_type().is_symlink())
        .unwrap_or(true);
    if !allowed || !source_path.is_absolute() || is_symlink || !source_path.is_file() {
        return Err("selected file is unavailable".to_string());
    }
    let ready = state.ready_message()?;
    let url = format!("http://127.0.0.1:{}/bridge/v1/file-handles", ready.port);
    let response = reqwest::blocking::Client::new()
        .post(url)
        .bearer_auth(&state.sidecar.core_token)
        .json(&serde_json::json!({
            "category": category,
            "display_name": display_name,
            "source_path": source_path,
            "expires_in_seconds": 300
        }))
        .send()
        .map_err(|error| format!("file handle request failed: {error}"))?;
    if !response.status().is_success() {
        return Err("file handle request rejected".to_string());
    }
    let body: serde_json::Value = response
        .json()
        .map_err(|error| format!("invalid file handle response: {error}"))?;
    Ok(OpaqueFileHandle {
        file_handle_id: body
            .get("file_handle_id")
            .and_then(|value| value.as_str())
            .map(ToString::to_string)
            .ok_or_else(|| "file handle id missing".to_string())?,
        category: category.to_string(),
        display_name: display_name.to_string(),
        expires_in_seconds: body
            .get("expires_in_seconds")
            .and_then(|value| value.as_u64())
            .and_then(|value| u32::try_from(value).ok())
            .ok_or_else(|| "file handle expiry missing".to_string())?,
    })
}

#[tauri::command]
pub fn pick_course_package(
    app: tauri::AppHandle,
    state: State<'_, DesktopState>,
) -> Result<OpaqueFileHandle, String> {
    let selected = app
        .dialog()
        .file()
        .set_title("选择课程包")
        .add_filter("课程包", &["academy-course", "zip"])
        .blocking_pick_file()
        .ok_or_else(|| "file selection cancelled".to_string())?
        .into_path()
        .map_err(|_| "selected file path is unsupported".to_string())?;
    let display_name = selected
        .file_name()
        .and_then(|value| value.to_str())
        .unwrap_or("用户选择的课程包");
    register_file_handle(&state, "course_package", display_name, &selected)
}

#[tauri::command]
pub fn pick_user_document(
    app: tauri::AppHandle,
    state: State<'_, DesktopState>,
) -> Result<OpaqueFileHandle, String> {
    let selected = app
        .dialog()
        .file()
        .set_title("选择教材")
        .add_filter("教材", &["pdf", "md", "txt"])
        .blocking_pick_file()
        .ok_or_else(|| "file selection cancelled".to_string())?
        .into_path()
        .map_err(|_| "selected file path is unsupported".to_string())?;
    let display_name = selected
        .file_name()
        .and_then(|value| value.to_str())
        .unwrap_or("用户选择的教材");
    register_file_handle(&state, "user_document", display_name, &selected)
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
    let workspace_path = intent
        .get("workspace_path")
        .and_then(|value| value.as_str())
        .map(PathBuf::from)
        .ok_or_else(|| "workspace path missing from core intent".to_string())?
        .canonicalize()
        .map_err(|_| "workspace path is unavailable".to_string())?;
    let approved_root = resolve_data_dir()?
        .join("workspaces")
        .canonicalize()
        .map_err(|_| "workspace root is unavailable".to_string())?;
    if workspace_path.parent() != Some(approved_root.as_path())
        || workspace_path.file_name().and_then(|value| value.to_str())
            != Some(workspace_id.as_str())
        || !workspace_path.is_dir()
    {
        return Err("workspace path is outside the approved root".to_string());
    }
    state
        .workspace_roots
        .lock()
        .map_err(|_| "workspace lock poisoned".to_string())?
        .insert(workspace_id.clone(), workspace_path.clone());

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
    let candidates = vs_code_candidates(
        env::var_os("LOCALAPPDATA").map(PathBuf::from),
        env::var_os("PROGRAMFILES").map(PathBuf::from),
        env::var_os("PROGRAMFILES(X86)").map(PathBuf::from),
    );
    candidates
        .into_iter()
        .find(|candidate| candidate.is_file())
        .ok_or_else(|| "VS Code is not installed in an approved location".to_string())
}

#[cfg(windows)]
fn vs_code_candidates(
    local_app_data: Option<PathBuf>,
    program_files: Option<PathBuf>,
    program_files_x86: Option<PathBuf>,
) -> Vec<PathBuf> {
    let mut candidates = Vec::new();
    if let Some(root) = local_app_data {
        candidates.push(
            root.join("Programs")
                .join("Microsoft VS Code")
                .join("Code.exe"),
        );
        candidates.push(root.join("Microsoft VS Code").join("Code.exe"));
    }
    for root in [program_files, program_files_x86].into_iter().flatten() {
        candidates.push(root.join("Microsoft VS Code").join("Code.exe"));
    }
    candidates
}

#[tauri::command]
pub fn show_notification(
    app: tauri::AppHandle,
    notification_intent_id: String,
) -> Result<(), String> {
    use tauri_plugin_notification::NotificationExt;

    if notification_intent_id.is_empty() || notification_intent_id.len() > 128 {
        return Err("invalid notification intent".to_string());
    }
    let (title, body) = match notification_intent_id.as_str() {
        "today-brief" => ("今日学习已准备好", "打开应用查看下一项主线任务与复习安排。"),
        "resume-session" => ("继续未完成学习", "系统会恢复到上次保存的阶段。"),
        _ => return Err("notification intent is not registered".to_string()),
    };
    app.notification()
        .builder()
        .title(title)
        .body(body)
        .show()
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn get_autostart(app: tauri::AppHandle) -> Result<bool, String> {
    use tauri_plugin_autostart::ManagerExt;
    app.autolaunch()
        .is_enabled()
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn set_autostart(app: tauri::AppHandle, enabled: bool) -> Result<bool, String> {
    use tauri_plugin_autostart::ManagerExt;
    let manager = app.autolaunch();
    if enabled {
        manager.enable().map_err(|error| error.to_string())?;
    } else {
        manager.disable().map_err(|error| error.to_string())?;
    }
    manager.is_enabled().map_err(|error| error.to_string())
}

#[tauri::command]
pub fn quit_application(app: tauri::AppHandle) {
    app.exit(0);
}

impl DesktopState {
    fn ready_message(&self) -> Result<crate::sidecar::ReadyMessage, String> {
        for _ in 0..50 {
            if let Some(message) = self
                .sidecar
                .ready
                .lock()
                .map_err(|_| "ready lock poisoned")?
                .clone()
            {
                if message.port != 0 {
                    return Ok(message);
                }
            }
            std::thread::sleep(std::time::Duration::from_millis(100));
        }
        Err("sidecar is not ready".to_string())
    }
}

#[cfg(test)]
mod tests {
    use super::{register_file_handle, DesktopState};
    use crate::{credential::CredentialStore, sidecar::SidecarState};
    use std::collections::HashMap;
    use std::env;
    use std::sync::Mutex;
    use std::time::{Duration, Instant};

    #[cfg(windows)]
    #[test]
    fn vs_code_candidates_include_the_standard_per_user_location() {
        let local = std::path::PathBuf::from(r"C:\Users\student\AppData\Local");
        let candidates = super::vs_code_candidates(Some(local.clone()), None, None);
        assert_eq!(
            candidates[0],
            local
                .join("Programs")
                .join("Microsoft VS Code")
                .join("Code.exe")
        );
    }

    #[test]
    fn tauri_core_registers_single_use_opaque_file_handle() {
        let data_dir = env::temp_dir().join(format!(
            "academy-m0-handle-{}-{:016x}",
            std::process::id(),
            rand::random::<u64>()
        ));
        let previous_data_dir = env::var_os("ACADEMY_DATA_DIR");
        let previous_disable = env::var_os("ACADEMY_DISABLE_SIDECAR");
        env::set_var("ACADEMY_DATA_DIR", &data_dir);
        env::remove_var("ACADEMY_DISABLE_SIDECAR");

        let state = DesktopState {
            credentials: CredentialStore::new(),
            sidecar: SidecarState::new("m0-ui-token".to_string(), "m0-core-token".to_string()),
            workspace_roots: Mutex::new(HashMap::new()),
        };
        state.sidecar.start().expect("sidecar should start");
        let deadline = Instant::now() + Duration::from_secs(15);
        while state.sidecar.ready.lock().expect("ready lock").is_none() {
            assert!(Instant::now() < deadline, "sidecar did not become ready");
            std::thread::sleep(Duration::from_millis(100));
        }

        let fixture = data_dir.join("fixture.zip");
        std::fs::write(&fixture, b"fixture").expect("fixture file");
        let handle = register_file_handle(&state, "course_package", "fixture.zip", &fixture)
            .expect("file handle registration should succeed");
        assert!(!handle.file_handle_id.is_empty());
        let ready = state.ready_message().expect("ready message");
        let consume_url = format!(
            "http://127.0.0.1:{}/bridge/v1/file-handles/{}/consume",
            ready.port, handle.file_handle_id
        );
        let client = reqwest::blocking::Client::new();
        let consumed = client
            .post(&consume_url)
            .bearer_auth(&state.sidecar.core_token)
            .send()
            .expect("file handle consume request");
        assert!(consumed.status().is_success());
        let body = consumed.text().expect("file handle response");
        assert!(!body.to_ascii_lowercase().contains("path"));
        let replay = client
            .post(&consume_url)
            .bearer_auth(&state.sidecar.core_token)
            .send()
            .expect("file handle replay request");
        assert_eq!(replay.status().as_u16(), 409);

        state.sidecar.stop();
        let _ = std::fs::remove_dir_all(&data_dir);
        match previous_data_dir {
            Some(value) => env::set_var("ACADEMY_DATA_DIR", value),
            None => env::remove_var("ACADEMY_DATA_DIR"),
        }
        match previous_disable {
            Some(value) => env::set_var("ACADEMY_DISABLE_SIDECAR", value),
            None => env::remove_var("ACADEMY_DISABLE_SIDECAR"),
        }
    }
}
