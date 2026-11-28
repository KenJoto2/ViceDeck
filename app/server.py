import argparse
import atexit
import base64
import ctypes
import hmac
import html
import io
import ipaddress
import json
import xml.etree.ElementTree as ET
import math
import os
import queue
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import agents_vault  # noqa: E402
import playability  # noqa: E402
import updater  # noqa: E402

ROOT = APP_DIR.parent
CONFIG_PATH = ROOT / "config.json"
CONFIG_EXAMPLE_PATH = APP_DIR / "config.example.json"
MILESTONES_PATH = APP_DIR / "milestones.json"
CHAT_STORE_PATH = ROOT / "chat_store.json"
APPROVALS_PATH = ROOT / "approvals.json"
UPDATE_STATE_PATH = ROOT / "update_state.json"
LOCAL_SECRETS_PATH = ROOT / ".vicedeck.local.json"
LOCAL_REPOS_DIR = ROOT / "workspace" / "repos"
UI_DIR = ROOT / "ui"
LOGS_DIR = ROOT / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR = ROOT / "workspace" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
_SERVER_REFS: dict[str, Any] = {"http_server": None, "p2p_server": None}
DEV_MODE = os.environ.get("VICEDECK_DEV") == "1" or ("--dev" in sys.argv)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
FPS_RE = re.compile(
    r"(?P<fps>[\d.]+)\s+fps,\s+(?P<ms>[\d.]+)\s+ms/frame.*?,\s+(?P<draws>[\d.]+)\s+draws/frame",
    re.IGNORECASE,
)
SAFE_GIT_NAME_RE = re.compile(r"^[A-Za-z0-9._/-]{1,80}$")

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}

_FALLBACK_GPU_INFO: dict[str, Any] | None = None


def _resolve_path(raw: str) -> Path:
    p = Path(raw or ".")
    return p if p.is_absolute() else (ROOT / p).resolve()


def _num(val: Any) -> float:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    if isinstance(val, str):
        try:
            return float(val)
        except ValueError:
            return 0.0
    return 0.0


def _no_win_flag() -> int:
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def get_system_ram_stats() -> dict[str, Any]:
    return playability.get_system_ram_stats()


def get_gpu_vram_stats() -> dict[str, Any]:
    return playability.detect_gpu_once()


def _load_local_ai_cfg() -> dict[str, Any]:
    default = {"endpoint": "http://127.0.0.1:11434/v1", "model": "llama3.1", "api_key": "", "github_token": ""}
    if LOCAL_SECRETS_PATH.is_file():
        try:
            data = json.loads(LOCAL_SECRETS_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return {
                    "endpoint": str(data.get("endpoint") or default["endpoint"]).strip(),
                    "model": str(data.get("model") or default["model"]).strip(),
                    "api_key": str(data.get("api_key") or "").strip(),
                    "github_token": str(data.get("github_token") or "").strip(),
                }
        except Exception:
            pass
    return default


def _save_local_ai_cfg(endpoint: str, model: str, api_key: str | None, github_token: str | None = None) -> dict[str, Any]:
    cur = _load_local_ai_cfg()
    nxt = {
        "endpoint": (endpoint or cur["endpoint"]).strip().rstrip("/"),
        "model": (model or cur["model"]).strip(),
        "api_key": cur["api_key"] if api_key is None else api_key.strip(),
        "github_token": cur["github_token"] if github_token is None else github_token.strip(),
    }
    agents_vault._save_secrets_dict(LOCAL_SECRETS_PATH, nxt)
    return {
        "endpoint": nxt["endpoint"],
        "model": nxt["model"],
        "has_key": bool(nxt["api_key"]),
        "has_github_token": bool(nxt["github_token"]),
    }


_GITHUB_ALLOWED_HOSTS = {
    "api.github.com",
    "github.com",
    "codeload.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}


def _is_private_or_local_host(host: str) -> bool:
    h = (host or "").strip().lower().rstrip(".")
    if not h:
        return True
    if h in {"localhost", "ip6-localhost"} or h.endswith((".local", ".internal", ".localhost")):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return bool(
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        )
    except ValueError:
        return False


def _safe_url(url: str, allowed_hosts: set[str] | None = None, allow_githubusercontent: bool = True) -> str:
    clean = (url or "").strip()
    parsed = urlparse(clean)
    if parsed.scheme.lower() != "https" or not parsed.netloc or not parsed.hostname:
        raise ValueError(f"Blocked non-HTTPS or malformed URL: {clean}")
    host = parsed.hostname.strip().lower().rstrip(".")
    if _is_private_or_local_host(host):
        raise ValueError(f"Blocked private or local host URL: {host}")
    if allowed_hosts is not None:
        in_allowed = host in allowed_hosts
        in_gh_cdn = allow_githubusercontent and (host == "githubusercontent.com" or host.endswith(".githubusercontent.com"))
        if not (in_allowed or in_gh_cdn):
            raise ValueError(f"Blocked untrusted host: {host}")
    return clean


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> urllib.request.Request | None:
        safe_next = _safe_url(newurl, allowed_hosts=_GITHUB_ALLOWED_HOSTS, allow_githubusercontent=True)
        return super().redirect_request(req, fp, code, msg, headers, safe_next)


def _normalize_github_slug(raw: str) -> str:
    s = (raw or "").strip().rstrip("/")
    if s.lower().startswith(("https://github.com/", "http://github.com/")):
        s = urlparse(s).path.strip("/")
    if s.endswith(".git"):
        s = s[:-4]
    parts = [p for p in s.split("/") if p]
    if len(parts) >= 2:
        cand = f"{parts[0]}/{parts[1]}"
        if re.match(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$", cand):
            return cand
    return ""


def _github_headers() -> dict[str, str]:
    h = {"User-Agent": "ViceDeck/2.1", "Accept": "application/vnd.github+json"}
    tok = _load_local_ai_cfg().get("github_token", "")
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def _sanitize_tracker_text(text: str) -> str:
    if not text:
        return ""
    out = re.sub(r"Grand\s+Theft\s+Auto\s*(VI|6)?", "Miami Simulator", text, flags=re.IGNORECASE)
    out = re.sub(r"\bGTA\s*(VI|6)\b", "Miami Simulator", out, flags=re.IGNORECASE)
    out = re.sub(r"\bRockstar(\s+Games)?\b", "target title", out, flags=re.IGNORECASE)
    return out


def _find_runtime_exe(rt: dict[str, Any]) -> Path:
    explicit = _resolve_path(rt.get("exe_path", ""))
    if explicit.is_file():
        return explicit

    preferred = ("victory.exe", "leonida.exe", "kelvaroq.exe", "minivi.exe", "xbox2windows.exe", "xcl.exe", "runtime-host.exe", "standalone-host.exe")
    rt_id = re.sub(r"[^A-Za-z0-9._-]+", "_", str(rt.get("id") or "")).strip("._")
    repo_dir = _resolve_path(rt.get("repo_path", ""))
    ws_raw = STATE.config.get("workspace_dir", "./workspace") if "STATE" in globals() else "./workspace"
    ws_dir = _resolve_path(str(ws_raw or "./workspace"))

    rb_candidates: list[Path] = []
    if rt_id:
        rb_candidates.append(ws_dir / "runtimes" / rt_id / "release-bin")
    if rt.get("repo_path"):
        rb_candidates.append(repo_dir / "release-bin")
    seen_rb: set[Path] = set()
    for rb_dir in rb_candidates:
        rb_res = rb_dir.resolve()
        if rb_res in seen_rb or not rb_res.is_dir():
            continue
        seen_rb.add(rb_res)
        exes = [
            cand for cand in rb_res.rglob("*.exe")
            if cand.is_file() and "build-script" not in cand.name.lower() and not cand.name.lower().startswith(("rustc", "unins"))
        ]
        exes.sort(key=lambda p: (len(p.parts), p.name.lower()))
        for name in preferred:
            for cand in exes:
                if cand.name.lower() == name:
                    return cand
        if exes:
            return exes[0]

    for sub in (
        "target/diag",
        "target/release",
        "target/x86_64-pc-windows-msvc/release",
        "target/x86_64-pc-windows-msvc/diag",
        "build",
        "build/Release",
        "build/bin",
        "build/x64/Release",
    ):
        d = repo_dir / sub
        if not d.is_dir():
            continue
        for name in preferred:
            cand = d / name
            if cand.is_file():
                return cand
        for cand in sorted(d.glob("*.exe")):
            if "build-script" not in cand.name.lower() and not cand.name.startswith("rustc"):
                return cand
    return explicit


def _build_runtime_proc_env(eff_env: dict[str, str], env_prefix: str = "VICTORY_") -> dict[str, str]:
    proc_env = os.environ.copy()
    proc_env.update(eff_env)
    vd_to_upstream = {
        "VD_RENDER_SCALE": "VICTORY_RENDER_SCALE",
        "VD_OWN_UPSCALER": "VICTORY_OWN_UPSCALER",
        "VD_DYNAMIC_SLOTS": "VICTORY_DYNAMIC_SLOTS",
        "VD_LEVELS_MAX_DIM": "VICTORY_LEVELS_MAX_DIM",
        "VD_LEVELS_RECLAIM": "VICTORY_LEVELS_RECLAIM",
        "VD_RESIDENCY_GUARD": "VICTORY_RESIDENCY",
        "VD_CARD_BUFFERS_MB": "VICTORY_CARD_BUFFERS_MB",
        "VD_PIPELINE_WAIT_MS": "VICTORY_PIPELINE_WAIT_MS",
        "VD_PIPELINE_WORKERS": "VICTORY_PIPELINE_WORKERS",
        "VD_AMBIENT_FLOOR": "VICTORY_AMBIENT",
        "VD_SKIP_WC_READBACK": "VICTORY_SKIP_WC_BACK",
        "VD_ASYNC_TEXBACK": "VICTORY_TEXBACK_ASYNC",
        "VD_NAN_SCRUB": "VICTORY_NAN_SCRUB",
        "VD_SHOW_AFTER": "VICTORY_SHOW_AFTER",
        "VD_MOUSE_CAMERA": "VICTORY_MOUSE_CAMERA",
        "VD_WINDOW_MAX": "VICTORY_WINDOW_MAX",
        "VD_CACHE_DIR": "VICTORY_CACHE_DIR",
        "VD_DATA_DIR": "VICTORY_DATA_DIR",
        "VD_EXIT_FILE": "VICTORY_EXIT_FILE",
        "VD_SHADER_BACKEND": "VICTORY_SHADER_BACKEND",
        "VD_ASYNC_COMPUTE": "VICTORY_ASYNC_COMPUTE",
        "VD_PRESENT_MODE": "VICTORY_PRESENT_MODE",
        "VD_DLSS_FSR_MODE": "VICTORY_DLSS_FSR_MODE",
        "VD_FPS_CAP": "VICTORY_FPS_CAP",
        "VD_TEXTURE_STREAMING_MB": "VICTORY_TEXTURE_STREAMING_MB",
        "VD_RAYTRACING_MODE": "VICTORY_RAYTRACING_MODE",
        "VD_PIN_P_CORES": "VICTORY_FAST_CORES",
        "VD_ONLINE_OFFLINE_BYPASS": "VICTORY_ONLINE_OFFLINE_BYPASS",
        "VD_TITLE_STATS": "VICTORY_TITLE_STATS",
        "VD_CRASH_DUMP_DIR": "VICTORY_CRASH_DUMP_DIR",
        "VD_OVERLAY_DIR": "VICTORY_OVERLAY_DIR",
        "VD_DISPLAY_MODE": "VICTORY_DISPLAY_MODE",
        "VD_PROCESS_PRIORITY": "VICTORY_PROCESS_PRIORITY",
        "VD_SMOOTH_MOTION": "VICTORY_SMOOTH_MOTION",
        "VD_AUTO_ENTER_GAME": "VICTORY_AUTO_ENTER_GAME",
        "VD_LOW_LATENCY": "VICTORY_LOW_LATENCY",
    }
    prefix = str(env_prefix or "VICTORY_")
    for src_k, dst_k in vd_to_upstream.items():
        if src_k not in eff_env:
            continue
        val = eff_env[src_k]
        proc_env[dst_k] = val
        if prefix != "VICTORY_" and dst_k.startswith("VICTORY_"):
            suffix = dst_k[len("VICTORY_"):]
            proc_env[f"{prefix}{suffix}"] = val

    cache_dir = str(eff_env.get("VD_CACHE_DIR") or "").strip()
    if cache_dir:
        proc_env["DXVK_STATE_CACHE_PATH"] = cache_dir
        proc_env["__GL_SHADER_DISK_CACHE_PATH"] = cache_dir
        proc_env["XCL_CACHE_DIR"] = cache_dir
    return proc_env


def _merge_missing_dict(dst: dict[str, Any], src: dict[str, Any]) -> bool:
    changed = False
    for k, v in src.items():
        if k not in dst:
            dst[k] = json.loads(json.dumps(v))
            changed = True
        elif isinstance(v, dict) and isinstance(dst[k], dict):
            if _merge_missing_dict(dst[k], v):
                changed = True
    return changed


class LauncherState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self._stop_event = threading.Event()
        self.config: dict[str, Any] = self._load_config()
        self.status = "READY"
        self.job_kind = ""
        self.game_proc: subprocess.Popen[str] | None = None
        self.job_proc: subprocess.Popen[str] | None = None
        self.telemetry: dict[str, Any] = {
            "fps": 0.0,
            "ms": 0.0,
            "draws": 0,
            "peak_fps": 0.0,
            "frames": 0,
            "uptime_s": 0,
            "window_rect": None,
        }
        self.started_at: float | None = None
        self.exit_file: Path | None = None
        self.game_pid: int | None = None
        self.game_hwnd: int | None = None
        self.embedded_in_launcher: bool = False
        self.tray_active: bool = False
        self.port: int = 18420
        self.p2p_port: int = self.get_p2p_port()
        self.p2p_server: ThreadingHTTPServer | None = None
        self.http_server: ThreadingHTTPServer | None = None
        self.log_tail: list[str] = []
        self.workshop_cache: list[dict[str, Any]] = []
        self.tracker_summary: dict[str, Any] = {}
        self.launcher_update_info: dict[str, Any] = {}
        self.sse_clients: list[queue.Queue[str]] = []
        self.last_crash: dict[str, Any] | None = None
        mods_dir = _resolve_path((self.config.get("game") or {}).get("mods_dir", "./workspace/mods"))
        self.mod_conflicts: list[dict[str, Any]] = playability.compute_mod_conflicts(
            mods_dir, self.config.get("mods", [])
        )
        self._cached_gpu: dict[str, Any] = playability.detect_gpu_once()
        self.hw_stats: dict[str, Any] = playability.poll_gpu_light(
            self._cached_gpu, game_running=False, low_overhead=True
        )
        self._hw_thread = threading.Thread(target=self._poll_hw_loop, daemon=True)
        self._hw_thread.start()

    def _load_config(self) -> dict[str, Any]:
        copied = False
        if not CONFIG_PATH.is_file() and CONFIG_EXAMPLE_PATH.is_file():
            shutil.copy2(CONFIG_EXAMPLE_PATH, CONFIG_PATH)
            copied = True
        with CONFIG_PATH.open("r", encoding="utf-8-sig") as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict):
            cfg = {}

        example: dict[str, Any] = {}
        if CONFIG_EXAMPLE_PATH.is_file():
            try:
                ex_raw = json.loads(CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8-sig"))
                if isinstance(ex_raw, dict):
                    example = ex_raw
            except Exception:
                example = {}

        changed = False
        if example:
            for section in ("app_prefs", "multiplayer", "ai", "twitter_feed", "saves", "ui_customization"):
                ex_sec = example.get(section)
                if isinstance(ex_sec, dict):
                    if not isinstance(cfg.get(section), dict):
                        cfg[section] = json.loads(json.dumps(ex_sec))
                        changed = True
                    elif _merge_missing_dict(cfg[section], ex_sec):
                        changed = True
            if not isinstance(cfg.get("agents"), list) or not cfg.get("agents"):
                ex_agents = example.get("agents")
                if isinstance(ex_agents, list) and ex_agents:
                    cfg["agents"] = json.loads(json.dumps(ex_agents))
                    changed = True
            if "close_launcher_on_play" not in cfg and "close_launcher_on_play" in example:
                cfg["close_launcher_on_play"] = bool(example["close_launcher_on_play"])
                changed = True

        if changed and not copied:
            tmp = CONFIG_PATH.with_suffix(".json.tmp")
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2)
            tmp.replace(CONFIG_PATH)
        return cfg

    def save_config(self) -> None:
        with self.lock:
            tmp = CONFIG_PATH.with_suffix(".json.tmp")
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=2)
            tmp.replace(CONFIG_PATH)

    def broadcast(self, event: str, payload: Any) -> None:
        msg = f"event: {event}\ndata: {json.dumps(payload)}\n\n"
        with self.lock:
            alive = []
            for q in self.sse_clients:
                try:
                    q.put_nowait(msg)
                    alive.append(q)
                except queue.Full:
                    pass
            self.sse_clients = alive

    def is_dev_watch_logs(self) -> bool:
        with self.lock:
            ap = self.config.get("app_prefs") or {}
            return bool(ap.get("dev_watch_logs", True))

    def is_close_on_play(self) -> bool:
        with self.lock:
            ap = self.config.get("app_prefs") or {}
            return bool(self.config.get("close_launcher_on_play") or ap.get("close_launcher_on_play"))

    def get_p2p_port(self) -> int:
        with self.lock:
            mp = self.config.get("multiplayer") or {}
            raw = mp.get("p2p_port", 18430)
            try:
                if isinstance(raw, bool):
                    return 18430
                port = int(raw)
                if 1024 <= port <= 65535:
                    return port
            except (TypeError, ValueError):
                pass
            return 18430

    def get_mesh_secret(self) -> str:
        with self.lock:
            mp = self.config.get("multiplayer") or {}
            return str(mp.get("mesh_secret") or "").strip()

    def normalize_peer_url(self, raw_url: str) -> str:
        clean = (raw_url or "").strip().rstrip("/")
        if not clean:
            return ""
        if "://" not in clean:
            clean = f"http://{clean}"
        parsed = urlparse(clean)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
            return ""
        p2p_port = self.get_p2p_port()
        host = parsed.hostname
        host_fmt = f"[{host}]" if ":" in host else host
        port = parsed.port
        if port is None:
            port = p2p_port
            netloc = f"{host_fmt}:{port}"
        else:
            netloc = parsed.netloc
        path = parsed.path.rstrip("/")
        return f"{parsed.scheme.lower()}://{netloc}{path}"

    def ping_peer(self, raw_url: str) -> tuple[bool, int | None, str]:
        clean = self.normalize_peer_url(raw_url)
        if not clean:
            return False, None, ""
        headers = {"User-Agent": "ViceDeck-P2P"}
        secret = self.get_mesh_secret()
        if secret:
            headers["X-ViceDeck-Mesh-Key"] = secret
        t0 = time.time()
        for endpoint in ("/api/chat/ping", "/api/health"):
            try:
                req = urllib.request.Request(f"{clean}{endpoint}", headers=headers)
                with urllib.request.urlopen(req, timeout=2.5) as resp:
                    if resp.status == 200:
                        return True, round((time.time() - t0) * 1000), clean
            except urllib.error.HTTPError as he:
                if he.code == 404 and endpoint == "/api/chat/ping":
                    continue
                return False, None, clean
            except Exception:
                return False, None, clean
        return False, None, clean

    def send_peer_message(self, raw_url: str, msg: dict[str, Any]) -> bool:
        clean = self.normalize_peer_url(raw_url)
        if not clean:
            return False
        headers = {"Content-Type": "application/json", "User-Agent": "ViceDeck-P2P"}
        secret = self.get_mesh_secret()
        if secret:
            headers["X-ViceDeck-Mesh-Key"] = secret
        data = json.dumps(msg).encode("utf-8")
        try:
            req = urllib.request.Request(f"{clean}/api/chat/p2p-receive", data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                return 200 <= resp.status < 300
        except Exception:
            return False

    def _resolve_shared_folder(self) -> Path | None:
        with self.lock:
            ap = self.config.get("app_prefs") or {}
            if not ap.get("shared_folder_mode", False):
                return None
            raw = str(ap.get("shared_folder_path") or "").strip()
            ws_dir = _resolve_path(str(self.config.get("workspace_dir") or "./workspace"))
        if "\x00" in raw:
            return None
        if raw:
            cand = Path(raw)
            if not cand.is_absolute():
                cand = ROOT / cand
            if cand.is_symlink():
                return None
            resolved = cand.resolve()
            if resolved == resolved.parent:
                return None
            for protected in ((ROOT / "app").resolve(), (ROOT / "ui").resolve()):
                if resolved == protected or resolved.is_relative_to(protected):
                    return None
            return resolved
        return (ws_dir / "shared").resolve()

    def _safe_sync_dir(self, src_dir: Path, dst_dir: Path) -> int:
        if not src_dir.is_dir() or src_dir.is_symlink():
            return 0
        src_res = src_dir.resolve()
        dst_res = dst_dir.resolve()
        dst_res.mkdir(parents=True, exist_ok=True)
        copied = 0
        for item in src_res.rglob("*"):
            if item.is_symlink() or not item.is_file():
                continue
            try:
                item_res = item.resolve()
                if not item_res.is_relative_to(src_res):
                    continue
                rel = item_res.relative_to(src_res)
                if any(part == ".." for part in rel.parts):
                    continue
                out_p = (dst_res / rel).resolve()
                if not out_p.is_relative_to(dst_res):
                    continue
                out_p.parent.mkdir(parents=True, exist_ok=True)
                if not out_p.exists() or out_p.stat().st_size != item_res.stat().st_size or int(out_p.stat().st_mtime) < int(item_res.stat().st_mtime):
                    shutil.copy2(item_res, out_p)
                    copied += 1
            except Exception:
                continue
        return copied

    def sync_shared_folder(self, categories: tuple[str, ...] = ("mods", "runtimes", "saves")) -> dict[str, Any]:
        shared_root = self._resolve_shared_folder()
        if shared_root is None:
            return {"ok": False, "enabled": False, "copied": 0}
        try:
            shared_root.mkdir(parents=True, exist_ok=True)
            copied = 0
            with self.lock:
                mods_overlay = _resolve_path(self.config.get("game", {}).get("mods_dir", "./workspace/mods")) / "overlay"
                saves_dir = _resolve_path(self.config.get("game", {}).get("saves_dir", "./workspace/saves"))
                ws_dir = _resolve_path(self.config.get("workspace_dir", "./workspace"))
                runtimes = list(self.config.get("runtimes", []))
            if "mods" in categories:
                copied += self._safe_sync_dir(mods_overlay, shared_root / "mods" / "overlay")
            if "saves" in categories:
                copied += self._safe_sync_dir(saves_dir, shared_root / "saves")
            if "runtimes" in categories:
                for rt in runtimes:
                    rid = re.sub(r"[^A-Za-z0-9._-]+", "_", str(rt.get("id") or "")).strip("._")
                    if not rid:
                        continue
                    rb_dir = ws_dir / "runtimes" / rid / "release-bin"
                    if rb_dir.is_dir():
                        copied += self._safe_sync_dir(rb_dir, shared_root / "runtimes" / rid / "release-bin")
                    exe = _find_runtime_exe(rt)
                    if exe.is_file() and not exe.is_symlink():
                        dst_exe_dir = (shared_root / "runtimes" / rid).resolve()
                        if dst_exe_dir.is_relative_to(shared_root):
                            dst_exe_dir.mkdir(parents=True, exist_ok=True)
                            dst_exe = (dst_exe_dir / exe.name).resolve()
                            if dst_exe.is_relative_to(dst_exe_dir):
                                if not dst_exe.exists() or dst_exe.stat().st_size != exe.stat().st_size:
                                    shutil.copy2(exe, dst_exe)
                                    copied += 1
            if copied > 0:
                self.append_log(f"[shared] Mirrored {copied} file(s) to shared folder '{shared_root}'.")
            return {"ok": True, "enabled": True, "path": str(shared_root), "copied": copied}
        except Exception as exc:
            return {"ok": False, "enabled": True, "error": str(exc), "copied": 0}

    def download_runtime_release(self, runtime_id: str) -> dict[str, Any]:
        try:
            with self.lock:
                rid = (runtime_id or "").strip() or str(self.config.get("active_runtime") or "")
                rt = next((r for r in self.config.get("runtimes", []) if r.get("id") == rid), None)
                ws_dir = _resolve_path(str(self.config.get("workspace_dir") or "./workspace"))
            if not rt:
                return {"ok": False, "runtime_id": rid, "asset": None, "path": "", "error": f"Unknown runtime '{rid}'."}

            owner_repo = _normalize_github_slug(str(rt.get("upstream") or rt.get("repo") or ""))
            if not owner_repo:
                return {"ok": False, "runtime_id": rid, "asset": None, "path": "", "error": "No valid GitHub owner/repo configured on this runtime."}

            opener = urllib.request.build_opener(_SafeRedirectHandler())
            headers = _github_headers()

            release_data: dict[str, Any] | None = None
            etag_cache = CACHE_DIR / "github_etag_cache.json"
            latest_url = _safe_url(f"https://api.github.com/repos/{owner_repo}/releases/latest", allowed_hosts=_GITHUB_ALLOWED_HOSTS)
            try:
                rel_raw, _ = updater.github_get_json(latest_url, headers, etag_cache, timeout=10)
                if isinstance(rel_raw, dict):
                    release_data = rel_raw
            except urllib.error.HTTPError as he:
                if he.code == 404:
                    list_url = _safe_url(f"https://api.github.com/repos/{owner_repo}/releases?per_page=5", allowed_hosts=_GITHUB_ALLOWED_HOSTS)
                    try:
                        rel_list, _ = updater.github_get_json(list_url, headers, etag_cache, timeout=10)
                        if isinstance(rel_list, list) and rel_list:
                            release_data = rel_list[0]
                    except Exception:
                        release_data = None
                else:
                    return {
                        "ok": False,
                        "runtime_id": rid,
                        "asset": None,
                        "path": "",
                        "error": f"GitHub Releases API returned HTTP {he.code} for {owner_repo}.",
                    }
            except Exception as exc:
                return {
                    "ok": False,
                    "runtime_id": rid,
                    "asset": None,
                    "path": "",
                    "error": f"Failed querying GitHub Releases for {owner_repo}: {exc}",
                }

            if not isinstance(release_data, dict):
                return {
                    "ok": False,
                    "runtime_id": rid,
                    "asset": None,
                    "path": "",
                    "error": f"No published GitHub releases found for {owner_repo} yet. Clone and build from source instead.",
                }

            assets = release_data.get("assets") or []
            tag_name = str(release_data.get("tag_name") or "latest")
            supported_exts = (".zip", ".exe", ".7z", ".tar.gz", ".tgz")
            scored_assets: list[tuple[int, dict[str, Any]]] = []
            for a in assets:
                if not isinstance(a, dict):
                    continue
                name = str(a.get("name") or "")
                low = name.lower()
                dl_url = str(a.get("browser_download_url") or "")
                if not dl_url or not any(low.endswith(ext) for ext in supported_exts):
                    continue
                if any(bad in low for bad in (".appimage", ".dmg", ".deb", ".rpm", ".pkg", ".sha256", ".sig", ".asc")):
                    continue
                if any(nonwin in low for nonwin in ("linux", "darwin", "macos", "ubuntu", "aarch64", "arm64")) and not any(w in low for w in ("win", "msvc", "x86_64-pc-windows")):
                    continue
                score = 0
                if any(w in low for w in ("win64", "win32", "windows", "win", "msvc", "x86_64", "x64")):
                    score += 50
                if low.endswith(".zip"):
                    score += 20
                elif low.endswith(".exe"):
                    score += 18
                elif low.endswith(".7z"):
                    score += 12
                elif low.endswith((".tar.gz", ".tgz")):
                    score += 8
                if any(g in low for g in ("release", "bin")):
                    score += 10
                if any(b in low for b in ("pdb", "debug", "symbols", "src", "source")):
                    score -= 15
                scored_assets.append((score, a))

            if not scored_assets:
                return {
                    "ok": False,
                    "runtime_id": rid,
                    "asset": None,
                    "path": "",
                    "tag": tag_name,
                    "error": f"Release '{tag_name}' of {owner_repo} has no Windows/archive/binary assets (.zip, .exe, .7z, .tar.gz).",
                }

            scored_assets.sort(key=lambda item: item[0], reverse=True)
            chosen = scored_assets[0][1]
            asset_name = Path(str(chosen.get("name") or "release.bin")).name
            if not asset_name or asset_name in (".", ".."):
                return {"ok": False, "runtime_id": rid, "asset": None, "path": "", "error": "Invalid release asset filename."}

            dl_url = _safe_url(str(chosen.get("browser_download_url") or ""), allowed_hosts=_GITHUB_ALLOWED_HOSTS, allow_githubusercontent=True)

            safe_rid = re.sub(r"[^A-Za-z0-9._-]+", "_", rid).strip("._") or "runtime"
            runtimes_root = (ws_dir / "runtimes").resolve()
            release_dir = (runtimes_root / safe_rid / "release-bin").resolve()
            if not release_dir.is_relative_to(runtimes_root):
                return {"ok": False, "runtime_id": rid, "asset": asset_name, "path": "", "error": "Invalid release destination path."}
            release_dir.mkdir(parents=True, exist_ok=True)

            max_bytes = 512 * 1024 * 1024
            tmp_download = release_dir / f".dl_{uuid.uuid4().hex[:8]}_{asset_name}"
            total_read = 0
            try:
                dl_req = urllib.request.Request(dl_url, headers={"User-Agent": "ViceDeck/2.1", "Accept": "application/octet-stream"})
                with opener.open(dl_req, timeout=60) as resp, tmp_download.open("wb") as out_f:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        total_read += len(chunk)
                        if total_read > max_bytes:
                            raise ValueError("Release asset exceeded 512 MB download limit.")
                        out_f.write(chunk)

                extracted_files: list[str] = []
                low_name = asset_name.lower()
                if low_name.endswith(".zip"):
                    with zipfile.ZipFile(tmp_download, "r") as zf:
                        for member in zf.infolist():
                            if member.is_dir():
                                continue
                            # Reject symlinks inside zip archives
                            if ((member.external_attr >> 16) & 0o170000) == 0o120000:
                                continue
                            rel = Path(member.filename)
                            if not member.filename or rel.is_absolute() or ".." in rel.parts:
                                continue
                            out_p = (release_dir / rel).resolve()
                            if not out_p.is_relative_to(release_dir):
                                continue
                            out_p.parent.mkdir(parents=True, exist_ok=True)
                            with zf.open(member, "r") as mf, out_p.open("wb") as wf:
                                shutil.copyfileobj(mf, wf)
                            extracted_files.append(str(rel))
                elif low_name.endswith((".tar.gz", ".tgz")):
                    with tarfile.open(tmp_download, "r:gz") as tf:
                        for member in tf.getmembers():
                            if not member.isfile():
                                continue
                            rel = Path(member.name)
                            if not member.name or rel.is_absolute() or ".." in rel.parts:
                                continue
                            out_p = (release_dir / rel).resolve()
                            if not out_p.is_relative_to(release_dir):
                                continue
                            out_p.parent.mkdir(parents=True, exist_ok=True)
                            src_f = tf.extractfile(member)
                            if src_f is not None:
                                with src_f, out_p.open("wb") as wf:
                                    shutil.copyfileobj(src_f, wf)
                                extracted_files.append(str(rel))
                elif low_name.endswith(".exe"):
                    dest_exe = (release_dir / asset_name).resolve()
                    if not dest_exe.is_relative_to(release_dir):
                        raise ValueError("Invalid target executable path.")
                    shutil.move(str(tmp_download), str(dest_exe))
                    extracted_files.append(asset_name)
                elif low_name.endswith(".7z"):
                    dest_7z = (release_dir / asset_name).resolve()
                    if not dest_7z.is_relative_to(release_dir):
                        raise ValueError("Invalid target archive path.")
                    shutil.move(str(tmp_download), str(dest_7z))
                    extracted_files.append(asset_name)
                    seven_z = shutil.which("7z") or shutil.which("7za")
                    if seven_z:
                        subprocess.run([seven_z, "x", "-y", f"-o{release_dir}", str(dest_7z)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, creationflags=_no_win_flag())
            finally:
                if tmp_download.exists():
                    tmp_download.unlink(missing_ok=True)

            found_exe = _find_runtime_exe(rt)
            self.sync_shared_folder(("runtimes",))
            msg = f"Downloaded {asset_name} ({tag_name}) from {owner_repo} into {release_dir}."
            self.append_log(f"[runtime] {msg}")
            return {
                "ok": True,
                "runtime_id": rid,
                "asset": asset_name,
                "tag": tag_name,
                "path": str(found_exe if found_exe.is_file() else release_dir),
                "release_dir": str(release_dir),
                "exe_path": str(found_exe) if found_exe.is_file() else "",
                "files": extracted_files[:40],
                "message": msg,
                "state": self.snapshot(),
            }
        except Exception as exc:
            return {
                "ok": False,
                "runtime_id": str(runtime_id or ""),
                "asset": None,
                "path": "",
                "error": f"Failed downloading runtime release: {exc}",
            }

    def stop_background(self) -> None:
        self._stop_event.set()
        try:
            if "TRAY" in globals():
                TRAY.remove()
        except Exception:
            pass

    def shutdown_services(self) -> None:
        self.stop_background()
        for srv_attr in ("p2p_server", "http_server"):
            srv = getattr(self, srv_attr, None)
            if srv is not None:
                try:
                    srv.shutdown()
                except Exception:
                    pass
                try:
                    srv.server_close()
                except Exception:
                    pass
                setattr(self, srv_attr, None)
            if srv_attr in _SERVER_REFS:
                _SERVER_REFS[srv_attr] = None

    def append_log(self, line: str) -> None:
        clean = ANSI_RE.sub("", line.rstrip("\r\n"))
        if not clean:
            return
        watch_logs = True
        with self.lock:
            ap = self.config.get("app_prefs") or {}
            watch_logs = bool(ap.get("dev_watch_logs", True))
            m = FPS_RE.search(clean)
            if m:
                fps = float(m.group("fps"))
                ms = float(m.group("ms"))
                draws = int(float(m.group("draws")))
                self.telemetry["fps"] = round(fps, 2)
                self.telemetry["ms"] = round(ms, 2)
                self.telemetry["draws"] = draws
                self.telemetry["frames"] += 1
                if fps > self.telemetry["peak_fps"]:
                    self.telemetry["peak_fps"] = round(fps, 2)
            if watch_logs:
                self.log_tail.append(clean)
                if len(self.log_tail) > 250:
                    self.log_tail = self.log_tail[-250:]
        if watch_logs:
            self.broadcast("log", {"line": clean, "telemetry": self.telemetry})

    def _poll_hw_loop(self) -> None:
        while not self._stop_event.wait(2.0):
            with self.lock:
                if getattr(self, "_cached_gpu", None) is None:
                    self._cached_gpu = playability.detect_gpu_once()
                cached_gpu = self._cached_gpu
                running = self.status == "RUNNING"
                low_overhead = bool((self.config.get("app_prefs") or {}).get("low_overhead_game_mode", True))
            stats = playability.poll_gpu_light(
                cached_gpu,
                game_running=running,
                low_overhead=low_overhead,
            )
            with self.lock:
                self.hw_stats = stats
                if self.started_at and self.game_proc and self.game_proc.poll() is None:
                    self.telemetry["uptime_s"] = int(time.time() - self.started_at)
                payload = {
                    "status": self.status,
                    "job_kind": self.job_kind,
                    "hw": self.hw_stats,
                    "telemetry": self.telemetry,
                }
            self.broadcast("telemetry", payload)

    def get_runtime(self, runtime_id: str | None = None) -> dict[str, Any]:
        rid = runtime_id or self.config.get("active_runtime", "nvidia_combined_diag")
        for rt in self.config.get("runtimes", []):
            if rt["id"] == rid:
                return rt
        return self.config["runtimes"][0]

    def resolve_effective_env(self, safe_mode: bool = False) -> tuple[dict[str, str], list[str]]:
        cfg = self.config
        preset_id = cfg.get("active_preset", "nvidia_8gb_speed")
        preset = cfg.get("presets", {}).get(preset_id, {})
        env_map: dict[str, str] = {k: str(v) for k, v in preset.get("env", {}).items()}
        env_map["VD_CONSOLE_PROFILE"] = str(cfg.get("console", preset.get("console", "profile-s")))
        win_sz = "1280x720" if safe_mode else str(cfg.get("window_size", "800x450"))
        env_map["VD_WINDOW_SIZE"] = win_sz
        env_map["VD_SHOW_AFTER"] = "1"
        if cfg.get("fullscreen") and not safe_mode:
            env_map["VD_FULLSCREEN"] = "1"
        else:
            env_map.pop("VD_FULLSCREEN", None)
            env_map["VD_WINDOW_MAX"] = win_sz

        rt = self.get_runtime()
        env_map["VD_CACHE_DIR"] = str(_resolve_path(rt["cache_dir"]))
        env_map["VD_DATA_DIR"] = str(_resolve_path(cfg["game"]["data_dir"]))
        env_map["VD_GAME_DIR"] = str(_resolve_path(cfg["game"]["game_dir"]))
        env_map["VD_OVERLAY_DIR"] = str(_resolve_path(cfg["game"]["mods_dir"]) / "overlay")
        env_map["VD_CRASH_DUMP_DIR"] = str(LOGS_DIR)
        env_map["VD_TITLE_STATS"] = "1"
        env_map["VD_DISPLAY_MODE"] = "windowed" if safe_mode else str(cfg.get("display_mode", "windowed"))
        env_map["VD_PROCESS_PRIORITY"] = str(cfg.get("process_priority", "high"))
        if int(cfg.get("fps_cap") or 0) > 0:
            env_map["VD_FPS_CAP"] = str(int(cfg["fps_cap"]))
        if cfg.get("shader_backend"):
            env_map["VD_SHADER_BACKEND"] = str(cfg["shader_backend"])
        if cfg.get("dlss_fsr_mode"):
            env_map["VD_DLSS_FSR_MODE"] = str(cfg["dlss_fsr_mode"])
        if cfg.get("raytracing_mode"):
            env_map["VD_RAYTRACING_MODE"] = str(cfg["raytracing_mode"])
        if cfg.get("texture_streaming_mb"):
            env_map["VD_TEXTURE_STREAMING_MB"] = str(int(cfg["texture_streaming_mb"]))
        env_map["VD_ASYNC_COMPUTE"] = "1" if cfg.get("async_compute", True) else "0"
        env_map["VD_LOW_LATENCY"] = "1" if cfg.get("low_latency_mode", True) else "0"
        env_map["VD_SMOOTH_MOTION"] = "1" if cfg.get("smooth_motion", True) else "0"
        env_map["VD_AUTO_ENTER_GAME"] = "1" if cfg.get("auto_enter_game", True) else "0"

        play_mode = str(cfg.get("play_mode", "single_player") or "single_player").strip().lower()
        mp = cfg.get("multiplayer") or {}
        if play_mode == "single_player":
            env_map["VD_MP_ENABLED"] = "0"
            env_map["VD_ONLINE_OFFLINE_BYPASS"] = "1"
        elif mp.get("enabled", True):
            env_map["VD_MP_ENABLED"] = "1"
            env_map["VD_MP_NICKNAME"] = str(mp.get("nickname") or "Pilot")
            env_map["VD_MP_ROLE"] = str(mp.get("role") or "auto")
            env_map["VD_MP_PORT"] = str(int(mp.get("bind_port") or 18435))
            env_map["VD_MP_TICKRATE"] = str(int(mp.get("tickrate") or 60))
            env_map["VD_MP_UPNP"] = "1" if mp.get("nat_upnp", True) else "0"
            if str(mp.get("relay_url") or "").strip():
                env_map["VD_MP_RELAY_URL"] = str(mp["relay_url"]).strip()
            env_map["VD_ONLINE_OFFLINE_BYPASS"] = "1"
        else:
            env_map["VD_MP_ENABLED"] = "0"
            env_map["VD_ONLINE_OFFLINE_BYPASS"] = "1"

        active_mods: list[str] = []
        if not safe_mode and cfg.get("master_mods_enabled", True):
            for mod in cfg.get("mods", []):
                if not mod.get("enabled"):
                    continue
                active_mods.append(mod["name"])
                for k, v in mod.get("env_overrides", {}).items():
                    env_map[k] = str(v)
                for field in mod.get("config_fields", []):
                    env_map[field["key"]] = str(field["value"])

        for k, v in cfg.get("custom_env", {}).items():
            if str(v).strip() != "":
                env_map[k] = str(v)

        if safe_mode:
            env_map["VD_RAYTRACING_MODE"] = "off"
            for clamp_k in ("VD_TEXTURE_STREAMING_MB", "VD_CARD_BUFFERS_MB"):
                if clamp_k in env_map:
                    try:
                        if int(float(env_map[clamp_k])) > 4096:
                            env_map[clamp_k] = "4096"
                    except (TypeError, ValueError):
                        env_map[clamp_k] = "4096"

        return env_map, active_mods

    def enrich_runtime(self, rt: dict[str, Any]) -> dict[str, Any]:
        item = dict(rt)
        exe = _find_runtime_exe(rt)
        repo = _resolve_path(rt["repo_path"])
        cache = _resolve_path(rt["cache_dir"])
        item["exe_exists"] = exe.is_file()
        item["detected_exe"] = str(exe) if exe.is_file() else ""
        item["repo_exists"] = repo.is_dir()
        item["cache_exists"] = cache.is_dir()
        shader_count = 0
        pso_size_mb = 0.0
        if cache.is_dir():
            try:
                for entry in os.scandir(cache):
                    if entry.is_file():
                        pso_size_mb += entry.stat().st_size / (1024 * 1024)
                    elif entry.is_dir() and entry.name.lower() in {"dxil", "shaders", "pipelines"}:
                        shader_count += sum(1 for _ in os.scandir(entry.path))
            except Exception:
                pass
        item["cache_size_mb"] = round(pso_size_mb, 1)
        item["cached_files"] = shader_count
        item["git_head"] = ""
        item["git_branch"] = rt.get("branch", "main")
        if (repo / ".git").exists():
            try:
                item["git_head"] = subprocess.check_output(
                    ["git", "-C", str(repo), "log", "-n", "1", "--oneline"],
                    stderr=subprocess.DEVNULL, text=True, timeout=1, creationflags=_no_win_flag(),
                ).strip()
                item["git_branch"] = subprocess.check_output(
                    ["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"],
                    stderr=subprocess.DEVNULL, text=True, timeout=1, creationflags=_no_win_flag(),
                ).strip()
            except Exception:
                pass
        return item

    def list_saves(self) -> list[dict[str, Any]]:
        saves_dir = _resolve_path(self.config["game"]["saves_dir"])
        out: list[dict[str, Any]] = []
        if not saves_dir.is_dir():
            return out
        for d in sorted(saves_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
            if d.is_dir():
                files = [f for f in d.rglob("*") if f.is_file()]
                size_kb = round(sum(f.stat().st_size for f in files) / 1024, 1)
                out.append({
                    "name": d.name,
                    "files": len(files),
                    "size_kb": size_kb,
                    "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(d.stat().st_mtime)),
                })
        return out

    def _ui_watch_loop(self) -> None:
        tracked = {p.name: p.stat().st_mtime for p in UI_DIR.glob("*") if p.is_file()}
        while not self._stop_event.wait(0.4):
            with self.lock:
                running = self.status == "RUNNING"
                low_overhead = bool((self.config.get("app_prefs") or {}).get("low_overhead_game_mode", True))
            if running and low_overhead:
                continue
            for p in UI_DIR.glob("*"):
                if not p.is_file():
                    continue
                m = p.stat().st_mtime
                if tracked.get(p.name) != m:
                    tracked[p.name] = m
                    self.broadcast("hot_reload", {"file": p.name, "ts": m})

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            eff_env, active_mods = self.resolve_effective_env()
            ai_cur = _load_local_ai_cfg()
            active_rt = self.get_runtime()
            cache_dir = _resolve_path(active_rt["cache_dir"])
            cur_driver = str((self.hw_stats or {}).get("driver_version") or "")
            return {
                "config": self.config,
                "status": self.status,
                "job_kind": self.job_kind,
                "dev_mode": DEV_MODE,
                "tray_active": self.tray_active,
                "embedded_in_launcher": self.embedded_in_launcher,
                "p2p_port": self.get_p2p_port(),
                "p2p_listening": self.p2p_server is not None,
                "git_info": get_launcher_git_info(),
                "milestones": load_milestones(),
                "hw": self.hw_stats,
                "telemetry": self.telemetry,
                "active_runtime_info": self.enrich_runtime(active_rt),
                "runtimes_info": [self.enrich_runtime(r) for r in self.config.get("runtimes", [])],
                "saves": self.list_saves(),
                "effective_env": eff_env,
                "mods_active_count": len(active_mods),
                "mod_conflicts": self.mod_conflicts,
                "last_crash": self.last_crash,
                "rate_limit": updater.get_rate_limit_status(),
                "shader_cache": playability.get_shader_cache_status(cache_dir, cur_driver),
                "update_backups": updater.list_update_backups(ROOT),
                "log_tail": self.log_tail[-80:],
                "workshop_repos": self.workshop_cache,
                "tracker": self.tracker_summary,
                "workspace_folders": list_workspace_folders(self.config),
                "approvals_count": len([a for a in load_approvals() if a.get("status") == "pending"]),
                "updates_count": len([u for u in UPDATE_SENSOR.updates if u.get("status") == "new"]) if "UPDATE_SENSOR" in globals() else 0,
                "tracker_updated": UPDATE_SENSOR.tracker_updated if "UPDATE_SENSOR" in globals() else "",
                "edition_name": self.config.get("edition_name", "ViceDeck"),
                "launcher_upstream": self.config.get("launcher_upstream", ""),
                "launcher_branch": self.config.get("launcher_branch", "main"),
                "agents": agents_vault.list_agents(self.config.get("agents", []), LOCAL_SECRETS_PATH),
                "local_repos": agents_vault.list_local_repos(LOCAL_REPOS_DIR),
                "ui_customization": self.config.get("ui_customization") or {},
                "launcher_update": dict(self.launcher_update_info or {}),
                "ai_config": {
                    "endpoint": ai_cur["endpoint"],
                    "model": ai_cur["model"],
                    "has_key": bool(ai_cur["api_key"]),
                    "has_github_token": bool(ai_cur.get("github_token")),
                },
            }


def get_launcher_git_info() -> dict[str, Any]:
    if not (ROOT / ".git").exists():
        return {"branch": "main", "head": "", "dirty": 0, "branches": ["main"]}
    try:
        branch = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "--abbrev-ref", "HEAD"], text=True, timeout=2, creationflags=_no_win_flag()).strip()
        head = subprocess.check_output(["git", "-C", str(ROOT), "log", "-n", "1", "--oneline"], text=True, timeout=2, creationflags=_no_win_flag()).strip()
        status_lines = subprocess.check_output(["git", "-C", str(ROOT), "status", "-s"], text=True, timeout=2, creationflags=_no_win_flag()).splitlines()
        branches = [b.strip().lstrip("* ") for b in subprocess.check_output(["git", "-C", str(ROOT), "branch"], text=True, timeout=2, creationflags=_no_win_flag()).splitlines()]
        return {"branch": branch, "head": head, "dirty": len(status_lines), "branches": branches}
    except Exception:
        return {"branch": "main", "head": "", "dirty": 0, "branches": ["main"]}


def load_milestones() -> dict[str, Any]:
    if MILESTONES_PATH.is_file():
        try:
            return json.loads(MILESTONES_PATH.read_text(encoding="utf-8-sig"))
        except Exception:
            pass
    return {"current_branch": "main", "milestones": []}


def save_milestones(data: dict[str, Any]) -> None:
    tmp = MILESTONES_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(MILESTONES_PATH)


def list_workspace_folders(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    game = cfg.get("game", {})
    ws = _resolve_path(cfg.get("workspace_dir", "./workspace"))
    specs = [
        ("overlay", "Mods Overlay", _resolve_path(game.get("mods_dir", "./workspace/mods")) / "overlay", "Drop custom config, INI, or overlay modules here."),
        ("runtimes", "Shared Runtimes", ws / "runtimes", "Local clones of approved AMD & NVIDIA runtime forks."),
        ("saves", "Save Checkpoints", _resolve_path(game.get("saves_dir", "./workspace/saves")), "Snapshot & restore checkpoint states cleanly."),
        ("runs", "Telemetry Runs", _resolve_path(game.get("runs_dir", "./workspace/runs")), "Frame timing, VRAM peak & PSO warmup JSON summaries."),
        ("game", "Game Target Dir", _resolve_path(game.get("game_dir", "./workspace/miami-simulator")), "Target executable directory for Miami Simulator."),
    ]
    out: list[dict[str, Any]] = []
    for key, label, path, desc in specs:
        file_count = 0
        size_mb = 0.0
        exists = path.is_dir()
        if exists:
            try:
                files = [p for p in path.rglob("*") if p.is_file()]
                file_count = len(files)
                size_mb = round(sum(p.stat().st_size for p in files) / (1024 * 1024), 2)
            except Exception:
                pass
        out.append({
            "key": key,
            "label": label,
            "path": str(path),
            "exists": exists,
            "file_count": file_count,
            "size_mb": size_mb,
            "description": desc,
        })
    return out


def init_workspace_folders(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    game = cfg.get("game", {})
    ws = _resolve_path(cfg.get("workspace_dir", "./workspace"))
    dirs = [
        ws,
        ws / "runtimes",
        ws / "cache",
        _resolve_path(game.get("game_dir", "./workspace/miami-simulator")),
        _resolve_path(game.get("data_dir", "./workspace/data")),
        _resolve_path(game.get("data_dir", "./workspace/data")) / "saves",
        _resolve_path(game.get("saves_dir", "./workspace/saves")),
        _resolve_path(game.get("runs_dir", "./workspace/runs")),
        _resolve_path(game.get("mods_dir", "./workspace/mods")) / "overlay",
    ]
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
    readme = (_resolve_path(game.get("mods_dir", "./workspace/mods")) / "overlay") / "README.txt"
    if not readme.exists():
        readme.write_text(
            "ViceDeck Living Overlay Folder\n"
            "Drop custom INI configs, shaders, or community packs here.\n"
            "Enable 'Living Overlay Folder Pack' under Mods to stage these files cleanly at launch.\n",
            encoding="utf-8",
        )
    return list_workspace_folders(cfg)


def load_approvals() -> list[dict[str, Any]]:
    if APPROVALS_PATH.is_file():
        try:
            data = json.loads(APPROVALS_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def save_approvals(items: list[dict[str, Any]]) -> None:
    tmp = APPROVALS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(items, indent=2), encoding="utf-8")
    tmp.replace(APPROVALS_PATH)


STATE = LauncherState()


def merge_milestone_to_main(milestone_id: str, commit_msg: str) -> dict[str, Any]:
    info = get_launcher_git_info()
    branch = info.get("branch", "main")
    ms_data = load_milestones()
    for m in ms_data.get("milestones", []):
        if m.get("id") == milestone_id:
            m["status"] = "merged"
    save_milestones(ms_data)
    if branch == "main":
        return {"ok": True, "git_info": get_launcher_git_info(), "milestones": ms_data}
    try:
        if get_launcher_git_info()["dirty"] > 0:
            subprocess.check_call(["git", "-C", str(ROOT), "add", "-A"], creationflags=_no_win_flag())
            subprocess.check_call(["git", "-C", str(ROOT), "commit", "-m", commit_msg or f"Promote {milestone_id}"], creationflags=_no_win_flag())
        subprocess.check_call(["git", "-C", str(ROOT), "checkout", "main"], creationflags=_no_win_flag())
        subprocess.check_call(["git", "-C", str(ROOT), "merge", "--no-ff", branch, "-m", f"Merge {milestone_id} from {branch}"], creationflags=_no_win_flag())
        subprocess.check_call(["git", "-C", str(ROOT), "checkout", branch], creationflags=_no_win_flag())
        STATE.append_log(f"[milestones] Merged '{milestone_id}' ({branch} -> main).")
        return {"ok": True, "git_info": get_launcher_git_info(), "milestones": load_milestones()}
    except Exception as exc:
        subprocess.run(["git", "-C", str(ROOT), "checkout", branch], capture_output=True, creationflags=_no_win_flag())
        return {"ok": False, "error": str(exc)}


def restore_save_slot(slot_name: str) -> str:
    saves_dir = _resolve_path(STATE.config["game"]["saves_dir"])
    live_dir = _resolve_path(STATE.config["game"]["live_save_dir"])
    src = saves_dir / slot_name
    if not src.is_dir():
        raise FileNotFoundError(f"Save checkpoint not found: {src}")
    auto_backup = bool((STATE.config.get("app_prefs") or {}).get("auto_backup_before_restore", True))
    if auto_backup and slot_name != "pre_restore_auto" and live_dir.is_dir() and any(p.is_file() for p in live_dir.rglob("*")):
        snapshot_live_save("pre_restore_auto")
    live_dir.mkdir(parents=True, exist_ok=True)
    if (src / "saves").is_dir():
        src = src / "saves"
    copied = 0
    for item in src.iterdir():
        dst = live_dir / item.name
        if item.is_dir():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(item, dst)
        else:
            shutil.copy2(item, dst)
        copied += 1
    return f"Restored {copied} item(s) from checkpoint '{slot_name}'."


def snapshot_live_save(slot_name: str) -> str:
    clean_name = re.sub(r"[^A-Za-z0-9._-]+", "_", slot_name).strip("_") or time.strftime("manual_%Y%m%d_%H%M%S")
    saves_dir = _resolve_path(STATE.config["game"]["saves_dir"])
    live_dir = _resolve_path(STATE.config["game"]["live_save_dir"])
    if not live_dir.is_dir():
        raise FileNotFoundError("No live saves directory present yet. Initialize workspace first.")
    dst = saves_dir / clean_name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(live_dir, dst)
    STATE.sync_shared_folder(("saves",))
    return f"Saved live checkpoint as '{clean_name}'."


def stage_overlay_mods(safe_mode: bool = False) -> list[str]:
    with STATE.lock:
        mods_dir = _resolve_path(STATE.config["game"]["mods_dir"])
        data_dir = _resolve_path(STATE.config["game"]["data_dir"])
        mods = list(STATE.config.get("mods", []))
        master_enabled = False if safe_mode else bool(STATE.config.get("master_mods_enabled", True))
        mp_cfg = dict(STATE.config.get("multiplayer") or {})
        play_mode = str(STATE.config.get("play_mode", "single_player") or "single_player")
    res = playability.stage_overlay_manifest(
        mods_dir,
        data_dir,
        mods,
        master_enabled=master_enabled,
        mp_cfg=mp_cfg,
        play_mode=play_mode,
    )
    with STATE.lock:
        STATE.mod_conflicts = res["conflicts"]
    return res["staged"]


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def _parse_window_wh(spec: str) -> tuple[int, int]:
    try:
        base = spec.split("+", 1)[0].strip().lower()
        w_s, h_s = base.split("x", 1)
        return max(320, int(w_s)), max(200, int(h_s))
    except Exception:
        return 800, 450


def _u32():
    u = ctypes.windll.user32
    if not getattr(u, "_vicedeck_typed", False):
        HWND = ctypes.c_void_p
        for fn in ("IsWindow", "IsWindowVisible", "SetForegroundWindow"):
            getattr(u, fn).argtypes = [HWND]
            getattr(u, fn).restype = ctypes.c_bool
        u.ShowWindow.argtypes = [HWND, ctypes.c_int]
        u.ShowWindow.restype = ctypes.c_bool
        u.GetWindowRect.argtypes = [HWND, ctypes.POINTER(RECT)]
        u.GetWindowRect.restype = ctypes.c_bool
        u.GetClassNameW.argtypes = [HWND, ctypes.c_wchar_p, ctypes.c_int]
        u.GetClassNameW.restype = ctypes.c_int
        u.GetWindowTextW.argtypes = [HWND, ctypes.c_wchar_p, ctypes.c_int]
        u.GetWindowTextW.restype = ctypes.c_int
        u.GetWindowLongW.argtypes = [HWND, ctypes.c_int]
        u.GetWindowLongW.restype = ctypes.c_long
        u.SetWindowLongW.argtypes = [HWND, ctypes.c_int, ctypes.c_long]
        u.SetWindowLongW.restype = ctypes.c_long
        u.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        u.SystemParametersInfoW.restype = ctypes.c_bool
        u.SetWindowPos.argtypes = [HWND, HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u.SetWindowPos.restype = ctypes.c_bool
        u.PrintWindow.argtypes = [HWND, ctypes.c_void_p, ctypes.c_uint]
        u.PrintWindow.restype = ctypes.c_bool
        u.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        u.FindWindowW.restype = HWND
        u.SetParent.argtypes = [HWND, HWND]
        u.SetParent.restype = HWND
        u._vicedeck_typed = True
    return u


def _find_process_windows(root_pid: int) -> list[int]:
    if os.name != "nt":
        return []
    pids = {root_pid}
    try:
        out = subprocess.check_output(
            ["wmic", "process", "where", f"ParentProcessId={root_pid}", "get", "ProcessId"],
            stderr=subprocess.DEVNULL, text=True, timeout=2, creationflags=_no_win_flag(),
        )
        for tok in out.split():
            if tok.isdigit():
                pids.add(int(tok))
    except Exception:
        pass
    found: list[int] = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    user32 = ctypes.windll.user32

    def cb(hwnd: int, _lparam: int) -> bool:
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.GetWindow(hwnd, 4) == 0:
            found.append(hwnd)
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return found


def _select_game_hwnd(root_pid: int) -> tuple[int | None, list[dict[str, Any]]]:
    user32 = _u32()
    hwnds = _find_process_windows(root_pid)
    info_list: list[dict[str, Any]] = []
    scored: list[tuple[tuple[int, int, int], int]] = []
    for h in hwnds:
        hp = ctypes.c_void_p(h)
        vis = bool(user32.IsWindowVisible(hp))
        r = RECT()
        user32.GetWindowRect(hp, ctypes.byref(r))
        w = r.right - r.left
        h_px = r.bottom - r.top
        tit_buf = ctypes.create_unicode_buffer(128)
        user32.GetWindowTextW(hp, tit_buf, 128)
        title = tit_buf.value
        info_list.append({"hwnd": int(h), "vis": vis, "title": title, "rect": [r.left, r.top, w, h_px]})
        scored.append(((1 if vis else 0, 1 if (w > 200 and h_px > 150) else 0, 1 if title.strip() else 0), h))
    if not scored:
        return None, info_list
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1], info_list


def _center_and_focus_window(hwnd: int, target_w: int, target_h: int, fullscreen: bool = False, borderless: bool = False) -> dict[str, Any]:
    user32 = _u32()
    hwnd_p = ctypes.c_void_p(hwnd)
    wa = RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0)
    wa_w = max(800, wa.right - wa.left)
    wa_h = max(600, wa.bottom - wa.top)
    style = int(user32.GetWindowLongW(hwnd_p, -16))
    user32.ShowWindow(hwnd_p, 9)
    if borderless:
        user32.SetWindowLongW(hwnd_p, -16, (style & ~0x00CF0000) | 0x10000000)
        win_w = wa_w if fullscreen else target_w
        win_h = wa_h if fullscreen else target_h
    else:
        if (style & 0x00CF0000) != 0x00CF0000:
            user32.SetWindowLongW(hwnd_p, -16, (style | 0x14CF0000))
        win_w = wa_w if fullscreen else target_w + 16
        win_h = wa_h if fullscreen else target_h + 39
    x = wa.left if fullscreen else wa.left + max(24, (wa_w - win_w) // 2)
    y = wa.top if fullscreen else wa.top + max(24, (wa_h - win_h) // 2)
    flags = 0x0040 | 0x0400 | 0x0020
    ok1 = user32.SetWindowPos(hwnd_p, ctypes.c_void_p(-1), x, y, win_w, win_h, flags)
    ok2 = user32.SetWindowPos(hwnd_p, ctypes.c_void_p(-2), x, y, win_w, win_h, flags)
    try:
        user32.SetForegroundWindow(hwnd_p)
    except Exception:
        pass
    rect = RECT()
    user32.GetWindowRect(hwnd_p, ctypes.byref(rect))
    return {"x": rect.left, "y": rect.top, "w": rect.right - rect.left, "h": rect.bottom - rect.top, "visible": bool(user32.IsWindowVisible(hwnd_p)), "hwnd": int(hwnd), "move_ok": bool(ok1 or ok2)}


def focus_game_window() -> dict[str, Any]:
    if os.name != "nt":
        return {"ok": False, "error": "Window focus requires Windows."}
    target_w, target_h = _parse_window_wh(STATE.config.get("window_size", "800x450"))
    dmode = str(STATE.config.get("display_mode", "windowed"))
    fullscreen = bool(STATE.config.get("fullscreen", False)) or dmode == "fullscreen"
    borderless = dmode in ("borderless", "fullscreen")
    hwnd = STATE.game_hwnd
    user32 = _u32()
    if (not hwnd or not user32.IsWindow(ctypes.c_void_p(hwnd))) and STATE.game_pid:
        hwnd, _ = _select_game_hwnd(STATE.game_pid)
    if not hwnd:
        return {"ok": False, "error": "No active game window handle found."}
    rect_info = _center_and_focus_window(hwnd, target_w, target_h, fullscreen, borderless)
    with STATE.lock:
        STATE.game_hwnd = hwnd
        STATE.telemetry["window_rect"] = rect_info
    return {"ok": True, "window_rect": rect_info}


def dock_game_window(payload: dict[str, Any]) -> dict[str, Any]:
    if os.name != "nt":
        return {"ok": False, "error": "Window docking requires Windows."}
    if str(payload.get("mode", "")) == "center":
        user32 = _u32()
        hwnd = STATE.game_hwnd
        if hwnd and user32.IsWindow(ctypes.c_void_p(hwnd)) and STATE.embedded_in_launcher:
            hp = ctypes.c_void_p(hwnd)
            user32.SetParent(hp, None)
            style = int(user32.GetWindowLongW(hp, -16))
            user32.SetWindowLongW(hp, -16, (style & ~0x40000000) | 0x00CF0000 | 0x10000000)
            STATE.embedded_in_launcher = False
        return focus_game_window()
    hwnd = STATE.game_hwnd
    user32 = _u32()
    if (not hwnd or not user32.IsWindow(ctypes.c_void_p(hwnd))) and STATE.game_pid:
        hwnd, _ = _select_game_hwnd(STATE.game_pid)
    if not hwnd:
        return {"ok": False, "error": "No active game window handle found."}
    hwnd_p = ctypes.c_void_p(hwnd)
    x = int(payload.get("x", 320))
    y = int(payload.get("y", 140))
    w = max(320, int(payload.get("w", 640)))
    h = max(180, int(payload.get("h", 360)))
    style = int(user32.GetWindowLongW(hwnd_p, -16))
    if payload.get("borderless", True):
        user32.SetWindowLongW(hwnd_p, -16, (style & ~0x00CF0000) | 0x10000000)
    flags = 0x0040 | 0x0400 | 0x0020
    ok1 = user32.SetWindowPos(hwnd_p, ctypes.c_void_p(-1), x, y, w, h, flags)
    ok2 = user32.SetWindowPos(hwnd_p, ctypes.c_void_p(-2), x, y, w, h, flags)
    rect = RECT()
    user32.GetWindowRect(hwnd_p, ctypes.byref(rect))
    rect_info = {"x": rect.left, "y": rect.top, "w": rect.right - rect.left, "h": rect.bottom - rect.top, "visible": bool(user32.IsWindowVisible(hwnd_p)), "hwnd": int(hwnd), "move_ok": bool(ok1 or ok2)}
    with STATE.lock:
        STATE.game_hwnd = hwnd
        STATE.telemetry["window_rect"] = rect_info
    return {"ok": True, "window_rect": rect_info}


def embed_game_in_launcher(payload: dict[str, Any]) -> dict[str, Any]:
    if os.name != "nt":
        return {"ok": True, "mode": "live_stream", "message": "Streaming Dev Viewport."}
    user32 = _u32()
    hwnd = STATE.game_hwnd
    if (not hwnd or not user32.IsWindow(ctypes.c_void_p(hwnd))) and STATE.game_pid:
        hwnd, _ = _select_game_hwnd(STATE.game_pid)
    if not hwnd:
        return {"ok": True, "mode": "live_stream", "message": "Waiting for game window; streaming Dev Viewport."}
    launcher_hwnd = user32.FindWindowW(None, "ViceDeck")
    if launcher_hwnd and int(launcher_hwnd) != int(hwnd):
        hp = ctypes.c_void_p(hwnd)
        lhp = ctypes.c_void_p(launcher_hwnd)
        cx = max(224, int(payload.get("client_x", 240)))
        cy = max(54, int(payload.get("client_y", 220)))
        w = max(320, int(payload.get("w", 540)))
        h = max(180, int(payload.get("h", 304)))
        style = int(user32.GetWindowLongW(hp, -16))
        child_style = (style & ~(0x80000000 | 0x00C00000 | 0x00040000)) | 0x40000000 | 0x10000000
        user32.SetWindowLongW(hp, -16, child_style)
        user32.SetParent(hp, lhp)
        user32.SetWindowPos(hp, ctypes.c_void_p(0), cx, cy, w, h, 0x0460)
        user32.ShowWindow(hp, 5 if payload.get("show", True) else 0)
        rect = RECT()
        user32.GetWindowRect(hp, ctypes.byref(rect))
        rect_info = {"x": rect.left, "y": rect.top, "w": rect.right - rect.left, "h": rect.bottom - rect.top, "visible": bool(user32.IsWindowVisible(hp)), "hwnd": int(hwnd), "embedded": True}
        with STATE.lock:
            STATE.game_hwnd = hwnd
            STATE.embedded_in_launcher = True
            STATE.telemetry["window_rect"] = rect_info
        return {"ok": True, "mode": "native_child", "launcher_hwnd": int(launcher_hwnd), "rect": rect_info}
    with STATE.lock:
        STATE.embedded_in_launcher = False
    return {"ok": True, "mode": "live_stream", "message": "Streaming live viewport frames inside Developer Dashboard"}


def set_embedded_visibility(visible: bool) -> dict[str, Any]:
    if os.name == "nt" and STATE.embedded_in_launcher and STATE.game_hwnd:
        hp = ctypes.c_void_p(STATE.game_hwnd)
        if _u32().IsWindow(hp):
            _u32().ShowWindow(hp, 5 if visible else 0)
            return {"ok": True, "visible": visible}
    return {"ok": True, "visible": False, "embedded": False}


def capture_live_frame_jpeg() -> bytes | None:
    if STATE.status != "RUNNING" or os.name != "nt":
        return None
    try:
        from PIL import Image
    except ImportError:
        return None
    user32 = _u32()
    hwnd = STATE.game_hwnd
    if (not hwnd or not user32.IsWindow(ctypes.c_void_p(hwnd))) and STATE.game_pid:
        hwnd, _ = _select_game_hwnd(STATE.game_pid)
        if hwnd:
            with STATE.lock:
                STATE.game_hwnd = hwnd
    if hwnd and user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
        try:
            rect = RECT()
            user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rect))
            w, h = max(1, rect.right - rect.left), max(1, rect.bottom - rect.top)
            gdi32 = ctypes.windll.gdi32
            hdc_win = user32.GetDC(ctypes.c_void_p(hwnd))
            hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
            hbmp = gdi32.CreateCompatibleBitmap(hdc_win, w, h)
            old_obj = gdi32.SelectObject(hdc_mem, hbmp)
            if user32.PrintWindow(ctypes.c_void_p(hwnd), hdc_mem, 2):
                class BITMAPINFOHEADER(ctypes.Structure):
                    _fields_ = [
                        ("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                        ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                        ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32), ("biYPelsPerMeter", ctypes.c_int32),
                        ("biClrUsed", ctypes.c_uint32), ("biClrImportant", ctypes.c_uint32),
                    ]
                bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
                buf = ctypes.create_string_buffer(w * h * 4)
                if gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0):
                    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
                    if any(hi > 0 for _, hi in img.getextrema()):
                        out_buf = io.BytesIO()
                        img.save(out_buf, format="JPEG", quality=78)
                        gdi32.SelectObject(hdc_mem, old_obj)
                        gdi32.DeleteObject(hbmp); gdi32.DeleteDC(hdc_mem); user32.ReleaseDC(ctypes.c_void_p(hwnd), hdc_win)
                        return out_buf.getvalue()
            gdi32.SelectObject(hdc_mem, old_obj)
            gdi32.DeleteObject(hbmp); gdi32.DeleteDC(hdc_mem); user32.ReleaseDC(ctypes.c_void_p(hwnd), hdc_win)
        except Exception:
            pass
    return None


def capture_game_window() -> dict[str, Any]:
    jpg = capture_live_frame_jpeg()
    if jpg:
        out = LOGS_DIR / "last_game_frame.jpg"
        out.write_bytes(jpg)
        return {"ok": True, "source": "PrintWindow", "path": str(out), "size_bytes": len(jpg)}
    return {"ok": False, "error": "No active rendered window available to snapshot."}


def _win_priority_flag(priority: str) -> int:
    if os.name != "nt":
        return 0
    p = (priority or "normal").strip().lower()
    if p == "high":
        return 0x00000080  # HIGH_PRIORITY_CLASS
    if p == "above_normal":
        return 0x00008000  # ABOVE_NORMAL_PRIORITY_CLASS
    return 0


def build_launch_spec(opts: dict[str, Any] | None = None, stage_files: bool = False) -> dict[str, Any]:
    opts = opts or {}
    safe_mode = bool(opts.get("safe_mode"))
    with STATE.lock:
        if opts.get("display_mode") and not safe_mode:
            dm = str(opts["display_mode"])
            STATE.config["display_mode"] = dm
            STATE.config["fullscreen"] = dm == "fullscreen"
            if stage_files:
                STATE.save_config()

        rt = STATE.get_runtime()
        runtime_exe = _find_runtime_exe(rt)
        game_exe = _resolve_path(STATE.config["game"]["exe"])
        game_dir = _resolve_path(STATE.config["game"]["game_dir"])

        overlay_files: list[str] = []
        if stage_files:
            _resolve_path(rt["cache_dir"]).mkdir(parents=True, exist_ok=True)
            _resolve_path(STATE.config["game"]["data_dir"]).mkdir(parents=True, exist_ok=True)
            overlay_files = stage_overlay_mods(safe_mode=safe_mode)

        eff_env, active_mods = STATE.resolve_effective_env(safe_mode=safe_mode)
        env_prefix = str(rt.get("env_prefix") or "VICTORY_")
        proc_env = _build_runtime_proc_env(eff_env, env_prefix=env_prefix)

        cprof = str(eff_env.get("VD_CONSOLE_PROFILE", "profile-s")).replace("profile-x", "series-x").replace("profile-s", "series-s")
        if runtime_exe.is_file():
            tmpl = rt.get("launch_template")
            if not isinstance(tmpl, list) or not tmpl:
                tmpl = ["{runtime_exe}", "run", "--console", "{console_profile}", "--execute", "{game_exe}"]
            subs = {
                "{runtime_exe}": str(runtime_exe),
                "{console_profile}": cprof,
                "{game_exe}": str(game_exe),
            }
            cmd = []
            for tok in tmpl:
                s = str(tok)
                for tk, tv in subs.items():
                    s = s.replace(tk, tv)
                cmd.append(s)
            launched_name = runtime_exe.name
        else:
            cmd = [str(game_exe)]
            launched_name = game_exe.name

        dmode = "windowed" if safe_mode else str(STATE.config.get("display_mode", "windowed"))
        fullscreen = False if safe_mode else (bool(STATE.config.get("fullscreen", False)) or dmode == "fullscreen")
        win_sz = "1280x720" if safe_mode else str(STATE.config.get("window_size", "1280x720"))
        raw_args = str(STATE.config.get("launch_args", "") or "").strip()
        extra_args: list[str] = []
        if raw_args:
            try:
                extra_args = shlex.split(raw_args, posix=False)
            except ValueError:
                extra_args = raw_args.split()
        if fullscreen and "--fullscreen" not in extra_args:
            extra_args.append("--fullscreen")
        elif dmode == "windowed" and "--windowed" not in extra_args:
            extra_args.append("--windowed")
        cmd.extend(extra_args)

        return {
            "ok": True,
            "safe_mode": safe_mode,
            "runtime": rt,
            "env_prefix": env_prefix,
            "runtime_exe": str(runtime_exe),
            "runtime_exe_exists": runtime_exe.is_file(),
            "game_exe": str(game_exe),
            "game_exe_exists": game_exe.is_file(),
            "cwd": str(game_dir),
            "launched_name": launched_name,
            "cmd": cmd,
            "eff_env": eff_env,
            "proc_env": proc_env,
            "active_mods": active_mods,
            "overlay_files": overlay_files,
            "window_size": win_sz,
            "fullscreen": fullscreen,
            "borderless": False if safe_mode else dmode in ("borderless", "fullscreen"),
            "process_priority": str(STATE.config.get("process_priority", "high")),
        }


def launch_game(opts: dict[str, Any] | None = None) -> dict[str, Any]:
    opts = opts or {}
    with STATE.lock:
        if STATE.game_proc and STATE.game_proc.poll() is None:
            return {"ok": False, "error": "Session is already running."}
        spec = build_launch_spec(opts, stage_files=True)
        rt = spec["runtime"]
        game_exe = Path(spec["game_exe"])
        if not game_exe.is_file():
            return {"ok": False, "error": f"Miami Simulator executable not found at '{game_exe}'. Configure your path via Setup Wizard or Settings -> Workspace & Preflight."}

        overlay_files = spec["overlay_files"]
        if overlay_files:
            STATE.append_log(f"[launcher] Staged {len(overlay_files)} living overlay file(s).")

        save_slot = STATE.config.get("save_slot", "").strip()
        if save_slot:
            try:
                STATE.append_log(f"[launcher] {restore_save_slot(save_slot)}")
            except Exception as exc:
                STATE.append_log(f"[launcher] Checkpoint warning: {exc}")

        eff_env = spec["eff_env"]
        active_mods = spec["active_mods"]
        exit_sentinel = LOGS_DIR / f"exit_{int(time.time())}.flag"
        exit_sentinel.unlink(missing_ok=True)
        STATE.exit_file = exit_sentinel
        eff_env["VD_EXIT_FILE"] = str(exit_sentinel)
        proc_env = _build_runtime_proc_env(eff_env, env_prefix=spec.get("env_prefix", "VICTORY_"))

        cmd = spec["cmd"]
        launched_name = spec["launched_name"]
        target_w, target_h = _parse_window_wh(spec.get("window_size") or STATE.config.get("window_size", "1280x720"))
        fullscreen = spec["fullscreen"]
        borderless = spec["borderless"]
        dev_dock = opts.get("dev_dock") if isinstance(opts.get("dev_dock"), dict) else None

        ap = STATE.config.get("app_prefs") or {}
        pin_p_cores = bool(ap.get("pin_p_cores", True))
        use_high_perf_plan = bool(ap.get("high_perf_power_plan", False))

        STATE.last_crash = None
        STATE.telemetry = {"fps": 0.0, "ms": 0.0, "draws": 0, "peak_fps": 0.0, "frames": 0, "uptime_s": 0, "window_rect": None}
        launch_start_ts = time.time()
        STATE.started_at = launch_start_ts
        STATE.status = "RUNNING"
        STATE.job_kind = "game"
        mode_note = " [SAFE MODE]" if spec.get("safe_mode") else ""
        STATE.append_log(f"[launcher] Starting {launched_name} ({rt['name']}){mode_note} | Active modules: {len(active_mods)} | Priority: {spec['process_priority']}")

        cflags = (subprocess.CREATE_NEW_PROCESS_GROUP | _win_priority_flag(spec["process_priority"])) if os.name == "nt" else 0
        log_file = LOGS_DIR / f"session_{time.strftime('%Y%m%d_%H%M%S')}.log"
        STATE.game_proc = subprocess.Popen(
            cmd,
            cwd=spec["cwd"],
            env=proc_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            errors="replace",
            creationflags=cflags,
        )
        STATE.game_pid = STATE.game_proc.pid

        if pin_p_cores:
            aff_res = playability.apply_p_core_affinity(STATE.game_proc.pid)
            if aff_res.get("applied"):
                STATE.append_log(
                    f"[launcher] Pinned PID {STATE.game_proc.pid} to {aff_res.get('logical_p_cores')} logical P-cores (mask {aff_res.get('mask')})."
                )

        power_plan: playability.SessionPowerPlan | None = None
        if use_high_perf_plan:
            power_plan = playability.SessionPowerPlan()
            pp_res = power_plan.activate(True)
            if pp_res.get("applied"):
                STATE.append_log(f"[launcher] Activated high-performance power plan ({pp_res.get('guid')}).")

    def _watch_window() -> None:
        proc = STATE.game_proc
        if not proc or os.name != "nt":
            return
        target = None
        for _ in range(40):
            time.sleep(0.5)
            if proc.poll() is not None:
                return
            target, _ = _select_game_hwnd(proc.pid)
            if target:
                break
        if not target:
            return
        rect_info = (dock_game_window({**dev_dock, "borderless": True}).get("window_rect") if dev_dock and int(dev_dock.get("w", 0)) >= 240 else _center_and_focus_window(target, target_w, target_h, fullscreen, borderless))
        with STATE.lock:
            STATE.game_hwnd = target
            STATE.telemetry["window_rect"] = rect_info
        STATE.broadcast("telemetry", {"status": STATE.status, "job_kind": STATE.job_kind, "hw": STATE.hw_stats, "telemetry": STATE.telemetry})

    def _pump() -> None:
        proc = STATE.game_proc
        recent_lines: list[str] = []
        rc = 0
        try:
            if not proc:
                return
            if proc.stdout:
                with log_file.open("w", encoding="utf-8", errors="replace") as lf:
                    for line in proc.stdout:
                        lf.write(line); lf.flush(); STATE.append_log(line)
                        clean_line = ANSI_RE.sub("", line.rstrip("\r\n"))
                        if clean_line:
                            recent_lines.append(clean_line)
                            if len(recent_lines) > 40:
                                recent_lines = recent_lines[-40:]
            rc = proc.wait()
            uptime_s = max(0.0, time.time() - launch_start_ts)
            crash_info = playability.diagnose_exit_code(rc, uptime_s, recent_lines) if rc != 0 else None
            with STATE.lock:
                STATE.status = "READY"; STATE.job_kind = ""; STATE.started_at = None; STATE.game_pid = None; STATE.game_hwnd = None; STATE.telemetry["window_rect"] = None
                STATE.last_crash = crash_info
                if STATE.exit_file:
                    STATE.exit_file.unlink(missing_ok=True); STATE.exit_file = None
            STATE.append_log(f"[launcher] Session exited with code {rc}.")
            STATE.broadcast("status", {"status": "READY", "exit_code": rc})
            if crash_info:
                STATE.broadcast("crash_triage", crash_info)
            if STATE.is_close_on_play():
                STATE.broadcast("launcher_restore", {"reason": "exit", "exit_code": rc})
        finally:
            if power_plan is not None:
                power_plan.restore()

    threading.Thread(target=_watch_window, daemon=True).start()
    threading.Thread(target=_pump, daemon=True).start()
    STATE.broadcast("status", {"status": "RUNNING", "job_kind": "game"})
    if STATE.is_close_on_play():
        STATE.broadcast("launcher_minimize", {"reason": "play", "pid": STATE.game_proc.pid})
    return {"ok": True, "pid": STATE.game_proc.pid}


def stop_active_process() -> dict[str, Any]:
    killed = []
    with STATE.lock:
        if STATE.exit_file:
            try:
                STATE.exit_file.write_text("stop", encoding="utf-8")
            except Exception:
                pass
        for attr in ("game_proc", "job_proc"):
            proc = getattr(STATE, attr)
            if proc and proc.poll() is None:
                try:
                    playability.kill_process_tree(proc.pid)
                except Exception:
                    pass
                killed.append(attr)
        STATE.status = "READY"; STATE.job_kind = ""; STATE.started_at = None; STATE.game_pid = None; STATE.game_hwnd = None; STATE.embedded_in_launcher = False; STATE.telemetry["window_rect"] = None
    STATE.broadcast("status", {"status": "READY"})
    return {"ok": True, "killed": killed}


def start_background_job(kind: str, cmd: list[str], cwd: Path, env_extra: dict[str, str] | None = None) -> dict[str, Any]:
    if not cwd.is_dir():
        return {"ok": False, "error": f"Directory not found: {cwd}. Clone or initialize workspace first."}
    with STATE.lock:
        if STATE.job_proc and STATE.job_proc.poll() is None:
            return {"ok": False, "error": "Another build/warm job is currently running."}
        STATE.status = "BUILDING"; STATE.job_kind = kind
        proc_env = os.environ.copy()
        if env_extra:
            proc_env.update(env_extra)
        STATE.append_log(f"[job:{kind}] $ {' '.join(cmd)}")
        STATE.job_proc = subprocess.Popen(cmd, cwd=str(cwd), env=proc_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, errors="replace", creationflags=_no_win_flag())

    def _pump() -> None:
        proc = STATE.job_proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            STATE.append_log(line)
        rc = proc.wait()
        with STATE.lock:
            STATE.status = "READY" if STATE.game_proc is None or STATE.game_proc.poll() is not None else "RUNNING"
            STATE.job_kind = ""
        STATE.append_log(f"[job:{kind}] Finished (exit {rc}).")
        STATE.broadcast("job_done", {"kind": kind, "exit_code": rc})

    threading.Thread(target=_pump, daemon=True).start()
    STATE.broadcast("status", {"status": STATE.status, "job_kind": kind})
    return {"ok": True, "kind": kind}


def _parse_iso_age_days(ts: str) -> float:
    if not ts:
        return 365.0
    try:
        clean = ts.strip().replace("T", " ").replace("Z", "")[:19]
        dt = time.strptime(clean, "%Y-%m-%d %H:%M:%S")
        sec = time.mktime(dt)
        return max(0.0, (time.time() - sec) / 86400.0)
    except Exception:
        return 60.0


def _infer_repo_meta(slug: str, text: str = "", license_spdx: str = "", gpu_list: list[str] | None = None, tier: str = "") -> dict[str, Any]:
    blob = f"{slug} {text}".lower()
    lic = license_spdx or "GPL-3.0-or-later"
    if "xcl" in slug.lower() or "gpl-2.0" in lic.lower():
        vendor = "standalone"
        category = "standalone"
        combinable = False
        lic = "GPL-2.0-only"
    else:
        g_up = " ".join(gpu_list or []).upper()
        if "AMD" in g_up and "NVIDIA" not in g_up or any(k in blob for k in ("amd", "rdna", "wave64", "7900xtx", "belobug", "dexnom")):
            vendor = "amd" if "nvidia" not in blob else "cross"
        elif "NVIDIA" in g_up and "AMD" not in g_up or any(k in blob for k in ("nvidia", "rtx", "minivi", "vram", "3070", "5060", "5070", "8gb")):
            vendor = "nvidia"
        elif any(k in blob for k in ("cross", "dxil", "united", "omega", "flamingo", "kelvaroq", "scarlett", "victory-fork")):
            vendor = "cross"
        else:
            vendor = "cross"

        if any(k in blob for k in ("megafork", "omega", "united", "hybrid", "combined")):
            category = "megafork"
        elif tier == "tracked" or slug in {"Marvisak/VIctory", "stellarr-studio/kelvaroq", "Belobug/VIctory-Belobug-AMD", "DexNom/VIctory", "fxceless/victory-fork"}:
            category = "main"
        else:
            category = "fork"
        combinable = "gpl-2.0" not in lic.lower() and vendor != "standalone"
    return {
        "vendor": vendor,
        "category": category,
        "license": lic,
        "combinable": combinable,
        "firewall": "PASS" if combinable else "ISOLATED",
    }


def fetch_portwatch_tracker(timeout: int = 8) -> dict[str, Any]:
    headers = {"User-Agent": "ViceDeck/2.1"}
    tracker_url = str(STATE.config.get("tracker_url") or "https://portwatch-vi.xyz/data/tracker.json").strip()
    if not tracker_url.startswith("https://"):
        tracker_url = "https://portwatch-vi.xyz/data/tracker.json"
    req = urllib.request.Request(tracker_url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    efforts_by_repo: dict[str, dict[str, Any]] = {}
    efforts: list[dict[str, Any]] = []
    for eff in raw.get("efforts", []):
        repo = str(eff.get("repo") or "").strip()
        stats = eff.get("stats") or {}
        pushed = str(stats.get("pushedAt") or "")[:19].replace("T", " ")
        item = {
            "id": eff.get("id") or repo.lower(),
            "name": eff.get("name") or repo,
            "repo": repo,
            "branch": eff.get("branch") or "main",
            "tier": eff.get("tier") or "tracked",
            "gpu": eff.get("gpu") or [],
            "approach": _sanitize_tracker_text(str(eff.get("approach") or "")),
            "summary": _sanitize_tracker_text(str(eff.get("summary") or ""))[:180],
            "stars": int(stats.get("stars") or 0),
            "forks": int(stats.get("forks") or 0),
            "commits7d": int(stats.get("commits7d") or 0),
            "pushed_at": pushed,
        }
        efforts.append(item)
        if repo and "/" in repo:
            efforts_by_repo[repo.lower()] = item

    candidates: list[dict[str, Any]] = []
    for cand in raw.get("candidates", []):
        repo = str(cand.get("repo") or "").strip()
        if not repo or "/" not in repo:
            continue
        stars = int(cand.get("stars") or 0)
        if stars == 0 and re.search(r"(gta\s*(6|vi)?|grand\s*theft|rockstar)", repo, re.IGNORECASE):
            continue
        candidates.append({
            "repo": repo,
            "name": _sanitize_tracker_text(str(cand.get("name") or repo.split("/")[-1])),
            "description": _sanitize_tracker_text(str(cand.get("description") or ""))[:180],
            "language": cand.get("language") or "Rust",
            "stars": stars,
            "pushed_at": str(cand.get("pushedAt") or "")[:19].replace("T", " "),
            "sources": cand.get("sources") or ["PortWatch Scout"],
        })
    candidates.sort(key=lambda x: x["stars"], reverse=True)

    tools: list[dict[str, Any]] = []
    for tl in (raw.get("tools") or [])[:30]:
        repo = str(tl.get("repo") or "").strip()
        if not repo or "/" not in repo:
            continue
        tstats = tl.get("stats") or {}
        tools.append({
            "repo": repo,
            "name": str(tl.get("name") or repo.split("/")[-1]),
            "category": str(tl.get("category") or "tool"),
            "summary": _sanitize_tracker_text(str(tl.get("summary") or tl.get("description") or ""))[:180],
            "stars": int(tstats.get("stars") or tl.get("stars") or 0),
            "language": str(tl.get("language") or "Rust"),
        })

    changes: list[dict[str, str]] = []
    for ch in (raw.get("changes") or [])[:16]:
        changes.append({
            "date": str(ch.get("date") or ""),
            "kind": str(ch.get("kind") or "update"),
            "text": _sanitize_tracker_text(str(ch.get("text") or ""))[:180],
        })

    return {
        "ok": True,
        "updated": str(raw.get("updated") or ""),
        "efforts": efforts,
        "efforts_by_repo": efforts_by_repo,
        "candidates": candidates,
        "tools": tools,
        "changes": changes,
        "scout_queries": (raw.get("scout") or {}).get("queries") or [],
    }


def score_discovered_repo(item: dict[str, Any], query: str = "") -> dict[str, Any]:
    score = 0.0
    reasons: list[str] = []
    stars = int(item.get("stars") or 0)
    forks = int(item.get("forks") or 0)
    commits7d = int(item.get("commits7d") or 0)
    age_days = _parse_iso_age_days(str(item.get("pushed_at") or ""))

    if age_days <= 1.0:
        score += 30
        reasons.append("Updated <24h")
    elif age_days <= 7.0:
        score += 20
        reasons.append("Active this week")
    elif age_days <= 30.0:
        score += 10

    if stars > 0:
        score += min(24.0, round(math.log2(stars + 1) * 3.0, 1))
        if stars >= 25:
            reasons.append(f"{stars}★")
    if forks > 0:
        score += min(12.0, round(math.log2(forks + 1) * 2.5, 1))
    if commits7d > 0:
        score += min(15.0, round(commits7d * 0.5, 1))
        reasons.append(f"{commits7d} commits/7d")

    if "portwatch" in str(item.get("source", "")).lower():
        score += 14
        reasons.append("PortWatch verified")
    if item.get("category") == "main":
        score += 10
        reasons.append("Curated Mainline")
    elif item.get("category") == "megafork":
        score += 12
        reasons.append("MegaFork")

    blob = f"{item.get('repo', '')} {item.get('tag', '')} {item.get('description', '')}".lower()
    if any(k in blob for k in ("wave64", "vram", "dxil", "rpf", "d3d12", "8gb", "rdna", "descriptor", "upscaler", "megafork")):
        score += 8
        reasons.append("Technical patchset")
    if query:
        for tok in [t for t in query.lower().split() if len(t) >= 2]:
            if tok in blob:
                score += 9
                break

    item["score"] = min(100, max(5, int(round(score))))
    item["score_reasons"] = reasons[:4]
    return item


def get_curated_catalog() -> dict[str, Any]:
    tracked_set = {r["repo"].lower() for r in STATE.config.get("tracked_repos", []) if r.get("repo")}
    by_cat: dict[str, list[dict[str, Any]]] = {"main": [], "megafork": [], "fork": [], "standalone": []}
    for entry in STATE.config.get("tracked_repos", []):
        cat = entry.get("category") or _infer_repo_meta(entry.get("repo", ""), entry.get("tag", ""), entry.get("license", ""))["category"]
        row = {**entry, "category": cat, "already_tracked": entry.get("repo", "").lower() in tracked_set}
        by_cat.setdefault(cat, []).append(row)
    return {"ok": True, "curated": STATE.config.get("tracked_repos", []), "grouped": by_cat}


def discover_repos(query: str = "", vendor_filter: str = "all", category_filter: str = "all", include_forks: bool = True, include_portwatch: bool = True) -> dict[str, Any]:
    headers = _github_headers()
    tracked_map = {r["repo"].lower(): r for r in STATE.config.get("tracked_repos", []) if r.get("repo")}
    merged: dict[str, dict[str, Any]] = {}

    def _upsert(repo_slug: str, patch: dict[str, Any]) -> None:
        if not repo_slug or "/" not in repo_slug:
            return
        k = repo_slug.strip().lower()
        cur = merged.get(k, {"repo": repo_slug.strip(), "stars": 0, "forks": 0, "commits7d": 0, "pushed_at": "", "source": "", "tag": "", "description": ""})
        for pk, pv in patch.items():
            if pv not in (None, "", 0) or pk not in cur:
                cur[pk] = pv
        cur["already_tracked"] = k in tracked_map
        meta = _infer_repo_meta(
            cur["repo"],
            f"{cur.get('tag', '')} {cur.get('description', '')}",
            str(cur.get("license") or ""),
            cur.get("gpu") if isinstance(cur.get("gpu"), list) else None,
            str(cur.get("tier") or ""),
        )
        for mk in ("vendor", "category", "license", "combinable", "firewall"):
            if not cur.get(mk):
                cur[mk] = meta[mk]
        merged[k] = cur

    # 1. Seed with curated catalog (works completely offline)
    for entry in STATE.config.get("tracked_repos", []):
        _upsert(entry["repo"], {
            "repo": entry["repo"],
            "tag": entry.get("tag", ""),
            "category": entry.get("category", ""),
            "vendor": entry.get("vendor", ""),
            "license": entry.get("license", "GPL-3.0-or-later"),
            "combinable": entry.get("combinable", True),
            "firewall": "PASS" if entry.get("combinable", True) else "ISOLATED",
            "source": "Curated Catalog",
            "description": entry.get("tag", ""),
        })

    pw_updated = ""
    # 2. Enrich from live PortWatch tracker (efforts + Scout candidates)
    if include_portwatch:
        try:
            pw = fetch_portwatch_tracker(timeout=6)
            pw_updated = pw.get("updated", "")
            for eff in pw.get("efforts", []):
                if eff.get("repo"):
                    _upsert(eff["repo"], {
                        "repo": eff["repo"],
                        "tag": eff.get("approach") or eff.get("name"),
                        "description": eff.get("summary") or "",
                        "stars": eff.get("stars", 0),
                        "forks": eff.get("forks", 0),
                        "commits7d": eff.get("commits7d", 0),
                        "pushed_at": eff.get("pushed_at", ""),
                        "gpu": eff.get("gpu", []),
                        "tier": eff.get("tier", "tracked"),
                        "source": "PortWatch Effort",
                    })
            for cand in pw.get("candidates", []):
                _upsert(cand["repo"], {
                    "repo": cand["repo"],
                    "tag": cand.get("name") or "Scout Candidate",
                    "description": cand.get("description") or "",
                    "stars": cand.get("stars", 0),
                    "pushed_at": cand.get("pushed_at", ""),
                    "source": "PortWatch Scout",
                })
        except Exception:
            pass

    # 3. GitHub search queries + Fork tree crawl
    clean_q = query.strip()
    gh_queries = [f"{clean_q} in:name,description,readme" if clean_q else "victory-nvidia OR megafork OR MiniVI OR kelvaroq"]
    if not clean_q:
        gh_queries.append("Victory-United OR VIctory-Belobug OR d3d12_xs OR rdna2 shader")

    etag_cache = CACHE_DIR / "github_etag_cache.json"
    rate_limited = False
    for q_str in gh_queries:
        if rate_limited:
            break
        try:
            url = f"https://api.github.com/search/repositories?q={quote(q_str)}&sort=updated&per_page=15"
            sdata, meta = updater.github_get_json(url, headers, etag_cache, timeout=6)
            if meta.get("rate_limited"):
                rate_limited = True
            for it in (sdata or {}).get("items", []):
                spdx = (it.get("license") or {}).get("spdx_id") or "GPL-3.0-or-later"
                _upsert(it.get("full_name", ""), {
                    "repo": it.get("full_name", ""),
                    "tag": (it.get("description") or it.get("name") or "GitHub Repo")[:64],
                    "description": _sanitize_tracker_text(str(it.get("description") or ""))[:180],
                    "stars": int(it.get("stargazers_count") or 0),
                    "forks": int(it.get("forks_count") or 0),
                    "pushed_at": str(it.get("pushed_at") or "")[:19].replace("T", " "),
                    "license": spdx,
                    "source": "GitHub Search",
                })
        except urllib.error.HTTPError as he:
            if he.code in (403, 429):
                rate_limited = True
        except Exception:
            pass

    if include_forks and not rate_limited:
        for base_fork in ("Marvisak/VIctory", "stellarr-studio/kelvaroq"):
            try:
                furl = f"https://api.github.com/repos/{base_fork}/forks?sort=stargazers&per_page=12"
                flist, meta = updater.github_get_json(furl, headers, etag_cache, timeout=5)
                if meta.get("rate_limited"):
                    rate_limited = True
                for it in (flist or []):
                    spdx = (it.get("license") or {}).get("spdx_id") or "GPL-3.0-or-later"
                    _upsert(it.get("full_name", ""), {
                        "repo": it.get("full_name", ""),
                        "tag": f"Fork of {base_fork.split('/')[1]}",
                        "description": _sanitize_tracker_text(str(it.get("description") or ""))[:180],
                        "stars": int(it.get("stargazers_count") or 0),
                        "forks": int(it.get("forks_count") or 0),
                        "pushed_at": str(it.get("pushed_at") or "")[:19].replace("T", " "),
                        "license": spdx,
                        "source": f"Fork Tree ({base_fork.split('/')[0]})",
                    })
            except urllib.error.HTTPError as he:
                if he.code in (403, 429):
                    rate_limited = True
            except Exception:
                pass

    results = [score_discovered_repo(item, clean_q) for item in merged.values()]
    if vendor_filter and vendor_filter != "all":
        results = [r for r in results if r.get("vendor") == vendor_filter]
    if category_filter and category_filter != "all":
        results = [r for r in results if r.get("category") == category_filter]
    if clean_q:
        toks = [t for t in clean_q.lower().split() if len(t) >= 2]
        filtered = [r for r in results if any(t in f"{r.get('repo','')} {r.get('tag','')} {r.get('description','')} {r.get('source','')}".lower() for t in toks)]
        if filtered:
            results = filtered

    results.sort(key=lambda r: (r.get("score", 0), r.get("stars", 0)), reverse=True)
    return {
        "ok": True,
        "query": clean_q,
        "count": len(results),
        "rate_limited": rate_limited,
        "portwatch_updated": pw_updated,
        "results": results[:50],
    }


class UpdateSensor:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.updates: list[dict[str, Any]] = []
        self.baseline: dict[str, Any] = {"tracker_updated": "", "repos": {}}
        self.tracker_updated: str = ""
        self.last_checked: str = ""
        self.portwatch_changes: list[dict[str, str]] = []
        self.portwatch_candidates: list[dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        if UPDATE_STATE_PATH.is_file():
            try:
                data = json.loads(UPDATE_STATE_PATH.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict):
                    self.updates = list(data.get("updates") or [])
                    self.baseline = data.get("baseline") or {"tracker_updated": "", "repos": {}}
                    self.tracker_updated = str(data.get("tracker_updated") or "")
                    self.last_checked = str(data.get("last_checked") or "")
                    self.portwatch_changes = list(data.get("portwatch_changes") or [])
                    self.portwatch_candidates = list(data.get("portwatch_candidates") or [])
            except Exception:
                pass

    def _save(self) -> None:
        with self.lock:
            tmp = UPDATE_STATE_PATH.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps({
                    "updates": self.updates[:60],
                    "baseline": self.baseline,
                    "tracker_updated": self.tracker_updated,
                    "last_checked": self.last_checked,
                    "portwatch_changes": self.portwatch_changes[:20],
                    "portwatch_candidates": self.portwatch_candidates[:20],
                }, indent=2),
                encoding="utf-8",
            )
            tmp.replace(UPDATE_STATE_PATH)

    def start(self) -> None:
        if os.environ.get("VICEDECK_NO_AUTO_UPDATE_POLL") == "1":
            return

        def _loop() -> None:
            if STATE._stop_event.wait(8):
                return
            while not STATE._stop_event.is_set():
                try:
                    with STATE.lock:
                        ap = STATE.config.get("app_prefs") or {}
                        running = STATE.status == "RUNNING"
                        low_overhead = bool(ap.get("low_overhead_game_mode", True))
                        auto_check = bool(ap.get("auto_check_updates", True))
                        auto_apply = bool(ap.get("auto_apply_updates", False))
                    if not (running and low_overhead):
                        self.check_now(quiet=True)
                        if auto_check:
                            try:
                                lu = check_launcher_update()
                                with STATE.lock:
                                    STATE.launcher_update_info = lu
                                    ready_now = STATE.status == "READY"
                                STATE.broadcast("launcher_update", lu)
                                if (
                                    lu.get("update_available")
                                    and auto_apply
                                    and not lu.get("needs_upstream_config")
                                    and ready_now
                                ):
                                    STATE.append_log(
                                        f"[self-update] Auto-applying ViceDeck update ({lu.get('remote_sha') or lu.get('tag_name') or 'latest'})..."
                                    )
                                    apply_launcher_self_update(restart=True)
                            except Exception:
                                pass
                except Exception:
                    pass
                interval_min = max(5, int(STATE.config.get("update_check_interval_min", 15)))
                if STATE._stop_event.wait(interval_min * 60):
                    break

        threading.Thread(target=_loop, daemon=True).start()

    def _upsert_update(self, entry: dict[str, Any]) -> bool:
        with self.lock:
            existing = next((u for u in self.updates if u.get("repo") == entry.get("repo") and u.get("sha") == entry.get("sha")), None)
            if existing:
                return False
            self.updates.insert(0, entry)
            self.updates = self.updates[:60]
            return True

    def check_now(self, quiet: bool = False) -> dict[str, Any]:
        headers = _github_headers()
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")
        new_found = 0
        pw_ok = False
        efforts_by_repo: dict[str, dict[str, Any]] = {}

        # 1. Sense PortWatch tracker changes + latest pushedAt timestamps
        try:
            pw = fetch_portwatch_tracker(timeout=7)
            pw_ok = True
            self.tracker_updated = pw.get("updated", "")
            self.portwatch_changes = pw.get("changes", [])
            self.portwatch_candidates = pw.get("candidates", [])[:15]
            if pw.get("tools"):
                with STATE.lock:
                    STATE.tracker_summary = {**(STATE.tracker_summary or {}), "tools": pw.get("tools", [])}
            efforts_by_repo = pw.get("efforts_by_repo", {})
            prev_pw = self.baseline.get("tracker_updated", "")
            if prev_pw and self.tracker_updated and prev_pw != self.tracker_updated and self.portwatch_changes:
                top_ch = self.portwatch_changes[0]
                if self._upsert_update({
                    "id": uuid.uuid4().hex[:8],
                    "repo": "portwatch-tracker",
                    "source": "PortWatch Snapshot",
                    "vendor": "cross",
                    "category": "tracker",
                    "sha": self.tracker_updated[:10],
                    "subject": top_ch.get("text") or "PortWatch tracker updated",
                    "pushed_at": self.tracker_updated[:19].replace("T", " "),
                    "commits7d": 0,
                    "firewall_ok": True,
                    "status": "new",
                }):
                    new_found += 1
            self.baseline["tracker_updated"] = self.tracker_updated
        except Exception:
            pass

        # 2. Check tracked repos against PortWatch efforts, GitHub commits API, & local clones
        repo_base = self.baseline.setdefault("repos", {})
        rate_limited = False
        gh_checked = 0
        tracked_list = STATE.config.get("tracked_repos", [])
        local_rt_by_upstream = {str(r.get("upstream", "")).lower(): r for r in STATE.config.get("runtimes", []) if r.get("upstream")}

        for tr in tracked_list:
            slug = str(tr.get("repo") or "").strip()
            if "/" not in slug:
                continue
            k = slug.lower()
            prev = repo_base.get(k, {})
            pw_eff = efforts_by_repo.get(k)
            latest_sha = prev.get("sha", "")
            latest_msg = prev.get("subject", "")
            latest_pushed = (pw_eff or {}).get("pushed_at") or prev.get("pushed_at", "")
            commits7d = int((pw_eff or {}).get("commits7d") or 0)

            # Check local git HEAD if cloned
            rt_match = local_rt_by_upstream.get(k)
            local_head = ""
            if rt_match:
                rdir = _resolve_path(rt_match["repo_path"])
                if (rdir / ".git").exists():
                    rc_h, out_h = _run_git(rdir, ["rev-parse", "--short=10", "HEAD"], timeout=3)
                    if rc_h == 0:
                        local_head = out_h.strip()

            # Check live GitHub commits API (capped per cycle so unauthenticated IP stays safe)
            if not rate_limited and gh_checked < 10:
                try:
                    clist, meta = updater.github_get_json(
                        f"https://api.github.com/repos/{slug}/commits?per_page=1",
                        headers,
                        CACHE_DIR / "github_etag_cache.json",
                        timeout=4,
                    )
                    if meta.get("rate_limited"):
                        rate_limited = True
                    gh_checked += 1
                    if isinstance(clist, list) and clist:
                        c0 = clist[0]
                        latest_sha = str(c0.get("sha") or "")[:10]
                        cmeta = c0.get("commit") or {}
                        latest_msg = _sanitize_tracker_text((cmeta.get("message") or "").splitlines()[0][:110])
                        latest_pushed = str((cmeta.get("committer") or {}).get("date") or latest_pushed)[:19].replace("T", " ")
                except urllib.error.HTTPError as he:
                    if he.code in (403, 429):
                        rate_limited = True
                except Exception:
                    pass

            changed_by_sha = bool(latest_sha and prev.get("sha") and latest_sha != prev.get("sha"))
            changed_by_local = bool(latest_sha and local_head and not latest_sha.startswith(local_head[:7]))
            changed_by_pw = bool(pw_eff and prev.get("pushed_at") and latest_pushed and latest_pushed > prev.get("pushed_at"))
            first_pw_hot = bool(pw_eff and not prev and commits7d > 0)

            if changed_by_sha or changed_by_local or changed_by_pw or first_pw_hot:
                fw_ok = bool(tr.get("combinable", True)) and "gpl-2.0" not in str(tr.get("license", "")).lower()
                tag_sha = latest_sha or (latest_pushed[:10] if latest_pushed else "HEAD")
                subj = latest_msg or (pw_eff or {}).get("summary") or f"Upstream activity ({commits7d} commits/7d)"
                if self._upsert_update({
                    "id": uuid.uuid4().hex[:8],
                    "repo": slug,
                    "source": "Local Ahead" if changed_by_local else ("PortWatch Effort" if (changed_by_pw or first_pw_hot) else "GitHub Commit"),
                    "vendor": tr.get("vendor", "cross"),
                    "category": tr.get("category", "fork"),
                    "sha": tag_sha,
                    "subject": subj[:120],
                    "pushed_at": latest_pushed,
                    "commits7d": commits7d,
                    "runtime_id": rt_match["id"] if rt_match else "",
                    "firewall_ok": fw_ok,
                    "status": "new",
                }):
                    new_found += 1

            repo_base[k] = {"sha": latest_sha, "subject": latest_msg, "pushed_at": latest_pushed}

        self.last_checked = now_str
        self._save()
        if new_found > 0 or not quiet:
            STATE.append_log(f"[updates] Checked PortWatch + {len(tracked_list)} repos -> {new_found} new update(s).")
            STATE.broadcast("updates_found", self.status_payload())
        return self.status_payload()

    def status_payload(self) -> dict[str, Any]:
        with self.lock:
            return {
                "ok": True,
                "last_checked": self.last_checked,
                "tracker_updated": self.tracker_updated,
                "new_count": len([u for u in self.updates if u.get("status") == "new"]),
                "updates": self.updates,
                "portwatch_changes": self.portwatch_changes,
                "portwatch_candidates": self.portwatch_candidates,
                "interval_min": int(STATE.config.get("update_check_interval_min", 15)),
            }

    def integrate(self, update_id: str, repo: str, sha: str, target_runtime_id: str, strategy: str = "queue_approval") -> dict[str, Any]:
        tgt_rt = target_runtime_id or STATE.config.get("active_runtime", "nvidia_combined_diag")
        upd = next((u for u in self.updates if (update_id and u.get("id") == update_id) or (repo and u.get("repo") == repo)), None)
        slug = (upd or {}).get("repo") or repo
        c_sha = (upd or {}).get("sha") or sha or "HEAD"
        subj = (upd or {}).get("subject") or f"Integrate upstream update from {slug}"

        if not slug or "/" not in slug:
            return {"ok": False, "error": "Select a GitHub owner/repo update to integrate."}

        res_msg = ""
        if strategy == "pull_runtime":
            rt_match = next((r for r in STATE.config.get("runtimes", []) if str(r.get("upstream", "")).lower() == slug.lower()), None)
            r_out = install_runtime_repo(rt_match["id"]) if rt_match else None
            if r_out:
                res_msg = f"Started {r_out.get('kind', 'sync')} on {rt_match['name']}."
            else:
                safe = re.sub(r"[^a-z0-9_-]+", "-", slug.lower()).strip("-")
                dest = _resolve_path(STATE.config.get("workspace_dir", "./workspace")) / "runtimes" / safe
                if (dest / ".git").exists():
                    r_out = start_background_job(f"pull:{safe}", ["git", "-C", str(dest), "pull", "--ff-only"], dest)
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    r_out = start_background_job(f"clone:{safe}", ["git", "clone", "--depth=50", f"https://github.com/{slug}.git", str(dest)], dest.parent)
                res_msg = f"Cloning/pulling {slug} into ./workspace/runtimes/{safe}."
        elif strategy == "cherry_pick":
            comb = combine_commit_into_runtime(tgt_rt, slug, c_sha, True)
            if not comb.get("ok"):
                return comb
            res_msg = comb.get("message", "Cherry-picked upstream commit cleanly.")
        elif strategy == "merge_megafork":
            agg = aggregate_repos(tgt_rt, [slug], mode="combine_branch")
            if not agg.get("ok"):
                return agg
            r0 = (agg.get("results") or [{}])[0]
            if r0.get("status") in ("blocked", "error", "conflict"):
                return {"ok": False, "error": r0.get("detail", "MegaFork merge failed.")}
            res_msg = r0.get("detail", f"Merged {slug} into MegaFork branch.")
        else:
            fw_ok, fw_reason = check_license_firewall(tgt_rt, slug)
            if not fw_ok:
                return {"ok": False, "error": fw_reason}
            items = load_approvals()
            item = {
                "id": uuid.uuid4().hex[:8],
                "runtime_id": tgt_rt,
                "source_repo": slug,
                "sha": c_sha[:12],
                "full_sha": c_sha,
                "subject": subj[:120],
                "note": "Queued from Update Sensor",
                "author": CHAT_HUB.store.get("handle", "Pilot"),
                "firewall_ok": fw_ok,
                "firewall_reason": fw_reason,
                "status": "pending",
                "reviewer": "",
                "created_at": time.strftime("%Y-%m-%d %H:%M"),
            }
            items.insert(0, item)
            save_approvals(items[:60])
            CHAT_HUB.send_text("fork-approvals", f"[Update #{item['id']}] {slug}@{item['sha']} -> {tgt_rt} | {subj}")
            res_msg = f"Queued approval #{item['id']} ({fw_reason})."

        if upd:
            upd["status"] = "integrated"
            upd["resolution"] = res_msg
            self._save()
        STATE.append_log(f"[updates] Integrated {slug} ({strategy}): {res_msg}")
        return {"ok": True, "message": res_msg, "status": self.status_payload(), "approvals": load_approvals()}

    def dismiss(self, update_id: str) -> dict[str, Any]:
        with self.lock:
            for u in self.updates:
                if u.get("id") == update_id:
                    u["status"] = "dismissed"
            self._save()
        return self.status_payload()


UPDATE_SENSOR = UpdateSensor()


def build_megafork(name: str, base_repo: str, source_repos: list[str], vendor: str = "cross", auto_build: bool = False, dry_run: bool = False) -> dict[str, Any]:
    clean_name = name.strip() or "My Custom MegaFork"
    slug = re.sub(r"[^a-z0-9_-]+", "-", clean_name.lower()).strip("-") or f"megafork-{int(time.time())}"
    base = base_repo.strip() or "Marvisak/VIctory"
    if "/" not in base and not Path(base).exists():
        return {"ok": False, "error": "Base repository must be owner/repo format."}

    base_fw_ok, base_fw_reason = check_license_firewall("nvidia_combined_diag", base)
    if not base_fw_ok:
        return {"ok": False, "error": f"Base repo {base} blocked by GPL-2.0 Firewall: {base_fw_reason}"}

    audit_report: list[dict[str, str]] = []
    allowed_sources: list[str] = []
    for s in source_repos:
        s_clean = str(s).strip()
        if not s_clean or s_clean.lower() == base.lower():
            continue
        fw_ok, fw_reason = check_license_firewall("nvidia_combined_diag", s_clean)
        if not fw_ok:
            audit_report.append({"repo": s_clean, "status": "blocked", "detail": fw_reason})
        else:
            allowed_sources.append(s_clean)
            if dry_run:
                audit_report.append({"repo": s_clean, "status": "ready", "detail": fw_reason})

    ws_root = _resolve_path(STATE.config.get("workspace_dir", "./workspace"))
    repo_dir = ws_root / "runtimes" / slug
    branch_name = f"megafork/{slug}"
    try:
        rel_repo_path = "./" + repo_dir.relative_to(ROOT).as_posix()
    except ValueError:
        rel_repo_path = str(repo_dir)
    try:
        rel_cache_path = "./" + (ws_root / "cache" / slug).relative_to(ROOT).as_posix()
    except ValueError:
        rel_cache_path = str(ws_root / "cache" / slug)

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "runtime_id": f"megafork_{slug.replace('-', '_')}",
            "name": clean_name,
            "base_repo": base,
            "branch": branch_name,
            "repo_path": rel_repo_path,
            "report": audit_report,
            "message": f"Dry-run MegaFork plan: base {base} + {len(allowed_sources)} firewall-approved fork(s).",
        }

    # Real local git clone & merge pipeline
    try:
        repo_dir.parent.mkdir(parents=True, exist_ok=True)
        base_url = f"https://github.com/{base}.git" if not base.startswith(("http://", "https://", "file://")) and not Path(base).exists() else base
        if not (repo_dir / ".git").exists():
            rc_c, out_c = _run_git(repo_dir.parent, ["clone", "--depth=50", base_url, str(repo_dir)], timeout=90)
            if rc_c != 0:
                return {"ok": False, "error": f"Failed to clone base repo {base}: {out_c[:220]}"}
        else:
            _run_git(repo_dir, ["fetch", "origin", "--depth=30"], timeout=30)

        rc_b, out_b = _run_git(repo_dir, ["checkout", "-B", branch_name], timeout=10)
        if rc_b != 0:
            return {"ok": False, "error": f"Failed to create branch {branch_name}: {out_b}"}

        for s_slug in allowed_sources:
            r_name = re.sub(r"[^A-Za-z0-9_-]+", "-", s_slug.lower())
            s_url = f"https://github.com/{s_slug}.git" if not s_slug.startswith(("http://", "https://", "file://")) and not Path(s_slug).exists() else s_slug
            rems = _run_git(repo_dir, ["remote"])[1].splitlines()
            if r_name not in rems:
                _run_git(repo_dir, ["remote", "add", r_name, s_url])
            rc_f, out_f = _run_git(repo_dir, ["fetch", r_name, "HEAD", "--depth=30", "--no-tags"], timeout=45)
            if rc_f != 0:
                audit_report.append({"repo": s_slug, "status": "fetch_error", "detail": out_f[:140]})
                continue
            rc_m, out_m = _run_git(repo_dir, ["merge", "--no-ff", "--allow-unrelated-histories", "-m", f"MegaFork merge {s_slug} via ViceDeck", "FETCH_HEAD"], timeout=25)
            if rc_m != 0:
                _run_git(repo_dir, ["merge", "--abort"])
                audit_report.append({"repo": s_slug, "status": "conflict", "detail": "Merge conflict rolled back cleanly."})
            else:
                audit_report.append({"repo": s_slug, "status": "merged", "detail": out_m.splitlines()[0] if out_m else "Merged cleanly."})

        manifest = {
            "name": clean_name,
            "base_repo": base,
            "vendor": vendor,
            "branch": branch_name,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "report": audit_report,
        }
        (repo_dir / "VICEDECK_MEGAFORK.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        rt_id = f"megafork_{slug.replace('-', '_')}"
        new_rt = {
            "id": rt_id,
            "name": clean_name,
            "vendor": vendor or "cross",
            "repo_path": rel_repo_path,
            "branch": branch_name,
            "upstream": base,
            "license": "GPL-3.0-or-later",
            "standalone_only": False,
            "exe_path": f"{rel_repo_path}/target/release/victory.exe",
            "cache_dir": rel_cache_path,
            "build_profile": "release",
            "build_args": ["--locked", "--release"],
            "notes": f"Custom MegaFork built from {base} + {len(allowed_sources)} fork(s).",
        }
        with STATE.lock:
            rts = [r for r in STATE.config.get("runtimes", []) if r.get("id") != rt_id]
            rts.insert(0, new_rt)
            STATE.config["runtimes"] = rts
            STATE.config["active_runtime"] = rt_id
            STATE.save_config()

        if auto_build and (repo_dir / "Cargo.toml").is_file():
            start_background_job(f"build:{rt_id}", ["cargo", "build", *new_rt["build_args"]], repo_dir)

        msg = f"Created & activated MegaFork '{clean_name}' on branch {branch_name}."
        STATE.append_log(f"[megafork] {msg}")
        return {"ok": True, "dry_run": False, "runtime_id": rt_id, "branch": branch_name, "repo_path": str(repo_dir), "report": audit_report, "message": msg, "state": STATE.snapshot()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def scan_workshop_repos() -> dict[str, Any]:
    headers = _github_headers()
    tracker_summary: dict[str, Any] = {}
    efforts_by_repo: dict[str, dict[str, Any]] = {}
    try:
        pw = fetch_portwatch_tracker(timeout=7)
        efforts_by_repo = pw.get("efforts_by_repo", {})
        top = [{
            "name": eff.get("name"),
            "repo": eff.get("repo", ""),
            "stars": eff.get("stars", 0),
            "commits7d": eff.get("commits7d", 0),
            "pushed_at": eff.get("pushed_at", ""),
        } for eff in pw.get("efforts", [])[:10]]
        tracker_summary = {
            "summary": f"{len(pw.get('efforts', []))} PortWatch efforts (updated {pw.get('updated', '')[:10]})",
            "top": top,
            "tools": pw.get("tools", []),
            "updated": pw.get("updated", ""),
        }
    except Exception as exc:
        tracker_summary = {"error": str(exc)[:80]}

    prev_map = {r["repo"]: r for r in STATE.workshop_cache}
    results: list[dict[str, Any]] = []
    rate_limited = False
    for entry in STATE.config.get("tracked_repos", []):
        repo = entry["repo"]
        prev = prev_map.get(repo, {})
        pw_eff = efforts_by_repo.get(repo.lower(), {})
        row = {
            "repo": repo,
            "tag": entry.get("tag", ""),
            "category": entry.get("category") or _infer_repo_meta(repo, entry.get("tag", ""), entry.get("license", ""))["category"],
            "vendor": entry.get("vendor", "cross"),
            "license": entry.get("license", "GPL-3.0-or-later"),
            "combinable": bool(entry.get("combinable", True)),
            "stars": pw_eff.get("stars") or prev.get("stars", 0),
            "pushed_at": pw_eff.get("pushed_at") or prev.get("pushed_at", ""),
            "commits7d": pw_eff.get("commits7d") or prev.get("commits7d", 0),
            "latest_commit": prev.get("latest_commit", "Ready to fetch commits"),
            "latest_sha": prev.get("latest_sha", ""),
            "status": "ok",
        }
        if "GPL-2.0" in row["license"] or row["vendor"] == "standalone":
            row["combinable"] = False
        if not rate_limited and "/" in repo:
            try:
                data, meta = updater.github_get_json(
                    f"https://api.github.com/repos/{repo}",
                    headers,
                    CACHE_DIR / "github_etag_cache.json",
                    timeout=4,
                )
                if meta.get("rate_limited"):
                    rate_limited = True
                spdx = (data.get("license") or {}).get("spdx_id") or row["license"]
                row["license"] = spdx
                row["stars"] = int(data.get("stargazers_count", 0))
                row["pushed_at"] = (data.get("pushed_at") or "")[:19].replace("T", " ")
                if "GPL-2.0" in spdx:
                    row["combinable"] = False
            except urllib.error.HTTPError as he:
                if he.code in (403, 429):
                    rate_limited = True
                row["status"] = f"HTTP {he.code}"
            except Exception:
                pass
        results.append(row)

    with STATE.lock:
        STATE.workshop_cache = results
        STATE.tracker_summary = tracker_summary
    STATE.broadcast("workshop", {"repos": results, "tracker": tracker_summary})
    return {"ok": True, "repos": results, "tracker": tracker_summary}


PROTECTED_USER_PATHS = {"config.json", "workspace", ".vicedeck.local.json", "chat_store.json", "approvals.json", "update_state.json", "logs", ".git"}


def _extract_repo_slugs(raw_text: str = "", repos_list: list[Any] | None = None) -> list[dict[str, Any]]:
    extracted: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(slug: str, meta: dict[str, Any] | None = None) -> None:
        clean = slug.strip().strip("/").removesuffix(".git")
        parts = clean.split("/")
        if len(parts) < 2:
            return
        owner, repo = parts[0], parts[1]
        if owner.lower() in {"http:", "https:", "github.com", "orgs", "users", "topics", "search", "explore", "settings"}:
            return
        if not re.match(r"^[A-Za-z0-9_.-]+$", owner) or not re.match(r"^[A-Za-z0-9_.-]+$", repo):
            return
        canonical = f"{owner}/{repo}"
        k = canonical.lower()
        if k in seen:
            return
        seen.add(k)
        row = dict(meta or {})
        row["repo"] = canonical
        extracted.append(row)

    for it in (repos_list or []):
        if isinstance(it, str):
            raw_text = f"{raw_text}\n{it}"
        elif isinstance(it, dict) and it.get("repo"):
            _add(str(it["repo"]), it)

    txt = (raw_text or "").strip()
    if txt.startswith(("{", "[")):
        try:
            parsed = json.loads(txt)
            arr = parsed.get("tracked_repos", []) if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else [])
            for item in arr:
                if isinstance(item, str):
                    _add(item)
                elif isinstance(item, dict) and item.get("repo"):
                    _add(str(item["repo"]), item)
            if extracted:
                return extracted
        except Exception:
            pass

    for m in re.finditer(r"https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", txt, re.IGNORECASE):
        _add(m.group(1))
    for m in re.finditer(r"git@github\.com:([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", txt, re.IGNORECASE):
        _add(m.group(1))
    for line in re.split(r"[\r\n,;\s]+", txt):
        tok = line.strip().strip("\"'<>[]()")
        if "/" in tok and not tok.startswith(("http", "git@", ".", "/")):
            _add(tok)
    return extracted


def import_watched_repos(text: str = "", repos_list: list[Any] | None = None, pin: bool = False) -> dict[str, Any]:
    candidates = _extract_repo_slugs(text, repos_list)
    if not candidates:
        return {"ok": False, "error": "No valid GitHub repositories (owner/repo or https://github.com/owner/repo) detected."}

    headers = _github_headers()
    rate_limited = False
    gh_looked = 0
    added = 0
    updated = 0

    with STATE.lock:
        tracked = list(STATE.config.get("tracked_repos", []))
        by_lower = {str(r.get("repo", "")).lower(): r for r in tracked if r.get("repo")}

    for cand in candidates:
        slug = cand["repo"]
        desc = str(cand.get("tag") or "")
        lic = str(cand.get("license") or "")
        if not rate_limited and gh_looked < 15:
            try:
                gdata, meta = updater.github_get_json(
                    f"https://api.github.com/repos/{slug}",
                    headers,
                    CACHE_DIR / "github_etag_cache.json",
                    timeout=4,
                )
                if meta.get("rate_limited"):
                    rate_limited = True
                gh_looked += 1
                lic = (gdata.get("license") or {}).get("spdx_id") or lic or "GPL-3.0-or-later"
                desc = _sanitize_tracker_text(str(gdata.get("description") or ""))[:64] or desc
            except urllib.error.HTTPError as he:
                if he.code in (403, 429):
                    rate_limited = True
            except Exception:
                pass

        meta = _infer_repo_meta(slug, desc, lic)
        entry = {
            "repo": slug,
            "tag": cand.get("tag") or desc or f"Watched {meta['category'].title()}",
            "category": cand.get("category") or meta["category"],
            "vendor": cand.get("vendor") or meta["vendor"],
            "license": lic or meta["license"],
            "combinable": bool(meta["combinable"]),
            "pinned": bool(pin or cand.get("pinned", False)),
        }
        k = slug.lower()
        if k in by_lower:
            by_lower[k].update(entry)
            updated += 1
        else:
            by_lower[k] = entry
            tracked.append(entry)
            added += 1

    with STATE.lock:
        STATE.config["tracked_repos"] = tracked
        STATE.save_config()
    STATE.append_log(f"[watchlist] Imported {added} new, updated {updated} watched repo(s).")
    return {"ok": True, "added": added, "updated": updated, "count": len(candidates), "rate_limited": rate_limited, "state": STATE.snapshot()}


def toggle_pin_repo(repo_slug: str, pinned: bool | None = None) -> dict[str, Any]:
    slug_l = repo_slug.strip().lower()
    if not slug_l:
        return {"ok": False, "error": "Repository slug required."}
    found = None
    with STATE.lock:
        for r in STATE.config.get("tracked_repos", []):
            if str(r.get("repo", "")).lower() == slug_l:
                r["pinned"] = (not bool(r.get("pinned"))) if pinned is None else bool(pinned)
                found = r
                break
        if found:
            STATE.save_config()
    if not found:
        return {"ok": False, "error": f"Tracked repository '{repo_slug}' not found."}
    return {"ok": True, "repo": found["repo"], "pinned": bool(found["pinned"]), "state": STATE.snapshot()}


def _normalize_upstream_slug(raw: str) -> str:
    txt = str(raw or "").strip().rstrip("/")
    if not txt:
        return ""
    m = re.search(r"github\.com[:/]([^/\s]+/[^/\s]+)", txt, re.IGNORECASE)
    if m:
        txt = m.group(1)
    if txt.lower().endswith(".git"):
        txt = txt[:-4]
    return txt.strip("/")


def _resolve_launcher_upstream() -> tuple[str, str]:
    up = _normalize_upstream_slug(STATE.config.get("launcher_upstream") or "")
    br = str(STATE.config.get("launcher_branch") or "main").strip() or "main"
    if up.lower() == "vicedeck-community/vicedeck":
        up = ""
    if (ROOT / ".git").exists() and not up:
        for rname in ("upstream", "origin"):
            rc, rurl = _run_git(ROOT, ["remote", "get-url", rname], timeout=3)
            if rc == 0 and "github.com" in rurl:
                parsed = _normalize_upstream_slug(rurl)
                if parsed:
                    up = parsed
                    break
    return up, br


def check_launcher_update(channel_ovr: str = "") -> dict[str, Any]:
    upstream, branch = _resolve_launcher_upstream()
    ap = STATE.config.get("app_prefs") or {}
    channel = (channel_ovr or ap.get("update_channel") or "branch").strip().lower()
    if channel not in ("branch", "release"):
        channel = "branch"

    is_git = (ROOT / ".git").exists()
    needs_cfg = not upstream
    local_sha = ""
    if is_git:
        rc, out = _run_git(ROOT, ["rev-parse", "HEAD"], timeout=3)
        if rc == 0:
            local_sha = out.strip()
    else:
        local_sha = str(STATE.config.get("launcher_commit_sha") or "").strip()

    remote_sha, remote_subj, remote_date, check_err = "", "", "", ""
    tag_name, zip_url = "", ""
    changelog: list[dict[str, Any]] = []
    etag_cache = CACHE_DIR / "github_etag_cache.json"
    gh_headers = _github_headers()

    if not upstream:
        check_err = "Standalone local mode (no upstream repo linked yet). Paste your ViceDeck GitHub owner/repo (or URL) above when published, or install a Local Update ZIP."
    else:
        try:
            rel_info = updater.check_release_channel(upstream, channel, branch, gh_headers, etag_cache)
            remote_sha = str(rel_info.get("remote_sha") or "")
            remote_subj = _sanitize_tracker_text(str(rel_info.get("subject") or ""))[:100]
            remote_date = str(rel_info.get("date") or "")
            tag_name = str(rel_info.get("tag_name") or "")
            zip_url = str(rel_info.get("zip_url") or "")
            changelog = updater.fetch_update_changelog(upstream, local_sha, branch, gh_headers, etag_cache)
        except urllib.error.HTTPError as he:
            if he.code == 404:
                needs_cfg = True
                check_err = f"Repository '{upstream}' not found on GitHub (404). Verify the repo exists and is public, or add a local GitHub PAT in Developer Dashboard."
            else:
                check_err = f"HTTP {he.code}: {he.reason}"[:120]
        except Exception as exc:
            check_err = str(exc)[:120]

    if channel == "release":
        local_tag = str(STATE.config.get("launcher_release_tag") or STATE.config.get("launcher_version") or "").strip().lstrip("v")
        remote_tag = tag_name.strip().lstrip("v")
        if remote_sha and re.match(r"^[0-9a-fA-F]{7,40}$", remote_sha) and local_sha:
            update_avail = not remote_sha.lower().startswith(local_sha[:10].lower())
        elif remote_tag:
            update_avail = (remote_tag != local_tag) if local_tag else True
        else:
            update_avail = bool(remote_sha and not local_sha and not is_git)
    else:
        update_avail = bool(remote_sha and local_sha and not remote_sha.lower().startswith(local_sha[:10].lower())) or bool(remote_sha and not local_sha and not is_git)

    return {
        "ok": True,
        "upstream": upstream,
        "branch": branch,
        "channel": channel,
        "tag_name": tag_name,
        "zip_url": zip_url,
        "mode": "git" if is_git else "zip",
        "needs_upstream_config": needs_cfg,
        "local_sha": local_sha[:10] if local_sha else ("zip-install" if not is_git else ""),
        "remote_sha": remote_sha[:10] if remote_sha else "",
        "remote_subject": remote_subj,
        "remote_date": remote_date,
        "update_available": update_avail,
        "changelog": changelog,
        "backups": updater.list_update_backups(ROOT),
        "rate_limit": updater.get_rate_limit_status(),
        "protected_paths": sorted(PROTECTED_USER_PATHS),
        "check_error": check_err,
    }


def _schedule_launcher_restart() -> None:
    def _restart_soon() -> None:
        time.sleep(0.5)
        STATE.stop_background()
        for srv_key in ("p2p_server", "http_server"):
            srv = _SERVER_REFS.get(srv_key)
            if srv is not None:
                try:
                    srv.shutdown()
                except Exception:
                    pass
                try:
                    srv.server_close()
                except Exception:
                    pass
                _SERVER_REFS[srv_key] = None
        STATE.p2p_server = None
        STATE.http_server = None

        if os.environ.get("VICEDECK_SUPERVISED") == "1":
            os._exit(0)

        filtered_argv: list[str] = []
        raw_argv = list(sys.argv[1:])
        idx = 0
        while idx < len(raw_argv):
            tok = raw_argv[idx]
            if tok == "--wait-pid":
                idx += 2
                continue
            if tok.startswith("--wait-pid="):
                idx += 1
                continue
            filtered_argv.append(tok)
            idx += 1

        try:
            subprocess.Popen(
                [sys.executable, str(APP_DIR / "server.py"), *filtered_argv, "--wait-pid", str(os.getpid())],
                cwd=str(ROOT),
                creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP | _no_win_flag()) if os.name == "nt" else 0,
            )
        except Exception:
            pass
        os._exit(0)

    threading.Thread(target=_restart_soon, daemon=True).start()


def apply_launcher_zip_upload(filename: str, content_b64: str, restart: bool = True) -> dict[str, Any]:
    if not content_b64:
        return {"ok": False, "error": "Missing update ZIP payload."}
    try:
        raw_bytes = base64.b64decode(content_b64)
        apply_res = updater.stage_and_apply_zip_update(raw_bytes, ROOT, PROTECTED_USER_PATHS)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": f"Failed extracting update ZIP: {exc}"}
    updated_files = apply_res["updated_files"]
    STATE.append_log(f"[self-update] Applied {len(updated_files)} file(s) from local ZIP '{filename}'.")
    if restart:
        _schedule_launcher_restart()
    return {
        "ok": True,
        "restarting": bool(restart),
        "mode": "zip-upload",
        "backup_id": apply_res.get("backup_id", ""),
        "updated_files": updated_files[:30],
        "message": f"Applied {len(updated_files)} file(s) from {filename}. {'Restarting ViceDeck...' if restart else 'Ready.'}",
    }


def apply_launcher_self_update(upstream_ovr: str = "", branch_ovr: str = "", restart: bool = True, dry_run: bool = False, restart_only: bool = False, channel_ovr: str = "") -> dict[str, Any]:
    if restart_only:
        STATE.append_log("[self-update] Restarting ViceDeck cleanly on user request.")
        if restart:
            _schedule_launcher_restart()
        return {"ok": True, "restarting": bool(restart), "mode": "restart", "message": "Restarting ViceDeck cleanly..."}

    clean_ovr = _normalize_upstream_slug(upstream_ovr)
    clean_chan = channel_ovr.strip().lower()
    if clean_ovr or branch_ovr.strip() or clean_chan in ("branch", "release"):
        with STATE.lock:
            if clean_ovr:
                STATE.config["launcher_upstream"] = clean_ovr
            if branch_ovr.strip():
                STATE.config["launcher_branch"] = branch_ovr.strip()
            if clean_chan in ("branch", "release"):
                STATE.config.setdefault("app_prefs", {})["update_channel"] = clean_chan
            STATE.save_config()

    info = check_launcher_update(clean_chan)
    upstream = clean_ovr or info["upstream"]
    branch = branch_ovr.strip() or info["branch"]
    channel = info["channel"]
    mode = info["mode"]

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "mode": mode,
            "channel": channel,
            "upstream": upstream,
            "branch": branch,
            "local_sha": info["local_sha"],
            "remote_sha": info["remote_sha"],
            "update_available": info["update_available"],
            "protected_paths": info["protected_paths"],
            "message": f"Dry-run: would pull {upstream} ({branch}) via {mode.upper()} preserving {', '.join(sorted(PROTECTED_USER_PATHS))}.",
        }

    if not upstream or upstream.lower() == "vicedeck-community/vicedeck":
        return {
            "ok": False,
            "needs_upstream_config": True,
            "error": "Standalone local mode (no upstream repo linked yet). Paste your ViceDeck GitHub owner/repo (or URL) above, or use 'Install Local Update ZIP'.",
        }

    updated_files: list[str] = []
    backup_id = ""
    if mode == "git":
        url = f"https://github.com/{upstream}.git" if "/" in upstream and not upstream.startswith(("http://", "https://")) else upstream
        rc_s, st_out = _run_git(ROOT, ["status", "--short"], timeout=5)
        stashed = False
        if rc_s == 0 and st_out.strip():
            rc_st, _ = _run_git(ROOT, ["stash", "push", "-u", "-m", "vicedeck-autoupdate"], timeout=10)
            stashed = (rc_st == 0)
        fetch_ref = f"refs/tags/{info['tag_name']}" if (channel == "release" and info.get("tag_name")) else branch
        rc_f, out_f = _run_git(ROOT, ["fetch", url, fetch_ref, "--depth=30"], timeout=45)
        if rc_f != 0:
            if stashed:
                _run_git(ROOT, ["stash", "pop"], timeout=10)
            low_err = out_f.lower()
            if "repository not found" in low_err or "not found" in low_err:
                return {
                    "ok": False,
                    "needs_upstream_config": True,
                    "error": f"Repository '{upstream}' was not found on GitHub. Check the owner/repo spelling (or set a PAT for private repos), or use 'Install Local Update ZIP'.",
                }
            return {"ok": False, "error": f"Failed fetching {upstream} ({fetch_ref}): {out_f[:180]}"}
        rc_m, out_m = _run_git(ROOT, ["merge", "--ff-only", "FETCH_HEAD"], timeout=15)
        if rc_m != 0:
            rc_m2, out_m2 = _run_git(ROOT, ["merge", "--no-edit", "FETCH_HEAD"], timeout=15)
            if rc_m2 != 0:
                _run_git(ROOT, ["merge", "--abort"], timeout=5)
                if stashed:
                    _run_git(ROOT, ["stash", "pop"], timeout=10)
                return {"ok": False, "error": f"Update merge conflict (aborted cleanly): {out_m2[:180]}"}
        if stashed:
            _run_git(ROOT, ["stash", "pop"], timeout=10)
        _, diff_out = _run_git(ROOT, ["diff", "--name-only", "HEAD@{1}..HEAD"], timeout=5)
        updated_files = diff_out.splitlines()[:40] or ["git fast-forward complete"]
    else:
        zip_url = info.get("zip_url") or f"https://github.com/{upstream}/archive/refs/heads/{branch}.zip"
        try:
            dl_headers = _github_headers()
            dl_headers["Accept"] = "application/octet-stream, application/zip, */*"
            req = urllib.request.Request(zip_url, headers=dl_headers)
            with urllib.request.urlopen(req, timeout=45) as resp:
                zbytes = resp.read()
        except urllib.error.HTTPError as he:
            if he.code == 404:
                return {
                    "ok": False,
                    "needs_upstream_config": True,
                    "error": f"Repository '{upstream}' was not found on GitHub (404). Check the owner/repo spelling or use 'Install Local Update ZIP'.",
                }
            return {"ok": False, "error": f"Failed downloading update ZIP from {zip_url}: {he}"}
        except Exception as exc:
            return {"ok": False, "error": f"Failed downloading update ZIP from {zip_url}: {exc}"}
        try:
            apply_res = updater.stage_and_apply_zip_update(zbytes, ROOT, PROTECTED_USER_PATHS)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        updated_files = apply_res["updated_files"]
        backup_id = str(apply_res.get("backup_id") or "")
        with STATE.lock:
            if info.get("remote_sha"):
                STATE.config["launcher_commit_sha"] = info["remote_sha"]
            if info.get("tag_name"):
                STATE.config["launcher_release_tag"] = info["tag_name"]
            STATE.save_config()

    STATE.append_log(f"[self-update] Updated {len(updated_files)} item(s) from {upstream}@{branch} ({mode}).")
    if restart:
        _schedule_launcher_restart()

    return {
        "ok": True,
        "restarting": bool(restart),
        "mode": mode,
        "channel": channel,
        "upstream": upstream,
        "branch": branch,
        "backup_id": backup_id,
        "updated_files": updated_files[:30],
        "message": f"Updated {len(updated_files)} file(s) from {upstream}. {'Restarting ViceDeck...' if restart else 'Ready.'}",
    }


def fetch_source_commits(repo_slug: str, count: int = 8) -> dict[str, Any]:
    entry = next((r for r in STATE.config["tracked_repos"] if r["repo"] == repo_slug), None)
    if not entry:
        return {"ok": False, "error": f"Unknown repository: {repo_slug}"}
    if not entry.get("combinable") or "GPL-2.0" in entry.get("license", ""):
        return {"ok": False, "error": "BLOCKED BY LICENSE FIREWALL: GPL-2.0-only / standalone repos cannot be cherry-picked into GPL-3.0 branches."}
    data, _ = updater.github_get_json(
        f"https://api.github.com/repos/{repo_slug}/commits?per_page={count}",
        _github_headers(),
        CACHE_DIR / "github_etag_cache.json",
        timeout=8,
    )
    commits = [{
        "sha": c["sha"][:10],
        "full_sha": c["sha"],
        "date": c["commit"]["committer"]["date"][:19].replace("T", " "),
        "author": c["commit"]["author"]["name"],
        "message": c["commit"]["message"].splitlines()[0][:100],
    } for c in (data or [])]
    return {"ok": True, "repo": repo_slug, "commits": commits, "source": "api"}


def check_license_firewall(runtime_id: str, source_repo: str) -> tuple[bool, str]:
    rt = STATE.get_runtime(runtime_id)
    if rt.get("standalone_only") or "GPL-2.0" in rt.get("license", ""):
        return False, "Target runtime is GPL-2.0 standalone and isolated from cross-branch combines."
    entry = next((r for r in STATE.config.get("tracked_repos", []) if r["repo"] == source_repo), None)
    if not entry:
        return True, "Custom source repository (manual review advised)."
    if not entry.get("combinable") or "GPL-2.0" in entry.get("license", ""):
        return False, f"Blocked by GPL-2.0 License Firewall ({source_repo} is {entry.get('license', 'standalone')})."
    return True, f"Compatible GPL-3.0 firewall pass ({entry.get('vendor', 'cross').upper()})."


def combine_commit_into_runtime(runtime_id: str, source_repo: str, commit_sha: str, apply_commit: bool = True) -> dict[str, Any]:
    fw_ok, fw_msg = check_license_firewall(runtime_id, source_repo)
    if not fw_ok:
        return {"ok": False, "error": fw_msg}
    rt = STATE.get_runtime(runtime_id)
    repo_dir = _resolve_path(rt["repo_path"])
    if not (repo_dir / ".git").exists():
        return {"ok": False, "error": f"Runtime repo is not cloned yet at {repo_dir}."}
    remote_name = re.sub(r"[^A-Za-z0-9_-]+", "-", source_repo.lower())
    url = f"https://github.com/{source_repo}.git"
    try:
        remotes = subprocess.check_output(["git", "-C", str(repo_dir), "remote"], text=True, creationflags=_no_win_flag()).splitlines()
        if remote_name not in remotes:
            subprocess.check_call(["git", "-C", str(repo_dir), "remote", "add", remote_name, url], creationflags=_no_win_flag())
        subprocess.check_call(["git", "-C", str(repo_dir), "fetch", remote_name, "--depth=40", "--no-tags"], creationflags=_no_win_flag())
        cp = subprocess.run(["git", "-C", str(repo_dir), "cherry-pick", "--no-commit", commit_sha], capture_output=True, text=True, creationflags=_no_win_flag())
        if cp.returncode != 0:
            subprocess.run(["git", "-C", str(repo_dir), "cherry-pick", "--abort"], capture_output=True, creationflags=_no_win_flag())
            subprocess.run(["git", "-C", str(repo_dir), "reset", "--hard", "HEAD"], capture_output=True, creationflags=_no_win_flag())
            return {"ok": False, "error": f"Merge conflict (rolled back cleanly): {cp.stderr.strip()[:220]}"}
        if apply_commit:
            subprocess.check_call(["git", "-C", str(repo_dir), "commit", "-m", f"Combine ({source_repo} {commit_sha[:8]}) via ViceDeck"], creationflags=_no_win_flag())
        msg = f"Applied {commit_sha[:8]} from {source_repo} onto {rt['name']}."
        STATE.append_log(f"[combiner] {msg}")
        return {"ok": True, "message": msg}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def get_rsi_runs(limit: int = 12) -> list[dict[str, Any]]:
    runs_root = _resolve_path(STATE.config["game"].get("runs_dir", "./workspace/runs"))
    out: list[dict[str, Any]] = []
    if not runs_root.is_dir():
        return out
    for d in sorted([x for x in runs_root.iterdir() if x.is_dir()], key=lambda x: x.stat().st_mtime, reverse=True)[:limit]:
        sf = d / "summary.json"
        if not sf.is_file():
            continue
        try:
            data = json.loads(sf.read_text(encoding="utf-8-sig", errors="replace"))
        except Exception:
            continue
        out.append({
            "run_name": data.get("run_name") or d.name,
            "console": data.get("console") or "profile-s",
            "elapsed_s": round(_num(data.get("elapsed_s")), 1),
            "peak_vram_mb": int(_num(data.get("peak_vram_mb"))),
            "peak_ws_mb": round(_num(data.get("peak_ws_mb")), 1),
            "peak_priv_mb": round(_num(data.get("peak_priv_mb")), 1),
            "pso_before_kb": round(_num(data.get("pso_cache_before_kb")), 1),
            "pso_after_kb": round(_num(data.get("pso_cache_after_kb")), 1),
            "captured_count": len(data.get("captured_pngs") or []),
            "non_black_count": int(_num(data.get("non_black_count"))),
            "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(d.stat().st_mtime)),
        })
    return out


def get_feed_24h() -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    if "UPDATE_SENSOR" in globals():
        upd_list = [u for u in UPDATE_SENSOR.updates if u.get("status") == "new"]
        if upd_list:
            u0 = upd_list[0]
            items.append({
                "id": f"upd_{u0.get('id')}",
                "category": "UPDATE SENSOR",
                "source": u0.get("source") or "PortWatch",
                "age": "New",
                "title": f"{len(upd_list)} Upstream Update(s): {u0.get('repo')}",
                "body": u0.get("subject") or "New commit or effort snapshot ready to review and integrate.",
                "action_tab": "repositories",
                "cta": "Inspect Updates",
            })
        elif UPDATE_SENSOR.portwatch_changes:
            c0 = UPDATE_SENSOR.portwatch_changes[0]
            items.append({
                "id": "pw_latest",
                "category": "PORTWATCH PULSE",
                "source": "portwatch-vi.xyz",
                "age": c0.get("date") or "Today",
                "title": "PortWatch Live Effort & Scout Snapshot",
                "body": c0.get("text") or "PortWatch tracker synchronized with ViceDeck.",
                "action_tab": "repositories",
                "cta": "Open Sensor",
            })
    runs = get_rsi_runs(2)
    if runs:
        r0 = runs[0]
        items.append({
            "id": f"rsi_{r0['run_name']}",
            "category": "TELEMETRY",
            "source": "Workspace Runs",
            "age": "Today",
            "title": f"{r0['run_name']} — Peak VRAM {r0['peak_vram_mb']} MB",
            "body": f"{r0['console']} · Elapsed {r0['elapsed_s']}s · PSO Cache {r0['pso_before_kb']} -> {r0['pso_after_kb']} KB.",
            "action_tab": "dev",
            "cta": "Open Telemetry",
        })
    socials = [
        {
            "id": "soc_amd_nvidia",
            "platform": "COMMUNITY",
            "handle": "AMD + NVIDIA Hub",
            "age": "Live",
            "title": "Miami Simulator Unified Hardware Presets",
            "body": "Side-by-side NVIDIA 8GB VRAM Guard and AMD RDNA2/RDNA3 Wave64 compute profiles tuned for clean 800x450 launch.",
            "url": "tab:settings",
            "cta": "Open Presets",
        },
        {
            "id": "soc_approvals",
            "platform": "APPROVALS",
            "handle": "GPL-2.0 Firewall",
            "age": "Active",
            "title": "Peer Commit Approval Queue & License Firewall",
            "body": "Submit fork commits for review, validate GPL-3.0 compatibility automatically, and push decisions into #fork-approvals.",
            "url": "tab:repositories",
            "cta": "Review Queue",
        },
        {
            "id": "soc_p2p",
            "platform": "P2P MESH",
            "handle": "UDP 18429 Direct",
            "age": "Direct",
            "title": "Off-Discord LAN & Tailscale Chat Channels",
            "body": "Auto-discover local peers on UDP 18429 or connect remote teammates over VPN with zero third-party chat servers.",
            "url": "tab:messages",
            "cta": "Open Messages",
        },
        {
            "id": "soc_ai",
            "platform": "AI WORKBENCH",
            "handle": "Zero-Key + Ollama",
            "age": "Ready",
            "title": "Structured AI Prompt Bundles & Local LLM Triage",
            "body": "Copy telemetry + approval context in one click or point ViceDeck at local Ollama / LM Studio in Developer Dashboard.",
            "url": "tab:dev",
            "cta": "Open AI Workbench",
        },
        {
            "id": "soc_guide",
            "platform": "DOCS / GUIDE",
            "handle": "Built-In Manual",
            "age": "Updated",
            "title": "Complete Living Folders & Distribution Setup Guide",
            "body": "Step-by-step walkthrough covering Miami Simulator paths, shared repo bundles, approvals, P2P, and AI setup.",
            "url": "tab:guide",
            "cta": "Read Guide",
        },
    ]
    for s in socials[:2]:
        items.append({"id": s["id"], "category": s["platform"], "source": s["handle"], "age": s["age"], "title": s["title"], "body": s["body"], "action_tab": "guide", "cta": "Open Guide"})
    for idx, n in enumerate(STATE.config.get("news", [])):
        items.append({"id": f"news_{idx}", "category": n.get("tag", "UPDATE"), "source": "ViceDeck Release", "age": "Today", "title": n.get("title", ""), "body": n.get("body", ""), "action_tab": "news", "cta": "All News"})
    try:
        tw = fetch_twitter_sentiment_feed(force_refresh=False)
        if tw.get("ok") and tw.get("sentiment"):
            sent = tw["sentiment"]
            items.insert(0, {
                "id": "tw_sentiment_pulse",
                "category": f"X PULSE · {sent.get('overall', 'BULLISH').upper()}",
                "source": f"{sent.get('bullish_pct', 0)}% Bullish · {sent.get('total', 0)} posts",
                "age": "Live",
                "title": f"Community X / Twitter Sentiment: {sent.get('overall', 'Bullish')} ({', '.join(sent.get('trending_tags', [])[:3])})",
                "body": (tw.get("tweets") or [{}])[0].get("text", "Live community updates across PortWatch, RDNA3, and 8GB stacks."),
                "action_tab": "news",
                "cta": "Open X Feed",
            })
    except Exception:
        pass
    return {"ok": True, "items": items[:8], "socials": socials, "updated": time.strftime("%H:%M:%S")}


_TWITTER_CACHE: dict[str, Any] = {"ts": 0.0, "payload": None}

_POS_WORDS = {
    "breakthrough", "playable", "smooth", "boost", "fast", "faster", "stable", "fixed",
    "fix", "ready", "improved", "improve", "clean", "unlocked", "reclaim", "gain", "wins",
    "release", "released", "synced", "passes", "great", "solid", "in-game", "world", "booting",
    "boots", "60fps", "co-op", "multiplayer", "support", "wave64", "async",
}
_NEG_WORDS = {
    "crash", "crashes", "stall", "stalls", "broken", "fail", "fails", "issue", "bug", "bugs",
    "slow", "freeze", "hang", "drop", "warning", "blocked", "conflict", "leak", "regression",
    "revert", "stutter", "artifact", "error", "outage",
}


def _score_sentiment(text: str) -> dict[str, Any]:
    toks = re.findall(r"[a-z0-9_-]+", (text or "").lower())
    pos = sum(1 for t in toks if t in _POS_WORDS)
    neg = sum(1 for t in toks if t in _NEG_WORDS)
    raw = pos - neg
    score = round(max(-1.0, min(1.0, raw / max(2.0, float(pos + neg or 1)))), 2)
    if pos > neg:
        label = "bullish"
    elif neg > pos:
        label = "cautious"
    else:
        label = "neutral"
    return {"label": label, "score": score, "pos": pos, "neg": neg}


def _strip_html(raw: str) -> str:
    txt = html.unescape(str(raw or ""))
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _parse_rss_entries(xml_bytes: bytes, source_label: str, limit: int = 8) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    root_el = ET.fromstring(xml_bytes)
    items = root_el.findall(".//item")
    if not items:
        items = root_el.findall(".//{http://www.w3.org/2005/Atom}entry")
    for el in items[:limit]:
        title = ""
        link = ""
        pub = "Recent"
        for tag in ("title", "{http://www.w3.org/2005/Atom}title"):
            node = el.find(tag)
            if node is not None and node.text:
                title = node.text
                break
        desc_node = el.find("description") or el.find("{http://www.w3.org/2005/Atom}summary")
        link_node = el.find("link")
        if link_node is not None:
            link = (link_node.text or link_node.attrib.get("href") or "").strip()
        date_node = el.find("pubDate") or el.find("{http://www.w3.org/2005/Atom}published")
        if date_node is not None and date_node.text:
            pub = date_node.text.strip()[:22]
        body_txt = _sanitize_tracker_text(_strip_html((desc_node.text if desc_node is not None else "") or title))
        clean_title = _sanitize_tracker_text(_strip_html(title))
        text = clean_title if len(clean_title) >= len(body_txt) or clean_title in body_txt else f"{clean_title} — {body_txt}"
        text = text[:260]
        if text:
            out.append({
                "handle": source_label,
                "display_name": source_label.lstrip("@"),
                "source": "RSS / X Feed",
                "text": text,
                "url": link if link.startswith("https://") else "",
                "age": pub,
                "tags": re.findall(r"#[A-Za-z0-9_]+", text)[:4],
            })
    return out


def fetch_twitter_sentiment_feed(force_refresh: bool = False) -> dict[str, Any]:
    now = time.time()
    tw_cfg = STATE.config.get("twitter_feed") or {}
    handles = list(tw_cfg.get("handles") or ["@PortWatchVI", "@ItsNotRexed", "@MarvisakDev", "@BelobugAMD", "@ViceDeckHub"])
    topics = list(tw_cfg.get("topics") or ["#PortWatch", "#MiamiSimulator", "#VIctory", "#Leonida", "#RDNA3", "#VRAM8GB"])
    rss_urls = list(tw_cfg.get("rss_urls") or [])

    if not force_refresh and _TWITTER_CACHE["payload"] and (now - _TWITTER_CACHE["ts"]) < 300:
        cached = dict(_TWITTER_CACHE["payload"])
        cached["handles"] = handles
        cached["topics"] = topics
        cached["rss_urls"] = rss_urls
        return cached

    posts: list[dict[str, Any]] = []
    # 1. User-configured public RSS / Nitter RSS feeds
    for rurl in rss_urls[:5]:
        u = str(rurl).strip()
        if not u.startswith(("https://", "http://")):
            continue
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "ViceDeck/2.3"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                parsed = _parse_rss_entries(resp.read(), f"@{urlparse(u).netloc.split('.')[0]}", limit=4)
                posts.extend(parsed)
        except Exception:
            pass

    # 2. Live PortWatch / community efforts & changelog -> structured X-style pulse cards
    if "UPDATE_SENSOR" in globals():
        for idx, ch in enumerate((UPDATE_SENSOR.portwatch_changes or [])[:4]):
            txt = _sanitize_tracker_text(str(ch.get("text") or ""))
            if txt:
                h = handles[idx % len(handles)] if handles else "@PortWatchVI"
                posts.append({
                    "id": f"pw_tw_{idx}",
                    "handle": h,
                    "display_name": h.lstrip("@"),
                    "source": "PortWatch X Pulse",
                    "text": f"{txt} #PortWatch #MiamiSimulator",
                    "url": f"https://x.com/search?q={quote('#PortWatch OR #MiamiSimulator')}",
                    "age": str(ch.get("date") or "Today"),
                    "tags": ["#PortWatch", "#MiamiSimulator"],
                })
        for idx, u in enumerate((UPDATE_SENSOR.updates or [])[:4]):
            repo = str(u.get("repo") or "")
            subj = _sanitize_tracker_text(str(u.get("subject") or ""))
            if repo and subj:
                handle_guess = "@" + re.sub(r"[^A-Za-z0-9_]", "", repo.split("/")[0])[:18]
                posts.append({
                    "id": f"upd_tw_{idx}",
                    "handle": handle_guess,
                    "display_name": repo,
                    "source": "Repo Activity",
                    "text": f"New commit activity on {repo}: {subj} #{repo.split('/')[-1].replace('-', '')[:16]}",
                    "url": f"https://x.com/search?q={quote(repo)}",
                    "age": str(u.get("pushed_at") or "Today")[:10],
                    "tags": [t for t in topics[:2]],
                })

    # 3. Public RSS community pulse (gracefully optional; silent when offline)
    try:
        gnews = "https://news.google.com/rss/search?q=portwatch+OR+victory+emulator+OR+leonida+xbox+pc&hl=en-US&gl=US&ceid=US:en"
        req = urllib.request.Request(gnews, headers={"User-Agent": "Mozilla/5.0 ViceDeck/2.3"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            for item in _parse_rss_entries(resp.read(), "@CommunityNews", limit=4):
                item["id"] = f"rss_{len(posts)}"
                item["tags"] = topics[:2]
                posts.append(item)
    except Exception:
        pass

    # 4. Curated baseline community updates (guarantees rich signal even 100% offline)
    baseline = [
        {
            "id": "base_1",
            "handle": "@PortWatchVI",
            "display_name": "PortWatch Tracker",
            "source": "X / Community Pulse",
            "text": "Async DXIL shader pipeline warmup + 1024px mip reclamation deliver stable frame pacing on 8GB NVIDIA & AMD RDNA2 laptops. #PortWatch #VRAM8GB",
            "url": "https://x.com/search?q=%23PortWatch%20%23VRAM8GB",
            "age": "Today",
            "tags": ["#PortWatch", "#VRAM8GB"],
        },
        {
            "id": "base_2",
            "handle": "@BelobugAMD",
            "display_name": "RDNA Wave64 Lab",
            "source": "X / Dev Notes",
            "text": "RDNA3 Wave64 compute barrier tuning cut descriptor sync stalls dramatically across dense urban zones. Feedback welcome on Radeon 6000/7000! #RDNA3 #VIctory",
            "url": "https://x.com/search?q=%23RDNA3",
            "age": "Today",
            "tags": ["#RDNA3", "#VIctory"],
        },
        {
            "id": "base_3",
            "handle": "@ItsNotRexed",
            "display_name": "Leonida Upstream",
            "source": "X / Dev Notes",
            "text": "Reminder: watch memory residency limits during high-speed traversal on 8GB cards — minor texture swap stutter reported without card-buffer clamp. #Leonida",
            "url": "https://x.com/search?q=%23Leonida",
            "age": "Today",
            "tags": ["#Leonida", "#VRAM8GB"],
        },
        {
            "id": "base_4",
            "handle": "@ViceDeckHub",
            "display_name": "ViceDeck Community",
            "source": "X / Release",
            "text": "Multi-fork Hydra & MegaFork builds now stage Multiplayer Co-Op bridges + Ultimate ASI Loader directly inside ./workspace/mods/overlay/. #MiamiSimulator #PortWatch",
            "url": "https://x.com/search?q=%23MiamiSimulator",
            "age": "Today",
            "tags": ["#MiamiSimulator", "#PortWatch"],
        },
    ]
    seen_texts = {p["text"][:60].lower() for p in posts}
    for b in baseline:
        if b["text"][:60].lower() not in seen_texts:
            posts.append(b)

    scored: list[dict[str, Any]] = []
    pos_cnt = neu_cnt = neg_cnt = 0
    tag_counts: dict[str, int] = {}
    score_sum = 0.0
    for idx, p in enumerate(posts[:24]):
        s = _score_sentiment(p["text"])
        if s["label"] == "bullish":
            pos_cnt += 1
        elif s["label"] == "cautious":
            neg_cnt += 1
        else:
            neu_cnt += 1
        score_sum += float(s["score"])
        for tg in p.get("tags", []):
            tag_counts[tg] = tag_counts.get(tg, 0) + 1
        row = dict(p)
        row.setdefault("id", f"tw_{idx}")
        row["sentiment"] = s["label"]
        row["sentiment_score"] = s["score"]
        scored.append(row)

    total = max(1, len(scored))
    bull_pct = round((pos_cnt / total) * 100)
    caut_pct = round((neg_cnt / total) * 100)
    neut_pct = max(0, 100 - bull_pct - caut_pct)
    avg_score = round(score_sum / total, 2)
    overall = "Bullish" if avg_score >= 0.2 else ("Cautious" if avg_score <= -0.15 else "Mixed")
    trending = [k for k, _ in sorted(tag_counts.items(), key=lambda kv: -kv[1])[:6]] or topics[:4]

    payload = {
        "ok": True,
        "tweets": scored,
        "sentiment": {
            "overall": overall,
            "score": avg_score,
            "bullish_pct": bull_pct,
            "neutral_pct": neut_pct,
            "cautious_pct": caut_pct,
            "total": len(scored),
            "trending_tags": trending,
        },
        "handles": handles,
        "topics": topics,
        "rss_urls": rss_urls,
        "updated": time.strftime("%H:%M:%S"),
    }
    _TWITTER_CACHE["ts"] = now
    _TWITTER_CACHE["payload"] = payload
    return payload


def update_twitter_follow(action: str, value: str) -> dict[str, Any]:
    val = str(value or "").strip()
    if not val:
        return {"ok": False, "error": "Enter a @handle, #topic, or public RSS URL."}
    with STATE.lock:
        tw = STATE.config.setdefault("twitter_feed", {"handles": [], "topics": [], "rss_urls": []})
        handles = list(tw.get("handles") or [])
        topics = list(tw.get("topics") or [])
        rss_urls = list(tw.get("rss_urls") or [])
        if action == "remove":
            handles = [h for h in handles if h.lower() != val.lower()]
            topics = [t for t in topics if t.lower() != val.lower()]
            rss_urls = [u for u in rss_urls if u != val]
        else:
            if val.startswith(("https://", "http://")):
                if val not in rss_urls:
                    rss_urls.append(val)
            elif val.startswith("#"):
                if not any(t.lower() == val.lower() for t in topics):
                    topics.append(val)
            else:
                h = val if val.startswith("@") else f"@{val}"
                if not any(x.lower() == h.lower() for x in handles):
                    handles.append(h)
        tw["handles"] = handles[:20]
        tw["topics"] = topics[:20]
        tw["rss_urls"] = rss_urls[:10]
        STATE.save_config()
    _TWITTER_CACHE["ts"] = 0.0
    return fetch_twitter_sentiment_feed(force_refresh=True)


def build_dev_prompt_bundle() -> dict[str, Any]:
    snap = STATE.snapshot()
    rt = snap["active_runtime_info"]
    git = snap["git_info"]
    hw = snap["hw"]
    tel = snap["telemetry"]
    approvals = load_approvals()
    pending = [a for a in approvals if a.get("status") == "pending"]
    env_lines = "\n".join(f"{k}={v}" for k, v in sorted(snap["effective_env"].items()))
    logs = "\n".join(snap["log_tail"][-60:])
    app_lines = "\n".join(f"- [{a.get('id')}] `{a.get('source_repo')}@{a.get('sha')}` -> `{a.get('runtime_id')}` (firewall={'PASS' if a.get('firewall_ok') else 'BLOCKED'}): {a.get('subject')}" for a in pending[:10])
    md = [
        "# ViceDeck — Debug, Telemetry & Porting Prompt Bundle",
        f"- **Timestamp:** {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **Target Game:** {snap['config'].get('game', {}).get('title', 'Miami Simulator')}",
        f"- **Launcher Branch / HEAD:** `{git.get('branch')}` · `{git.get('head')}` (dirty={git.get('dirty')})",
        f"- **Active Runtime:** {rt.get('name')} (`{rt.get('vendor', 'cross')}` · `{rt.get('license')}`)",
        f"- **Hardware:** {hw.get('gpu_name')} | VRAM {hw.get('vram_used_mb')}/{hw.get('vram_total_mb')} MB | RAM {hw.get('ram_used_gb')}/{hw.get('ram_total_gb')} GB",
        f"- **Telemetry:** FPS={tel.get('fps')} ms={tel.get('ms')} draws={tel.get('draws')} rect={json.dumps(tel.get('window_rect'))}",
        "",
        "## Effective Runtime Environment Switches",
        "```env",
        env_lines,
        "```",
        "",
        "## Pending Commit Approvals",
        app_lines or "(no pending commit approvals)",
        "",
        "## Recent Process Logs (last 60 lines)",
        "```text",
        logs or "(no logs captured yet)",
        "```",
    ]
    return {"ok": True, "markdown": "\n".join(md)}


def run_ai_analysis(mode: str, user_prompt: str) -> dict[str, Any]:
    cfg = _load_local_ai_cfg()
    endpoint = cfg.get("endpoint", "").rstrip("/")
    model = cfg.get("model", "").strip()
    if not endpoint or not model:
        return {"ok": False, "error": "Set an OpenAI-compatible AI endpoint & model first, or use Copy Prompt Bundle for zero-key usage."}
    bundle = build_dev_prompt_bundle()["markdown"]
    if mode == "approvals":
        directive = "Review the pending commit approvals below for safety, AMD vs NVIDIA impact, and license compliance."
    elif mode == "logs":
        directive = "Triage recent process logs, telemetry numbers, and environment switches for performance bottlenecks or crashes."
    else:
        directive = user_prompt.strip() or "Analyze the current ViceDeck session state and suggest next optimizations."
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are an expert AMD/NVIDIA GPU runtime & systems engineer assisting a ViceDeck user concisely."},
            {"role": "user", "content": f"{directive}\n\n{bundle}"},
        ],
        "temperature": 0.2,
    }
    headers = {"Content-Type": "application/json", "User-Agent": "ViceDeck-AI/2.0"}
    if cfg.get("api_key"):
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    try:
        req = urllib.request.Request(f"{endpoint}/chat/completions", data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = (((data.get("choices") or [{}])[0]).get("message") or {}).get("content", "")
        return {"ok": True, "reply": text or "(Empty response from model)", "model": model}
    except Exception as exc:
        return {"ok": False, "error": f"AI endpoint request failed ({exc}). Make sure Ollama/LM Studio is running or use Copy Prompt Bundle."}


AGENT_TOOLS = [
    {"tool": "init_workspace", "description": "Create portable ./workspace living folders (overlay, runtimes, saves, runs, game dir).", "args_schema": {}},
    {"tool": "select_preset", "description": "Activate a hardware optimization preset (e.g. nvidia_8gb_speed, amd_rdna3_speed).", "args_schema": {"preset_id": "string"}},
    {"tool": "toggle_mod", "description": "Enable or disable a ViceDeck module by ID.", "args_schema": {"id": "string", "enabled": "boolean"}},
    {"tool": "set_env", "description": "Set a runtime environment switch (VD_*).", "args_schema": {"key": "string", "value": "string"}},
    {"tool": "scan_repos", "description": "Scan tracked shared GitHub forks and optional remote tracker.", "args_schema": {}},
    {"tool": "discover_repos", "description": "Run the ViceDeck ranking algorithm across curated repos, PortWatch tracker, GitHub Search, and fork trees.", "args_schema": {"query": "string", "vendor": "all|nvidia|amd|cross|standalone", "category": "all|main|megafork|fork|standalone"}},
    {"tool": "check_updates", "description": "Poll PortWatch and tracked GitHub repositories for newly pushed commits or efforts.", "args_schema": {}},
    {"tool": "integrate_update", "description": "Integrate a sensed repository update via queue_approval, cherry_pick, pull_runtime, or merge_megafork.", "args_schema": {"repo": "string", "sha": "string", "target_runtime_id": "string", "strategy": "string"}},
    {"tool": "build_megafork", "description": "Clone a base mainline repo and merge multiple GPL-3.0 forks into a personal MegaFork branch.", "args_schema": {"name": "string", "base_repo": "string", "source_repos": ["owner/repo"], "dry_run": "boolean"}},
    {"tool": "import_repos", "description": "Bulk-import pasted/dropped GitHub repository URLs or owner/repo lists into the watchlist.", "args_schema": {"text": "string", "pin": "boolean"}},
    {"tool": "install_runtime", "description": "Clone or pull an upstream runtime fork into ./workspace/runtimes.", "args_schema": {"runtime_id": "string"}},
    {"tool": "aggregate_forks", "description": "Audit and queue/combine multiple GPL-3.0 forks onto a runtime target.", "args_schema": {"target_runtime_id": "string", "repos": ["owner/repo"], "mode": "approval_queue|combine_branch"}},
    {"tool": "submit_approval", "description": "Submit a fork commit to the GPL-2.0 Firewall & Commit Approvals Queue.", "args_schema": {"runtime_id": "string", "source_repo": "string", "sha": "string", "subject": "string"}},
    {"tool": "approve_commit", "description": "Approve a pending commit approval request by ID.", "args_schema": {"id": "string"}},
    {"tool": "install_warehouse_mod", "description": "Install and activate a Multiplayer or Community package from the Mods Warehouse by ID.", "args_schema": {"id": "string", "clone_repo": "boolean"}},
    {"tool": "run_preflight", "description": "Verify workspace folders, executable path, runtime binary, staged mods, and GPU readiness.", "args_schema": {}},
    {"tool": "download_runtime_release", "description": "Download a prebuilt runtime binary from GitHub Releases into ./workspace/runtimes/<id>/release-bin.", "args_schema": {"runtime_id": "string"}},
    {"tool": "save_repo_locally", "description": "Clone or update a repository into ./workspace/repos for local editing and export.", "args_schema": {"repo": "string", "branch": "string", "custom_name": "string"}},
    {"tool": "run_custom_agent", "description": "Run a configured custom or friend agent by ID against a prompt and optional context.", "args_schema": {"agent_id": "string", "prompt": "string", "context_text": "string"}},
]


def _pick_os_path(kind: str, title: str, filetypes: str = "all") -> dict[str, Any]:
    if os.name != "nt":
        return {"ok": False, "error": "Native file picker requires a desktop session."}
    if kind == "folder":
        py_code = (
            "import tkinter as tk; from tkinter import filedialog; "
            "r=tk.Tk(); r.withdraw(); r.attributes('-topmost', True); "
            f"p=filedialog.askdirectory(title={title!r}); r.destroy(); print(p or '')"
        )
    else:
        ft = [("Executable", "*.exe"), ("All Files", "*.*")] if filetypes == "exe" else [("Mod Archives / Files", "*.zip;*.ini;*.cfg;*.json;*.dll;*.txt"), ("All Files", "*.*")]
        py_code = (
            "import tkinter as tk; from tkinter import filedialog; "
            "r=tk.Tk(); r.withdraw(); r.attributes('-topmost', True); "
            f"p=filedialog.askopenfilename(title={title!r}, filetypes={ft!r}); r.destroy(); print(p or '')"
        )
    try:
        out = subprocess.check_output([sys.executable, "-c", py_code], stderr=subprocess.DEVNULL, text=True, timeout=120).strip()
        if out:
            return {"ok": True, "path": out}
        return {"ok": False, "cancelled": True, "error": "Selection cancelled."}
    except Exception as exc:
        return {"ok": False, "error": f"Picker unavailable: {exc}"}


def install_mod_archive(body: dict[str, Any]) -> dict[str, Any]:
    src_path_raw = str(body.get("source_path", "")).strip()
    filename = str(body.get("filename", "")).strip()
    content_b64 = str(body.get("content_b64", "")).strip()
    raw_name = str(body.get("name", "")).strip()
    desc = str(body.get("description", "")).strip() or "Installed directly into living overlay workspace."

    tmp_file: Path | None = None
    if src_path_raw:
        src = Path(src_path_raw)
        if not src.is_file():
            return {"ok": False, "error": f"File not found: {src}"}
        filename = src.name
    elif filename and content_b64:
        raw_bytes = base64.b64decode(content_b64)
        tmp_file = LOGS_DIR / f"upload_{uuid.uuid4().hex[:8]}_{Path(filename).name}"
        tmp_file.write_bytes(raw_bytes)
        src = tmp_file
    else:
        return {"ok": False, "error": "Provide either a local file path or uploaded mod archive."}

    mod_title = raw_name or Path(filename).stem.replace("_", " ").replace("-", " ").strip() or "Installed Mod"
    mod_slug = re.sub(r"[^a-z0-9_]+", "_", mod_title.lower()).strip("_") or f"mod_{int(time.time())}"
    dest_dir = _resolve_path(STATE.config["game"]["mods_dir"]) / "overlay" / mod_slug
    dest_dir.mkdir(parents=True, exist_ok=True)
    installed_files: list[str] = []

    try:
        if src.suffix.lower() == ".zip":
            with zipfile.ZipFile(src, "r") as zf:
                for member in zf.infolist():
                    if member.is_dir():
                        continue
                    rel = Path(member.filename)
                    if rel.is_absolute() or ".." in rel.parts:
                        continue
                    out_p = (dest_dir / rel).resolve()
                    if not str(out_p).startswith(str(dest_dir.resolve())):
                        continue
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(member, "r") as mf, out_p.open("wb") as wf:
                        shutil.copyfileobj(mf, wf)
                    installed_files.append(str(rel))
        else:
            out_p = dest_dir / Path(filename).name
            shutil.copy2(src, out_p)
            installed_files.append(out_p.name)
    finally:
        if tmp_file and tmp_file.exists():
            tmp_file.unlink(missing_ok=True)

    new_mod = {
        "id": mod_slug,
        "name": mod_title,
        "game_label": STATE.config.get("game", {}).get("title", "Miami Simulator"),
        "version": "v1.0",
        "rating": 5.0,
        "author": "Installed Pack",
        "enabled": True,
        "icon": "assets/mod-controls.png",
        "description": f"{desc} ({len(installed_files)} file(s) staged in ./workspace/mods/overlay/{mod_slug})",
        "env_overrides": {},
        "config_fields": [],
    }
    with STATE.lock:
        mods = [m for m in STATE.config.get("mods", []) if m.get("id") != mod_slug]
        mods.append(new_mod)
        STATE.config["mods"] = mods
        STATE.save_config()
        STATE.mod_conflicts = playability.compute_mod_conflicts(
            _resolve_path(STATE.config["game"]["mods_dir"]), mods
        )
    STATE.sync_shared_folder(("mods",))
    STATE.append_log(f"[mods] Installed '{mod_title}' ({len(installed_files)} file(s)) to {dest_dir}")
    return {"ok": True, "mod": new_mod, "files": installed_files, "state": STATE.snapshot()}


def _default_warehouse_catalog() -> list[dict[str, Any]]:
    if STATE.config.get("mods_warehouse"):
        return list(STATE.config["mods_warehouse"])
    if CONFIG_EXAMPLE_PATH.is_file():
        try:
            ex = json.loads(CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8-sig"))
            if ex.get("mods_warehouse"):
                return list(ex["mods_warehouse"])
        except Exception:
            pass
    return []


def list_mods_warehouse() -> dict[str, Any]:
    installed_ids = {m.get("id") for m in STATE.config.get("mods", []) if m.get("id")}
    items = []
    for item in _default_warehouse_catalog():
        row = dict(item)
        row["installed"] = item.get("id") in installed_ids
        items.append(row)
    tools: list[dict[str, Any]] = []
    try:
        if STATE.tracker_summary and STATE.tracker_summary.get("tools"):
            tools = list(STATE.tracker_summary["tools"])
    except Exception:
        pass
    if not tools:
        tools = [
            {"repo": "ThirteenAG/Ultimate-ASI-Loader", "name": "Ultimate-ASI-Loader", "category": "loader", "stars": 2500, "summary": "Universal MIT ASI plugin proxy DLL loader"},
            {"repo": "breadbbbb/rpf9-explorer", "name": "rpf9-explorer", "category": "archive", "stars": 180, "summary": "RPF9 archive extractor & browser"},
            {"repo": "nullbrik/RageForge", "name": "RageForge", "category": "assets", "stars": 120, "summary": "Asset inspection & mod staging toolchain"},
            {"repo": "Ahmet-Dedeler/bcpack-rs", "name": "bcpack-rs", "category": "textures", "stars": 95, "summary": "Rust texture block compression library"},
            {"repo": "woreksami/ttpf-studio", "name": "ttpf-studio", "category": "formats", "stars": 70, "summary": "Resource format studio & container tools"},
        ]
    return {
        "ok": True,
        "warehouse": items,
        "categories": ["all", "multiplayer", "loaders", "performance", "visuals"],
        "tools": tools,
    }


def install_warehouse_mod(mod_id: str, clone_repo: bool = False) -> dict[str, Any]:
    target_id = (mod_id or "").strip()
    entry = next((w for w in _default_warehouse_catalog() if w.get("id") == target_id), None)
    if not entry:
        return {"ok": False, "error": f"Warehouse package '{target_id}' not found."}

    overlay_root = _resolve_path(STATE.config["game"]["mods_dir"]) / "overlay" / target_id
    overlay_root.mkdir(parents=True, exist_ok=True)
    staged_files: list[str] = []
    for rel_name, body in (entry.get("overlay_files") or {}).items():
        p = (overlay_root / Path(str(rel_name))).resolve()
        if str(p).startswith(str(overlay_root.resolve())):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(str(body), encoding="utf-8")
            staged_files.append(str(rel_name))

    if not staged_files:
        manifest = overlay_root / f"{target_id}.json"
        manifest.write_text(json.dumps({"id": target_id, "name": entry.get("name"), "env": entry.get("env_overrides", {})}, indent=2), encoding="utf-8")
        staged_files.append(manifest.name)

    env_ovr = {str(k): str(v) for k, v in (entry.get("env_overrides") or {}).items()}
    new_mod = {
        "id": target_id,
        "name": entry.get("name", target_id),
        "game_label": STATE.config.get("game", {}).get("title", "Miami Simulator"),
        "category": entry.get("category", "community"),
        "version": entry.get("version", "v1.0"),
        "rating": entry.get("rating", 4.8),
        "author": entry.get("author", "ViceDeck Warehouse"),
        "enabled": True,
        "icon": entry.get("icon", "assets/mod-controls.png"),
        "description": entry.get("description", ""),
        "update_note": f"Installed ({len(staged_files)} overlay file(s))",
        "has_update": False,
        "env_overrides": env_ovr,
        "overlay_files": entry.get("overlay_files") or {},
        "config_fields": [{"key": k, "label": k, "type": "text", "value": v} for k, v in list(env_ovr.items())[:2]],
    }
    with STATE.lock:
        mods = [m for m in STATE.config.get("mods", []) if m.get("id") != target_id]
        mods.append(new_mod)
        STATE.config["mods"] = mods
        STATE.config["selected_mod_id"] = target_id
        STATE.save_config()

    clone_started = False
    repo_slug = str(entry.get("repo") or "").strip()
    if clone_repo and repo_slug and "/" in repo_slug:
        tool_dir = _resolve_path(STATE.config.get("workspace_dir", "./workspace")) / "tools" / target_id
        if not (tool_dir / ".git").exists():
            tool_dir.parent.mkdir(parents=True, exist_ok=True)
            start_background_job(f"tool:{target_id}", ["git", "clone", "--depth=20", f"https://github.com/{repo_slug}.git", str(tool_dir)], tool_dir.parent)
            clone_started = True

    stage_overlay_mods()
    STATE.sync_shared_folder(("mods",))
    STATE.append_log(f"[warehouse] Installed '{new_mod['name']}' ({len(staged_files)} overlay file(s)) -> {overlay_root}")
    return {
        "ok": True,
        "mod": new_mod,
        "staged_files": staged_files,
        "clone_started": clone_started,
        "warehouse": list_mods_warehouse()["warehouse"],
        "state": STATE.snapshot(),
    }


def delete_installed_mod(mod_id: str) -> dict[str, Any]:
    target_id = (mod_id or "").strip()
    if not target_id:
        return {"ok": False, "error": "Missing mod id."}
    with STATE.lock:
        before = len(STATE.config.get("mods", []))
        STATE.config["mods"] = [m for m in STATE.config.get("mods", []) if m.get("id") != target_id]
        after = len(STATE.config["mods"])
        if before == after:
            return {"ok": False, "error": f"Mod '{target_id}' is not installed."}
        if STATE.config.get("selected_mod_id") == target_id:
            STATE.config["selected_mod_id"] = STATE.config["mods"][0]["id"] if STATE.config["mods"] else ""
        STATE.save_config()
    overlay_dir = _resolve_path(STATE.config["game"]["mods_dir"]) / "overlay" / target_id
    if overlay_dir.is_dir():
        shutil.rmtree(overlay_dir, ignore_errors=True)
    stage_overlay_mods()
    STATE.append_log(f"[mods] Removed '{target_id}'.")
    return {"ok": True, "removed_id": target_id, "state": STATE.snapshot()}


def run_preflight() -> dict[str, Any]:
    with STATE.lock:
        cfg = STATE.config
        rt = STATE.get_runtime()
        game_exe = _resolve_path(cfg.get("game", {}).get("exe", ""))
        rt_exe = _find_runtime_exe(rt)
        ws_dir = _resolve_path(cfg.get("workspace_dir", "./workspace"))
        overlay_dir = _resolve_path(cfg.get("game", {}).get("mods_dir", "./workspace/mods")) / "overlay"
        has_git = shutil.which("git") is not None
        has_cargo = shutil.which("cargo") is not None
        active_mods = [m for m in cfg.get("mods", []) if m.get("enabled")]
        mp_enabled = bool((cfg.get("multiplayer") or {}).get("enabled", True))
        gpu = dict(STATE.hw_stats)
        vram_mb = int(gpu.get("vram_total_mb") or 8192)
        gpu_name_l = str(gpu.get("gpu_name") or "").lower()
        if "amd" in gpu_name_l or "radeon" in gpu_name_l:
            rec_preset = "amd_8gb_rdna2_balanced" if vram_mb <= 9000 else "amd_rdna3_speed"
        elif vram_mb >= 11500:
            rec_preset = "nvidia_12gb_quality"
        else:
            rec_preset = "nvidia_8gb_speed"

        checks = [
            {"id": "python", "label": "Python 3.10+ Engine", "ok": sys.version_info >= (3, 10), "detail": f"Python {sys.version.split()[0]} active", "action_tab": "settings"},
            {"id": "git", "label": "Git CLI Available", "ok": has_git, "detail": "git detected on PATH" if has_git else "Install Git for repo cloning & self-updates", "action_tab": "discover"},
            {"id": "workspace", "label": "Portable Workspace Initialized", "ok": ws_dir.is_dir(), "detail": str(ws_dir) if ws_dir.is_dir() else "Click Initialize Workspace Folders", "action_tab": "settings"},
            {"id": "game_exe", "label": "Miami Simulator Executable", "ok": game_exe.is_file(), "detail": str(game_exe) if game_exe.is_file() else f"Set path in Setup Wizard or Settings ({game_exe})", "action_tab": "settings"},
            {"id": "runtime_bin", "label": f"Runtime Binary ({rt.get('name', 'Active')})", "ok": rt_exe.is_file(), "detail": str(rt_exe) if rt_exe.is_file() else f"Clone/Build {rt.get('upstream', 'runtime')} (or launch directly via exe)", "action_tab": "repositories"},
            {"id": "cargo", "label": "Rust Cargo Toolchain (Optional Build)", "ok": has_cargo, "detail": "cargo ready for source builds" if has_cargo else "Install rustup only if compiling runtimes from source", "action_tab": "repositories"},
            {"id": "mods_overlay", "label": "Mods & Multiplayer Overlay", "ok": overlay_dir.is_dir() or len(active_mods) > 0, "detail": f"{len(active_mods)} active mod(s) · MP {'ON' if mp_enabled else 'OFF'}", "action_tab": "mods"},
        ]
        checks.extend(
            playability.probe_playability_diagnostics(
                ws_dir,
                vram_mb,
                str(cfg.get("active_preset") or ""),
            )
        )
        ready_to_launch = bool(game_exe.is_file())
        return {
            "ok": True,
            "ready_to_launch": ready_to_launch,
            "checks": checks,
            "recommended_preset": rec_preset,
            "gpu": gpu,
        }


def _portable_preview_path(raw: str) -> str:
    if not raw or raw.startswith("-") or "://" in raw:
        return raw
    try:
        rel = Path(raw).resolve().relative_to(ROOT.resolve())
        return "./" + str(rel).replace("\\", "/")
    except Exception:
        return raw


def preview_launch(opts: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = build_launch_spec(opts, stage_files=False)
    overlay_dir = _resolve_path(STATE.config["game"]["mods_dir"]) / "overlay"
    staged_preview = [str(p.relative_to(overlay_dir)).replace("\\", "/") for p in overlay_dir.rglob("*") if p.is_file()] if overlay_dir.is_dir() else []
    eff = dict(sorted(spec["eff_env"].items()))
    disp_cmd = [_portable_preview_path(part) for part in spec["cmd"]]
    disp_cwd = _portable_preview_path(spec["cwd"])
    return {
        "ok": True,
        "cmd": disp_cmd,
        "cmd_str": " ".join(disp_cmd),
        "cwd": disp_cwd,
        "game_exe": _portable_preview_path(spec["game_exe"]),
        "game_exe_exists": spec["game_exe_exists"],
        "runtime_exe": _portable_preview_path(spec["runtime_exe"]),
        "runtime_exe_exists": spec["runtime_exe_exists"],
        "process_priority": spec["process_priority"],
        "staged_overlay": staged_preview,
        "env": eff,
        "env_count": len(eff),
    }


def reset_settings(keep_paths: bool = True) -> dict[str, Any]:
    if not CONFIG_EXAMPLE_PATH.is_file():
        return {"ok": False, "error": "app/config.example.json missing."}
    default_cfg = json.loads(CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8-sig"))
    with STATE.lock:
        if keep_paths:
            cur_game = STATE.config.get("game", {})
            for gk in ("exe", "game_dir", "saves_dir", "mods_dir", "data_dir"):
                if cur_game.get(gk):
                    default_cfg.setdefault("game", {})[gk] = cur_game[gk]
            if STATE.config.get("workspace_dir"):
                default_cfg["workspace_dir"] = STATE.config["workspace_dir"]
        default_cfg["setup_completed"] = bool(keep_paths)
        STATE.config = default_cfg
        STATE.save_config()
    STATE.append_log(f"[settings] Reset configuration to defaults (keep_paths={keep_paths}).")
    return {"ok": True, "state": STATE.snapshot()}


def install_runtime_repo(runtime_id: str) -> dict[str, Any]:
    rt = STATE.get_runtime(runtime_id)
    repo_dir = _resolve_path(rt["repo_path"])
    upstream = str(rt.get("upstream", "")).strip()
    if not upstream or "/" not in upstream:
        return {"ok": False, "error": "No valid upstream owner/repo configured on this runtime."}
    if (repo_dir / ".git").exists():
        return start_background_job(f"pull:{rt['id']}", ["git", "-C", str(repo_dir), "pull", "--ff-only"], repo_dir)
    repo_dir.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/{upstream}.git"
    return start_background_job(f"clone:{rt['id']}", ["git", "clone", "--depth=50", url, str(repo_dir)], repo_dir.parent)


def aggregate_repos(target_runtime_id: str, repos: list[str], mode: str = "approval_queue") -> dict[str, Any]:
    if not repos:
        return {"ok": False, "error": "Select one or more tracked repositories to aggregate."}
    results: list[dict[str, str]] = []
    approvals = load_approvals() if mode == "approval_queue" else []
    rt = STATE.get_runtime(target_runtime_id)
    repo_dir = _resolve_path(rt["repo_path"])

    if mode == "combine_branch":
        if rt.get("standalone_only") or "GPL-2.0" in rt.get("license", ""):
            return {"ok": False, "error": "Target runtime is GPL-2.0 standalone and cannot be combined."}
        if not (repo_dir / ".git").exists():
            return {"ok": False, "error": f"Target runtime repo is not cloned yet at {repo_dir}. Click Install / Clone first."}
        _run_git(repo_dir, ["checkout", "-B", "aggregated-stack"])

    for slug in repos:
        fw_ok, fw_reason = check_license_firewall(target_runtime_id, slug)
        if not fw_ok:
            results.append({"repo": slug, "status": "blocked", "detail": fw_reason})
            continue
        if mode == "approval_queue":
            item = {
                "id": uuid.uuid4().hex[:8],
                "runtime_id": target_runtime_id,
                "source_repo": slug,
                "sha": "HEAD",
                "full_sha": "HEAD",
                "subject": f"Aggregated stack sync from {slug}",
                "note": "Queued via Stack Aggregator",
                "author": CHAT_HUB.store.get("handle", "Pilot"),
                "firewall_ok": True,
                "firewall_reason": fw_reason,
                "status": "pending",
                "reviewer": "",
                "created_at": time.strftime("%Y-%m-%d %H:%M"),
            }
            approvals.insert(0, item)
            results.append({"repo": slug, "status": "queued", "detail": f"Queued as approval #{item['id']} ({fw_reason})"})
        else:
            remote_name = re.sub(r"[^A-Za-z0-9_-]+", "-", slug.lower())
            url = f"https://github.com/{slug}.git"
            remotes = _run_git(repo_dir, ["remote"])[1].splitlines()
            if remote_name not in remotes:
                _run_git(repo_dir, ["remote", "add", remote_name, url])
            rc_f, out_f = _run_git(repo_dir, ["fetch", remote_name, "--depth=20", "--no-tags"], timeout=20)
            if rc_f != 0:
                results.append({"repo": slug, "status": "error", "detail": out_f[:140]})
                continue
            rc_m, out_m = _run_git(repo_dir, ["merge", "--no-ff", "-m", f"Aggregate {slug} via ViceDeck", "FETCH_HEAD"], timeout=15)
            if rc_m != 0:
                _run_git(repo_dir, ["merge", "--abort"])
                results.append({"repo": slug, "status": "conflict", "detail": "Merge conflict rolled back cleanly."})
            else:
                results.append({"repo": slug, "status": "merged", "detail": f"Merged into aggregated-stack ({out_m.splitlines()[0] if out_m else 'OK'})."})

    if mode == "approval_queue":
        save_approvals(approvals[:60])
        queued_cnt = sum(1 for r in results if r["status"] == "queued")
        blocked_cnt = sum(1 for r in results if r["status"] == "blocked")
        CHAT_HUB.send_text("fork-approvals", f"[Aggregator] Queued {queued_cnt} fork(s) for {rt['name']} ({blocked_cnt} blocked by License Firewall).")

    return {"ok": True, "mode": mode, "results": results, "approvals": approvals[:60] if mode == "approval_queue" else load_approvals()}


def generate_agent_plan(goal: str, use_llm: bool = False) -> dict[str, Any]:
    snap = STATE.snapshot()
    hw = snap["hw"]
    cfg = snap["config"]
    gpu_name = str(hw.get("gpu_name", ""))
    is_amd = any(tok in gpu_name.upper() for tok in ("AMD", "RADEON", "RX "))
    vram_mb = int(hw.get("vram_total_mb") or 8192)
    folders = snap.get("workspace_folders", [])
    uninit = [f["label"] for f in folders if not f.get("exists")]
    pending = load_approvals()
    pending_ok = [a for a in pending if a.get("status") == "pending" and a.get("firewall_ok")]
    clean_goal = goal.strip() or "Auto-configure ViceDeck for my GPU and initialize living workspace"
    g_low = clean_goal.lower()

    if use_llm:
        llm_cfg = _load_local_ai_cfg()
        if llm_cfg.get("endpoint") and llm_cfg.get("model"):
            sys_msg = (
                "You are the ViceDeck Agent Planner. Respond ONLY with strict JSON: "
                "{\"summary\": string, \"steps\": [{\"tool\": string, \"title\": string, \"args\": object, \"rationale\": string}]}. "
                f"Allowed tools: {[t['tool'] for t in AGENT_TOOLS]}."
            )
            payload = {
                "model": llm_cfg["model"],
                "messages": [
                    {"role": "system", "content": sys_msg},
                    {"role": "user", "content": f"Goal: {clean_goal}\nGPU: {gpu_name} ({vram_mb} MB)\nActive preset: {cfg.get('active_preset')}\nUninitialized folders: {uninit}\nPending approvals: {len(pending_ok)}"},
                ],
                "temperature": 0.1,
            }
            headers = {"Content-Type": "application/json", "User-Agent": "ViceDeck-Agent/2.0"}
            if llm_cfg.get("api_key"):
                headers["Authorization"] = f"Bearer {llm_cfg['api_key']}"
            try:
                req = urllib.request.Request(f"{llm_cfg['endpoint']}/chat/completions", data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=18) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                txt = (((raw.get("choices") or [{}])[0]).get("message") or {}).get("content", "")
                m = re.search(r"\{.*\}", txt, re.DOTALL)
                if m:
                    plan = json.loads(m.group(0))
                    allowed = {t["tool"] for t in AGENT_TOOLS}
                    valid_steps = [s for s in (plan.get("steps") or []) if isinstance(s, dict) and s.get("tool") in allowed]
                    if valid_steps:
                        return {"ok": True, "source": f"llm:{llm_cfg['model']}", "summary": plan.get("summary", ""), "steps": valid_steps}
            except Exception:
                pass

    steps: list[dict[str, Any]] = []
    if uninit or any(w in g_low for w in ("setup", "init", "workspace", "folder", "zip", "prepare")):
        steps.append({
            "tool": "init_workspace",
            "title": "Initialize portable ./workspace living folders",
            "args": {},
            "rationale": f"Creates missing folders ({', '.join(uninit) or 'all verified'}) for overlays, saves, and runtimes.",
        })

    if any(w in g_low for w in ("gpu", "tune", "amd", "nvidia", "vram", "fps", "auto", "setup")):
        if "amd" in g_low or (is_amd and "nvidia" not in g_low):
            preset_id = "amd_8gb_rdna2_balanced" if vram_mb <= 8500 else "amd_rdna3_speed"
            steps.append({
                "tool": "select_preset",
                "title": f"Activate AMD preset ({preset_id})",
                "args": {"preset_id": preset_id},
                "rationale": f"Detected AMD hardware profile target ({gpu_name}, {vram_mb} MB VRAM).",
            })
            steps.append({
                "tool": "toggle_mod",
                "title": "Enable AMD RDNA Wave64 & Upscaler module",
                "args": {"id": "amd_rdna_wave64", "enabled": True},
                "rationale": "Activates Wave64 compute dispatch and fast descriptor ring synchronization.",
            })
        else:
            preset_id = "nvidia_12gb_quality" if vram_mb > 10000 else "nvidia_8gb_speed"
            steps.append({
                "tool": "select_preset",
                "title": f"Activate NVIDIA preset ({preset_id})",
                "args": {"preset_id": preset_id},
                "rationale": f"Matches detected GPU ({gpu_name}, {vram_mb} MB VRAM) without spilling memory.",
            })
            steps.append({
                "tool": "toggle_mod",
                "title": "Ensure NVIDIA 8GB VRAM Guard & Async Pipeline are enabled",
                "args": {"id": "nvidia_vram_guard", "enabled": True},
                "rationale": "Clamps top mips safely and keeps frame pacing responsive.",
            })

    if any(w in g_low for w in ("discover", "search", "find", "rank", "top")):
        steps.append({
            "tool": "discover_repos",
            "title": f"Discover & rank top {'AMD' if is_amd else 'NVIDIA/Cross'} forks & MegaForks",
            "args": {"query": "", "vendor": "amd" if is_amd else "all", "category": "all"},
            "rationale": "Scores curated mainlines, MegaForks, PortWatch efforts, and active GitHub forks.",
        })

    if any(w in g_low for w in ("update", "portwatch", "sense", "poll", "latest")):
        steps.append({
            "tool": "check_updates",
            "title": "Poll PortWatch & tracked repos for new updates",
            "args": {},
            "rationale": "Checks upstream commit SHAs and PortWatch snapshot changes for safe integration.",
        })

    if "megafork" in g_low or "custom fork" in g_low:
        comb = [r["repo"] for r in cfg.get("tracked_repos", []) if r.get("combinable") and r.get("category") != "main"][:3]
        steps.append({
            "tool": "build_megafork",
            "title": "Preview custom MegaFork stack build (dry-run firewall audit)",
            "args": {"name": "ViceDeck Community MegaFork", "base_repo": "Marvisak/VIctory", "source_repos": comb, "dry_run": True},
            "rationale": "Validates GPL-3.0 compatibility before cloning & merging forks into ./workspace/runtimes.",
        })

    if any(w in g_low for w in ("repo", "fork", "aggregate", "scan", "sync")):
        steps.append({
            "tool": "scan_repos",
            "title": "Scan tracked AMD & NVIDIA repositories",
            "args": {},
            "rationale": "Refreshes upstream fork stars, license checks, and commit readiness.",
        })
        if "aggregate" in g_low:
            comb = [r["repo"] for r in cfg.get("tracked_repos", []) if r.get("combinable")][:3]
            if comb:
                steps.append({
                    "tool": "aggregate_forks",
                    "title": f"Audit & queue {len(comb)} compatible GPL-3.0 forks",
                    "args": {"target_runtime_id": cfg.get("active_runtime", "nvidia_combined_diag"), "repos": comb, "mode": "approval_queue"},
                    "rationale": "Runs the GPL-2.0 License Firewall and prepares peer review items safely.",
                })

    if pending_ok and any(w in g_low for w in ("approv", "audit", "commit", "review")):
        steps.append({
            "tool": "approve_commit",
            "title": f"Approve top firewall-verified commit #{pending_ok[0]['id']}",
            "args": {"id": pending_ok[0]["id"]},
            "rationale": f"{pending_ok[0]['source_repo']} passed GPL-3.0 compatibility validation.",
        })

    if not steps:
        steps.append({
            "tool": "init_workspace",
            "title": "Verify portable ./workspace folders",
            "args": {},
            "rationale": "Ensures living folders are ready for mods and saves.",
        })
        steps.append({
            "tool": "scan_repos",
            "title": "Refresh tracked shared repositories",
            "args": {},
            "rationale": "Checks upstream fork availability.",
        })

    summary = f"Built a {len(steps)}-step plan for {gpu_name or 'your system'} ({vram_mb} MB VRAM) targeting '{clean_goal}'. Review and approve execution below."
    return {"ok": True, "source": "local-agent", "summary": summary, "steps": steps}


_VALID_THEME_PRESETS = frozenset(
    {"vice_neon", "mandy_cyber", "emerald_matrix", "sunset_gold", "crimson_stealth", "custom"}
)
_HIDEABLE_TABS = frozenset({"mods", "repositories", "messages", "dev", "news", "guide"})
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def _validate_hex_color(raw: Any, fallback: str) -> str:
    if isinstance(raw, str):
        val = raw.strip()
        if _HEX_COLOR_RE.match(val):
            return val
    return fallback


def _sanitize_ui_customization(body: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    cur = dict(current) if isinstance(current, dict) else {}

    def _pick(key: str, default: Any = None) -> Any:
        return body[key] if key in body else cur.get(key, default)

    preset = str(_pick("theme_preset", "vice_neon") or "vice_neon").strip().lower()
    if preset not in _VALID_THEME_PRESETS:
        preset = "vice_neon"

    cur_primary = _validate_hex_color(cur.get("accent_primary"), "#e85d99")
    cur_secondary = _validate_hex_color(cur.get("accent_secondary"), "#7b5cf6")
    accent_primary = _validate_hex_color(body.get("accent_primary"), cur_primary) if "accent_primary" in body else cur_primary
    accent_secondary = _validate_hex_color(body.get("accent_secondary"), cur_secondary) if "accent_secondary" in body else cur_secondary

    density = str(_pick("density", "comfortable") or "comfortable").strip().lower()
    if density not in ("comfortable", "compact"):
        density = "comfortable"

    raw_scale = _pick("font_scale", 100)
    try:
        if isinstance(raw_scale, bool):
            raise ValueError("bool")
        font_scale = max(85, min(120, int(raw_scale)))
    except (TypeError, ValueError):
        font_scale = 100

    hero_kicker = str(_pick("hero_kicker", "") or "").strip()[:90]
    hero_tagline = str(_pick("hero_tagline", "") or "").strip()[:140]

    raw_hidden = _pick("hidden_tabs", [])
    hidden_tabs: list[str] = []
    if isinstance(raw_hidden, list):
        seen_tabs: set[str] = set()
        for item in raw_hidden:
            tab = str(item or "").strip().lower()
            if tab in _HIDEABLE_TABS and tab not in seen_tabs:
                seen_tabs.add(tab)
                hidden_tabs.append(tab)

    raw_shortcuts = _pick("custom_shortcuts", [])
    custom_shortcuts: list[dict[str, str]] = []
    if isinstance(raw_shortcuts, list):
        for idx, item in enumerate(raw_shortcuts):
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()[:48]
            action = str(item.get("action") or "").strip()[:80]
            if not label or not action:
                continue
            sc_id = re.sub(r"[^A-Za-z0-9._-]+", "", str(item.get("id") or f"sc_{idx + 1}"))[:40] or f"sc_{idx + 1}"
            icon = str(item.get("icon") or "★").strip()[:8] or "★"
            custom_shortcuts.append({"id": sc_id, "label": label, "action": action, "icon": icon})
            if len(custom_shortcuts) >= 8:
                break

    return {
        "theme_preset": preset,
        "accent_primary": accent_primary,
        "accent_secondary": accent_secondary,
        "density": density,
        "font_scale": font_scale,
        "hero_kicker": hero_kicker,
        "hero_tagline": hero_tagline,
        "hidden_tabs": hidden_tabs,
        "custom_shortcuts": custom_shortcuts,
    }


def _find_agent_by_id(agent_id: str) -> dict[str, Any] | None:
    target = str(agent_id or "").strip()
    if not target:
        return None
    with STATE.lock:
        for item in STATE.config.get("agents", []):
            if isinstance(item, dict) and str(item.get("id") or "").strip() == target:
                return dict(item)
    return None


def _build_agent_run_context(
    rt: dict[str, Any],
    preset_id: str,
    recent_logs: list[str],
    extra_ctx: str = "",
) -> str:
    parts = [f"Active Runtime: {rt.get('name', '')} ({rt.get('id', '')}) | Active Preset: {preset_id}"]
    if recent_logs:
        parts.append("Recent Logs:\n" + "\n".join(recent_logs[-12:]))
    if extra_ctx.strip():
        parts.append(extra_ctx.strip())
    return "\n\n".join(parts)


def _maybe_track_saved_repo(repo_raw: str) -> None:
    slug = _normalize_upstream_slug(repo_raw)
    if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", slug):
        return
    with STATE.lock:
        tracked = list(STATE.config.get("tracked_repos", []))
        if any(isinstance(r, dict) and str(r.get("repo") or "").lower() == slug.lower() for r in tracked):
            return
        meta = _infer_repo_meta(slug)
        tracked.append({
            "repo": slug,
            "tag": "Local Vault Repo",
            "category": meta.get("category", "fork"),
            "vendor": meta.get("vendor", "cross"),
            "license": meta.get("license", "GPL-3.0-or-later"),
            "combinable": bool(meta.get("combinable", True)),
        })
        STATE.config["tracked_repos"] = tracked
        STATE.save_config()


def execute_agent_plan(steps: list[dict[str, Any]]) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for step in steps:
        tool = str(step.get("tool", ""))
        args = step.get("args") if isinstance(step.get("args"), dict) else {}
        try:
            if tool == "init_workspace":
                f = init_workspace_folders(STATE.config)
                results.append({"tool": tool, "ok": True, "detail": f"Initialized {len(f)} living folders."})
            elif tool == "select_preset":
                pid = str(args.get("preset_id", ""))
                if pid in STATE.config.get("presets", {}):
                    with STATE.lock:
                        STATE.config["active_preset"] = pid
                        STATE.save_config()
                    results.append({"tool": tool, "ok": True, "detail": f"Active preset set to '{pid}'."})
                else:
                    results.append({"tool": tool, "ok": False, "detail": f"Unknown preset '{pid}'."})
            elif tool == "toggle_mod":
                mid = str(args.get("id", ""))
                en = bool(args.get("enabled", True))
                found = False
                with STATE.lock:
                    for m in STATE.config.get("mods", []):
                        if m.get("id") == mid:
                            m["enabled"] = en
                            found = True
                    STATE.save_config()
                results.append({"tool": tool, "ok": found, "detail": f"{mid} -> {'enabled' if en else 'disabled'}" if found else f"Mod '{mid}' not found."})
            elif tool == "set_env":
                k, v = str(args.get("key", "")).strip(), str(args.get("value", "")).strip()
                if k:
                    with STATE.lock:
                        STATE.config.setdefault("custom_env", {})[k] = v
                        STATE.save_config()
                    results.append({"tool": tool, "ok": True, "detail": f"Set {k}={v}"})
                else:
                    results.append({"tool": tool, "ok": False, "detail": "Missing key."})
            elif tool == "scan_repos":
                r = scan_workshop_repos()
                results.append({"tool": tool, "ok": True, "detail": f"Scanned {len(r.get('repos', []))} shared repos."})
            elif tool == "discover_repos":
                r = discover_repos(str(args.get("query", "")), str(args.get("vendor", "all")), str(args.get("category", "all")))
                results.append({"tool": tool, "ok": True, "detail": f"Ranked {r.get('count', 0)} repos (PortWatch + GitHub)."})
            elif tool == "check_updates":
                r = UPDATE_SENSOR.check_now(quiet=False)
                results.append({"tool": tool, "ok": True, "detail": f"Found {r.get('new_count', 0)} active update(s)."})
            elif tool == "integrate_update":
                r = UPDATE_SENSOR.integrate(str(args.get("id", "")), str(args.get("repo", "")), str(args.get("sha", "HEAD")), str(args.get("target_runtime_id", STATE.config.get("active_runtime"))), str(args.get("strategy", "queue_approval")))
                results.append({"tool": tool, "ok": bool(r.get("ok")), "detail": r.get("message") or r.get("error", "")})
            elif tool == "build_megafork":
                r = build_megafork(str(args.get("name", "ViceDeck MegaFork")), str(args.get("base_repo", "Marvisak/VIctory")), list(args.get("source_repos") or []), str(args.get("vendor", "cross")), bool(args.get("auto_build", False)), bool(args.get("dry_run", True)))
                results.append({"tool": tool, "ok": bool(r.get("ok")), "detail": r.get("message") or r.get("error", "")})
            elif tool == "import_repos":
                r = import_watched_repos(str(args.get("text", "")), list(args.get("repos") or []), bool(args.get("pin", False)))
                results.append({"tool": tool, "ok": bool(r.get("ok")), "detail": f"Added {r.get('added', 0)}, updated {r.get('updated', 0)} repo(s)."})
            elif tool == "install_runtime":
                r = install_runtime_repo(str(args.get("runtime_id", STATE.config.get("active_runtime"))))
                results.append({"tool": tool, "ok": bool(r.get("ok")), "detail": r.get("kind") or r.get("error", "")})
            elif tool == "aggregate_forks":
                r = aggregate_repos(str(args.get("target_runtime_id", STATE.config.get("active_runtime"))), list(args.get("repos") or []), str(args.get("mode", "approval_queue")))
                results.append({"tool": tool, "ok": bool(r.get("ok")), "detail": f"Processed {len(r.get('results', []))} repo(s)."})
            elif tool == "approve_commit":
                aid = str(args.get("id", ""))
                items = load_approvals()
                tgt = next((x for x in items if x.get("id") == aid), None)
                if tgt and check_license_firewall(tgt["runtime_id"], tgt["source_repo"])[0]:
                    tgt["status"] = "approved"
                    tgt["reviewer"] = "ViceDeck-Agent"
                    tgt["resolution"] = "Approved via Agent Plan"
                    save_approvals(items)
                    results.append({"tool": tool, "ok": True, "detail": f"Approved #{aid}."})
                else:
                    results.append({"tool": tool, "ok": False, "detail": f"Approval #{aid} missing or blocked."})
            elif tool == "install_warehouse_mod":
                r = install_warehouse_mod(str(args.get("id", "mp_p2p_coop_bridge")), bool(args.get("clone_repo", False)))
                results.append({"tool": tool, "ok": bool(r.get("ok")), "detail": f"Installed warehouse package '{args.get('id', '')}'." if r.get("ok") else r.get("error", "")})
            elif tool == "run_preflight":
                r = run_preflight()
                passed = sum(1 for c in r.get("checks", []) if c.get("ok"))
                total = len(r.get("checks", []))
                results.append({"tool": tool, "ok": True, "detail": f"Preflight {passed}/{total} checks ready (recommended preset: {r.get('recommended_preset')})."})
            elif tool == "download_runtime_release":
                r = STATE.download_runtime_release(str(args.get("runtime_id") or STATE.config.get("active_runtime", "")))
                results.append({"tool": tool, "ok": bool(r.get("ok")), "detail": r.get("message") or r.get("error", "")})
            elif tool == "save_repo_locally":
                repo_arg = str(args.get("repo") or "").strip()
                branch_arg = str(args.get("branch") or "").strip()
                cname_arg = str(args.get("custom_name") or "").strip()
                tok = _load_local_ai_cfg().get("github_token", "")
                r = agents_vault.save_repo_locally(repo_arg, LOCAL_REPOS_DIR, branch_arg, github_token=tok, custom_name=cname_arg)
                if r.get("ok"):
                    _maybe_track_saved_repo(repo_arg)
                results.append({"tool": tool, "ok": bool(r.get("ok")), "detail": r.get("message") or r.get("error", "")})
            elif tool == "run_custom_agent":
                aid = str(args.get("agent_id") or "").strip()
                prompt_arg = str(args.get("prompt") or "").strip()
                ctx_arg = str(args.get("context_text") or "").strip()
                target_ag = _find_agent_by_id(aid)
                if not target_ag:
                    results.append({"tool": tool, "ok": False, "detail": f"Agent '{aid}' not found."})
                else:
                    with STATE.lock:
                        rt_cur = STATE.get_runtime()
                        preset_cur = str(STATE.config.get("active_preset") or "")
                        logs_cur = list(STATE.log_tail[-12:])
                    full_ctx = _build_agent_run_context(rt_cur, preset_cur, logs_cur, ctx_arg)
                    r = agents_vault.run_custom_agent(target_ag, prompt_arg, full_ctx, LOCAL_SECRETS_PATH)
                    results.append({"tool": tool, "ok": bool(r.get("ok")), "detail": str(r.get("reply") or "")[:300]})
            else:
                results.append({"tool": tool, "ok": False, "detail": f"Unsupported tool '{tool}'."})
        except Exception as exc:
            results.append({"tool": tool, "ok": False, "detail": str(exc)})
    STATE.append_log(f"[agent] Executed {len(results)} approved action(s).")
    return {"ok": True, "results": results, "state": STATE.snapshot()}


def _resolve_dev_repo(repo_key: str) -> tuple[Path, str]:
    key = str(repo_key or "launcher").strip() or "launcher"
    rt = STATE.get_runtime()
    rt_isolated = bool("GPL-2.0" in rt.get("license", "") or rt.get("standalone_only"))
    rt_path = _resolve_path(rt["repo_path"]) if rt.get("repo_path") else None
    return agents_vault.resolve_repo_path(
        key,
        ROOT,
        LOCAL_REPOS_DIR,
        rt_path,
        str(rt.get("name") or ""),
        active_runtime_isolated=rt_isolated,
    )


def _run_git(repo_dir: Path, args: list[str], timeout: int = 12) -> tuple[int, str]:
    proc = subprocess.run(["git", "-C", str(repo_dir), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout, creationflags=_no_win_flag())
    return proc.returncode, proc.stdout.strip()


def dev_git_details(repo_key: str) -> dict[str, Any]:
    repo_dir, label = _resolve_dev_repo(repo_key)
    if not (repo_dir / ".git").exists():
        return {"ok": False, "error": f"Not a git repository yet: {repo_dir}"}
    _, branch = _run_git(repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
    _, status_out = _run_git(repo_dir, ["status", "--short"])
    rc_log, log_out = _run_git(repo_dir, ["log", "-n", "8", "--oneline"])
    _, rem_out = _run_git(repo_dir, ["remote", "-v"])
    remotes_detail: list[dict[str, str]] = []
    seen_remotes: set[str] = set()
    for line in rem_out.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            rname = parts[0].strip()
            rurl = agents_vault._sanitize_remote_url_display(parts[1].strip())
            if rname and rname not in seen_remotes:
                seen_remotes.add(rname)
                remotes_detail.append({"name": rname, "url": rurl})
    remotes = sorted(seen_remotes) or ["origin"]
    return {
        "ok": True, "repo_key": repo_key, "label": label, "path": str(repo_dir),
        "branch": branch, "status_lines": status_out.splitlines()[:40],
        "dirty_count": len([l for l in status_out.splitlines() if l.strip()]),
        "commits": log_out.splitlines() if rc_log == 0 and log_out else [],
        "remotes": remotes,
        "remotes_detail": remotes_detail,
    }


def dev_git_branch(repo_key: str, branch: str) -> dict[str, Any]:
    try:
        b = agents_vault._validate_git_ref(branch, label="branch")
        repo_dir, _ = _resolve_dev_repo(repo_key)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    rc, out = _run_git(repo_dir, ["checkout", "-B", b])
    if rc != 0:
        return {"ok": False, "error": out}
    return {"ok": True, "message": f"Active branch is now '{b}'.", "details": dev_git_details(repo_key)}


def dev_git_commit(repo_key: str, message: str) -> dict[str, Any]:
    try:
        repo_dir, _ = _resolve_dev_repo(repo_key)
        res = agents_vault.git_commit_repo(repo_dir, message)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if not res.get("ok"):
        return {"ok": False, "error": res.get("message") or "Commit failed."}
    return {
        "ok": True,
        "committed": bool(res.get("committed", True)),
        "message": res.get("message") or "Committed cleanly.",
        "details": dev_git_details(repo_key),
    }


def dev_git_push(repo_key: str, remote: str, branch: str) -> dict[str, Any]:
    rem = (remote or "origin").strip()
    cur_branch = (branch or "").strip()
    try:
        repo_dir, _ = _resolve_dev_repo(repo_key)
        tok = _load_local_ai_cfg().get("github_token", "")
        res = agents_vault.git_push_repo(repo_dir, rem, cur_branch, github_token=tok)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if not res.get("ok"):
        return {"ok": False, "error": res.get("message") or "Push failed."}
    pushed_branch = res.get("branch") or cur_branch
    return {
        "ok": True,
        "message": f"Pushed {pushed_branch} to {res.get('remote', rem)}.",
        "stdout": res.get("stdout", ""),
        "stderr": res.get("stderr", ""),
        "details": dev_git_details(repo_key),
    }


def dev_fork_self(target: str, github_user: str, fork_repo_name: str, branch: str, remote_name: str = "my-fork", create_via_api: bool = False, auto_push: bool = False) -> dict[str, Any]:
    try:
        repo_dir, label = _resolve_dev_repo(target)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    if not (repo_dir / ".git").exists():
        return {"ok": False, "error": f"Repository is not initialized at {repo_dir} yet."}

    gh_user = re.sub(r"[^A-Za-z0-9_-]+", "", (github_user or "").strip())
    rem_name = (remote_name or "my-fork").strip()
    if not SAFE_GIT_NAME_RE.match(rem_name):
        return {"ok": False, "error": "Invalid remote name."}

    rc_o, origin_url = _run_git(repo_dir, ["remote", "get-url", "origin"])
    upstream_slug = ""
    if rc_o == 0 and "github.com" in origin_url:
        m = re.search(r"github\.com[:/]([^/\s]+/[^/\s.]+)", origin_url)
        if m:
            upstream_slug = m.group(1)
    if not upstream_slug:
        upstream_slug = "Marvisak/VIctory" if target == "runtime" else ""

    default_leaf = upstream_slug.split("/")[-1] if upstream_slug else "vicedeck"
    repo_leaf = re.sub(r"[^A-Za-z0-9._-]+", "-", (fork_repo_name or default_leaf).strip()).strip("-")
    if not gh_user:
        return {"ok": False, "error": "Enter your GitHub username to configure your personal fork remote."}

    clean_branch = (branch or "custom/my-vicedeck").strip()
    if not SAFE_GIT_NAME_RE.match(clean_branch):
        return {"ok": False, "error": "Invalid branch name."}

    browser_fork_url = f"https://github.com/{upstream_slug}/fork" if upstream_slug else f"https://github.com/new?name={repo_leaf}"
    api_created = False
    api_note = ""
    if create_via_api:
        tok = _load_local_ai_cfg().get("github_token", "")
        if tok:
            try:
                req = urllib.request.Request(
                    f"https://api.github.com/repos/{upstream_slug}/forks",
                    data=json.dumps({"name": repo_leaf}).encode("utf-8"),
                    headers=_github_headers(),
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    if resp.status in (200, 201, 202):
                        api_created = True
                        api_note = "Created GitHub fork via token."
            except Exception as exc:
                api_note = f"GitHub API fork skipped ({exc})."
        else:
            api_note = "No local GitHub token stored; configured git remote & branch + ready to open browser fork."

    remotes = _run_git(repo_dir, ["remote"])[1].splitlines()
    if origin_url and "upstream" not in remotes and origin_url.strip():
        _run_git(repo_dir, ["remote", "add", "upstream", origin_url.strip()])

    remote_url = f"https://github.com/{gh_user}/{repo_leaf}.git"
    if rem_name in remotes:
        _run_git(repo_dir, ["remote", "set-url", rem_name, remote_url])
    else:
        _run_git(repo_dir, ["remote", "add", rem_name, remote_url])

    rc_b, out_b = _run_git(repo_dir, ["checkout", "-B", clean_branch])
    if rc_b != 0:
        return {"ok": False, "error": f"Failed to checkout branch '{clean_branch}': {out_b}"}

    pushed = False
    if auto_push:
        rc_p, out_p = _run_git(repo_dir, ["push", "-u", rem_name, clean_branch], timeout=25)
        if rc_p != 0:
            return {"ok": False, "error": f"Configured remote '{rem_name}' -> {remote_url}, but push failed: {out_p}", "remote_url": remote_url, "browser_fork_url": browser_fork_url}
        pushed = True

    msg = f"Configured {label} remote '{rem_name}' -> {remote_url} on branch '{clean_branch}'."
    if api_note:
        msg = f"{msg} {api_note}"
    return {
        "ok": True,
        "remote_name": rem_name,
        "remote_url": remote_url,
        "branch": clean_branch,
        "browser_fork_url": browser_fork_url,
        "api_fork_created": api_created,
        "pushed": pushed,
        "message": msg,
        "details": dev_git_details(target),
    }


DEFAULT_CHAT_ROOMS = [
    {"id": "general-lobby", "name": "general-lobby", "topic": "Off-Discord community lobby, Miami Simulator setups & runtime Q&A", "server_url": ""},
    {"id": "nvidia-tuning", "name": "nvidia-tuning", "topic": "NVIDIA 8GB/12GB VRAM presets, shaders & frame pacing", "server_url": ""},
    {"id": "amd-rdna-tuning", "name": "amd-rdna-tuning", "topic": "AMD RDNA2/RDNA3 Wave64 tuning & Radeon shader caches", "server_url": ""},
    {"id": "fork-approvals", "name": "fork-approvals", "topic": "Commit approval requests, GPL-3.0 diffs & fork pushes", "server_url": ""},
    {"id": "multiplayer-coop", "name": "multiplayer-coop", "topic": "LAN / ZeroTier / Tailscale P2P multiplayer sessions", "server_url": ""},
]


def _get_local_ip() -> str:
    if os.environ.get("VICEDECK_MASK_IP") == "1":
        return "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class ChatHub:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.store: dict[str, Any] = self._load()
        self._seen_ids: set[str] = {str(m["id"]) for msgs in self.store.get("messages_by_room", {}).values() for m in msgs if m.get("id")}
        self.discovered_peers: dict[str, dict[str, Any]] = {}
        threading.Thread(target=self._udp_beacon_loop, daemon=True).start()

    def _load(self) -> dict[str, Any]:
        if CHAT_STORE_PATH.is_file():
            try:
                data = json.loads(CHAT_STORE_PATH.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict) and "rooms" in data:
                    return data
            except Exception:
                pass
        pid = uuid.uuid4().hex[:8]
        return {
            "peer_id": pid,
            "handle": f"Pilot-{pid[:4].upper()}",
            "rooms": list(DEFAULT_CHAT_ROOMS),
            "peers": [],
            "messages_by_room": {
                "general-lobby": [{
                    "id": "sys_welcome_1",
                    "room_id": "general-lobby",
                    "author": "ViceDeck P2P",
                    "peer_id": "local",
                    "type": "text",
                    "text": "Welcome to direct P2P Chat — connect LAN peers on UDP 18429 or remote VPN URLs without Discord.",
                    "ts": int(time.time()),
                }],
                "fork-approvals": [{
                    "id": "sys_welcome_2",
                    "room_id": "fork-approvals",
                    "author": "ViceDeck Approvals",
                    "peer_id": "local",
                    "type": "text",
                    "text": "Submitted commit approvals and branch pushes appear here with one-click SHA copy & GPL-2.0 firewall status.",
                    "ts": int(time.time()),
                }],
            },
        }

    def _save(self) -> None:
        with self.lock:
            tmp = CHAT_STORE_PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self.store, indent=2), encoding="utf-8")
            tmp.replace(CHAT_STORE_PATH)

    def _udp_beacon_loop(self) -> None:
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(2.0)
            sock.bind(("", 18429))
        except Exception:
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass
            return

        last_announce = 0.0
        while not STATE._stop_event.is_set():
            if not (STATE.config.get("multiplayer") or {}).get("udp_discovery", True):
                if STATE._stop_event.wait(2.0):
                    break
                continue
            now = time.time()
            p2p_port = STATE.get_p2p_port()
            if now - last_announce >= 10.0:
                last_announce = now
                try:
                    pkt = json.dumps({
                        "type": "vicedeck_peer",
                        "peer_id": self.store.get("peer_id"),
                        "handle": self.store.get("handle"),
                        "port": p2p_port,
                        "p2p_port": p2p_port,
                    }).encode("utf-8")
                    sock.sendto(pkt, ("255.255.255.255", 18429))
                except Exception:
                    pass
            try:
                raw, addr = sock.recvfrom(2048)
                info = json.loads(raw.decode("utf-8", errors="replace"))
                if info.get("type") == "vicedeck_peer" and info.get("peer_id") != self.store.get("peer_id"):
                    pid = str(info["peer_id"])
                    peer_port = int(info.get("p2p_port") or info.get("port") or p2p_port)
                    if not (1024 <= peer_port <= 65535):
                        peer_port = p2p_port
                    self.discovered_peers[pid] = {
                        "id": pid, "name": str(info.get("handle") or pid)[:32],
                        "url": f"http://{addr[0]}:{peer_port}",
                        "online": True, "latency_ms": 1, "discovered": True, "seen_at": now,
                    }
            except socket.timeout:
                pass
            except Exception:
                if STATE._stop_event.wait(1.0):
                    break
        try:
            sock.close()
        except Exception:
            pass

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            now = time.time()
            live = [p for p in self.discovered_peers.values() if now - p.get("seen_at", 0) < 45]
            by_url = {p["url"]: p for p in self.store.get("peers", [])}
            for lp in live:
                by_url.setdefault(lp["url"], lp)
            p2p_port = STATE.get_p2p_port()
            return {
                "ok": True,
                "peer_id": self.store.get("peer_id"),
                "handle": self.store.get("handle"),
                "p2p_port": p2p_port,
                "local_addr": f"http://{_get_local_ip()}:{p2p_port}",
                "rooms": self.store.get("rooms", []),
                "peers": list(by_url.values()),
                "messages_by_room": self.store.get("messages_by_room", {}),
            }

    def set_handle(self, handle: str) -> dict[str, Any]:
        h = handle.strip()[:32]
        if not h:
            return {"ok": False, "error": "Handle cannot be empty."}
        with self.lock:
            self.store["handle"] = h
            self._save()
        return self.snapshot()

    def add_room(self, name: str, topic: str) -> dict[str, Any]:
        rid = re.sub(r"[^a-z0-9-]+", "-", name.strip().lower()).strip("-")[:32]
        if not rid:
            return {"ok": False, "error": "Channel name required."}
        with self.lock:
            if not any(r["id"] == rid for r in self.store["rooms"]):
                self.store["rooms"].append({"id": rid, "name": rid, "topic": (topic or "Community P2P channel").strip()[:120], "server_url": ""})
                self._save()
        return self.snapshot()

    def add_peer(self, name: str, url: str) -> dict[str, Any]:
        online, lat, clean = STATE.ping_peer(url)
        if not clean:
            return {"ok": False, "error": "Peer URL must be a valid http:// or https:// address or LAN host."}
        with self.lock:
            peers = [p for p in self.store.get("peers", []) if p.get("url") != clean]
            peers.append({"id": uuid.uuid4().hex[:8], "name": (name or clean).strip()[:40], "url": clean, "online": online, "latency_ms": lat})
            self.store["peers"] = peers
            self._save()
        return self.snapshot()

    def _relay_message(self, msg: dict[str, Any]) -> None:
        with self.lock:
            urls = [p["url"] for p in self.store.get("peers", []) if p.get("url")]
            for lp in self.discovered_peers.values():
                if lp.get("url") and lp["url"] not in urls:
                    urls.append(lp["url"])
        if not urls:
            return

        def send_all() -> None:
            for u in urls:
                STATE.send_peer_message(u, msg)

        threading.Thread(target=send_all, daemon=True).start()

    @staticmethod
    def _sanitize_message(raw_msg: dict[str, Any]) -> dict[str, Any]:
        mid = re.sub(r"[^A-Za-z0-9._-]+", "", str(raw_msg.get("id") or ""))[:48] or uuid.uuid4().hex[:12]
        rid = re.sub(r"[^a-z0-9-]+", "-", str(raw_msg.get("room_id") or "general-lobby").strip().lower()).strip("-")[:32] or "general-lobby"
        mtype = str(raw_msg.get("type") or "text").strip().lower()
        if mtype not in ("text", "fork_push", "announce"):
            mtype = "text"
        author = str(raw_msg.get("author") or "Peer").replace("\r", " ").replace("\n", " ").strip()[:32] or "Peer"
        peer_id = re.sub(r"[^A-Za-z0-9._-]+", "", str(raw_msg.get("peer_id") or "remote"))[:32] or "remote"
        text = str(raw_msg.get("text") or "").strip()[:1200]
        raw_ts = raw_msg.get("ts")
        ts = int(raw_ts) if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool) else int(time.time())
        clean: dict[str, Any] = {
            "id": mid,
            "room_id": rid,
            "author": author,
            "peer_id": peer_id,
            "type": mtype,
            "text": text,
            "ts": ts,
        }
        if mtype == "fork_push" and isinstance(raw_msg.get("fork"), dict):
            fk = raw_msg["fork"]
            remote_u = str(fk.get("remote_url") or "").strip()[:240]
            if remote_u and not remote_u.startswith(("https://", "http://")):
                remote_u = ""
            clean["fork"] = {
                "repo_key": str(fk.get("repo_key") or "").strip()[:40],
                "label": str(fk.get("label") or "").strip()[:60],
                "branch": str(fk.get("branch") or "").strip()[:60],
                "sha": re.sub(r"[^0-9a-fA-F]", "", str(fk.get("sha") or ""))[:40],
                "subject": str(fk.get("subject") or "").strip()[:140],
                "remote_url": remote_u,
            }
        if isinstance(raw_msg.get("agent_card"), dict):
            try:
                clean["agent_card"] = agents_vault.export_agent_card(raw_msg["agent_card"])
            except ValueError:
                pass
        return clean

    def receive_message(self, msg: dict[str, Any], relay: bool = False) -> tuple[bool, dict[str, Any]]:
        clean = self._sanitize_message(msg if isinstance(msg, dict) else {})
        mid = clean["id"]
        rid = clean["room_id"]
        with self.lock:
            if mid in self._seen_ids:
                return False, clean
            self._seen_ids.add(mid)
            if not any(r["id"] == rid for r in self.store["rooms"]):
                self.store["rooms"].append({"id": rid, "name": rid, "topic": "P2P channel", "server_url": ""})
            arr = self.store.setdefault("messages_by_room", {}).setdefault(rid, [])
            arr.append(clean)
            if len(arr) > 150:
                self.store["messages_by_room"][rid] = arr[-150:]
            self._save()
        STATE.broadcast("chat_msg", clean)
        if relay:
            self._relay_message(clean)
        return True, clean

    def send_text(self, room_id: str, text: str) -> dict[str, Any]:
        clean = text.strip()
        if not clean:
            return {"ok": False, "error": "Message cannot be empty."}
        msg = {
            "id": uuid.uuid4().hex[:12],
            "room_id": room_id or "general-lobby",
            "author": self.store.get("handle", "Pilot"),
            "peer_id": self.store.get("peer_id", "local"),
            "type": "text",
            "text": clean[:1200],
            "ts": int(time.time()),
        }
        self.receive_message(msg, relay=True)
        return {"ok": True, "message": msg, "chat": self.snapshot()}

    def push_fork(self, room_id: str, repo_key: str, note: str = "") -> dict[str, Any]:
        try:
            det = dev_git_details(repo_key)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if not det.get("ok"):
            return det
        head_line = (det.get("commits") or [""])[0]
        sha = head_line.split()[0] if head_line else ""
        subj = head_line[len(sha):].strip() if sha else "Latest commit"
        remote_url = ""
        try:
            repo_dir, _ = _resolve_dev_repo(repo_key)
            _, remote_url = _run_git(repo_dir, ["remote", "get-url", "origin"])
        except Exception:
            pass
        msg = {
            "id": uuid.uuid4().hex[:12],
            "room_id": room_id or "fork-approvals",
            "author": self.store.get("handle", "Pilot"),
            "peer_id": self.store.get("peer_id", "local"),
            "type": "fork_push",
            "text": (note or f"Pushed {det.get('label')} @ {det.get('branch')}").strip(),
            "fork": {"repo_key": repo_key, "label": det.get("label"), "branch": det.get("branch"), "sha": sha, "subject": subj, "remote_url": remote_url},
            "ts": int(time.time()),
        }
        self.receive_message(msg, relay=True)
        return {"ok": True, "message": msg, "chat": self.snapshot()}


CHAT_HUB = ChatHub()
STATE.chat_hub = CHAT_HUB


class P2PHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    MAX_BODY_BYTES = 65536

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, code: int, data: Any) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _reject_404(self) -> None:
        self._send_json(404, {"ok": False, "error": "Not available on P2P endpoint"})

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/chat/ping":
            return self._send_json(200, {
                "ok": True,
                "peer": CHAT_HUB.store.get("handle") or "Pilot",
                "peer_id": CHAT_HUB.store.get("peer_id") or "",
                "p2p_port": STATE.get_p2p_port(),
            })
        return self._reject_404()

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path != "/api/chat/p2p-receive":
            return self._reject_404()

        raw_len = self.headers.get("Content-Length", "").strip()
        if raw_len:
            try:
                length = int(raw_len)
            except ValueError:
                return self._send_json(400, {"ok": False, "error": "Invalid Content-Length"})
            if length < 0:
                return self._send_json(400, {"ok": False, "error": "Invalid Content-Length"})
            if length > self.MAX_BODY_BYTES:
                return self._send_json(413, {"ok": False, "error": "Payload too large (max 65536 bytes)"})
            raw_bytes = self.rfile.read(length) if length > 0 else b""
        else:
            if self.headers.get("Transfer-Encoding"):
                return self._send_json(411, {"ok": False, "error": "Content-Length required"})
            raw_bytes = b""

        if len(raw_bytes) > self.MAX_BODY_BYTES:
            return self._send_json(413, {"ok": False, "error": "Payload too large (max 65536 bytes)"})

        try:
            body = json.loads(raw_bytes.decode("utf-8")) if raw_bytes else {}
        except Exception:
            return self._send_json(400, {"ok": False, "error": "Invalid JSON payload"})
        if not isinstance(body, dict):
            return self._send_json(400, {"ok": False, "error": "JSON object expected"})

        mesh_secret = STATE.get_mesh_secret()
        if mesh_secret:
            hdr_key = str(self.headers.get("X-ViceDeck-Mesh-Key") or "").strip()
            body_key = str(body.get("mesh_secret") or "").strip()
            if not (hmac.compare_digest(hdr_key, mesh_secret) or hmac.compare_digest(body_key, mesh_secret)):
                return self._send_json(403, {"ok": False, "error": "Invalid mesh secret"})

        accepted, msg = CHAT_HUB.receive_message(body, relay=False)
        return self._send_json(200, {"ok": True, "accepted": accepted, "id": msg.get("id")})

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _reject_404


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32), ("hWnd", ctypes.c_void_p), ("uID", ctypes.c_uint32), ("uFlags", ctypes.c_uint32),
        ("uCallbackMessage", ctypes.c_uint32), ("hIcon", ctypes.c_void_p), ("szTip", ctypes.c_wchar * 128),
        ("dwState", ctypes.c_uint32), ("dwStateMask", ctypes.c_uint32), ("szInfo", ctypes.c_wchar * 256),
        ("uTimeoutOrVersion", ctypes.c_uint32), ("szInfoTitle", ctypes.c_wchar * 64), ("dwInfoFlags", ctypes.c_uint32),
        ("guidItem", ctypes.c_ubyte * 16), ("hBalloonIcon", ctypes.c_void_p),
    ]


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32), ("style", ctypes.c_uint32), ("lpfnWndProc", ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", ctypes.c_void_p),
        ("hIcon", ctypes.c_void_p), ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p),
        ("lpszMenuName", ctypes.c_wchar_p), ("lpszClassName", ctypes.c_wchar_p), ("hIconSm", ctypes.c_void_p),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _MSG(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint32), ("wParam", ctypes.c_size_t), ("lParam", ctypes.c_ssize_t), ("time", ctypes.c_uint32), ("pt", _POINT)]


class TrayController:
    WM_TRAY = 0x0400 + 42

    def __init__(self) -> None:
        self.hwnd: int | None = None
        self.hicon: int | None = None
        self._wndproc = None
        self.active: bool = False

    def _open_launcher_ui(self) -> None:
        if os.name == "nt":
            u32 = _u32()
            lh = u32.FindWindowW(None, "ViceDeck")
            if lh:
                u32.ShowWindow(ctypes.c_void_p(lh), 9)
                u32.SetForegroundWindow(ctypes.c_void_p(lh))
                return
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{STATE.port}/")

    def set_tip(self, tip: str) -> None:
        if os.name != "nt" or not self.active or not self.hwnd:
            return
        try:
            nid = _NOTIFYICONDATAW(cbSize=ctypes.sizeof(_NOTIFYICONDATAW), hWnd=ctypes.c_void_p(self.hwnd), uID=1, uFlags=0x00000004, szTip=tip[:127])
            ctypes.windll.shell32.Shell_NotifyIconW(1, ctypes.byref(nid))
        except Exception:
            pass

    def remove(self) -> None:
        if os.name == "nt" and self.active and self.hwnd:
            try:
                nid = _NOTIFYICONDATAW(cbSize=ctypes.sizeof(_NOTIFYICONDATAW), hWnd=ctypes.c_void_p(self.hwnd), uID=1)
                ctypes.windll.shell32.Shell_NotifyIconW(2, ctypes.byref(nid))
            except Exception:
                pass
            self.active = False; STATE.tray_active = False

    def start(self) -> None:
        if os.name != "nt":
            return

        def _thread() -> None:
            try:
                u32, k32, s32 = ctypes.windll.user32, ctypes.windll.kernel32, ctypes.windll.shell32
                k32.GetModuleHandleW.restype = ctypes.c_void_p
                u32.DefWindowProcW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t]
                u32.DefWindowProcW.restype = ctypes.c_ssize_t
                u32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
                u32.LoadImageW.restype = ctypes.c_void_p
                u32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
                u32.CreateWindowExW.argtypes = [ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
                u32.CreateWindowExW.restype = ctypes.c_void_p
                s32.Shell_NotifyIconW.argtypes = [ctypes.c_uint32, ctypes.POINTER(_NOTIFYICONDATAW)]
                s32.Shell_NotifyIconW.restype = ctypes.c_bool
                WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t)

                def wnd_proc(hwnd, msg, wp, lp):
                    if msg == self.WM_TRAY and (lp & 0xFFFF) == 0x0203:
                        self._open_launcher_ui()
                        return 0
                    return u32.DefWindowProcW(ctypes.c_void_p(hwnd), msg, wp, lp)

                self._wndproc = WNDPROC(wnd_proc)
                hinst = k32.GetModuleHandleW(None)
                cls = _WNDCLASSEXW(cbSize=ctypes.sizeof(_WNDCLASSEXW), lpfnWndProc=ctypes.cast(self._wndproc, ctypes.c_void_p), hInstance=ctypes.c_void_p(hinst), lpszClassName="ViceDeckTrayWnd")
                u32.RegisterClassExW(ctypes.byref(cls))
                hwnd = u32.CreateWindowExW(0, "ViceDeckTrayWnd", "ViceDeckTray", 0, 0, 0, 0, 0, None, None, ctypes.c_void_p(hinst), None)
                if not hwnd:
                    return
                self.hwnd = int(hwnd)
                ico_path = UI_DIR / "assets" / "tray-icon.ico"
                hicon = u32.LoadImageW(None, str(ico_path), 1, 0, 0, 0x0010 | 0x0040) if ico_path.is_file() else u32.LoadIconW(None, ctypes.c_void_p(32512))
                self.hicon = int(hicon) if hicon else None
                nid = _NOTIFYICONDATAW(cbSize=ctypes.sizeof(_NOTIFYICONDATAW), hWnd=ctypes.c_void_p(self.hwnd), uID=1, uFlags=0x00000007, uCallbackMessage=self.WM_TRAY, hIcon=ctypes.c_void_p(self.hicon), szTip="ViceDeck — Ready")
                self.active = bool(s32.Shell_NotifyIconW(0, ctypes.byref(nid)))
                STATE.tray_active = self.active
                atexit.register(self.remove)
                m = _MSG()
                while u32.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
                    u32.TranslateMessage(ctypes.byref(m))
                    u32.DispatchMessageW(ctypes.byref(m))
            except Exception:
                self.active = False; STATE.tray_active = False

        threading.Thread(target=_thread, daemon=True).start()


TRAY = TrayController()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, code: int, data: Any) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/health":
            return self._send_json(200, {"ok": True, "status": STATE.status, "tray_active": STATE.tray_active, "dev_mode": DEV_MODE})
        if path == "/api/milestones":
            return self._send_json(200, {"ok": True, "milestones": load_milestones(), "git_info": get_launcher_git_info()})
        if path == "/api/state":
            return self._send_json(200, STATE.snapshot())
        if path == "/api/chat/state":
            return self._send_json(200, CHAT_HUB.snapshot())
        if path == "/api/feed24h":
            return self._send_json(200, get_feed_24h())
        if path == "/api/news/twitter":
            return self._send_json(200, fetch_twitter_sentiment_feed(force_refresh=False))
        if path == "/api/rsi-runs":
            return self._send_json(200, {"ok": True, "runs": get_rsi_runs(12)})
        if path == "/api/workspace/folders":
            return self._send_json(200, {"ok": True, "folders": list_workspace_folders(STATE.config)})
        if path == "/api/approvals":
            return self._send_json(200, {"ok": True, "approvals": load_approvals()})
        if path == "/api/workshop/curated":
            return self._send_json(200, get_curated_catalog())
        if path == "/api/mods/warehouse":
            return self._send_json(200, list_mods_warehouse())
        if path == "/api/preflight":
            return self._send_json(200, run_preflight())
        if path == "/api/diagnostics/bundle":
            preflight = run_preflight()
            with STATE.lock:
                cfg_snap = json.loads(json.dumps(STATE.config))
                hw_snap = dict(STATE.hw_stats)
                crash_snap = dict(STATE.last_crash) if isinstance(STATE.last_crash, dict) else STATE.last_crash
            zbytes = playability.build_diagnostic_bundle_zip(
                ROOT,
                cfg_snap,
                preflight,
                hw_snap,
                LOGS_DIR,
                crash_snap,
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="vicedeck-diagnostics.zip"')
            self.send_header("Content-Length", str(len(zbytes)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(zbytes)
            return
        if path == "/api/shader-cache/status":
            with STATE.lock:
                rt = STATE.get_runtime()
                cache_dir = _resolve_path(rt["cache_dir"])
                cur_drv = str((STATE.hw_stats or {}).get("driver_version") or "")
            status = playability.get_shader_cache_status(cache_dir, cur_drv)
            return self._send_json(200, {"ok": True, **status})
        if path == "/api/updates/status":
            return self._send_json(200, UPDATE_SENSOR.status_payload())
        if path == "/api/launcher/update-check":
            q_chan = (parse_qs(parsed.query).get("channel") or [""])[0]
            lu = check_launcher_update(q_chan)
            with STATE.lock:
                STATE.launcher_update_info = lu
            return self._send_json(200, lu)
        if path == "/api/agents":
            with STATE.lock:
                raw_agents = list(STATE.config.get("agents", []))
            return self._send_json(200, {"ok": True, "agents": agents_vault.list_agents(raw_agents, LOCAL_SECRETS_PATH)})
        if path == "/api/repos/local":
            return self._send_json(200, {"ok": True, "repos": agents_vault.list_local_repos(LOCAL_REPOS_DIR)})
        if path == "/api/repos/export-zip":
            qs = parse_qs(parsed.query)
            repo_key = (qs.get("repo_key") or qs.get("repo") or [""])[0].strip()
            if not repo_key:
                return self._send_json(400, {"ok": False, "error": "repo_key query parameter is required."})
            try:
                repo_dir, label = _resolve_dev_repo(repo_key)
                if not repo_dir.is_dir():
                    return self._send_json(404, {"ok": False, "error": f"Repository directory not found: {repo_dir}"})
                zbytes = agents_vault.build_local_repo_zip(repo_dir)
            except ValueError as exc:
                code = 404 if "not found" in str(exc).lower() else 400
                return self._send_json(code, {"ok": False, "error": str(exc)})
            safe_slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(label or repo_dir.name)).strip("-.") or "repo"
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{safe_slug}.zip"')
            self.send_header("Content-Length", str(len(zbytes)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(zbytes)
            return
        if path == "/api/ai/config":
            cfg = _load_local_ai_cfg()
            return self._send_json(200, {"ok": True, "endpoint": cfg["endpoint"], "model": cfg["model"], "has_key": bool(cfg["api_key"]), "has_github_token": bool(cfg.get("github_token"))})
        if path == "/api/agent/tools":
            return self._send_json(200, {"ok": True, "tools": AGENT_TOOLS})
        if path == "/api/config/export":
            bundle = {
                "format": "vicedeck-bundle-v1",
                "active_preset": STATE.config.get("active_preset"),
                "presets": STATE.config.get("presets"),
                "mods": STATE.config.get("mods"),
                "tracked_repos": STATE.config.get("tracked_repos"),
                "tracker_url": STATE.config.get("tracker_url", ""),
                "peers": CHAT_HUB.store.get("peers", []),
            }
            return self._send_json(200, {"ok": True, "bundle": bundle})
        if path == "/api/dev/live-frame":
            jpg = capture_live_frame_jpeg()
            if not jpg:
                self.send_response(204); self.send_header("Cache-Control", "no-store"); self.end_headers(); return
            self.send_response(200); self.send_header("Content-Type", "image/jpeg"); self.send_header("Content-Length", str(len(jpg))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(jpg); return
        if path == "/api/dev/git-details":
            qs = parse_qs(parsed.query)
            repo_key = (qs.get("repo_key") or qs.get("repo") or ["launcher"])[0]
            try:
                res = dev_git_details(repo_key)
                return self._send_json(200 if res.get("ok") else 400, res)
            except Exception as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
        if path == "/api/events":
            q: queue.Queue[str] = queue.Queue(maxsize=100)
            with STATE.lock:
                STATE.sse_clients.append(q)
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-cache"); self.send_header("Connection", "keep-alive"); self.end_headers()
            try:
                while True:
                    try:
                        msg = q.get(timeout=15)
                        self.wfile.write(msg.encode("utf-8")); self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n"); self.wfile.flush()
            except Exception:
                pass
            return

        rel = "index.html" if path == "/" else path.lstrip("/")
        target = (UI_DIR / rel).resolve()
        if not str(target).startswith(str(UI_DIR.resolve())) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not found"); return
        data = target.read_bytes()
        if rel == "index.html":
            data = data.replace(b'name="vicedeck-backend" content="static"', b'name="vicedeck-backend" content="live"')
        self.send_response(200); self.send_header("Content-Type", MIME_TYPES.get(target.suffix.lower(), "application/octet-stream")); self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(data)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        body = self._read_json()

        if path == "/api/play":
            res = launch_game(body)
            if res.get("ok"):
                TRAY.set_tip("ViceDeck — Playing")
            return self._send_json(200, res)
        if path == "/api/launch/preview":
            return self._send_json(200, preview_launch(body))
        if path == "/api/stop":
            res = stop_active_process()
            TRAY.set_tip("ViceDeck — Ready")
            return self._send_json(200, res)
        if path == "/api/focus-game":
            return self._send_json(200, focus_game_window())
        if path == "/api/dev/dock-game":
            return self._send_json(200, dock_game_window(body))
        if path == "/api/dev/embed-game":
            return self._send_json(200, embed_game_in_launcher(body))
        if path == "/api/dev/embed-visibility":
            return self._send_json(200, set_embedded_visibility(bool(body.get("visible", True))))
        if path == "/api/capture-game-window":
            return self._send_json(200, capture_game_window())

        if path == "/api/workspace/init":
            folders = init_workspace_folders(STATE.config)
            STATE.append_log("[workspace] Initialized portable living workspace directories.")
            return self._send_json(200, {"ok": True, "folders": folders, "state": STATE.snapshot()})
        if path == "/api/workspace/open":
            key = str(body.get("key", "overlay"))
            folders = {f["key"]: f for f in list_workspace_folders(STATE.config)}
            item = folders.get(key)
            if not item:
                return self._send_json(400, {"ok": False, "error": "Unknown workspace folder."})
            Path(item["path"]).mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                subprocess.Popen(["explorer", item["path"]])
            return self._send_json(200, {"ok": True, "path": item["path"]})
        if path == "/api/paths":
            with STATE.lock:
                if body.get("workspace_dir"):
                    STATE.config["workspace_dir"] = str(body["workspace_dir"]).strip()
                if "tracker_url" in body:
                    STATE.config["tracker_url"] = str(body["tracker_url"]).strip()
                g = STATE.config.setdefault("game", {})
                if body.get("game_exe"):
                    g["exe"] = str(body["game_exe"]).strip()
                    g["game_dir"] = str(Path(g["exe"]).parent)
                if body.get("mods_dir"):
                    g["mods_dir"] = str(body["mods_dir"]).strip()
                if body.get("saves_dir"):
                    g["saves_dir"] = str(body["saves_dir"]).strip()
                if body.get("cache_dir"):
                    STATE.get_runtime()["cache_dir"] = str(body["cache_dir"]).strip()
                if "edition_name" in body and str(body["edition_name"]).strip():
                    STATE.config["edition_name"] = str(body["edition_name"]).strip()
                if "launcher_upstream" in body and str(body["launcher_upstream"]).strip():
                    STATE.config["launcher_upstream"] = _normalize_upstream_slug(str(body["launcher_upstream"]))
                if "setup_completed" in body:
                    STATE.config["setup_completed"] = bool(body["setup_completed"])
                STATE.save_config()
            return self._send_json(200, {"ok": True, "state": STATE.snapshot()})
        if path == "/api/config/import":
            b = body.get("bundle") if isinstance(body.get("bundle"), dict) else body
            merge = bool(body.get("merge", True))
            with STATE.lock:
                if isinstance(b.get("tracked_repos"), list):
                    if merge:
                        cur_r = {r["repo"]: r for r in STATE.config.get("tracked_repos", []) if r.get("repo")}
                        for r in b["tracked_repos"]:
                            if isinstance(r, dict) and r.get("repo"):
                                cur_r[r["repo"]] = r
                        STATE.config["tracked_repos"] = list(cur_r.values())
                    else:
                        STATE.config["tracked_repos"] = b["tracked_repos"]
                if isinstance(b.get("presets"), dict):
                    if merge:
                        STATE.config.setdefault("presets", {}).update(b["presets"])
                    else:
                        STATE.config["presets"] = b["presets"]
                if isinstance(b.get("mods"), list):
                    if merge:
                        cur_m = {m["id"]: m for m in STATE.config.get("mods", []) if m.get("id")}
                        for m in b["mods"]:
                            if isinstance(m, dict) and m.get("id"):
                                cur_m[m["id"]] = m
                        STATE.config["mods"] = list(cur_m.values())
                    else:
                        STATE.config["mods"] = b["mods"]
                if b.get("tracker_url"):
                    STATE.config["tracker_url"] = str(b["tracker_url"]).strip()
                STATE.save_config()
            return self._send_json(200, {"ok": True, "state": STATE.snapshot()})

        if path == "/api/dialog/pick-file":
            return self._send_json(200, _pick_os_path("file", str(body.get("title", "Select File")), str(body.get("filetypes", "all"))))
        if path == "/api/dialog/pick-folder":
            return self._send_json(200, _pick_os_path("folder", str(body.get("title", "Select Folder"))))

        if path == "/api/workshop/scan":
            return self._send_json(200, scan_workshop_repos())
        if path == "/api/workshop/import-repos":
            res = import_watched_repos(str(body.get("text", "")), list(body.get("repos") or []), bool(body.get("pin", False)))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/workshop/pin-repo":
            res = toggle_pin_repo(str(body.get("repo", "")), body.get("pinned"))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/launcher/self-update":
            res = apply_launcher_self_update(
                str(body.get("upstream", "")),
                str(body.get("branch", "")),
                bool(body.get("restart", True)),
                bool(body.get("dry_run", False)),
                bool(body.get("restart_only", False)),
                str(body.get("channel", "")),
            )
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/launcher/self-update-zip":
            res = apply_launcher_zip_upload(
                str(body.get("filename", "vicedeck-update.zip")),
                str(body.get("content_b64", "")),
                bool(body.get("restart", True)),
            )
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/launcher/rollback":
            backup_id = str(body.get("backup_id", "") or "")
            restart = bool(body.get("restart", False))
            res = updater.rollback_last_update(ROOT, PROTECTED_USER_PATHS, backup_id)
            if not res.get("ok"):
                return self._send_json(400, res)
            STATE.append_log(f"[self-update] Rolled back to backup '{res.get('backup_id')}'.")
            if restart:
                _schedule_launcher_restart()
            return self._send_json(200, {**res, "restarting": restart})
        if path == "/api/crash/dismiss":
            with STATE.lock:
                STATE.last_crash = None
            return self._send_json(200, {"ok": True})
        if path == "/api/shader-cache/purge":
            with STATE.lock:
                rt = STATE.get_runtime()
                cache_dir = _resolve_path(rt["cache_dir"])
                cur_drv = str((STATE.hw_stats or {}).get("driver_version") or "")
            res = playability.archive_and_purge_shader_cache(
                cache_dir,
                cur_drv,
                archive=bool(body.get("archive", True)),
            )
            STATE.append_log(f"[cache] Purged {res.get('removed_files', 0)} shader cache file(s) ({res.get('freed_mb', 0)} MB).")
            return self._send_json(200, {**res, "state": STATE.snapshot()})
        if path == "/api/shader-cache/prewarm":
            with STATE.lock:
                rt = STATE.get_runtime(body.get("runtime_id"))
                runtime_exe = _find_runtime_exe(rt)
                game_exe = _resolve_path(STATE.config["game"]["exe"])
                game_dir = _resolve_path(STATE.config["game"]["game_dir"])
                cache_dir = _resolve_path(rt["cache_dir"])
                cur_drv = str((STATE.hw_stats or {}).get("driver_version") or "")
            cache_dir.mkdir(parents=True, exist_ok=True)
            stamp_path = cache_dir / playability.DRIVER_STAMP_FILENAME
            stamp_path.write_text(
                json.dumps(
                    {
                        "driver_version": cur_drv,
                        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            started_job = False
            if rt.get("supports_warm_cache", True) and runtime_exe.is_file() and game_exe.is_file():
                job_res = start_background_job(
                    f"warm:{rt['id']}",
                    [str(runtime_exe), "warm", "--used"],
                    game_dir if game_dir.is_dir() else ROOT,
                )
                started_job = bool(job_res.get("ok"))
                msg = (
                    f"Started shader/PSO pre-warm job for {rt.get('name', rt['id'])}."
                    if started_job
                    else f"Prepared shader cache directory for {rt.get('name', rt['id'])} ({job_res.get('error', 'busy')})."
                )
            else:
                msg = f"Initialized and driver-stamped shader cache at {cache_dir}."
            status = playability.get_shader_cache_status(cache_dir, cur_drv)
            return self._send_json(200, {"ok": True, "started_job": started_job, "message": msg, "status": status})
        if path == "/api/workshop/discover":
            res = discover_repos(
                str(body.get("query", "")),
                str(body.get("vendor", "all")),
                str(body.get("category", "all")),
                bool(body.get("include_forks", True)),
                bool(body.get("include_portwatch", True)),
            )
            return self._send_json(200, res)
        if path == "/api/updates/check":
            return self._send_json(200, UPDATE_SENSOR.check_now(quiet=False))
        if path == "/api/news/twitter/refresh":
            return self._send_json(200, fetch_twitter_sentiment_feed(force_refresh=True))
        if path == "/api/news/twitter/follow":
            res = update_twitter_follow(str(body.get("action", "add")), str(body.get("value", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/updates/integrate":
            res = UPDATE_SENSOR.integrate(
                str(body.get("id", "")),
                str(body.get("repo", "")),
                str(body.get("sha", "HEAD")),
                str(body.get("target_runtime_id", STATE.config.get("active_runtime"))),
                str(body.get("strategy", "queue_approval")),
            )
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/updates/dismiss":
            return self._send_json(200, UPDATE_SENSOR.dismiss(str(body.get("id", ""))))
        if path == "/api/megafork/build":
            res = build_megafork(
                str(body.get("name", "My Custom MegaFork")),
                str(body.get("base_repo", "Marvisak/VIctory")),
                list(body.get("source_repos") or []),
                str(body.get("vendor", "cross")),
                bool(body.get("auto_build", False)),
                bool(body.get("dry_run", False)),
            )
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/workshop/install-repo":
            slug = str(body.get("repo", "")).strip()
            if "/" not in slug:
                return self._send_json(400, {"ok": False, "error": "Invalid repo slug."})
            safe = re.sub(r"[^a-z0-9_-]+", "-", slug.lower()).strip("-")
            dest = _resolve_path(STATE.config.get("workspace_dir", "./workspace")) / "runtimes" / safe
            dest.parent.mkdir(parents=True, exist_ok=True)
            if (dest / ".git").exists():
                return self._send_json(200, start_background_job(f"pull:{safe}", ["git", "-C", str(dest), "pull", "--ff-only"], dest))
            return self._send_json(200, start_background_job(f"clone:{safe}", ["git", "clone", "--depth=50", f"https://github.com/{slug}.git", str(dest)], dest.parent))
        if path == "/api/workshop/aggregate":
            res = aggregate_repos(str(body.get("target_runtime_id", STATE.config.get("active_runtime"))), list(body.get("repos") or []), str(body.get("mode", "approval_queue")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/workshop/add-repo":
            repo = str(body.get("repo", "")).strip()
            if "/" not in repo:
                return self._send_json(400, {"ok": False, "error": "Repo must be in owner/name format."})
            lic = str(body.get("license", "GPL-3.0-or-later")).strip()
            vendor = str(body.get("vendor", "cross")).strip().lower()
            cat = str(body.get("category") or _infer_repo_meta(repo, str(body.get("tag", "")), lic)["category"]).strip().lower()
            comb = bool(body.get("combinable", True)) and ("GPL-2.0" not in lic) and vendor != "standalone"
            entry = {"repo": repo, "tag": str(body.get("tag", "Community Fork")).strip(), "category": cat, "vendor": vendor, "license": lic, "combinable": comb}
            with STATE.lock:
                STATE.config["tracked_repos"] = [r for r in STATE.config.get("tracked_repos", []) if r["repo"] != repo] + [entry]
                STATE.save_config()
            return self._send_json(200, {"ok": True, "state": STATE.snapshot()})
        if path == "/api/workshop/remove-repo":
            repo = str(body.get("repo", "")).strip()
            with STATE.lock:
                STATE.config["tracked_repos"] = [r for r in STATE.config.get("tracked_repos", []) if r["repo"] != repo]
                STATE.workshop_cache = [r for r in STATE.workshop_cache if r["repo"] != repo]
                STATE.save_config()
            return self._send_json(200, {"ok": True, "state": STATE.snapshot()})
        if path == "/api/workshop/commits":
            try:
                res = fetch_source_commits(str(body.get("repo", "")))
                return self._send_json(200 if res.get("ok") else 403, res)
            except Exception as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
        if path == "/api/workshop/combine":
            res = combine_commit_into_runtime(str(body.get("runtime_id", STATE.config["active_runtime"])), str(body.get("repo", "")), str(body.get("sha", "")), bool(body.get("commit", True)))
            return self._send_json(200 if res.get("ok") else 400, res)

        if path == "/api/approvals/submit":
            rt_id = str(body.get("runtime_id", STATE.config.get("active_runtime", "nvidia_combined_diag")))
            repo = str(body.get("source_repo", "")).strip()
            sha = str(body.get("sha", "")).strip()
            subj = str(body.get("subject", "Proposed commit")).strip()
            note = str(body.get("note", "")).strip()
            if not repo or not sha:
                return self._send_json(400, {"ok": False, "error": "Source repo and commit SHA are required."})
            fw_ok, fw_reason = check_license_firewall(rt_id, repo)
            item = {
                "id": uuid.uuid4().hex[:8],
                "runtime_id": rt_id,
                "source_repo": repo,
                "sha": sha[:12],
                "full_sha": sha,
                "subject": subj[:120],
                "note": note[:200],
                "author": CHAT_HUB.store.get("handle", "Pilot"),
                "firewall_ok": fw_ok,
                "firewall_reason": fw_reason,
                "status": "pending",
                "reviewer": "",
                "created_at": time.strftime("%Y-%m-%d %H:%M"),
            }
            items = load_approvals()
            items.insert(0, item)
            save_approvals(items[:60])
            if body.get("share_to_chat", True):
                CHAT_HUB.send_text("fork-approvals", f"[Approval #{item['id']}] {repo}@{item['sha']} -> {rt_id} | {subj} | Firewall: {'PASS' if fw_ok else 'BLOCKED'}")
            return self._send_json(200, {"ok": True, "item": item, "approvals": items[:60]})

        if path == "/api/approvals/approve":
            aid = str(body.get("id", ""))
            items = load_approvals()
            target = next((x for x in items if x.get("id") == aid), None)
            if not target:
                return self._send_json(404, {"ok": False, "error": "Approval request not found."})
            fw_ok, fw_reason = check_license_firewall(target["runtime_id"], target["source_repo"])
            if not fw_ok:
                return self._send_json(403, {"ok": False, "error": fw_reason})
            rt = STATE.get_runtime(target["runtime_id"])
            repo_dir = _resolve_path(rt["repo_path"])
            apply_note = "Recorded approval (clone runtime repo to auto cherry-pick)"
            if (repo_dir / ".git").exists():
                comb = combine_commit_into_runtime(target["runtime_id"], target["source_repo"], target.get("full_sha") or target["sha"], True)
                if not comb.get("ok"):
                    return self._send_json(400, comb)
                apply_note = comb.get("message", "Applied cleanly")
            target["status"] = "approved"
            target["reviewer"] = CHAT_HUB.store.get("handle", "Pilot")
            target["resolution"] = apply_note
            save_approvals(items)
            CHAT_HUB.send_text("fork-approvals", f"[APPROVED #{aid}] {target['source_repo']}@{target['sha']} by {target['reviewer']}: {apply_note}")
            return self._send_json(200, {"ok": True, "message": apply_note, "approvals": items})

        if path == "/api/approvals/reject":
            aid = str(body.get("id", ""))
            items = load_approvals()
            target = next((x for x in items if x.get("id") == aid), None)
            if not target:
                return self._send_json(404, {"ok": False, "error": "Approval request not found."})
            target["status"] = "rejected"
            target["reviewer"] = CHAT_HUB.store.get("handle", "Pilot")
            target["resolution"] = str(body.get("reason", "Declined in peer review")).strip()
            save_approvals(items)
            return self._send_json(200, {"ok": True, "approvals": items})

        if path == "/api/ai/config":
            api_key = body["api_key"] if "api_key" in body and str(body["api_key"]).strip() != "__KEEP__" else None
            gh_tok = body["github_token"] if "github_token" in body and str(body["github_token"]).strip() != "__KEEP__" else None
            saved = _save_local_ai_cfg(str(body.get("endpoint", "")), str(body.get("model", "")), api_key, gh_tok)
            return self._send_json(200, {"ok": True, "ai_config": saved})
        if path == "/api/ai/analyze":
            return self._send_json(200, run_ai_analysis(str(body.get("mode", "logs")), str(body.get("prompt", ""))))
        if path == "/api/ai/agent":
            return self._send_json(200, generate_agent_plan(str(body.get("goal", "")), bool(body.get("use_llm", False))))
        if path == "/api/ai/execute-plan":
            return self._send_json(200, execute_agent_plan(list(body.get("steps") or [])))
        if path == "/api/dev/prompt-bundle":
            return self._send_json(200, build_dev_prompt_bundle())

        if path == "/api/chat/handle":
            res = CHAT_HUB.set_handle(str(body.get("handle", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/chat/rooms":
            res = CHAT_HUB.add_room(str(body.get("name", "")), str(body.get("topic", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/chat/peers":
            res = CHAT_HUB.add_peer(str(body.get("name", "")), str(body.get("url", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/chat/send":
            res = CHAT_HUB.send_text(str(body.get("room_id", "general-lobby")), str(body.get("text", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/chat/push-fork":
            res = CHAT_HUB.push_fork(str(body.get("room_id", "fork-approvals")), str(body.get("repo_key", "launcher")), str(body.get("note", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/chat/p2p-receive":
            mesh_secret = STATE.get_mesh_secret()
            if mesh_secret:
                hdr_key = str(self.headers.get("X-ViceDeck-Mesh-Key") or "").strip()
                body_key = str(body.get("mesh_secret") or "").strip()
                if not (hmac.compare_digest(hdr_key, mesh_secret) or hmac.compare_digest(body_key, mesh_secret)):
                    return self._send_json(403, {"ok": False, "error": "Invalid mesh secret"})
            accepted, msg = CHAT_HUB.receive_message(body, relay=False)
            return self._send_json(200, {"ok": True, "accepted": accepted, "id": msg.get("id")})

        if path == "/api/shutdown":
            client_ip = self.client_address[0] if self.client_address else ""
            if client_ip not in ("127.0.0.1", "::1"):
                return self._send_json(403, {"ok": False, "error": "Shutdown is strictly restricted to loopback clients."})
            self._send_json(200, {"ok": True, "shutting_down": True})
            try:
                self.wfile.flush()
            except Exception:
                pass

            def _shutdown_soon() -> None:
                time.sleep(0.15)
                STATE.shutdown_services()
                os._exit(0)

            threading.Thread(target=_shutdown_soon, daemon=True).start()
            return

        if path == "/api/dev/git-branch":
            repo_key = str(body.get("repo_key") or body.get("repo") or "launcher")
            return self._send_json(200, dev_git_branch(repo_key, str(body.get("branch", ""))))
        if path == "/api/dev/git-commit":
            repo_key = str(body.get("repo_key") or body.get("repo") or "launcher")
            return self._send_json(200, dev_git_commit(repo_key, str(body.get("message", ""))))
        if path == "/api/dev/git-push":
            repo_key = str(body.get("repo_key") or body.get("repo") or "launcher")
            return self._send_json(200, dev_git_push(repo_key, str(body.get("remote", "origin")), str(body.get("branch", ""))))
        if path == "/api/repos/save-local":
            repo_in = str(body.get("repo") or body.get("url") or "").strip()
            branch_in = str(body.get("branch") or "").strip()
            custom_name_in = str(body.get("custom_name") or body.get("name") or "").strip()
            try:
                tok = _load_local_ai_cfg().get("github_token", "")
                res = agents_vault.save_repo_locally(
                    repo_in,
                    LOCAL_REPOS_DIR,
                    branch_in,
                    github_token=tok,
                    custom_name=custom_name_in,
                )
            except ValueError as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
            if res.get("ok"):
                _maybe_track_saved_repo(repo_in)
            local_repos = agents_vault.list_local_repos(LOCAL_REPOS_DIR)
            if not res.get("ok"):
                return self._send_json(400, {**res, "error": res.get("message") or "Failed to save repository locally.", "local_repos": local_repos})
            return self._send_json(200, {**res, "local_repos": local_repos})
        if path == "/api/repos/init-local":
            name_in = str(body.get("name") or "").strip()
            desc_in = str(body.get("description") or "").strip()
            branch_in = str(body.get("branch") or body.get("default_branch") or "main").strip() or "main"
            remote_url_in = str(body.get("remote_url") or "").strip()
            try:
                res = agents_vault.init_local_repo(name_in, LOCAL_REPOS_DIR, desc_in, branch_in, remote_url_in)
            except ValueError as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
            except Exception as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
            return self._send_json(200, {**res, "local_repos": agents_vault.list_local_repos(LOCAL_REPOS_DIR)})
        if path == "/api/repos/git-remote":
            repo_key = str(body.get("repo_key") or body.get("repo") or "").strip()
            remote_name = str(body.get("remote_name") or body.get("remote") or "origin").strip() or "origin"
            remote_url = str(body.get("remote_url") or body.get("url") or "").strip()
            try:
                repo_dir, _ = _resolve_dev_repo(repo_key)
                res = agents_vault.git_set_remote(repo_dir, remote_name, remote_url)
            except ValueError as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
            local_repos = agents_vault.list_local_repos(LOCAL_REPOS_DIR)
            if not res.get("ok"):
                return self._send_json(400, {**res, "error": res.get("message") or "Failed to set remote.", "local_repos": local_repos})
            return self._send_json(200, {**res, "details": dev_git_details(repo_key), "local_repos": local_repos})
        if path == "/api/repos/git-pull":
            repo_key = str(body.get("repo_key") or body.get("repo") or "").strip()
            remote_name = str(body.get("remote") or "origin").strip() or "origin"
            branch_in = str(body.get("branch") or "").strip()
            try:
                repo_dir, _ = _resolve_dev_repo(repo_key)
                tok = _load_local_ai_cfg().get("github_token", "")
                res = agents_vault.git_pull_repo(repo_dir, remote_name, branch_in, github_token=tok)
            except ValueError as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
            local_repos = agents_vault.list_local_repos(LOCAL_REPOS_DIR)
            details = dev_git_details(repo_key)
            if not res.get("ok"):
                return self._send_json(400, {**res, "error": res.get("message") or "Pull failed.", "details": details, "local_repos": local_repos})
            return self._send_json(200, {**res, "details": details, "local_repos": local_repos})

        if path == "/api/agents/save":
            try:
                with STATE.lock:
                    agents, saved = agents_vault.upsert_agent(
                        STATE.config.get("agents", []),
                        body,
                        LOCAL_SECRETS_PATH,
                    )
                    STATE.config["agents"] = agents
                    STATE.save_config()
            except ValueError as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
            return self._send_json(200, {"ok": True, "agent": saved, "agents": agents})
        if path == "/api/agents/delete":
            target_id = str(body.get("agent_id") or body.get("id") or "").strip()
            with STATE.lock:
                agents, deleted = agents_vault.delete_agent(
                    STATE.config.get("agents", []),
                    target_id,
                    LOCAL_SECRETS_PATH,
                )
                if deleted:
                    STATE.config["agents"] = agents
                    STATE.save_config()
            return self._send_json(200, {"ok": True, "deleted": deleted, "agents": agents})
        if path == "/api/agents/ping":
            agent_id = str(body.get("agent_id") or body.get("id") or "").strip()
            agent = _find_agent_by_id(agent_id)
            if not agent:
                return self._send_json(404, {"ok": False, "error": f"Agent '{agent_id}' not found."})
            return self._send_json(200, agents_vault.ping_agent(agent, LOCAL_SECRETS_PATH))
        if path == "/api/agents/run":
            agent_id = str(body.get("agent_id") or body.get("id") or "").strip()
            agent = _find_agent_by_id(agent_id)
            if not agent:
                return self._send_json(404, {"ok": False, "error": f"Agent '{agent_id}' not found."})
            prompt_txt = str(body.get("prompt") or "").strip()
            extra_ctx = str(body.get("context_text") or "").strip()
            with STATE.lock:
                rt = STATE.get_runtime()
                preset_id = str(STATE.config.get("active_preset") or "")
                recent_logs = list(STATE.log_tail[-12:])
            ctx = _build_agent_run_context(rt, preset_id, recent_logs, extra_ctx)
            res = agents_vault.run_custom_agent(agent, prompt_txt, ctx, LOCAL_SECRETS_PATH)
            STATE.append_log(f"[agents] Ran '{res.get('agent_name', agent_id)}' ({res.get('mode', 'heuristic')}, {res.get('latency_ms', 0)} ms).")
            return self._send_json(200, res)
        if path == "/api/agents/import":
            raw_card = body.get("card") if "card" in body else body
            if isinstance(raw_card, str):
                try:
                    raw_card = json.loads(raw_card)
                except ValueError as exc:
                    return self._send_json(400, {"ok": False, "error": f"Invalid JSON agent card: {exc}"})
            force_friend = bool(body.get("force_friend", True))
            try:
                with STATE.lock:
                    agents, saved = agents_vault.import_agent_card(
                        STATE.config.get("agents", []),
                        raw_card,
                        LOCAL_SECRETS_PATH,
                        force_friend=force_friend,
                    )
                    STATE.config["agents"] = agents
                    STATE.save_config()
            except ValueError as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
            return self._send_json(200, {"ok": True, "agent": saved, "agents": agents})
        if path == "/api/agents/share-peer":
            agent_id = str(body.get("agent_id") or body.get("id") or "").strip()
            agent = _find_agent_by_id(agent_id)
            if not agent:
                return self._send_json(404, {"ok": False, "error": f"Agent '{agent_id}' not found."})
            card = agents_vault.export_agent_card(agent)
            room = str(body.get("room") or body.get("room_id") or "general-lobby").strip() or "general-lobby"
            note = str(body.get("note") or "").strip()
            header = f"[Shared Agent: {card['name']} | role={card['role']} | transport={card['transport']}]"
            if note:
                header = f"{header} {note}"
            card_json = json.dumps(card, ensure_ascii=False)
            share_text = f"{header}\n{card_json}"[:1200]
            msg = {
                "id": uuid.uuid4().hex[:12],
                "room_id": room,
                "author": CHAT_HUB.store.get("handle", "Pilot"),
                "peer_id": CHAT_HUB.store.get("peer_id", "local"),
                "type": "text",
                "text": share_text,
                "agent_card": card,
                "ts": int(time.time()),
            }
            CHAT_HUB.receive_message(msg, relay=True)
            return self._send_json(200, {"ok": True, "card": card})

        if path == "/api/customize":
            with STATE.lock:
                ui_cust = _sanitize_ui_customization(body, STATE.config.get("ui_customization"))
                STATE.config["ui_customization"] = ui_cust
                if "edition_name" in body and str(body.get("edition_name") or "").strip():
                    STATE.config["edition_name"] = str(body["edition_name"]).strip()[:48]
                STATE.save_config()
                edition_name = STATE.config.get("edition_name", "ViceDeck")
            return self._send_json(200, {"ok": True, "ui_customization": ui_cust, "edition_name": edition_name})

        if path == "/api/dev/fork-self":
            res = dev_fork_self(
                str(body.get("target", "launcher")),
                str(body.get("github_user", "")),
                str(body.get("fork_repo_name", "")),
                str(body.get("branch", "custom/my-vicedeck")),
                str(body.get("remote_name", "my-fork")),
                bool(body.get("create_via_api", False)),
                bool(body.get("auto_push", False)),
            )
            return self._send_json(200 if res.get("ok") else 400, res)

        if path == "/api/settings":
            with STATE.lock:
                for key in (
                    "active_game", "active_runtime", "active_preset", "console", "window_size",
                    "display_mode", "fullscreen", "smooth_motion", "auto_enter_game", "save_slot",
                    "selected_mod_id", "master_mods_enabled", "play_mode", "edition_name",
                    "launcher_upstream", "launcher_branch", "setup_completed", "fps_cap",
                    "shader_backend", "dlss_fsr_mode", "raytracing_mode", "texture_streaming_mb",
                    "async_compute", "low_latency_mode", "process_priority", "launch_args",
                    "close_launcher_on_play", "tracker_url", "update_check_interval_min",
                ):
                    if key in body:
                        STATE.config[key] = body[key]
                if "close_launcher_on_play" in body:
                    STATE.config.setdefault("app_prefs", {})["close_launcher_on_play"] = bool(body["close_launcher_on_play"])
                if "multiplayer" in body and isinstance(body["multiplayer"], dict):
                    mp_in = body["multiplayer"]
                    mp = STATE.config.setdefault("multiplayer", {})
                    if "p2p_port" in mp_in and mp_in["p2p_port"] not in (None, ""):
                        raw_p2p = mp_in["p2p_port"]
                        try:
                            if isinstance(raw_p2p, bool):
                                raise ValueError("bool")
                            p2p_val = int(raw_p2p)
                            if not (1024 <= p2p_val <= 65535):
                                raise ValueError("range")
                        except (TypeError, ValueError):
                            return self._send_json(400, {"ok": False, "error": "multiplayer.p2p_port must be an integer between 1024 and 65535."})
                        mp["p2p_port"] = p2p_val
                    for mk, mv in mp_in.items():
                        k_str = str(mk)
                        if k_str == "p2p_port":
                            if mv in (None, ""):
                                mp["p2p_port"] = 18430
                            continue
                        if k_str == "mesh_secret":
                            mp["mesh_secret"] = str(mv if mv is not None else "").strip()[:256]
                        else:
                            mp[k_str] = mv
                if "app_prefs" in body and isinstance(body["app_prefs"], dict):
                    ap = STATE.config.setdefault("app_prefs", {})
                    for ak, av in body["app_prefs"].items():
                        k_str = str(ak)
                        if k_str in (
                            "shared_folder_mode",
                            "dev_watch_logs",
                            "auto_open_browser",
                            "close_launcher_on_play",
                            "auto_check_updates",
                            "auto_apply_updates",
                            "low_overhead_game_mode",
                            "pin_p_cores",
                            "high_perf_power_plan",
                            "auto_backup_before_restore",
                        ):
                            ap[k_str] = bool(av)
                            if k_str == "close_launcher_on_play":
                                STATE.config["close_launcher_on_play"] = bool(av)
                        elif k_str in ("shared_folder_path", "window_mode", "language", "update_channel"):
                            val = str(av if av is not None else "").strip()
                            if k_str == "update_channel":
                                val = val.lower()
                                if val not in ("branch", "release"):
                                    val = "branch"
                            ap[k_str] = val
                        else:
                            ap[k_str] = av
                if "custom_env" in body and isinstance(body["custom_env"], dict):
                    STATE.config["custom_env"] = {str(k): str(v) for k, v in body["custom_env"].items()}
                if body.get("delete_env_key"):
                    STATE.config.setdefault("custom_env", {}).pop(str(body["delete_env_key"]).strip(), None)
                STATE.save_config()
                sync_shared = bool((STATE.config.get("app_prefs") or {}).get("shared_folder_mode", False))
            if sync_shared:
                threading.Thread(target=STATE.sync_shared_folder, daemon=True).start()
            return self._send_json(200, {"ok": True, "state": STATE.snapshot()})

        if path == "/api/settings/reset":
            res = reset_settings(bool(body.get("keep_paths", True)))
            return self._send_json(200 if res.get("ok") else 400, res)

        if path == "/api/open-external":
            import webbrowser
            url = str(body.get("url", "")).strip()
            if not url.startswith(("https://", "http://")):
                return self._send_json(400, {"ok": False, "error": "Unsupported URL"})
            webbrowser.open(url)
            return self._send_json(200, {"ok": True})

        if path == "/api/mods/toggle":
            mod_id = body.get("id")
            with STATE.lock:
                if body.get("master") is not None:
                    STATE.config["master_mods_enabled"] = bool(body["master"])
                if mod_id:
                    for mod in STATE.config["mods"]:
                        if mod["id"] == mod_id:
                            mod["enabled"] = bool(body.get("enabled", not mod["enabled"]))
                            STATE.config["selected_mod_id"] = mod_id
                            break
                STATE.save_config()
                STATE.mod_conflicts = playability.compute_mod_conflicts(
                    _resolve_path(STATE.config["game"]["mods_dir"]),
                    STATE.config.get("mods", []),
                )
            return self._send_json(200, {"ok": True, "state": STATE.snapshot()})

        if path == "/api/mods/reorder":
            order = body.get("order")
            if not isinstance(order, list):
                return self._send_json(400, {"ok": False, "error": "order must be a list of mod IDs."})
            with STATE.lock:
                cur_mods = list(STATE.config.get("mods", []))
                by_id = {str(m.get("id") or ""): m for m in cur_mods if isinstance(m, dict) and m.get("id")}
                reordered: list[dict[str, Any]] = []
                seen: set[str] = set()
                for raw_id in order:
                    mid = str(raw_id or "")
                    if mid in by_id and mid not in seen:
                        reordered.append(by_id[mid])
                        seen.add(mid)
                for m in cur_mods:
                    mid = str(m.get("id") or "")
                    if mid not in seen:
                        reordered.append(m)
                STATE.config["mods"] = reordered
                STATE.save_config()
                conflicts = playability.compute_mod_conflicts(
                    _resolve_path(STATE.config["game"]["mods_dir"]),
                    reordered,
                )
                STATE.mod_conflicts = conflicts
            return self._send_json(200, {"ok": True, "mods": reordered, "mod_conflicts": conflicts, "state": STATE.snapshot()})

        if path == "/api/mods/config":
            mod_id = body.get("id")
            values = body.get("values", {})
            with STATE.lock:
                for mod in STATE.config["mods"]:
                    if mod["id"] == mod_id:
                        for f in mod.get("config_fields", []):
                            if f["key"] in values:
                                f["value"] = str(values[f["key"]])
                                mod.setdefault("env_overrides", {})[f["key"]] = str(values[f["key"]])
                        break
                STATE.save_config()
            return self._send_json(200, {"ok": True, "state": STATE.snapshot()})

        if path == "/api/mods/create":
            name = str(body.get("name", "")).strip()
            env_k = str(body.get("env_key", "")).strip()
            env_v = str(body.get("env_val", "")).strip()
            if not name:
                return self._send_json(400, {"ok": False, "error": "Mod name is required."})
            mid = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_") or f"mod_{int(time.time())}"
            new_mod = {
                "id": mid, "name": name, "game_label": "Miami Simulator", "version": "v1.0", "rating": 5.0,
                "author": "Custom User Module", "enabled": True, "icon": "assets/mod-fps.png",
                "description": str(body.get("description", "")).strip() or "Custom environment override.",
                "env_overrides": {env_k: env_v} if env_k else {},
                "config_fields": ([{"key": env_k, "label": env_k, "type": "text", "value": env_v}] if env_k else []),
            }
            with STATE.lock:
                STATE.config["mods"].append(new_mod)
                STATE.save_config()
            return self._send_json(200, {"ok": True, "state": STATE.snapshot()})

        if path == "/api/mods/install-archive":
            return self._send_json(200, install_mod_archive(body))
        if path == "/api/mods/warehouse/install":
            res = install_warehouse_mod(str(body.get("id", "")), bool(body.get("clone_repo", False)))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/mods/delete":
            res = delete_installed_mod(str(body.get("id", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/mods/open-folder":
            mods_dir = _resolve_path(STATE.config["game"]["mods_dir"]) / "overlay"
            mods_dir.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                subprocess.Popen(["explorer", str(mods_dir)])
            return self._send_json(200, {"ok": True, "path": str(mods_dir)})

        if path == "/api/saves/restore":
            try:
                msg = restore_save_slot(str(body.get("slot", STATE.config.get("save_slot", ""))))
                with STATE.lock:
                    STATE.config["save_slot"] = str(body.get("slot", "")); STATE.save_config()
                return self._send_json(200, {"ok": True, "message": msg})
            except Exception as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})

        if path == "/api/saves/snapshot":
            try:
                msg = snapshot_live_save(str(body.get("name", "")))
                return self._send_json(200, {"ok": True, "message": msg, "state": STATE.snapshot()})
            except Exception as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})

        if path == "/api/runtime/install":
            res = install_runtime_repo(str(body.get("runtime_id", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/runtime/download-release":
            res = STATE.download_runtime_release(str(body.get("runtime_id") or STATE.config.get("active_runtime", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/runtime/build":
            rt = STATE.get_runtime(body.get("runtime_id"))
            return self._send_json(200, start_background_job(f"build:{rt['id']}", ["cargo", "build", *rt.get("build_args", [])], _resolve_path(rt["repo_path"])))
        if path == "/api/runtime/warm-shaders":
            rt = STATE.get_runtime(body.get("runtime_id"))
            exe = _resolve_path(rt["exe_path"])
            if not exe.is_file():
                return self._send_json(400, {"ok": False, "error": f"Runtime binary not found at {exe}."})
            return self._send_json(200, start_background_job(f"shaders:{rt['id']}", [str(exe), "shaders", str(_resolve_path(STATE.config["game"]["game_dir"]))], _resolve_path(STATE.config["game"]["game_dir"])))
        if path == "/api/runtime/warm-psos":
            rt = STATE.get_runtime(body.get("runtime_id"))
            exe = _resolve_path(rt["exe_path"])
            if not exe.is_file():
                return self._send_json(400, {"ok": False, "error": f"Runtime binary not found at {exe}."})
            return self._send_json(200, start_background_job(f"warm:{rt['id']}", [str(exe), "warm", "--used"], _resolve_path(STATE.config["game"]["game_dir"])))

        if path == "/api/milestones/status":
            ms_id, new_st = str(body.get("id", "")), str(body.get("status", "ready"))
            data = load_milestones()
            for m in data.get("milestones", []):
                if m.get("id") == ms_id:
                    m["status"] = new_st
            save_milestones(data)
            return self._send_json(200, {"ok": True, "milestones": data, "git_info": get_launcher_git_info()})
        if path == "/api/milestones/merge":
            return self._send_json(200, merge_milestone_to_main(str(body.get("id", "")), str(body.get("message", ""))))
        if path == "/api/milestones/package-exe":
            cmd = ["powershell", "-NoProfile", "-Command", f"cargo build --manifest-path '{ROOT / 'desktop' / 'Cargo.toml'}' --release; if ($LASTEXITCODE -eq 0) {{ Copy-Item '{ROOT / 'desktop' / 'target' / 'release' / 'vicedeck-desktop.exe'}' '{ROOT / 'ViceDeck.exe'}' -Force }}"]
            return self._send_json(200, start_background_job("package-exe", cmd, ROOT / "desktop"))

        return self._send_json(404, {"ok": False, "error": f"Unknown endpoint {path}"})


def main() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="ViceDeck Runtime Hub Server")
    parser.add_argument("--port", type=int, default=18420)
    parser.add_argument("--dev", action="store_true")
    parser.add_argument("--wait-pid", type=int, default=0)
    args = parser.parse_args()
    global DEV_MODE
    if args.dev:
        DEV_MODE = True
    if args.wait_pid and args.wait_pid > 0:
        updater.wait_for_pid_exit(args.wait_pid, timeout=6.0)
    STATE.port = args.port
    TRAY.start()
    UPDATE_SENSOR.start()
    threading.Thread(target=STATE._ui_watch_loop, daemon=True).start()
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    STATE.http_server = server
    _SERVER_REFS["http_server"] = server
    updater.mark_boot_healthy(ROOT)

    p2p_port = STATE.get_p2p_port()
    STATE.p2p_port = p2p_port
    try:
        p2p_server = ThreadingHTTPServer(("0.0.0.0", p2p_port), P2PHandler)
        STATE.p2p_server = p2p_server
        _SERVER_REFS["p2p_server"] = p2p_server
        threading.Thread(target=p2p_server.serve_forever, name="ViceDeck-P2P", daemon=True).start()
        print(f"ViceDeck P2P listener on http://0.0.0.0:{p2p_port}", flush=True)
    except Exception as exc:
        STATE.append_log(f"[p2p] Warning: failed to bind P2P listener on 0.0.0.0:{p2p_port}: {exc}")
        print(f"Warning: failed to bind P2P listener on 0.0.0.0:{p2p_port}: {exc}", file=sys.stderr, flush=True)

    mode_tag = " [DEV HOT-RELOAD]" if DEV_MODE else ""
    print(f"ViceDeck{mode_tag} listening on http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    finally:
        STATE.shutdown_services()


if __name__ == "__main__":
    main()
