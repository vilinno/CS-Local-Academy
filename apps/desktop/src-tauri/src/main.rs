#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod commands;
mod credential;
mod sidecar;

use commands::{fixed_workspace_roots, quit_application, DesktopState};
use rand::RngCore;
use sidecar::SidecarState;
use tauri::Manager;

fn token() -> String {
    let mut bytes = [0_u8; 32];
    rand::rngs::OsRng.fill_bytes(&mut bytes);
    hex_encode(&bytes)
}

fn hex_encode(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn main() {
    let sidecar = SidecarState::new(token(), token());
    let workspace_roots = fixed_workspace_roots().unwrap_or_default();
    let desktop_state = DesktopState {
        credentials: credential::CredentialStore::new(),
        sidecar,
        workspace_roots: std::sync::Mutex::new(workspace_roots),
    };
    let _ = desktop_state.sidecar.start();
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(desktop_state)
        .invoke_handler(tauri::generate_handler![
            commands::get_runtime_config,
            commands::pick_course_package,
            commands::pick_user_document,
            commands::store_provider_secret,
            commands::delete_provider_secret,
            commands::prepare_provider_lease,
            commands::open_workspace_editor,
            commands::show_notification,
            quit_application,
        ])
        .on_page_load(|webview, payload| {
            if !matches!(payload.event(), tauri::webview::PageLoadEvent::Finished) {
                return;
            }
            let state = webview.app_handle().state::<DesktopState>();
            let message = state
                .sidecar
                .ready
                .lock()
                .ok()
                .and_then(|ready| ready.clone());
            if let Some(message) = message {
                let config = serde_json::json!({
                    "apiBaseUrl": format!("http://127.0.0.1:{}", message.port),
                    "uiToken": state.sidecar.ui_token,
                });
                let script = format!("window.__ACADEMY_RUNTIME__ = {};", config);
                let _ = webview.eval(&script);
            }
        })
        .setup(|app| {
            if let Some(window) = app.get_webview_window("main") {
                let state = app.state::<DesktopState>();
                let ready_slot = state.sidecar.ready.clone();
                let ui_token = state.sidecar.ui_token.clone();
                std::thread::spawn(move || {
                    for _ in 0..100 {
                        let message = ready_slot.lock().ok().and_then(|ready| ready.clone());
                        if let Some(message) = message {
                            let _ready_metadata =
                                (&message.pid, &message.api_version, &message.app_version);
                            let config = serde_json::json!({
                                "apiBaseUrl": format!("http://127.0.0.1:{}", message.port),
                                "uiToken": ui_token,
                            });
                            let script = format!("window.__ACADEMY_RUNTIME__ = {};", config);
                            let eval_window = window.clone();
                            let _ = window.run_on_main_thread(move || {
                                let _ = eval_window.eval(&script);
                            });
                            std::thread::sleep(std::time::Duration::from_millis(250));
                            continue;
                        }
                        std::thread::sleep(std::time::Duration::from_millis(100));
                    }
                });
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app_handle, event| {
            if let tauri::RunEvent::Exit = event {
                if let Some(state) = app_handle.try_state::<DesktopState>() {
                    state.sidecar.stop();
                }
            }
        });
}
