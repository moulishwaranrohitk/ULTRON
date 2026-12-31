// ULTRON desktop shell (Tauri 2).
// The UI is the React app in ../frontend; it talks to the Python backend
// at http://127.0.0.1:8000, which must be started separately for now.
// No custom Rust commands yet — add #[tauri::command] functions here when
// native features (tray, autostart, global shortcuts) are built.

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("error while running ULTRON");
}
