#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::Serialize;
use std::net::TcpListener;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

#[derive(Serialize, Clone)]
struct DaemonEndpoint {
    url: String,
    port: u16,
    token: String,
}

#[tauri::command]
fn get_daemon_endpoint(state: tauri::State<'_, DaemonEndpoint>) -> DaemonEndpoint {
    state.inner().clone()
}

struct DaemonGuard(Mutex<Option<Child>>);

impl Drop for DaemonGuard {
    fn drop(&mut self) {
        if let Ok(mut guard) = self.0.lock() {
            if let Some(mut child) = guard.take() {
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
    let daemon = Command::new("python")
        .args(["packages/vd-daemon/src/daemon.py", "--strict-port"])
        .env("VD_PORT", port.to_string())
        .env("VD_SESSION_TOKEN", &token)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .ok();

    let guard = DaemonGuard(Mutex::new(daemon));
    let endpoint = DaemonEndpoint {
        url: format!("http://127.0.0.1:{port}"),
        port,
        token,
    };
    tauri::Builder::default()
        .manage(guard)
        .manage(endpoint)
        .invoke_handler(tauri::generate_handler![get_daemon_endpoint])
        .run(tauri::generate_context!())
        .expect("error running Vajra-Dhir Tauri shell");
}
