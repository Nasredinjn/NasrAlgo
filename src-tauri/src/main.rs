#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use rand::RngCore;
use serde::{Deserialize, Serialize};
use std::{fs, net::TcpListener, path::{Path, PathBuf}, process::{Child, Command, Stdio}, sync::Mutex, time::{SystemTime, UNIX_EPOCH}};
use tauri::Manager;

struct ApiProcess(Mutex<ApiState>);
struct ApiState { child: Option<Child>, error: Option<String>, log_path: PathBuf }
struct ApiConfig { port: u16, token: String }

fn sidecar_path() -> Result<PathBuf, String> {
    // app.path().executable_dir() is not initialized yet inside setup on
    // Windows. current_exe works both for cargo run and for the NSIS install.
    let executable = std::env::current_exe().map_err(|error| format!("Impossible de localiser NasrAlgo : {error}"))?
        .parent().map(Path::to_path_buf).ok_or_else(|| "Dossier de NasrAlgo introuvable.".to_string())?;
    let packaged = executable.join("nasralgo-api.exe");
    if packaged.exists() { return Ok(packaged); }
    let development = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("binaries").join("nasralgo-api-x86_64-pc-windows-msvc.exe");
    if development.exists() { return Ok(development); }
    Err("Exécutable du service local NasrAlgo introuvable.".into())
}

fn stop_api(app: &tauri::AppHandle) {
    if let Some(mut child) = app.state::<ApiProcess>().0.lock().expect("API lock unavailable").child.take() {
        // PyInstaller's one-file launcher starts a child process after unpacking.
        // Killing only the launcher leaves the API listening on port 8000.
        #[cfg(target_os = "windows")]
        {
            let _ = Command::new("taskkill")
                .args(["/PID", &child.id().to_string(), "/T", "/F"])
                .output();
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}

fn start_api(app: &tauri::AppHandle) -> Result<(), String> {
    let path = sidecar_path()?;
    let config = app.state::<ApiConfig>();
    let process = app.state::<ApiProcess>();
    let mut state = process.0.lock().map_err(|_| "Backend lock unavailable.".to_string())?;
    if let Some(child) = state.child.as_mut() {
        match child.try_wait() {
            Ok(None) => return Ok(()),
            Ok(Some(_)) => state.child = None,
            Err(error) => return Err(format!("Cannot inspect local service: {error}")),
        }
    }
    let log = fs::OpenOptions::new().create(true).append(true).open(&state.log_path)
        .map_err(|error| format!("Cannot open backend log: {error}"))?;
    let error_log = log.try_clone().map_err(|error| format!("Cannot prepare backend log: {error}"))?;
    match Command::new(&path)
        .env("NASRALGO_API_PORT", config.port.to_string())
        .env("NASRALGO_API_TOKEN", &config.token)
        .stdout(Stdio::from(log)).stderr(Stdio::from(error_log)).spawn() {
            Ok(child) => { state.child = Some(child); state.error = None; Ok(()) },
            Err(error) => { let message = format!("Cannot start local NasrAlgo service ({path:?}): {error}"); state.error = Some(message.clone()); Err(message) }
        }
}

fn free_local_port() -> std::io::Result<u16> {
    let listener = TcpListener::bind("127.0.0.1:0")?;
    listener.local_addr().map(|address| address.port())
}

#[tauri::command]
fn api_config(config: tauri::State<ApiConfig>) -> (String, String) {
    (format!("http://127.0.0.1:{}", config.port), config.token.clone())
}

#[tauri::command]
fn api_backend_status(process: tauri::State<ApiProcess>) -> Result<(String, String), String> {
    let mut state = process.0.lock().map_err(|_| "Backend lock unavailable.".to_string())?;
    if let Some(child) = state.child.as_mut() {
        match child.try_wait() {
            Ok(None) => return Ok(("starting".into(), state.log_path.to_string_lossy().into_owned())),
            Ok(Some(status)) => { state.child = None; state.error = Some(format!("Le service local s'est arrêté ({status}).")); },
            Err(error) => state.error = Some(format!("Impossible de vérifier le service local : {error}")),
        }
    }
    Err(state.error.clone().unwrap_or_else(|| "Le service local n'est pas démarré.".into()))
}

#[tauri::command]
fn retry_api(app: tauri::AppHandle) -> Result<(), String> { start_api(&app) }

#[tauri::command]
fn open_export_folder(path: String) -> Result<(), String> {
    let directory = PathBuf::from(path);
    if !directory.is_dir() { return Err("Le dossier d'export est introuvable.".into()); }
    #[cfg(target_os = "windows")]
    {
        return Command::new("explorer.exe").arg(&directory).spawn()
            .map(|_| ()).map_err(|error| format!("Impossible d'ouvrir l'Explorateur : {error}"));
    }
    #[cfg(not(target_os = "windows"))]
    { let _ = directory; Err("Cette action est disponible sous Windows uniquement.".into()) }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct SubmissionRequest {
    class_name: String,
    group_size: u8,
    member_numbers: Vec<String>,
    source: String,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct SubmissionResult { directory: String, algo_filename: String, txt_filename: String }

fn safe_part(value: &str) -> bool {
    !value.is_empty() && value.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
}

fn open_folder(directory: &Path) -> Result<(), String> {
    #[cfg(target_os = "windows")]
    { Command::new("explorer.exe").arg(directory).spawn().map(|_| ()).map_err(|error| format!("Impossible d'ouvrir l'Explorateur : {error}")) }
    #[cfg(not(target_os = "windows"))]
    { let _ = directory; Err("Cette action est disponible sous Windows uniquement.".into()) }
}

#[tauri::command]
fn save_student_submission(app: tauri::AppHandle, request: SubmissionRequest) -> Result<SubmissionResult, String> {
    if request.source.trim().is_empty() { return Err("L'algorithme ne peut pas être vide.".into()); }
    if !(1..=3).contains(&request.group_size) || request.member_numbers.len() != request.group_size as usize {
        return Err("La composition du groupe est invalide.".into());
    }
    if !safe_part(&request.class_name) || request.member_numbers.iter().any(|number| !safe_part(number)) {
        return Err("La classe ou les numéros d'élèves contiennent des caractères non autorisés.".into());
    }
    if request.member_numbers.iter().collect::<std::collections::HashSet<_>>().len() != request.member_numbers.len() {
        return Err("Un même numéro ne peut pas apparaître plusieurs fois.".into());
    }
    let group = match request.group_size { 1 => "Monome", 2 => "Binome", _ => "Trinome" };
    let documents = app.path().document_dir().map_err(|error| format!("Dossier Documents indisponible : {error}"))?;
    let directory = documents.join("NasrAlgo_Copies").join(&request.class_name);
    fs::create_dir_all(&directory).map_err(|error| format!("Impossible de créer le dossier des copies : {error}"))?;
    let stamp = SystemTime::now().duration_since(UNIX_EPOCH).map_err(|error| error.to_string())?.as_millis();
    let base = format!("{}_{}_{}_{}", request.class_name, group, request.member_numbers.join("-"), stamp);
    let algo_filename = format!("{base}.algo");
    let txt_filename = format!("{base}.txt");
    fs::write(directory.join(&algo_filename), &request.source).map_err(|error| format!("Écriture du fichier .algo impossible : {error}"))?;
    fs::write(directory.join(&txt_filename), &request.source).map_err(|error| format!("Écriture du fichier .txt impossible : {error}"))?;
    Ok(SubmissionResult { directory: directory.to_string_lossy().into_owned(), algo_filename, txt_filename })
}

#[tauri::command]
fn open_submissions_folder(app: tauri::AppHandle) -> Result<(), String> {
    let directory = app.path().document_dir().map_err(|error| format!("Dossier Documents indisponible : {error}"))?.join("NasrAlgo_Copies");
    fs::create_dir_all(&directory).map_err(|error| format!("Impossible de créer le dossier des copies : {error}"))?;
    open_folder(&directory)
}

#[tauri::command]
fn save_algorithm(app: tauri::AppHandle, source: String) -> Result<String, String> {
    let directory = app.path().document_dir()
        .map_err(|error| format!("Dossier Documents indisponible : {error}"))?
        .join("NasrAlgo");
    fs::create_dir_all(&directory)
        .map_err(|error| format!("Impossible de créer le dossier NasrAlgo : {error}"))?;
    let stamp = SystemTime::now().duration_since(UNIX_EPOCH)
        .map_err(|error| error.to_string())?.as_millis();
    let path = directory.join(format!("algorithme_{stamp}.algo"));
    fs::write(&path, source)
        .map_err(|error| format!("Enregistrement impossible : {error}"))?;
    Ok(path.to_string_lossy().into_owned())
}

fn main() {
    tauri::Builder::default()
        .manage(ApiProcess(Mutex::new(ApiState { child: None, error: None, log_path: std::env::temp_dir().join("NasrAlgo-backend.log") })))
        .manage(ApiConfig { port: free_local_port().expect("Unable to reserve a local API port"), token: {
            let mut bytes = [0u8; 32];
            rand::rng().fill_bytes(&mut bytes);
            bytes.iter().map(|value| format!("{value:02x}")).collect()
        }})
        .invoke_handler(tauri::generate_handler![api_config, api_backend_status, retry_api, open_export_folder, save_student_submission, open_submissions_folder, save_algorithm])
        .setup(|app| {
            /* let path = sidecar_path(app.handle());
            let config = app.state::<ApiConfig>();
            let child = Command::new(&path)
                .env("NASRALGO_API_PORT", config.port.to_string())
                .env("NASRALGO_API_TOKEN", &config.token)
                .spawn()
                .unwrap_or_else(|error| panic!("Unable to start local API ({path:?}): {error}"));
            *app.state::<ApiProcess>().0.lock().expect("API lock unavailable") = Some(child); */
            // Le lancement du sidecar peut être ralenti par l'antivirus sur les
            // postes de salle. Ne jamais empêcher la fenêtre de NasrAlgo de
            // s'ouvrir dans ce cas : le frontend peut se reconnecter au service
            // local dès qu'il devient disponible.
            let _ = start_api(app.handle());
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                stop_api(window.app_handle());
            }
        })
        .build(tauri::generate_context!())
        .expect("NasrAlgo startup failed")
        .run(|app, event| {
            if matches!(event, tauri::RunEvent::Exit | tauri::RunEvent::ExitRequested { .. }) {
                stop_api(app);
            }
        })
        ;
}
