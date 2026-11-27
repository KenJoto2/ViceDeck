import argparse
import atexit
import base64
import ctypes
import io
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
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
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"
CONFIG_EXAMPLE_PATH = ROOT / "config.example.json"
MILESTONES_PATH = ROOT / "milestones.json"
CHAT_STORE_PATH = ROOT / "chat_store.json"
APPROVALS_PATH = ROOT / "approvals.json"
LOCAL_SECRETS_PATH = ROOT / ".vicedeck.local.json"
UI_DIR = ROOT / "ui"
LOGS_DIR = ROOT / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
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


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def get_system_ram_stats() -> dict[str, Any]:
    if os.name != "nt":
        return {"ram_total_gb": 16.0, "ram_used_gb": 0.0, "ram_pct": 0}
    stat = MEMORYSTATUSEX()
    stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
        total_gb = round(stat.ullTotalPhys / (1024**3), 1)
        used_gb = round((stat.ullTotalPhys - stat.ullAvailPhys) / (1024**3), 1)
        return {"ram_total_gb": total_gb, "ram_used_gb": used_gb, "ram_pct": int(stat.dwMemoryLoad)}
    return {"ram_total_gb": 0.0, "ram_used_gb": 0.0, "ram_pct": 0}


def _probe_wmi_gpu() -> dict[str, Any]:
    global _FALLBACK_GPU_INFO
    if _FALLBACK_GPU_INFO is not None:
        return dict(_FALLBACK_GPU_INFO)
    info = {"gpu_name": "AMD / NVIDIA GPU", "vram_used_mb": 0, "vram_total_mb": 8192, "gpu_util": 0, "gpu_temp": 0}
    if os.name == "nt":
        try:
            ps = (
                "Get-CimInstance Win32_VideoController | "
                "Where-Object { $_.AdapterRAM -gt 0 } | "
                "Sort-Object AdapterRAM -Descending | Select-Object -First 1 Name,AdapterRAM | ConvertTo-Json -Compress"
            )
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", ps],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=3,
                creationflags=_no_win_flag(),
            ).strip()
            if out:
                obj = json.loads(out)
                if obj.get("Name"):
                    info["gpu_name"] = str(obj["Name"]).strip()
                if obj.get("AdapterRAM"):
                    mb = int(int(obj["AdapterRAM"]) / (1024 * 1024))
                    if mb > 256:
                        info["vram_total_mb"] = mb
        except Exception:
            pass
    _FALLBACK_GPU_INFO = dict(info)
    return info


def get_gpu_vram_stats() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
            creationflags=_no_win_flag(),
        ).strip()
        first = out.splitlines()[0].split(",")
        return {
            "gpu_name": first[0].strip(),
            "vram_used_mb": int(float(first[1].strip())),
            "vram_total_mb": int(float(first[2].strip())),
            "gpu_util": int(float(first[3].strip())),
            "gpu_temp": int(float(first[4].strip())),
        }
    except Exception:
        return _probe_wmi_gpu()


def _load_local_ai_cfg() -> dict[str, Any]:
    default = {"endpoint": "http://127.0.0.1:11434/v1", "model": "llama3.1", "api_key": ""}
    if LOCAL_SECRETS_PATH.is_file():
        try:
            data = json.loads(LOCAL_SECRETS_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return {
                    "endpoint": str(data.get("endpoint") or default["endpoint"]).strip(),
                    "model": str(data.get("model") or default["model"]).strip(),
                    "api_key": str(data.get("api_key") or "").strip(),
                }
        except Exception:
            pass
    return default


def _save_local_ai_cfg(endpoint: str, model: str, api_key: str | None) -> dict[str, Any]:
    cur = _load_local_ai_cfg()
    nxt = {
        "endpoint": (endpoint or cur["endpoint"]).strip().rstrip("/"),
        "model": (model or cur["model"]).strip(),
        "api_key": cur["api_key"] if api_key is None else api_key.strip(),
    }
    tmp = LOCAL_SECRETS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(nxt, indent=2), encoding="utf-8")
    tmp.replace(LOCAL_SECRETS_PATH)
    return {"endpoint": nxt["endpoint"], "model": nxt["model"], "has_key": bool(nxt["api_key"])}


class LauncherState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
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
        self.log_tail: list[str] = []
        self.workshop_cache: list[dict[str, Any]] = []
        self.tracker_summary: dict[str, Any] = {}
        self.sse_clients: list[queue.Queue[str]] = []
        self.hw_stats: dict[str, Any] = {**get_gpu_vram_stats(), **get_system_ram_stats()}
        self._hw_thread = threading.Thread(target=self._poll_hw_loop, daemon=True)
        self._hw_thread.start()

    def _load_config(self) -> dict[str, Any]:
        if not CONFIG_PATH.is_file() and CONFIG_EXAMPLE_PATH.is_file():
            shutil.copy2(CONFIG_EXAMPLE_PATH, CONFIG_PATH)
        with CONFIG_PATH.open("r", encoding="utf-8-sig") as f:
            return json.load(f)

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

    def append_log(self, line: str) -> None:
        clean = ANSI_RE.sub("", line.rstrip("\r\n"))
        if not clean:
            return
        with self.lock:
            self.log_tail.append(clean)
            if len(self.log_tail) > 250:
                self.log_tail = self.log_tail[-250:]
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
        self.broadcast("log", {"line": clean, "telemetry": self.telemetry})

    def _poll_hw_loop(self) -> None:
        while True:
            time.sleep(2.0)
            stats = {**get_gpu_vram_stats(), **get_system_ram_stats()}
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

    def resolve_effective_env(self) -> tuple[dict[str, str], list[str]]:
        cfg = self.config
        preset_id = cfg.get("active_preset", "nvidia_8gb_speed")
        preset = cfg.get("presets", {}).get(preset_id, {})
        env_map: dict[str, str] = {k: str(v) for k, v in preset.get("env", {}).items()}
        env_map["VD_CONSOLE_PROFILE"] = str(cfg.get("console", preset.get("console", "profile-s")))
        win_sz = str(cfg.get("window_size", "800x450"))
        env_map["VD_WINDOW_SIZE"] = win_sz
        env_map["VD_SHOW_AFTER"] = "1"
        if cfg.get("fullscreen"):
            env_map["VD_FULLSCREEN"] = "1"
        else:
            env_map["VD_WINDOW_MAX"] = win_sz

        rt = self.get_runtime()
        env_map["VD_CACHE_DIR"] = str(_resolve_path(rt["cache_dir"]))
        env_map["VD_DATA_DIR"] = str(_resolve_path(cfg["game"]["data_dir"]))
        env_map["VD_GAME_DIR"] = str(_resolve_path(cfg["game"]["game_dir"]))
        env_map["VD_OVERLAY_DIR"] = str(_resolve_path(cfg["game"]["mods_dir"]) / "overlay")

        active_mods: list[str] = []
        if cfg.get("master_mods_enabled", True):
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

        return env_map, active_mods

    def enrich_runtime(self, rt: dict[str, Any]) -> dict[str, Any]:
        item = dict(rt)
        exe = _resolve_path(rt["exe_path"])
        repo = _resolve_path(rt["repo_path"])
        cache = _resolve_path(rt["cache_dir"])
        item["exe_exists"] = exe.is_file()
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
        while True:
            time.sleep(0.4)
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
            return {
                "config": self.config,
                "status": self.status,
                "job_kind": self.job_kind,
                "dev_mode": DEV_MODE,
                "tray_active": self.tray_active,
                "embedded_in_launcher": self.embedded_in_launcher,
                "git_info": get_launcher_git_info(),
                "milestones": load_milestones(),
                "hw": self.hw_stats,
                "telemetry": self.telemetry,
                "active_runtime_info": self.enrich_runtime(self.get_runtime()),
                "runtimes_info": [self.enrich_runtime(r) for r in self.config.get("runtimes", [])],
                "saves": self.list_saves(),
                "effective_env": eff_env,
                "mods_active_count": len(active_mods),
                "log_tail": self.log_tail[-80:],
                "workshop_repos": self.workshop_cache,
                "tracker": self.tracker_summary,
                "workspace_folders": list_workspace_folders(self.config),
                "approvals_count": len([a for a in load_approvals() if a.get("status") == "pending"]),
                "ai_config": {"endpoint": ai_cur["endpoint"], "model": ai_cur["model"], "has_key": bool(ai_cur["api_key"])},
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
    return f"Saved live checkpoint as '{clean_name}'."


def stage_overlay_mods() -> list[str]:
    overlay_dir = _resolve_path(STATE.config["game"]["mods_dir"]) / "overlay"
    overlay_dir.mkdir(parents=True, exist_ok=True)
    return [str(p.relative_to(overlay_dir)) for p in overlay_dir.rglob("*") if p.is_file()]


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


def launch_game(opts: dict[str, Any] | None = None) -> dict[str, Any]:
    opts = opts or {}
    with STATE.lock:
        if STATE.game_proc and STATE.game_proc.poll() is None:
            return {"ok": False, "error": "Session is already running."}
        if opts.get("display_mode"):
            dm = str(opts["display_mode"])
            STATE.config["display_mode"] = dm
            STATE.config["fullscreen"] = dm == "fullscreen"
            STATE.save_config()

        rt = STATE.get_runtime()
        runtime_exe = _resolve_path(rt["exe_path"])
        game_exe = _resolve_path(STATE.config["game"]["exe"])
        if not game_exe.is_file():
            return {"ok": False, "error": f"Miami Simulator executable not found at '{game_exe}'. Configure your path in Settings -> Living Folders."}

        _resolve_path(rt["cache_dir"]).mkdir(parents=True, exist_ok=True)
        _resolve_path(STATE.config["game"]["data_dir"]).mkdir(parents=True, exist_ok=True)
        overlay_files = stage_overlay_mods()
        if overlay_files:
            STATE.append_log(f"[launcher] Staged {len(overlay_files)} living overlay file(s).")

        save_slot = STATE.config.get("save_slot", "").strip()
        if save_slot:
            try:
                STATE.append_log(f"[launcher] {restore_save_slot(save_slot)}")
            except Exception as exc:
                STATE.append_log(f"[launcher] Checkpoint warning: {exc}")

        eff_env, active_mods = STATE.resolve_effective_env()
        exit_sentinel = LOGS_DIR / f"exit_{int(time.time())}.flag"
        exit_sentinel.unlink(missing_ok=True)
        STATE.exit_file = exit_sentinel
        eff_env["VD_EXIT_FILE"] = str(exit_sentinel)

        proc_env = os.environ.copy()
        proc_env.update(eff_env)

        if runtime_exe.is_file():
            cmd = [str(runtime_exe), "run", "--console", eff_env.get("VD_CONSOLE_PROFILE", "profile-s"), "--execute", str(game_exe)]
            launched_name = runtime_exe.name
        else:
            cmd = [str(game_exe)]
            launched_name = game_exe.name

        target_w, target_h = _parse_window_wh(STATE.config.get("window_size", "800x450"))
        dmode = str(STATE.config.get("display_mode", "windowed"))
        fullscreen = bool(STATE.config.get("fullscreen", False)) or dmode == "fullscreen"
        borderless = dmode in ("borderless", "fullscreen")
        dev_dock = opts.get("dev_dock") if isinstance(opts.get("dev_dock"), dict) else None

        STATE.telemetry = {"fps": 0.0, "ms": 0.0, "draws": 0, "peak_fps": 0.0, "frames": 0, "uptime_s": 0, "window_rect": None}
        STATE.started_at = time.time()
        STATE.status = "RUNNING"
        STATE.job_kind = "game"
        STATE.append_log(f"[launcher] Starting {launched_name} ({rt['name']}) | Active modules: {len(active_mods)}")

        log_file = LOGS_DIR / f"session_{time.strftime('%Y%m%d_%H%M%S')}.log"
        STATE.game_proc = subprocess.Popen(
            cmd,
            cwd=str(_resolve_path(STATE.config["game"]["game_dir"])),
            env=proc_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            errors="replace",
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        )
        STATE.game_pid = STATE.game_proc.pid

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
        if not proc or not proc.stdout:
            return
        with log_file.open("w", encoding="utf-8", errors="replace") as lf:
            for line in proc.stdout:
                lf.write(line); lf.flush(); STATE.append_log(line)
        rc = proc.wait()
        with STATE.lock:
            STATE.status = "READY"; STATE.job_kind = ""; STATE.started_at = None; STATE.game_pid = None; STATE.game_hwnd = None; STATE.telemetry["window_rect"] = None
            if STATE.exit_file:
                STATE.exit_file.unlink(missing_ok=True); STATE.exit_file = None
        STATE.append_log(f"[launcher] Session exited with code {rc}.")
        STATE.broadcast("status", {"status": "READY", "exit_code": rc})

    threading.Thread(target=_watch_window, daemon=True).start()
    threading.Thread(target=_pump, daemon=True).start()
    STATE.broadcast("status", {"status": "RUNNING", "job_kind": "game"})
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
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        proc.kill()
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


def scan_workshop_repos() -> dict[str, Any]:
    headers = {"User-Agent": "ViceDeck/2.0"}
    tracker_summary: dict[str, Any] = {}
    tracker_url = str(STATE.config.get("tracker_url", "")).strip()
    if tracker_url.startswith("https://"):
        try:
            req = urllib.request.Request(tracker_url, headers=headers)
            with urllib.request.urlopen(req, timeout=6) as resp:
                pw = json.loads(resp.read().decode("utf-8"))
            top = []
            for eff in pw.get("efforts", [])[:8]:
                top.append({"name": eff.get("name"), "repo": eff.get("repo", ""), "score": _num(eff.get("score")), "fps": int(_num(eff.get("fps")))})
            tracker_summary = {"summary": f"{len(pw.get('efforts', []))} tracked efforts", "top": top}
        except Exception as exc:
            tracker_summary = {"error": str(exc)[:80]}

    prev_map = {r["repo"]: r for r in STATE.workshop_cache}
    results: list[dict[str, Any]] = []
    rate_limited = False
    for entry in STATE.config.get("tracked_repos", []):
        repo = entry["repo"]
        prev = prev_map.get(repo, {})
        row = {
            "repo": repo,
            "tag": entry.get("tag", ""),
            "vendor": entry.get("vendor", "cross"),
            "license": entry.get("license", "GPL-3.0-or-later"),
            "combinable": bool(entry.get("combinable", True)),
            "stars": prev.get("stars", 0),
            "pushed_at": prev.get("pushed_at", ""),
            "latest_commit": prev.get("latest_commit", "Ready to fetch commits"),
            "latest_sha": prev.get("latest_sha", ""),
            "status": "ok",
        }
        if "GPL-2.0" in row["license"] or row["vendor"] == "standalone":
            row["combinable"] = False
        if not rate_limited and "/" in repo:
            try:
                req = urllib.request.Request(f"https://api.github.com/repos/{repo}", headers=headers)
                with urllib.request.urlopen(req, timeout=4) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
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


def fetch_source_commits(repo_slug: str, count: int = 8) -> dict[str, Any]:
    entry = next((r for r in STATE.config["tracked_repos"] if r["repo"] == repo_slug), None)
    if not entry:
        return {"ok": False, "error": f"Unknown repository: {repo_slug}"}
    if not entry.get("combinable") or "GPL-2.0" in entry.get("license", ""):
        return {"ok": False, "error": "BLOCKED BY LICENSE FIREWALL: GPL-2.0-only / standalone repos cannot be cherry-picked into GPL-3.0 branches."}
    headers = {"User-Agent": "ViceDeck/2.0"}
    req = urllib.request.Request(f"https://api.github.com/repos/{repo_slug}/commits?per_page={count}", headers=headers)
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    commits = [{
        "sha": c["sha"][:10],
        "full_sha": c["sha"],
        "date": c["commit"]["committer"]["date"][:19].replace("T", " "),
        "author": c["commit"]["author"]["name"],
        "message": c["commit"]["message"].splitlines()[0][:100],
    } for c in data]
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
    return {"ok": True, "items": items[:8], "socials": socials, "updated": time.strftime("%H:%M:%S")}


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
    {"tool": "install_runtime", "description": "Clone or pull an upstream runtime fork into ./workspace/runtimes.", "args_schema": {"runtime_id": "string"}},
    {"tool": "aggregate_forks", "description": "Audit and queue/combine multiple GPL-3.0 forks onto a runtime target.", "args_schema": {"target_runtime_id": "string", "repos": ["owner/repo"], "mode": "approval_queue|combine_branch"}},
    {"tool": "submit_approval", "description": "Submit a fork commit to the GPL-2.0 Firewall & Commit Approvals Queue.", "args_schema": {"runtime_id": "string", "source_repo": "string", "sha": "string", "subject": "string"}},
    {"tool": "approve_commit", "description": "Approve a pending commit approval request by ID.", "args_schema": {"id": "string"}},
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
    STATE.append_log(f"[mods] Installed '{mod_title}' ({len(installed_files)} file(s)) to {dest_dir}")
    return {"ok": True, "mod": new_mod, "files": installed_files, "state": STATE.snapshot()}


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
            else:
                results.append({"tool": tool, "ok": False, "detail": f"Unsupported tool '{tool}'."})
        except Exception as exc:
            results.append({"tool": tool, "ok": False, "detail": str(exc)})
    STATE.append_log(f"[agent] Executed {len(results)} approved action(s).")
    return {"ok": True, "results": results, "state": STATE.snapshot()}


def _resolve_dev_repo(repo_key: str) -> tuple[Path, str]:
    if repo_key == "runtime":
        rt = STATE.get_runtime()
        if "GPL-2.0" in rt.get("license", "") or rt.get("standalone_only"):
            raise ValueError("Refused: Active runtime is GPL-2.0-only isolated.")
        return _resolve_path(rt["repo_path"]), rt["name"]
    return ROOT, "ViceDeck"


def _run_git(repo_dir: Path, args: list[str], timeout: int = 12) -> tuple[int, str]:
    proc = subprocess.run(["git", "-C", str(repo_dir), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout, creationflags=_no_win_flag())
    return proc.returncode, proc.stdout.strip()


def dev_git_details(repo_key: str) -> dict[str, Any]:
    repo_dir, label = _resolve_dev_repo(repo_key)
    if not (repo_dir / ".git").exists():
        return {"ok": False, "error": f"Not a git repository yet: {repo_dir}"}
    _, branch = _run_git(repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
    _, status_out = _run_git(repo_dir, ["status", "--short"])
    _, log_out = _run_git(repo_dir, ["log", "-n", "8", "--oneline"])
    _, rem_out = _run_git(repo_dir, ["remote", "-v"])
    remotes = sorted({line.split()[0] for line in rem_out.splitlines() if line.strip()}) or ["origin"]
    return {
        "ok": True, "repo_key": repo_key, "label": label, "path": str(repo_dir),
        "branch": branch, "status_lines": status_out.splitlines()[:40],
        "dirty_count": len([l for l in status_out.splitlines() if l.strip()]),
        "commits": log_out.splitlines(), "remotes": remotes,
    }


def dev_git_branch(repo_key: str, branch: str) -> dict[str, Any]:
    b = branch.strip()
    if not SAFE_GIT_NAME_RE.match(b):
        return {"ok": False, "error": "Invalid branch name."}
    repo_dir, _ = _resolve_dev_repo(repo_key)
    rc, out = _run_git(repo_dir, ["checkout", "-B", b])
    if rc != 0:
        return {"ok": False, "error": out}
    return {"ok": True, "message": f"Active branch is now '{b}'.", "details": dev_git_details(repo_key)}


def dev_git_commit(repo_key: str, message: str) -> dict[str, Any]:
    msg = message.strip()
    if not msg:
        return {"ok": False, "error": "Commit message cannot be empty."}
    repo_dir, _ = _resolve_dev_repo(repo_key)
    rc1, out1 = _run_git(repo_dir, ["add", "-A"])
    if rc1 != 0:
        return {"ok": False, "error": out1}
    rc2, out2 = _run_git(repo_dir, ["commit", "-m", msg])
    if rc2 != 0:
        return {"ok": False, "error": out2}
    return {"ok": True, "message": out2.splitlines()[0] if out2 else "Committed cleanly.", "details": dev_git_details(repo_key)}


def dev_git_push(repo_key: str, remote: str, branch: str) -> dict[str, Any]:
    rem = (remote or "origin").strip()
    if not SAFE_GIT_NAME_RE.match(rem):
        return {"ok": False, "error": "Invalid remote name."}
    repo_dir, _ = _resolve_dev_repo(repo_key)
    cur_branch = (branch or "").strip()
    if not cur_branch:
        _, cur_branch = _run_git(repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
    if not SAFE_GIT_NAME_RE.match(cur_branch):
        return {"ok": False, "error": "Invalid branch name."}
    rc, out = _run_git(repo_dir, ["push", "-u", rem, cur_branch], timeout=25)
    if rc != 0:
        return {"ok": False, "error": out}
    return {"ok": True, "message": f"Pushed {cur_branch} to {rem}.", "details": dev_git_details(repo_key)}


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
        while True:
            now = time.time()
            if now - last_announce >= 10.0:
                last_announce = now
                try:
                    pkt = json.dumps({
                        "type": "vicedeck_peer",
                        "peer_id": self.store.get("peer_id"),
                        "handle": self.store.get("handle"),
                        "port": STATE.port,
                    }).encode("utf-8")
                    sock.sendto(pkt, ("255.255.255.255", 18429))
                except Exception:
                    pass
            try:
                raw, addr = sock.recvfrom(2048)
                info = json.loads(raw.decode("utf-8", errors="replace"))
                if info.get("type") == "vicedeck_peer" and info.get("peer_id") != self.store.get("peer_id"):
                    pid = str(info["peer_id"])
                    self.discovered_peers[pid] = {
                        "id": pid, "name": str(info.get("handle") or pid),
                        "url": f"http://{addr[0]}:{int(info.get('port', 18420))}",
                        "online": True, "latency_ms": 1, "discovered": True, "seen_at": now,
                    }
            except socket.timeout:
                pass
            except Exception:
                time.sleep(1.0)

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            now = time.time()
            live = [p for p in self.discovered_peers.values() if now - p.get("seen_at", 0) < 45]
            by_url = {p["url"]: p for p in self.store.get("peers", [])}
            for lp in live:
                by_url.setdefault(lp["url"], lp)
            return {
                "ok": True,
                "peer_id": self.store.get("peer_id"),
                "handle": self.store.get("handle"),
                "local_addr": f"http://{_get_local_ip()}:{STATE.port}",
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
        clean = url.strip().rstrip("/")
        if not clean.startswith(("http://", "https://")):
            return {"ok": False, "error": "Peer URL must start with http:// or https://"}
        online, lat, t0 = False, None, time.time()
        try:
            req = urllib.request.Request(f"{clean}/api/health", headers={"User-Agent": "ViceDeck-P2P"})
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                if resp.status == 200:
                    online, lat = True, round((time.time() - t0) * 1000)
        except Exception:
            pass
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
        data = json.dumps(msg).encode("utf-8")

        def send_all() -> None:
            for u in urls:
                try:
                    urllib.request.urlopen(urllib.request.Request(f"{u}/api/chat/p2p-receive", data=data, headers={"Content-Type": "application/json"}, method="POST"), timeout=2.5).close()
                except Exception:
                    pass

        threading.Thread(target=send_all, daemon=True).start()

    def receive_message(self, msg: dict[str, Any], relay: bool = False) -> tuple[bool, dict[str, Any]]:
        mid = str(msg.get("id") or uuid.uuid4().hex[:12])
        rid = str(msg.get("room_id") or "general-lobby")
        with self.lock:
            if mid in self._seen_ids:
                return False, msg
            self._seen_ids.add(mid)
            msg["id"] = mid; msg["room_id"] = rid
            if not any(r["id"] == rid for r in self.store["rooms"]):
                self.store["rooms"].append({"id": rid, "name": rid, "topic": "P2P channel", "server_url": ""})
            arr = self.store.setdefault("messages_by_room", {}).setdefault(rid, [])
            arr.append(msg)
            if len(arr) > 150:
                self.store["messages_by_room"][rid] = arr[-150:]
            self._save()
        STATE.broadcast("chat_msg", msg)
        if relay:
            self._relay_message(msg)
        return True, msg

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
        if path == "/api/rsi-runs":
            return self._send_json(200, {"ok": True, "runs": get_rsi_runs(12)})
        if path == "/api/workspace/folders":
            return self._send_json(200, {"ok": True, "folders": list_workspace_folders(STATE.config)})
        if path == "/api/approvals":
            return self._send_json(200, {"ok": True, "approvals": load_approvals()})
        if path == "/api/ai/config":
            cfg = _load_local_ai_cfg()
            return self._send_json(200, {"ok": True, "endpoint": cfg["endpoint"], "model": cfg["model"], "has_key": bool(cfg["api_key"])})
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
            repo_key = (parse_qs(parsed.query).get("repo") or ["launcher"])[0]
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
            comb = bool(body.get("combinable", True)) and ("GPL-2.0" not in lic) and vendor != "standalone"
            entry = {"repo": repo, "tag": str(body.get("tag", "Community Fork")).strip(), "vendor": vendor, "license": lic, "combinable": comb}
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
            saved = _save_local_ai_cfg(str(body.get("endpoint", "")), str(body.get("model", "")), api_key)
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
            accepted, msg = CHAT_HUB.receive_message(body, relay=False)
            return self._send_json(200, {"ok": True, "accepted": accepted, "id": msg.get("id")})

        if path == "/api/dev/git-branch":
            return self._send_json(200, dev_git_branch(str(body.get("repo", "launcher")), str(body.get("branch", ""))))
        if path == "/api/dev/git-commit":
            return self._send_json(200, dev_git_commit(str(body.get("repo", "launcher")), str(body.get("message", ""))))
        if path == "/api/dev/git-push":
            return self._send_json(200, dev_git_push(str(body.get("repo", "launcher")), str(body.get("remote", "origin")), str(body.get("branch", ""))))

        if path == "/api/settings":
            with STATE.lock:
                for key in ("active_game", "active_runtime", "active_preset", "console", "window_size", "display_mode", "fullscreen", "smooth_motion", "auto_enter_game", "save_slot", "selected_mod_id", "master_mods_enabled", "play_mode"):
                    if key in body:
                        STATE.config[key] = body[key]
                if "custom_env" in body and isinstance(body["custom_env"], dict):
                    STATE.config["custom_env"] = {str(k): str(v) for k, v in body["custom_env"].items()}
                STATE.save_config()
            return self._send_json(200, {"ok": True, "state": STATE.snapshot()})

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
            return self._send_json(200, {"ok": True, "state": STATE.snapshot()})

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
    args = parser.parse_args()
    global DEV_MODE
    if args.dev:
        DEV_MODE = True
    STATE.port = args.port
    TRAY.start()
    threading.Thread(target=STATE._ui_watch_loop, daemon=True).start()
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    mode_tag = " [DEV HOT-RELOAD]" if DEV_MODE else ""
    print(f"ViceDeck{mode_tag} listening on http://127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
