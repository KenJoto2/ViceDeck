import argparse
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
ICON_PATH = ROOT / "ui" / "assets" / "tray-icon.ico"


def server_up(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.0) as r:
            return r.status == 200
    except Exception:
        return False


def ensure_server(port: int, dev: bool) -> subprocess.Popen[bytes] | None:
    if server_up(port):
        return None
    env = os.environ.copy()
    if dev:
        env["VICEDECK_DEV"] = "1"
    args = [sys.executable, str(APP_DIR / "server.py"), "--port", str(port)]
    if dev:
        args.append("--dev")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(args, cwd=str(ROOT), env=env, creationflags=flags)
    for _ in range(40):
        if server_up(port):
            break
        time.sleep(0.2)
    return proc


def _apply_win_icon(hwnd: int) -> None:
    if os.name != "nt" or not ICON_PATH.is_file() or not hwnd:
        return
    try:
        u32 = ctypes.windll.user32
        hicon = u32.LoadImageW(None, str(ICON_PATH), 1, 0, 0, 0x0010 | 0x0040)
        if hicon:
            u32.SendMessageW(hwnd, 0x0080, 0, hicon)
            u32.SendMessageW(hwnd, 0x0080, 1, hicon)
    except Exception:
        pass


def _load_app_prefs() -> dict:
    prefs = {
        "window_mode": "auto",
        "auto_open_browser": True,
        "close_launcher_on_play": False,
    }
    cfg = ROOT / "config.json"
    if cfg.is_file():
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
            ap = data.get("app_prefs")
            if not isinstance(ap, dict):
                ap = {}
            mode = str(ap.get("window_mode", "auto")).lower()
            if mode in {"auto", "browser", "tray"}:
                prefs["window_mode"] = mode
            if "auto_open_browser" in ap:
                prefs["auto_open_browser"] = bool(ap["auto_open_browser"])
            if "close_launcher_on_play" in ap:
                prefs["close_launcher_on_play"] = bool(ap["close_launcher_on_play"])
            elif "close_launcher_on_play" in data:
                prefs["close_launcher_on_play"] = bool(data["close_launcher_on_play"])
        except Exception:
            pass
    return prefs


def _shutdown_backend(port: int, owned_proc: subprocess.Popen[bytes] | None) -> None:
    if owned_proc and owned_proc.poll() is None:
        owned_proc.terminate()
        return
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/shutdown",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=1.5):
            pass
    except Exception:
        pass


def launch_pywebview(port: int, owned_proc: subprocess.Popen[bytes] | None) -> bool:
    try:
        import webview  # type: ignore
    except ImportError:
        return False

    class WinApi:
        def __init__(self) -> None:
            self._win = None
            self._max = False
            self._hwnd = 0

        def bind(self, w) -> None:
            self._win = w

        def set_hwnd(self, hwnd: int) -> None:
            self._hwnd = int(hwnd or 0)

        def drag(self) -> None:
            if os.name != "nt":
                return
            try:
                u32 = ctypes.windll.user32
                if not self._hwnd or not u32.IsWindow(self._hwnd):
                    self._hwnd = int(u32.FindWindowW(None, "ViceDeck") or 0)
                if self._hwnd:
                    u32.ReleaseCapture()
                    u32.SendMessageW(self._hwnd, 0x00A1, 2, 0)
            except Exception:
                pass

        def minimize(self) -> None:
            if self._win:
                self._win.minimize()

        def maximize(self) -> None:
            if not self._win:
                return
            if self._max:
                self._win.restore()
            else:
                self._win.maximize()
            self._max = not self._max

        def close(self) -> None:
            if self._win:
                self._win.destroy()

    api = WinApi()
    win = webview.create_window(
        "ViceDeck",
        f"http://127.0.0.1:{port}/",
        width=1280,
        height=820,
        min_size=(1040, 680),
        frameless=True,
        easy_drag=False,
        background_color="#18191e",
        js_api=api,
    )
    api.bind(win)

    def _on_loaded() -> None:
        if os.name == "nt":
            hwnd = ctypes.windll.user32.FindWindowW(None, "ViceDeck")
            api.set_hwnd(hwnd)
            _apply_win_icon(hwnd)

    try:
        webview.start(func=_on_loaded)
    finally:
        _shutdown_backend(port, owned_proc)
    return True


def launch_tkinter_host(
    port: int,
    owned_proc: subprocess.Popen[bytes] | None,
    force_browser: bool = False,
) -> None:
    import tkinter as tk
    from tkinter import messagebox

    prefs = _load_app_prefs()

    root = tk.Tk()
    root.title("ViceDeck")
    root.geometry("540x360")
    root.configure(bg="#18191e")
    root.resizable(False, False)
    if ICON_PATH.is_file():
        try:
            root.iconbitmap(str(ICON_PATH))
        except Exception:
            pass

    top_bar = tk.Frame(root, bg="#8b5cf6", height=3)
    top_bar.pack(fill="x")

    head = tk.Frame(root, bg="#202229", padx=18, pady=14)
    head.pack(fill="x")
    tk.Label(head, text="ViceDeck", fg="#f2f5fa", bg="#202229", font=("Segoe UI", 16, "bold")).pack(side="left")
    tk.Label(head, text="RUNTIME HUB · NATIVE HOST", fg="#e85d99", bg="#202229", font=("Segoe UI", 9, "bold")).pack(side="right", pady=4)

    body = tk.Frame(root, bg="#18191e", padx=20, pady=16)
    body.pack(fill="both", expand=True)

    status_var = tk.StringVar(value=f"Connected on http://127.0.0.1:{port}/")
    hw_var = tk.StringVar(value="Inspecting GPU & memory...")
    play_var = tk.StringVar(value="▶ Launch Miami Simulator")

    tk.Label(body, textvariable=status_var, fg="#6ef097", bg="#18191e", font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", pady=(0, 4))
    tk.Label(body, textvariable=hw_var, fg="#b4bccb", bg="#18191e", font=("Segoe UI", 9), anchor="w").pack(fill="x", pady=(0, 14))

    def _api(path: str, method: str = "GET", payload: dict | None = None) -> dict:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def open_browser() -> None:
        webbrowser.open(f"http://127.0.0.1:{port}/")

    def toggle_play() -> None:
        try:
            st = _api("/api/health")
            if st.get("status") == "RUNNING":
                _api("/api/stop", "POST", {})
            else:
                res = _api("/api/play", "POST", {})
                if not res.get("ok"):
                    messagebox.showinfo("ViceDeck", res.get("error", "Configure executable in Settings first."))
        except Exception as exc:
            messagebox.showerror("ViceDeck", str(exc))

    def install_pywebview() -> None:
        status_var.set("Installing pywebview embedded window package...")
        root.update_idletasks()
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", "pywebview"], creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            messagebox.showinfo("ViceDeck", "Installed pywebview! Restart ViceDeck for the frameless embedded window.")
        except Exception as exc:
            messagebox.showerror("ViceDeck", f"Install failed: {exc}")

    btn_style = {"font": ("Segoe UI", 10, "bold"), "bd": 0, "padx": 14, "pady": 9, "cursor": "hand2"}
    tk.Button(body, text="Open Full Deck in System Browser", bg="#e85d99", fg="#ffffff", command=open_browser, **btn_style).pack(fill="x", pady=4)
    tk.Button(body, textvariable=play_var, bg="#262831", fg="#f2f5fa", command=toggle_play, **btn_style).pack(fill="x", pady=4)
    tk.Button(body, text="Enable Embedded Frameless Window (pip install pywebview)", bg="#202229", fg="#b4bccb", command=install_pywebview, **btn_style).pack(fill="x", pady=4)
    tk.Button(body, text="Quit ViceDeck", bg="#3a2326", fg="#f2f5fa", command=root.destroy, **btn_style).pack(fill="x", pady=(10, 0))

    play_state = {"was_running": False, "auto_minimized": False}

    def _poll() -> None:
        try:
            st = _api("/api/state")
            hw = st.get("hw", {})
            hw_var.set(f"{hw.get('gpu_name', 'GPU')} · VRAM {hw.get('vram_used_mb', 0)}/{hw.get('vram_total_mb', 0)} MB · RAM {hw.get('ram_used_gb', 0)}/{hw.get('ram_total_gb', 0)} GB")
            cfg = st.get("config") or {}
            ap = cfg.get("app_prefs") or {}
            close_on_play = bool(
                ap.get("close_launcher_on_play")
                if "close_launcher_on_play" in ap
                else cfg.get("close_launcher_on_play", prefs["close_launcher_on_play"])
            )
            running = st.get("status") == "RUNNING"
            if running:
                play_var.set("■ Stop Active Session")
                status_var.set(f"Session LIVE on http://127.0.0.1:{port}/")
                if close_on_play and not play_state["was_running"]:
                    try:
                        root.iconify()
                        play_state["auto_minimized"] = True
                    except Exception:
                        pass
            else:
                play_var.set("▶ Launch Miami Simulator")
                status_var.set(f"Ready on http://127.0.0.1:{port}/ (No Edge Required)")
                if play_state["was_running"] and play_state["auto_minimized"]:
                    try:
                        root.deiconify()
                    except Exception:
                        pass
                    play_state["auto_minimized"] = False
            play_state["was_running"] = running
        except Exception:
            status_var.set("Connecting to ViceDeck backend...")
        root.after(2000, _poll)

    if force_browser or prefs["auto_open_browser"]:
        root.after(150, open_browser)
    root.after(250, _poll)
    try:
        root.mainloop()
    finally:
        _shutdown_backend(port, owned_proc)


def run_check() -> int:
    import importlib.util
    has_tk = importlib.util.find_spec("tkinter") is not None
    has_wv = importlib.util.find_spec("webview") is not None
    print(f"vicedeck_window check: ok=True tkinter={has_tk} pywebview={has_wv} icon={ICON_PATH.is_file()}")
    return 0 if (has_tk or has_wv) else 1


def _configured_window_mode() -> str:
    return _load_app_prefs()["window_mode"]


def main() -> None:
    parser = argparse.ArgumentParser(description="ViceDeck Edge-Free Native Window Wrapper")
    parser.add_argument("--port", type=int, default=18420)
    parser.add_argument("--dev", action="store_true")
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    if args.check:
        raise SystemExit(run_check())

    owned = ensure_server(args.port, args.dev)
    mode = "browser" if args.browser else _configured_window_mode()
    if mode == "browser":
        launch_tkinter_host(args.port, owned, force_browser=args.browser)
        return
    if mode == "tray" or not launch_pywebview(args.port, owned):
        launch_tkinter_host(args.port, owned)


if __name__ == "__main__":
    main()
