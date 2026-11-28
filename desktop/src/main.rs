#![cfg_attr(windows, windows_subsystem = "windows")]

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
#[cfg(windows)]
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use tao::dpi::LogicalSize;
use tao::event::{Event, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoopBuilder};
use tao::window::WindowBuilder;
use wry::WebViewBuilder;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x08000000;
const DEFAULT_PORT: u16 = 18420;

#[derive(Debug, Clone, Copy)]
enum UserEvent {
    Drag,
    Minimize,
    Maximize,
    Close,
}

fn parse_port(raw: &str) -> Option<u16> {
    match raw.trim().parse::<u16>() {
        Ok(p) if p > 0 => Some(p),
        _ => None,
    }
}

/// Port precedence: `--port N` / `--port=N` argument, then `VICEDECK_PORT`, then 18420.
fn resolve_port() -> u16 {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut i = 0;
    while i < args.len() {
        let a = &args[i];
        if a == "--port" {
            if let Some(p) = args.get(i + 1).and_then(|v| parse_port(v)) {
                return p;
            }
        } else if let Some(v) = a.strip_prefix("--port=") {
            if let Some(p) = parse_port(v) {
                return p;
            }
        }
        i += 1;
    }
    std::env::var("VICEDECK_PORT")
        .ok()
        .and_then(|v| parse_port(&v))
        .unwrap_or(DEFAULT_PORT)
}

/// True only when the HTTP response body is JSON reporting `"ok": true`.
fn health_body_ok(response: &str) -> bool {
    let mut parts = response.splitn(2, "\r\n\r\n");
    let head = parts.next().unwrap_or("");
    let body = parts.next().unwrap_or("");
    let status_ok = head
        .lines()
        .next()
        .map(|l| l.split_whitespace().nth(1) == Some("200"))
        .unwrap_or(false);
    if !status_ok {
        return false;
    }
    let compact: String = body.chars().filter(|c| !c.is_whitespace()).collect();
    compact.starts_with('{') && compact.contains("\"ok\":true")
}

/// Simple HTTP/1.0 GET /api/health over a raw TcpStream (no extra crates).
fn server_responding(port: u16) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let mut stream = match TcpStream::connect_timeout(&addr, Duration::from_millis(400)) {
        Ok(s) => s,
        Err(_) => return false,
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(1500)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(800)));
    let req = format!(
        "GET /api/health HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\nAccept: application/json\r\nConnection: close\r\n\r\n"
    );
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut buf = Vec::with_capacity(1024);
    let _ = stream.take(64 * 1024).read_to_end(&mut buf);
    health_body_ok(&String::from_utf8_lossy(&buf))
}

fn locate_launcher_dir() -> PathBuf {
    if let Ok(exe) = std::env::current_exe() {
        let mut cur = exe.parent();
        for _ in 0..4 {
            if let Some(dir) = cur {
                if dir.join("app").join("server.py").exists() {
                    return dir.to_path_buf();
                }
                if dir.join("ViceDeck").join("server.py").exists() {
                    return dir.join("ViceDeck");
                }
                cur = dir.parent();
            }
        }
    }
    std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
}

fn spawn_python(program: &str, pre_args: &[&str], server_py: &Path, dir: &Path, port: u16) -> Option<Child> {
    let mut cmd = Command::new(program);
    cmd.args(pre_args)
        .arg(server_py)
        .arg("--port")
        .arg(port.to_string())
        .current_dir(dir)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);
    cmd.spawn().ok()
}

fn spawn_backend_if_needed(port: u16) -> Option<Child> {
    if server_responding(port) {
        return None;
    }
    let dir = locate_launcher_dir();
    let server_py = dir.join("app").join("server.py");

    // Prefer the Windows "py -3" launcher, then a plain "python" (python3 on other OSes).
    let candidates: &[(&str, &[&str])] = if cfg!(windows) {
        &[("py", &["-3"]), ("python", &[])]
    } else {
        &[("python3", &[]), ("python", &[])]
    };
    for (program, pre_args) in candidates {
        let mut child = match spawn_python(program, pre_args, &server_py, &dir, port) {
            Some(c) => c,
            None => continue,
        };
        let deadline = Instant::now() + Duration::from_secs(12);
        while Instant::now() < deadline {
            if server_responding(port) {
                return Some(child);
            }
            // Interpreter exited early (e.g. "py" present but no Python 3): try the next one.
            if let Ok(Some(_)) = child.try_wait() {
                break;
            }
            thread::sleep(Duration::from_millis(100));
        }
        if let Ok(None) = child.try_wait() {
            // Still starting up slowly: keep it and let the webview retry.
            return Some(child);
        }
    }
    None
}

fn main() -> wry::Result<()> {
    let port = resolve_port();
    let owned_server = Arc::new(Mutex::new(spawn_backend_if_needed(port)));

    let event_loop = EventLoopBuilder::<UserEvent>::with_user_event().build();
    let proxy = event_loop.create_proxy();

    let window = WindowBuilder::new()
        .with_title("ViceDeck")
        .with_decorations(false)
        .with_resizable(true)
        .with_inner_size(LogicalSize::new(1280.0, 820.0))
        .with_min_inner_size(LogicalSize::new(1040.0, 680.0))
        .build(&event_loop)
        .expect("failed to create ViceDeck window");

    let data_dir = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(locate_launcher_dir)
        .join("ViceDeck")
        .join("WebView2");
    let _ = std::fs::create_dir_all(&data_dir);
    let mut web_context = wry::WebContext::new(Some(data_dir));

    let webview = WebViewBuilder::with_web_context(&mut web_context)
        .with_url(format!("http://127.0.0.1:{port}/"))
        .with_ipc_handler(move |req| {
            let ev = match req.body().as_str() {
                "win:drag" => Some(UserEvent::Drag),
                "win:minimize" => Some(UserEvent::Minimize),
                "win:maximize" => Some(UserEvent::Maximize),
                "win:close" => Some(UserEvent::Close),
                _ => None,
            };
            if let Some(e) = ev {
                let _ = proxy.send_event(e);
            }
        })
        .build(&window)?;

    event_loop.run(move |event, _, control_flow| {
        *control_flow = ControlFlow::Wait;
        let _ = &webview;
        match event {
            Event::UserEvent(UserEvent::Drag) => {
                let _ = window.drag_window();
            }
            Event::UserEvent(UserEvent::Minimize) => {
                window.set_minimized(true);
            }
            Event::UserEvent(UserEvent::Maximize) => {
                window.set_maximized(!window.is_maximized());
            }
            Event::UserEvent(UserEvent::Close)
            | Event::WindowEvent {
                event: WindowEvent::CloseRequested,
                ..
            } => {
                if let Ok(mut guard) = owned_server.lock() {
                    if let Some(mut child) = guard.take() {
                        let _ = child.kill();
                    }
                }
                *control_flow = ControlFlow::Exit;
            }
            _ => {}
        }
    });
}
