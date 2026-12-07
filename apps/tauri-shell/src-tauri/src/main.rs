#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::Serialize;
use std::net::TcpListener;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

#[derive(Serialize, Clone)]
struct DaemonBootstrap {
    url: String,
    port: u16,
    exchange_url: String,
    http_only_cookie: bool,
}

#[tauri::command]
fn get_daemon_bootstrap(state: tauri::State<'_, BootstrapState>) -> DaemonBootstrap {
    // Never expose raw VD_SESSION_TOKEN to renderer JS; renderer POSTs one-time nonce to /api/v1/auth/exchange
    let nonce = state.nonce.lock().map(|mut g| g.take()).ok().flatten().unwrap_or_default();
    DaemonBootstrap {
        url: state.url.clone(),
        port: state.port,
        exchange_url: format!("{}/api/v1/auth/exchange?code={}", state.url, nonce),
        http_only_cookie: true,
    }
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
        .invoke_handler(tauri::generate_handler![get_daemon_bootstrap])
        .run(tauri::generate_context!())
        .expect("error running Vajra-Dhir Tauri shell");
}
