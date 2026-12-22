use std::fs;
use std::path::PathBuf;

use tauri::Manager;

fn token_path(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    let dir = app.path().app_data_dir().map_err(|err| err.to_string())?;
    fs::create_dir_all(&dir).map_err(|err| err.to_string())?;
    Ok(dir.join("auth.token"))
}

#[tauri::command]
fn save_token(app: tauri::AppHandle, token: String) -> Result<(), String> {
    let path = token_path(&app)?;
    fs::write(&path, token.trim()).map_err(|err| err.to_string())?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let _ = fs::set_permissions(&path, fs::Permissions::from_mode(0o600));
    }
    Ok(())
}

#[tauri::command]
fn load_token(app: tauri::AppHandle) -> Result<Option<String>, String> {
    let path = token_path(&app)?;
    if !path.exists() {
        return Ok(None);
    }
    let token = fs::read_to_string(&path).map_err(|err| err.to_string())?;
    let token = token.trim().to_string();
    Ok(if token.is_empty() { None } else { Some(token) })
}

#[tauri::command]
fn clear_token(app: tauri::AppHandle) -> Result<(), String> {
    let path = token_path(&app)?;
    if path.exists() {
        fs::remove_file(&path).map_err(|err| err.to_string())?;
    }
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![save_token, load_token, clear_token])
        .run(tauri::generate_context!())
        .expect("error while running NexusQuant");
}
