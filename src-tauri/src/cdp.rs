//! Microsoft Edge finder, anti-sync-modal launcher, and Chrome DevTools Protocol client.

use serde_json::{json, Value};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Child, Command};
use std::time::{Duration, Instant};
use tungstenite::Message;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

pub fn find_edge_path() -> Option<PathBuf> {
    let candidates = [
        std::env::var_os("ProgramFiles(x86)")
            .map(|p| PathBuf::from(p).join(r"Microsoft\Edge\Application\msedge.exe")),
        std::env::var_os("ProgramFiles")
            .map(|p| PathBuf::from(p).join(r"Microsoft\Edge\Application\msedge.exe")),
        std::env::var_os("LOCALAPPDATA")
            .map(|p| PathBuf::from(p).join(r"Microsoft\Edge\Application\msedge.exe")),
    ];
    candidates.into_iter().flatten().find(|p| p.exists())
}

pub fn find_free_port(start: u16, end: u16) -> Option<u16> {
    for port in start..=end {
        if TcpListener::bind(("127.0.0.1", port)).is_ok() {
            return Some(port);
        }
    }
    None
}

pub fn list_targets(port: u16) -> Result<Vec<Value>, String> {
    let url = format!("http://127.0.0.1:{port}/json");
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(3))
        .build()
        .map_err(|e| e.to_string())?;
    let resp = client.get(&url).send().map_err(|e| e.to_string())?;
    let list: Vec<Value> = resp.json().map_err(|e| e.to_string())?;
    Ok(list)
}

pub fn cdp_call(port: u16, method: &str, params: Value, timeout: Duration) -> Result<Value, String> {
    let targets = list_targets(port)?;
    let pages: Vec<&Value> = targets
        .iter()
        .filter(|t| {
            t.get("type").and_then(|v| v.as_str()) == Some("page")
                && t.get("webSocketDebuggerUrl")
                    .and_then(|v| v.as_str())
                    .is_some()
        })
        .collect();

    let preferred = pages.iter().copied().find(|t| {
        let u = t.get("url").and_then(|v| v.as_str()).unwrap_or("");
        u.starts_with("http://") || u.starts_with("https://") || u.starts_with("file://")
    });
    let chosen = preferred.or_else(|| pages.first().copied()).ok_or_else(|| {
        "没有可调试的页面".to_string()
    })?;
    let ws_url = chosen
        .get("webSocketDebuggerUrl")
        .and_then(|v| v.as_str())
        .ok_or_else(|| "缺少 webSocketDebuggerUrl".to_string())?;

    let (mut socket, _) = tungstenite::connect(ws_url).map_err(|e| format!("CDP 连接失败：{e}"))?;
    let payload = json!({
        "id": 1,
        "method": method,
        "params": params,
    });
    socket
        .send(Message::Text(payload.to_string().into()))
        .map_err(|e| format!("CDP 发送失败：{e}"))?;

    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline {
        match socket.read() {
            Ok(Message::Text(txt)) => {
                if let Ok(msg) = serde_json::from_str::<Value>(&txt) {
                    if msg.get("id").and_then(|v| v.as_i64()) == Some(1) {
                        if let Some(err) = msg.get("error") {
                            return Err(err.to_string());
                        }
                        return Ok(msg.get("result").cloned().unwrap_or_else(|| json!({})));
                    }
                }
            }
            Ok(Message::Close(_)) => break,
            Ok(_) => continue,
            Err(e) => return Err(format!("CDP 读取失败：{e}")),
        }
    }
    Err("CDP 调用超时".to_string())
}

pub fn spawn_clean_edge_window(
    profile_dir: &Path,
    port: u16,
    target_url: &str,
    headless: bool,
) -> Result<Child, String> {
    let edge = find_edge_path().ok_or_else(|| "找不到 Microsoft Edge".to_string())?;
    let mut cmd = Command::new(edge);
    cmd.arg(format!("--user-data-dir={}", profile_dir.display()))
        .arg("--no-first-run")
        .arg("--no-default-browser-check")
        .arg("--disable-sync")
        .arg("--disable-extensions")
        .arg("--disable-component-extensions-with-background-pages")
        .arg("--disable-features=msImplicitSignIn,msAccountConsistency,msEdgeAccountConsistency,msEdgeSync,msEdgeOnRamp")
        .arg("--no-service-autorun")
        .arg(format!("--remote-debugging-port={port}"));

    if headless {
        cmd.arg("--headless=new").arg("--disable-gpu");
        #[cfg(windows)]
        {
            const CREATE_NO_WINDOW: u32 = 0x08000000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }
    } else {
        cmd.arg("--new-window").arg("--window-size=980,760");
    }

    cmd.arg(target_url);
    cmd.spawn().map_err(|e| format!("启动 Edge 失败：{e}"))
}

pub fn shutdown_edge(child: &mut Child, port: u16) {
    let _ = cdp_call(port, "Browser.close", json!({}), Duration::from_secs(2));
    std::thread::sleep(Duration::from_millis(250));
    match child.try_wait() {
        Ok(Some(_)) => {}
        _ => {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}
