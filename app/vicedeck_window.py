import argparse
import ctypes
import json
import os
import shutil
import signal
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
_WATCHDOG_PRESERVE = {
    "config.json",
    "workspace",
    "logs",
    ".vicedeck.local.json",
    "chat_store.json",
    "approvals.json",
    "update_state.json",
    "milestones.json",
    ".update_status.json",
}


_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SERVER_BOOT_TIMEOUT_S = 25.0


def server_up(port: int) -> bool:
    try:
        with _LOCAL_OPENER.open(f"http://127.0.0.1:{port}/api/health", timeout=1.0) as r:
            return r.status == 200
    except Exception:
        return False


def _session_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Headers for authenticated backend API calls (token is rewritten by the server on every boot)."""
    headers = dict(extra or {})
    try:
        token = (ROOT / ".vicedeck.session").read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    if token:
        headers["X-ViceDeck-Token"] = token
    return headers


def _spawn_server_process(port: int, dev: bool) -> subprocess.Popen[bytes]:
    env = os.environ.copy()
    if dev:
        env["VICEDECK_DEV"] = "1"
    args = [sys.executable, str(APP_DIR / "server.py"), "--port", str(port)]
    if dev:
        args.append("--dev")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    return subprocess.Popen(args, cwd=str(ROOT), env=env, creationflags=flags)


def wait_for_server(
    port: int,
    timeout: float = 12.0,
    proc: subprocess.Popen[bytes] | None = None,
) -> bool:
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        if server_up(port):
            return True
        if proc is not None and proc.poll() is not None:
            return False
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.2)


def _terminate_proc(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=3.0)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _inline_rollback_backup(root: Path, preserve: set[str]) -> bool:
    backup_dir = root / ".update_backup"
    if not backup_dir.is_dir():
        return False

    source_dir = backup_dir
    pending_file = root / ".update_pending.json"
    if pending_file.is_file():
        try:
            pending_data = json.loads(pending_file.read_text(encoding="utf-8"))
            bid = str((pending_data or {}).get("backup_id") or "").strip()
            if bid and (backup_dir / bid).is_dir():
                source_dir = backup_dir / bid
        except Exception:
            pass

    if source_dir == backup_dir:
        snapshots = sorted(
            (p for p in backup_dir.iterdir() if p.is_dir() and (p / "manifest.json").is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if snapshots:
            source_dir = snapshots[0]

    restored = 0
    for src in source_dir.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(source_dir)
        if not rel.parts or rel.parts[0] in preserve:
            continue
        if rel.parts[0] in {".git", ".update_backup", ".update_staging", ".update_pending.json", ".update_status.json", "manifest.json"}:
            continue
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        restored += 1
    try:
        pending_file.unlink(missing_ok=True)
    except Exception:
        pass
    return restored > 0


def _rollback_pending_update(root: Path, preserve: set[str]) -> bool:
    try:
        if str(APP_DIR) not in sys.path:
            sys.path.insert(0, str(APP_DIR))
        import updater  # type: ignore

        rollback_fn = getattr(updater, "rollback_last_update", None)
        if callable(rollback_fn):
            res = rollback_fn(root, preserve)
            if res is False or (isinstance(res, dict) and res.get("ok") is False):
                print(
                    f"[ViceDeck Watchdog] updater.rollback_last_update returned {res!r}; trying inline backup restore.",
                    file=sys.stderr,
                )
            else:
                return True
    except Exception as exc:
        print(
            f"[ViceDeck Watchdog] updater.rollback_last_update unavailable ({exc}); using inline backup restore.",
            file=sys.stderr,
        )
    return _inline_rollback_backup(root, preserve)


def _record_rollback_status(root: Path, detail: str, ok: bool) -> None:
    """Tell the UI (via .update_status.json) that the watchdog rolled a broken update back."""
    fields = {
        "phase": "rolled_back",
        "result": "rolled_back",
        "error": detail,
        "rollback_ok": bool(ok),
        "finished_at": time.time(),
        "acknowledged": False,
        "message": (
            "The new version failed its startup health check, so ViceDeck restored the previous version automatically."
            if ok
            else "The new version failed to start and no backup could be restored. Re-extract the release ZIP over this folder (your config/workspace stay)."
        ),
    }
    try:
        if str(APP_DIR) not in sys.path:
            sys.path.insert(0, str(APP_DIR))
        import updater  # type: ignore

        updater.write_update_status(root, **fields)
        return
    except Exception:
        pass
    path = root / ".update_status.json"
    try:
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(current, dict):
                current = {}
        except (OSError, ValueError):
            current = {}
        current.update(fields, updated_at=time.time())
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(current, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def ensure_server(port: int, dev: bool) -> subprocess.Popen[bytes] | None:
    if server_up(port):
        return None
    pending_update = (ROOT / ".update_pending.json").is_file()
    owned_proc = _spawn_server_process(port, dev)
    healthy = wait_for_server(port, timeout=SERVER_BOOT_TIMEOUT_S, proc=owned_proc)
    premature_exit = owned_proc.poll() not in (None, 0)
    if pending_update and (not healthy or premature_exit):
        print(
            f"[ViceDeck Watchdog] Pending update failed boot health check (healthy={healthy}, exit_code={owned_proc.poll()}). Rolling back last update...",
            file=sys.stderr,
        )
        exit_code = owned_proc.poll()
        _terminate_proc(owned_proc)
        ok = _rollback_pending_update(ROOT, _WATCHDOG_PRESERVE)
        _record_rollback_status(
            ROOT,
            f"Updated server {'exited with code ' + str(exit_code) if exit_code not in (None, 0) else 'did not answer /api/health within ' + str(int(SERVER_BOOT_TIMEOUT_S)) + ' s'} during startup."
            " Run `python app/server.py` in a terminal to see the error.",
            ok,
        )
        print(
            f"[ViceDeck Watchdog] Rollback {'succeeded' if ok else 'completed with no backup files'}; respawning server.py once.",
            file=sys.stderr,
        )
        owned_proc = _spawn_server_process(port, dev)
        wait_for_server(port, timeout=SERVER_BOOT_TIMEOUT_S, proc=owned_proc)
    return owned_proc


def _wait_pid_exit(pid: int, timeout: float = 8.0) -> None:
    if pid <= 0 or pid == os.getpid():
        return
    try:
        if str(APP_DIR) not in sys.path:
            sys.path.insert(0, str(APP_DIR))
        import updater  # type: ignore

        updater.wait_for_pid_exit(pid, timeout=timeout)
        return
    except Exception:
        pass
    time.sleep(min(timeout, 2.0))


def run_server_only(port: int, dev: bool, wait_pid: int = 0) -> int:
    """Headless watchdog: start server.py, health-check it, roll back a pending update
    that fails to boot (or crashes before it is marked healthy), and live as long as
    the server does. Used by in-app restarts so they get the same protection as a
    normal start, without opening a window."""
    _wait_pid_exit(wait_pid)
    # Give the previous server a moment to release the port after its process exits.
    deadline = time.monotonic() + 5.0
    while server_up(port) and time.monotonic() < deadline:
        time.sleep(0.2)
    owned = ensure_server(port, dev)
    if owned is None:
        if server_up(port):
            print(f"[ViceDeck Watchdog] A ViceDeck server is already running on port {port}.", flush=True)
            return 0
        return 1

    state = {"proc": owned}

    def _forward_stop(signum: int, _frame: object) -> None:
        _terminate_proc(state["proc"])
        raise SystemExit(0)

    for sig_name in ("SIGTERM", "SIGINT", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _forward_stop)
            except (ValueError, OSError):
                pass

    rolled_back = False
    try:
        while True:
            rc = state["proc"].wait()
            pending = (ROOT / ".update_pending.json").is_file()
            if rc != 0 and pending and not rolled_back:
                print(
                    f"[ViceDeck Watchdog] Server exited with code {rc} before the pending update was marked healthy. Rolling back...",
                    file=sys.stderr,
                    flush=True,
                )
                ok = _rollback_pending_update(ROOT, _WATCHDOG_PRESERVE)
                _record_rollback_status(ROOT, f"Updated server crashed with exit code {rc} before it was marked healthy.", ok)
                rolled_back = True
                state["proc"] = _spawn_server_process(port, dev)
                wait_for_server(port, timeout=SERVER_BOOT_TIMEOUT_S, proc=state["proc"])
                continue
            return int(rc or 0)
    except KeyboardInterrupt:
        _terminate_proc(state["proc"])
        return 0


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


APP_USER_MODEL_ID = "ViceDeck.Launcher"


def _set_process_app_id() -> None:
    """Give this process (pywebview / tk windows) ViceDeck's own taskbar identity, not Python's."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def _set_window_app_id(hwnd: int) -> bool:
    """Give one window (the Edge/Chrome app window) its own taskbar button and icon instead of grouping
    under the browser: set its AppUserModel ID and relaunch icon through the shell property store."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]

        class PROPERTYKEY(ctypes.Structure):
            _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

        class PROPVARIANT(ctypes.Structure):
            _fields_ = [("vt", wintypes.USHORT), ("r1", wintypes.USHORT), ("r2", wintypes.USHORT), ("r3", wintypes.USHORT),
                        ("val", ctypes.c_wchar_p), ("pad", ctypes.c_void_p)]

        def guid(d1, d2, d3, d4):
            return GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4))

        fmt = guid(0x9F4C2855, 0x9F79, 0x4B39, (0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3))  # PKEY_AppUserModel_*
        iid_store = guid(0x886D8EEB, 0x8CF2, 0x4446, (0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99))
        store = ctypes.c_void_p()
        if ctypes.windll.shell32.SHGetPropertyStoreForWindow(wintypes.HWND(hwnd), ctypes.byref(iid_store), ctypes.byref(store)) != 0 or not store:
            return False
        vtbl = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))
        set_value = proto(vtbl[6])
        commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[7])
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
        launcher = ROOT / "Launch-ViceDeck.bat"
        props = [(3, f"{ICON_PATH},0"), (4, "ViceDeck"), (2, f'"{launcher}"'), (5, APP_USER_MODEL_ID)]  # icon, name, relaunch, ID last
        try:
            for pid, value in props:
                set_value(store, ctypes.byref(PROPERTYKEY(fmt, pid)), ctypes.byref(PROPVARIANT(31, 0, 0, 0, value, None)))  # VT_LPWSTR
            commit(store)
        finally:
            release(store)
        return True
    except Exception:
        return False


def _find_app_window(title: str = "ViceDeck", timeout: float = 15.0) -> int:
    if os.name != "nt":
        return 0
    u32 = ctypes.windll.user32
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        hwnd = u32.FindWindowW("Chrome_WidgetWin_1", title)
        if hwnd:
            return int(hwnd)
        time.sleep(0.5)
    return 0


def _brand_app_window() -> None:
    """Background: once the Edge/Chrome app window shows, give it ViceDeck's taskbar button and icon."""
    hwnd = _find_app_window()
    if hwnd:
        _set_window_app_id(hwnd)
        _apply_win_icon(hwnd)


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
            headers=_session_headers({"Content-Type": "application/json"}),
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
        return False  # optional extra; the app window below needs no install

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

    # Keep the web view's storage between launches (pywebview defaults to private mode,
    # which wipes it). World chat keeps the user's local chat key there.
    storage_dir = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "ViceDeck", "webview")
    try:
        os.makedirs(storage_dir, exist_ok=True)
    except OSError:
        storage_dir = None
    try:
        try:
            webview.start(func=_on_loaded, private_mode=False, storage_path=storage_dir)
        except TypeError:  # very old pywebview without these options
            webview.start(func=_on_loaded)
    except Exception as exc:
        # pywebview is installed but its GUI backend could not start (missing pythonnet /
        # WebView2, unsupported Python version...). Fall through to the next host instead of
        # crashing; the backend keeps running for it.
        print(f"[ViceDeck] pywebview could not open its window ({exc}); trying the app window instead.", flush=True)
        return False
    _shutdown_backend(port, owned_proc)
    return True


def _app_window_browsers() -> list[str]:
    """Chromium browsers that can show ViceDeck as its own app window (--app), best first.
    Edge ships with every Windows 10/11 install, so this works with zero extra installs."""
    found: list[str] = []
    if os.name == "nt":
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        rels = [
            ("Microsoft", "Edge", "Application", "msedge.exe"),
            ("Google", "Chrome", "Application", "chrome.exe"),
            ("BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
        ]
        for rel in rels:
            for root in roots:
                if root:
                    p = os.path.join(root, *rel)
                    if os.path.isfile(p) and p not in found:
                        found.append(p)
        names = ("msedge", "chrome")
    else:
        names = ("microsoft-edge", "google-chrome", "chromium", "chromium-browser")
    for name in names:
        p = shutil.which(name)
        if p and p not in found:
            found.append(p)
    return found


def app_window_profile_dir() -> Path:
    """Dedicated browser profile for the app window, outside the ViceDeck folder so updates,
    re-downloads and re-extracts never touch it."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return Path(base) / "ViceDeck" / "app-window"


def app_window_args(browser: str, port: int, profile: Path) -> list[str]:
    return [
        browser,
        f"--app=http://127.0.0.1:{port}/?host=app",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate,msEdgeSidebarV2,msHubApps",
        "--window-size=1280,820",
    ]


def launch_app_window(port: int, owned_proc: subprocess.Popen[bytes] | None) -> bool:
    """Open ViceDeck in its own window via Edge/Chrome app mode and stay alive until it closes."""
    profile = app_window_profile_dir()
    try:
        profile.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    lock = profile / "lockfile"  # Chromium holds this open while the profile is in use (Windows)
    for browser in _app_window_browsers():
        try:
            proc = subprocess.Popen(app_window_args(browser, port, profile))
        except OSError:
            continue
        print(f"[ViceDeck] Opened the ViceDeck window ({Path(browser).stem} app mode).", flush=True)
        threading.Thread(target=_brand_app_window, daemon=True).start()
        # A second launch hands off to the window that is already open and exits at once, so
        # watch the profile lock as well as our own process.
        started = time.monotonic()
        while True:
            alive = proc.poll() is None
            if not alive and not lock.exists() and time.monotonic() - started > 4.0:
                break
            time.sleep(1.0)
        _shutdown_backend(port, owned_proc)
        return True
    return False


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
        headers = _session_headers({"Content-Type": "application/json"} if data is not None else {})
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
    app_browsers = _app_window_browsers()
    print(
        f"vicedeck_window check: ok=True tkinter={has_tk} pywebview={has_wv} "
        f"app_window={Path(app_browsers[0]).stem if app_browsers else 'none'} icon={ICON_PATH.is_file()}"
    )
    return 0 if (has_tk or has_wv or app_browsers) else 1


def _configured_window_mode() -> str:
    return _load_app_prefs()["window_mode"]


def main() -> None:
    parser = argparse.ArgumentParser(description="ViceDeck desktop window host")
    parser.add_argument("--port", type=int, default=18420)
    parser.add_argument("--dev", action="store_true")
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--server-only", action="store_true", help="Run only the server watchdog (no window); exits when the server exits.")
    parser.add_argument("--wait-pid", type=int, default=0, help="Wait for this process to exit before starting (restart handoff).")
    args = parser.parse_args()

    if args.check:
        raise SystemExit(run_check())
    if args.server_only:
        raise SystemExit(run_server_only(args.port, args.dev, args.wait_pid))
    if args.wait_pid:
        _wait_pid_exit(args.wait_pid)

    _set_process_app_id()
    owned = ensure_server(args.port, args.dev)
    mode = "browser" if args.browser else _configured_window_mode()
    if mode == "browser":
        launch_tkinter_host(args.port, owned, force_browser=args.browser)
        return
    if mode == "tray":
        launch_tkinter_host(args.port, owned)
        return
    # Standalone window, best host first: pywebview (frameless) -> Edge/Chrome app window
    # (always there on Windows 10/11) -> small controller + system browser as a last resort.
    if launch_pywebview(args.port, owned):
        return
    if launch_app_window(args.port, owned):
        return
    print("[ViceDeck] No app window host found; opening ViceDeck in your browser.", flush=True)
    launch_tkinter_host(args.port, owned)


if __name__ == "__main__":
    main()
