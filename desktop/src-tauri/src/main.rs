// OmniRAG desktop app: starts the bundled Ollama and the packaged backend, waits until the backend
// answers, then shows the app (served by the backend) in this window.
//
// Installed layout (Program Files\OmniRAG):      Data (shared by every user of the PC):
//   OmniRAG.exe                                   C:\ProgramData\OmniRAG\
//   backend\omnirag-backend.exe (+ frontend\, domains\)   omnifront.db, licence\, uploads\, ...
//   ollama\ollama.exe (+ lib\)                     models\  (Ollama's models)
//                                                  logs\    (launcher, backend, ollama)
//
// Both helpers run hidden, on free 127.0.0.1 ports, inside a Windows job object: when this app
// closes or crashes, Windows ends them too, so nothing is left running in the background.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use tauri::{Manager, RunEvent, Url};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const STARTUP_TIMEOUT: Duration = Duration::from_secs(120);

struct Helpers {
    children: Mutex<Vec<Child>>,
    #[cfg(windows)]
    _job: Option<win32job::Job>,
}

fn data_dir() -> PathBuf {
    let base = std::env::var("PROGRAMDATA").unwrap_or_else(|_| "C:\\ProgramData".into());
    PathBuf::from(base).join("OmniRAG")
}

/// Now as "2026-11-06 09:41:07 UTC" (no date library needed for one log line).
fn timestamp() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    utc(secs)
}

fn utc(secs: i64) -> String {
    let (days, rest) = (secs.div_euclid(86_400), secs.rem_euclid(86_400));
    // Days since 1970-01-01 to a calendar date (Howard Hinnant's civil_from_days).
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = yoe + era * 400 + if month <= 2 { 1 } else { 0 };
    format!("{year:04}-{month:02}-{day:02} {:02}:{:02}:{:02} UTC", rest / 3600, rest % 3600 / 60, rest % 60)
}

fn log(line: &str) {
    let dir = data_dir().join("logs");
    let _ = fs::create_dir_all(&dir);
    if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(dir.join("launcher.log")) {
        let _ = writeln!(f, "{} {}", timestamp(), line);
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn utc_dates_are_right_including_leap_days() {
        assert_eq!(super::utc(0), "1970-01-01 00:00:00 UTC");
        assert_eq!(super::utc(951_782_400), "2000-02-29 00:00:00 UTC");
        assert_eq!(super::utc(1_793_945_409), "2026-11-06 06:10:09 UTC");
        assert_eq!(super::utc(4_107_542_399), "2100-02-28 23:59:59 UTC");
        assert!(super::timestamp().ends_with(" UTC"));
    }
}

fn log_file(name: &str) -> Stdio {
    let dir = data_dir().join("logs");
    let _ = fs::create_dir_all(&dir);
    match OpenOptions::new().create(true).append(true).open(dir.join(name)) {
        Ok(f) => Stdio::from(f),
        Err(_) => Stdio::null(),
    }
}

fn free_port() -> std::io::Result<u16> {
    Ok(TcpListener::bind(("127.0.0.1", 0))?.local_addr()?.port())
}

fn spawn(exe: &Path, args: &[&str], envs: &[(&str, String)], log_name: &str) -> std::io::Result<Child> {
    let mut cmd = Command::new(exe);
    cmd.args(args)
        .current_dir(exe.parent().unwrap_or(Path::new(".")))
        .stdin(Stdio::null())
        .stdout(log_file(log_name))
        .stderr(log_file(log_name));
    for (k, v) in envs {
        cmd.env(k, v);
    }
    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);
    cmd.spawn()
}

/// True once GET /health on the backend answers 200.
fn healthy(port: u16) -> bool {
    let Ok(mut s) = TcpStream::connect_timeout(&([127, 0, 0, 1], port).into(), Duration::from_secs(2)) else {
        return false;
    };
    let _ = s.set_read_timeout(Some(Duration::from_secs(2)));
    if s.write_all(b"GET /health HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n").is_err() {
        return false;
    }
    let mut buf = [0u8; 64];
    matches!(s.read(&mut buf), Ok(n) if n > 12 && buf[..n].windows(3).any(|w| w == b"200"))
}

#[cfg(windows)]
fn kill_on_close_job() -> Option<win32job::Job> {
    let job = win32job::Job::create().ok()?;
    let mut info = job.query_extended_limit_info().ok()?;
    info.limit_kill_on_job_close();
    job.set_extended_limit_info(&mut info).ok()?;
    Some(job)
}

fn start_helpers(resources: &Path) -> Result<(Helpers, u16), String> {
    let data = data_dir();
    let models = data.join("models");
    let _ = fs::create_dir_all(&models);

    let backend_exe = resources.join("backend").join("omnirag-backend.exe");
    let ollama_exe = resources.join("ollama").join("ollama.exe");
    for exe in [&backend_exe, &ollama_exe] {
        if !exe.is_file() {
            return Err(format!("A program file is missing ({}). Please reinstall OmniRAG.", exe.display()));
        }
    }

    let ollama_port = free_port().map_err(|e| format!("No free local port for the model engine: {e}"))?;
    let backend_port = free_port().map_err(|e| format!("No free local port for OmniRAG: {e}"))?;
    let ollama_host = format!("127.0.0.1:{ollama_port}");
    let models_str = models.to_string_lossy().to_string();
    log(&format!("starting ollama on {ollama_port}, backend on {backend_port}"));

    #[cfg(windows)]
    let job = kill_on_close_job();

    let ollama = spawn(
        &ollama_exe,
        &["serve"],
        &[("OLLAMA_HOST", ollama_host.clone()), ("OLLAMA_MODELS", models_str.clone())],
        "ollama.log",
    )
    .map_err(|e| format!("The model engine couldn't start: {e}"))?;
    let port_arg = backend_port.to_string();
    let backend = spawn(
        &backend_exe,
        &["--port", &port_arg],
        &[
            ("OMNI_OLLAMA_HOST", format!("http://{ollama_host}")),
            ("OLLAMA_MODELS", models_str),
        ],
        "backend.log",
    )
    .map_err(|e| format!("OmniRAG's engine couldn't start: {e}"))?;

    #[cfg(windows)]
    if let Some(job) = &job {
        use std::os::windows::io::AsRawHandle;
        for child in [&ollama, &backend] {
            if let Err(e) = job.assign_process(child.as_raw_handle() as isize) {
                log(&format!("couldn't add a helper to the job: {e:?}"));
            }
        }
    }

    Ok((
        Helpers {
            children: Mutex::new(vec![ollama, backend]),
            #[cfg(windows)]
            _job: job,
        },
        backend_port,
    ))
}

fn stop_helpers(app: &tauri::AppHandle) {
    if let Some(helpers) = app.try_state::<Helpers>() {
        if let Ok(mut children) = helpers.children.lock() {
            for child in children.iter_mut() {
                let _ = child.kill();
            }
        }
    }
}

fn show_error(app: &tauri::AppHandle, message: &str) {
    log(&format!("error: {message}"));
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.eval(&format!("window.showError({})", serde_json::to_string(message).unwrap_or_default()));
    }
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            // Opening OmniRAG again brings the running window to the front.
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .setup(|app| {
            let handle = app.handle().clone();
            let resources = app.path().resource_dir()?;
            match start_helpers(&resources) {
                Ok((helpers, port)) => {
                    app.manage(helpers);
                    thread::spawn(move || {
                        let started = Instant::now();
                        while started.elapsed() < STARTUP_TIMEOUT {
                            if healthy(port) {
                                log(&format!("backend ready after {:?}", started.elapsed()));
                                let url = Url::parse(&format!("http://127.0.0.1:{port}/")).expect("valid url");
                                if let Some(window) = handle.get_webview_window("main") {
                                    let _ = window.navigate(url);
                                }
                                return;
                            }
                            thread::sleep(Duration::from_millis(400));
                        }
                        show_error(&handle, "The local engine didn't start in time. Close OmniRAG and open it again; if it keeps happening, contact support with the files in C:\\ProgramData\\OmniRAG\\logs.");
                    });
                }
                Err(message) => show_error(&handle, &message),
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building OmniRAG");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            stop_helpers(handle);
        }
    });
}

