#![windows_subsystem = "windows"]

use std::net::TcpStream;
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use tao::dpi::LogicalSize;
use tao::event::{Event, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoopBuilder};
use tao::window::WindowBuilder;
use wry::WebViewBuilder;

const CREATE_NO_WINDOW: u32 = 0x08000000;
const PORT: u16 = 18420;

#[derive(Debug, Clone, Copy)]
enum UserEvent {
    Drag,
    Minimize,
    Maximize,
    Close,
}

fn server_responding() -> bool {
    TcpStream::connect(("127.0.0.1", PORT)).is_ok()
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

fn spawn_backend_if_needed() -> Option<Child> {
    if server_responding() {
        return None;
    }
    let dir = locate_launcher_dir();
    let server_py = dir.join("app").join("server.py");

    let child = Command::new("python")
        .arg(server_py)
        .arg("--port")
        .arg(PORT.to_string())
        .current_dir(&dir)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()
        .ok()?;

    let deadline = Instant::now() + Duration::from_secs(6);
    while Instant::now() < deadline {
        if server_responding() {
            break;
        }
        thread::sleep(Duration::from_millis(80));
    }
    Some(child)
}

fn main() -> wry::Result<()> {
    let owned_server = Arc::new(Mutex::new(spawn_backend_if_needed()));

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
        .with_url(format!("http://127.0.0.1:{PORT}/"))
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
