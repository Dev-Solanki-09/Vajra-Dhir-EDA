#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use portable_pty::{native_pty_system, CommandBuilder, MasterPty, PtySize};
use serde::Serialize;
use std::collections::HashMap;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};

#[derive(Serialize, Clone)]
struct DaemonBootstrap {
    url: String,
    port: u16,
    exchange_url: String,
    http_only_cookie: bool,
}

#[derive(Serialize, Clone, Debug, PartialEq, Eq)]
struct PtyOutput {
    session_id: String,
    data: String,
}

struct PtySession {
    master: Box<dyn MasterPty + Send>,
    writer: Box<dyn Write + Send>,
    #[allow(dead_code)]
    child: Box<dyn portable_pty::Child + Send + Sync>,
    #[cfg(windows)]
    job_handle: isize,
}

#[cfg(windows)]
impl Drop for PtySession {
    fn drop(&mut self) {
        if self.job_handle != 0 {
            unsafe {
                windows_sys::Win32::Foundation::CloseHandle(self.job_handle as _);
            }
            self.job_handle = 0;
        }
    }
}

#[derive(Default)]
struct PtyManager {
    sessions: Arc<Mutex<HashMap<String, PtySession>>>,
}

#[cfg(windows)]
fn attach_kill_on_close_job(child_pid: Option<u32>) -> isize {
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };
    use windows_sys::Win32::System::Threading::{OpenProcess, PROCESS_SET_QUOTA, PROCESS_TERMINATE};

    let Some(pid) = child_pid else {
        return 0;
    };
    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job.is_null() {
            return 0;
        }
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        let ok = SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const _,
            std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        );
        if ok != 0 {
            let proc_handle = OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, 0, pid);
            if !proc_handle.is_null() {
                let _ = AssignProcessToJobObject(job, proc_handle);
                windows_sys::Win32::Foundation::CloseHandle(proc_handle);
            }
        }
        job as isize
    }
}

#[cfg(unix)]
#[allow(dead_code)]
fn cleanup_unix_pty_child(child: &mut Box<dyn portable_pty::Child + Send + Sync>) {
    let _ = child.kill();
}

fn jail_workspace_dir(requested: Option<&str>, root: &Path) -> Result<PathBuf, String> {
    let canon_root = root
        .canonicalize()
        .unwrap_or_else(|_| root.to_path_buf());
    let cand = match requested {
        Some(raw) if !raw.trim().is_empty() => {
            let p = Path::new(raw);
            if p.is_absolute() {
                p.to_path_buf()
            } else {
                canon_root.join(p)
            }
        }
        _ => return Ok(canon_root),
    };
    let canon_cand = cand
        .canonicalize()
        .map_err(|e| format!("Invalid PTY cwd '{}': {e}", cand.display()))?;
    if !canon_cand.starts_with(&canon_root) {
        return Err(format!(
            "WORKSPACE_JAIL_VIOLATION: '{}' escapes '{}'",
            canon_cand.display(),
            canon_root.display()
        ));
    }
    Ok(canon_cand)
}

#[tauri::command]
fn get_daemon_bootstrap(state: tauri::State<'_, BootstrapState>) -> DaemonBootstrap {
    let nonce = state.nonce.lock().map(|mut g| g.take()).ok().flatten().unwrap_or_default();
    DaemonBootstrap {
        url: state.url.clone(),
        port: state.port,
        exchange_url: format!("{}/api/v1/auth/exchange?code={}", state.url, nonce),
        http_only_cookie: true,
    }
}

#[tauri::command]
fn spawn_pty_channel(
    on_output: tauri::ipc::Channel<PtyOutput>,
    cols: u16,
    rows: u16,
    cwd: Option<String>,
    state: tauri::State<'_, PtyManager>,
) -> Result<String, String> {
    let root = std::env::current_dir().map_err(|e| format!("cwd error: {e}"))?;
    let jailed_cwd = jail_workspace_dir(cwd.as_deref(), &root)?;

    let pty_system = native_pty_system();
    let pair = pty_system
        .openpty(PtySize {
            rows: rows.max(10),
            cols: cols.max(40),
            pixel_width: 0,
            pixel_height: 0,
        })
        .map_err(|e| format!("openpty failed: {e}"))?;

    #[cfg(windows)]
    let mut cmd = {
        let mut c = CommandBuilder::new("cmd.exe");
        c.args(["/K", "chcp 65001>nul"]);
        c
    };
    #[cfg(unix)]
    let mut cmd = {
        let shell = std::env::var("SHELL").unwrap_or_else(|_| "/bin/sh".to_string());
        CommandBuilder::new(shell)
    };
    cmd.cwd(jailed_cwd);
    cmd.env("PYTHONIOENCODING", "utf-8");

    let child = pair
        .slave
        .spawn_command(cmd)
        .map_err(|e| format!("spawn_command failed: {e}"))?;
    drop(pair.slave);

    #[cfg(windows)]
    let job_handle = attach_kill_on_close_job(child.process_id());

    let mut reader = pair
        .master
        .try_clone_reader()
        .map_err(|e| format!("PTY reader clone failed: {e}"))?;
    let writer = pair
        .master
        .take_writer()
        .map_err(|e| format!("PTY writer take failed: {e}"))?;

    let session_id = format!("pty-{}", mint_token());
    let sid_thread = session_id.clone();
    {
        let mut guard = state
            .sessions
            .lock()
            .map_err(|_| "PTY session lock poisoned".to_string())?;
        guard.insert(
            session_id.clone(),
            PtySession {
                master: pair.master,
                writer,
                child,
                #[cfg(windows)]
                job_handle,
            },
        );
    }

    std::thread::spawn(move || {
        let mut buf = [0u8; 4096];
        while let Ok(n) = reader.read(&mut buf) {
            if n == 0 {
                break;
            }
            let text = String::from_utf8_lossy(&buf[..n]).to_string();
            if on_output
                .send(PtyOutput {
                    session_id: sid_thread.clone(),
                    data: text,
                })
                .is_err()
            {
                break;
            }
        }
    });

    Ok(session_id)
}

#[tauri::command]
fn write_pty_channel(
    session_id: String,
    data: String,
    state: tauri::State<'_, PtyManager>,
) -> Result<(), String> {
    let mut guard = state
        .sessions
        .lock()
        .map_err(|_| "PTY session lock poisoned".to_string())?;
    let session = guard
        .get_mut(&session_id)
        .ok_or_else(|| format!("Unknown PTY session '{session_id}'"))?;
    session
        .writer
        .write_all(data.as_bytes())
        .and_then(|_| session.writer.flush())
        .map_err(|e| format!("PTY write failed: {e}"))
}

#[tauri::command]
fn resize_pty_channel(
    session_id: String,
    cols: u16,
    rows: u16,
    state: tauri::State<'_, PtyManager>,
) -> Result<(), String> {
    let guard = state
        .sessions
        .lock()
        .map_err(|_| "PTY session lock poisoned".to_string())?;
    let session = guard
        .get(&session_id)
        .ok_or_else(|| format!("Unknown PTY session '{session_id}'"))?;
    session
        .master
        .resize(PtySize {
            rows: rows.max(10),
            cols: cols.max(40),
            pixel_width: 0,
            pixel_height: 0,
        })
        .map_err(|e| format!("PTY resize failed: {e}"))
}

fn validate_external_cad_tool(tool: &str) -> Result<&'static str, String> {
    match tool.trim().to_ascii_lowercase().as_str() {
        "kicad" | "pcbnew" => Ok("kicad"),
        "freecad" => Ok("freecad"),
        other => Err(format!("Unsupported external CAD tool '{other}' (expected 'kicad' or 'freecad')")),
    }
}

#[tauri::command]
fn launch_external_cad_synced(tool: String, project_path: String) -> Result<String, String> {
    let canonical_tool = validate_external_cad_tool(&tool)?;
    let target = PathBuf::from(&project_path);
    if !target.exists() {
        return Err(format!("Project path does not exist: {}", target.display()));
    }
    let exe = match canonical_tool {
        "kicad" => std::env::var("KICAD_APP_BIN").unwrap_or_else(|_| "kicad".to_string()),
        _ => std::env::var("FREECAD_APP_BIN").unwrap_or_else(|_| "freecad".to_string()),
    };
    Command::new(&exe)
        .arg(&target)
        .env("VD_THEME", "silicon-darkroom-matte-charcoal")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map(|child| format!("launched:{canonical_tool}:pid={}", child.id()))
        .map_err(|e| format!("Failed to launch {canonical_tool} ({exe}): {e}"))
}

struct BootstrapState {
    url: String,
    port: u16,
    nonce: Mutex<Option<String>>,
}

struct DaemonGuard(Mutex<Option<Child>>);

impl Drop for DaemonGuard {
    fn drop(&mut self) {
        if let Ok(mut guard) = self.0.lock() {
            if let Some(mut child) = guard.take() {
                #[cfg(windows)]
                {
                    let pid = child.id().to_string();
                    let _ = Command::new("taskkill").args(["/PID", &pid, "/T", "/F"]).status();
                }
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

fn find_free_loopback_port() -> u16 {
    TcpListener::bind("127.0.0.1:0")
        .and_then(|s| s.local_addr())
        .map(|a| a.port())
        .unwrap_or(41900)
}

fn mint_token() -> String {
    use rand::RngCore;
    let mut bytes = [0u8; 24];
    rand::thread_rng().fill_bytes(&mut bytes);
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn main() {
    let port = find_free_loopback_port();
    let token = mint_token();
    let bootstrap_nonce = mint_token();
    let daemon = Command::new("python")
        .args(["packages/vd-daemon/src/daemon.py", "--strict-port"])
        .env("VD_PORT", port.to_string())
        .env("VD_SESSION_TOKEN", &token)
        .env("VD_BOOTSTRAP_NONCE", &bootstrap_nonce)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .ok();

    let guard = DaemonGuard(Mutex::new(daemon));
    let bootstrap = BootstrapState {
        url: format!("http://127.0.0.1:{port}"),
        port,
        nonce: Mutex::new(Some(bootstrap_nonce)),
    };
    tauri::Builder::default()
        .manage(guard)
        .manage(bootstrap)
        .manage(PtyManager::default())
        .invoke_handler(tauri::generate_handler![
            get_daemon_bootstrap,
            spawn_pty_channel,
            write_pty_channel,
            resize_pty_channel,
            launch_external_cad_synced,
        ])
        .run(tauri::generate_context!())
        .expect("error running Vajra-Dhir Tauri shell");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_workspace_jail_blocks_parent_traversal() {
        let root = std::env::current_dir().unwrap();
        assert!(jail_workspace_dir(None, &root).is_ok());
        let escaped = root.parent().unwrap().to_string_lossy().to_string();
        let err = jail_workspace_dir(Some(&escaped), &root).unwrap_err();
        assert!(err.contains("WORKSPACE_JAIL_VIOLATION"));
    }

    #[test]
    fn test_cad_tool_validation_and_pty_output_json() {
        assert_eq!(validate_external_cad_tool("KiCad").unwrap(), "kicad");
        assert_eq!(validate_external_cad_tool("freecad").unwrap(), "freecad");
        assert!(validate_external_cad_tool("unknown_cad").is_err());

        let out = PtyOutput {
            session_id: "pty-1".to_string(),
            data: "hello".to_string(),
        };
        let raw = serde_json::to_string(&out).unwrap();
        assert!(raw.contains("\"session_id\":\"pty-1\""));
    }
}
