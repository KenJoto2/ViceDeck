import argparse
import atexit
import base64
import binascii
import ctypes
import hashlib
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
import secrets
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
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import agents_vault  # noqa: E402
import community_repos as community  # noqa: E402
import megafork_recipe  # noqa: E402
import newsfeed  # noqa: E402
import playability  # noqa: E402
import runtime_fetch  # noqa: E402
import local_sources  # noqa: E402
import shader_prebuild  # noqa: E402
import benchmark  # noqa: E402
import runtime_caps  # noqa: E402
import runtime_adapters  # noqa: E402
import input_controls  # noqa: E402
import gpu_features  # noqa: E402
import user_data  # noqa: E402
import session_flow  # noqa: E402
import runtime_versions  # noqa: E402
import runtime_bench  # noqa: E402
import port_tracker  # noqa: E402
import updater  # noqa: E402
import p2p_mesh  # noqa: E402
import setup_guide  # noqa: E402
import mcp_bridge  # noqa: E402
import launch_watch  # noqa: E402

ROOT = APP_DIR.parent
CONFIG_PATH = ROOT / "config.json"
CONFIG_EXAMPLE_PATH = APP_DIR / "config.example.json"
# User-owned items (local sources, custom runtimes/presets, added repos) mirrored outside config.json;
# workspace/ is gitignored and protected from updates and rollbacks (see app/user_data.py).
USER_SOURCES_PATH = ROOT / "workspace" / "user" / "user_sources.json"
# One default window size for server, UI and wizard (config.example.json "window_size").
DEFAULT_WINDOW_SIZE = "1280x720"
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
    ".webp": "image/webp",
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


# Runtime fields that ship corrected in config.example.json. Existing installs keep their config.json,
# so without this their runtimes never received fixes (e.g. VIctory runtimes kept getting --windowed,
# which their CLI rejects -> "runtime error" on Play). A field is updated only when it is missing or
# still holds a value an older ViceDeck shipped, so deliberate user edits are kept.
_MANAGED_RUNTIME_FIELDS = ("display_flags", "prebuilt", "build_note", "retired", "family", "launch_template", "exe_candidates", "env_prefix", "license")
_LEGACY_RUNTIME_DEFAULTS: dict[str, dict[str, list[Any]]] = json.loads('{"project_mandy":{"exe_candidates":[["mandy.exe","leonida.exe","build/Release/mandy.exe","build/mandy.exe"]],"env_prefix":["MANDY_"],"license":["GPL-3.0"]},"xbox2windows_main":{"env_prefix":["VD_"],"license":["GPL-3.0-or-later"]},"cross_release":{"launch_template":[["{runtime_exe}","run","--console","{console_profile}","--execute","{game_exe}"]]},"isolated_gpl2":{"launch_template":[["{runtime_exe}","{game_exe}"]],"license":["GPL-2.0-only"],"family":["isolated"]}}')


def _migrate_runtime_defaults(cfg: dict[str, Any], example: dict[str, Any]) -> bool:
    ex_rts = {str(r.get("id")): r for r in example.get("runtimes") or [] if isinstance(r, dict) and r.get("id")}
    changed = False
    for rt in cfg.get("runtimes") or []:
        if not isinstance(rt, dict):
            continue
        ex = ex_rts.get(str(rt.get("id")))
        if not ex:
            continue
        legacy = _LEGACY_RUNTIME_DEFAULTS.get(str(rt.get("id")), {})
        for key in _MANAGED_RUNTIME_FIELDS:
            if key not in ex:
                continue
            if key not in rt or rt.get(key) in legacy.get(key, []):
                if rt.get(key) != ex[key]:
                    rt[key] = json.loads(json.dumps(ex[key]))
                    changed = True
    return changed


# Items shipped after the first public release: added once to existing config.json files, and
# remembered in "_shipped_seen" so one the user removes is not added back.
_NEW_SHIPPED_ITEMS: dict[str, list[str]] = {
    "runtimes": ["klbf_lab_amd", "nvidia_rtx_prebuilt"],
    "presets": ["klbf_amd_fsr_framegen", "klbf_amd_safe"],
    "tracked_repos": ["PastiiJay/klbf-lab"],
}


def _migrate_new_shipped_items(cfg: dict[str, Any], example: dict[str, Any]) -> bool:
    seen = cfg.get("_shipped_seen") if isinstance(cfg.get("_shipped_seen"), dict) else {}
    changed = False
    for section, ids in _NEW_SHIPPED_ITEMS.items():
        done = set(seen.get(section) or [])
        for item_id in ids:
            if item_id in done:
                continue
            ex_sec, cur = example.get(section), cfg.get(section)
            if section == "presets" and isinstance(ex_sec, dict) and isinstance(cur, dict):
                if item_id in ex_sec and item_id not in cur:
                    cur[item_id] = json.loads(json.dumps(ex_sec[item_id]))
            elif isinstance(ex_sec, list) and isinstance(cur, list):
                key = "repo" if section == "tracked_repos" else "id"
                ex_item = next((x for x in ex_sec if isinstance(x, dict) and str(x.get(key)) == item_id), None)
                if ex_item and not any(isinstance(x, dict) and str(x.get(key, "")).lower() == item_id.lower() for x in cur):
                    cur.append(json.loads(json.dumps(ex_item)))
            else:
                continue
            done.add(item_id)
            changed = True
        seen[section] = sorted(done)
    if changed:
        cfg["_shipped_seen"] = seen
    return changed


LEGACY_DEFAULTS_PATH = Path(__file__).resolve().parent / "legacy_defaults.json"


def _migrate_shipped_content(cfg: dict[str, Any], example: dict[str, Any]) -> bool:
    try:
        legacy = json.loads(LEGACY_DEFAULTS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return False
    return user_data.migrate_shipped_content(cfg, example, legacy)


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


_RUNTIME_EXE_REJECT_TOKENS = ("setup", "install", "unins", "redist", "vc_", "dotnet", "directx", "build-script", "rustc")


def _is_rejected_runtime_exe(name: str) -> bool:
    low = name.lower()
    return any(tok in low for tok in _RUNTIME_EXE_REJECT_TOKENS)


def _find_runtime_exe(rt: dict[str, Any]) -> Path:
    """Locate the runtime binary. Never guesses arbitrary .exe files (installers etc.).

    Returns the explicit ``exe_path`` (possibly missing) when nothing trustworthy is found,
    so callers can report "runtime not built/downloaded" instead of launching blindly.
    """
    explicit = _resolve_path(rt.get("exe_path", ""))
    if rt.get("exe_path") and explicit.is_file():
        return explicit

    preferred = ("victory.exe", "leonida.exe", "kelvaroq.exe", "minivi.exe", "xbox2windows.exe", "xcl.exe", "runtime-host.exe", "standalone-host.exe")
    rt_id = re.sub(r"[^A-Za-z0-9._-]+", "_", str(rt.get("id") or "")).strip("._")
    repo_dir = _resolve_path(rt.get("repo_path", ""))
    ws_raw = STATE.config.get("workspace_dir", "./workspace") if "STATE" in globals() else "./workspace"
    ws_dir = _resolve_path(str(ws_raw or "./workspace"))

    raw_cands = rt.get("exe_candidates") if isinstance(rt.get("exe_candidates"), list) else []
    cand_rel = [str(c).replace("\\", "/").strip() for c in raw_cands if str(c or "").strip()]
    cand_names = {Path(c).name.lower() for c in cand_rel}
    if rt.get("exe_path"):
        cand_names.add(explicit.name.lower())
    stems: set[str] = set()
    for raw in (rt.get("id"), str(rt.get("upstream") or rt.get("repo") or "").split("/")[-1], Path(str(rt.get("repo_path") or "")).name):
        st = str(raw or "").strip().lower()
        if st:
            stems.add(st)
            stems.add(st.replace("_", "-"))
            stems.add(st.replace("-", "_"))
    accepted_names = {n.lower() for n in preferred} | cand_names

    def _acceptable(cand: Path) -> bool:
        low = cand.name.lower()
        if _is_rejected_runtime_exe(low):
            return False
        return low in accepted_names or cand.stem.lower() in stems

    rb_candidates: list[Path] = []
    if rt_id:
        rb_candidates.append(ws_dir / "runtimes" / rt_id / "release-bin")
    if rt.get("repo_path"):
        rb_candidates.append(repo_dir / "release-bin")

    # Explicit exe_candidates (relative to repo dir and release-bin dirs) win first.
    for base in [repo_dir, *rb_candidates] if rt.get("repo_path") else rb_candidates:
        for rel in cand_rel:
            cand = (base / rel).resolve()
            if cand.is_file() and not _is_rejected_runtime_exe(cand.name):
                return cand

    seen_rb: set[Path] = set()
    for rb_dir in rb_candidates:
        rb_res = rb_dir.resolve()
        if rb_res in seen_rb or not rb_res.is_dir():
            continue
        seen_rb.add(rb_res)
        exes = [cand for cand in rb_res.rglob("*.exe") if cand.is_file() and _acceptable(cand)]
        exes.sort(key=lambda p: (len(p.parts), p.name.lower()))
        for name in [*preferred, *sorted(cand_names)]:
            for cand in exes:
                if cand.name.lower() == name:
                    return cand
        if exes:
            return exes[0]

    if rt.get("repo_path"):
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
            for name in [*preferred, *sorted(cand_names)]:
                cand = d / name
                if cand.is_file():
                    return cand
            for cand in sorted(d.glob("*.exe")):
                if _acceptable(cand):
                    return cand
    return explicit


def _find_own_launcher(rt: dict[str, Any], adapter: dict[str, Any] | None, runtime_exe: Path) -> Path | None:
    """The runtime's own launcher exe (KLBF Lab.exe), searched next to its engine exe and in its download folders."""
    if not runtime_adapters.own_launcher(adapter):
        return None
    dirs: list[Path] = []
    if runtime_exe.is_file():
        dirs += [runtime_exe.parent, runtime_exe.parent.parent]
    try:
        dirs.append(_runtime_root(rt))
    except Exception:
        pass
    if rt.get("repo_path"):
        dirs.append(_resolve_path(rt["repo_path"]))
    return runtime_adapters.find_own_launcher(adapter, dirs)


# ViceDeck setting -> runtime env name. runtime_caps.json says which names each runtime really reads.
VD_TO_UPSTREAM: dict[str, str] = {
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
    "VD_TITLE_STATS": "VICTORY_TITLE_STATS",
    "VD_CRASH_DUMP_DIR": "VICTORY_CRASH_DUMP_DIR",
    "VD_OVERLAY_DIR": "VICTORY_OVERLAY_DIR",
    "VD_DISPLAY_MODE": "VICTORY_DISPLAY_MODE",
    "VD_PROCESS_PRIORITY": "VICTORY_PROCESS_PRIORITY",
    "VD_SMOOTH_MOTION": "VICTORY_SMOOTH_MOTION",
    "VD_AUTO_ENTER_GAME": "VICTORY_AUTO_ENTER_GAME",
    "VD_LOW_LATENCY": "VICTORY_LOW_LATENCY",
    "VD_COMPOSE": "VICTORY_COMPOSE",
}


def _is_series_s(console_profile: str) -> bool:
    return str(console_profile or "").strip().lower() in ("profile-s", "series-s", "s")
# Extra names set alongside a ViceDeck setting, because current runtimes read these instead
# (launcher study, 28 Nov 2026). Values are converted where the unit differs.
DERIVED_SETTINGS: dict[str, str] = {
    "VD_TEXTURE_STREAMING_MB": "TEXTURE_BUDGET_MB",
    "VD_FPS_CAP": "FRAME_INTERVAL_MS",
    "VD_SKIP_WC_READBACK": "WC_NO_BACK",
    "VD_TITLE_STATS": "TITLE_FPS",
}


def _derived_value(src_key: str, val: str) -> str:
    if src_key == "VD_FPS_CAP":
        try:
            fps = float(val)
        except ValueError:
            return ""
        return str(max(1, round(1000.0 / fps))) if fps > 0 else ""
    return str(val)


def _build_runtime_proc_env(eff_env: dict[str, str], env_prefix: str = "VICTORY_") -> dict[str, str]:
    proc_env = os.environ.copy()
    proc_env.update(eff_env)
    vd_to_upstream = VD_TO_UPSTREAM
    prefix = str(env_prefix or "VICTORY_")
    for src_k, dst_k in vd_to_upstream.items():
        if src_k not in eff_env:
            continue
        val = eff_env[src_k]
        proc_env[dst_k] = val
        if prefix != "VICTORY_" and dst_k.startswith("VICTORY_"):
            suffix = dst_k[len("VICTORY_"):]
            proc_env[f"{prefix}{suffix}"] = val
    # Generic forwarding: every other VD_<X> key also reaches the runtime as <prefix><X>,
    # so preset/mod/custom keys (VD_D3D12_DRED, VD_MP_*, VD_ASI_DIR, ...) are never dropped.
    if prefix != "VD_":
        for src_k, val in eff_env.items():
            if not src_k.startswith("VD_") or src_k in vd_to_upstream or len(src_k) <= 3:
                continue
            twin = f"{prefix}{src_k[3:]}"
            if twin not in eff_env:
                proc_env[twin] = str(val)

    for src_k, name in DERIVED_SETTINGS.items():
        if src_k not in eff_env:
            continue
        dval = _derived_value(src_k, str(eff_env[src_k]))
        if not dval:
            continue
        for pre in dict.fromkeys(("VICTORY_", prefix)):
            if pre != "VD_" and f"{pre}{name}" not in eff_env and f"VD_{name}" not in eff_env:
                proc_env[f"{pre}{name}"] = dval

    cache_dir = str(eff_env.get("VD_CACHE_DIR") or "").strip()
    if cache_dir:
        proc_env["DXVK_STATE_CACHE_PATH"] = cache_dir
        proc_env["__GL_SHADER_DISK_CACHE_PATH"] = cache_dir
        proc_env["XCL_CACHE_DIR"] = cache_dir
    return proc_env


class UnknownRuntimeError(ValueError):
    """Raised when a caller names a runtime id that is not configured."""


def _unknown_runtime_in_body(body: Any) -> str:
    """Route-level guard: return an error string when a request names an unknown runtime id."""
    if not isinstance(body, dict) or "STATE" not in globals():
        return ""
    for key in ("runtime_id", "target_runtime_id"):
        val = body.get(key)
        if val in (None, ""):
            continue
        if not isinstance(val, str) or not STATE.has_runtime(val):
            return f"Unknown runtime '{val}'."
    return ""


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


MESH_SIG_MAX_SKEW_S = 300


def _is_redacted_placeholder(value: str) -> bool:
    v = str(value or "").strip()
    return v.upper() in ("[REDACTED]", "REDACTED", "<REDACTED>", "[SET]", "__SET__") or (len(v) >= 3 and set(v) <= {"*", "\u2022"})


def _mesh_signature_headers(secret: str, raw_body: bytes, ts: int | None = None) -> dict[str, str]:
    """HMAC-SHA256(secret, ts + "." + raw_body) — the secret itself never leaves this machine."""
    ts_str = str(int(time.time()) if ts is None else int(ts))
    mac = hmac.new(secret.encode("utf-8"), ts_str.encode("ascii") + b"." + (raw_body or b""), hashlib.sha256)
    return {"X-ViceDeck-Ts": ts_str, "X-ViceDeck-Sig": mac.hexdigest()}


def verify_mesh_signature(headers: Any, raw_body: bytes) -> tuple[bool, str]:
    """Verify a signed P2P request. Unsigned requests pass only when no mesh secret is configured."""
    secret = STATE.get_mesh_secret()
    if not secret:
        return True, ""
    ts_raw = str(headers.get("X-ViceDeck-Ts") or "").strip()
    sig = str(headers.get("X-ViceDeck-Sig") or "").strip().lower()
    if not ts_raw or not sig:
        return False, "Missing mesh signature"
    try:
        ts = int(ts_raw)
    except ValueError:
        return False, "Invalid mesh timestamp"
    if abs(time.time() - ts) > MESH_SIG_MAX_SKEW_S:
        return False, "Mesh signature expired (check clocks)"
    expected = _mesh_signature_headers(secret, raw_body, ts)["X-ViceDeck-Sig"]
    if not hmac.compare_digest(expected, sig):
        return False, "Invalid mesh signature"
    return True, ""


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
        cfg_read, note = user_data.read_config_safely(CONFIG_PATH)
        self.config_recovery = note if note and note != "missing" else ""
        if cfg_read is None and CONFIG_EXAMPLE_PATH.is_file():
            cfg_read = json.loads(CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8-sig"))
            copied = True
        cfg = cfg_read if isinstance(cfg_read, dict) else {}
        restored: list[str] = []
        if copied or self.config_recovery:
            # config.json was missing or broken: bring back the user's own sources from the registry.
            restored = user_data.rehydrate(cfg, user_data.load_registry(USER_SOURCES_PATH))
        if self.config_recovery or restored:
            self.config_recovery = " ".join(x for x in (self.config_recovery, f"Restored {len(restored)} of your own item(s) (local sources, custom runtimes/presets, added repos)." if restored else "") if x)
            print(f"[config] {self.config_recovery}", flush=True)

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
            if _migrate_runtime_defaults(cfg, example):
                changed = True
            if _migrate_new_shipped_items(cfg, example):
                changed = True
            if _migrate_shipped_content(cfg, example):
                changed = True
            if "close_launcher_on_play" not in cfg and "close_launcher_on_play" in example:
                cfg["close_launcher_on_play"] = bool(example["close_launcher_on_play"])
                changed = True

        # An install that already points at a real game exe has finished setup: don't reopen the
        # first-run wizard on every launch just because the final "Done" click was never saved.
        if cfg.get("setup_completed") is False:
            g_exe = str((cfg.get("game") or {}).get("exe") or "").strip().strip('"')
            if g_exe:
                exe_p = Path(g_exe)
                if not exe_p.is_absolute():
                    exe_p = ROOT / exe_p
                if exe_p.is_file():
                    cfg["setup_completed"] = True
                    changed = True

        if normalize_games(cfg):
            changed = True
        if defeature_mandy(cfg):
            changed = True
        if retire_gone_repos(cfg):
            changed = True

        # Migrate a legacy plaintext mesh secret out of config.json into .vicedeck.local.json.
        mp_sec = cfg.get("multiplayer")
        if isinstance(mp_sec, dict) and str(mp_sec.get("mesh_secret") or "").strip():
            try:
                existing_secrets = agents_vault._load_secrets_dict(LOCAL_SECRETS_PATH)
                if not str(existing_secrets.get("mesh_secret") or "").strip():
                    agents_vault._save_secrets_dict(LOCAL_SECRETS_PATH, {"mesh_secret": str(mp_sec["mesh_secret"]).strip()[:256]})
                mp_sec["mesh_secret"] = ""
                changed = True
            except Exception:
                pass

        if changed or copied or restored or self.config_recovery:
            tmp = CONFIG_PATH.with_suffix(".json.tmp")
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2)
            tmp.replace(CONFIG_PATH)
        self._sync_user_registry(cfg, example)
        return cfg

    def _sync_user_registry(self, cfg: dict[str, Any], example: dict[str, Any] | None = None) -> None:
        try:
            if example is None:
                example = getattr(self, "_example_cache", None)
                if example is None:
                    example = json.loads(CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8-sig")) if CONFIG_EXAMPLE_PATH.is_file() else {}
            self._example_cache = example
            user_data.save_registry(USER_SOURCES_PATH, cfg, example)
        except Exception as e:  # never block a save on the safety net
            print(f"[config] could not update {USER_SOURCES_PATH.name}: {e}", flush=True)

    def save_config(self) -> None:
        with self.lock:
            user_data.backup_before_save(CONFIG_PATH)
            tmp = CONFIG_PATH.with_suffix(".json.tmp")
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=2)
            tmp.replace(CONFIG_PATH)
            self._sync_user_registry(self.config)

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
        """Mesh secret lives in .vicedeck.local.json (never config.json / never on the wire)."""
        try:
            data = agents_vault._load_secrets_dict(LOCAL_SECRETS_PATH)
        except Exception:
            return ""
        return str(data.get("mesh_secret") or "").strip()[:256]

    def set_mesh_secret(self, value: str) -> None:
        agents_vault._save_secrets_dict(LOCAL_SECRETS_PATH, {"mesh_secret": str(value or "").strip()[:256]})

    def mesh_sign_headers(self, raw_body: bytes) -> dict[str, str]:
        """Return X-ViceDeck-Ts/X-ViceDeck-Sig headers for raw_body (empty when no secret is configured)."""
        secret = self.get_mesh_secret()
        if not secret:
            return {}
        return _mesh_signature_headers(secret, raw_body)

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
        t0 = time.time()
        for endpoint in ("/api/chat/ping", "/api/health"):
            try:
                headers = {"User-Agent": "ViceDeck-P2P", **self.mesh_sign_headers(b"")}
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
        data = json.dumps(msg).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": "ViceDeck-P2P", **self.mesh_sign_headers(data)}
        try:
            req = urllib.request.Request(f"{clean}/api/chat/p2p-receive", data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                return 200 <= resp.status < 300
        except Exception:
            return False

    def ping_peer_detail(self, raw_url: str) -> dict[str, Any]:
        """Signed ping of a peer's P2P port with latency and a readable failure reason."""
        clean = self.normalize_peer_url(raw_url)
        if not clean:
            return {"ok": False, "url": "", "latency_ms": None, "error": "Peer URL must be a valid http:// or https:// address or LAN host."}
        t0 = time.time()
        try:
            req = urllib.request.Request(f"{clean}/api/chat/ping", headers={"User-Agent": "ViceDeck-P2P", **self.mesh_sign_headers(b"")})
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                info = json.loads(resp.read(4096).decode("utf-8", errors="replace") or "{}")
            lat = round((time.time() - t0) * 1000)
            res: dict[str, Any] = {"ok": True, "url": clean, "latency_ms": lat, "peer": str(info.get("peer") or "")[:32], "peer_id": str(info.get("peer_id") or "")[:32], "error": ""}
            if "secret_required" in info and bool(info.get("secret_required")) != bool(self.get_mesh_secret()):
                res["warning"] = ("Peer has no Mesh Passphrase but you do: your messages reach them, theirs will be rejected here."
                                  if self.get_mesh_secret() else "Peer requires a Mesh Passphrase but you have none set.")
            return res
        except urllib.error.HTTPError as he:
            try:
                err_body = json.loads(he.read(2048).decode("utf-8", errors="replace") or "{}").get("error", "")
            except Exception:
                err_body = ""
            return {"ok": False, "url": clean, "latency_ms": None, "code": he.code, "error": p2p_mesh.describe_peer_error(he.code, str(err_body))}
        except Exception as exc:
            reason = getattr(exc, "reason", exc)
            return {"ok": False, "url": clean, "latency_ms": None, "error": p2p_mesh.describe_peer_error(None, "", str(reason))}

    def send_peer_message_detail(self, raw_url: str, msg: dict[str, Any]) -> dict[str, Any]:
        """Like send_peer_message but reports why a delivery failed."""
        clean = self.normalize_peer_url(raw_url)
        if not clean:
            return {"ok": False, "url": raw_url, "error": "invalid peer URL"}
        data = json.dumps(msg).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": "ViceDeck-P2P", **self.mesh_sign_headers(data)}
        try:
            req = urllib.request.Request(f"{clean}/api/chat/p2p-receive", data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                return {"ok": 200 <= resp.status < 300, "url": clean, "error": ""}
        except urllib.error.HTTPError as he:
            try:
                err_body = json.loads(he.read(2048).decode("utf-8", errors="replace") or "{}").get("error", "")
            except Exception:
                err_body = ""
            return {"ok": False, "url": clean, "error": p2p_mesh.describe_peer_error(he.code, str(err_body))}
        except Exception as exc:
            return {"ok": False, "url": clean, "error": p2p_mesh.describe_peer_error(None, "", str(getattr(exc, "reason", exc)))}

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

    def download_runtime_release(self, runtime_id: str, info_only: bool = False) -> dict[str, Any]:
        """Download a runtime's prebuilt Windows release into workspace/runtimes/<id>/release-bin.

        Robust path (runtime_fetch): API with retries -> scan recent releases (incl. pre-releases)
        -> github.com release-page fallback when the API is rate limited or blocked; resumable-safe
        temp download with retries + SHA-256 check; extraction into a fresh staging folder that is
        swapped in only when it contains a runtime exe, so a bad download never breaks a working one.
        """
        rid = ""
        try:
            with self.lock:
                rid = (runtime_id or "").strip() or str(self.config.get("active_runtime") or "")
                rt = next((r for r in self.config.get("runtimes", []) if r.get("id") == rid), None)
                ws_dir = _resolve_path(str(self.config.get("workspace_dir") or "./workspace"))
            fail = lambda err, kind="error", hint="", **kw: {"ok": False, "runtime_id": rid, "asset": kw.pop("asset", None), "path": "", "kind": kind, "error": err, "hint": hint, **kw}  # noqa: E731
            if not rt:
                return fail(f"Unknown runtime '{rid}'.", "unknown_runtime")
            owner_repo = _normalize_github_slug(str(rt.get("upstream") or rt.get("repo") or ""))
            if not owner_repo:
                return fail("No valid GitHub owner/repo configured on this runtime.", "bad_repo")
            if rt.get("prebuilt") is False:
                return fail(
                    str(rt.get("build_note") or f"{rt.get('name', rid)} does not publish ready-made downloads; it has to be built on your PC."),
                    "no_release", "Pick another game engine in setup (step 2), or build this one from source there.",
                )

            opener = urllib.request.build_opener(_SafeRedirectHandler())
            headers = _github_headers()
            etag_cache = CACHE_DIR / "github_etag_cache.json"

            def _api_get(url: str) -> Any:
                safe = _safe_url(url, allowed_hosts=_GITHUB_ALLOWED_HOSTS)
                body, _meta = updater.github_get_json(safe, headers, etag_cache, timeout=15)
                return body

            try:
                rel = runtime_fetch.resolve_release(owner_repo, _api_get, opener, log=self.append_log)
            except runtime_fetch.FetchError as fe:
                self.append_log(f"[runtime] {owner_repo}: {fe.message} {fe.hint}".strip())
                if fe.kind in ("no_release", "no_windows_asset", "no_exe", "no_repo"):
                    # Plain wording; the UI then offers a same-family runtime that has a download.
                    return fail(f"{rt.get('name', rid)} has no ready-made download ({fe.message})", fe.kind,
                                "ViceDeck can switch you to a runtime that has one, or use Clone & build in the setup wizard.")
                return fail(fe.message, fe.kind, fe.hint)

            assets = rel["assets"]
            chosen = rel["asset"]
            tag_name = str(rel.get("tag_name") or "latest")
            asset_name = Path(str(chosen.get("name") or "release.bin")).name
            dl_url = _safe_url(str(chosen.get("browser_download_url") or ""), allowed_hosts=_GITHUB_ALLOWED_HOSTS, allow_githubusercontent=True)
            if info_only:
                # What PLAY asks the user to confirm before any download: name, version, size and source.
                return {"ok": True, "info_only": True, "runtime_id": rid, "name": str(rt.get("name") or rid), "tag": tag_name,
                        "asset": asset_name, "size_bytes": int(chosen.get("size") or 0), "source": f"github.com/{owner_repo}"}
            for note in rel.get("notes") or []:
                self.append_log(f"[runtime] {note}")

            safe_rid = re.sub(r"[^A-Za-z0-9._-]+", "_", rid).strip("._") or "runtime"
            runtimes_root = (ws_dir / "runtimes").resolve()
            rt_root = (runtimes_root / safe_rid).resolve()
            release_dir = (rt_root / "release-bin").resolve()
            if not release_dir.is_relative_to(runtimes_root):
                return fail("Invalid release destination path.", asset=asset_name)
            rt_root.mkdir(parents=True, exist_ok=True)

            # Integrity: GitHub's per-asset digest, else a "<name>.sha256" / SHA256SUMS sibling.
            expected_sha, digest_source = "", ""
            raw_digest = str(chosen.get("digest") or "")
            if raw_digest.startswith("sha256:"):
                expected_sha, digest_source = raw_digest[7:], "github-digest"
            else:
                sib = runtime_fetch.checksum_sibling(assets, asset_name)
                if sib:
                    try:
                        sib_url = _safe_url(str(sib["browser_download_url"]), allowed_hosts=_GITHUB_ALLOWED_HOSTS, allow_githubusercontent=True)
                        _, sib_text = runtime_fetch.with_retries(lambda: runtime_fetch.http_get_text(opener, sib_url, limit=256 * 1024), log=self.append_log)
                        for line in sib_text.splitlines():
                            m_sha = re.search(r"\b([0-9a-fA-F]{64})\b", line)
                            if m_sha and (asset_name.lower() in line.lower() or len(sib_text.split()) <= 2):
                                expected_sha, digest_source = m_sha.group(1).lower(), str(sib.get("name") or "sha256 file")
                                break
                    except Exception as sib_exc:
                        self.append_log(f"[runtime] Could not fetch checksum file for {asset_name}: {sib_exc}")

            max_bytes = 768 * 1024 * 1024
            tmp_download = rt_root / f".dl_{uuid.uuid4().hex[:8]}_{asset_name}"
            staging = rt_root / f".staging_{uuid.uuid4().hex[:8]}"
            actual_sha = ""
            verified = False
            extracted_files: list[str] = []
            self.append_log(f"[runtime] Downloading {asset_name} ({tag_name}) from {owner_repo} via {rel.get('source')}...")

            def _download_once() -> str:
                hasher = hashlib.sha256()
                total = 0
                req = urllib.request.Request(dl_url, headers={"User-Agent": runtime_fetch.USER_AGENT, "Accept": "application/octet-stream"})
                with opener.open(req, timeout=60) as resp, tmp_download.open("wb") as out_f:
                    expect_len = int(resp.headers.get("Content-Length") or 0) if resp.headers else 0
                    while True:
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > max_bytes:
                            raise ValueError("Release asset is larger than 768 MB; refusing to download.")
                        hasher.update(chunk)
                        out_f.write(chunk)
                if expect_len and total != expect_len:
                    raise ConnectionResetError(f"download cut off at {total} of {expect_len} bytes")
                if total == 0:
                    raise ConnectionResetError("empty download")
                return hasher.hexdigest()

            try:
                try:
                    actual_sha = runtime_fetch.with_retries(_download_once, attempts=4, log=self.append_log)
                except ValueError:
                    raise
                except Exception as dl_exc:
                    kind, sentence = runtime_fetch.describe_network_error(dl_exc)
                    return fail(f"Downloading {asset_name} failed: {sentence}", kind,
                                "Try again; if it keeps failing check VPN/proxy/antivirus, or download the file from the repo's Releases page and use Clone & build.",
                                asset=asset_name)
                if expected_sha:
                    if not hmac.compare_digest(actual_sha, expected_sha):
                        return fail(f"SHA-256 mismatch for {asset_name} (expected {expected_sha[:16]}…, got {actual_sha[:16]}…). Download discarded.",
                                    "checksum", "Try again later; the release may have been replaced mid-download.", asset=asset_name)
                    verified = True
                    self.append_log(f"[runtime] Verified {asset_name} SHA-256 via {digest_source}.")
                else:
                    self.append_log(f"[runtime] Note: {asset_name} has no published SHA-256; integrity not verified (sha256 {actual_sha}).")

                staging.mkdir(parents=True, exist_ok=True)
                low_name = asset_name.lower()
                unpacked_total = 0
                if low_name.endswith(".zip"):
                    try:
                        zf_ctx = zipfile.ZipFile(tmp_download, "r")
                    except zipfile.BadZipFile:
                        return fail(f"{asset_name} is not a valid ZIP (download corrupted or the file is not an archive).", "bad_archive",
                                    "Try again.", asset=asset_name)
                    with zf_ctx as zf:
                        for member in zf.infolist():
                            if member.is_dir() or ((member.external_attr >> 16) & 0o170000) == 0o120000:
                                continue
                            out_p = runtime_fetch.safe_member_path(staging, member.filename)
                            if out_p is None:
                                continue
                            unpacked_total += max(0, int(member.file_size))
                            if unpacked_total > 3 * max_bytes:
                                raise ValueError("Release archive expands beyond 2 GB; refusing to extract.")
                            out_p.parent.mkdir(parents=True, exist_ok=True)
                            with zf.open(member, "r") as mf, out_p.open("wb") as wf:
                                shutil.copyfileobj(mf, wf)
                            extracted_files.append(str(out_p.relative_to(staging)))
                elif low_name.endswith((".tar.gz", ".tgz")):
                    with tarfile.open(tmp_download, "r:gz") as tf:
                        for member in tf.getmembers():
                            if not member.isfile():
                                continue
                            out_p = runtime_fetch.safe_member_path(staging, member.name)
                            if out_p is None:
                                continue
                            out_p.parent.mkdir(parents=True, exist_ok=True)
                            src_f = tf.extractfile(member)
                            if src_f is not None:
                                with src_f, out_p.open("wb") as wf:
                                    shutil.copyfileobj(src_f, wf)
                                extracted_files.append(str(out_p.relative_to(staging)))
                elif low_name.endswith(".exe"):
                    shutil.move(str(tmp_download), str(staging / asset_name))
                    extracted_files.append(asset_name)
                elif low_name.endswith(".7z"):
                    ok7, detail7 = runtime_fetch.extract_7z(tmp_download, staging)
                    if not ok7:
                        return fail(f"{asset_name} is a .7z archive and it could not be unpacked ({detail7}).", "no_7zip",
                                    "Install 7-Zip (7-zip.org) and click Download again.", asset=asset_name)
                    extracted_files = [str(p.relative_to(staging)) for p in staging.rglob("*") if p.is_file()]

                # Only swap in a release that actually contains a runtime exe.
                exes = [p for p in staging.rglob("*.exe") if p.is_file() and not _is_rejected_runtime_exe(p.name)]
                if not exes:
                    return fail(f"{asset_name} ({tag_name}) downloaded but contains no runtime .exe (found {len(extracted_files)} file(s)).",
                                "no_exe", "This release may be Linux/macOS-only or source-only; use Clone & build instead.",
                                asset=asset_name, files=extracted_files[:20])
                old_dir = rt_root / f".old_{uuid.uuid4().hex[:8]}"
                if release_dir.exists():
                    release_dir.rename(old_dir)
                try:
                    staging.rename(release_dir)
                except Exception:
                    if old_dir.exists() and not release_dir.exists():
                        old_dir.rename(release_dir)
                    raise
                runtime_versions.write_meta(release_dir, tag_name, asset_name, actual_sha, owner_repo)
                try:
                    # Keep the build that was replaced so it can be rolled back (last runtime_versions.KEEP).
                    kept = runtime_versions.keep_previous(rt_root, old_dir) if old_dir.exists() else ""
                    if kept:
                        self.append_log(f"[runtime] Kept the previous build as {kept}; roll back from the runtime's Builds list.")
                except Exception as keep_exc:
                    self.append_log(f"[runtime] Could not keep the previous build ({keep_exc}); removing it.")
                    shutil.rmtree(old_dir, ignore_errors=True)
            finally:
                tmp_download.unlink(missing_ok=True)
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)

            found_exe = _find_runtime_exe(rt)
            pinned = ""
            if not found_exe.is_file():
                # Unusual exe name: pin the single best candidate so Play finds it.
                cands = sorted((p for p in release_dir.rglob("*.exe") if p.is_file() and not _is_rejected_runtime_exe(p.name)),
                               key=lambda p: (len(p.parts), -p.stat().st_size))
                if cands:
                    try:
                        rel_pin = cands[0].relative_to(ROOT).as_posix()
                    except ValueError:
                        rel_pin = str(cands[0])
                    with self.lock:
                        for r in self.config.get("runtimes", []):
                            if r.get("id") == rid:
                                r["exe_path"] = rel_pin
                        self.save_config()
                    pinned = rel_pin
                    found_exe = _find_runtime_exe(next((r for r in self.config.get("runtimes", []) if r.get("id") == rid), rt))
            with self.lock:
                for r in self.config.get("runtimes", []):
                    if r.get("id") == rid:
                        r["release_tag"] = tag_name
                self.save_config()
            self.sync_shared_folder(("runtimes",))
            msg = f"Downloaded {asset_name} ({tag_name}) from {owner_repo}."
            if pinned:
                msg += f" Runtime set to {Path(pinned).name}."
            self.append_log(f"[runtime] {msg} -> {release_dir}")
            return {
                "ok": True,
                "runtime_id": rid,
                "asset": asset_name,
                "tag": tag_name,
                "source": rel.get("source"),
                "notes": rel.get("notes") or [],
                "path": str(found_exe if found_exe.is_file() else release_dir),
                "release_dir": str(release_dir),
                "exe_path": str(found_exe) if found_exe.is_file() else "",
                "files": extracted_files[:40],
                "verified": verified,
                "sha256": actual_sha,
                "message": msg + ("" if verified else " (no checksum published, not verified)"),
                "state": self.snapshot(),
            }
        except Exception as exc:
            self.append_log(f"[runtime] Download failed for '{rid or runtime_id}': {exc}")
            return {
                "ok": False,
                "runtime_id": str(rid or runtime_id or ""),
                "asset": None,
                "path": "",
                "kind": "error",
                "error": f"Runtime download failed: {exc}",
                "hint": "Check the Logs panel for details, then try again or use Clone & build.",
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
                samples = getattr(self, "fps_samples", None)
                tl_live = getattr(self, "launch_timeline", None)
                meta_live = getattr(self, "session_meta", None)
                if isinstance(meta_live, dict):
                    meta_live["reached_game"] = True
                if tl_live and not tl_live.get("done"):
                    session_flow.first_frame(tl_live, fps)
                    self.broadcast("launch_timeline", tl_live)
                if isinstance(samples, list):
                    samples.append((time.time(), fps, ms))
                    if len(samples) > 20000:
                        del samples[:5000]
                if fps > self.telemetry["peak_fps"]:
                    self.telemetry["peak_fps"] = round(fps, 2)
            if "BENCH_" in clean:
                hb = runtime_bench.parse_hydra_line(clean)
                if hb:
                    self.runtime_bench_event = hb
                    tl_b = getattr(self, "launch_timeline", None)
                    if hb["event"] == "world_entered" and isinstance(getattr(self, "session_meta", None), dict):
                        self.session_meta["reached_game"] = True
                    if hb["event"] == "world_entered" and tl_b and not tl_b.get("done"):
                        session_flow.set_step(tl_b, "in_game", "done", f"World on screen after {hb.get('boot_s', 0):.0f} s")
                        tl_b["done"] = True
                        self.broadcast("launch_timeline", tl_b)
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
                meta_pk = getattr(self, "session_meta", None)
                if running and isinstance(meta_pk, dict):  # Port Tracker: peak memory per session
                    ram = float(stats.get("ram_used_gb") or 0)
                    if ram > float(meta_pk.get("ram_peak_gb") or 0):
                        meta_pk["ram_peak_gb"] = round(ram, 1)
                    vram = int(stats.get("vram_used_mb") or 0)
                    if not low_overhead and vram > int(meta_pk.get("vram_peak_mb") or 0):
                        meta_pk["vram_peak_mb"] = vram
                if self.started_at and self.game_proc and self.game_proc.poll() is None:
                    self.telemetry["uptime_s"] = int(time.time() - self.started_at)
                payload = {
                    "status": self.status,
                    "job_kind": self.job_kind,
                    "hw": self.hw_stats,
                    "telemetry": self.telemetry,
                }
            self.broadcast("telemetry", payload)

    def has_runtime(self, runtime_id: str) -> bool:
        return any(isinstance(rt, dict) and rt.get("id") == runtime_id for rt in self.config.get("runtimes", []))

    def get_runtime(self, runtime_id: str | None = None) -> dict[str, Any]:
        """Return a runtime by id. An explicit unknown id raises UnknownRuntimeError;
        only the *active* runtime falls back to the first entry when its id vanished."""
        runtimes = [rt for rt in self.config.get("runtimes", []) if isinstance(rt, dict)]
        if runtime_id:
            for rt in runtimes:
                if rt.get("id") == runtime_id:
                    return rt
            raise UnknownRuntimeError(f"Unknown runtime '{runtime_id}'.")
        rid = self.config.get("active_runtime", "nvidia_combined_diag")
        for rt in runtimes:
            if rt.get("id") == rid:
                return rt
        if not runtimes:
            raise UnknownRuntimeError("No runtimes are configured.")
        if getattr(self, "_warned_missing_active_rt", "") != rid:
            self._warned_missing_active_rt = rid
            self.append_log(f"[launcher] Active runtime '{rid}' not found in config; falling back to '{runtimes[0].get('id')}'.")
        return runtimes[0]

    def resolve_effective_env(self, safe_mode: bool = False) -> tuple[dict[str, str], list[str]]:
        cfg = self.config
        preset_id = cfg.get("active_preset", "nvidia_8gb_speed")
        preset = cfg.get("presets", {}).get(preset_id, {})
        env_map: dict[str, str] = {k: str(v) for k, v in preset.get("env", {}).items()}
        env_map["VD_CONSOLE_PROFILE"] = str(cfg.get("console", preset.get("console", "profile-s")))
        win_sz = "1280x720" if safe_mode else str(cfg.get("window_size", DEFAULT_WINDOW_SIZE))
        env_map["VD_WINDOW_SIZE"] = win_sz
        env_map["VD_SHOW_AFTER"] = "1"
        if _is_series_s(env_map["VD_CONSOLE_PROFILE"]):
            # A Series S title presents two planes: the game, and the interface (intro, legal notices,
            # menus, loading screens). Without compose only the game plane is shown: a black window.
            env_map.setdefault("VD_COMPOSE", "1")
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
        elif mp.get("enabled", True):
            env_map["VD_MP_ENABLED"] = "1"
            env_map["VD_MP_NICKNAME"] = str(mp.get("nickname") or "Pilot")
            env_map["VD_MP_ROLE"] = str(mp.get("role") or "auto")
            env_map["VD_MP_PORT"] = str(int(mp.get("bind_port") or 18435))
            env_map["VD_MP_TICKRATE"] = str(int(mp.get("tickrate") or 60))
            env_map["VD_MP_UPNP"] = "1" if mp.get("nat_upnp", True) else "0"
            if str(mp.get("relay_url") or "").strip():
                env_map["VD_MP_RELAY_URL"] = str(mp["relay_url"]).strip()
        else:
            env_map["VD_MP_ENABLED"] = "0"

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

        # Removed feature: never forward the old online-check bypass, even from legacy configs/mods.
        env_map.pop("VD_ONLINE_OFFLINE_BYPASS", None)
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
        for d in sorted(saves_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)[:200]:
            if d.is_dir():
                n_files, size_mb, _capped = _bounded_dir_stats(d, max_entries=2000, max_seconds=0.05)
                out.append({
                    "name": d.name,
                    "files": n_files,
                    "size_kb": round(size_mb * 1024, 1),
                    "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(d.stat().st_mtime)),
                })
        return out

    def _ui_watch_loop(self) -> None:
        """Dev-only hot reload: watch ui/ recursively (incl. assets) every 0.5 s."""
        if not DEV_MODE:
            return

        def _scan() -> dict[str, float]:
            out: dict[str, float] = {}
            try:
                for p in UI_DIR.rglob("*"):
                    try:
                        if p.is_file():
                            out[p.relative_to(UI_DIR).as_posix()] = p.stat().st_mtime
                    except OSError:
                        continue
            except OSError:
                pass
            return out

        tracked = _scan()
        while not self._stop_event.wait(0.5):
            with self.lock:
                running = self.status == "RUNNING"
                low_overhead = bool((self.config.get("app_prefs") or {}).get("low_overhead_game_mode", True))
            if running and low_overhead:
                continue
            current = _scan()
            for rel, m in current.items():
                if tracked.get(rel) != m:
                    self.broadcast("hot_reload", {"file": rel, "ts": m})
            tracked = current

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            eff_env, active_mods = self.resolve_effective_env()
            ai_cur = _load_local_ai_cfg()
            active_rt = self.get_runtime()
            cache_dir = _resolve_path(active_rt["cache_dir"])
            cur_driver = str((self.hw_stats or {}).get("driver_version") or "")
            safe_cfg = redact_secrets(self.config)
            if isinstance(safe_cfg.get("multiplayer"), dict):
                safe_cfg["multiplayer"]["has_mesh_secret"] = bool(self.get_mesh_secret())
            return {
                "config": safe_cfg,
                "config_recovery": getattr(self, "config_recovery", ""),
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
                "play_ready": _play_readiness(self.config, active_rt),
                "active_launch_mode": runtime_adapters.launch_mode(active_rt, self.config) if active_rt else "custom",
                "active_handoff": (runtime_adapters.own_launcher(runtime_adapters.adapter_for(active_rt)) or {}).get("label", "") if active_rt else "",
                "mod_reach": _mod_reach(self.config.get("mods") or [], active_rt),
                "input_controls": input_controls.summary(
                    active_rt, input_controls.enabled(self.config),
                    (runtime_adapters.own_launcher(runtime_adapters.adapter_for(active_rt)) or {}).get("label", "") if active_rt else ""),
                "mp_reach": _mp_reach(active_rt, self.config),
                "launch_timeline": getattr(self, "launch_timeline", None),
                "home_bg": home_bg_info(),
                "last_session": _last_session(),
                "compat": compat_verdicts(),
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
                "community_repos": community_catalog_rows() if "community_catalog_rows" in globals() else [],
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


def _mp_reach(rt: dict[str, Any], cfg: dict[str, Any]) -> bool | None:
    """Footer Multiplayer: True if the active runtime reads ViceDeck's multiplayer settings, False if it
    does not (or native mode drops them), None when ViceDeck has no settings list for the runtime."""
    if not rt:
        return False
    if runtime_adapters.launch_mode(rt, cfg) == "native" and runtime_adapters.adapter_for(rt):
        return False
    _slug, names = runtime_caps.reads_for(rt)
    if names is None:
        return None
    return runtime_caps.setting_name("VD_MP_ENABLED", VD_TO_UPSTREAM) in names


def _mod_reach(mods: list[Any], rt: dict[str, Any]) -> dict[str, Any]:
    """Per mod: how many of its settings the active runtime reads (runtime_caps.json), for the mod cards."""
    out: dict[str, Any] = {}
    if not rt:
        return out
    for m in mods:
        if not isinstance(m, dict) or not m.get("id"):
            continue
        env = {str(k): v for k, v in (m.get("env_overrides") or {}).items()}
        for f in m.get("config_fields") or []:
            if isinstance(f, dict) and f.get("key"):
                env.setdefault(str(f["key"]), f.get("value"))
        rep = runtime_caps.reach_report(env, rt, VD_TO_UPSTREAM, DERIVED_SETTINGS)
        total = len(rep["used"]) + len(rep["ignored"])
        out[str(m["id"])] = {"known": rep["known"], "used": len(rep["used"]), "total": total}
    return out


def _play_readiness(cfg: dict[str, Any], rt: dict[str, Any]) -> dict[str, Any]:
    """What PLAY needs before it can work (game exe, runtime exe), so the UI never shows READY when it isn't."""
    missing: list[dict[str, str]] = []
    adapter = runtime_adapters.adapter_for(rt) if rt else None
    own = runtime_adapters.own_launcher(adapter)
    try:
        game_ok = _resolve_path(str((cfg.get("game") or {}).get("exe") or "")).is_file() if (cfg.get("game") or {}).get("exe") else False
    except Exception:
        game_ok = False
    if not game_ok and not own:  # a runtime with its own launcher asks for the game folder itself
        missing.append({"id": "game_exe", "label": "Set the game's .exe", "wizard_step": "1"})
    try:
        exe = _find_runtime_exe(rt) if rt else None
        rt_ok = bool(exe) and (_find_own_launcher(rt, adapter, exe) is not None if own else exe.is_file())
    except Exception:
        rt_ok = False
    if not rt_ok:
        missing.append({"id": "runtime_bin", "label": "Get the game engine", "wizard_step": "3"})
    return {"ready": not missing, "missing": missing}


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


def _bounded_dir_stats(path: Path, max_entries: int = 4000, max_seconds: float = 0.25) -> tuple[int, float, bool]:
    """(files, MB, capped) for a folder without ever walking a huge tree. /api/state calls this under
    STATE.lock, so an unbounded rglob over e.g. Downloads froze every other request (setup "Next" hung)."""
    count = 0
    size = 0
    seen = 0
    deadline = time.monotonic() + max_seconds
    stack = [str(path)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for ent in it:
                    seen += 1
                    if seen > max_entries or time.monotonic() > deadline:
                        return count, round(size / (1024 * 1024), 2), True
                    try:
                        if ent.is_dir(follow_symlinks=False):
                            stack.append(ent.path)
                        elif ent.is_file(follow_symlinks=False):
                            count += 1
                            size += ent.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return count, round(size / (1024 * 1024), 2), False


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
        exists = path.is_dir()
        # The game folder is often a big shared folder (Downloads, a drive root): never walk it.
        file_count, size_mb, capped = _bounded_dir_stats(path) if exists and key != "game" else (0, 0.0, key == "game")
        out.append({
            "key": key,
            "label": label,
            "path": str(path),
            "exists": exists,
            "file_count": file_count,
            "size_mb": size_mb,
            "capped": capped,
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


# ---- Titles (footer TITLE) and profiles (footer PROFILE) -------------------------------------
# PLAY launches cfg["game"]["exe"]. The footer's title list is cfg["games"]; picking a title copies its exe
# into cfg["game"], so the TITLE menu really changes what PLAY starts.
_PLACEHOLDER_EXE_RE = re.compile(r"^\.?[\\/]?workspace[\\/]miami-simulator[\\/]MiamiSimulator\.exe$", re.I)


def _is_placeholder_exe(exe: str) -> bool:
    return bool(_PLACEHOLDER_EXE_RE.match(str(exe or "").strip()))


def _exe_file(exe: str) -> Path | None:
    text = str(exe or "").strip().strip('"')
    if not text:
        return None
    p = Path(os.path.expanduser(text))
    if not p.is_absolute():
        p = ROOT / p
    return p if p.is_file() else None


def _same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.normpath(str(a or "").strip().strip('"'))) == os.path.normcase(os.path.normpath(str(b or "").strip().strip('"')))


def _crash_game_check(uptime_s: float) -> dict[str, Any] | None:
    """For an early exit: is the game .exe that was started actually usable? (zero bytes, alone, removed...)"""
    if uptime_s >= 10.0:
        return None
    try:
        raw = str((STATE.config.get("game") or {}).get("exe") or "")
        return setup_guide.assess_game_exe(raw, ROOT) if raw else None
    except Exception:
        return None


def _game_exe_problem(cfg: dict[str, Any]) -> str:
    """Plain-words reason the configured game .exe can't be used (gone, zipped, emptied by antivirus...)."""
    raw = str((cfg.get("game") or {}).get("exe") or "").strip()
    if not raw:
        return "Not set yet. Open the Setup Wizard (Game & Folders) and pick the game's .exe or the folder you extracted it into."
    try:
        return str(setup_guide.assess_game_exe(raw, ROOT).get("message") or "") or f"Not found: {raw}"
    except Exception:
        return f"Set path in Setup Wizard or Settings ({raw})"


def _apply_game_exe(cfg: dict[str, Any], exe: str) -> None:
    g = cfg.setdefault("game", {})
    g["exe"] = exe
    g["game_dir"] = str(Path(exe).parent)


OLD_HERO_KICKER = "MIAMI SIMULATOR · AMD + NVIDIA + PROJECT MANDY HUB"
NEW_HERO_KICKER = "MIAMI SIMULATOR · AMD + NVIDIA"


# Shipped tracked repos that were deleted on GitHub (404). Only the untouched shipped entry is
# dropped from an existing config.json (matched by its shipped tag); a repo the user added or
# edited stays. Campton's rule: delete only what no longer exists, mark the rest.
GONE_SHIPPED_REPOS: dict[str, str] = {
    "lakshansivakumar/native-victory-macos": "Metal / macOS Port Fork",  # 404 on 2026-11-30
}


def retire_gone_repos(cfg: dict[str, Any]) -> bool:
    tracked = cfg.get("tracked_repos")
    if not isinstance(tracked, list):
        return False
    def gone(r: Any) -> bool:
        if not isinstance(r, dict) or r.get("local") or r.get("user_added"):
            return False
        slug = str(r.get("repo", "")).lower()
        return slug in GONE_SHIPPED_REPOS and r.get("tag") == GONE_SHIPPED_REPOS[slug]
    keep = [r for r in tracked if not gone(r)]
    if len(keep) == len(tracked):
        return False
    cfg["tracked_repos"] = keep
    return True


def defeature_mandy(cfg: dict[str, Any]) -> bool:
    """One-time (28 Nov 2026): Project Mandy is no longer featured. It stays a normal listed repo/runtime;
    only the shipped promotion (featured flags, Home slide, kicker text, sidebar shortcut) goes. Runs once."""
    mig = cfg.setdefault("migrations", {})
    if mig.get("defeature_mandy"):
        return False
    mig["defeature_mandy"] = True
    cfg["featured_slides"] = [s for s in cfg.get("featured_slides") or [] if not (isinstance(s, dict) and s.get("id") == "project_mandy_featured")]
    for rt in cfg.get("runtimes") or []:
        if isinstance(rt, dict) and rt.get("id") == "project_mandy":
            rt["featured"] = False
    tracked = cfg.get("tracked_repos")
    if isinstance(tracked, list):  # no longer first in the list: move it behind the others
        cfg["tracked_repos"] = [r for r in tracked if not (isinstance(r, dict) and str(r.get("repo", "")).lower() == "projectleonida/mandy")] + \
            [r for r in tracked if isinstance(r, dict) and str(r.get("repo", "")).lower() == "projectleonida/mandy"]
    for r in cfg.get("tracked_repos") or []:
        if isinstance(r, dict) and str(r.get("repo", "")).lower() == "projectleonida/mandy":
            r["featured"] = False
            r["pinned"] = False
            if str(r.get("badge", "")).startswith("FEATURED"):
                r.pop("badge", None)
    cfg["news"] = [n for n in cfg.get("news") or [] if not (isinstance(n, dict) and str(n.get("title", "")).startswith("Featured: Project Mandy"))]
    uc = cfg.get("ui_customization")
    if isinstance(uc, dict):
        if uc.get("hero_kicker") == OLD_HERO_KICKER:
            uc["hero_kicker"] = NEW_HERO_KICKER
        if isinstance(uc.get("custom_shortcuts"), list):
            uc["custom_shortcuts"] = [x for x in uc["custom_shortcuts"] if not (isinstance(x, dict) and x.get("id") == "sc_mandy" and x.get("label") == "★ Project Mandy")]
    return True


def normalize_games(cfg: dict[str, Any]) -> bool:
    """Keep cfg["games"] honest: the active title points at the exe PLAY uses, and shipped placeholder titles
    (no real exe, not selected) are dropped. Titles the user added always stay."""
    changed = False
    games = [g for g in (cfg.get("games") or []) if isinstance(g, dict) and g.get("id")]
    cur_exe = str((cfg.get("game") or {}).get("exe") or "")
    active = str(cfg.get("active_game") or "")
    if not games:
        games = [{"id": "miami_sim", "name": "Miami Simulator", "exe": cur_exe}]
        changed = True
    if not any(g["id"] == active for g in games):
        active = games[0]["id"]
        cfg["active_game"] = active
        changed = True
    for g in games:
        if g["id"] == active and cur_exe and not _same_path(g.get("exe", ""), cur_exe) and (_is_placeholder_exe(g.get("exe", "")) or not _exe_file(g.get("exe", ""))):
            g["exe"] = cur_exe
            changed = True
    kept = [g for g in games if g["id"] == active or g.get("user_added") or not (_is_placeholder_exe(g.get("exe", "")) and not _exe_file(g.get("exe", "")))]
    if len(kept) != len(games):
        changed = True
    if changed or cfg.get("games") != kept:
        cfg["games"] = kept
    return changed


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


_SECRET_KEY_RE = re.compile(r"(secret|password|passwd|api_?key|private_?key|(^|_)token$|access_token|auth_token)", re.IGNORECASE)


def redact_secrets(value: Any) -> Any:
    """Deep-copy ``value`` with secret-looking string fields replaced by ``has_<key>: bool`` flags."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            ks = str(k)
            if _SECRET_KEY_RE.search(ks) and (isinstance(v, str) or v is None):
                out[f"has_{ks}"] = bool(str(v or "").strip())
                continue
            out[ks] = redact_secrets(v)
        return out
    if isinstance(value, list):
        return [redact_secrets(v) for v in value]
    return value


PRE_RESTORE_PREFIX = "pre_restore_"
PRE_RESTORE_KEEP = 10


def _sanitize_slot_name(slot_name: str) -> str:
    """Checkpoint names are plain folder names inside saves_dir (no separators, no dot-only names)."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(slot_name or "")).strip("._")[:120]


def _slot_path(saves_dir: Path, clean_name: str) -> Path:
    root = saves_dir.resolve()
    target = (root / clean_name).resolve()
    if not clean_name or target == root or target.parent != root:
        raise ValueError(f"Invalid save checkpoint name: {clean_name!r}")
    return target


def _prune_pre_restore_backups(saves_dir: Path) -> None:
    try:
        backups = sorted(
            (d for d in saves_dir.iterdir() if d.is_dir() and not d.is_symlink() and d.name.startswith(PRE_RESTORE_PREFIX)),
            key=lambda d: d.name,
            reverse=True,
        )
    except OSError:
        return
    for old in backups[PRE_RESTORE_KEEP:]:
        shutil.rmtree(old, ignore_errors=True)


def restore_save_slot(slot_name: str) -> str:
    """Replace the live save folder with a checkpoint. Only called from the explicit Restore action."""
    # Accept existing checkpoint folder names as listed (they may predate the sanitizer), but never
    # separators, drive prefixes or dot-only names; _slot_path also requires a direct child of saves_dir.
    clean_name = str(slot_name or "").strip()
    if (not clean_name or clean_name.strip(".") == "" or any(c in clean_name for c in '/\\:\x00')
            or clean_name != Path(clean_name).name):
        raise ValueError(f"Invalid save checkpoint name: {slot_name!r}")
    saves_dir = _resolve_path(STATE.config["game"]["saves_dir"])
    live_dir = _resolve_path(STATE.config["game"]["live_save_dir"])
    src = _slot_path(saves_dir, clean_name)
    if not src.is_dir():
        raise FileNotFoundError(f"Save checkpoint not found: {src}")
    if (src / "saves").is_dir():
        src = src / "saves"
    if live_dir.resolve() == src.resolve() or src.resolve().is_relative_to(live_dir.resolve()):
        raise ValueError("Checkpoint folder overlaps the live save folder.")
    auto_backup = bool((STATE.config.get("app_prefs") or {}).get("auto_backup_before_restore", True))
    backup_note = ""
    if auto_backup and live_dir.is_dir() and any(p.is_file() for p in live_dir.rglob("*")):
        backup_name = time.strftime(f"{PRE_RESTORE_PREFIX}%Y%m%d_%H%M%S")
        snapshot_live_save(backup_name)
        _prune_pre_restore_backups(saves_dir)
        backup_note = f" Previous live saves backed up as '{backup_name}'."
    live_dir.mkdir(parents=True, exist_ok=True)
    # Replace, not merge: clear the live folder first so files absent from the checkpoint do not linger.
    for item in live_dir.iterdir():
        if item.is_dir() and not item.is_symlink():
            shutil.rmtree(item)
        else:
            item.unlink()
    copied = 0
    for item in src.iterdir():
        if item.name == ".vicedeck_fingerprint":
            continue  # bookkeeping for automatic backups, not a game file
        dst = live_dir / item.name
        if item.is_dir():
            shutil.copytree(item, dst)
        else:
            shutil.copy2(item, dst)
        copied += 1
    return f"Restored {copied} item(s) from checkpoint '{clean_name}'.{backup_note}"


def snapshot_live_save(slot_name: str) -> str:
    clean_name = _sanitize_slot_name(slot_name) or time.strftime("manual_%Y%m%d_%H%M%S")
    saves_dir = _resolve_path(STATE.config["game"]["saves_dir"])
    live_dir = _resolve_path(STATE.config["game"]["live_save_dir"])
    if not live_dir.is_dir():
        raise FileNotFoundError("No live saves directory present yet. Initialize workspace first.")
    saves_dir.mkdir(parents=True, exist_ok=True)
    dst = _slot_path(saves_dir, clean_name)
    if dst.resolve().is_relative_to(live_dir.resolve()) or live_dir.resolve().is_relative_to(dst.resolve()):
        raise ValueError("Checkpoint folder overlaps the live save folder.")
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(live_dir, dst)
    STATE.sync_shared_folder(("saves",))
    return f"Saved live checkpoint as '{clean_name}'."


AUTO_PLAY_PREFIX = "auto_before_play_"


def _tree_fingerprint(root: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in root.rglob("*") if p.is_file()):
        st = f.stat()
        h.update(f"{f.relative_to(root).as_posix()}|{st.st_size}|{int(st.st_mtime)}\n".encode())
    return h.hexdigest()[:16]


def backup_saves_before_play() -> dict[str, Any]:
    """Copy the live save folder to a checkpoint before every PLAY (idea credited to KLBF Lab).

    Skipped when the live saves are unchanged since the last automatic backup; keeps the newest
    ``app_prefs.auto_play_backups_keep`` (default 10) automatic backups. Never touches manual ones.
    """
    ap = STATE.config.get("app_prefs") or {}
    if not bool(ap.get("backup_saves_before_play", True)):
        return {"ok": True, "skipped": "off"}
    try:
        live_dir = _resolve_path(STATE.config["game"]["live_save_dir"])
        saves_dir = _resolve_path(STATE.config["game"]["saves_dir"])
    except Exception:
        return {"ok": False, "error": "Save folders are not configured."}
    if not live_dir.is_dir() or not any(p.is_file() for p in live_dir.rglob("*")):
        return {"ok": True, "skipped": "no live saves yet"}
    if saves_dir.resolve().is_relative_to(live_dir.resolve()) or live_dir.resolve().is_relative_to(saves_dir.resolve()):
        return {"ok": False, "error": "Checkpoint folder overlaps the live save folder."}
    fp = _tree_fingerprint(live_dir)
    saves_dir.mkdir(parents=True, exist_ok=True)
    autos = sorted((d for d in saves_dir.iterdir() if d.is_dir() and not d.is_symlink() and d.name.startswith(AUTO_PLAY_PREFIX)), key=lambda d: d.name)
    if autos and (autos[-1] / ".vicedeck_fingerprint").is_file() and (autos[-1] / ".vicedeck_fingerprint").read_text(encoding="utf-8").strip() == fp:
        return {"ok": True, "skipped": "unchanged", "backup": autos[-1].name}
    name = time.strftime(f"{AUTO_PLAY_PREFIX}%Y%m%d_%H%M%S")
    dst = _slot_path(saves_dir, name)
    if dst.exists():
        return {"ok": True, "skipped": "exists", "backup": name}
    try:
        shutil.copytree(live_dir, dst)
        (dst / ".vicedeck_fingerprint").write_text(fp, encoding="utf-8")
    except Exception as exc:
        shutil.rmtree(dst, ignore_errors=True)
        return {"ok": False, "error": f"Save backup failed: {exc}"}
    keep = max(1, int(ap.get("auto_play_backups_keep", 10) or 10))
    autos.append(dst)
    for old in autos[:-keep]:
        shutil.rmtree(old, ignore_errors=True)
    return {"ok": True, "backup": name}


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
    target_w, target_h = _parse_window_wh(STATE.config.get("window_size", DEFAULT_WINDOW_SIZE))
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


def _launcher_hwnd(exclude: int = 0) -> int:
    """The ViceDeck window (Edge/Chrome app window, pywebview or tk), never the game's own window."""
    user32 = _u32()
    found: list[int] = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(h, _l):
        buf = ctypes.create_unicode_buffer(64)
        ctypes.windll.user32.GetWindowTextW(ctypes.c_void_p(h), buf, 64)
        if buf.value == "ViceDeck" and int(h or 0) != int(exclude or 0) and user32.IsWindowVisible(ctypes.c_void_p(h)):
            found.append(int(h))
        return True
    try:
        ctypes.windll.user32.EnumWindows(proto(_cb), 0)
    except Exception:
        pass
    return found[0] if found else 0


def _content_origin(launcher_hwnd: int) -> tuple[int, int]:
    """Screen position of the top-left of the web page inside the ViceDeck window (below any title bar)."""
    user32 = ctypes.windll.user32
    best: list[tuple[int, int, int]] = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(h, _l):
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(ctypes.c_void_p(h), cls, 64)
        if cls.value == "Chrome_RenderWidgetHostHWND" and user32.IsWindowVisible(ctypes.c_void_p(h)):
            r = RECT()
            user32.GetWindowRect(ctypes.c_void_p(h), ctypes.byref(r))
            best.append(((r.right - r.left) * (r.bottom - r.top), r.left, r.top))
        return True
    try:
        user32.EnumChildWindows(ctypes.c_void_p(launcher_hwnd), proto(_cb), 0)
    except Exception:
        pass
    if best:
        _, x, y = max(best)
        return x, y
    pt = (ctypes.c_long * 2)(0, 0)
    user32.ClientToScreen(ctypes.c_void_p(launcher_hwnd), pt)
    return int(pt[0]), int(pt[1])


def embed_game_in_launcher(payload: dict[str, Any]) -> dict[str, Any]:
    """Put the game window inside the ViceDeck window, exactly over the Dev viewport box (a real child window, so
    it moves, hides and shows with ViceDeck and takes mouse and keys when clicked). Called again to follow resizes."""
    if os.name != "nt":
        return {"ok": False, "mode": "none", "message": "Showing the game inside ViceDeck needs Windows."}
    user32 = _u32()
    hwnd = STATE.game_hwnd
    if (not hwnd or not user32.IsWindow(ctypes.c_void_p(hwnd))) and STATE.game_pid:
        hwnd, _ = _select_game_hwnd(STATE.game_pid)
    if not hwnd:
        return {"ok": False, "mode": "waiting", "message": "The game has not opened its window yet."}
    launcher = _launcher_hwnd(exclude=int(hwnd))
    if not launcher:
        return {"ok": False, "mode": "none", "message": "Could not find the ViceDeck window to put the game in."}
    dpr = float(payload.get("dpr") or 1.0)
    if "left" in payload:
        ox, oy = _content_origin(launcher)
        sx, sy = ox + round(float(payload["left"]) * dpr), oy + round(float(payload["top"]) * dpr)
        w, h = max(320, round(float(payload["width"]) * dpr)), max(180, round(float(payload["height"]) * dpr))
    else:  # older pages
        sx, sy = int(payload.get("x", 240)), int(payload.get("y", 220))
        w, h = max(320, int(payload.get("w", 540))), max(180, int(payload.get("h", 304)))
    pt = (ctypes.c_long * 2)(sx, sy)
    ctypes.windll.user32.ScreenToClient(ctypes.c_void_p(launcher), pt)
    cx, cy = int(pt[0]), int(pt[1])
    hp = ctypes.c_void_p(hwnd)
    if not STATE.embedded_in_launcher or int(user32.GetParent(hp) or 0) != int(launcher):
        style = int(user32.GetWindowLongW(hp, -16))
        user32.SetWindowLongW(hp, -16, (style & ~(0x80000000 | 0x00C00000 | 0x00040000)) | 0x40000000 | 0x10000000)  # child, visible, no frame
        if not user32.SetParent(hp, ctypes.c_void_p(launcher)):
            user32.SetWindowLongW(hp, -16, style)
            return {"ok": False, "mode": "none", "message": "Windows refused to put the game inside ViceDeck; it stays in its own window."}
    user32.SetWindowPos(hp, ctypes.c_void_p(0), cx, cy, w, h, 0x0040 | 0x0020)  # HWND_TOP, SHOWWINDOW | FRAMECHANGED
    rect = RECT()
    user32.GetWindowRect(hp, ctypes.byref(rect))
    rect_info = {"x": rect.left, "y": rect.top, "w": rect.right - rect.left, "h": rect.bottom - rect.top,
                 "visible": bool(user32.IsWindowVisible(hp)), "hwnd": int(hwnd), "embedded": True}
    with STATE.lock:
        STATE.game_hwnd = hwnd
        STATE.embedded_in_launcher = True
        STATE.telemetry["window_rect"] = rect_info
        STATE.telemetry["has_window"] = True
    return {"ok": True, "mode": "native_child", "message": "The game is shown inside ViceDeck. Click it to play; Pop Out gives it its own window.", "rect": rect_info}


def set_embedded_visibility(visible: bool) -> dict[str, Any]:
    if os.name == "nt" and STATE.embedded_in_launcher and STATE.game_hwnd:
        hp = ctypes.c_void_p(STATE.game_hwnd)
        if _u32().IsWindow(hp):
            _u32().ShowWindow(hp, 5 if visible else 0)
            return {"ok": True, "visible": visible}
    return {"ok": True, "visible": False, "embedded": False}


def _bgra_to_png(raw: bytes, w: int, h: int) -> bytes:
    """32-bit BGRA rows (top-down) to a PNG with the standard library only (no Pillow needed)."""
    import struct
    import zlib
    rows = bytearray()
    stride = w * 4
    for y in range(h):
        row = raw[y * stride:(y + 1) * stride]
        rgb = bytearray(w * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[2::4], row[1::4], row[0::4]
        rows += b"\x00" + rgb

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 3)) + chunk(b"IEND", b""))


def capture_live_frame_jpeg() -> bytes | None:
    if STATE.status != "RUNNING" or os.name != "nt":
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
                    raw = buf.raw
                    if any(raw[i] for i in range(0, len(raw), 4 * 997)):  # not an all-black frame
                        gdi32.SelectObject(hdc_mem, old_obj)
                        gdi32.DeleteObject(hbmp); gdi32.DeleteDC(hdc_mem); user32.ReleaseDC(ctypes.c_void_p(hwnd), hdc_win)
                        return _bgra_to_png(raw, w, h)
            gdi32.SelectObject(hdc_mem, old_obj)
            gdi32.DeleteObject(hbmp); gdi32.DeleteDC(hdc_mem); user32.ReleaseDC(ctypes.c_void_p(hwnd), hdc_win)
        except Exception:
            pass
    return None


def capture_game_window() -> dict[str, Any]:
    jpg = capture_live_frame_jpeg()
    if jpg:
        out = LOGS_DIR / "last_game_frame.png"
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


def _split_launch_args(raw_args: str) -> list[str]:
    """Split user launch args. posix=False on Windows keeps backslashes; strip leftover quotes."""
    if not raw_args:
        return []
    try:
        parts = shlex.split(raw_args, posix=(os.name != "nt"))
    except ValueError:
        parts = raw_args.split()
    out: list[str] = []
    for part in parts:
        if len(part) >= 2 and part[0] == part[-1] and part[0] in ("'", '"'):
            part = part[1:-1]
        if part:
            out.append(part)
    return out


def _native_wanted_env(rt: dict[str, Any]) -> dict[str, str]:
    """Runtime env vars native mode adds: only the pipelines ViceDeck learned to skip (they crash the driver).

    Preset and mod *settings* are tuning, which belongs to the author in native mode (Custom mode applies
    them). Mod files are still staged as usual.
    """
    wanted: dict[str, str] = {}
    if _runtime_flavor(rt) == "victory":
        data_cfg = str((STATE.config.get("game") or {}).get("data_dir") or "")
        wanted.update(runtime_adapters.native_data_dir_env(data_cfg, str(_resolve_path(data_cfg)) if data_cfg else ""))
        skip = prebuild_skip_ids(rt)
        if skip:
            wanted["VICTORY_SKIP_PIPELINES"] = shader_prebuild.skip_env_value(skip, os.environ.get("VICTORY_SKIP_PIPELINES", ""))
    return wanted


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
        adapter = runtime_adapters.adapter_for(rt)
        # KLBF Lab v26.11.9+: only its own launcher may start it, so PLAY opens that launcher and adds nothing.
        own = runtime_adapters.own_launcher(adapter) if not rt.get("direct_launch") else None
        launcher_exe = _find_own_launcher(rt, adapter, runtime_exe) if own else None

        overlay_files: list[str] = []
        if stage_files and not own and (runtime_exe.is_file() or rt.get("direct_launch")):
            _resolve_path(rt["cache_dir"]).mkdir(parents=True, exist_ok=True)
            _resolve_path(STATE.config["game"]["data_dir"]).mkdir(parents=True, exist_ok=True)
            overlay_files = stage_overlay_mods(safe_mode=safe_mode)

        eff_env, active_mods = STATE.resolve_effective_env(safe_mode=safe_mode)
        if own:
            active_mods = []  # mods stage into ViceDeck's data folder and env: the runtime's own launcher uses neither
        env_prefix = str(rt.get("env_prefix") or "VICTORY_")
        proc_env = _build_runtime_proc_env(eff_env, env_prefix=env_prefix)

        cprof = str(eff_env.get("VD_CONSOLE_PROFILE", "profile-s")).replace("profile-x", "series-x").replace("profile-s", "series-s")

        dmode = "windowed" if safe_mode else str(STATE.config.get("display_mode", "windowed"))
        fullscreen = False if safe_mode else (bool(STATE.config.get("fullscreen", False)) or dmode == "fullscreen")
        borderless = False if safe_mode else dmode == "borderless"
        win_sz = "1280x720" if safe_mode else str(STATE.config.get("window_size", DEFAULT_WINDOW_SIZE))
        raw_args = str(STATE.config.get("launch_args", "") or "").strip()
        runtime_args = _split_launch_args(raw_args)
        if fullscreen:
            display_flag = "--fullscreen"
        elif borderless:
            display_flag = "--borderless"
        else:
            display_flag = "--windowed"
        # Runtimes whose CLI has no display switches (verified for the VIctory/XCL/Kelvaroq CLIs, see
        # app/repo_intel.json) set "display_flags": false; they toggle borderless/fullscreen in-game.
        if rt.get("display_flags", True) is not False and not any(a in ("--fullscreen", "--windowed", "--borderless") for a in runtime_args):
            runtime_args.append(display_flag)

        runtime_ok = runtime_exe.is_file()
        direct_launch = bool(rt.get("direct_launch"))
        warnings: list[str] = []
        error = ""
        launch_mode = runtime_adapters.launch_mode(rt, STATE.config)
        native = launch_mode == "native" and adapter is not None and not direct_launch
        dropped_env: list[str] = []
        cwd = str(game_dir)
        if own:
            # Hand off: open the runtime's own launcher exactly as double-clicking it does. No arguments, no
            # extra environment, no overrides: it picks the game folder, preset, upscaler and bench itself.
            proc_env = os.environ.copy()
            eff_env = {}
            launched_name = launcher_exe.name if launcher_exe else own["exe"][0]
            if launcher_exe:
                cmd = runtime_adapters.handoff_command(launcher_exe)
                cwd = str(launcher_exe.parent)
                saved = (STATE.config.get("runtime_overrides") or {}).get(str(rt.get("id"))) or {}
                if saved:
                    warnings.append(f"{own.get('label') or 'This runtime'} starts from its own launcher, so the engine settings saved in ViceDeck are not used. Set them in its launcher.")
            else:
                cmd = []
                error = str(own.get("missing") or f"{own.get('label') or 'This runtime'} starts only from its own launcher, which ViceDeck could not find.")
                warnings.append(error)
        elif native:
            # The author's own start (what double-clicking the exe does): no preset, no folder redirection,
            # no display flags. Only supported overrides, learned pipeline skips and enabled mods are added.
            overrides = {} if safe_mode else dict((STATE.config.get("runtime_overrides") or {}).get(str(rt.get("id")), {}) or {})
            wanted = _native_wanted_env(rt)
            if not safe_mode and input_controls.enabled(STATE.config):
                # Auto Controls: the runtime's own switch for keyboard + mouse alongside a controller, if it has one.
                wanted.update(input_controls.auto_env(rt))
            wanted.update(runtime_adapters.override_env(adapter, overrides))
            wanted.update({str(k): str(v) for k, v in (opts.get("extra_env") or {}).items()})  # e.g. a runtime's own bench mode
            ffx = _ffx_state()
            if adapter.get("ffx_env") and ffx["ok"]:
                wanted[str(adapter["ffx_env"])] = ffx["dir"]
            elif runtime_adapters.ffx_required(adapter, overrides):
                warnings.append("This start upscales with AMD FSR and needs AMD's FidelityFX SDK: set its folder in Settings > Graphics & Launch, or turn on 'Upscale without the SDK'.")
            env_add, set_args, dropped_env = runtime_adapters.native_env(adapter, wanted)
            subs = {"{runtime_exe}": str(runtime_exe), "{game_exe}": str(game_exe), "{game_dir}": str(game_dir), "{console_profile}": cprof}
            user_args = [a for a in _split_launch_args(raw_args) if a not in ("--fullscreen", "--windowed", "--borderless")]
            cmd = runtime_adapters.native_command(adapter, subs, overrides, [*set_args, *user_args])
            # Settings the author's own start script always sets (e.g. MiniVI's play-minivi.ps1 sets
            # VICTORY_COMPOSE=1, without which a Series S start shows a black window).
            author_env = runtime_adapters.author_env(adapter, cprof)
            env_add = {**author_env, **env_add}
            proc_env = os.environ.copy()
            proc_env.update(env_add)
            eff_env = {**author_env, **wanted}
            launched_name = runtime_exe.name
            if runtime_exe.is_file():
                cwd = str(runtime_exe.parent)
            if dropped_env:
                warnings.append(f"This runtime's tuned mode resets {', '.join(dropped_env)}; switch the runtime to Custom mode to use them.")
            if not runtime_ok:
                error = (
                    f"Runtime '{rt.get('name', rt.get('id'))}' is not built or downloaded yet (expected at '{runtime_exe}'). "
                    "Download a release or build it from the Runtimes tab first."
                )
                warnings.append(error)
        tmpl = rt.get("launch_template")
        if not isinstance(tmpl, list) or not tmpl:
            tmpl = ["{runtime_exe}", "run", "--console", "{console_profile}", "--execute", "{game_exe}"]
        if not native and not own:
            proc_env.update({str(k): str(v) for k, v in (opts.get("extra_env") or {}).items()})
            if not safe_mode and input_controls.enabled(STATE.config):
                for k, v in input_controls.auto_env(rt).items():
                    proc_env.setdefault(k, v)
                    eff_env.setdefault(k, v)
            ffx = _ffx_state()
            if ffx["ok"]:
                for name in ("VICTORY_FFX_DIR", "VICTORY_FIDELITYFX_DIR"):
                    proc_env.setdefault(name, ffx["dir"])
            tier = _vram_tier()
            if tier.get("tier") and _texture_budget_is_default():
                # Custom mode is ViceDeck's tuning: size textures to this GPU's memory unless the user set a budget.
                _apply_vram_tier(tier, proc_env, eff_env)
        if native or own:
            pass
        elif direct_launch and not runtime_ok:
            # Runtime entry explicitly opts into running the game exe directly.
            cmd = [str(game_exe), *runtime_args]
            launched_name = game_exe.name
            warnings.append(f"Runtime '{rt.get('name', rt.get('id'))}' uses direct_launch: starting the game executable without a compatibility runtime.")
        else:
            subs = {
                "{runtime_exe}": str(runtime_exe),
                "{console_profile}": cprof,
                "{game_exe}": str(game_exe),
                "{game_dir}": str(game_dir),
            }
            tmpl_tokens = [str(tok) for tok in tmpl]
            if "{runtime_args}" not in tmpl_tokens:
                # Display flags and user args belong to the runtime: place them right before the game exe.
                insert_at = next((i for i, tok in enumerate(tmpl_tokens) if "{game_exe}" in tok), len(tmpl_tokens))
                # Keep "--execute {game_exe}" pairs intact: an option directly before the game exe takes it as its value.
                if 0 < insert_at < len(tmpl_tokens) and tmpl_tokens[insert_at - 1].startswith("-") and "=" not in tmpl_tokens[insert_at - 1]:
                    insert_at -= 1
                tmpl_tokens = tmpl_tokens[:insert_at] + ["{runtime_args}"] + tmpl_tokens[insert_at:]
            cmd = []
            for tok in tmpl_tokens:
                if tok == "{runtime_args}":
                    cmd.extend(runtime_args)
                    continue
                for tk, tv in subs.items():
                    tok = tok.replace(tk, tv)
                cmd.append(tok)
            launched_name = runtime_exe.name
            if not runtime_ok:
                error = (
                    f"Runtime '{rt.get('name', rt.get('id'))}' is not built or downloaded yet (expected at '{runtime_exe}'). "
                    "Download a release or build it from the Runtimes tab first."
                )
                warnings.append(error)

        return {
            "ok": not error,
            "error": error,
            "needs_runtime": bool(error),
            "warnings": warnings,
            "direct_launch": direct_launch and not runtime_ok,
            "safe_mode": safe_mode,
            "runtime": rt,
            "env_prefix": env_prefix,
            "runtime_exe": str(runtime_exe),
            "runtime_exe_exists": runtime_ok,
            "game_exe": str(game_exe),
            "game_exe_exists": game_exe.is_file(),
            "cwd": cwd,
            "launch_mode": "native" if (native or own) else "custom",
            "handoff": bool(own),
            "launcher_exe": str(launcher_exe or ""),
            "adapter": (adapter or {}).get("slug", ""),
            "launch_mode_note": runtime_adapters.describe(adapter, "native" if native else "custom"),
            "dropped_env": dropped_env,
            "launched_name": launched_name,
            "cmd": cmd,
            "eff_env": eff_env,
            "proc_env": proc_env,
            "active_mods": active_mods,
            "overlay_files": overlay_files,
            "window_size": win_sz,
            "fullscreen": fullscreen,
            "borderless": False if safe_mode else dmode in ("borderless", "fullscreen"),
            "display_mode": dmode,
            "process_priority": str(STATE.config.get("process_priority", "high")),
        }


def _hand_off_to_own_launcher(spec: dict[str, Any]) -> dict[str, Any]:
    """Open a runtime's own launcher (KLBF Lab.exe) and step aside. It is a stub that starts the real launcher and
    exits at once, so it is not tracked as a game session: no timeline, crash panel, fps stats or session history."""
    rt = spec["runtime"]
    label = (runtime_adapters.own_launcher(runtime_adapters.adapter_for(rt)) or {}).get("label") or rt.get("name", rt.get("id"))
    try:
        subprocess.Popen(spec["cmd"], cwd=spec["cwd"], env=spec["proc_env"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=(subprocess.DETACHED_PROCESS if os.name == "nt" else 0),
                         start_new_session=(os.name != "nt"), close_fds=True)
    except Exception as exc:
        err = f"Could not open {spec.get('launched_name')}: {exc}"
        STATE.append_log(f"[launcher] {err}")
        return {"ok": False, "error": err}
    msg = f"Opened {label}'s own launcher. Pick your game folder and settings there, then press its Play."
    STATE.append_log(f"[launcher] {spec.get('launch_mode_note')}")
    STATE.append_log(f"[launcher] {msg}")
    return {"ok": True, "handoff": True, "pid": None, "launch_mode": "native", "message": msg}


def launch_game(opts: dict[str, Any] | None = None) -> dict[str, Any]:
    opts = opts or {}
    with STATE.lock:
        if STATE.game_proc and STATE.game_proc.poll() is None:
            return {"ok": False, "error": "Session is already running."}
        spec = build_launch_spec(opts, stage_files=True)
        rt = spec["runtime"]
        game_exe = Path(spec["game_exe"])
        if not game_exe.is_file() and not spec.get("handoff"):
            # The game comes first (a runtime with its own launcher asks for the game folder itself): a runtime download can't help until ViceDeck knows where the game is.
            return {"ok": False, "needs_game": True, "runtime_id": rt.get("id"),
                    "error": f"ViceDeck can't start the game: {setup_guide.assess_game_exe(str(game_exe), ROOT).get('message') or 'its .exe was not found.'} Fix it with + Add game files... or the Setup Wizard (step 1)."}
        if spec.get("needs_runtime"):
            STATE.append_log(f"[launcher] {spec.get('error')}")
            return {
                "ok": False,
                "error": spec.get("error") or "Runtime is not built or downloaded yet.",
                "needs_runtime": True,
                "runtime_id": rt.get("id"),
                "game_exe_exists": spec.get("game_exe_exists", False),
            }
        if spec.get("handoff"):
            return _hand_off_to_own_launcher(spec)

        tl = session_flow.new_timeline(True)
        STATE.launch_timeline = tl
        session_flow.set_step(tl, "backup", "active")
        bk = backup_saves_before_play()
        if bk.get("backup") and not bk.get("skipped"):
            STATE.append_log(f"[saves] Backed up live saves as '{bk['backup']}' before launch.")
            session_flow.set_step(tl, "backup", "done", f"Saved as {bk['backup']}")
        elif not bk.get("ok"):
            STATE.append_log(f"[saves] {bk.get('error')} (launching anyway)")
            session_flow.set_step(tl, "backup", "failed", f"{bk.get('error')} (launching anyway)")
        else:
            session_flow.set_step(tl, "backup", "skipped", "Nothing changed since the last backup." if bk.get("skipped") else "Save backup is off.")

        overlay_files = spec["overlay_files"]
        if overlay_files:
            STATE.append_log(f"[launcher] Staged {len(overlay_files)} living overlay file(s).")
            session_flow.set_step(tl, "stage", "done", f"{len(overlay_files)} mod file(s) staged")
        else:
            session_flow.set_step(tl, "stage", "skipped", "No mod files to stage.")

        eff_env = spec["eff_env"]
        active_mods = spec["active_mods"]
        exit_sentinel = LOGS_DIR / f"exit_{int(time.time())}.flag"
        exit_sentinel.unlink(missing_ok=True)
        STATE.exit_file = exit_sentinel
        native = spec.get("launch_mode") == "native"
        if native:
            proc_env = spec["proc_env"]
            skip_ids = []
            STATE.append_log(f"[launcher] {spec.get('launch_mode_note')}")
        else:
            eff_env["VD_EXIT_FILE"] = str(exit_sentinel)
            proc_env = _build_runtime_proc_env(eff_env, env_prefix=spec.get("env_prefix", "VICTORY_"))
            skip_ids = prebuild_skip_ids(rt) if _runtime_flavor(rt) == "victory" else []
        if skip_ids:
            proc_env["VICTORY_SKIP_PIPELINES"] = shader_prebuild.skip_env_value(skip_ids, proc_env.get("VICTORY_SKIP_PIPELINES", ""))
            STATE.append_log(f"[launcher] Skipping {len(skip_ids)} pipeline(s) that crashed the shader compiler during pre-build.")

        cmd = spec["cmd"]
        launched_name = spec["launched_name"]
        target_w, target_h = _parse_window_wh(spec.get("window_size") or STATE.config.get("window_size", DEFAULT_WINDOW_SIZE))
        fullscreen = spec["fullscreen"]
        borderless = spec["borderless"]
        dev_dock = opts.get("dev_dock") if isinstance(opts.get("dev_dock"), dict) else None

        ap = STATE.config.get("app_prefs") or {}
        # Native mode = exactly the author's start: no affinity, priority class or window moves from ViceDeck.
        pin_p_cores = bool(ap.get("pin_p_cores", True)) and not native
        use_high_perf_plan = bool(ap.get("high_perf_power_plan", False))

        STATE.last_crash = None
        STATE.fps_samples = []
        STATE.session_meta = {"runtime": dict(rt), "preset": "native" if native else str(STATE.config.get("active_preset") or ""), "launch_mode": spec.get("launch_mode"), "cold_cache": False, "gpu": dict(STATE.hw_stats or {}),
                              "start": time.time(), "build": _runtime_build_id(Path(spec["runtime_exe"])) if spec.get("runtime_exe") else "",
                              "env_digest": hashlib.sha256(json.dumps(sorted(spec["eff_env"].items())).encode()).hexdigest()[:10]}
        STATE.session_meta["cold_cache"] = _is_first_run(str(rt.get("id")), str(STATE.session_meta.get("build") or ""))
        # What "Launch same again" replays.
        STATE.session_meta["launch"] = {"runtime_id": str(rt.get("id") or ""), "mode": spec.get("launch_mode") or "custom",
                                        "preset": str(STATE.config.get("active_preset") or ""),
                                        "overrides": dict((STATE.config.get("runtime_overrides") or {}).get(str(rt.get("id")), {}) or {}),
                                        "display_mode": str(STATE.config.get("display_mode") or "windowed")}
        if not STATE.session_meta["cold_cache"]:
            session_flow.set_step(tl, "shaders", "skipped", "Shaders for this runtime build are already compiled.")
        session_flow.set_step(tl, "start", "active", f"Starting {launched_name}")
        first_run_note = ("First start of this runtime build: it compiles shaders while you play, so fps is low for the first minutes "
                          "and then rises. Pre-Warm (Settings > Workspace) can do this ahead of time.") if STATE.session_meta["cold_cache"] else ""
        if first_run_note:
            STATE.append_log(f"[launcher] {first_run_note}")
        STATE.telemetry = {"fps": 0.0, "ms": 0.0, "draws": 0, "peak_fps": 0.0, "frames": 0, "uptime_s": 0, "window_rect": None}
        launch_start_ts = time.time()
        STATE.started_at = launch_start_ts
        STATE.status = "RUNNING"
        STATE.job_kind = "game"
        mode_note = " [SAFE MODE]" if spec.get("safe_mode") else ""
        STATE.append_log(f"[launcher] Starting {launched_name} ({rt['name']}){mode_note} | Active modules: {len(active_mods)} | Priority: {spec['process_priority']}")

        cflags = (subprocess.CREATE_NEW_PROCESS_GROUP | (0 if native else _win_priority_flag(spec["process_priority"]))) if os.name == "nt" else 0
        log_file = LOGS_DIR / f"session_{time.strftime('%Y%m%d_%H%M%S')}.log"
        power_plan: playability.SessionPowerPlan | None = None
        try:
            STATE.game_proc = subprocess.Popen(
                cmd,
                cwd=spec["cwd"] if Path(spec["cwd"]).is_dir() else None,
                env=proc_env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                errors="replace",
                creationflags=cflags,
                start_new_session=(os.name != "nt"),
            )
        except Exception as exc:
            STATE.game_proc = None
            STATE.game_pid = None
            STATE.status = "READY"; STATE.job_kind = ""; STATE.started_at = None
            if STATE.exit_file:
                STATE.exit_file.unlink(missing_ok=True); STATE.exit_file = None
            if power_plan is not None:
                power_plan.restore()
            err = f"Failed to start {launched_name}: {exc}"
            session_flow.set_step(tl, "start", "failed", err)
            session_flow.end_timeline(tl, 1, err)
            STATE.append_log(f"[launcher] {err}")
            STATE.broadcast("status", {"status": "READY"})
            return {"ok": False, "error": err}
        STATE.game_pid = STATE.game_proc.pid
        _answer_engine_prompts(STATE.game_proc)
        session_flow.set_step(tl, "start", "done", f"{launched_name} started (PID {STATE.game_pid})")
        STATE.telemetry["watch"] = "starting"
        watch = _start_launch_watch(STATE.game_pid, log_file.stem, spec, proc_env)
        session_flow.set_step(tl, "in_game", "active", "Waiting for the runtime's first frame...")

        if pin_p_cores:
            aff_res = playability.apply_p_core_affinity(STATE.game_proc.pid)
            if aff_res.get("applied"):
                STATE.append_log(
                    f"[launcher] Pinned PID {STATE.game_proc.pid} to {aff_res.get('logical_p_cores')} logical P-cores (mask {aff_res.get('mask')})."
                )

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
        with STATE.lock:
            STATE.telemetry["has_window"] = True
        if native and not dev_dock:
            with STATE.lock:
                STATE.game_hwnd = target
            return
        rect_info = None
        if dev_dock and (int(dev_dock.get("w", 0)) >= 240 or float(dev_dock.get("width", 0)) >= 120):
            with STATE.lock:
                STATE.game_hwnd = target
            emb = embed_game_in_launcher(dev_dock)
            STATE.append_log(f"[launcher] {emb.get('message')}")
            rect_info = emb.get("rect") if emb.get("ok") else dock_game_window({**dev_dock, "borderless": True}).get("window_rect")
        else:
            rect_info = _center_and_focus_window(target, target_w, target_h, fullscreen, borderless)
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
                    last_flush = time.monotonic()
                    for line in proc.stdout:
                        # Drain the pipe fast: a slow reader would block a runtime that logs a lot.
                        lf.write(line)
                        if time.monotonic() - last_flush > 1.0:
                            lf.flush(); last_flush = time.monotonic()
                        STATE.append_log(line)
                        if watch:
                            watch.feed(line)
                        clean_line = ANSI_RE.sub("", line.rstrip("\r\n"))
                        if clean_line:
                            recent_lines.append(clean_line)
                            if len(recent_lines) > 40:
                                recent_lines = recent_lines[-40:]
            rc = proc.wait()
            if watch:
                watch.stop(rc)
            uptime_s = max(0.0, time.time() - launch_start_ts)
            engine_exe = Path(str(cmd[0])).name if cmd else ""
            fault_mod = ""
            if rc != 0 and (rc & 0xFFFFFFFF) >= 0x80000000 and getattr(STATE, "stop_requested_pid", None) != proc.pid:
                fault_mod = playability.windows_fault_module(engine_exe)  # which DLL Windows blamed (event 1000)
            crash_info = playability.diagnose_exit_code(rc, uptime_s, recent_lines, _crash_game_check(uptime_s),
                                                        fault_module=fault_mod, engine_exe=engine_exe) if rc != 0 else None
            if fault_mod:
                STATE.append_log(f"[launcher] Windows recorded the crash inside {fault_mod}.")
            end_note = _session_end_note(rc, proc.pid if proc else 0, recent_lines)
            if end_note:
                crash_info = None  # stopped by the user, or closed without any error: not a crash
            with STATE.lock:
                job_alive = bool(STATE.job_proc and STATE.job_proc.poll() is None)
                STATE.status = "BUILDING" if job_alive else "READY"
                if not job_alive or STATE.job_kind == "game":
                    STATE.job_kind = "job" if job_alive else ""
                STATE.started_at = None; STATE.game_pid = None; STATE.game_hwnd = None; STATE.telemetry["window_rect"] = None
                STATE.last_crash = crash_info
                if STATE.exit_file:
                    STATE.exit_file.unlink(missing_ok=True); STATE.exit_file = None
            STATE.append_log(f"[launcher] {end_note}" if end_note else f"[launcher] Session exited with code {rc}.")
            session_flow.end_timeline(getattr(STATE, "launch_timeline", None), rc, str((crash_info or {}).get("title") or ""))
            try:
                record_session_result(rc)
            except Exception as exc:  # results are a bonus; never break session teardown
                STATE.append_log(f"[bench] Could not record session stats: {exc}")
            try:
                record_session_history(rc, crash_info)
            except Exception as exc:
                STATE.append_log(f"[launcher] Could not add the session to history: {exc}")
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
    return {"ok": True, "pid": STATE.game_proc.pid, "launch_mode": spec.get("launch_mode"), "first_run_note": first_run_note,
            "message": first_run_note or spec.get("launch_mode_note") or ""}


_PAD_CACHE: dict[str, Any] = {"at": 0.0, "info": None}


def _pad_info(max_age_s: float = 60.0) -> dict[str, Any]:
    """Connected gamepads (cached for a minute; detection takes about a second)."""
    if _PAD_CACHE["info"] is None or time.time() - _PAD_CACHE["at"] > max_age_s:
        _PAD_CACHE.update(info=launch_watch.detect_pads(), at=time.time())
    return dict(_PAD_CACHE["info"])


def _log_pad_hint() -> None:
    hint = _pad_info().get("hint")
    if hint:
        STATE.append_log(f"[input] {hint}")


# Some runtimes ask a question on their console before the game starts (VIctory: "Download them now? [Y/n]" for
# NVIDIA's DLSS files, "Turn MFG Unlocker on? [y/N]"). ViceDeck reads the console through a pipe, so nobody can
# type the answer and the game sat invisible at 0% CPU forever. Answer every such question "n" up front and close
# the input: the game starts, nothing is downloaded behind the user's back, and `victory get-dlss` fetches DLSS later.
ENGINE_PROMPT_ANSWERS = "n\n" * 8


def _answer_engine_prompts(proc: "subprocess.Popen[str]") -> None:
    try:
        if proc.stdin:
            proc.stdin.write(ENGINE_PROMPT_ANSWERS)
            proc.stdin.flush()
            proc.stdin.close()
    except (OSError, ValueError):
        try:  # the process already exited or closed its input: nothing to answer, just let go of the pipe
            if proc.stdin:
                proc.stdin.close()
        except (OSError, ValueError):
            pass


def _start_launch_watch(pid: int, launch_id: str, spec: dict[str, Any], proc_env: dict[str, str]) -> "launch_watch.LaunchWatch | None":
    """Start the debug watcher for a session: verdicts go to the Dev log, the timeline to workspace/runs/<id>/watch.json."""
    try:
        runs_root = _resolve_path(STATE.config["game"].get("runs_dir", "./workspace/runs"))
        rt = spec.get("runtime") or {}
        cmd = [str(c) for c in spec.get("cmd") or []]
        series_s = "series-s" in cmd or _is_series_s(str((spec.get("eff_env") or {}).get("VD_CONSOLE_PROFILE", "")))
        black_risk = _runtime_flavor(rt) == "victory" and series_s and proc_env.get("VICTORY_COMPOSE") != "1"
        if black_risk:
            STATE.append_log("[watch] Series S start without VICTORY_COMPOSE=1: menus and loading screens will be black.")
        if _runtime_flavor(rt) == "victory":  # VIctory-family runtimes read gamepads through XInput only
            threading.Thread(target=_log_pad_hint, daemon=True).start()
        w = launch_watch.LaunchWatch(pid, runs_root / f"launch_{launch_id}", log=STATE.append_log, black_risk=black_risk)

        def _on_tick(v: str) -> None:
            with STATE.lock:
                if STATE.game_pid == pid:
                    STATE.telemetry["watch"] = v
        w.on_tick = _on_tick
        return w.start()
    except Exception as exc:  # the watcher is a diagnostic aid; never block a launch
        STATE.append_log(f"[watch] Could not start the launch watcher: {exc}")
        return None


TRACING_LINE_RE = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s")
ERROR_LINE_RE = re.compile(r"\b(ERROR|panic(ked)?|fatal|failed|exception|out of memory|access violation)\b", re.I)


def _session_end_note(rc: int, pid: int, recent_lines: list[str]) -> str:
    """A plain line for an exit that is not a crash: the user pressed Stop, or the game closed with no error in its log."""
    if pid and getattr(STATE, "stop_requested_pid", None) == pid:
        return f"Stopped by you (exit code {rc})."
    def is_error(line: str) -> bool:
        if TRACING_LINE_RE.match(line):  # the engine's own log lines: only its ERROR level counts
            return " ERROR " in line[:48]
        return bool(ERROR_LINE_RE.search(line))  # plain lines, e.g. "memory allocation of 2097152 bytes failed"
    if rc == 1 and not any(is_error(l) for l in recent_lines[-40:]):
        return "The game closed (exit code 1). Its log shows no error before that."
    return ""


def stop_active_process(include_jobs: bool = False) -> dict[str, Any]:
    """Stop the running game session. Build/clone jobs keep running unless include_jobs is True."""
    killed = []
    with STATE.lock:
        if STATE.game_proc and STATE.game_proc.poll() is None:
            STATE.stop_requested_pid = STATE.game_proc.pid
        if STATE.exit_file:
            try:
                STATE.exit_file.write_text("stop", encoding="utf-8")
            except Exception:
                pass
        attrs = ("game_proc", "job_proc") if include_jobs else ("game_proc",)
        for attr in attrs:
            proc = getattr(STATE, attr)
            if proc and proc.poll() is None:
                try:
                    playability.kill_process_tree(proc.pid)
                except Exception:
                    pass
                killed.append(attr)
        job_alive = bool(STATE.job_proc and STATE.job_proc.poll() is None and "job_proc" not in killed)
        STATE.started_at = None; STATE.game_pid = None; STATE.game_hwnd = None; STATE.embedded_in_launcher = False; STATE.telemetry["window_rect"] = None
        if job_alive:
            STATE.status = "BUILDING"
            STATE.job_kind = STATE.job_kind if STATE.job_kind and STATE.job_kind != "game" else "job"
        else:
            STATE.status = "READY"; STATE.job_kind = ""
        status_now, kind_now = STATE.status, STATE.job_kind
    STATE.broadcast("status", {"status": status_now, "job_kind": kind_now})
    return {"ok": True, "killed": killed, "job_running": job_alive}


def cancel_background_job() -> dict[str, Any]:
    """Cancel the running build/clone/warm job without touching the game session."""
    with STATE.lock:
        proc = STATE.job_proc
        if not proc or proc.poll() is not None:
            return {"ok": False, "error": "No background job is running."}
        kind = STATE.job_kind
        flag = getattr(STATE, "prebuild_cancel", None)
        if isinstance(flag, dict):
            flag["stop"] = True
        try:
            playability.kill_process_tree(proc.pid)
        except Exception as exc:
            return {"ok": False, "error": f"Failed to cancel job: {exc}"}
        game_alive = bool(STATE.game_proc and STATE.game_proc.poll() is None)
        STATE.status = "RUNNING" if game_alive else "READY"
        STATE.job_kind = "game" if game_alive else ""
        status_now = STATE.status
    STATE.append_log(f"[job:{kind or 'job'}] Cancelled by user.")
    STATE.broadcast("status", {"status": status_now, "job_kind": STATE.job_kind})
    return {"ok": True, "cancelled": kind or "job"}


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
        try:
            STATE.job_proc = subprocess.Popen(cmd, cwd=str(cwd), env=proc_env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, errors="replace", creationflags=_no_win_flag(), start_new_session=(os.name != "nt"))
        except Exception as exc:
            STATE.job_proc = None
            game_alive = bool(STATE.game_proc and STATE.game_proc.poll() is None)
            STATE.status = "RUNNING" if game_alive else "READY"
            STATE.job_kind = "game" if game_alive else ""
            if not game_alive:
                STATE.started_at = None
            err = f"Failed to start {kind} job ({cmd[0] if cmd else '?'}): {exc}"
            STATE.append_log(f"[job:{kind}] {err}")
            STATE.broadcast("status", {"status": STATE.status, "job_kind": STATE.job_kind})
            return {"ok": False, "error": err}

    def _pump() -> None:
        proc = STATE.job_proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            STATE.append_log(line)
        rc = proc.wait()
        with STATE.lock:
            game_alive = STATE.game_proc is not None and STATE.game_proc.poll() is None
            STATE.status = "RUNNING" if game_alive else "READY"
            STATE.job_kind = "game" if game_alive else ""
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
    if "xcl" in slug.lower() or _license_is_gpl2_only(lic):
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
        elif tier == "tracked" or slug in {"Marvisak/VIctory", "stellarr-studio/kelvaroq", "PastiiJay/klbf-lab", "trustno1-coder/VIctory-NVIDIA", "DexNom/VIctory", "fxceless/victory-fork"}:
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


REPO_HISTORY_PATH = CACHE_DIR / "repo_history.jsonl"
REPO_HISTORY_KEEP_DAYS = 120
RISING_MIN_STARS = 10
_REPO_HISTORY_LOCK = threading.Lock()


def load_repo_history() -> dict[str, list[dict[str, Any]]]:
    """Return ``{repo_lower: [snapshot, ...]}`` sorted oldest -> newest."""
    out: dict[str, list[dict[str, Any]]] = {}
    try:
        with _REPO_HISTORY_LOCK:
            raw = REPO_HISTORY_PATH.read_text(encoding="utf-8") if REPO_HISTORY_PATH.is_file() else ""
    except OSError:
        raw = ""
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except Exception:
            continue
        if isinstance(row, dict) and row.get("repo") and row.get("date"):
            out.setdefault(str(row["repo"]).lower(), []).append(row)
    for rows in out.values():
        rows.sort(key=lambda r: str(r.get("date")))
    return out


def record_repo_snapshots(rows: list[dict[str, Any]]) -> int:
    """Upsert today's snapshot (date, stars, forks, commits7d, pushed_at) per repo; keep 120 days."""
    today = time.strftime("%Y-%m-%d")
    cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - REPO_HISTORY_KEEP_DAYS * 86400))
    fresh: dict[tuple[str, str], dict[str, Any]] = {}
    for item in rows:
        repo = str(item.get("repo") or "").strip()
        stars = int(_num(item.get("stars")))
        if "/" not in repo or stars <= 0:
            continue
        fresh[(repo.lower(), today)] = {
            "repo": repo,
            "date": today,
            "stars": stars,
            "forks": int(_num(item.get("forks"))),
            "commits7d": int(_num(item.get("commits7d"))),
            "pushed_at": str(item.get("pushed_at") or "")[:19],
        }
    if not fresh:
        return 0
    with _REPO_HISTORY_LOCK:
        merged: dict[tuple[str, str], dict[str, Any]] = {}
        try:
            raw = REPO_HISTORY_PATH.read_text(encoding="utf-8") if REPO_HISTORY_PATH.is_file() else ""
        except OSError:
            raw = ""
        for line in raw.splitlines():
            try:
                row = json.loads(line)
            except Exception:
                continue
            if not isinstance(row, dict) or not row.get("repo") or str(row.get("date") or "") < cutoff:
                continue
            merged[(str(row["repo"]).lower(), str(row["date"]))] = row
        for key, row in fresh.items():
            prev = merged.get(key)
            if prev:
                # keep the best-known numbers for the day (sources differ in freshness)
                row = {**row, "stars": max(row["stars"], int(_num(prev.get("stars")))), "forks": max(row["forks"], int(_num(prev.get("forks")))),
                       "commits7d": max(row["commits7d"], int(_num(prev.get("commits7d"))))}
            merged[key] = row
        body = "".join(json.dumps(r, separators=(",", ":")) + "\n" for _, r in sorted(merged.items(), key=lambda kv: (kv[0][1], kv[0][0])))
        try:
            updater._atomic_write_bytes(REPO_HISTORY_PATH, body.encode("utf-8"))
        except OSError:
            return 0
    return len(fresh)


def compute_repo_growth(item: dict[str, Any], history: dict[str, list[dict[str, Any]]] | None) -> tuple[float, float]:
    """Return ``(stars_per_day_7d, rising_score)`` from stored daily snapshots."""
    stars_now = int(_num(item.get("stars")))
    rows = (history or {}).get(str(item.get("repo") or "").lower()) or []
    today = time.strftime("%Y-%m-%d")
    week_ago = time.strftime("%Y-%m-%d", time.localtime(time.time() - 7 * 86400))
    past = [r for r in rows if week_ago <= str(r.get("date")) < today]
    if not past:
        return 0.0, 0.0
    oldest = past[0]
    try:
        days = max(1.0, (time.mktime(time.strptime(today, "%Y-%m-%d")) - time.mktime(time.strptime(str(oldest["date"]), "%Y-%m-%d"))) / 86400.0)
    except (ValueError, OverflowError):
        return 0.0, 0.0
    stars_then = int(_num(oldest.get("stars")))
    spd = round((stars_now - stars_then) / days, 2)
    if stars_now < RISING_MIN_STARS or spd <= 0:
        return spd, 0.0
    rel_pct = 100.0 * spd / max(stars_then, RISING_MIN_STARS)
    commits7d = int(_num(item.get("commits7d")))
    velocity = 0.5 + 0.5 * min(1.0, commits7d / 20.0)
    rising = (math.log2(1.0 + spd) * 12.0 + min(40.0, rel_pct * 4.0)) * velocity
    return spd, round(min(100.0, rising), 1)


def score_discovered_repo(item: dict[str, Any], query: str = "", history: dict[str, list[dict[str, Any]]] | None = None) -> dict[str, Any]:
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

    spd, rising = compute_repo_growth(item, history)
    item["stars_per_day_7d"] = spd
    item["rising_score"] = rising
    if rising > 0:
        reasons.insert(0, f"Rising +{spd:g}★/day")
    item["firewall_ok"] = item.get("combinable") is not False and license_compat_verdict(str(item.get("license") or ""))[0]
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
    return {"ok": True, "curated": STATE.config.get("tracked_repos", []), "grouped": by_cat, "community": community_catalog_rows()}


def discover_repos(query: str = "", vendor_filter: str = "all", category_filter: str = "all", include_forks: bool = True, include_portwatch: bool = True, sort: str = "score") -> dict[str, Any]:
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

    # 1b. Accepted community submissions (community/repos.json); curated entries win.
    for crow in community_catalog_rows():
        _upsert(crow["repo"], {
            "repo": crow["repo"], "tag": crow.get("tag", ""), "category": crow.get("category", ""),
            "vendor": crow.get("vendor", ""), "license": crow.get("license", "") or "NOASSERTION",
            "combinable": bool(crow.get("combinable")), "firewall": crow.get("firewall", "REVIEW"),
            "source": "Community List", "description": crow.get("note", ""), "community": True,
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
        gh_queries.append("Victory-United OR klbf-lab OR d3d12_xs OR rdna2 shader")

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
                spdx = (it.get("license") or {}).get("spdx_id") or "NOASSERTION"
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
                    spdx = (it.get("license") or {}).get("spdx_id") or "NOASSERTION"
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

    record_repo_snapshots(list(merged.values()))
    history = load_repo_history()
    results = [score_discovered_repo(item, clean_q, history) for item in merged.values()]
    if vendor_filter and vendor_filter != "all":
        results = [r for r in results if r.get("vendor") == vendor_filter]
    if category_filter and category_filter != "all":
        results = [r for r in results if r.get("category") == category_filter]
    if clean_q:
        toks = [t for t in clean_q.lower().split() if len(t) >= 2]
        filtered = [r for r in results if any(t in f"{r.get('repo','')} {r.get('tag','')} {r.get('description','')} {r.get('source','')}".lower() for t in toks)]
        if filtered:
            results = filtered

    sort_key = (sort or "score").strip().lower()
    if sort_key == "rising":
        results.sort(key=lambda r: (r.get("rising_score", 0), r.get("stars_per_day_7d", 0), r.get("score", 0)), reverse=True)
    else:
        sort_key = "score"
        results.sort(key=lambda r: (r.get("score", 0), r.get("stars", 0)), reverse=True)
    return {
        "ok": True,
        "sort": sort_key,
        "history_days": len({row.get("date") for rows in history.values() for row in rows}),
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
                                lu = check_launcher_update_serialized()
                                with STATE.lock:
                                    STATE.launcher_update_info = lu
                                    ready_now = STATE.status == "READY"
                                STATE.broadcast("launcher_update", lu)
                                # Auto-apply only for ZIP/release installs; git checkouts are
                                # developer trees and are never updated behind the user's back.
                                if (
                                    lu.get("update_available")
                                    and lu.get("mode") != "git"
                                    and auto_apply
                                    and not lu.get("needs_upstream_config")
                                    and ready_now
                                ):
                                    STATE.append_log(
                                        f"[self-update] Auto-applying ViceDeck update ({lu.get('remote_sha') or lu.get('tag_name') or 'latest'})..."
                                    )
                                    run_guarded_update("self-update", {"restart": True})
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
        efforts_by_repo: dict[str, dict[str, Any]] = {}

        # 1. Sense PortWatch tracker changes + latest pushedAt timestamps
        try:
            pw = fetch_portwatch_tracker(timeout=7)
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
        living_before = {k: str((v or {}).get("sha") or "") for k, v in repo_base.items()}
        rate_limited = False
        gh_checked = 0
        tracked_list = STATE.config.get("tracked_repos", [])
        local_rt_by_upstream = {str(r.get("upstream", "")).lower(): r for r in STATE.config.get("runtimes", []) if r.get("upstream")}
        snapshot_rows: list[dict[str, Any]] = []
        with STATE.lock:
            ws_stats = {str(r.get("repo", "")).lower(): r for r in (STATE.workshop_cache or []) if isinstance(r, dict)}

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
            # Without a token, keep most of the 60/hour anonymous quota free for runtime downloads
            # and launcher update checks: fewer repos per cycle, and stop when the quota runs low.
            _rl = updater.get_rate_limit_status()
            _cap = 10 if "Authorization" in headers else 4
            if isinstance(_rl.get("remaining"), int) and _rl["remaining"] < 15 and _rl.get("reset_in_s", 0) > 0:
                rate_limited = True
            if not rate_limited and gh_checked < _cap:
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
                fw_ok = bool(tr.get("combinable", True)) and license_compat_verdict(str(tr.get("license") or ""))[0]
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
            snap_stars = int(_num((pw_eff or {}).get("stars"))) or int(_num(ws_stats.get(k, {}).get("stars")))
            if snap_stars > 0:
                snapshot_rows.append({
                    "repo": slug,
                    "stars": snap_stars,
                    "forks": int(_num((pw_eff or {}).get("forks"))) or int(_num(ws_stats.get(k, {}).get("forks"))),
                    "commits7d": commits7d or int(_num(ws_stats.get(k, {}).get("commits7d"))),
                    "pushed_at": latest_pushed,
                })

        try:
            record_repo_snapshots(snapshot_rows)
        except Exception:
            pass
        try:
            _living_megafork_sensor_hook(self, living_before, repo_base)
        except Exception:
            pass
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
                    r_out = start_background_job(f"clone:{safe}", ["git", "clone", "--filter=blob:none", f"https://github.com/{slug}.git", str(dest)], dest.parent)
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
            if r0.get("status") in ("blocked", "error", "conflict", "unrelated"):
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


_VICTORY_RUNTIME_DEFAULTS: dict[str, Any] = {
    "exe_candidates": ["target/release/victory.exe", "target/release/victory"],
    "launch_template": ["{runtime_exe}", "run", "--console", "{console_profile}", "--execute", "{game_exe}"],
    "env_prefix": "VICTORY_",
    "build_profile": "release",
    "build_args": ["--locked", "--release"],
    "exe_rel": "target/release/victory.exe",
    "supports_warm_cache": True,
}


def _ensure_full_history(repo_dir: Path, remote: str = "origin") -> tuple[bool, str]:
    """Convert a shallow clone into a full-history one (blobs may stay lazy in partial clones)."""
    rc, out = _run_git(repo_dir, ["rev-parse", "--is-shallow-repository"], timeout=5)
    if rc == 0 and out.strip() == "true":
        rc_u, out_u = _run_git(repo_dir, ["fetch", "--unshallow", remote], timeout=300)
        return rc_u == 0, out_u
    return True, ""


def _git_identity_args(repo_dir: Path) -> list[str]:
    """``-c user.name/-c user.email`` fallbacks so merges/commits work on a fresh machine."""
    rc, out = _run_git(repo_dir, ["config", "user.email"], timeout=5)
    if rc == 0 and out.strip():
        return []
    return ["-c", "user.name=ViceDeck", "-c", "user.email=vicedeck@localhost"]


def _detect_default_branch(repo_dir: Path, remote: str = "origin") -> str:
    """Return the remote's default branch name (e.g. 'main')."""
    rc, out = _run_git(repo_dir, ["symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD"], timeout=5)
    if rc != 0:
        _run_git(repo_dir, ["remote", "set-head", remote, "--auto"], timeout=30)
        rc, out = _run_git(repo_dir, ["symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD"], timeout=5)
    if rc == 0 and out.strip().startswith(f"{remote}/"):
        return out.strip()[len(remote) + 1:]
    rc, out = _run_git(repo_dir, ["remote", "show", remote], timeout=30)
    if rc == 0:
        m = re.search(r"HEAD branch:\s*(\S+)", out)
        if m and m.group(1) != "(unknown)":
            return m.group(1)
    for cand in ("main", "master"):
        if _run_git(repo_dir, ["rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{cand}"], timeout=5)[0] == 0:
            return cand
    return "main"


def _megafork_runtime_template(base: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Find the configured runtime whose upstream is *base*; return (runtime, derived fields)."""
    base_key = (_normalize_upstream_slug(base) or base).strip().lower()
    base_rt = next(
        (r for r in STATE.config.get("runtimes", []) if (_normalize_upstream_slug(str(r.get("upstream") or "")) or str(r.get("upstream") or "")).strip().lower() == base_key and base_key),
        None,
    )
    derived = {k: (list(v) if isinstance(v, list) else v) for k, v in _VICTORY_RUNTIME_DEFAULTS.items()}
    if base_rt is None:
        return None, derived
    for key in ("launch_template", "env_prefix", "build_args", "build_profile", "supports_warm_cache", "family"):
        if base_rt.get(key) not in (None, "", []):
            val = base_rt[key]
            derived[key] = list(val) if isinstance(val, list) else val
    base_repo_path = str(base_rt.get("repo_path") or "").rstrip("/")
    cands: list[str] = [str(c) for c in (base_rt.get("exe_candidates") or []) if str(c).strip()]
    exe_rel = ""
    exe_path = str(base_rt.get("exe_path") or "")
    if exe_path and base_repo_path and exe_path.startswith(base_repo_path + "/"):
        exe_rel = exe_path[len(base_repo_path) + 1:]
    if exe_rel:
        derived["exe_rel"] = exe_rel
        if exe_rel not in cands:
            cands.insert(0, exe_rel)
    elif cands:
        derived["exe_rel"] = cands[0]
    if cands:
        derived["exe_candidates"] = cands
    return base_rt, derived


def build_megafork(name: str, base_repo: str, source_repos: list[str], vendor: str = "cross", auto_build: bool = False, dry_run: bool = False) -> dict[str, Any]:
    clean_name = name.strip() or "My Custom MegaFork"
    slug = re.sub(r"[^a-z0-9_-]+", "-", clean_name.lower()).strip("-") or f"megafork-{int(time.time())}"
    base = base_repo.strip() or "Marvisak/VIctory"
    if "/" not in base and not Path(base).exists():
        return {"ok": False, "error": "Base repository must be owner/repo format."}

    base_rt, rt_fields = _megafork_runtime_template(base)
    target_license = "GPL-3.0-or-later"
    base_entry = next((r for r in STATE.config.get("tracked_repos", []) if str(r.get("repo", "")).lower() == base.lower()), None)
    base_lic, _base_origin = resolve_repo_license(base, str((base_rt or {}).get("license") or (base_entry or {}).get("license") or ""))
    base_fw_ok, base_fw_reason = license_compat_verdict(base_lic, target_license)
    if (base_rt or {}).get("standalone_only"):
        base_fw_ok, base_fw_reason = False, "Base runtime is standalone-only."
    if not base_fw_ok:
        return {"ok": False, "error": f"Base repo {base} blocked by License Firewall: {base_fw_reason}"}
    if _license_is_agpl(base_lic):
        target_license = str(base_lic)

    audit_report: list[dict[str, str]] = []
    allowed_sources: list[str] = []
    for s in source_repos:
        s_clean = str(s).strip()
        if not s_clean or s_clean.lower() == base.lower():
            continue
        fw_ok, fw_reason = check_license_firewall("", s_clean, target_license=target_license)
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
            "base_runtime_id": (base_rt or {}).get("id", ""),
            "branch": branch_name,
            "repo_path": rel_repo_path,
            "report": audit_report,
            "message": f"Dry-run MegaFork plan: base {base} + {len(allowed_sources)} firewall-approved fork(s).",
        }

    # Real local git clone & merge pipeline (full history, blobs fetched on demand)
    try:
        repo_dir.parent.mkdir(parents=True, exist_ok=True)
        base_url = f"https://github.com/{base}.git" if not base.startswith(("http://", "https://", "file://")) and not Path(base).exists() else base
        if not (repo_dir / ".git").exists():
            rc_c, out_c = _run_git(repo_dir.parent, ["clone", "--filter=blob:none", "--no-checkout", base_url, str(repo_dir)], timeout=600)
            if rc_c != 0:
                return {"ok": False, "error": f"Failed to clone base repo {base}: {out_c[:220]}"}
        else:
            ok_u, out_u = _ensure_full_history(repo_dir)
            if not ok_u:
                return {"ok": False, "error": f"Failed to unshallow existing MegaFork clone: {out_u[:200]}"}
            rc_fo, out_fo = _run_git(repo_dir, ["fetch", "origin", "--prune"], timeout=300)
            if rc_fo != 0:
                return {"ok": False, "error": f"Failed to fetch base repo {base}: {out_fo[:200]}"}

        default_branch = _detect_default_branch(repo_dir)
        # Always rebuild from a fresh base so re-runs don't stack onto an old MegaFork branch.
        rc_b, out_b = _run_git(repo_dir, ["checkout", "-B", branch_name, f"origin/{default_branch}"], timeout=300)
        if rc_b != 0:
            return {"ok": False, "error": f"Failed to reset branch {branch_name} to origin/{default_branch}: {out_b[:200]}"}

        for s_slug in allowed_sources:
            r_name = re.sub(r"[^A-Za-z0-9_-]+", "-", s_slug.lower()).strip("-")[:60] or "donor"
            s_url = f"https://github.com/{s_slug}.git" if not s_slug.startswith(("http://", "https://", "file://")) and not Path(s_slug).exists() else s_slug
            rems = _run_git(repo_dir, ["remote"])[1].splitlines()
            if r_name not in rems:
                _run_git(repo_dir, ["remote", "add", r_name, s_url])
            else:
                _run_git(repo_dir, ["remote", "set-url", r_name, s_url])
            rc_f, out_f = 1, ""
            for donor_ref in ("HEAD", "main", "master"):
                rc_f, out_f = _run_git(repo_dir, ["fetch", r_name, donor_ref, "--no-tags"], timeout=600)
                if rc_f == 0:
                    break
            if rc_f != 0:
                audit_report.append({"repo": s_slug, "status": "fetch_error", "detail": out_f[:140]})
                continue
            if _run_git(repo_dir, ["merge-base", "HEAD", "FETCH_HEAD"], timeout=60)[0] != 0:
                audit_report.append({"repo": s_slug, "status": "unrelated", "detail": "No common history with the base: different code family; combine at runtime level instead."})
                continue
            rc_m, out_m = _run_git(repo_dir, [*_git_identity_args(repo_dir), "merge", "--no-ff", "--no-edit", "-m", f"MegaFork merge {s_slug} via ViceDeck", "FETCH_HEAD"], timeout=300)
            if rc_m != 0:
                _run_git(repo_dir, ["merge", "--abort"])
                conflict_hint = next((ln for ln in out_m.splitlines() if "CONFLICT" in ln), "") or (out_m.splitlines()[-1] if out_m else "")
                audit_report.append({"repo": s_slug, "status": "conflict", "detail": f"Merge failed and was rolled back cleanly. {conflict_hint[:140]}".strip()})
            else:
                audit_report.append({"repo": s_slug, "status": "merged", "detail": out_m.splitlines()[0] if out_m else "Merged cleanly."})

        manifest = {
            "name": clean_name,
            "base_repo": base,
            "base_branch": default_branch,
            "base_runtime_id": (base_rt or {}).get("id", ""),
            "family": rt_fields.get("family", ""),
            "vendor": vendor,
            "branch": branch_name,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "report": audit_report,
        }
        (repo_dir / "VICEDECK_MEGAFORK.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        git_info_exclude = repo_dir / ".git" / "info" / "exclude"
        try:
            excl = git_info_exclude.read_text(encoding="utf-8") if git_info_exclude.is_file() else ""
            if "VICEDECK_MEGAFORK.json" not in excl:
                git_info_exclude.parent.mkdir(parents=True, exist_ok=True)
                git_info_exclude.write_text(excl + ("\n" if excl and not excl.endswith("\n") else "") + "VICEDECK_MEGAFORK.json\n", encoding="utf-8")
        except OSError:
            pass

        rt_id = f"megafork_{slug.replace('-', '_')}"
        merged_cnt = sum(1 for r in audit_report if r.get("status") == "merged")
        new_rt = {
            "id": rt_id,
            "name": clean_name,
            "vendor": vendor or (base_rt or {}).get("vendor") or "cross",
            "repo_path": rel_repo_path,
            "branch": branch_name,
            "upstream": base,
            "license": target_license,
            "standalone_only": False,
            "exe_path": f"{rel_repo_path}/{rt_fields['exe_rel']}",
            "exe_candidates": rt_fields["exe_candidates"],
            "launch_template": rt_fields["launch_template"],
            "env_prefix": rt_fields["env_prefix"],
            "cache_dir": rel_cache_path,
            "build_profile": rt_fields["build_profile"],
            "build_args": rt_fields["build_args"],
            "supports_warm_cache": bool(rt_fields.get("supports_warm_cache", True)),
            "notes": f"Custom MegaFork built from {base} ({default_branch}) + {merged_cnt} merged fork(s).",
        }
        if base_rt is not None:
            new_rt["base_runtime_id"] = base_rt.get("id", "")
        if rt_fields.get("family"):
            new_rt["family"] = rt_fields["family"]
        with STATE.lock:
            rts = [r for r in STATE.config.get("runtimes", []) if r.get("id") != rt_id]
            rts.insert(0, new_rt)
            STATE.config["runtimes"] = rts
            STATE.config["active_runtime"] = rt_id
            STATE.save_config()

        if auto_build and (repo_dir / "Cargo.toml").is_file():
            start_background_job(f"build:{rt_id}", ["cargo", "build", *new_rt["build_args"]], repo_dir)

        msg = f"Created & activated MegaFork '{clean_name}' on branch {branch_name} (base {base}@{default_branch}, {merged_cnt} fork(s) merged)."
        STATE.append_log(f"[megafork] {msg}")
        return {"ok": True, "dry_run": False, "runtime_id": rt_id, "branch": branch_name, "repo_path": str(repo_dir), "report": audit_report, "message": msg, "state": STATE.snapshot()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# --- Living ViceDeck MegaFork (megafork/vicedeck-living.json) --------------------------------
_LIVING_LAST: dict[str, dict[str, Any]] = {}
_LIVING_LOCK = threading.Lock()
_LIVING_BUSY: set[str] = set()


def _living_settings() -> dict[str, Any]:
    raw = STATE.config.get("megafork_living")
    return dict(raw) if isinstance(raw, dict) else {}


def get_living_megafork_recipe(recipe_path: str | None = None) -> dict[str, Any]:
    """Load + validate the living recipe against the current config (no network, no git)."""
    try:
        recipe, path = megafork_recipe.load_recipe(ROOT, recipe_path)
    except megafork_recipe.RecipeError as exc:
        return {"ok": False, "error": str(exc)}
    validation = megafork_recipe.validate_recipe(recipe, STATE.config.get("tracked_repos", []), license_compat_verdict)
    try:
        rel = path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        rel = str(path)
    with _LIVING_LOCK:
        last = {k: dict(v) for k, v in _LIVING_LAST.items()}
        busy = sorted(_LIVING_BUSY)
    return {
        "ok": True,
        "recipe": recipe,
        "path": rel,
        "validation": validation,
        "settings": {"auto_refresh": bool(_living_settings().get("auto_refresh", False))},
        "last": last,
        "busy": busy,
        "launcher_upstream": str(STATE.config.get("launcher_upstream") or ""),
    }


def build_living_megafork(family: str, dry_run: bool = True, vendor: str = "", auto_build: bool = False, recipe_path: str | None = None) -> dict[str, Any]:
    """Build (or dry-run) one family stack of the living recipe through ``build_megafork``."""
    fam = str(family or "").strip().lower()
    try:
        recipe, _path = megafork_recipe.load_recipe(ROOT, recipe_path)
    except megafork_recipe.RecipeError as exc:
        return {"ok": False, "error": str(exc)}
    plan = megafork_recipe.stack_plan(recipe, fam, STATE.config.get("tracked_repos", []), license_compat_verdict, vendor=vendor)
    if not plan.get("ok"):
        return plan
    with _LIVING_LOCK:
        if fam in _LIVING_BUSY:
            return {"ok": False, "error": f"A living MegaFork run for '{fam}' is already in progress."}
        _LIVING_BUSY.add(fam)
    try:
        stack = plan["stack"]
        res = build_megafork(plan["name"], plan["base_repo"], plan["candidates"], plan["vendor"], bool(auto_build) and not dry_run, bool(dry_run))
        donors = megafork_recipe.merge_reports(plan, list(res.get("report") or []))
        if res.get("ok") and not dry_run and res.get("runtime_id"):
            # Carry the recipe's runtime fields onto the runtime build_megafork just created.
            with STATE.lock:
                rt = next((r for r in STATE.config.get("runtimes", []) if r.get("id") == res["runtime_id"]), None)
                if rt is not None:
                    rel_repo = str(rt.get("repo_path") or "").rstrip("/")
                    cands = [str(c) for c in stack.get("exe_candidates") or [] if str(c).strip()]
                    if cands:
                        rt["exe_candidates"] = cands
                        rt["exe_path"] = f"{rel_repo}/{cands[0]}"
                    for key in ("launch_template", "env_prefix", "display_flags"):
                        if key in stack:
                            rt[key] = stack[key]
                    rt["family"] = fam
                    rt["living_recipe"] = {"id": recipe.get("id", ""), "version": recipe.get("version", ""), "family": fam}
                    if isinstance((stack.get("build") or {}).get("args"), list):
                        rt["build_args"] = list(stack["build"]["args"])
                    STATE.save_config()
        counts: dict[str, int] = {}
        for d in donors:
            counts[d["status"]] = counts.get(d["status"], 0) + 1
        summary = {
            "family": fam,
            "dry_run": bool(dry_run),
            "ok": bool(res.get("ok")),
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "counts": counts,
            "donors": donors,
            "error": res.get("error", ""),
            "recipe_version": recipe.get("version", ""),
        }
        with _LIVING_LOCK:
            _LIVING_LAST[fam] = summary
        out = {k: v for k, v in res.items() if k != "state"}
        out.update({"family": fam, "base_repo": plan["base_repo"], "donors": donors, "counts": counts, "recipe_version": recipe.get("version", "")})
        if "state" in res:
            out["state"] = res["state"]
        STATE.append_log(f"[living-megafork] {fam} {'dry-run' if dry_run else 'build'}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
        return out
    finally:
        with _LIVING_LOCK:
            _LIVING_BUSY.discard(fam)


def set_living_megafork_settings(body: dict[str, Any]) -> dict[str, Any]:
    with STATE.lock:
        cur = _living_settings()
        if "auto_refresh" in body:
            cur["auto_refresh"] = bool(body.get("auto_refresh"))
        STATE.config["megafork_living"] = cur
        STATE.save_config()
    return {"ok": True, "settings": {"auto_refresh": bool(cur.get("auto_refresh", False))}}


def _living_megafork_sensor_hook(sensor: Any, before: dict[str, str], after: dict[str, Any]) -> None:
    """UpdateSensor hook: when a base/donor sha moved and auto-refresh is on, dry-run that stack."""
    if not _living_settings().get("auto_refresh"):
        return
    moved = {k: str((v or {}).get("sha") or "") for k, v in after.items() if before.get(k) and str((v or {}).get("sha") or "") and before.get(k) != str((v or {}).get("sha") or "")}
    if not moved:
        return
    try:
        recipe, _p = megafork_recipe.load_recipe(ROOT)
    except megafork_recipe.RecipeError:
        return
    for fam, repos in megafork_recipe.stack_repos(recipe).items():
        hits = sorted(r for r in repos if r in moved)
        if not hits:
            continue

        def _run(fam: str = fam, hits: list[str] = hits) -> None:
            res = build_living_megafork(fam, dry_run=True)
            counts = res.get("counts") or {}
            subject = f"Living MegaFork ({fam}): {', '.join(hits)[:70]} moved; dry-run " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or res.get("error", "failed"))
            if sensor._upsert_update({
                "id": uuid.uuid4().hex[:8],
                "repo": f"living-megafork/{fam}",
                "source": "Living MegaFork",
                "vendor": "cross",
                "category": "megafork",
                "sha": "-".join(moved[h][:7] for h in hits)[:40],
                "subject": subject[:160],
                "pushed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "commits7d": 0,
                "firewall_ok": bool(res.get("ok")),
                "status": "new",
            }):
                sensor._save()
                STATE.broadcast("updates_found", sensor.status_payload())

        threading.Thread(target=_run, daemon=True).start()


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
        if not license_compat_verdict(row["license"])[0] or row["vendor"] == "standalone":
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
                if not license_compat_verdict(spdx)[0]:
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


PROTECTED_USER_PATHS = {"config.json", "config.json.bak", "workspace", ".vicedeck.local.json", "chat_store.json", "approvals.json", "update_state.json", "logs", ".git"}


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
    elif re.match(r"^(?:[a-z][a-z0-9+.-]*://|git@)", txt, re.IGNORECASE):
        return txt  # non-GitHub git URL (file://, self-hosted): keep as-is, including .git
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
    feed = str(STATE.config.get("launcher_update_feed") or "").strip()
    if feed and not (ROOT / ".git").exists():
        return _check_feed_update(feed)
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
        if not local_sha:
            # Fresh release install: build_release.py stamps the source commit
            # into release-manifest.json, so the first check is not a false "update ready".
            try:
                rm = json.loads((ROOT / "release-manifest.json").read_text(encoding="utf-8"))
                cand = str(rm.get("commit") or "").strip() if isinstance(rm, dict) else ""
                if re.fullmatch(r"[0-9a-fA-F]{40}", cand):
                    local_sha = cand.lower()
            except Exception:
                pass

    remote_sha, remote_subj, remote_date, check_err = "", "", "", ""
    tag_name, zip_url = "", ""
    sha256_url, release_notes = "", ""
    changelog: list[dict[str, Any]] = []
    etag_cache = CACHE_DIR / "github_etag_cache.json"
    gh_headers = _github_headers()

    if not upstream:
        check_err = "Standalone local mode (no upstream repo linked yet). Paste your ViceDeck GitHub owner/repo (or URL) above when published, or install a Local Update ZIP."
    elif not re.match(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$", upstream):
        # Non-GitHub git URL (file://, self-hosted): ask the remote directly.
        try:
            rc_ls, out_ls = _run_git(ROOT if is_git else APP_DIR, ["ls-remote", upstream, f"refs/heads/{branch}"], timeout=30)
        except Exception as exc:
            rc_ls, out_ls = 1, str(exc)
        if rc_ls == 0 and out_ls.strip():
            remote_sha = out_ls.split()[0]
        else:
            check_err = f"Could not query {upstream} ({branch}): {out_ls[:120]}"
    else:
        try:
            rel_info = updater.check_release_channel(upstream, channel, branch, gh_headers, etag_cache)
            remote_sha = str(rel_info.get("remote_sha") or "")
            remote_subj = _sanitize_tracker_text(str(rel_info.get("subject") or ""))[:100]
            remote_date = str(rel_info.get("date") or "")
            tag_name = str(rel_info.get("tag_name") or "")
            zip_url = str(rel_info.get("zip_url") or "")
            sha256_url = str(rel_info.get("sha256_url") or "")
            release_notes = _sanitize_tracker_text(str(rel_info.get("release_notes") or ""))[:2000]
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
        local_tag = str(STATE.config.get("launcher_release_tag") or installed_launcher_version() or "").strip().lstrip("v")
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
        "sha256_url": sha256_url,
        "release_notes": release_notes,
        "local_version": installed_launcher_version(),
        "remote_version": tag_name.strip().lstrip("v"),
        "files_changed": None,
        "mode": "git" if is_git else "zip",
        "needs_upstream_config": needs_cfg,
        "local_sha": local_sha[:10] if local_sha else ("zip-install" if not is_git else ""),
        "remote_sha": remote_sha[:10] if remote_sha else "",
        "remote_subject": remote_subj,
        "remote_date": remote_date,
        "update_available": update_avail,
        "changelog": changelog,
        "backups": updater.list_update_backups(ROOT),
        "git_rollback": updater.read_git_update(ROOT) if is_git else None,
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

        # Relaunch through the window host's watchdog (no window) so a broken update is
        # health-checked and rolled back exactly like a normal start.
        relaunch_argv: list[str] = ["--port", str(STATE.port or 18420)]
        if DEV_MODE or "--dev" in filtered_argv:
            relaunch_argv.append("--dev")
        watchdog = APP_DIR / "vicedeck_window.py"
        if watchdog.is_file():
            cmd = [sys.executable, str(watchdog), "--server-only", *relaunch_argv, "--wait-pid", str(os.getpid())]
        else:
            cmd = [sys.executable, str(APP_DIR / "server.py"), *filtered_argv, "--wait-pid", str(os.getpid())]
        try:
            popen_kwargs: dict[str, Any] = {"cwd": str(ROOT)}
            if os.name == "nt":
                popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | _no_win_flag()
            else:
                popen_kwargs["start_new_session"] = True
            subprocess.Popen(cmd, **popen_kwargs)
        except Exception:
            pass
        os._exit(0)

    # Non-daemon: when shutdown() makes serve_forever() return, main() must not exit the
    # interpreter before this thread has spawned the replacement process.
    threading.Thread(target=_restart_soon, name="ViceDeck-Restart", daemon=False).start()


def apply_launcher_zip_upload(filename: str, content_b64: str, restart: bool = True, expected_sha: str = "") -> dict[str, Any]:
    if not content_b64:
        return {"ok": False, "error": "Missing update ZIP payload."}
    try:
        raw_bytes = base64.b64decode(content_b64)
        _update_progress("verifying", message=f"Verifying {filename}…")
        verify_err, verify_info = verify_update_payload(raw_bytes, filename, expected_sha=expected_sha)
        if verify_err:
            return {"ok": False, "error": verify_err, "verification": verify_info}
        _update_progress("verifying", verification=verify_info)
        apply_res = updater.stage_and_apply_zip_update(raw_bytes, ROOT, PROTECTED_USER_PATHS, progress=_update_progress)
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
        "files_count": len(updated_files),
        "verification": verify_info,
        "updated_files": updated_files[:30],
        "message": f"Applied {len(updated_files)} file(s) from {filename}. {'Restarting ViceDeck...' if restart else 'Ready.'}",
    }


def apply_launcher_self_update(upstream_ovr: str = "", branch_ovr: str = "", restart: bool = True, dry_run: bool = False, restart_only: bool = False, channel_ovr: str = "", local_policy: str = "") -> dict[str, Any]:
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

    if (not upstream or upstream.lower() == "vicedeck-community/vicedeck") and not info.get("feed"):
        return {
            "ok": False,
            "needs_upstream_config": True,
            "error": "Standalone local mode (no upstream repo linked yet). Paste your ViceDeck GitHub owner/repo (or URL) above, or use 'Install Local Update ZIP'.",
        }

    updated_files: list[str] = []
    backup_id = ""
    local_out: dict[str, Any] = {}
    if mode == "git":
        is_url = upstream.startswith(("http://", "https://", "file://", "git@", "ssh://"))
        url = f"https://github.com/{upstream}.git" if "/" in upstream and not is_url else upstream
        rc_s, st_out = _run_git(ROOT, ["status", "--porcelain", "--untracked-files=no"], timeout=10)
        if rc_s != 0:
            return {"ok": False, "error": f"git status failed: {st_out[:160]}"}
        local_policy = local_policy.strip().lower() if local_policy.strip().lower() in ("keep", "discard") else ""
        rc_h, old_head = _run_git(ROOT, ["rev-parse", "HEAD"], timeout=5)
        if rc_h != 0 or not re.match(r"^[0-9a-f]{40}$", old_head.strip()):
            return {"ok": False, "error": f"Could not read the current HEAD: {old_head[:120]}"}
        old_head = old_head.strip()
        fetch_ref = f"refs/tags/{info['tag_name']}" if (channel == "release" and info.get("tag_name")) else branch
        _update_progress("downloading", mode="git", message=f"Fetching {upstream} ({fetch_ref})…")
        fetch_args = ["fetch", "--no-tags", url, fetch_ref]
        if _run_git(ROOT, ["rev-parse", "--is-shallow-repository"], timeout=5)[1].strip() == "true":
            fetch_args.insert(1, "--unshallow")  # repair clones made shallow by older versions
        rc_f, out_f = _run_git(ROOT, fetch_args, timeout=300)
        if rc_f != 0:
            low_err = out_f.lower()
            if "repository not found" in low_err or "not found" in low_err:
                return {
                    "ok": False,
                    "needs_upstream_config": True,
                    "error": f"Repository '{upstream}' was not found. Check the owner/repo spelling (or set a PAT for private repos), or use 'Install Local Update ZIP'.",
                }
            return {"ok": False, "error": f"Failed fetching {upstream} ({fetch_ref}): {out_f[:180]}"}
        rc_r, fetched = _run_git(ROOT, ["rev-parse", "FETCH_HEAD"], timeout=5)
        fetched = fetched.strip()
        if rc_r != 0 or not fetched:
            return {"ok": False, "error": "Fetch succeeded but FETCH_HEAD is missing."}
        if fetched == old_head or _run_git(ROOT, ["merge-base", "--is-ancestor", "FETCH_HEAD", "HEAD"], timeout=20)[0] == 0:
            return {
                "ok": True,
                "restarting": False,
                "mode": mode,
                "channel": channel,
                "upstream": upstream,
                "branch": branch,
                "updated_files": [],
                "message": f"Already up to date with {upstream} ({fetch_ref}).",
            }
        _update_progress("verifying", message="Checking the new commits fast-forward cleanly…")
        # Local edits never dead-end the update: sort them, back them up, then decide.
        local = updater.classify_local_changes(ROOT, "FETCH_HEAD", PROTECTED_USER_PATHS)
        if not local.get("ok"):
            return {"ok": False, "error": f"{local.get('error')} Nothing was changed."}
        local_summary = {k: local[k] for k in ("same", "mine", "both")}
        if local["needs_choice"] and not local_policy:
            n_edit = len(local["mine"]) + len(local["both"])
            return {
                "ok": False,
                "needs_choice": True,
                "local_changes": local_summary,
                "error": f"You changed {n_edit} ViceDeck file{'s' if n_edit != 1 else ''} in this folder. Choose Keep my changes and update, or Use the update's files. Either way your files are backed up first. Nothing was changed yet.",
            }
        aside: dict[str, Any] = {}
        if local["entries"]:
            _update_progress("backup", message=f"Backing up {len(local['entries'])} changed file(s)…")
            aside = updater.set_aside_local_changes(ROOT, local)
            if not aside.get("ok"):
                return {"ok": False, "error": aside.get("error") or "Could not back up your changed files. Nothing was changed."}
            STATE.append_log(f"[self-update] Backed up {len(local['entries'])} locally changed file(s) to {aside.get('backup_rel')} (same as update: {len(local['same'])}, kept: {len(local['mine'])}, replaced: {len(local['both'])}).")
        _update_progress("backup", backup_id=f"git:{old_head[:10]}", message=f"Recording rollback point {old_head[:10]}…")
        _update_progress("applying", message="Fast-forwarding your checkout…")
        unrelated = _run_git(ROOT, ["merge-base", "HEAD", "FETCH_HEAD"], timeout=20)[0] != 0
        rc_m, out_m = (1, "unrelated histories") if unrelated else _run_git(ROOT, ["merge", "--ff-only", "FETCH_HEAD"], timeout=60)
        if rc_m != 0 and not unrelated:
            _run_git(ROOT, ["merge", "--abort"], timeout=10)
            if aside:
                updater.restore_local_changes(ROOT, aside, kinds=None)
            return {
                "ok": False,
                "error": f"Your local ViceDeck history has diverged from {upstream} ({fetch_ref}), so a fast-forward update is impossible. No merge was made. Rebase or reset your checkout manually, or install a release ZIP. ({out_m[:120]})",
            }
        if unrelated:
            # A folder that was `git init`-ed from a download shares no history with upstream. Install the
            # fetched commit's files through the ZIP path (backup, syntax check, rollback), then point HEAD
            # at it so later updates fast-forward normally. Nothing is merged; the old HEAD stays in the reflog.
            if aside:
                updater.restore_local_changes(ROOT, aside, kinds=None)
            zbytes = updater._git_bytes(ROOT, ["archive", "--format=zip", "--prefix=vicedeck/", "FETCH_HEAD"], timeout=180)
            if not zbytes:
                return {"ok": False, "error": "Could not package the fetched update. Nothing was changed."}
            try:
                apply_res = updater.stage_and_apply_zip_update(zbytes, ROOT, PROTECTED_USER_PATHS, progress=_update_progress)
            except ValueError as exc:
                return {"ok": False, "error": f"{exc} Nothing was changed."}
            rc_mv, out_mv = _run_git(ROOT, ["reset", "--mixed", "-q", fetched], timeout=60)
            STATE.append_log(f"[self-update] This folder's git history was unrelated to {upstream}; installed {fetched[:10]} as files and moved HEAD from {old_head[:10]} ({'ok' if rc_mv == 0 else out_mv[:80]}).")
            kept_local = updater.restore_local_changes(ROOT, aside, kinds=("mine",)) if aside and local_policy != "discard" else []
            if aside:
                local_summary.update(backup=aside.get("backup_rel", ""), kept=kept_local, replaced=list(local["both"]) + ([] if local_policy != "discard" else list(local["mine"])))
            updated_files = list(apply_res.get("updated_files") or [])
            backup_id = str(apply_res.get("backup_id") or "")
            local_out = local_summary if aside else {}
        else:
            new_head = _run_git(ROOT, ["rev-parse", "HEAD"], timeout=5)[1].strip()
            _, diff_out = _run_git(ROOT, ["diff", "--name-only", old_head, new_head], timeout=20)
            changed = [ln.strip() for ln in diff_out.splitlines() if ln.strip()]
            kept_local: list[str] = []
            if aside and local_policy != "discard":
                kept_local = updater.restore_local_changes(ROOT, aside, kinds=("mine",))
            compile_err = updater.compile_check_files(ROOT, changed + kept_local)
            if compile_err:
                rc_back, out_back = _run_git(ROOT, ["reset", "--keep", old_head], timeout=30)
                back_note = "reverted to the previous version" if rc_back == 0 else f"REVERT FAILED ({out_back[:100]}); run: git reset --keep {old_head[:12]}"
                if aside and rc_back == 0:
                    updater.restore_local_changes(ROOT, aside, kinds=None)
                    back_note += " and put your changed files back"
                return {"ok": False, "error": f"Update failed the Python syntax check ({compile_err[:200]}); {back_note}."}
            if aside:
                local_summary.update(backup=aside.get("backup_rel", ""), kept=kept_local, replaced=list(local["both"]) if local_policy != "discard" else list(local["both"]) + list(local["mine"]))
            updater.record_git_update(ROOT, old_head, new_head, branch)
            try:
                (ROOT / ".update_pending.json").write_text(
                    json.dumps({"mode": "git", "old_head": old_head, "new_head": new_head, "ts": time.time()}),
                    encoding="utf-8",
                )
            except OSError:
                pass
            backup_id = f"git:{old_head[:10]}"
            updated_files = changed[:40] or ["git fast-forward complete"]
            local_out = local_summary if aside else {}
    else:
        zip_url = info.get("zip_url") or f"https://github.com/{upstream}/archive/refs/heads/{branch}.zip"
        feed_zip = str(info.get("feed_zip_path") or "")
        _update_progress("downloading", mode="zip", message=f"Downloading {Path(feed_zip).name if feed_zip else zip_url.rsplit('/', 1)[-1]}…")
        try:
            if feed_zip:
                zbytes = Path(feed_zip).read_bytes()
            else:
                dl_headers = _github_headers() if "github" in zip_url else {"User-Agent": "ViceDeck-Updater"}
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
        _update_progress("verifying", message="Verifying checksums…")
        zip_name = Path(feed_zip).name if feed_zip else zip_url.rsplit("/", 1)[-1]
        verify_err, verify_info = verify_update_payload(
            zbytes, zip_name, str(info.get("sha256_path") or ""), str(info.get("sha256_url") or "")
        )
        if verify_err:
            return {"ok": False, "error": verify_err, "verification": verify_info}
        _update_progress("verifying", verification=verify_info)
        try:
            apply_res = updater.stage_and_apply_zip_update(zbytes, ROOT, PROTECTED_USER_PATHS, progress=_update_progress)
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

    STATE.append_log(f"[self-update] Updated {len(updated_files)} item(s) from {upstream or info.get('feed')}@{branch} ({mode}).")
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
        "files_count": len(updated_files),
        "updated_files": updated_files[:30],
        "local_changes": local_out,
        "message": f"Updated {len(updated_files)} file(s) from {upstream or info.get('feed')}. {'Restarting ViceDeck...' if restart else 'Ready.'}",
    }


# ---------------------------------------------------------------------------
# Restart-to-Update orchestration: one update at a time, persisted stages in
# .update_status.json (so the page can recover after a reload or restart),
# integrity checks for downloaded ZIPs, local update feeds, and the
# "Updated from A to B" / "Rolled back" results surfaced once after restart.
# ---------------------------------------------------------------------------
BOOT_ID = secrets.token_hex(6)
_UPDATE_GUARD_LOCK = threading.Lock()
_UPDATE_BUSY: dict[str, Any] = {"active": False, "kind": "", "since": 0.0}
_UPDATE_CHECK_LOCK = threading.Lock()
_UPDATE_CHECK_CACHE: dict[str, Any] = {"ts": 0.0, "channel": "", "result": None}
_UPDATE_PRESERVED = [
    "config.json (all settings)",
    "workspace/ (game files, mods, saves, clones, caches)",
    ".vicedeck.local.json (API keys, mesh secret)",
    "chat_store.json + approvals.json (chat & approvals history)",
    "logs/ and update_state.json",
]


def installed_launcher_version() -> str:
    """Version of the code on disk (app/config.example.json ships with every update; config.json may be stale)."""
    try:
        cfg = json.loads(CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8-sig"))
        ver = str((cfg or {}).get("launcher_version") or "").strip()
    except (OSError, ValueError, AttributeError):
        ver = ""
    return ver or str(STATE.config.get("launcher_version") or "").strip()


def _update_progress(phase: str, **extra: Any) -> None:
    """Record an update stage in .update_status.json and push it to open pages."""
    try:
        st = updater.write_update_status(ROOT, phase=phase, **extra)
    except Exception:
        return
    STATE.broadcast("update_progress", {"phase": st.get("phase"), "message": st.get("message", ""), "kind": st.get("kind", "")})


def _update_blockers() -> dict[str, Any]:
    with STATE.lock:
        game = bool(STATE.game_proc and STATE.game_proc.poll() is None)
        job = bool(STATE.job_proc and STATE.job_proc.poll() is None)
        kind = str(STATE.job_kind or "build").split(":", 1)[0] if job else ""
    return {"game": game, "job": job, "job_kind": kind, "any": game or job}


def update_status_payload() -> dict[str, Any]:
    st = updater.read_update_status(ROOT)
    busy = bool(_UPDATE_BUSY["active"])
    return {
        "ok": True,
        "status": st,
        "busy": busy,
        "busy_kind": _UPDATE_BUSY["kind"] if busy else "",
        "in_progress": busy or updater.update_in_progress(st),
        "version": installed_launcher_version(),
        "boot_id": BOOT_ID,
        "rollback_available": updater.rollback_available(st),
        "rollback_window_s": int(updater.ROLLBACK_WINDOW_S),
        "pending_health": (ROOT / ".update_pending.json").is_file(),
        "blockers": _update_blockers(),
        "preserved": list(_UPDATE_PRESERVED),
        "backups": updater.list_update_backups(ROOT),
    }


def ack_update_status() -> dict[str, Any]:
    st = updater.read_update_status(ROOT)
    if st:
        st = updater.write_update_status(ROOT, acknowledged=True)
    return {"ok": True, "status": st}


def set_update_feed(feed: str) -> dict[str, Any]:
    """Store (or clear) a local folder / ZIP path / https ZIP URL used as the update source."""
    clean = str(feed or "").strip()[:600]
    if clean and not clean.lower().startswith(("http://", "https://")):
        res = updater.resolve_local_feed(clean)
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "Update feed not found."}
    with STATE.lock:
        if clean:
            STATE.config["launcher_update_feed"] = clean
        else:
            STATE.config.pop("launcher_update_feed", None)
        STATE.save_config()
    _UPDATE_CHECK_CACHE.update(ts=0.0, result=None)
    STATE.append_log(f"[self-update] Update feed {'set to ' + clean if clean else 'cleared'}.")
    return {"ok": True, "feed": clean}


def _zip_changed_files(zip_bytes: bytes, limit: int = 400) -> list[str]:
    """Files in an update ZIP whose content differs from (or is missing in) the current install."""
    changed: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            names = [i.filename.replace("\\", "/") for i in infos]
            prefix = updater._zip_top_prefix(names)
            for info, name in zip(infos, names):
                rel = name[len(prefix):]
                if not rel or rel == "release-manifest.json" or rel.split("/", 1)[0] in PROTECTED_USER_PATHS:
                    continue
                live = ROOT / Path(*rel.split("/"))
                try:
                    same = live.is_file() and live.stat().st_size == info.file_size and live.read_bytes() == zf.read(info)
                except OSError:
                    same = False
                if not same:
                    changed.append(rel)
                    if len(changed) >= limit:
                        break
    except zipfile.BadZipFile:
        return []
    return changed


def _check_feed_update(feed: str) -> dict[str, Any]:
    """check_launcher_update() for a configured local/LAN update feed (non-git installs)."""
    local_ver = installed_launcher_version()
    base: dict[str, Any] = {
        "ok": True,
        "upstream": "",
        "branch": "",
        "channel": "feed",
        "feed": feed,
        "tag_name": "",
        "mode": "zip",
        "needs_upstream_config": False,
        "local_sha": local_ver or "zip-install",
        "local_version": local_ver,
        "remote_sha": "",
        "remote_version": "",
        "remote_subject": "",
        "remote_date": "",
        "update_available": False,
        "changelog": [],
        "release_notes": "",
        "files_changed": None,
        "changed_files": [],
        "zip_url": "",
        "sha256_url": "",
        "feed_zip_path": "",
        "sha256_path": "",
        "backups": updater.list_update_backups(ROOT),
        "git_rollback": None,
        "rate_limit": updater.get_rate_limit_status(),
        "protected_paths": sorted(PROTECTED_USER_PATHS),
        "check_error": "",
    }
    if feed.lower().startswith(("http://", "https://")):
        remote_ver = updater.version_from_zip_name(urlparse(feed).path)
        base.update({
            "zip_url": feed,
            "sha256_url": feed + ".sha256",
            "remote_version": remote_ver,
            "remote_sha": remote_ver,
            "remote_subject": f"ViceDeck {remote_ver}" if remote_ver else "",
            "update_available": updater.is_newer_version(remote_ver, local_ver),
        })
        if not remote_ver:
            base["check_error"] = "The feed URL must point at a ViceDeck-<version>.zip file."
        return base
    res = updater.resolve_local_feed(feed)
    if not res.get("ok"):
        base["check_error"] = str(res.get("error") or "Update feed not found.")
        return base
    zip_path = Path(res["zip_path"])
    remote_ver = str(res.get("version") or "")
    changed: list[str] = []
    try:
        zbytes = zip_path.read_bytes()
        insp = updater.inspect_update_zip(zbytes)
        remote_ver = str(insp.get("version") or remote_ver)
        changed = _zip_changed_files(zbytes)
        date = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(zip_path.stat().st_mtime))
    except OSError as exc:
        base["check_error"] = f"Could not read {zip_path.name}: {exc}"[:160]
        return base
    newer = updater.is_newer_version(remote_ver, local_ver)
    base.update({
        "remote_version": remote_ver,
        "remote_sha": remote_ver,
        "remote_subject": f"ViceDeck {remote_ver} ({zip_path.name})",
        "remote_date": date,
        "update_available": bool(newer and changed),
        "files_changed": len(changed),
        "changed_files": changed[:60],
        "changelog": [{"sha": "", "message": rel, "date": "", "author": "file"} for rel in changed[:8]],
        "feed_zip_path": str(zip_path),
        "sha256_path": str(res.get("sha256_path") or ""),
    })
    return base


def check_launcher_update_serialized(channel_ovr: str = "", max_age_s: float = 3.0) -> dict[str, Any]:
    """check_launcher_update() with one check at a time; concurrent callers share a fresh result."""
    started = time.time()
    if not _UPDATE_CHECK_LOCK.acquire(timeout=90):
        cached = _UPDATE_CHECK_CACHE.get("result")
        return cached if isinstance(cached, dict) else {"ok": False, "error": "Another update check is still running."}
    try:
        cached = _UPDATE_CHECK_CACHE.get("result")
        if (
            isinstance(cached, dict)
            and _UPDATE_CHECK_CACHE.get("channel") == channel_ovr
            and _UPDATE_CHECK_CACHE.get("ts", 0.0) >= started - max_age_s
        ):
            return cached
        res = check_launcher_update(channel_ovr)
        _UPDATE_CHECK_CACHE.update(ts=time.time(), channel=channel_ovr, result=res)
        return res
    finally:
        _UPDATE_CHECK_LOCK.release()


def _fetch_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "ViceDeck-Updater", "Accept": "text/plain, */*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(65536).decode("utf-8", "replace")


def verify_update_payload(zbytes: bytes, name: str = "", sha256_path: str = "", sha256_url: str = "", expected_sha: str = "") -> tuple[str, dict[str, Any]]:
    """Check an update ZIP against its .sha256 (when one exists) and its embedded release manifest.

    Returns ``(error, info)``; *error* is '' when the payload may be applied.
    """
    info: dict[str, Any] = {"sha256": updater.sha256_hex(zbytes), "sha256_verified": False, "sha256_source": "", "manifest_checked": 0, "zip_version": ""}
    expected = updater.parse_sha256_text(expected_sha, name) if expected_sha else ""
    source = "provided" if expected else ""
    if not expected and sha256_path:
        try:
            expected = updater.parse_sha256_text(Path(sha256_path).read_text(encoding="utf-8", errors="replace"), name)
            source = Path(sha256_path).name
        except OSError as exc:
            return f"Could not read checksum file {sha256_path}: {exc}", info
    if not expected and sha256_url:
        try:
            expected = updater.parse_sha256_text(_fetch_text(sha256_url), name)
            source = sha256_url.rsplit("/", 1)[-1]
        except urllib.error.HTTPError as he:
            if he.code != 404:
                return f"Could not download the release checksum ({he.code}); nothing was changed.", info
        except Exception as exc:
            return f"Could not download the release checksum ({exc}); nothing was changed.", info
    if expected:
        if not updater.verify_sha256(zbytes, expected):
            return (
                f"SHA-256 mismatch for {name or 'the update ZIP'}: expected {expected[:16]}…, got {info['sha256'][:16]}…. "
                "The download is corrupt or was tampered with; nothing was changed."
            ), info
        info.update(sha256_verified=True, sha256_source=source)
    insp = updater.inspect_update_zip(zbytes)
    info["manifest_checked"] = int(insp.get("checked") or 0)
    info["zip_version"] = str(insp.get("version") or "")
    if not insp.get("ok"):
        return f"{insp.get('error')} Nothing was changed.", info
    return "", info


def _finish_update_status(result: str, version: str, message: str = "") -> None:
    st = updater.read_update_status(ROOT)
    now = time.time()
    from_v = str(st.get("from_version") or "")
    if not message:
        if result == "success":
            message = f"Updated from v{from_v or '?'} to v{version or '?'}."
        elif result == "reverted":
            message = f"Rolled back to v{version or '?'}."
        else:
            message = f"ViceDeck restarted (v{version or '?'})."
    updater.write_update_status(
        ROOT,
        phase="done",
        result=result,
        to_version=version,
        running_version=version,
        finished_at=now,
        rollback_until=(now + updater.ROLLBACK_WINDOW_S) if result == "success" else 0,
        acknowledged=False,
        message=message,
        error="",
        boot_id=BOOT_ID,
    )
    STATE.append_log(f"[self-update] {message}")


def init_update_status_on_boot() -> None:
    """Advance a restart-in-progress status after boot (called once from main())."""
    ver = installed_launcher_version()
    if ver:
        with STATE.lock:
            if STATE.config.get("launcher_version") != ver:
                STATE.config["launcher_version"] = ver
                try:
                    STATE.save_config()
                except OSError:
                    pass
    st = updater.read_update_status(ROOT)
    phase = st.get("phase")
    if not phase:
        return
    try:
        if phase in updater.PRE_RESTART_PHASES:
            updater.write_update_status(
                ROOT,
                phase="failed",
                result="failed",
                finished_at=time.time(),
                running_version=ver,
                boot_id=BOOT_ID,
                error=f"ViceDeck stopped while the update was in the '{phase}' stage. If files were already replaced, use Roll back in Settings → Updates.",
            )
        elif phase in ("restarting", "health_check"):
            if (ROOT / ".update_pending.json").is_file():
                updater.write_update_status(
                    ROOT,
                    phase="health_check",
                    running_version=ver,
                    boot_id=BOOT_ID,
                    message=f"v{ver or '?'} started — confirming it stays healthy…",
                )
            else:
                kind = str(st.get("kind") or "")
                result = "reverted" if kind == "rollback" else ("restarted" if kind == "restart" else "success")
                _finish_update_status(result, ver)
        elif phase == "rolled_back":
            updater.write_update_status(ROOT, running_version=ver, boot_id=BOOT_ID)
    except Exception as exc:
        STATE.append_log(f"[self-update] Could not update the status file: {exc}")


def on_boot_health_confirmed() -> None:
    """Called by the boot-health thread once the server has served requests for a while."""
    st = updater.read_update_status(ROOT)
    if st.get("phase") == "health_check":
        try:
            _finish_update_status("success", installed_launcher_version())
        except Exception:
            pass


def run_guarded_update(kind: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Entry point for every update/rollback/restart request.

    Serializes work (a second request gets ``already_updating``), refuses to run while a
    game session or build job is active unless ``stop_first`` is set, records each stage,
    and schedules the restart itself. ``async`` returns immediately and runs in a thread.
    """
    body = body if isinstance(body, dict) else {}
    if kind == "self-update" and bool(body.get("restart_only")):
        kind = "restart"
    restart = bool(body.get("restart", kind != "rollback"))
    if kind == "self-update" and bool(body.get("dry_run")):
        res = apply_launcher_self_update(
            str(body.get("upstream", "")), str(body.get("branch", "")), False, True, False, str(body.get("channel", ""))
        )
        return (200 if res.get("ok") else 400), res

    blockers = _update_blockers()
    if blockers["any"] and (restart or kind != "rollback"):
        if not bool(body.get("stop_first")):
            what = "a game session" if blockers["game"] else f"a {blockers['job_kind'] or 'build'} job"
            if blockers["game"] and blockers["job"]:
                what = f"a game session and a {blockers['job_kind'] or 'build'} job"
            return 409, {
                "ok": False,
                "blocked": True,
                "blockers": blockers,
                "error": f"ViceDeck won't update while {what} is running. Stop it first (or choose 'Stop & update').",
            }
        stop_active_process(include_jobs=True)
        STATE.append_log("[self-update] Stopped the running session/job before updating (user request).")

    with _UPDATE_GUARD_LOCK:
        if _UPDATE_BUSY["active"]:
            return 409, {
                "ok": False,
                "busy": True,
                "already_updating": True,
                "error": f"An update is already in progress ({_UPDATE_BUSY['kind']}, started {int(time.time() - _UPDATE_BUSY['since'])} s ago).",
                "status": updater.read_update_status(ROOT),
            }
        _UPDATE_BUSY.update(active=True, kind=kind, since=time.time())

    def _release() -> None:
        with _UPDATE_GUARD_LOCK:
            _UPDATE_BUSY.update(active=False, kind="", since=0.0)

    def _work() -> tuple[int, dict[str, Any]]:
        from_version = installed_launcher_version()
        with STATE.lock:
            prev_cfg = {k: STATE.config.get(k) for k in ("launcher_commit_sha", "launcher_release_tag")}
        first_phase = {"rollback": "applying", "restart": "restarting"}.get(kind, "downloading")
        try:
            updater.write_update_status(
                ROOT,
                replace=True,
                phase=first_phase,
                kind=kind,
                started_at=time.time(),
                from_version=from_version,
                to_version="",
                pid=os.getpid(),
                boot_id=BOOT_ID,
                channel=str(body.get("channel") or (STATE.config.get("app_prefs") or {}).get("update_channel") or ""),
                message={"rollback": "Restoring the previous version…", "restart": "Restarting ViceDeck…"}.get(kind, "Downloading the update…"),
                error="",
                result=None,
                acknowledged=False,
                prev_config=prev_cfg if kind != "rollback" else (updater.read_update_status(ROOT).get("prev_config") or {}),
            )
        except Exception as exc:
            STATE.append_log(f"[self-update] Could not write the status file: {exc}")
        try:
            if kind == "self-update":
                res = apply_launcher_self_update(
                    str(body.get("upstream", "")), str(body.get("branch", "")), False, False, False, str(body.get("channel", "")),
                    local_policy=str(body.get("local_changes", "") or ""),
                )
            elif kind == "zip":
                res = apply_launcher_zip_upload(
                    str(body.get("filename", "vicedeck-update.zip")), str(body.get("content_b64", "")), False, str(body.get("sha256", ""))
                )
            elif kind == "rollback":
                res = updater.rollback_last_update(ROOT, PROTECTED_USER_PATHS, str(body.get("backup_id", "") or ""))
                if res.get("ok"):
                    prev = updater.read_update_status(ROOT).get("prev_config") or {}
                    if isinstance(prev, dict) and prev:
                        with STATE.lock:
                            for key, val in prev.items():
                                if key in ("launcher_commit_sha", "launcher_release_tag"):
                                    STATE.config[key] = val or ""
                            STATE.save_config()
                    STATE.append_log(f"[self-update] Rolled back to backup '{res.get('backup_id')}'.")
                    res.setdefault("message", f"Rolled back to v{installed_launcher_version() or '?'}.")
            else:
                STATE.append_log("[self-update] Restarting ViceDeck cleanly on user request.")
                res = {"ok": True, "mode": "restart", "message": "Restarting ViceDeck cleanly..."}
        except Exception as exc:
            res = {"ok": False, "error": f"Update failed unexpectedly: {exc}"}

        if not res.get("ok"):
            if res.get("needs_choice"):
                # Not a failure: the user picks how to treat their edits. No scary Home banner.
                _update_progress("failed", result="needs_choice", needs_choice=True, local_changes=res.get("local_changes") or {}, acknowledged=True, error=str(res.get("error") or ""), finished_at=time.time())
                return 409, res
            _update_progress("failed", result="failed", error=str(res.get("error") or "Update failed."), finished_at=time.time())
            return 400, res
        to_version = installed_launcher_version()
        files = list(res.get("updated_files") or [])
        if kind == "self-update" and not files and not res.get("backup_id"):
            _finish_update_status("up_to_date", to_version, str(res.get("message") or "Already up to date."))
            res["restarting"] = False
            return 200, res
        res.update(from_version=from_version, to_version=to_version, files_count=int(res.get("files_count") or len(files)))
        if restart:
            _update_progress(
                "restarting",
                to_version=to_version,
                files_count=res["files_count"],
                backup_id=str(res.get("backup_id") or ""),
                local_changes=res.get("local_changes") or {},
                message=f"Restarting into v{to_version or '?'}…",
            )
            res["restarting"] = True
            _schedule_launcher_restart()
            return 200, res
        result = "reverted" if kind == "rollback" else "staged"
        updater.write_update_status(
            ROOT,
            phase="done",
            result=result,
            to_version=to_version,
            finished_at=time.time(),
            message="Files are in place; restart ViceDeck to finish." if result == "staged" else str(res.get("message") or ""),
        )
        res["restarting"] = False
        return 200, res

    if bool(body.get("async")):
        def _bg() -> None:
            try:
                code, res = _work()
            except Exception as exc:
                code, res = 500, {"ok": False, "error": str(exc)}
                _update_progress("failed", result="failed", error=str(exc), finished_at=time.time())
            if not res.get("restarting"):
                _release()

        threading.Thread(target=_bg, name="ViceDeck-Update", daemon=True).start()
        return 202, {"ok": True, "started": True, "async": True, "kind": kind, "boot_id": BOOT_ID, "from_version": installed_launcher_version()}
    try:
        code, res = _work()
    except Exception:
        _release()
        raise
    if not res.get("restarting"):
        _release()
    return code, res


def fetch_source_commits(repo_slug: str, count: int = 8) -> dict[str, Any]:
    entry = next((r for r in STATE.config["tracked_repos"] if r["repo"] == repo_slug), None)
    if not entry:
        return {"ok": False, "error": f"Unknown repository: {repo_slug}"}
    if entry.get("combinable") is False:
        return {"ok": False, "error": "BLOCKED BY LICENSE FIREWALL: standalone repos cannot be cherry-picked into GPL-3.0 branches."}
    lic_spdx, _lic_origin = resolve_repo_license(repo_slug, str(entry.get("license") or ""))
    lic_ok, lic_reason = license_compat_verdict(lic_spdx)
    if not lic_ok:
        return {"ok": False, "error": f"BLOCKED BY LICENSE FIREWALL: {lic_reason}"}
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


# SPDX ids that may be combined into a GPL-3.0(-or-later) runtime.
_GPL3_COMPATIBLE_SPDX = frozenset({
    "GPL-3.0", "GPL-3.0-ONLY", "GPL-3.0-OR-LATER", "GPL-3.0+",
    "GPL-2.0-OR-LATER", "GPL-2.0+",
    "LGPL-2.1-OR-LATER", "LGPL-2.1+",
    "LGPL-3.0", "LGPL-3.0-ONLY", "LGPL-3.0-OR-LATER", "LGPL-3.0+",
    "MIT", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "APACHE-2.0", "ISC", "ZLIB",
    "MPL-2.0", "UNLICENSE", "0BSD",
})
_NO_LICENSE_SPDX = frozenset({"", "NONE", "NOASSERTION", "OTHER", "UNKNOWN", "PROPRIETARY", "STANDALONE"})
_LICENSE_CACHE: dict[str, dict[str, Any]] = {}
_LICENSE_CACHE_LOCK = threading.Lock()
_LICENSE_CACHE_TTL = 6 * 3600.0
_LICENSE_OFFLINE_UNTIL = [0.0]


def _normalize_spdx(raw: Any) -> str:
    """Upper-cased, trimmed SPDX id ('' when missing)."""
    return str(raw or "").strip().upper().replace(" ", "-")


def _license_is_gpl2_only(spdx: str) -> bool:
    norm = _normalize_spdx(spdx)
    return norm in ("GPL-2.0", "GPL-2.0-ONLY", "GPL-2")


def _license_is_agpl(spdx: str) -> bool:
    return _normalize_spdx(spdx).startswith("AGPL")


def license_compat_verdict(source_license: str, target_license: str = "GPL-3.0-or-later") -> tuple[bool, str]:
    """Decide whether code under *source_license* may be merged into a *target_license* tree."""
    src = _normalize_spdx(source_license)
    tgt = _normalize_spdx(target_license) or "GPL-3.0-OR-LATER"
    shown = str(source_license or "").strip() or "no license"
    if _license_is_gpl2_only(tgt):
        return False, "Target runtime is GPL-2.0-only and stays isolated from cross-branch combines."
    if src in _NO_LICENSE_SPDX:
        return False, "No license detected -> cannot redistribute combined code; review manually."
    if _license_is_gpl2_only(src):
        return False, f"{shown} is GPL-2.0-only (bare GPL-2.0 counts as -only) and is incompatible with GPL-3.0."
    if _license_is_agpl(src):
        if _license_is_agpl(tgt):
            return True, f"{shown} may be combined into an AGPL target."
        return False, f"{shown} is AGPL; combining it would force the target to AGPL. Blocked."
    if src in _GPL3_COMPATIBLE_SPDX:
        return True, f"{shown} is compatible with {target_license or 'GPL-3.0-or-later'}."
    return False, f"License '{shown}' is not on the GPL-3.0 compatibility allow-list; review manually."


def _local_repo_license(repo_ref: str) -> str:
    """Best-effort SPDX detection for a local path / file:// repository (LICENSE file text)."""
    raw = repo_ref[7:] if repo_ref.startswith("file://") else repo_ref
    path = Path(raw)
    if not path.exists():
        return ""
    text = ""
    rev = "HEAD"
    try:
        if _run_git(path, ["rev-parse", "--verify", "--quiet", "HEAD"], timeout=5)[0] != 0:
            rc_ref, first_ref = _run_git(path, ["for-each-ref", "--count=1", "--format=%(refname)", "refs/heads"], timeout=5)
            rev = first_ref.strip() if rc_ref == 0 and first_ref.strip() else "HEAD"
    except Exception:
        pass
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"):
        cand = path / name
        if cand.is_file():
            try:
                text = cand.read_text(encoding="utf-8", errors="replace")[:20000]
            except OSError:
                text = ""
            break
        try:
            rc, out = _run_git(path, ["show", f"{rev}:{name}"], timeout=5)
        except Exception:
            rc, out = 1, ""
        if rc == 0 and out:
            text = out[:20000]
            break
    if not text:
        return ""
    m = re.search(r"SPDX-License-Identifier:\s*([A-Za-z0-9.+-]+)", text)
    if m:
        return m.group(1)
    low = text.lower()
    if "gnu affero general public license" in low:
        return "AGPL-3.0"
    if "gnu lesser general public license" in low:
        return "LGPL-3.0" if "version 3" in low else "LGPL-2.1"
    if "gnu general public license" in low:
        if "version 3" in low:
            return "GPL-3.0"
        if "version 2" in low:
            return "GPL-2.0-or-later" if "any later version" in low else "GPL-2.0"
    if "permission is hereby granted, free of charge" in low:
        return "MIT"
    if "apache license" in low and "version 2.0" in low:
        return "Apache-2.0"
    if "mozilla public license" in low and "2.0" in low:
        return "MPL-2.0"
    if "this is free and unencumbered software released into the public domain" in low:
        return "Unlicense"
    if "redistribution and use in source and binary forms" in low:
        return "BSD-3-Clause" if "neither the name" in low else "BSD-2-Clause"
    return ""


def resolve_repo_license(source_repo: str, config_license: str = "", allow_network: bool = True) -> tuple[str, str]:
    """Return ``(spdx_id, origin)`` for *source_repo*.

    Prefers GitHub's ``license.spdx_id`` (ETag-cached) when reachable, falling back
    to the tracked-repo config value. Results are cached in memory.
    """
    ref = str(source_repo or "").strip()
    key = ref.lower()
    now = time.time()
    with _LICENSE_CACHE_LOCK:
        hit = _LICENSE_CACHE.get(key)
        if hit:
            ttl = _LICENSE_CACHE_TTL if hit.get("origin") != "config" else 1800.0
            fresh = now - float(hit.get("ts", 0)) < ttl
            if fresh and (hit.get("spdx") or not config_license) and (hit.get("cfg") == config_license or hit.get("origin") in ("github", "local")):
                return str(hit.get("spdx") or ""), str(hit.get("origin") or "cache")
    if ref.startswith("file://") or (ref and Path(ref).exists() and not re.match(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$", ref)):
        spdx = _local_repo_license(ref) or config_license
        origin = "local" if spdx and spdx != config_license else "config"
        with _LICENSE_CACHE_LOCK:
            _LICENSE_CACHE[key] = {"spdx": spdx, "origin": origin, "cfg": config_license, "ts": now}
        return spdx, origin
    slug = _normalize_github_slug(ref) if "github.com" in ref.lower() else ref.strip("/")
    api_spdx = ""
    if allow_network and re.match(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$", slug) and now >= _LICENSE_OFFLINE_UNTIL[0]:
        try:
            data, _meta = updater.github_get_json(
                f"https://api.github.com/repos/{slug}",
                _github_headers(),
                CACHE_DIR / "github_etag_cache.json",
                timeout=4,
            )
            if isinstance(data, dict):
                api_spdx = str((data.get("license") or {}).get("spdx_id") or "")
        except urllib.error.HTTPError:
            pass
        except Exception:
            _LICENSE_OFFLINE_UNTIL[0] = now + 300.0
    cfg_norm = _normalize_spdx(config_license)
    api_norm = _normalize_spdx(api_spdx)
    if api_norm and api_norm not in _NO_LICENSE_SPDX:
        # GitHub reports bare ids (GPL-2.0, GPL-3.0, LGPL-2.1, ...) without -only/-or-later;
        # keep the more specific curated config value when it names the same license.
        if cfg_norm.startswith(api_norm + "-") and cfg_norm[len(api_norm) + 1:] in ("ONLY", "OR-LATER"):
            spdx, origin = config_license, "config+github"
        else:
            spdx, origin = api_spdx, "github"
    else:
        spdx, origin = config_license, "config"
    with _LICENSE_CACHE_LOCK:
        _LICENSE_CACHE[key] = {"spdx": spdx, "origin": origin, "cfg": config_license, "ts": now}
    return spdx, origin


def check_license_firewall(runtime_id: str, source_repo: str, target_license: str | None = None, allow_network: bool = True) -> tuple[bool, str]:
    """SPDX-based firewall: may *source_repo* be combined into runtime *runtime_id*?

    *target_license* overrides the runtime's license (used by MegaFork, whose
    target does not exist in config yet).
    """
    if target_license is None:
        rt = STATE.get_runtime(runtime_id)
        if rt.get("standalone_only"):
            return False, "Target runtime is standalone-only and isolated from cross-branch combines."
        target_license = str(rt.get("license") or "GPL-3.0-or-later")
    entry = next((r for r in STATE.config.get("tracked_repos", []) if str(r.get("repo", "")).lower() == str(source_repo).strip().lower()), None)
    if entry is not None and entry.get("combinable") is False:
        return False, f"{source_repo} is marked standalone (not combinable) in the catalog."
    if entry is None:
        crow = community_repo_row(str(source_repo))
        if crow is not None and not crow.get("combinable"):
            return False, f"Blocked by License Firewall ({source_repo}): community submission awaiting license review ({crow.get('firewall_reason', '')})."
        if crow is not None:
            entry = crow
    spdx, origin = resolve_repo_license(source_repo, str((entry or {}).get("license") or ""), allow_network=allow_network)
    ok, reason = license_compat_verdict(spdx, target_license)
    src_label = f" [license via {origin}]" if spdx else ""
    if ok:
        return True, f"License firewall pass: {reason}{src_label}"
    return False, f"Blocked by License Firewall ({source_repo}): {reason}{src_label}"


def combine_commit_into_runtime(runtime_id: str, source_repo: str, commit_sha: str, apply_commit: bool = True) -> dict[str, Any]:
    fw_ok, fw_msg = check_license_firewall(runtime_id, source_repo)
    if not fw_ok:
        return {"ok": False, "error": fw_msg}
    rt = STATE.get_runtime(runtime_id)
    repo_dir = _resolve_path(rt["repo_path"])
    if not (repo_dir / ".git").exists():
        return {"ok": False, "error": f"Runtime repo is not cloned yet at {repo_dir}."}
    sha = str(commit_sha or "").strip()
    if not re.match(r"^[0-9a-fA-F]{4,40}$", sha):
        return {"ok": False, "error": f"Invalid commit sha '{sha[:40]}'."}
    remote_name = re.sub(r"[^A-Za-z0-9_-]+", "-", source_repo.lower()).strip("-")[:60] or "donor"
    if source_repo.startswith(("http://", "https://", "file://")) or (Path(source_repo).exists() and not re.match(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$", source_repo)):
        url = source_repo
    else:
        url = f"https://github.com/{source_repo}.git"
    try:
        rc_st, st_out = _run_git(repo_dir, ["status", "--porcelain"], timeout=20)
        if rc_st != 0:
            return {"ok": False, "error": f"git status failed in {repo_dir}: {st_out[:160]}"}
        if st_out.strip():
            return {"ok": False, "error": f"Runtime repo {repo_dir} has uncommitted changes; commit or stash them before combining (nothing was changed)."}
        remotes = _run_git(repo_dir, ["remote"])[1].splitlines()
        if remote_name not in remotes:
            _run_git(repo_dir, ["remote", "add", remote_name, url])
        _ensure_full_history(repo_dir)
        rc_f, out_f = _run_git(repo_dir, ["fetch", remote_name, "--no-tags"], timeout=600)
        if rc_f != 0:
            return {"ok": False, "error": f"Failed fetching {source_repo}: {out_f[:200]}"}
        if _run_git(repo_dir, ["cat-file", "-e", f"{sha}^{{commit}}"], timeout=10)[0] != 0:
            return {"ok": False, "error": f"Commit {sha[:12]} was not found in {source_repo} after fetching (it may be on a branch that was not fetched or was force-pushed away)."}
        rc_cp, out_cp = _run_git(repo_dir, [*_git_identity_args(repo_dir), "cherry-pick", "--no-commit", sha], timeout=120)
        if rc_cp != 0:
            _run_git(repo_dir, ["cherry-pick", "--abort"], timeout=30)
            # --no-commit may leave no sequencer state for --abort; the tree was clean before we
            # started, so `reset --merge` only touches what the cherry-pick itself changed.
            if _run_git(repo_dir, ["status", "--porcelain"], timeout=20)[1].strip():
                _run_git(repo_dir, ["reset", "--merge"], timeout=30)
            return {"ok": False, "error": f"Cherry-pick conflict (aborted, working tree unchanged): {out_cp[:220]}"}
        if apply_commit:
            rc_c, out_c = _run_git(repo_dir, [*_git_identity_args(repo_dir), "commit", "--no-verify", "-m", f"Combine ({source_repo} {sha[:8]}) via ViceDeck"], timeout=60)
            if rc_c != 0:
                if "nothing to commit" in out_c.lower() or "nothing added" in out_c.lower():
                    return {"ok": True, "message": f"Commit {sha[:8]} from {source_repo} is already contained in {rt['name']} (no changes)."}
                return {"ok": False, "error": f"Commit failed after a clean cherry-pick (changes left staged): {out_c[:200]}"}
        msg = f"Applied {sha[:8]} from {source_repo} onto {rt['name']}."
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
                "repo": str(u0.get("repo") or ""),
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
            "age": "Built-in",
            "title": "Miami Simulator Unified Hardware Presets",
            "body": "Side-by-side NVIDIA 8GB VRAM Guard and AMD RDNA2/RDNA3 Wave64 compute profiles for 8 GB cards.",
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
        if tw.get("ok") and (tw.get("sentiment") or {}).get("total"):
            sent = tw["sentiment"]
            items.insert(0, {
                "id": "tw_sentiment_pulse",
                # Counted posts come from PortWatch, GitHub repo activity, RSS and any X feed that answered:
                # say "community pulse", not "X sentiment", unless they really are X posts.
                "category": f"COMMUNITY PULSE · {str(sent.get('overall') or 'Mixed').upper()}",
                "source": f"{sent.get('bullish_pct', 0)}% positive · {sent.get('total', 0)} recent posts (PortWatch, GitHub, news)",
                "age": tw.get("updated") or "",
                "title": f"Community mood: {sent.get('overall') or 'Mixed'}" + (f" ({', '.join(sent.get('trending_tags', [])[:3])})" if sent.get("trending_tags") else ""),
                "body": next((t.get("text", "") for t in (tw.get("tweets") or []) if not t.get("sample")), ""),
                "action_tab": "news",
                "cta": "Open News",
            })
    except Exception:
        pass
    return {"ok": True, "items": items[:8], "socials": socials, "updated": time.strftime("%H:%M:%S")}


_TWITTER_CACHE: dict[str, Any] = {"ts": 0.0, "payload": None, "key": None}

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


def _news_sources_merged() -> dict[str, Any]:
    """Shared app/news_sources.json list merged with the user's local twitter_feed follows."""
    user = dict(STATE.config.get("twitter_feed") or {})
    # Older config.example.json shipped these as personal follows; they now live in the shared list.
    legacy = {"@projectleonida", "@portwatchvi", "@itsnotrexed", "@marvisakdev", "@belobugamd", "@vicedeckhub"}
    if len(user.get("handles") or []) >= 4 and {str(h).lower() for h in user["handles"]} <= legacy:
        user["handles"] = []
    legacy_topics = {"#projectmandy", "#portwatch", "#miamisimulator", "#victory", "#leonida", "#rdna3", "#vram8gb"}
    if len(user.get("topics") or []) >= 4 and {str(t).lower() for t in user["topics"]} <= legacy_topics:
        user["topics"] = []
    return newsfeed.merge_with_user(newsfeed.load(), user)


def _fetch_feed_bytes(url: str, timeout: float = 4.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 ViceDeck/2.4 (+news)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(1_500_000)


def fetch_twitter_sentiment_feed(force_refresh: bool = False) -> dict[str, Any]:
    now = time.time()
    merged = _news_sources_merged()
    handles = merged["handles"]
    topics = merged["topics"] or ["#PortWatch", "#MiamiSimulator", "#VIctory", "#Leonida"]
    rss_urls = merged["rss_urls"]
    user_cfg = STATE.config.get("twitter_feed") or {}

    def _sources_view(per_handle: dict[str, list[dict[str, Any]]], status: dict[str, str]) -> list[dict[str, Any]]:
        out = []
        for row in merged["x_handles"]:
            key = row["handle"].lower()
            out.append({
                **row,
                "url": f"https://x.com/{row['handle']}",
                "feed_status": status.get(key, "none"),
                "latest": per_handle.get(key, [])[:3],
            })
        return out

    if not force_refresh and _TWITTER_CACHE["payload"] and (now - _TWITTER_CACHE["ts"]) < 300 and _TWITTER_CACHE.get("key") == json.dumps(merged, sort_keys=True):
        return dict(_TWITTER_CACHE["payload"])

    posts: list[dict[str, Any]] = []
    per_handle: dict[str, list[dict[str, Any]]] = {}
    feed_status: dict[str, str] = {}
    deadline = now + 10.0
    # 1. Per-handle RSS mirrors (optional handle_feed_templates in news_sources.json; Nitter-style
    #    mirrors are unreliable, so every miss falls back to an "Open on X" link in the UI).
    templates = merged.get("handle_feed_templates") or []
    if templates:
        for row in merged["x_handles"][:8]:
            key = row["handle"].lower()
            feed_status[key] = "unreachable"
            for tpl in templates[:3]:
                if time.time() > deadline:
                    break
                try:
                    url = tpl.replace("{handle}", quote(row["handle"]))
                    items = _parse_rss_entries(_fetch_feed_bytes(url, 3.0), f"@{row['handle']}", limit=3)
                except Exception:
                    continue
                if items:
                    host = urlparse(tpl).netloc
                    for i, it in enumerate(items):
                        it["id"] = f"hf_{key}_{i}"
                        it["source"] = f"X mirror · {host}"
                        it["display_name"] = row.get("label") or row["handle"]
                    per_handle[key] = items
                    feed_status[key] = "live"
                    posts.extend(items)
                    break
    # 2. Shared + user public RSS feeds
    for feed in merged["rss_feeds"][:6]:
        u = str(feed.get("url") or "").strip()
        if not u.startswith(("https://", "http://")) or time.time() > deadline:
            continue
        try:
            label = str(feed.get("label") or "") or urlparse(u).netloc
            parsed = _parse_rss_entries(_fetch_feed_bytes(u), f"@{urlparse(u).netloc.split('.')[0]}", limit=4)
            for it in parsed:
                it["source"] = f"RSS · {label[:40]}"
            posts.extend(parsed)
        except Exception:
            pass

    # 3. Live PortWatch / community efforts & changelog (labelled as tracker data, never as a person's post)
    if "UPDATE_SENSOR" in globals():
        for idx, ch in enumerate((UPDATE_SENSOR.portwatch_changes or [])[:4]):
            txt = _sanitize_tracker_text(str(ch.get("text") or ""))
            if txt:
                posts.append({
                    "id": f"pw_tw_{idx}",
                    "handle": "",
                    "display_name": "PortWatch tracker",
                    "source": "PortWatch changelog",
                    "text": f"{txt} #PortWatch #MiamiSimulator",
                    "url": f"https://x.com/search?q={quote('#PortWatch OR #MiamiSimulator')}",
                    "age": str(ch.get("date") or "Today"),
                    "tags": ["#PortWatch", "#MiamiSimulator"],
                })
        for idx, u in enumerate((UPDATE_SENSOR.updates or [])[:4]):
            repo = str(u.get("repo") or "")
            subj = _sanitize_tracker_text(str(u.get("subject") or ""))
            if repo and subj:
                posts.append({
                    "id": f"upd_tw_{idx}",
                    "handle": "",
                    "display_name": repo,
                    "source": "Repo activity (GitHub)",
                    "text": f"New commit activity on {repo}: {subj} #{repo.split('/')[-1].replace('-', '')[:16]}",
                    "url": f"https://github.com/{repo}",
                    "age": str(u.get("pushed_at") or "Today")[:10],
                    "tags": [t for t in topics[:2]],
                })

    # 4. Public news RSS community pulse (gracefully optional; silent when offline)
    if time.time() < deadline:
        try:
            gnews = "https://news.google.com/rss/search?q=portwatch+OR+victory+emulator+OR+leonida+xbox+pc&hl=en-US&gl=US&ceid=US:en"
            for item in _parse_rss_entries(_fetch_feed_bytes(gnews), "@CommunityNews", limit=4):
                item["id"] = f"rss_{len(posts)}"
                item["source"] = "Google News RSS"
                item["tags"] = topics[:2]
                posts.append(item)
        except Exception:
            pass

    live_count = len(posts)
    # 5. Offline sample notes (guarantee the panel is never empty). Clearly labelled as samples:
    #    they are NOT posts from any X account.
    baseline = [
        ("base_1", "Async DXIL shader pipeline warmup + 1024px mip reclamation are the usual first fixes for frame pacing on 8GB NVIDIA & AMD RDNA2 laptops. #PortWatch #VRAM8GB", ["#PortWatch", "#VRAM8GB"]),
        ("base_2", "RDNA3 Wave64 compute barrier tuning is worth testing on Radeon 6000/7000 when dense areas stutter. #RDNA3 #VIctory", ["#RDNA3", "#VIctory"]),
        ("base_3", "Watch memory residency during high-speed traversal on 8GB cards; enable the card-buffer clamp mod if textures swap late. #Leonida", ["#Leonida", "#VRAM8GB"]),
    ]
    seen_texts = {p["text"][:60].lower() for p in posts}
    for bid, text, tags in baseline:
        if text[:60].lower() not in seen_texts:
            posts.append({
                "id": bid, "handle": "", "display_name": "ViceDeck tip", "source": "Offline sample · not a live post",
                "sample": True, "text": text, "url": f"https://x.com/search?q={quote(tags[0])}", "age": "Built-in", "tags": tags,
            })

    scored: list[dict[str, Any]] = []
    pos_cnt = neu_cnt = neg_cnt = 0
    tag_counts: dict[str, int] = {}
    score_sum = 0.0
    for idx, p in enumerate(posts[:24]):
        s = _score_sentiment(p["text"])
        if not p.get("sample"):
            # Built-in sample posts are shown as examples but never counted as community sentiment.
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

    counted = pos_cnt + neu_cnt + neg_cnt
    total = max(1, counted)
    bull_pct = round((pos_cnt / total) * 100)
    caut_pct = round((neg_cnt / total) * 100)
    neut_pct = max(0, 100 - bull_pct - caut_pct)
    avg_score = round(score_sum / total, 2)
    overall = ("Bullish" if avg_score >= 0.2 else ("Cautious" if avg_score <= -0.15 else "Mixed")) if counted else ""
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
            "total": counted,
            "trending_tags": trending,
        },
        "handles": handles,
        "topics": topics,
        "rss_urls": rss_urls,
        "sources": _sources_view(per_handle, feed_status),
        "rss_feeds": merged["rss_feeds"],
        "user_handles": [h for h in (user_cfg.get("handles") or [])],
        "muted": merged["muted"],
        "live_posts": live_count,
        "feed_mode": "live" if live_count else "offline",
        "sources_file": "app/news_sources.json",
        "updated": time.strftime("%H:%M:%S"),
    }
    _TWITTER_CACHE["ts"] = now
    _TWITTER_CACHE["payload"] = payload
    _TWITTER_CACHE["key"] = json.dumps(merged, sort_keys=True)
    return payload


def update_twitter_follow(action: str, value: str) -> dict[str, Any]:
    """Add/remove a personal follow. Shared repo handles can't be deleted locally; removing one mutes it
    for this install (``twitter_feed.muted``) and ``action='unmute'`` brings it back."""
    val = str(value or "").strip()
    if not val:
        return {"ok": False, "error": "Enter a @handle, #topic, or public RSS URL."}
    shared = newsfeed.load()
    shared_handles = {h["handle"].lower() for h in shared.get("x_handles") or []}
    shared_topics = {t.lower() for t in shared.get("topics") or []}
    with STATE.lock:
        tw = STATE.config.setdefault("twitter_feed", {"handles": [], "topics": [], "rss_urls": []})
        handles = list(tw.get("handles") or [])
        topics = list(tw.get("topics") or [])
        rss_urls = list(tw.get("rss_urls") or [])
        muted = [str(m) for m in (tw.get("muted") or [])]
        h_norm = newsfeed.normalize_handle(val)
        if action == "unmute":
            muted = [m for m in muted if m.lower() not in {val.lower(), h_norm.lower()}]
        elif action == "remove":
            handles = [h for h in handles if h.lower() != val.lower() and (not h_norm or newsfeed.normalize_handle(h).lower() != h_norm.lower())]
            topics = [t for t in topics if t.lower() != val.lower()]
            rss_urls = [u for u in rss_urls if u != val]
            mute_key = h_norm if (h_norm and h_norm.lower() in shared_handles and not val.startswith("#")) else (val if val.lower() in shared_topics else "")
            if mute_key and mute_key.lower() not in {m.lower() for m in muted}:
                muted.append(mute_key)
        else:
            if val.startswith(("https://", "http://")) and not h_norm:
                if val not in rss_urls:
                    rss_urls.append(val)
            elif val.startswith("#"):
                if not newsfeed.TOPIC_RE.match(val):
                    return {"ok": False, "error": "Topics look like #Name (letters, digits, underscore)."}
                if not any(t.lower() == val.lower() for t in topics):
                    topics.append(val)
                muted = [m for m in muted if m.lower() != val.lower()]
            else:
                if not h_norm:
                    return {"ok": False, "error": "X handles are 1-15 letters, digits or underscores (e.g. @ProjectLeonida)."}
                muted = [m for m in muted if m.lower() != h_norm.lower()]
                if h_norm.lower() not in shared_handles and not any(newsfeed.normalize_handle(x).lower() == h_norm.lower() for x in handles):
                    handles.append(f"@{h_norm}")
        tw["handles"] = handles[:50]
        tw["topics"] = topics[:20]
        tw["rss_urls"] = rss_urls[:10]
        tw["muted"] = muted[:100]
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
        if filetypes == "exe":
            ft = [("Executable", "*.exe"), ("All Files", "*.*")]
        elif filetypes == "image":
            ft = [("Images", "*.jpg;*.jpeg;*.png;*.webp"), ("All Files", "*.*")]
        elif filetypes == "local":
            ft = [("Repo / runtime / mod files", "*.zip;*.exe;*.json;*.asi;*.rpf;*.dll"), ("All Files", "*.*")]
        else:
            ft = [("Mod Archives / Files", "*.zip;*.ini;*.cfg;*.json;*.dll;*.txt"), ("All Files", "*.*")]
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


MOD_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
MOD_ARCHIVE_MAX_UNCOMPRESSED = 512 * 1024 * 1024
MOD_ARCHIVE_MAX_ENTRIES = 20000


def is_valid_mod_id(mod_id: Any) -> bool:
    return isinstance(mod_id, str) and bool(MOD_ID_RE.match(mod_id))


def is_valid_repo_slug(slug: Any) -> bool:
    if not isinstance(slug, str) or not REPO_SLUG_RE.match(slug):
        return False
    return all(part not in (".", "..") for part in slug.split("/"))


def _mods_overlay_root() -> Path:
    return (_resolve_path(STATE.config["game"]["mods_dir"]) / "overlay").resolve()


def _mod_overlay_dir(mod_id: str) -> Path | None:
    """Return the overlay folder for a valid mod id, or None when the id/path is unsafe."""
    if not is_valid_mod_id(mod_id):
        return None
    root = _mods_overlay_root()
    target = (root / mod_id).resolve()
    if target == root or not target.is_relative_to(root):
        return None
    return target


def _slugify_mod_id(text: str, fallback_prefix: str = "mod") -> str:
    slug = re.sub(r"[^a-z0-9_]+", "_", str(text or "").lower()).strip("_")[:64].strip("_")
    return slug if is_valid_mod_id(slug) else f"{fallback_prefix}_{int(time.time())}"


def _unique_mod_id(base: str, taken: set[str]) -> str:
    if base not in taken:
        return base
    n = 2
    while True:
        suffix = f"_{n}"
        cand = base[: 64 - len(suffix)] + suffix
        if cand not in taken:
            return cand
        n += 1


def _sanitize_imported_mod(m: Any) -> dict[str, Any] | None:
    if not isinstance(m, dict) or not is_valid_mod_id(m.get("id")):
        return None
    out = dict(m)
    env = out.get("env_overrides")
    out["env_overrides"] = {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}
    if "overlay_files" in out and not isinstance(out["overlay_files"], dict):
        out.pop("overlay_files", None)
    if not isinstance(out.get("config_fields", []), list):
        out["config_fields"] = []
    return out


def _sanitize_imported_presets(presets: Any) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    if not isinstance(presets, dict):
        return clean
    for key, val in presets.items():
        if not isinstance(key, str) or not key.strip() or len(key) > 64 or not isinstance(val, dict):
            continue
        item = dict(val)
        if not isinstance(item.get("label"), str) or not item["label"].strip():
            item["label"] = key
        env = item.get("env")
        item["env"] = {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}
        clean[key] = item
    return clean


def _sanitize_imported_repos(repos: Any) -> list[dict[str, Any]]:
    if not isinstance(repos, list):
        return []
    return [dict(r) for r in repos if isinstance(r, dict) and is_valid_repo_slug(r.get("repo"))]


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
        if "," in content_b64[:100] and content_b64.startswith("data:"):
            content_b64 = content_b64.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(content_b64, validate=True)
        except (ValueError, TypeError):
            return {"ok": False, "error": "Uploaded mod archive is not valid base64 data."}
        tmp_file = LOGS_DIR / f"upload_{uuid.uuid4().hex[:8]}_{Path(filename).name}"
        tmp_file.write_bytes(raw_bytes)
        src = tmp_file
    else:
        return {"ok": False, "error": "Provide either a local file path or uploaded mod archive."}

    mod_title = raw_name or Path(filename).stem.replace("_", " ").replace("-", " ").strip() or "Installed Mod"
    base_slug = _slugify_mod_id(mod_title)
    with STATE.lock:
        existing = {str(m.get("id")): m for m in STATE.config.get("mods", []) if isinstance(m, dict) and m.get("id")}
    # Reinstalling the same pack (same id, same title, installed from an archive) replaces it in place;
    # any other mod that already owns the slug keeps it and the new pack gets a suffixed id.
    taken = {mid for mid, m in existing.items() if not (m.get("author") == "Installed Pack" and m.get("name") == mod_title)}
    mod_slug = _unique_mod_id(base_slug, taken)
    overlay_root = _mods_overlay_root()
    overlay_root.mkdir(parents=True, exist_ok=True)
    dest_dir = _mod_overlay_dir(mod_slug)
    if dest_dir is None:
        if tmp_file:
            tmp_file.unlink(missing_ok=True)
        return {"ok": False, "error": f"Could not derive a safe mod id from '{mod_title}'."}
    stage_dir = overlay_root / f".vd_install_{uuid.uuid4().hex[:8]}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    installed_files: list[str] = []

    try:
        if src.suffix.lower() == ".zip":
            try:
                zf = zipfile.ZipFile(src, "r")
            except (zipfile.BadZipFile, OSError) as exc:
                return {"ok": False, "error": f"Not a valid ZIP archive: {exc}"}
            with zf:
                members = zf.infolist()
                if len(members) > MOD_ARCHIVE_MAX_ENTRIES:
                    return {"ok": False, "error": f"Archive has too many entries ({len(members)} > {MOD_ARCHIVE_MAX_ENTRIES})."}
                declared = sum(max(0, int(m.file_size)) for m in members)
                if declared > MOD_ARCHIVE_MAX_UNCOMPRESSED:
                    return {"ok": False, "error": "Archive is too large when extracted (limit 512 MB)."}
                stage_resolved = stage_dir.resolve()
                written = 0
                for member in members:
                    if member.is_dir():
                        continue
                    rel = Path(member.filename.replace("\\", "/"))
                    if rel.is_absolute() or ".." in rel.parts or (rel.parts and rel.parts[0].endswith(":")):
                        continue
                    out_p = (stage_dir / rel).resolve()
                    if not out_p.is_relative_to(stage_resolved):
                        continue
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(member, "r") as mf, out_p.open("wb") as wf:
                        while True:
                            chunk = mf.read(1024 * 1024)
                            if not chunk:
                                break
                            written += len(chunk)
                            if written > MOD_ARCHIVE_MAX_UNCOMPRESSED:
                                raise ValueError("Archive is too large when extracted (limit 512 MB).")
                            wf.write(chunk)
                    installed_files.append(rel.as_posix())
        else:
            if src.stat().st_size > MOD_ARCHIVE_MAX_UNCOMPRESSED:
                return {"ok": False, "error": "File is too large (limit 512 MB)."}
            out_p = stage_dir / Path(filename).name
            shutil.copy2(src, out_p)
            installed_files.append(out_p.name)
        # Replace (not merge) any previous install of this mod id so stale files do not linger.
        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        stage_dir.rename(dest_dir)
    except (ValueError, zipfile.BadZipFile, OSError) as exc:
        return {"ok": False, "error": f"Mod install failed: {exc}"}
    finally:
        if tmp_file and tmp_file.exists():
            tmp_file.unlink(missing_ok=True)
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)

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
    if not is_valid_mod_id(target_id):
        return {"ok": False, "error": "Invalid warehouse package id."}
    entry = next((w for w in _default_warehouse_catalog() if w.get("id") == target_id), None)
    if not entry:
        return {"ok": False, "error": f"Warehouse package '{target_id}' not found."}

    overlay_root = _mod_overlay_dir(target_id)
    if overlay_root is None:
        return {"ok": False, "error": "Invalid warehouse package id."}
    overlay_root.mkdir(parents=True, exist_ok=True)
    staged_files: list[str] = []
    for rel_name, body in (entry.get("overlay_files") or {}).items():
        p = (overlay_root / Path(str(rel_name))).resolve()
        if p.is_relative_to(overlay_root) and p != overlay_root:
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
    # Only ever delete a folder directly inside the overlay root, and only for a well-formed id.
    overlay_dir = _mod_overlay_dir(target_id)
    if overlay_dir is not None and overlay_dir.is_dir() and not overlay_dir.is_symlink():
        shutil.rmtree(overlay_dir, ignore_errors=True)
    elif overlay_dir is None:
        STATE.append_log(f"[mods] Refused to delete files for unsafe mod id {target_id!r}; removed config entry only.")
    stage_overlay_mods()
    STATE.append_log(f"[mods] Removed '{target_id}'.")
    return {"ok": True, "removed_id": target_id, "state": STATE.snapshot()}


PREFLIGHT_NEED: dict[str, str] = {
    "python": "required", "workspace": "required", "game_exe": "required", "runtime_bin": "required",
    "git": "optional", "cargo": "optional", "mods_overlay": "optional",
    "tdr_delay": "recommended", "disk_space": "required", "vram_headroom": "recommended",
    "win_game_mode_hags": "optional", "vc_runtime": "required", "settings_reach": "optional",
}


def annotate_preflight(checks: list[dict[str, Any]], rt: dict[str, Any], game_exe: Path) -> list[dict[str, Any]]:
    """Give every preflight row ``need`` (required / recommended / optional) and a plain one-line ``todo``.

    Users could not tell which orange CHECK rows mattered; only "required" rows stop a launch.
    """
    prebuilt = rt.get("prebuilt") is not False
    todo_missing = {
        "python": "Install Python 3.10 or newer from python.org, then restart ViceDeck.",
        "workspace": "Open Settings > Workspace and click Initialize Workspace Folders.",
        "game_exe": "Open the Setup Wizard (Game & Folders) and browse to your Miami Simulator .exe.",
        "runtime_bin": ("Press PLAY or click Download Release on this runtime's card in Repositories; ViceDeck fetches it for you."
                        if prebuilt else
                        "This runtime has no download. Press PLAY and ViceDeck offers one that has (NVIDIA RTX Prebuilt, or KLBF Lab on AMD), or Clone & build it (needs Git + Rust)."),
        "git": "Leave it unless you want Clone/Build or git updates. Downloads and ZIP updates work without Git.",
        "cargo": "Leave it unless you build runtimes from source.",
        "mods_overlay": "Leave it. Only matters if you use mods.",
        "tdr_delay": "Recommended for long shader compiles: click Copy Fix, paste it into an admin Command Prompt, then reboot.",
        "disk_space": "Free up space on the workspace drive (shader caches need a few GB).",
        "vram_headroom": "Pick the preset ViceDeck recommends for your GPU in Settings > GPU Preset.",
        "win_game_mode_hags": "Optional: turn on Game Mode / Hardware-accelerated GPU scheduling in Windows Settings > Display > Graphics.",
        "vc_runtime": "Install the Microsoft Visual C++ 2015-2022 x64 Redistributable, then restart ViceDeck.",
    }
    for c in checks:
        cid = str(c.get("id") or "")
        c.setdefault("need", PREFLIGHT_NEED.get(cid, "recommended"))
        if c.get("ok"):
            c.setdefault("todo", "Nothing to do.")
        else:
            c.setdefault("todo", todo_missing.get(cid, "Optional: see the details above."))
    return checks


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

        learned = learned_recommendation().get("best")
        if learned and learned.get("preset") in (cfg.get("presets") or {}):
            rec_preset = learned["preset"]
        checks = [
            {"id": "python", "label": "Python 3.10+ Engine", "ok": sys.version_info >= (3, 10), "detail": f"Python {sys.version.split()[0]} active", "action_tab": "settings"},
            {"id": "git", "label": "Git CLI Available", "ok": has_git, "detail": "git detected on PATH" if has_git else "Install Git for repo cloning & self-updates", "action_tab": "discover"},
            {"id": "workspace", "label": "Portable Workspace Initialized", "ok": ws_dir.is_dir(), "detail": str(ws_dir) if ws_dir.is_dir() else "Click Initialize Workspace Folders", "action_tab": "settings"},
            {"id": "game_exe", "label": "Miami Simulator Executable", "ok": game_exe.is_file(), "detail": str(game_exe) if game_exe.is_file() else _game_exe_problem(cfg), "action_tab": "settings"},
            {"id": "runtime_bin", "label": f"Runtime Binary ({rt.get('name', 'Active')})", "ok": rt_exe.is_file(), "detail": str(rt_exe) if rt_exe.is_file() else f"Clone/Build {rt.get('upstream', 'runtime')} (or launch directly via exe)", "action_tab": "repositories"},
            {"id": "cargo", "label": "Rust Cargo Toolchain (Optional Build)", "ok": has_cargo, "detail": "cargo ready for source builds" if has_cargo else "Install rustup only if compiling runtimes from source", "action_tab": "repositories"},
            {"id": "mods_overlay", "label": "Mods & Multiplayer Overlay", "ok": overlay_dir.is_dir() or len(active_mods) > 0, "detail": f"{len(active_mods)} active mod(s) · MP {'ON' if mp_enabled else 'OFF'}", "action_tab": "mods"},
        ]
        try:
            gf = gpu_features_info(str(rt.get("id")))
            if gf["ffx"]["need"]:
                checks.append({"id": "ffx_sdk", "label": "AMD FidelityFX SDK (FSR)", "ok": bool(gf["ffx"]["ok"]),
                               "need": gf["ffx"]["need"], "action_tab": "settings",
                               "detail": gf["ffx"]["dir"] if gf["ffx"]["ok"] else (gf["ffx"]["note"] or "Needed for AMD FSR upscaling / frame generation."),
                               "todo": "" if gf["ffx"]["ok"] else f"Download the FidelityFX SDK ({gpu_features.FFX_SDK_VERSION_HINT}) from AMD's release page, unzip it, then pick its folder in Settings > Graphics & Launch."})
                if not checks[-1]["todo"]:
                    checks[-1].pop("todo")
        except Exception:
            pass
        try:
            reach = settings_reach(rt=rt)
            checks.append({"id": "settings_reach", "label": "Preset settings this runtime reads", "ok": bool(reach["known"] and not reach["ignored"] and (reach.get("launch_mode") == "native" or not reach["settings_file"])),
                           "detail": reach["summary"], "action_tab": "settings",
                           "todo": "Nothing to do; ignored settings are harmless. Pick a preset made for this runtime family to get the settings you expect." if reach["ignored"] else ""})
            if not checks[-1]["todo"]:
                checks[-1].pop("todo")
        except Exception:
            pass
        checks.extend(
            playability.probe_playability_diagnostics(
                ws_dir,
                vram_mb,
                str(cfg.get("active_preset") or ""),
            )
        )
        ready_to_launch = bool(game_exe.is_file())
        annotate_preflight(checks, rt, game_exe)
        blocking = [c["label"] for c in checks if not c.get("ok") and c.get("need") == "required"]
        return {
            "ok": True,
            "ready_to_launch": ready_to_launch,
            "blocking": blocking,
            "summary": ("Nothing required is missing. Orange rows marked Optional or Recommended can be left as they are."
                        if not blocking else f"{len(blocking)} required item(s) to fix: " + ", ".join(blocking) + "."),
            "checks": checks,
            "recommended_preset": rec_preset,
            "gpu": gpu,
        }


def build_setup_guide() -> dict[str, Any]:
    """Setup wizard data: detected GPU, recommended preset (with reason) and runtimes grouped by family."""
    with STATE.lock:
        gpu = dict(STATE.hw_stats)
        presets = dict(STATE.config.get("presets") or {})
        runtimes = [STATE.enrich_runtime(r) for r in STATE.config.get("runtimes", [])]
        active_runtime = str(STATE.config.get("active_runtime") or "")
    with STATE.lock:
        hint = dict((STATE.config.get("app_prefs") or {}).get("gpu_hint") or {})
    detected = setup_guide.gpu_vendor(str(gpu.get("gpu_name") or "")) != "unknown"
    rec_name, rec_vram = str(gpu.get("gpu_name") or ""), gpu.get("vram_total_mb")
    if not detected:
        # Detection failed: recommend from what the user told the wizard instead of guessing.
        if hint.get("vendor") in setup_guide.GPU_HINT_NAMES:
            rec_name = setup_guide.GPU_HINT_NAMES[hint["vendor"]]
        rec_vram = int(hint.get("vram_mb") or 0) or rec_vram
    rec = setup_guide.recommend_preset(rec_name, rec_vram, presets)
    learned = learned_recommendation(active_runtime).get("best")
    if learned and learned.get("preset") in presets:
        # Your own benchmark / session results on this GPU beat the vendor guess.
        rec = {**rec, "preset": learned["preset"], "label": str((presets.get(learned["preset"]) or {}).get("label") or learned["preset"]), "learned": learned,
               "reason": f"Best on this PC so far: {learned['why']}."}
    for r in runtimes:
        own = runtime_adapters.own_launcher(runtime_adapters.adapter_for(r))
        if own:
            r["own_launcher"] = own["exe"][0]
    choices = setup_guide.runtime_choices(runtimes, rec["vendor"])
    return {
        "ok": True,
        "gpu": {"name": gpu.get("gpu_name") or "", "vram_total_mb": (gpu.get("vram_total_mb") if detected else rec_vram) or 0, "vendor": rec["vendor"],
                "detected": detected, "hint": hint if not detected else {}},
        "preset": rec,
        "runtimes": choices,
        "active_runtime": active_runtime,
        "tools": {"git": shutil.which("git") is not None, "cargo": shutil.which("cargo") is not None},
        "controllers": _pad_info(),
    }


def _portable_preview_path(raw: str) -> str:
    if not raw or raw.startswith("-") or "://" in raw or not Path(raw).is_absolute():
        return raw
    try:
        rel = Path(raw).resolve().relative_to(ROOT.resolve())
        return "./" + str(rel).replace("\\", "/")
    except Exception:
        return raw


def select_game(gid: str) -> dict[str, Any]:
    with STATE.lock:
        g = next((x for x in STATE.config.get("games") or [] if isinstance(x, dict) and x.get("id") == gid), None)
        if not g:
            return {"ok": False, "error": f"Unknown title '{gid}'."}
        STATE.config["active_game"] = gid
        exe = str(g.get("exe") or "")
        warn = ""
        if _exe_file(exe):
            _apply_game_exe(STATE.config, exe)
        else:
            warn = f"{g.get('name') or gid} has no game .exe yet. Use TITLE > Choose game .exe..."
        STATE.save_config()
    return {"ok": True, "warning": warn, "state": STATE.snapshot()}


def add_game(exe: str, name: str = "") -> dict[str, Any]:
    chk = setup_guide.assess_game_exe(exe, ROOT)
    if not chk.get("ok"):
        return {"ok": False, "error": chk.get("message") or "That file was not found."}
    exe = str(chk.get("resolved") or exe).strip().strip('"')
    if not Path(exe).is_file():
        return {"ok": False, "error": chk.get("message") or "Pick the game's .exe file, not a folder."}
    with STATE.lock:
        games = [g for g in STATE.config.get("games") or [] if isinstance(g, dict) and g.get("id")]
        hit = next((g for g in games if _same_path(g.get("exe", ""), exe)), None)
        if not hit:
            active = next((g for g in games if g["id"] == STATE.config.get("active_game")), None)
            if active and not _exe_file(active.get("exe", "")) and not name:
                hit = active  # the selected title had no real exe yet: give it this one
                hit["exe"] = exe
            else:
                label = (name or "").strip()[:60] or ("Miami Simulator" if not games else f"Miami Simulator ({Path(exe).parent.name})")
                gid = "game_" + (re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:30] or "title")
                base, i = gid, 2
                while any(g["id"] == gid for g in games):
                    gid, i = f"{base}_{i}", i + 1
                hit = {"id": gid, "name": label, "exe": exe, "user_added": True}
                games.append(hit)
        STATE.config["games"] = games
        STATE.config["active_game"] = hit["id"]
        _apply_game_exe(STATE.config, exe)
        STATE.save_config()
    return {"ok": True, "game": hit, "message": chk.get("message", ""), "state": STATE.snapshot()}


def save_current_profile(name: str) -> dict[str, Any]:
    """Footer PROFILE > Save as new profile: a user preset copied from the active one (survives updates)."""
    label = str(name or "").strip()[:80]
    if not label:
        return {"ok": False, "error": "Give the profile a name."}
    with STATE.lock:
        presets = STATE.config.setdefault("presets", {})
        src = presets.get(STATE.config.get("active_preset")) or {}
        pid = "user_" + (re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:40] or "profile")
        base, i = pid, 2
        while pid in presets:
            pid, i = f"{base}_{i}", i + 1
        presets[pid] = {"label": label, "console": src.get("console", STATE.config.get("console", "profile-s")),
                        "description": f"Saved from {src.get('label', 'the active profile')}.",
                        "env": {str(k): str(v) for k, v in (src.get("env") or {}).items()}, "user_added": True}
        STATE.config["active_preset"] = pid
        STATE.save_config()
    return {"ok": True, "preset_id": pid, "state": STATE.snapshot()}


# Settings controls that only act through an environment setting the runtime has to read.
SETTINGS_CONTROL_KEYS = ("VD_FPS_CAP", "VD_SHADER_BACKEND", "VD_DLSS_FSR_MODE", "VD_RAYTRACING_MODE",
                         "VD_TEXTURE_STREAMING_MB", "VD_ASYNC_COMPUTE", "VD_LOW_LATENCY", "VD_SMOOTH_MOTION",
                         "VD_AUTO_ENTER_GAME")


def control_reach(rt: dict[str, Any], native: bool = False) -> dict[str, Any]:
    """Per Settings control: True = the runtime reads it, False = it does nothing, None = unknown runtime."""
    if native:
        return {k: False for k in SETTINGS_CONTROL_KEYS}
    _slug, names = runtime_caps.reads_for(rt)
    if names is None:
        return {k: None for k in SETTINGS_CONTROL_KEYS}
    out: dict[str, Any] = {}
    for k in SETTINGS_CONTROL_KEYS:
        name = runtime_caps.setting_name(k, VD_TO_UPSTREAM)
        alt = DERIVED_SETTINGS.get(k, "")
        out[k] = bool(name and name in names) or bool(alt and alt in names)
    return out


def settings_reach(eff_env: dict[str, Any] | None = None, rt: dict[str, Any] | None = None) -> dict[str, Any]:
    """Which preset / graphics settings the runtime reads (runtime_caps.json), plus its own settings file if any."""
    rt = rt or STATE.get_runtime()
    adapter = runtime_adapters.adapter_for(rt)
    mode = runtime_adapters.launch_mode(rt, STATE.config)
    if mode == "native" and adapter:
        handoff = bool(runtime_adapters.own_launcher(adapter))
        tail = "" if handoff else " ViceDeck's preset is not applied in this mode; switch to Custom to use it."
        rep = {"runtime": adapter["slug"].lower(), "known": True, "checked": runtime_adapters.load().get("checked", ""), "used": [], "ignored": [],
               "launch_mode": "native", "handoff": handoff, "summary": runtime_adapters.describe(adapter, "native") + tail,
               "settings_file": adapter.get("settings_file", ""), "controls": control_reach(rt, native=True)}
        return rep
    if eff_env is None:
        eff_env, _ = STATE.resolve_effective_env()
    rep = runtime_caps.reach_report(eff_env, rt, VD_TO_UPSTREAM, DERIVED_SETTINGS)
    rep["launch_mode"] = "custom"
    rep["summary"] = runtime_caps.summary_line(rep)
    rep["controls"] = control_reach(rt)
    exe = _find_runtime_exe(rt)
    rep["settings_file"] = ""
    for d in [exe.parent] if exe.is_file() else []:
        for name in ("victory-settings.txt", "settings.txt"):
            if (d / name).is_file():
                rep["settings_file"] = str(d / name)
                rep["summary"] += f" This runtime also loads {name} (its in-game F1 menu) at startup, which can override ViceDeck's preset."
                break
    return rep


def _ffx_state() -> dict[str, Any]:
    return gpu_features.find_ffx_dir(str(STATE.config.get("ffx_dir") or ""))


_TEXTURE_KEYS = ("VD_TEXTURE_STREAMING_MB", "VD_TEXTURE_BUDGET_MB", "VICTORY_TEXTURE_STREAMING_MB", "VICTORY_TEXTURE_BUDGET_MB",
                 "TEXTURE_BUDGET_MB")
_SHIPPED_TEXTURE_MB = 2048


def _texture_budget_is_default() -> bool:
    """True when VRAM auto sizing is on and the user never picked a texture budget (shipped value, no custom env)."""
    cfg = STATE.config
    if not bool((cfg.get("app_prefs") or {}).get("vram_auto_tier", True)):
        return False
    if any(str(k) in _TEXTURE_KEYS for k, v in (cfg.get("custom_env") or {}).items() if str(v).strip()):
        return False
    try:
        return int(cfg.get("texture_streaming_mb") or _SHIPPED_TEXTURE_MB) == _SHIPPED_TEXTURE_MB
    except (TypeError, ValueError):
        return True


def _apply_vram_tier(tier: dict[str, Any], proc_env: dict[str, str], eff_env: dict[str, str]) -> None:
    """Replace the shipped texture budget with the VRAM tier's (or the runtime's own default on 16 GB+ cards)."""
    budget = tier.get("texture_budget_mb")
    for env in (proc_env, eff_env):
        for k in _TEXTURE_KEYS:
            if k in env:
                if budget:
                    env[k] = str(budget)
                else:
                    env.pop(k, None)
    if budget:
        proc_env["VICTORY_TEXTURE_BUDGET_MB"] = str(budget)
        eff_env["VD_TEXTURE_STREAMING_MB"] = str(budget)


def _vram_tier() -> dict[str, Any]:
    mb = (STATE.hw_stats or {}).get("vram_total_mb")
    gpu_name = str((STATE.hw_stats or {}).get("gpu_name") or "")
    if setup_guide.gpu_vendor(gpu_name) == "unknown":
        # Not measured: use what the user told the setup wizard, else stay "unknown" (no guessed budget).
        mb = int((((STATE.config.get("app_prefs") or {}).get("gpu_hint") or {}).get("vram_mb")) or 0)
    return gpu_features.vram_tier(mb)


def gpu_features_info(runtime_id: str = "") -> dict[str, Any]:
    """FidelityFX SDK status, VRAM tier and what to suggest for the active runtime."""
    rt = STATE.get_runtime(runtime_id or None)
    adapter = runtime_adapters.adapter_for(rt)
    mode = runtime_adapters.launch_mode(rt, STATE.config)
    overrides = dict((STATE.config.get("runtime_overrides") or {}).get(str(rt.get("id")), {}) or {})
    tier = _vram_tier()
    flags = (adapter or {}).get("flags") or {}
    suggest: dict[str, Any] = {}
    if tier.get("texture_budget_mb") and "texture_budget_mb" in flags and "texture_budget_mb" not in overrides:
        suggest["texture_budget_mb"] = tier["texture_budget_mb"]
    ffx = _ffx_state()
    need = "required" if runtime_adapters.ffx_required(adapter, overrides) and mode == "native" else ((adapter or {}).get("ffx_need") and "optional") or ""
    handoff = bool(runtime_adapters.own_launcher(adapter))
    if handoff:
        # Its own launcher downloads AMD FSR and sets textures itself; ViceDeck's SDK folder and budget do not reach it.
        need, suggest = "", {}
    return {"ok": True, "runtime_id": rt.get("id"), "mode": mode, "handoff": handoff, "vram": tier, "suggest": suggest,
            "auto_tier_custom": bool((STATE.config.get("app_prefs") or {}).get("vram_auto_tier", True)),
            "ffx": {**ffx, "need": need, "note": (adapter or {}).get("ffx_note", ""), "env": (adapter or {}).get("ffx_env", ""),
                    "sdk_url": gpu_features.FFX_SDK_URL, "version_hint": gpu_features.FFX_SDK_VERSION_HINT}}


def set_ffx_dir(raw: str) -> dict[str, Any]:
    raw = str(raw or "").strip()
    if not raw:
        with STATE.lock:
            STATE.config["ffx_dir"] = ""
            STATE.save_config()
        return {**gpu_features_info(), "message": "FidelityFX SDK folder cleared."}
    found = gpu_features.find_ffx_dir(raw)
    if not found["ok"]:
        return {"ok": False, "error": found.get("error") or "Not a FidelityFX SDK folder.", "ffx": found}
    with STATE.lock:
        STATE.config["ffx_dir"] = found["dir"]
        STATE.save_config()
    extra = "" if found["framegen"] else " Frame generation DLL not found there; upscaling only."
    return {**gpu_features_info(), "message": f"Using AMD FidelityFX from {found['dir']}.{extra}"}


def _runtime_root(rt: dict[str, Any]) -> Path:
    ws_dir = _resolve_path(str(STATE.config.get("workspace_dir") or "./workspace"))
    safe_rid = re.sub(r"[^A-Za-z0-9._-]+", "_", str(rt.get("id") or "")).strip("._") or "runtime"
    return (ws_dir / "runtimes" / safe_rid).resolve()


def runtime_builds(runtime_id: str = "") -> dict[str, Any]:
    """Downloaded builds of a runtime: the one in use and the kept previous ones (roll back / remove)."""
    rt = STATE.get_runtime(runtime_id or None)
    root = _runtime_root(rt)
    builds = runtime_versions.list_builds(root)
    exe = _find_runtime_exe(rt)
    try:
        uses_release = exe.is_file() and (root / runtime_versions.CURRENT).resolve() in exe.resolve().parents
    except OSError:
        uses_release = False
    return {"ok": True, "runtime_id": rt.get("id"), "builds": builds, "uses_release": uses_release, "keep": runtime_versions.KEEP,
            "note": "" if builds else "No downloaded builds yet. Download a release to start keeping versions."}


def runtime_build_action(runtime_id: str, action: str, build_id: str) -> dict[str, Any]:
    with STATE.lock:
        if STATE.game_proc and STATE.game_proc.poll() is None:
            return {"ok": False, "error": "Stop the game first."}
    rt = STATE.get_runtime(runtime_id or None)
    root = _runtime_root(rt)
    if action == "rollback":
        res = runtime_versions.rollback(root, build_id)
        if res.get("ok"):
            with STATE.lock:
                for r in STATE.config.get("runtimes", []):
                    if r.get("id") == rt.get("id"):
                        r["release_tag"] = res.get("tag") or r.get("release_tag", "")
                STATE.save_config()
            STATE.append_log(f"[runtime] {rt.get('name', rt.get('id'))}: switched to build {res.get('tag') or build_id}; the previous one is kept.")
            res["message"] = f"Now using {res.get('tag') or build_id}. The build you had is kept and can be switched back."
    elif action == "remove":
        res = runtime_versions.remove(root, build_id)
        if res.get("ok"):
            res["message"] = f"Removed kept build {build_id}."
    else:
        return {"ok": False, "error": "Unknown action."}
    return {**runtime_builds(str(rt.get("id"))), **res}


def runtime_launch_info(runtime_id: str = "") -> dict[str, Any]:
    """Adapter, launch mode and supported overrides of a runtime, for the Graphics page."""
    rt = STATE.get_runtime(runtime_id or None)
    adapter = runtime_adapters.adapter_for(rt)
    mode = runtime_adapters.launch_mode(rt, STATE.config)
    overrides = dict((STATE.config.get("runtime_overrides") or {}).get(str(rt.get("id")), {}) or {})
    own = runtime_adapters.own_launcher(adapter)
    if own:
        # Nothing ViceDeck sets reaches a runtime that only starts from its own launcher: show no overrides or presets.
        launcher = _find_own_launcher(rt, adapter, _find_runtime_exe(rt))
        return {"ok": True, "runtime_id": rt.get("id"), "mode": "native", "has_native": True, "has_custom": False,
                "handoff": {"label": own.get("label") or "", "exe": own["exe"][0], "found": bool(launcher), "path": str(launcher or "")},
                "verified": bool(adapter.get("verified")), "native_label": adapter.get("native_label", ""),
                "groups": runtime_adapters.load().get("groups", {}), "flags": {}, "overrides": {},
                "settings_file": "", "settings_menu": "", "note": runtime_adapters.describe(adapter, "native"),
                "quick_presets": [], "tools": [], "gpu_name": ""}
    return {"ok": True, "runtime_id": rt.get("id"), "mode": mode, "has_native": adapter is not None, "has_custom": True, "handoff": None,
            "verified": bool((adapter or {}).get("verified")), "native_label": (adapter or {}).get("native_label", ""),
            "groups": runtime_adapters.load().get("groups", {}),
            "flags": (adapter or {}).get("flags") or {}, "overrides": runtime_adapters.clean_overrides(adapter, overrides) if adapter else {},
            "settings_file": (adapter or {}).get("settings_file", ""), "settings_menu": (adapter or {}).get("settings_menu", ""),
            "note": runtime_adapters.describe(adapter, mode), **_quick_presets_info(adapter, overrides)}


def _quick_presets_info(adapter: dict[str, Any] | None, overrides: dict[str, Any]) -> dict[str, Any]:
    """One-click settings for this engine (built from flags its author documents), the one matching the saved
    overrides, and the one that fits this PC's graphics card best."""
    if not adapter:
        return {"quick_presets": [], "tools": [], "gpu_name": ""}
    try:
        gpu = playability.detect_gpu_once()
    except Exception:
        gpu = {}
    gpu_name = str(gpu.get("gpu_name") or gpu.get("name") or "")
    current = runtime_adapters.clean_overrides(adapter, overrides)
    out, best = [], ""
    for qp in adapter.get("quick_presets") or []:
        ov = runtime_adapters.clean_overrides(adapter, qp.get("overrides") or {})
        pat = str(qp.get("match") or "")
        fits = bool(pat and gpu_name and re.search(pat, gpu_name, re.I))
        if fits and not best:
            best = str(qp.get("id"))
        out.append({"id": qp.get("id"), "label": qp.get("label"), "note": qp.get("note", ""), "overrides": ov,
                    "active": ov == current})
    for qp in out:
        qp["recommended"] = qp["id"] == best
    tools = [{"id": t.get("id"), "label": t.get("label"), "note": t.get("note", "")} for t in adapter.get("tools") or []]
    return {"quick_presets": out, "tools": tools, "gpu_name": gpu_name}


def run_runtime_tool(runtime_id: str, tool_id: str) -> dict[str, Any]:
    """Run one of the engine's own helper commands (e.g. `victory get-dlss`) as a background job, by the user's click."""
    rt = STATE.get_runtime(runtime_id or None)
    adapter = runtime_adapters.adapter_for(rt) or {}
    tool = next((t for t in adapter.get("tools") or [] if t.get("id") == tool_id), None)
    if not tool:
        return {"ok": False, "error": "This game engine has no such helper."}
    exe = _find_runtime_exe(rt)
    if not exe.is_file():
        return {"ok": False, "error": "Get the game engine first (Repositories or the setup's step 2)."}
    args = [str(a) for a in tool.get("args") or []]
    return start_background_job(f"engine:{tool_id}", [str(exe), *args], exe.parent)


def set_runtime_launch(runtime_id: str, mode: str | None = None, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    rt = STATE.get_runtime(runtime_id or None)
    rid = str(rt.get("id"))
    adapter = runtime_adapters.adapter_for(rt)
    with STATE.lock:
        if mode is not None:
            if mode not in runtime_adapters.MODES:
                return {"ok": False, "error": "mode must be 'native' or 'custom'."}
            if mode == "native" and not adapter:
                return {"ok": False, "error": "ViceDeck has no native start for this runtime yet; it uses Custom mode."}
            own = runtime_adapters.own_launcher(adapter)
            if mode == "custom" and own:
                return {"ok": False, "error": f"{own.get('label') or 'This runtime'} starts only from its own launcher, so ViceDeck can't start it with its own settings."}
            STATE.config.setdefault("runtime_launch_modes", {})[rid] = mode
        if overrides is not None and adapter:
            STATE.config.setdefault("runtime_overrides", {})[rid] = runtime_adapters.clean_overrides(adapter, overrides)
        STATE.save_config()
    return {**runtime_launch_info(rid), "state": STATE.snapshot()}


def preview_launch(opts: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = build_launch_spec(opts, stage_files=False)
    overlay_dir = _resolve_path(STATE.config["game"]["mods_dir"]) / "overlay"
    staged_preview = [str(p.relative_to(overlay_dir)).replace("\\", "/") for p in overlay_dir.rglob("*") if p.is_file()] if overlay_dir.is_dir() else []
    eff = dict(sorted(spec["eff_env"].items()))
    disp_cmd = [_portable_preview_path(part) for part in spec["cmd"]]
    disp_cwd = _portable_preview_path(spec["cwd"])
    return {
        "ok": True,
        "needs_runtime": bool(spec.get("needs_runtime")),
        "warnings": list(spec.get("warnings") or []),
        "warning": " ".join(spec.get("warnings") or []),
        "display_mode": spec.get("display_mode"),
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
        "settings_reach": settings_reach(spec["eff_env"]),
        "launch_mode": spec.get("launch_mode"),
        "launch_mode_note": spec.get("launch_mode_note"),
        "runtime_env": {k: v for k, v in sorted(spec["proc_env"].items()) if os.environ.get(k) != v},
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
        # Reset settings, not the user's own sources: local runtimes/presets, added repos, scan folders stay.
        kept = user_data.rehydrate(default_cfg, user_data.extract_user_items(STATE.config, json.loads(CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8-sig"))))
        STATE.config = default_cfg
        STATE.save_config()
    STATE.append_log(f"[settings] Reset configuration to defaults (keep_paths={keep_paths}); kept {len(kept)} of your own item(s).")
    return {"ok": True, "state": STATE.snapshot()}


# ---------------------------------------------------------------------------------------------
# Local repos / folders / zips (app/local_sources.py does the detection).
# A local runtime becomes a normal `runtimes` entry (build, Play, presets, license firewall and
# family rules all apply); mods go through install_mod_archive; presets join `presets`.
# Every add/rescan is recorded in workspace/cache/local_intel.json so ViceDeck keeps an evolving
# picture of each source (head commit, exes found, family evidence) across rescans.
# ---------------------------------------------------------------------------------------------
LOCAL_INTEL_PATH = CACHE_DIR / "local_intel.json"


def _local_intel_load() -> dict[str, Any]:
    try:
        data = json.loads(LOCAL_INTEL_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _local_intel_record(key: str, info: dict[str, Any]) -> dict[str, Any]:
    intel = _local_intel_load()
    entry = intel.get(key) if isinstance(intel.get(key), dict) else {"first_seen": time.strftime("%Y-%m-%d %H:%M"), "history": []}
    snap = {
        "at": time.strftime("%Y-%m-%d %H:%M"),
        "kind": info.get("kind"), "family": info.get("family"), "flavor": info.get("flavor"),
        "confidence": info.get("confidence"), "head": (info.get("git") or {}).get("head", ""),
        "exes": list(info.get("exe_candidates") or [])[:6], "license": info.get("license", ""),
    }
    hist = [h for h in entry.get("history", []) if isinstance(h, dict)][-19:]
    if not hist or {k: v for k, v in hist[-1].items() if k != "at"} != {k: v for k, v in snap.items() if k != "at"}:
        hist.append(snap)
    entry.update({"path": info.get("path"), "last": snap, "history": hist, "evidence": list(info.get("evidence") or [])[:12]})
    intel[key] = entry
    try:
        LOCAL_INTEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = LOCAL_INTEL_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(intel, indent=2), encoding="utf-8")
        tmp.replace(LOCAL_INTEL_PATH)
    except Exception:
        pass
    return entry


def inspect_local(path: str) -> dict[str, Any]:
    info = local_sources.inspect_local_source(path)
    if info.get("ok") and info.get("kind") == "runtime":
        # Same code family as a tracked repo? Say which, so MegaFork / firewall rules are clear.
        slug = str((info.get("git") or {}).get("slug") or "").lower()
        with STATE.lock:
            tracked = [t for t in STATE.config.get("tracked_repos", []) if isinstance(t, dict)]
            rts = [r for r in STATE.config.get("runtimes", []) if isinstance(r, dict)]
        hit = next((t for t in tracked if str(t.get("repo") or "").lower() == slug), None) if slug else None
        if hit:
            info["tracked_match"] = hit.get("repo")
            info["evidence"].append(f"same repo as tracked {hit.get('repo')}")
            if hit.get("family") and not info.get("family"):
                info["family"] = hit["family"]
        dup = next((r for r in rts if r.get("local") and str(r.get("repo_path") or "") == str(info.get("root") or info.get("path"))), None)
        if dup:
            info["already_added"] = dup.get("id")
    return info


def _extract_zip_to_local(src: Path) -> Path:
    ws_dir = _resolve_path(str(STATE.config.get("workspace_dir") or "./workspace"))
    root = (ws_dir / "local").resolve()
    dest = (root / re.sub(r"[^A-Za-z0-9._-]+", "_", src.stem).strip("._")[:60]).resolve()
    if not dest.is_relative_to(root):
        raise ValueError("Invalid destination for the zip.")
    if dest.exists():
        dest = dest.with_name(dest.name + "_" + uuid.uuid4().hex[:4])
    dest.mkdir(parents=True)
    total = 0
    with zipfile.ZipFile(src) as zf:
        for m in zf.infolist():
            if m.is_dir() or ((m.external_attr >> 16) & 0o170000) == 0o120000:
                continue
            out = runtime_fetch.safe_member_path(dest, m.filename)
            if out is None:
                continue
            total += max(0, int(m.file_size))
            if total > 4 * 1024 ** 3:
                raise ValueError("Zip expands beyond 4 GB; refusing to unpack.")
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(m) as mf, out.open("wb") as wf:
                shutil.copyfileobj(mf, wf)
    kids = [p for p in dest.iterdir()]
    return kids[0] if len(kids) == 1 and kids[0].is_dir() else dest


def add_local_source(body: dict[str, Any]) -> dict[str, Any]:
    path = str(body.get("path") or "").strip().strip('"')
    want_kind = str(body.get("kind") or "").strip().lower()
    name = str(body.get("name") or "").strip()[:80]
    activate = bool(body.get("activate", True))
    info = inspect_local(path)
    if not info.get("ok"):
        return info
    kind = want_kind if want_kind in ("runtime", "mod", "preset", "tool") else info.get("kind")
    src = Path(info["path"])
    if kind == "runtime" and info.get("is_zip"):
        try:
            folder = _extract_zip_to_local(src)
        except Exception as exc:
            return {"ok": False, "error": f"Could not unpack the zip: {exc}"}
        info = inspect_local(str(folder))
        if not info.get("ok"):
            return info
        info["kind"] = "runtime"
        if not info.get("launch_template"):
            info.update(local_sources._runtime_fields(info.get("flavor") or "generic", folder, info.get("exe_candidates") or [], info.get("git") or {}, []))
    if kind == "runtime":
        if info.get("already_added"):
            return {"ok": False, "error": f"This folder is already added as runtime '{info['already_added']}'. Use Rescan instead.", "runtime_id": info["already_added"]}
        with STATE.lock:
            ids = {str(r.get("id")) for r in STATE.config.get("runtimes", [])}
            rt = local_sources.runtime_entry(info, name=name, existing_ids=ids)
            STATE.config.setdefault("runtimes", []).append(rt)
            if activate:
                STATE.config["active_runtime"] = rt["id"]
            STATE.save_config()
        found = _find_runtime_exe(rt)
        _local_intel_record(rt["id"], info)
        STATE.append_log(f"[local] Added runtime '{rt['name']}' ({rt['family']}) from {rt['repo_path']}.")
        return {"ok": True, "kind": "runtime", "runtime": rt, "runtime_id": rt["id"], "exe_found": found.is_file(),
                "exe_path": str(found) if found.is_file() else "", "info": info, "state": STATE.snapshot(),
                "message": f"Added {rt['name']} as a runtime" + ("" if found.is_file() else " (build it before playing)") + "."}
    if kind in ("mod", "tool"):
        tmp_zip: Path | None = None
        try:
            if src.is_dir():
                tmp_zip = LOGS_DIR / f"local_mod_{uuid.uuid4().hex[:8]}.zip"
                with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                    for f in local_sources._walk(src):
                        zf.write(f, f.relative_to(src).as_posix())
                res = install_mod_archive({"source_path": str(tmp_zip), "name": name or src.name,
                                           "description": f"Added from local folder {src}. " + "; ".join(info.get("evidence") or [])[:200]})
            else:
                res = install_mod_archive({"source_path": str(src), "name": name or src.stem})
        finally:
            if tmp_zip:
                tmp_zip.unlink(missing_ok=True)
        if res.get("ok"):
            _local_intel_record(f"mod:{src}", info)
        res["kind"] = kind
        res["info"] = info
        return res
    if kind == "preset":
        preset = info.get("preset") or {}
        if not preset.get("env"):
            return {"ok": False, "error": "No preset settings found in that file."}
        with STATE.lock:
            presets = STATE.config.setdefault("presets", {})
            pid = "local_" + re.sub(r"[^a-z0-9]+", "_", (name or preset.get("name") or "preset").lower()).strip("_")[:40]
            base, i = pid, 2
            while pid in presets:
                pid, i = f"{base}_{i}", i + 1
            presets[pid] = {"label": (name or preset.get("name") or pid)[:80], "console": "profile-s",
                            "description": preset.get("description") or f"Imported from {src.name}.", "env": preset["env"], "local": True}
            if activate:
                STATE.config["active_preset"] = pid
            STATE.save_config()
        return {"ok": True, "kind": "preset", "preset_id": pid, "state": STATE.snapshot(), "message": f"Imported preset {pid}."}
    return {"ok": False, "error": "Could not tell what this is. Pick a type (runtime, mod or preset) and try again.", "info": info}


def list_local_sources() -> dict[str, Any]:
    intel = _local_intel_load()
    with STATE.lock:
        rts = [dict(r) for r in STATE.config.get("runtimes", []) if isinstance(r, dict) and r.get("local")]
        presets = {k: v for k, v in (STATE.config.get("presets") or {}).items() if isinstance(v, dict) and v.get("local")}
    rows = []
    for rt in rts:
        exe = _find_runtime_exe(rt)
        # A folder that is gone (unplugged drive, moved checkout) is shown as unavailable, never dropped.
        avail = _resolve_path(str(rt.get("repo_path") or "")).exists() if rt.get("repo_path") else exe.is_file()
        rows.append({"id": rt["id"], "kind": "runtime", "name": rt.get("name"), "family": rt.get("family"), "path": rt.get("repo_path"),
                     "available": bool(avail), "exe_found": exe.is_file(), "exe_path": str(exe) if exe.is_file() else "", "build": bool(rt.get("build_cmd")),
                     "intel": intel.get(rt["id"], {})})
    for pid, p in presets.items():
        rows.append({"id": pid, "kind": "preset", "name": p.get("label"), "path": "", "intel": {}})
    return {"ok": True, "sources": rows}


def rescan_local_runtime(rid: str) -> dict[str, Any]:
    with STATE.lock:
        rt = next((r for r in STATE.config.get("runtimes", []) if r.get("id") == rid and r.get("local")), None)
    if not rt:
        return {"ok": False, "error": f"No local runtime '{rid}'."}
    info = inspect_local(str(rt.get("repo_path") or ""))
    if not info.get("ok"):
        return info
    with STATE.lock:
        for r in STATE.config.get("runtimes", []):
            if r.get("id") == rid:
                if info.get("exe_candidates"):
                    r["exe_candidates"] = info["exe_candidates"][:6]
                if info.get("family") and r.get("family") in ("", "independent", None):
                    r["family"] = info["family"]
                if info.get("license") and not r.get("license"):
                    r["license"] = info["license"]
        STATE.save_config()
    entry = _local_intel_record(rid, info)
    exe = _find_runtime_exe(next(r for r in STATE.config["runtimes"] if r.get("id") == rid))
    return {"ok": True, "runtime_id": rid, "info": info, "intel": entry, "exe_found": exe.is_file(), "exe_path": str(exe) if exe.is_file() else "", "state": STATE.snapshot()}


def remove_local_runtime(rid: str) -> dict[str, Any]:
    with STATE.lock:
        before = len(STATE.config.get("runtimes", []))
        STATE.config["runtimes"] = [r for r in STATE.config.get("runtimes", []) if not (r.get("id") == rid and r.get("local"))]
        if len(STATE.config["runtimes"]) == before:
            return {"ok": False, "error": f"No local runtime '{rid}'."}
        if STATE.config.get("active_runtime") == rid and STATE.config["runtimes"]:
            STATE.config["active_runtime"] = STATE.config["runtimes"][0]["id"]
        STATE.save_config()
    return {"ok": True, "removed": rid, "state": STATE.snapshot(), "message": "Removed from ViceDeck (your folder was not touched)."}


def discover_local(extra_dirs: list[str] | None = None) -> dict[str, Any]:
    """Look for runtime checkouts/builds people already have on disk (Downloads, Desktop, GitHub folders...)."""
    with STATE.lock:
        saved = [str(d) for d in STATE.config.get("local_scan_dirs", []) if str(d or "").strip()]
        known = {str(_resolve_path(str(r.get("repo_path") or ""))).lower() for r in STATE.config.get("runtimes", []) if r.get("repo_path")}
        ws_raw = str(STATE.config.get("workspace_dir") or "./workspace")
    ws = _resolve_path(ws_raw)
    extra = [*(extra_dirs or []), *saved, str(ROOT.parent), str(ws / "local")]
    roots = local_sources.default_discover_roots(extra=extra)
    roots = [r for r in roots if not str(r).lower().startswith(str(ws / "runtimes").lower())]
    found = local_sources.discover_local_sources(roots, skip=known)
    found = [f for f in found if not str(f["path"]).lower().startswith(str(ws / "runtimes").lower())]
    return {"ok": True, "roots": [str(r) for r in roots], "found": found,
            "message": f"Found {sum(1 for f in found if not f['already_added'])} new local runtime folder(s)." if found else "No runtime checkouts found in the usual folders. Use Browse to pick one."}


def _runtime_flavor(rt: dict[str, Any]) -> str:
    fl = str(rt.get("local_flavor") or "").lower()
    if fl:
        return fl
    tmpl = " ".join(str(t) for t in rt.get("launch_template") or [])
    if " play " in f" {tmpl} ":
        return "kelvaroq"
    if str(rt.get("family") or "") == "victory":
        return "victory"
    if str(rt.get("family") or "") == "leonida":
        return "leonida"
    return ""


def warm_shaders_cmd(rt: dict[str, Any], exe: Path, game_dir: Path) -> list[str]:
    """Shader pre-build command per runtime CLI (VIctory forks use `translate`, verified from their main.rs)."""
    if _runtime_flavor(rt) == "victory":
        rpf = game_dir / "shaders.rpf"
        jobs = str(max(2, (os.cpu_count() or 4) // 2))
        return [str(exe), "translate", "--cache", "--pipelines", "--jobs", jobs, str(rpf if rpf.is_file() else game_dir)]
    return [str(exe), "shaders", str(game_dir)]


BENCH_RESULTS_PATH = CACHE_DIR / "bench_results.json"
SESSION_WARMUP_S = 20
BENCH_WARMUP_S = 30


def _runtime_build_id(exe: Path) -> str:
    try:
        st = exe.stat()
        return f"{st.st_size}-{int(st.st_mtime)}"
    except OSError:
        return ""


def _bench_load() -> list[dict[str, Any]]:
    try:
        data = json.loads(BENCH_RESULTS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _bench_save(rows: list[dict[str, Any]]) -> None:
    try:
        BENCH_RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = BENCH_RESULTS_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        tmp.replace(BENCH_RESULTS_PATH)
    except Exception:
        pass


def _is_first_run(rid: str, build: str) -> bool:
    """No earlier session or benchmark of this runtime build: its shaders are probably still compiling."""
    return not any(isinstance(r, dict) and r.get("runtime_id") == rid and str(r.get("runtime_build") or "") == build for r in _bench_load())


def _record_row(kind: str, meta: dict[str, Any], summary: dict[str, Any], exit_code: int | None) -> dict[str, Any]:
    if meta.get("cold_cache") and summary.get("valid"):
        summary = {**summary, "valid": False, "cold_cache": True,
                   "reason": "First run of this runtime build: shaders were still compiling, so it is not used for recommendations."}
    row = benchmark.make_row(kind, meta.get("runtime") or {}, meta.get("preset") or "", meta.get("gpu") or STATE.hw_stats or {},
                             summary, time.strftime("%Y-%m-%d %H:%M"), exit_code, meta.get("build") or "", meta.get("env_digest") or "")
    _bench_save(benchmark.add_result(_bench_load(), row))
    STATE.broadcast("bench_result", row)
    return row


def record_session_result(exit_code: int) -> dict[str, Any] | None:
    """After every play session: keep its fps stats (warm-up skipped) so recommendations learn from real play."""
    meta = getattr(STATE, "session_meta", None) or {}
    samples = list(getattr(STATE, "fps_samples", None) or [])
    bench = getattr(STATE, "bench", None)
    if not meta or meta.get("bench_recorded") or (bench and bench.get("state") == "running"):
        return None  # benchmark thread records its own row
    end = time.time()
    if end - float(meta.get("start") or end) < benchmark.MIN_SESSION_S and exit_code == 0:
        return None
    summary = benchmark.summarize(samples, float(meta["start"]) + SESSION_WARMUP_S, end)
    if not summary.get("valid") and exit_code == 0:
        return None
    row = _record_row("session", meta, summary, exit_code)
    if summary.get("valid"):
        STATE.append_log(f"[bench] Session: {summary['avg_fps']} fps avg, {summary['low1_fps']} 1% low, {summary['freezes']} freeze(s) over {int(summary['duration_s'])} s.")
    return row


SESSION_HISTORY_PATH = CACHE_DIR / "session_history.json"


_LAST_SESSION_CACHE: dict[str, Any] = {"mtime": None, "row": None}


def _last_session() -> dict[str, Any] | None:
    """Newest history row, re-read only when the file changes (snapshots are frequent)."""
    try:
        mt = SESSION_HISTORY_PATH.stat().st_mtime
    except OSError:
        return None
    if _LAST_SESSION_CACHE["mtime"] != mt:
        _LAST_SESSION_CACHE.update(mtime=mt, row=(session_flow.load_history(SESSION_HISTORY_PATH) or [None])[0])
    return _LAST_SESSION_CACHE["row"]


def record_session_history(exit_code: int, crash: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Every session that started, for the Home card and "Launch same again" (benchmarks included)."""
    meta = getattr(STATE, "session_meta", None) or {}
    if not meta or meta.get("history_recorded"):
        return None
    meta["history_recorded"] = True
    summary = benchmark.summarize(list(getattr(STATE, "fps_samples", None) or []), float(meta.get("start") or 0) + SESSION_WARMUP_S, time.time())
    row = session_flow.history_row(meta, summary, exit_code, crash)
    session_flow.add_history(SESSION_HISTORY_PATH, row)
    STATE.broadcast("session_history", row)
    return row


def session_history() -> dict[str, Any]:
    with STATE.lock:
        known = {str(r.get("id")) for r in STATE.config.get("runtimes", [])}
    rows = session_flow.load_history(SESSION_HISTORY_PATH)
    for r in rows:
        r["can_replay"] = r.get("runtime_id") in known
    return {"ok": True, "sessions": rows}


def replay_session(index: int) -> dict[str, Any]:
    """Launch same again: restore the runtime, launch mode, preset and overrides a past session used, then PLAY."""
    rows = session_flow.load_history(SESSION_HISTORY_PATH)
    if not 0 <= index < len(rows):
        return {"ok": False, "error": "That session is no longer in the history."}
    launch = rows[index].get("launch") or {}
    rid = str(launch.get("runtime_id") or rows[index].get("runtime_id") or "")
    with STATE.lock:
        if not any(r.get("id") == rid for r in STATE.config.get("runtimes", [])):
            return {"ok": False, "error": f"Runtime '{rid}' is not in your list any more."}
        STATE.config["active_runtime"] = rid
        if launch.get("mode") in runtime_adapters.MODES:
            STATE.config.setdefault("runtime_launch_modes", {})[rid] = launch["mode"]
        if isinstance(launch.get("overrides"), dict):
            STATE.config.setdefault("runtime_overrides", {})[rid] = dict(launch["overrides"])
        if launch.get("preset") in (STATE.config.get("presets") or {}):
            STATE.config["active_preset"] = launch["preset"]
        if launch.get("display_mode") in ("windowed", "borderless", "fullscreen"):
            STATE.config["display_mode"] = launch["display_mode"]
        STATE.save_config()
    return launch_game({})


def start_benchmark(duration_s: int = 180, auto_stop: bool = True) -> dict[str, Any]:
    duration_s = min(benchmark.DURATIONS, key=lambda d: abs(d - int(duration_s or 180)))
    cur = getattr(STATE, "bench", None)
    if cur and cur.get("state") == "running":
        return {"ok": False, "error": "A benchmark is already running."}
    res = launch_game({})
    if not res.get("ok"):
        return res
    bench = {"state": "running", "start": time.time(), "warmup_s": BENCH_WARMUP_S, "duration_s": duration_s, "auto_stop": auto_stop,
             "method": benchmark.METHOD}
    STATE.bench = bench

    def _run() -> None:
        meta = dict(getattr(STATE, "session_meta", None) or {})
        t0 = bench["start"] + bench["warmup_s"]
        t1 = t0 + duration_s
        exit_code: int | None = None
        while time.time() < t1 and bench["state"] == "running":
            time.sleep(0.5)
            proc = STATE.game_proc
            if proc is None or proc.poll() is not None:
                exit_code = proc.returncode if proc is not None else None
                break
        end = min(time.time(), t1)
        summary = benchmark.summarize(list(getattr(STATE, "fps_samples", None) or []), t0, end)
        if bench["state"] == "cancelled":
            bench.update(state="done", result=None)
            if isinstance(getattr(STATE, "session_meta", None), dict):
                STATE.session_meta["bench_recorded"] = True  # a cancelled run is not a result either way
            STATE.append_log("[bench] Benchmark cancelled; nothing recorded.")
            if auto_stop and STATE.game_proc is not None and STATE.game_proc.poll() is None:
                stop_active_process(include_jobs=False)
            STATE.broadcast("bench_done", {})
            return
        if end < t1 - 1:
            summary.update(valid=False, reason=f"The game exited after {int(end - bench['start'])} s, before the benchmark finished.")
        row = _record_row("bench", meta, summary, exit_code if exit_code is not None else 0)
        if isinstance(getattr(STATE, "session_meta", None), dict):
            STATE.session_meta["bench_recorded"] = True
        bench.update(state="done", result=row)
        if summary.get("valid"):
            STATE.append_log(f"[bench] {benchmark.METHOD} {duration_s}s: {summary['avg_fps']} fps avg, {summary['low1_fps']} 1% low, {summary['freezes']} freeze(s).")
        else:
            STATE.append_log(f"[bench] Benchmark not valid: {summary.get('reason')}")
        if auto_stop and STATE.game_proc is not None and STATE.game_proc.poll() is None:
            stop_active_process(include_jobs=False)
        STATE.broadcast("bench_done", row)

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "message": f"Benchmark started: {BENCH_WARMUP_S} s warm-up, then {duration_s} s measured. Play normally (drive or walk the same route each time for comparable numbers).",
            "duration_s": duration_s, "warmup_s": BENCH_WARMUP_S}


def runtime_bench_info(rt: dict[str, Any] | None = None) -> dict[str, Any]:
    """Does the active runtime measure itself (KLBF BM-v1, Hydra world bench)? From its adapter's ``bench`` block."""
    rt = rt or STATE.get_runtime()
    adapter = runtime_adapters.adapter_for(rt)
    spec = (adapter or {}).get("bench") or {}
    own = runtime_adapters.own_launcher(adapter)
    if own:
        return {"available": False, "kind": spec.get("kind", ""), "label": spec.get("label", ""), "source": spec.get("source", ""),
                "note": f"{own.get('label') or 'This runtime'} runs its benchmark from its own launcher; ViceDeck can't start it there."}
    return {"available": bool(spec), "kind": spec.get("kind", ""), "label": spec.get("label", ""), "note": spec.get("note", ""),
            "source": spec.get("source", "")}


def start_runtime_bench(duration_s: int = 300) -> dict[str, Any]:
    """Start the runtime in its own benchmark mode, wait for it to exit, then record the result it reports."""
    rt = STATE.get_runtime()
    adapter = runtime_adapters.adapter_for(rt)
    spec = (adapter or {}).get("bench") or {}
    own = runtime_adapters.own_launcher(adapter)
    if own:
        return {"ok": False, "error": f"{own.get('label') or 'This runtime'} starts only from its own launcher: run its benchmark there."}
    if not spec:
        return {"ok": False, "error": "This runtime has no built-in benchmark. Use ViceDeck's benchmark instead."}
    cur = getattr(STATE, "bench", None)
    if cur and cur.get("state") == "running":
        return {"ok": False, "error": "A benchmark is already running."}
    seconds = max(60, min(1800, int(duration_s or 300)))
    env = {str(k): str(v).replace("{seconds}", str(seconds)) for k, v in (spec.get("env") or {}).items()}
    STATE.runtime_bench_event = None
    started = time.time()
    res = launch_game({"extra_env": env})
    if not res.get("ok"):
        return res
    bench = {"state": "running", "start": started, "warmup_s": 0, "duration_s": seconds if spec.get("kind") == "hydra_world" else 300,
             "auto_stop": False, "method": spec.get("label", "runtime bench"), "runtime_bench": spec.get("kind")}
    STATE.bench = bench
    if isinstance(getattr(STATE, "session_meta", None), dict):
        STATE.session_meta["bench_recorded"] = True  # the runtime's own result replaces the session row
    exe = _find_runtime_exe(rt)

    def _run() -> None:
        meta = dict(getattr(STATE, "session_meta", None) or {})
        deadline = started + float(spec.get("max_s") or 1200)
        proc = STATE.game_proc
        while time.time() < deadline and bench["state"] == "running" and proc is not None and proc.poll() is None:
            time.sleep(1.0)
        exit_code = proc.returncode if proc is not None and proc.poll() is not None else None
        if bench["state"] == "cancelled":
            bench.update(state="done", result=None)
            STATE.append_log("[bench] Runtime benchmark cancelled; nothing recorded.")
            STATE.broadcast("bench_done", {})
            return
        if spec.get("kind") == "klbf_bm_v1":
            res_dir = Path(os.environ.get("KLBF_BENCH_DIR") or (exe.parent / str(spec.get("results_dir") or "bench-results")))
            found = runtime_bench.newest_klbf_result(res_dir, started - 1)
            summary = runtime_bench.read_klbf_result(found) if found else {
                "method": "KLBF BM-v1", "valid": False, "reason": f"No BM-v1 result file appeared in {res_dir}."}
        else:
            ev = getattr(STATE, "runtime_bench_event", None) or {}
            summary = runtime_bench.hydra_summary(ev) if ev.get("event") == "result" else {
                "method": "Hydra world bench", "valid": False,
                "reason": "The world never appeared (BENCH_TIMEOUT)." if ev.get("event") == "timeout" else "The runtime printed no BENCH_RESULT line."}
        if exit_code is None and bench["state"] == "running":
            summary = {**summary, "valid": False, "reason": "The runtime did not finish within the time limit."}
        row = _record_row("runtime_bench", meta, summary, exit_code)
        bench.update(state="done", result=row)
        STATE.append_log(f"[bench] {summary.get('method')}: " + (f"{summary['avg_fps']} fps avg, {summary.get('low1_fps')} 1% low"
                         + (f" · {summary.get('stamp')}" if summary.get("stamp") else "") if summary.get("valid") else f"not comparable: {summary.get('reason')}"))
        STATE.broadcast("bench_done", row)

    threading.Thread(target=_run, daemon=True).start()
    cold = bool((getattr(STATE, "session_meta", None) or {}).get("cold_cache"))
    msg = f"Started {spec.get('label', 'the runtime benchmark')}. {spec.get('note', '')}".strip()
    if cold:
        msg += " First start of this build: shaders compile during this run, so its result is shown but not compared. Run it once more afterwards."
    return {"ok": True, "message": msg, "kind": spec.get("kind"), "cold_cache": cold}


_COMPAT_CACHE: dict[str, Any] = {"key": None, "val": {}}


def compat_verdicts() -> dict[str, Any]:
    """Verdict per runtime on this PC's GPU, from session history and benchmark rows (cached by file mtimes)."""
    gpu = str((STATE.hw_stats or {}).get("gpu_name") or "")
    if gpu.strip().lower() in ("unknown", "unknown gpu", "n/a"):
        gpu = ""  # GPU not detected (yet): judge from every row instead of none
    try:
        key = (gpu, SESSION_HISTORY_PATH.stat().st_mtime if SESSION_HISTORY_PATH.exists() else 0,
               BENCH_RESULTS_PATH.stat().st_mtime if BENCH_RESULTS_PATH.exists() else 0)
    except OSError:
        key = None
    if key is not None and _COMPAT_CACHE["key"] == key:
        return _COMPAT_CACHE["val"]
    hist = session_flow.load_history(SESSION_HISTORY_PATH)
    rows = list(reversed(_bench_load()))
    same = lambda g: not gpu or not g or str(g).strip().lower() == gpu.strip().lower()  # noqa: E731
    out: dict[str, Any] = {}
    for rid in {str(r.get("runtime_id")) for r in hist} | {str(r.get("runtime_id")) for r in rows}:
        out[rid] = runtime_bench.verdict([r for r in hist if r.get("runtime_id") == rid and same(r.get("gpu"))],
                                         [r for r in rows if r.get("runtime_id") == rid and r.get("kind") in ("bench", "runtime_bench") and same(r.get("gpu"))])
    _COMPAT_CACHE.update(key=key, val=out)
    return out


PORTWATCH_CACHE_PATH = CACHE_DIR / "portwatch_tracker.json"
PORTWATCH_MAX_AGE_S = 6 * 3600
_PORTWATCH_FETCH = {"running": False, "error": ""}


def _portwatch_cached() -> dict[str, Any]:
    try:
        data = json.loads(PORTWATCH_CACHE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _portwatch_refresh() -> None:
    """Background: download PortWatch's tracker.json, keep only the normalised fields (port_tracker.normalize_portwatch)."""
    try:
        url = str(STATE.config.get("tracker_url") or "https://portwatch-vi.xyz/data/tracker.json").strip()
        if not url.startswith("https://"):
            url = "https://portwatch-vi.xyz/data/tracker.json"
        req = urllib.request.Request(url, headers={"User-Agent": "ViceDeck/2.1"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = json.loads(resp.read(8 * 1024 * 1024).decode("utf-8"))
        data = port_tracker.normalize_portwatch(raw)
        data["fetched_ts"] = time.time()
        data["fetched_at"] = time.strftime("%Y-%m-%d %H:%M")
        tmp = PORTWATCH_CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(PORTWATCH_CACHE_PATH)
        _PORTWATCH_FETCH["error"] = ""
    except Exception as exc:  # offline, blocked, or the feed changed shape
        _PORTWATCH_FETCH["error"] = str(exc)[:160]
    finally:
        _PORTWATCH_FETCH["running"] = False


PORTWATCH_SNAPSHOT_PATH = ROOT / "ui" / "data" / "portwatch_snapshot.json"  # also served to the web preview


def _portwatch_best() -> tuple[dict[str, Any], str]:
    """Newer of the live cache and the snapshot shipped in the repo (tools/refresh_port_tracker.py updates it)."""
    cached = _portwatch_cached()
    try:
        snap = json.loads(PORTWATCH_SNAPSHOT_PATH.read_text(encoding="utf-8"))
        snap = snap if isinstance(snap, dict) else {}
    except Exception:
        snap = {}
    if cached.get("efforts") and str(cached.get("updated") or "") >= str(snap.get("updated") or ""):
        return cached, "live"
    if snap.get("efforts"):
        return snap, "snapshot"
    return cached, "live"


def port_tracker_overview(refresh: bool = False) -> dict[str, Any]:
    """Port Tracker tab: stage ladder, your PC, leaderboard. Every value is tagged you / community / claim."""
    live_cache = _portwatch_cached()
    cached, feed_source = _portwatch_best()
    stale = time.time() - float(live_cache.get("fetched_ts") or 0) > PORTWATCH_MAX_AGE_S
    if (refresh or stale) and not _PORTWATCH_FETCH["running"]:
        _PORTWATCH_FETCH["running"] = True
        threading.Thread(target=_portwatch_refresh, daemon=True, name="portwatch").start()
    efforts = list(cached.get("efforts") or [])
    with STATE.lock:
        hw = dict(STATE.hw_stats or {})
        runtimes = [dict(r) for r in STATE.config.get("runtimes", [])]
        low_overhead = bool((STATE.config.get("app_prefs") or {}).get("low_overhead_game_mode", True))
    gpu = str(hw.get("gpu_name") or "")
    if gpu.strip().lower() in ("unknown", "unknown gpu", "n/a"):
        gpu = ""
    same = lambda g: not gpu or not g or str(g).strip().lower() == gpu.strip().lower()  # noqa: E731
    hist = [r for r in session_flow.load_history(SESSION_HISTORY_PATH) if same(r.get("gpu"))]
    rows = [r for r in reversed(_bench_load()) if same(r.get("gpu"))]
    known = {str(r.get("id")) for r in runtimes}
    for r in hist + rows:  # local folders and removed runtimes still have results worth showing
        rid = str(r.get("runtime_id") or "")
        if rid and rid not in known:
            known.add(rid)
            runtimes.append({"id": rid, "name": r.get("runtime_name") or rid, "family": r.get("family") or "", "installed": False})
    locals_by_id: dict[str, dict[str, Any]] = {}
    for rt in runtimes:
        rid = str(rt.get("id"))
        h = [r for r in hist if r.get("runtime_id") == rid]
        b = [r for r in rows if r.get("runtime_id") == rid]
        if h or b:
            ev = port_tracker.local_evidence(rid, h, b)
            ev["name"] = rt.get("name") or rid
            ev["history"] = benchmark.history_for(b, rid, 8)
            locals_by_id[rid] = ev
    board = port_tracker.leaderboard(runtimes, locals_by_id, compat_verdicts(), efforts)
    ladder = port_tracker.stage_ladder(list(locals_by_id.values()), efforts)
    caps = runtime_caps.load()
    for row in board:
        up = str(row.get("upstream") or "")
        names = ((caps or {}).get("runtimes") or {}).get(up) if up else None
        row["reads_settings"] = len(names) if isinstance(names, list) else None
    pc = port_tracker.pc_summary(hw, hist[0] if hist else None, low_overhead)
    pc["recent"] = port_tracker.recent_sessions(hist)
    return {"ok": True, "ladder": ladder, "pc": pc,
            "board": board, "community": {"updated": cached.get("updated") or "", "fetched_at": cached.get("fetched_at") or cached.get("saved_at") or "",
                                          "source": feed_source,
                                          "count": len(efforts), "efforts": efforts, "refreshing": _PORTWATCH_FETCH["running"],
                                          "error": _PORTWATCH_FETCH["error"]},
            "constants": {"console_fps": port_tracker.CONSOLE_FPS, "plays_fps": runtime_bench.PLAYS_FPS,
                          "freeze_gap_s": benchmark.FREEZE_GAP_S, "freeze_fps": benchmark.FREEZE_FPS,
                          "min_samples": benchmark.MIN_SAMPLES},
            "low_overhead": low_overhead}


def cancel_benchmark() -> dict[str, Any]:
    bench = getattr(STATE, "bench", None)
    if not bench or bench.get("state") != "running":
        return {"ok": False, "error": "No benchmark is running."}
    bench["state"] = "cancelled"
    return {"ok": True, "message": "Benchmark cancelled."}


def learned_recommendation(runtime_id: str = "") -> dict[str, Any]:
    """Best preset for the active (or given) runtime on this GPU, from your own results."""
    with STATE.lock:
        gpu = str((STATE.hw_stats or {}).get("gpu_name") or "")
        presets = dict(STATE.config.get("presets") or {})
        rid = runtime_id or str(STATE.config.get("active_runtime") or "")
    best = benchmark.best_presets(_bench_load(), gpu, {**presets, "native": {"label": "Runtime's own settings"}})
    try:
        mode = runtime_adapters.launch_mode(STATE.get_runtime(rid or None), STATE.config)
    except UnknownRuntimeError:
        mode = "custom"
    return {"runtime_id": rid, "gpu": gpu, "best": best.get(rid), "all": best, "mode": mode}


def bench_overview(runtime_id: str = "") -> dict[str, Any]:
    rows = _bench_load()
    bench = getattr(STATE, "bench", None) or {}
    live = None
    if bench.get("state") == "running":
        el = time.time() - bench["start"]
        live = {"elapsed_s": int(el), "warmup_s": bench["warmup_s"], "duration_s": bench["duration_s"],
                "phase": "warm-up" if el < bench["warmup_s"] else "measuring", "runtime_bench": bench.get("runtime_bench") or "",
                "method": bench.get("method") or ""}
    rec = learned_recommendation(runtime_id)
    return {"ok": True, "method": benchmark.METHOD, "durations": list(benchmark.DURATIONS), "running": live,
            "history": benchmark.history_for(rows, runtime_id), "learned": rec, "total": len(rows),
            "runtime_bench": runtime_bench_info()}


PREBUILD_STATE_PATH = CACHE_DIR / "prebuild_state.json"


def _prebuild_load() -> dict[str, Any]:
    try:
        data = json.loads(PREBUILD_STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _prebuild_save(rid: str, st: dict[str, Any]) -> None:
    allst = _prebuild_load()
    st = dict(st)
    st["attempts"] = list(st.get("attempts") or [])[-12:]
    allst[rid] = st
    try:
        PREBUILD_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PREBUILD_STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(allst, indent=2), encoding="utf-8")
        tmp.replace(PREBUILD_STATE_PATH)
    except Exception:
        pass


def _prebuild_skip_file(rt: dict[str, Any]) -> Path:
    return _resolve_path(str(rt.get("cache_dir") or f"./workspace/cache/{rt.get('id')}")) / "skip-pipelines.txt"


def prebuild_skip_ids(rt: dict[str, Any]) -> list[str]:
    """Pipelines to skip for this runtime: ViceDeck's learned list + the runtime's own crash files."""
    exe = _find_runtime_exe(rt)
    game_dir = _resolve_path(STATE.config.get("game", {}).get("game_dir", ""))
    extra = shader_prebuild.crash_file_candidates(game_dir, exe.parent if exe.is_file() else Path(), _resolve_path(str(rt.get("repo_path") or "")))
    return shader_prebuild.merge_crash_files([_prebuild_skip_file(rt), *extra])


def prebuild_status(rid: str = "") -> dict[str, Any]:
    with STATE.lock:
        rt = STATE.get_runtime(rid or None)
    st = _prebuild_load().get(rt["id"]) or {}
    return {"ok": True, "runtime_id": rt["id"], "supported": _runtime_flavor(rt) == "victory", "state": st,
            "skipped": prebuild_skip_ids(rt), "running": STATE.job_kind == f"prebuild:{rt['id']}"}


def clear_prebuild_skips(rid: str = "") -> dict[str, Any]:
    with STATE.lock:
        rt = STATE.get_runtime(rid or None)
    f = _prebuild_skip_file(rt)
    f.unlink(missing_ok=True)
    st = _prebuild_load().get(rt["id"]) or {}
    st["skipped"] = []
    _prebuild_save(rt["id"], st)
    return {"ok": True, "message": "Cleared ViceDeck's skip list. Run the pre-build again to re-test those pipelines."}


def start_prebuild(rid: str = "", max_attempts: int = shader_prebuild.DEFAULT_MAX_ATTEMPTS) -> dict[str, Any]:
    """Run the runtime's resumable pipeline pre-build, retrying after driver crashes (KLBF Lab idea).

    Each attempt: ``translate --cache --pipelines`` with VICTORY_SKIP_PIPELINES = learned crashers.
    After a non-zero exit, the pipeline being compiled is added to the skip list and it runs again
    (the runtime's cache keeps finished work), until it ends cleanly, stops making progress, or
    ``max_attempts`` is reached. Cancel stops the current attempt and the retries.
    """
    with STATE.lock:
        rt = STATE.get_runtime(rid or None)
        if STATE.job_proc and STATE.job_proc.poll() is None:
            return {"ok": False, "error": "Another build/warm job is currently running."}
        exe = _find_runtime_exe(rt)
        game_dir = _resolve_path(STATE.config["game"]["game_dir"])
        eff_env, _mods = STATE.resolve_effective_env(safe_mode=False)
    if not exe.is_file():
        return {"ok": False, "needs_runtime": True, "error": f"Runtime '{rt.get('name', rt['id'])}' is not built or downloaded yet (expected at {exe})."}
    if not game_dir.is_dir():
        return {"ok": False, "error": f"Game folder not found: {game_dir}. Set it in the setup wizard first."}
    if _runtime_flavor(rt) != "victory":
        return start_background_job(f"shaders:{rt['id']}", warm_shaders_cmd(rt, exe, game_dir), game_dir)
    kind = f"prebuild:{rt['id']}"
    head = ""
    try:
        head = f"{exe.stat().st_size}-{int(exe.stat().st_mtime)}"
    except OSError:
        pass
    prev = _prebuild_load().get(rt["id"]) or {}
    st = shader_prebuild.new_state(rt["id"], head)
    st["skipped"] = prebuild_skip_ids(rt)
    if prev.get("runtime_head") == head and prev.get("status") in ("running", "failed", "cancelled"):
        st["resumed_from"] = prev.get("progress")
    cancel_flag = {"stop": False}
    STATE.prebuild_cancel = cancel_flag

    def _attempt_env() -> dict[str, str]:
        env = _build_runtime_proc_env(dict(eff_env), env_prefix=str(rt.get("env_prefix") or "VICTORY_"))
        if st["skipped"]:
            env["VICTORY_SKIP_PIPELINES"] = shader_prebuild.skip_env_value(st["skipped"], env.get("VICTORY_SKIP_PIPELINES", ""))
        return env

    def _run() -> None:
        while True:
            n = len(st["attempts"]) + 1
            cmd = warm_shaders_cmd(rt, exe, game_dir)
            with STATE.lock:
                STATE.status = "BUILDING"; STATE.job_kind = kind
                STATE.append_log(f"[prebuild] Attempt {n}: $ {' '.join(cmd)}" + (f" (skipping {len(st['skipped'])} pipeline(s))" if st["skipped"] else ""))
                try:
                    proc = subprocess.Popen(cmd, cwd=str(game_dir), env=_attempt_env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True, bufsize=1, errors="replace", creationflags=_no_win_flag(), start_new_session=(os.name != "nt"))
                except Exception as exc:
                    st["status"], st["message"] = "failed", f"Could not start the pre-build: {exc}"
                    break
                STATE.job_proc = proc
            lines: list[str] = []
            last_emit = 0.0
            for line in proc.stdout or []:
                STATE.append_log(line)
                lines.append(line.rstrip("\n"))
                if len(lines) > 400:
                    del lines[:200]
                prog = shader_prebuild.parse_progress(line)
                if prog and time.time() - last_emit > 1.0:
                    last_emit = time.time()
                    st["progress"] = list(prog)
                    STATE.broadcast("prebuild", {"runtime_id": rt["id"], "attempt": n, "progress": st["progress"]})
            rc = proc.wait()
            att = shader_prebuild.record_attempt(st, rc, lines, cancelled=cancel_flag["stop"], at=time.strftime("%Y-%m-%d %H:%M:%S"))
            if att.get("suspect"):
                shader_prebuild.save_skip(_prebuild_skip_file(rt), st["skipped"], note=f"{rt.get('name', rt['id'])}")
                STATE.append_log(f"[prebuild] Attempt {n} crashed (exit {rc}) while compiling pipeline {att['suspect']}; it will be skipped." + (f" {att['hint']}" if att.get("hint") else ""))
            elif rc != 0 and not cancel_flag["stop"]:
                STATE.append_log(f"[prebuild] Attempt {n} ended with exit {rc}." + (f" {att['hint']}" if att.get("hint") else ""))
            again, why = shader_prebuild.should_retry(st, max_attempts)
            _prebuild_save(rt["id"], st)
            if not again:
                if why:
                    st["status"], st["message"] = "failed", why
                break
            STATE.append_log("[prebuild] Resuming pre-build (finished pipelines are kept in the cache)...")
        _prebuild_save(rt["id"], st)
        with STATE.lock:
            game_alive = STATE.game_proc is not None and STATE.game_proc.poll() is None
            STATE.status = "RUNNING" if game_alive else "READY"
            STATE.job_kind = "game" if game_alive else ""
        STATE.append_log(f"[prebuild] {st.get('message') or st.get('status')}")
        STATE.broadcast("job_done", {"kind": kind, "exit_code": 0 if st.get("status") == "done" else 1, "prebuild": st})

    _prebuild_save(rt["id"], st)
    threading.Thread(target=_run, daemon=True).start()
    STATE.broadcast("status", {"status": "BUILDING", "job_kind": kind})
    return {"ok": True, "kind": kind, "skipping": len(st["skipped"]), "resumed_from": st.get("resumed_from"),
            "message": f"Pre-building shaders for {rt.get('name', rt['id'])}. It retries by itself if the driver crashes."}


def find_downloadable_runtime(exclude_id: str = "", max_checks: int = 6) -> dict[str, Any]:
    """Find another configured runtime that publishes a Windows release (same code family first).

    Used when the chosen runtime has no download (build-only/Diag forks): the UI offers to switch
    to the returned runtime and download it in one click. Only looks up releases; downloads nothing.
    """
    with STATE.lock:
        rts = [dict(r) for r in STATE.config.get("runtimes", []) if isinstance(r, dict)]
    cur = next((r for r in rts if r.get("id") == exclude_id), {})
    fam = str(cur.get("family") or "")
    vendor = str(cur.get("vendor") or "")
    pool = [r for r in rts if r.get("id") != exclude_id and r.get("prebuilt") is not False and _normalize_github_slug(str(r.get("upstream") or ""))]
    pool.sort(key=lambda r: (str(r.get("family") or "") != fam, str(r.get("vendor") or "") not in (vendor, "cross"), "diag" in str(r.get("id") or "").lower()))
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    headers = _github_headers()
    etag_cache = CACHE_DIR / "github_etag_cache.json"

    def _api_get(url: str) -> Any:
        body, _meta = updater.github_get_json(_safe_url(url, allowed_hosts=_GITHUB_ALLOWED_HOSTS), headers, etag_cache, timeout=15)
        return body

    tried: list[dict[str, str]] = []
    for rt in pool[:max_checks]:
        slug = _normalize_github_slug(str(rt.get("upstream") or ""))
        try:
            rel = runtime_fetch.resolve_release(slug, _api_get, opener)
        except runtime_fetch.FetchError as fe:
            tried.append({"id": str(rt.get("id")), "reason": fe.message})
            if fe.kind in ("rate_limited", "dns", "tls", "proxy", "timeout", "network"):
                break  # network-wide problem: checking more repos will not help
            continue
        return {"ok": True, "runtime_id": rt.get("id"), "name": rt.get("name"), "family": rt.get("family"),
                "tag": rel.get("tag_name"), "asset": (rel.get("asset") or {}).get("name"), "tried": tried}
    return {"ok": False, "tried": tried,
            "error": "None of the other configured runtimes publishes a Windows download right now.",
            "hint": "Pick another game engine in setup (step 2), or build this one from source there."}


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
    return start_background_job(f"clone:{rt['id']}", ["git", "clone", "--filter=blob:none", url, str(repo_dir)], repo_dir.parent)


def aggregate_repos(target_runtime_id: str, repos: list[str], mode: str = "approval_queue") -> dict[str, Any]:
    if not repos:
        return {"ok": False, "error": "Select one or more tracked repositories to aggregate."}
    results: list[dict[str, str]] = []
    approvals = load_approvals() if mode == "approval_queue" else []
    rt = STATE.get_runtime(target_runtime_id)
    repo_dir = _resolve_path(rt["repo_path"])

    if mode == "combine_branch":
        if rt.get("standalone_only") or _license_is_gpl2_only(str(rt.get("license") or "")):
            return {"ok": False, "error": "Target runtime is GPL-2.0-only / standalone and cannot be combined."}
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
            _ensure_full_history(repo_dir)
            rc_f, out_f = 1, ""
            for donor_ref in ("HEAD", "main", "master"):
                rc_f, out_f = _run_git(repo_dir, ["fetch", remote_name, donor_ref, "--no-tags"], timeout=300)
                if rc_f == 0:
                    break
            if rc_f != 0:
                results.append({"repo": slug, "status": "error", "detail": out_f[:140]})
                continue
            if _run_git(repo_dir, ["merge-base", "HEAD", "FETCH_HEAD"], timeout=20)[0] != 0:
                results.append({"repo": slug, "status": "unrelated", "detail": f"{slug} shares no history with {rt.get('name', target_runtime_id)}: different code family; combine at runtime level instead."})
                continue
            rc_m, out_m = _run_git(repo_dir, [*_git_identity_args(repo_dir), "merge", "--no-ff", "-m", f"Aggregate {slug} via ViceDeck", "FETCH_HEAD"], timeout=60)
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

    bg = str(_pick("home_bg", "default") or "default").strip().lower()
    if bg not in ("default", "skyline", "custom"):
        bg = "default"
    motion = str(_pick("home_bg_motion", "drift") or "drift").strip().lower()
    if motion not in ("drift", "still"):
        motion = "drift"
    try:
        raw_dim = _pick("home_bg_dim", 30)
        if isinstance(raw_dim, bool):
            raise ValueError("bool")
        bg_dim = max(0, min(70, int(raw_dim)))
    except (TypeError, ValueError):
        bg_dim = 30

    return {
        "home_bg": bg,
        "home_bg_motion": motion,
        "home_bg_dim": bg_dim,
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


HOME_BG_DIR = ROOT / "workspace" / "user"  # user data: survives updates and rollbacks
HOME_BG_MAX_BYTES = 15 * 1024 * 1024
_HOME_BG_MAGIC = ((b"\xff\xd8\xff", ".jpg"), (b"\x89PNG\r\n\x1a\n", ".png"), (b"RIFF", ".webp"))


def _home_bg_file() -> Path | None:
    for ext in (".jpg", ".png", ".webp"):
        p = HOME_BG_DIR / f"home-bg{ext}"
        if p.is_file():
            return p
    return None


def home_bg_info() -> dict[str, Any]:
    f = _home_bg_file()
    return {"custom": bool(f), "v": int(f.stat().st_mtime) if f else 0}


def _home_bg_ext(data: bytes) -> str:
    for magic, ext in _HOME_BG_MAGIC:
        if data.startswith(magic) and (ext != ".webp" or data[8:12] == b"WEBP"):
            return ext
    return ""


def set_home_background(data: bytes) -> dict[str, Any]:
    """Store the user's own Home background (JPEG / PNG / WebP) in workspace/user and select it."""
    if not data:
        return {"ok": False, "error": "No image data."}
    if len(data) > HOME_BG_MAX_BYTES:
        return {"ok": False, "error": "That image is over 15 MB. Pick a smaller one."}
    ext = _home_bg_ext(data)
    if not ext:
        return {"ok": False, "error": "Use a JPEG, PNG or WebP image."}
    HOME_BG_DIR.mkdir(parents=True, exist_ok=True)
    for old in HOME_BG_DIR.glob("home-bg.*"):
        try:
            old.unlink()
        except OSError:
            pass
    target = HOME_BG_DIR / f"home-bg{ext}"
    tmp = target.with_suffix(ext + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target)
    with STATE.lock:
        uc = dict(STATE.config.get("ui_customization") or {})
        uc["home_bg"] = "custom"
        STATE.config["ui_customization"] = _sanitize_ui_customization(uc, uc)
        STATE.save_config()
    return {"ok": True, "message": "Home background updated.", "home_bg": home_bg_info(), "state": STATE.snapshot()}


def clear_home_background() -> dict[str, Any]:
    for old in HOME_BG_DIR.glob("home-bg.*"):
        try:
            old.unlink()
        except OSError:
            pass
    with STATE.lock:
        uc = dict(STATE.config.get("ui_customization") or {})
        if uc.get("home_bg") == "custom":
            uc["home_bg"] = "default"
        STATE.config["ui_customization"] = _sanitize_ui_customization(uc, uc)
        STATE.save_config()
    return {"ok": True, "message": "Your own background was removed.", "home_bg": home_bg_info(), "state": STATE.snapshot()}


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


AGENT_PLAN_TTL_SEC = 3600
AGENT_PLAN_MAX = 32
_AGENT_PLANS: dict[str, dict[str, Any]] = {}
_AGENT_PLANS_LOCK = threading.Lock()


def store_agent_plan(steps: list[dict[str, Any]]) -> str:
    """Keep a generated plan server-side so execution can only run steps the backend proposed."""
    allowed = {t["tool"] for t in AGENT_TOOLS}
    clean = [dict(st) for st in steps if isinstance(st, dict) and str(st.get("tool", "")) in allowed]
    plan_id = uuid.uuid4().hex
    now = time.time()
    with _AGENT_PLANS_LOCK:
        for pid in [k for k, v in _AGENT_PLANS.items() if now - v["created"] > AGENT_PLAN_TTL_SEC]:
            _AGENT_PLANS.pop(pid, None)
        while len(_AGENT_PLANS) >= AGENT_PLAN_MAX:
            _AGENT_PLANS.pop(min(_AGENT_PLANS, key=lambda k: _AGENT_PLANS[k]["created"]), None)
        _AGENT_PLANS[plan_id] = {"created": now, "steps": clean}
    return plan_id


def take_agent_plan_steps(plan_id: str, step_indexes: Any = None) -> tuple[list[dict[str, Any]] | None, str]:
    """Pop a stored plan (single use) and return the approved subset of its steps."""
    with _AGENT_PLANS_LOCK:
        plan = _AGENT_PLANS.pop(str(plan_id or ""), None)
    if not plan or time.time() - plan["created"] > AGENT_PLAN_TTL_SEC:
        return None, "Unknown, expired or already executed plan. Generate a new plan first."
    steps = plan["steps"]
    if step_indexes is None:
        return steps, ""
    if not isinstance(step_indexes, list):
        return None, "step_indexes must be a list of integers."
    picked: list[dict[str, Any]] = []
    seen: set[int] = set()
    for raw in step_indexes:
        if isinstance(raw, bool) or not isinstance(raw, int) or not (0 <= raw < len(steps)) or raw in seen:
            return None, f"Invalid step index: {raw!r}"
        seen.add(raw)
        picked.append(steps[raw])
    return picked, ""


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
    rt_isolated = bool(_license_is_gpl2_only(str(rt.get("license") or "")) or rt.get("standalone_only"))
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
        return {"ok": False, "not_git": True, "error": f"Not a git repository yet: {repo_dir}"}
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
        upstream_slug = "Marvisak/VIctory" if target == "runtime" else community.try_normalize(_resolve_launcher_upstream()[0])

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


# --- Community repo list + forking ViceDeck itself (app/community_repos.py) -------------------------
# community/repos.json is version-controlled; accepted entries are merged into the catalog at
# runtime (tagged community, never overwriting curated tracked_repos). Unknown/incompatible
# licenses stay combinable=False ("REVIEW") so the license firewall blocks merges.
_COMMUNITY_CACHE: dict[str, Any] = {"key": None, "entries": [], "error": "", "path": ""}


def _community_list_path() -> Path:
    main = ROOT / community.LIST_REL
    return main if main.exists() else ROOT / community.UI_LIST_REL


# --- Live list: community/repos.json + candidates.json from raw.githubusercontent.com of the followed repo,
# validated, cached in workspace/cache/community_live.json and refreshed in the background every ~6 h.
# Falls back to the bundled files whenever the fetch fails or the live list is turned off.
COMMUNITY_LIVE_CACHE_PATH = CACHE_DIR / "community_live.json"
_COMMUNITY_LIVE: dict[str, Any] = {"lock": threading.Lock(), "fetching": False, "mem": None, "mem_key": None, "last_error": "", "last_attempt": 0.0}
_COMMUNITY_LIVE_MAX_AGE = 14 * 24 * 3600  # use a stale cache (still better than the bundled copy) for up to 2 weeks
_COMMUNITY_LIVE_RETRY = 15 * 60


def community_live_enabled() -> bool:
    if os.environ.get("VICEDECK_NO_COMMUNITY_LIVE") == "1":
        return False
    return (STATE.config.get("app_prefs") or {}).get("community_live_list", True) is not False


def _community_live_target() -> tuple[str, str]:
    up, br = _resolve_launcher_upstream()
    slug = community.try_normalize(up) or community.DEFAULT_UPSTREAM
    return slug, (br or "main")


def _community_live_cache() -> dict[str, Any] | None:
    """The cached live document for the current upstream/branch (None when absent, foreign or too old)."""
    try:
        st = COMMUNITY_LIVE_CACHE_PATH.stat()
    except OSError:
        return None
    key = (st.st_mtime_ns, st.st_size)
    if _COMMUNITY_LIVE.get("mem_key") != key:
        try:
            doc = json.loads(COMMUNITY_LIVE_CACHE_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = None
        _COMMUNITY_LIVE.update(mem=doc if isinstance(doc, dict) else None, mem_key=key)
    doc = _COMMUNITY_LIVE.get("mem")
    if not doc:
        return None
    slug, br = _community_live_target()
    if str(doc.get("upstream", "")).lower() != slug.lower() or doc.get("branch") != br:
        return None
    if time.time() - float(doc.get("fetched_ts") or 0) > _COMMUNITY_LIVE_MAX_AGE:
        return None
    return doc


def _fetch_raw_text(url: str, timeout: int = 8) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "ViceDeck-community-list", "Accept": "application/json, text/plain"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(community.MAX_REMOTE_BYTES + 1)
            return int(resp.status), data.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as he:
        return int(he.code), ""


def refresh_community_live(force: bool = False) -> dict[str, Any]:
    """Fetch + validate the followed repo's community lists into the local cache (synchronous)."""
    if not community_live_enabled():
        return {"ok": False, "error": "Live list is turned off."}
    slug, br = _community_live_target()
    cur = _community_live_cache()
    if cur and not force and time.time() - float(cur.get("fetched_ts") or 0) < community.LIVE_TTL_SECONDS:
        return {"ok": True, "cached": True, "fetched_at": cur.get("fetched_at", "")}
    urls = community.raw_list_urls(slug, br)
    if not urls:
        return {"ok": False, "error": f"Cannot build raw URLs for {slug}@{br}."}
    _COMMUNITY_LIVE["last_attempt"] = time.time()
    try:
        code, text = _fetch_raw_text(urls["repos"])
        if code != 200:
            raise ValueError(f"HTTP {code} for {urls['repos']}")
        repos, problems = community.sanitize_remote_list(text)
        if not repos and problems:
            raise ValueError("; ".join(problems[:3]))
        cands: list[dict[str, Any]] = []
        cand_gen = ""
        c_code, c_text = _fetch_raw_text(urls["candidates"])
        if c_code == 200:
            cdoc, _cp = community.sanitize_candidates_doc(c_text)
            cands, cand_gen = cdoc["candidates"], cdoc["generated_at"]
    except (OSError, ValueError, urllib.error.URLError) as exc:
        _COMMUNITY_LIVE["last_error"] = str(exc)[:300]
        STATE.append_log(f"[community] Live list fetch failed ({exc}); using {'cached' if cur else 'bundled'} copy.")
        return {"ok": False, "error": _COMMUNITY_LIVE["last_error"]}
    doc = {
        "upstream": slug, "branch": br, "fetched_ts": time.time(), "fetched_at": time.strftime("%Y-%m-%d %H:%M"),
        "urls": urls, "repos": repos, "candidates": cands, "candidates_generated_at": cand_gen, "problems": problems[:20],
    }
    tmp = COMMUNITY_LIVE_CACHE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, COMMUNITY_LIVE_CACHE_PATH)
    _COMMUNITY_LIVE["last_error"] = ""
    STATE.append_log(f"[community] Live list: {len(repos)} entr(ies), {len(cands)} candidate(s) from {slug}@{br}.")
    return {"ok": True, "cached": False, "fetched_at": doc["fetched_at"], "count": len(repos), "candidates": len(cands)}


def kick_community_live() -> None:
    """Start a background refresh when the cache is stale (never blocks; at most one at a time)."""
    if not community_live_enabled() or _COMMUNITY_LIVE["fetching"]:
        return
    cur = _community_live_cache()
    if cur and time.time() - float(cur.get("fetched_ts") or 0) < community.LIVE_TTL_SECONDS:
        return
    if time.time() - float(_COMMUNITY_LIVE.get("last_attempt") or 0) < _COMMUNITY_LIVE_RETRY:
        return
    with _COMMUNITY_LIVE["lock"]:
        if _COMMUNITY_LIVE["fetching"]:
            return
        _COMMUNITY_LIVE["fetching"] = True
        _COMMUNITY_LIVE["last_attempt"] = time.time()

    def _run() -> None:
        try:
            refresh_community_live(force=True)
        except Exception as exc:  # never let the background thread take anything down
            _COMMUNITY_LIVE["last_error"] = str(exc)[:300]
        finally:
            _COMMUNITY_LIVE["fetching"] = False

    threading.Thread(target=_run, name="community-live", daemon=True).start()


def community_list_source() -> str:
    return "live" if community_live_enabled() and _community_live_cache() else "bundled"


def load_community_candidates() -> tuple[list[dict[str, Any]], str, str]:
    """(candidates, generated_at, source) from the live cache, else the bundled candidates.json."""
    live = _community_live_cache() if community_live_enabled() else None
    if live:
        rows, gen, src = live.get("candidates") or [], str(live.get("candidates_generated_at") or ""), "live"
    else:
        path = ROOT / community.CANDIDATES_REL
        if not path.exists():
            path = ROOT / community.UI_CANDIDATES_REL
        try:
            doc, _p = community.sanitize_candidates_doc(path.read_text(encoding="utf-8"))
            rows, gen, src = doc["candidates"], doc["generated_at"], "bundled"
        except OSError:
            rows, gen, src = [], "", "none"
    with STATE.lock:
        skip = {str(r.get("repo", "")).lower() for r in STATE.config.get("tracked_repos", []) if isinstance(r, dict)}
    skip |= {str(e.get("repo", "")).lower() for e in load_community_entries()}
    return [c for c in rows if c["repo"].lower() not in skip], gen, src


def load_community_entries() -> list[dict[str, Any]]:
    """Entries from the live cache when enabled and fresh enough, else community/repos.json (ui/ copy fallback)."""
    if community_live_enabled():
        live = _community_live_cache()
        if live and isinstance(live.get("repos"), list):
            return [dict(e) for e in live["repos"] if isinstance(e, dict)]
    return load_bundled_community_entries()


def load_bundled_community_entries() -> list[dict[str, Any]]:
    """Entries from community/repos.json (falls back to ui/community/repos.json), cached by mtime."""
    path = _community_list_path()
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        _COMMUNITY_CACHE.update(key=None, entries=[], error="", path="")
        return []
    if _COMMUNITY_CACHE.get("key") != key:
        try:
            entries = community.parse_document(path.read_text(encoding="utf-8"))
            _COMMUNITY_CACHE.update(key=key, entries=[e for e in entries if isinstance(e, dict)], error="", path=str(path))
        except (OSError, ValueError) as exc:
            _COMMUNITY_CACHE.update(key=key, entries=[], error=str(exc), path=str(path))
    return list(_COMMUNITY_CACHE["entries"])


def _community_license_check(spdx: str) -> tuple[bool, str]:
    return license_compat_verdict(spdx)


def community_catalog_rows(include_pending: bool = False) -> list[dict[str, Any]]:
    kick_community_live()
    with STATE.lock:
        curated = [dict(r) for r in STATE.config.get("tracked_repos", []) if isinstance(r, dict)]
    return community.merge_into_catalog(curated, load_community_entries(), _community_license_check, include_pending=include_pending)


def community_repo_row(slug: str) -> dict[str, Any] | None:
    return community.find_entry(community_catalog_rows(), slug)


def _community_upstream() -> str:
    """GitHub owner/repo that receives community submissions ('' when not a GitHub repo)."""
    up, _br = _resolve_launcher_upstream()
    return community.try_normalize(up) or community.DEFAULT_UPSTREAM


def get_community_state() -> dict[str, Any]:
    kick_community_live()
    entries = load_community_entries()
    up = _community_upstream()
    cands, cand_gen, cand_src = load_community_candidates()
    live = _community_live_cache() if community_live_enabled() else None
    slug, br = _community_live_target()
    return {
        "candidates": cands,
        "candidates_generated_at": cand_gen,
        "candidates_source": cand_src,
        "live": {
            "enabled": community_live_enabled(),
            "source": community_list_source(),
            "upstream": slug,
            "branch": br,
            "urls": community.raw_list_urls(slug, br),
            "fetched_at": (live or {}).get("fetched_at", ""),
            "fetching": bool(_COMMUNITY_LIVE["fetching"]),
            "error": _COMMUNITY_LIVE.get("last_error", ""),
            "ttl_hours": community.LIVE_TTL_SECONDS // 3600,
        },
        "ok": True,
        "entries": community.sort_entries(entries),
        "rows": community_catalog_rows(),
        "accepted": sum(1 for e in entries if e.get("status") == "accepted"),
        "pending": sum(1 for e in entries if e.get("status") == "pending"),
        "error": _COMMUNITY_CACHE.get("error", ""),
        "upstream": up,
        "new_issue_url": f"https://github.com/{up}/issues/new?template={community.ISSUE_TEMPLATE}" if up else "",
        "edition_name": STATE.config.get("edition_name", "ViceDeck"),
    }


def community_share(body: dict[str, Any]) -> dict[str, Any]:
    """Build share payloads (prefilled issue URL, JSON snippet, CLI line) for one or more repos."""
    raw: list[Any] = list(body.get("repos") or [])
    if body.get("text"):
        raw.extend(c["repo"] for c in _extract_repo_slugs(str(body.get("text") or ""), None))
    by = str(body.get("submitted_by") or "").strip() or str(CHAT_HUB.store.get("handle", "") if "CHAT_HUB" in globals() else "").strip() or "anonymous"
    with STATE.lock:
        tracked = {str(r.get("repo", "")).lower(): r for r in STATE.config.get("tracked_repos", []) if isinstance(r, dict)}
    up = _community_upstream()
    items: list[dict[str, Any]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for item in raw[:25]:
        slug = community.try_normalize(item.get("repo") if isinstance(item, dict) else item)
        if not slug:
            errors.append(f"Skipped '{str(item)[:80]}': not a GitHub owner/repo.")
            continue
        if slug.lower() in seen:
            continue
        seen.add(slug.lower())
        local = tracked.get(slug.lower(), {})
        note = str(body.get("note") or "").strip() or str(local.get("notes") or local.get("tag") or "")
        # License only from the submitter: local watchlist entries may carry an inferred default.
        lic = str(body.get("license") or "").strip()
        try:
            entry = community.make_entry(
                slug, by, note or "Community submission",
                family=str(body.get("family") or local.get("family") or ""),
                vendor=str(body.get("vendor") or local.get("vendor") or "") if str(body.get("vendor") or local.get("vendor") or "") in community.VENDORS else "",
                category=str(body.get("category") or local.get("category") or "") if str(body.get("category") or local.get("category") or "") in community.CATEGORIES else "",
                license=lic if re.match(r"^[A-Za-z0-9.+-]{1,64}$", lic) else "",
            )
        except community.CommunityError as exc:
            errors.append(f"{slug}: {exc}")
            continue
        payload = community.share_payload(up, entry)
        payload["already_listed"] = bool(community.find_entry(load_community_entries(), slug))
        items.append(payload)
    if not items:
        return {"ok": False, "error": "; ".join(errors) or "Select or drop at least one GitHub repo to share."}
    help_txt = "" if up else (
        "No GitHub upstream is set, so there is no repo to open an issue on. Set it in Settings -> App, Updates & Edition "
        "(Main ViceDeck Upstream Repo) or in the Fork dialog; meanwhile copy the JSON snippet or CLI line into a PR."
    )
    return {"ok": True, "upstream": up, "items": items, "errors": errors, "needs_upstream": not up, "help": help_txt}


def set_fork_upstream(body: dict[str, Any]) -> dict[str, Any]:
    """Point Restart-to-Update at a fork: validate a GitHub URL/slug and store it as launcher_upstream."""
    raw = str(body.get("upstream") or body.get("url") or "").strip()
    norm = _normalize_upstream_slug(raw)
    slug = community.try_normalize(norm)
    if not slug:
        return {"ok": False, "error": f"'{raw[:120]}' is not a GitHub repository. Paste https://github.com/<you>/<repo> or <you>/<repo>."}
    branch = str(body.get("branch") or "").strip()
    if branch and not SAFE_GIT_NAME_RE.match(branch):
        return {"ok": False, "error": "Invalid branch name."}
    edition = re.sub(r"[\x00-\x1f\x7f]", "", str(body.get("edition_name") or "")).strip()[:64]
    with STATE.lock:
        STATE.config["launcher_upstream"] = slug
        if branch:
            STATE.config["launcher_branch"] = branch
        if edition:
            STATE.config["edition_name"] = edition
        STATE.save_config()
        ed = STATE.config.get("edition_name", "ViceDeck")
        br = STATE.config.get("launcher_branch", "main") or "main"
    STATE.append_log(f"[fork] Restart-to-Update now follows {slug}@{br} (edition '{ed}').")
    _COMMUNITY_LIVE["last_attempt"] = 0.0  # new upstream: fetch its live community list right away
    return {
        "ok": True,
        "upstream": slug,
        "branch": br,
        "edition_name": ed,
        "fork_url": f"https://github.com/{slug}/fork",
        "message": f"Edition: {ed} · following {slug} ({br}). Restart to Update now pulls from your fork.",
        "state": STATE.snapshot(),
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
    MAX_ROOMS = 32
    MAX_DISCOVERED_PEERS = 64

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
                    pid = re.sub(r"[^A-Za-z0-9._-]+", "", pid)[:32] or "peer"
                    with self.lock:
                        self.discovered_peers.pop(pid, None)
                        self.discovered_peers[pid] = {
                            "id": pid, "name": str(info.get("handle") or pid)[:32],
                            "url": f"http://{addr[0]}:{peer_port}",
                            "online": True, "latency_ms": 1, "discovered": True, "trusted": False, "seen_at": now,
                        }
                        # Cap discovered peers (dicts keep insertion order; refreshed peers move to the end).
                        while len(self.discovered_peers) > self.MAX_DISCOVERED_PEERS:
                            self.discovered_peers.pop(next(iter(self.discovered_peers)))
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
            by_url = {p["url"]: {**p, "trusted": True} for p in self.store.get("peers", []) if p.get("url")}
            for lp in live:
                by_url.setdefault(lp["url"], dict(lp))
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
                "has_mesh_secret": bool(STATE.get_mesh_secret()),
                "mesh": self._mesh_status(p2p_port),
            }

    def _mesh_status(self, p2p_port: int) -> dict[str, Any]:
        """Node addresses to share + mesh health for the Messages tab (no secrets)."""
        cands = [_get_local_ip()]
        if os.environ.get("VICEDECK_MASK_IP") != "1":
            try:
                cands += socket.gethostbyname_ex(socket.gethostname())[2]
            except Exception:
                pass
        cands.append("127.0.0.1")
        mp = STATE.config.get("multiplayer") or {}
        return {
            "secret_set": bool(STATE.get_mesh_secret()),
            "p2p_listening": STATE.p2p_server is not None,
            "p2p_port": p2p_port,
            "udp_discovery": bool(mp.get("udp_discovery", True)),
            "udp_port": 18429,
            "addresses": p2p_mesh.shareable_addresses(cands, p2p_port),
            "trusted_count": len([p for p in self.store.get("peers", []) if p.get("url")]),
            "relay": "one-hop",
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
                if len(self.store["rooms"]) >= self.MAX_ROOMS:
                    return {"ok": False, "error": f"Channel limit reached ({self.MAX_ROOMS})."}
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

    def approve_peer(self, url: str, name: str = "") -> dict[str, Any]:
        """Promote a UDP-discovered peer (or any URL) into the trusted peer list used for relaying."""
        clean = STATE.normalize_peer_url(url)
        if not clean:
            return {"ok": False, "error": "Peer URL must be a valid http:// or https:// address or LAN host."}
        with self.lock:
            disc = next((p for p in self.discovered_peers.values() if p.get("url") == clean), None)
        return self.add_peer(name or (disc or {}).get("name") or clean, clean)

    def remove_peer(self, url: str = "", peer_id: str = "") -> dict[str, Any]:
        clean = STATE.normalize_peer_url(url) if url else ""
        with self.lock:
            peers = self.store.get("peers", [])
            kept = [p for p in peers if not ((clean and p.get("url") == clean) or (peer_id and p.get("id") == peer_id))]
            if len(kept) != len(peers):
                self.store["peers"] = kept
                self._save()
        return self.snapshot()

    def _relay_message(self, msg: dict[str, Any]) -> None:
        # Relay only to trusted peers (added manually or approved). UDP-discovered peers are display-only.
        # One hop: receivers never re-relay, so every pair of friends must add each other.
        with self.lock:
            targets = [(p["url"], str(p.get("name") or p["url"])) for p in self.store.get("peers", []) if p.get("url")]
            msg["delivery"] = p2p_mesh.new_delivery(len(targets))
            payload = p2p_mesh.strip_local_fields(msg)
        if not targets:
            return

        def send_all() -> None:
            results = []
            for u, name in targets:
                r = STATE.send_peer_message_detail(u, payload)
                r["name"] = name
                results.append(r)
            summary = p2p_mesh.finish_delivery(len(targets), results)
            with self.lock:
                msg["delivery"] = summary
                try:
                    self._save()
                except Exception:
                    pass
            STATE.broadcast("chat_delivery", {"id": msg.get("id"), "room_id": msg.get("room_id"), "delivery": summary})

        threading.Thread(target=send_all, daemon=True).start()

    def test_peer(self, url: str) -> dict[str, Any]:
        """Connection test for the Messages tab: signed ping, latency, and the stored peer's online flag."""
        res = STATE.ping_peer_detail(url)
        with self.lock:
            for p in self.store.get("peers", []):
                if res.get("url") and p.get("url") == res["url"]:
                    p["online"] = bool(res.get("ok"))
                    p["latency_ms"] = res.get("latency_ms")
                    p["last_test"] = int(time.time())
                    p["last_error"] = "" if res.get("ok") else str(res.get("error") or "")[:160]
                    self._save()
                    break
        snap = self.snapshot()
        snap["test"] = res
        return snap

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
        agent = re.sub(r"[^A-Za-z0-9 ._-]+", "", str(raw_msg.get("agent") or "")).strip()[:32]
        if agent:  # written by an AI agent (MCP) for this person: everyone sees it labelled as such
            clean["agent"] = agent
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

    def receive_message(self, msg: dict[str, Any], relay: bool = False, remote: bool = False) -> tuple[bool, dict[str, Any]]:
        clean = self._sanitize_message(msg if isinstance(msg, dict) else {})
        mid = clean["id"]
        with self.lock:
            if mid in self._seen_ids:
                return False, clean
            self._seen_ids.add(mid)
            if not any(r["id"] == clean["room_id"] for r in self.store["rooms"]):
                # Remote peers cannot create rooms; local sends may (up to MAX_ROOMS).
                if remote or len(self.store["rooms"]) >= self.MAX_ROOMS:
                    clean["room_id"] = "general-lobby"
                    if not any(r["id"] == "general-lobby" for r in self.store["rooms"]):
                        self.store["rooms"].insert(0, {"id": "general-lobby", "name": "general-lobby", "topic": "P2P channel", "server_url": ""})
                else:
                    self.store["rooms"].append({"id": clean["room_id"], "name": clean["room_id"], "topic": "P2P channel", "server_url": ""})
            rid = clean["room_id"]
            arr = self.store.setdefault("messages_by_room", {}).setdefault(rid, [])
            arr.append(clean)
            if len(arr) > 150:
                self.store["messages_by_room"][rid] = arr[-150:]
            self._save()
        STATE.broadcast("chat_msg", clean)
        if relay:
            self._relay_message(clean)
        return True, clean

    def send_text(self, room_id: str, text: str, agent: str = "") -> dict[str, Any]:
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
        if agent:
            msg["agent"] = agent
        _, stored = self.receive_message(msg, relay=True)
        return {"ok": True, "message": stored, "chat": self.snapshot()}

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
            remote_url = agents_vault._sanitize_remote_url_display(str(remote_url or "").strip())
        except Exception:
            remote_url = ""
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
    RATE_LIMIT_MAX = 20
    RATE_LIMIT_WINDOW_S = 10.0
    _rate_lock = threading.Lock()
    _rate_hits: dict[str, list[float]] = {}

    @classmethod
    def _rate_limited(cls, ip: str) -> bool:
        now = time.time()
        with cls._rate_lock:
            hits = [t for t in cls._rate_hits.get(ip, []) if now - t < cls.RATE_LIMIT_WINDOW_S]
            limited = len(hits) >= cls.RATE_LIMIT_MAX
            if not limited:
                hits.append(now)
            cls._rate_hits[ip] = hits
            if len(cls._rate_hits) > 1024:
                for k in [k for k, v in cls._rate_hits.items() if not v or now - v[-1] >= cls.RATE_LIMIT_WINDOW_S]:
                    cls._rate_hits.pop(k, None)
            return limited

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
        self.close_connection = True  # any request body is left unread
        self._send_json(404, {"ok": False, "error": "Not available on P2P endpoint"})

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/chat/ping":
            ok_sig, sig_err = verify_mesh_signature(self.headers, b"")
            if not ok_sig:
                return self._send_json(403, {"ok": False, "error": sig_err})
            return self._send_json(200, {
                "ok": True,
                "peer": CHAT_HUB.store.get("handle") or "Pilot",
                "peer_id": CHAT_HUB.store.get("peer_id") or "",
                "p2p_port": STATE.get_p2p_port(),
                "secret_required": bool(STATE.get_mesh_secret()),
            })
        return self._reject_404()

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path != "/api/chat/p2p-receive":
            return self._reject_404()
        client_ip = self.client_address[0] if self.client_address else ""
        if self._rate_limited(client_ip):
            self.close_connection = True
            return self._send_json(429, {"ok": False, "error": "Rate limit exceeded"})

        raw_len = self.headers.get("Content-Length", "").strip()
        if raw_len:
            try:
                length = int(raw_len)
            except ValueError:
                return self._send_json(400, {"ok": False, "error": "Invalid Content-Length"})
            if length < 0:
                return self._send_json(400, {"ok": False, "error": "Invalid Content-Length"})
            if length > self.MAX_BODY_BYTES:
                self.close_connection = True  # body left unread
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

        ok_sig, sig_err = verify_mesh_signature(self.headers, raw_bytes)
        if not ok_sig:
            return self._send_json(403, {"ok": False, "error": sig_err})

        accepted, msg = CHAT_HUB.receive_message(body, relay=False, remote=True)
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


SESSION_TOKEN_PATH = ROOT / ".vicedeck.session"
SESSION_COOKIE_NAME = "vd_session"
SESSION_HEADER_NAME = "X-ViceDeck-Token"
MAX_API_BODY_BYTES = 32 * 1024 * 1024  # mod / update ZIPs arrive base64-encoded inside JSON
_SESSION_TOKEN_LOCK = threading.Lock()
_SESSION_TOKEN: dict[str, str] = {"value": ""}


def _write_session_token_file(token: str) -> None:
    try:
        try:
            SESSION_TOKEN_PATH.unlink()
        except FileNotFoundError:
            pass
        fd = os.open(str(SESSION_TOKEN_PATH), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(token)
        if os.name != "nt":
            os.chmod(SESSION_TOKEN_PATH, 0o600)
    except OSError as exc:
        print(f"Warning: could not write session token file {SESSION_TOKEN_PATH}: {exc}", file=sys.stderr, flush=True)


def init_session_token() -> str:
    """Generate a fresh per-boot API token and persist it for local helpers (window host)."""
    with _SESSION_TOKEN_LOCK:
        token = secrets.token_urlsafe(32)
        _SESSION_TOKEN["value"] = token
        _write_session_token_file(token)
        return token


_CLAUDE_BRIDGE: dict[str, Any] = {}


def claude_bridge() -> "mcp_bridge.Bridge":
    """Claude Desktop / Claude Code connection and the Dev -> Claude Console (app/mcp_bridge.py)."""
    if "b" not in _CLAUDE_BRIDGE:
        _CLAUDE_BRIDGE["b"] = mcp_bridge.Bridge(ROOT, lambda: STATE.port, sys.executable, log=STATE.append_log)
    return _CLAUDE_BRIDGE["b"]


def _remove_old_web_link_protocol() -> None:
    """The web link pairing was removed: take back the per-user vicedeck:// entry an earlier build registered,
    but only when it still points at ViceDeck's own handler (never touch someone else's)."""
    try:
        import winreg  # type: ignore[import-not-found]
        base = r"Software\Classes\vicedeck"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + r"\shell\open\command") as k:
            cmd = str(winreg.QueryValueEx(k, "")[0])
        if "protocol_handler.py" not in cmd:
            return
        for sub in (r"\shell\open\command", r"\shell\open", r"\shell", r"\DefaultIcon", ""):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, base + sub)
            except OSError:
                pass
        STATE.append_log("[launcher] Removed the old vicedeck:// link (the web link feature is gone).")
    except Exception:
        pass  # nothing registered, or not Windows


def get_session_token() -> str:
    tok = _SESSION_TOKEN["value"]
    return tok or init_session_token()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def send_response(self, code: int, message: str | None = None) -> None:
        self._vd_response_started = True
        super().send_response(code, message)

    def _send_json(self, code: int, data: Any) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _reject(self, code: int, error: str) -> None:
        # The request body (if any) is left unread, so never reuse this connection.
        self.close_connection = True
        self._send_json(code, {"ok": False, "error": error})

    def _allowed_hosts(self) -> set[str]:
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}

    def _check_host_origin(self) -> bool:
        """Block DNS rebinding (foreign Host) and cross-site requests (foreign Origin)."""
        allowed = self._allowed_hosts()
        host = str(self.headers.get("Host") or "").strip().lower()
        if host not in allowed:
            self._reject(403, "Forbidden host header.")
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin.strip().lower() not in {f"http://{h}" for h in allowed}:
            self._reject(403, "Cross-origin requests are not allowed.")
            return False
        return True

    def _has_session(self) -> bool:
        token = get_session_token()
        hdr = str(self.headers.get(SESSION_HEADER_NAME) or "").strip()
        if hdr and hmac.compare_digest(hdr.encode("utf-8"), token.encode("utf-8")):
            return True
        raw_cookie = self.headers.get("Cookie")
        if raw_cookie:
            try:
                jar = SimpleCookie()
                jar.load(raw_cookie)
            except CookieError:
                return False
            morsel = jar.get(SESSION_COOKIE_NAME)
            if morsel is not None and hmac.compare_digest(morsel.value.encode("utf-8"), token.encode("utf-8")):
                return True
        return False

    def _session_cookie_header(self) -> str:
        return f"{SESSION_COOKIE_NAME}={get_session_token()}; Path=/; HttpOnly; SameSite=Strict"

    def _dispatch(self, route: Any) -> None:
        self._vd_response_started = False
        try:
            route()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception as exc:
            path = urlparse(self.path).path
            try:
                STATE.append_log(f"[http] {self.command} {path} failed: {type(exc).__name__}: {exc}")
            except Exception:
                pass
            if self._vd_response_started:
                self.close_connection = True
                return
            try:
                self._reject(500, f"Internal error: {type(exc).__name__}: {str(exc)[:200]}")
            except Exception:
                self.close_connection = True

    def _read_json(self) -> dict[str, Any]:
        body = getattr(self, "_vd_json_body", None)
        return body if isinstance(body, dict) else {}

    def _load_request_body(self) -> bool:
        """Parse and validate the JSON request body. Sends an error reply and returns False on failure."""
        self._vd_json_body = {}
        self._raw_body = b""
        if self.headers.get("Transfer-Encoding"):
            self._reject(411, "Chunked request bodies are not supported; send Content-Length.")
            return False
        raw_len = str(self.headers.get("Content-Length") or "0").strip()
        try:
            length = int(raw_len)
        except ValueError:
            self._reject(400, "Invalid Content-Length header.")
            return False
        if length < 0:
            self._reject(400, "Invalid Content-Length header.")
            return False
        if length > MAX_API_BODY_BYTES:
            self._reject(413, f"Request body too large (max {MAX_API_BODY_BYTES // (1024 * 1024)} MB).")
            return False
        ctype = str(self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/json":
            self._reject(415, "API requests must use Content-Type: application/json.")
            return False
        if length == 0:
            return True
        raw = self.rfile.read(length)
        self._raw_body = raw  # exact bytes, for routes that verify an HMAC over the body
        if len(raw) != length:
            self._reject(400, "Truncated request body.")
            return False
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            self._send_json(400, {"ok": False, "error": f"Invalid JSON body: {exc}"})
            return False
        if not isinstance(parsed, dict):
            self._send_json(400, {"ok": False, "error": "JSON body must be an object."})
            return False
        self._vd_json_body = parsed
        return True

    def do_GET(self) -> None:
        if not self._check_host_origin():
            return
        path = urlparse(self.path).path
        if path.startswith("/api/") and path != "/api/health" and not self._has_session():
            return self._reject(401, "Missing or invalid ViceDeck session token.")
        self._dispatch(self._route_get)

    def do_POST(self) -> None:
        if not self._check_host_origin():
            return
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            return self._reject(404, f"Unknown endpoint {path}")
        if not self._has_session():
            return self._reject(401, "Missing or invalid ViceDeck session token.")
        if not self._load_request_body():
            return
        self._dispatch(self._route_post)

    def _route_get(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith(("/api/mcp/", "/api/console/")):
            res = claude_bridge().handle("GET", path, parse_qs(parsed.query))
            if res is not None:
                return self._send_json(*res)
        if path == "/api/health":
            return self._send_json(200, {"ok": True, "status": STATE.status, "tray_active": STATE.tray_active, "dev_mode": DEV_MODE, "version": installed_launcher_version(), "boot_id": BOOT_ID, "update_phase": updater.read_update_status(ROOT).get("phase", "")})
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
        if path == "/api/local/sources":
            return self._send_json(200, list_local_sources())
        if path == "/api/community/repos":
            return self._send_json(200, get_community_state())
        if path == "/api/megafork/recipe":
            res = get_living_megafork_recipe()
            return self._send_json(200 if res.get("ok") else 500, res)
        if path == "/api/mods/warehouse":
            return self._send_json(200, list_mods_warehouse())
        if path == "/api/preflight":
            return self._send_json(200, run_preflight())
        if path == "/api/setup/guide":
            return self._send_json(200, build_setup_guide())
        if path == "/api/diagnostics/bundle":
            preflight = run_preflight()
            with STATE.lock:
                cfg_snap = redact_secrets(json.loads(json.dumps(STATE.config)))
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
        if path == "/api/launcher/update-status":
            return self._send_json(200, update_status_payload())
        if path == "/api/launcher/update-check":
            q_chan = (parse_qs(parsed.query).get("channel") or [""])[0]
            lu = check_launcher_update_serialized(q_chan)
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
            repo_key = (qs.get("repo_key") or qs.get("repo") or qs.get("slug") or [""])[0].strip()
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
            return self._send_json(200, {"ok": True, "bundle": redact_secrets(bundle)})
        if path == "/api/dev/live-frame":
            jpg = capture_live_frame_jpeg()
            if not jpg:
                self.send_response(204); self.send_header("Cache-Control", "no-store"); self.end_headers(); return
            self.send_response(200); self.send_header("Content-Type", "image/png"); self.send_header("Content-Length", str(len(jpg))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(jpg); return
        if path == "/api/dev/git-details":
            qs = parse_qs(parsed.query)
            repo_key = (qs.get("repo_key") or qs.get("repo") or ["launcher"])[0]
            try:
                res = dev_git_details(repo_key)
                return self._send_json(200 if (res.get("ok") or res.get("not_git")) else 400, res)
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

        if path == "/api/ui/background":
            f = _home_bg_file()
            if not f:
                self.send_error(HTTPStatus.NOT_FOUND, "No custom background"); return
            data = f.read_bytes()
            self.send_response(200); self.send_header("Content-Type", MIME_TYPES.get(f.suffix.lower(), "application/octet-stream"))
            self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "private, max-age=86400")
            self.end_headers(); self.wfile.write(data); return

        rel = "index.html" if path == "/" else path.lstrip("/")
        target = (UI_DIR / rel).resolve()
        if not target.is_relative_to(UI_DIR.resolve()) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not found"); return
        data = target.read_bytes()
        if rel == "index.html":
            data = data.replace(b'name="vicedeck-backend" content="static"', b'name="vicedeck-backend" content="live"')
        self.send_response(200); self.send_header("Content-Type", MIME_TYPES.get(target.suffix.lower(), "application/octet-stream")); self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store")
        if rel == "index.html":
            self.send_header("Set-Cookie", self._session_cookie_header())
        self.end_headers(); self.wfile.write(data)

    def _route_post(self) -> None:
        path = urlparse(self.path).path
        body = self._read_json()
        if path.startswith(("/api/mcp/", "/api/console/")):
            res = claude_bridge().handle("POST", path, None, body)
            if res is not None:
                return self._send_json(*res)

        rt_err = _unknown_runtime_in_body(body)
        if rt_err:
            return self._send_json(400, {"ok": False, "error": rt_err})
        if path == "/api/play":
            res = launch_game(body)
            if res.get("ok"):
                TRAY.set_tip("ViceDeck — Playing")
            return self._send_json(200, res)
        if path == "/api/sessions/history":
            return self._send_json(200, session_history())
        if path == "/api/port-tracker":
            return self._send_json(200, port_tracker_overview(bool(body.get("refresh"))))
        if path == "/api/sessions/replay":
            try:
                idx = int(body.get("index") or 0)
            except (TypeError, ValueError):
                idx = -1
            res = replay_session(idx)
            if res.get("ok"):
                TRAY.set_tip("ViceDeck — Playing")
            return self._send_json(200 if res.get("ok") else 400, {**res, "state": STATE.snapshot()})
        if path in ("/api/runtime/builds", "/api/runtime/builds/action"):
            try:
                if path.endswith("/action"):
                    res = runtime_build_action(str(body.get("runtime_id") or ""), str(body.get("action") or ""), str(body.get("build_id") or ""))
                else:
                    res = runtime_builds(str(body.get("runtime_id") or ""))
            except UnknownRuntimeError as e:
                return self._send_json(400, {"ok": False, "error": str(e)})
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/gpu/features":
            try:
                return self._send_json(200, gpu_features_info(str(body.get("runtime_id") or "")))
            except UnknownRuntimeError as e:
                return self._send_json(400, {"ok": False, "error": str(e)})
        if path == "/api/gpu/ffx/set":
            res = set_ffx_dir(str(body.get("path") or ""))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/gpu/ffx/pick":
            picked = _pick_os_path("folder", "Pick the FidelityFX SDK folder (or its Kits\\FidelityFX\\signedbin)")
            if not picked.get("ok") or not picked.get("path"):
                return self._send_json(200, {"ok": False, "error": picked.get("error") or "No folder picked."})
            res = set_ffx_dir(str(picked["path"]))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/runtime/tool":
            try:
                res = run_runtime_tool(str(body.get("runtime_id") or ""), str(body.get("tool") or ""))
            except UnknownRuntimeError as e:
                return self._send_json(400, {"ok": False, "error": str(e)})
            return self._send_json(200 if res.get("ok") else 400, res)
        if path in ("/api/runtime/launch", "/api/runtime/launch/set"):
            try:
                rid = str(body.get("runtime_id") or "")
                if path.endswith("/set"):
                    ov = body.get("overrides") if isinstance(body.get("overrides"), dict) else None
                    res = set_runtime_launch(rid, body.get("mode"), ov)
                else:
                    res = runtime_launch_info(rid)
            except UnknownRuntimeError as e:
                return self._send_json(400, {"ok": False, "error": str(e)})
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/settings/reach":
            try:
                rid = str(body.get("runtime_id") or "")
                rep = settings_reach(rt=STATE.get_runtime(rid) if rid else None)
            except UnknownRuntimeError as e:
                return self._send_json(400, {"ok": False, "error": str(e)})
            return self._send_json(200, {"ok": True, "reach": rep})
        if path == "/api/launch/preview":
            return self._send_json(200, preview_launch(body))
        if path == "/api/stop":
            res = stop_active_process(include_jobs=bool(body.get("include_jobs")) if isinstance(body, dict) else False)
            TRAY.set_tip("ViceDeck — Ready")
            return self._send_json(200, res)
        if path == "/api/jobs/cancel":
            res = cancel_background_job()
            return self._send_json(200 if res.get("ok") else 409, res)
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
        if path == "/api/setup/gpu-hint":
            vendor = str(body.get("vendor") or "").lower()
            if vendor and vendor not in setup_guide.GPU_HINT_NAMES:
                return self._send_json(400, {"ok": False, "error": "Pick NVIDIA, AMD or Intel."})
            try:
                vram_mb = max(0, min(65536, int(float(body.get("vram_gb") or 0) * 1024)))
            except (TypeError, ValueError):
                vram_mb = 0
            with STATE.lock:
                ap = STATE.config.setdefault("app_prefs", {})
                ap["gpu_hint"] = {"vendor": vendor, "vram_mb": vram_mb} if (vendor or vram_mb) else {}
                STATE.save_config()
            return self._send_json(200, build_setup_guide())
        if path == "/api/setup/find-exe":
            res = setup_guide.find_game_candidates(setup_guide.default_game_roots(extra=[ROOT.parent]))
            return self._send_json(200, {"ok": True, **res, "message": setup_guide.find_message(res)})
        if path == "/api/setup/check-exe":
            return self._send_json(200, setup_guide.assess_game_exe(str(body.get("path") or ""), ROOT))
        if path == "/api/paths":
            with STATE.lock:
                if body.get("workspace_dir"):
                    STATE.config["workspace_dir"] = str(body["workspace_dir"]).strip()
                if "tracker_url" in body:
                    STATE.config["tracker_url"] = str(body["tracker_url"]).strip()
                g = STATE.config.setdefault("game", {})
                if body.get("game_exe"):
                    g["exe"] = str(body["game_exe"]).strip().strip('"')
                    chk = setup_guide.assess_game_exe(g["exe"], ROOT)
                    if chk.get("ok") and chk.get("resolved"):
                        g["exe"] = str(chk["resolved"])  # a picked folder becomes the .exe found inside it
                    g["game_dir"] = str(Path(g["exe"]).parent)
                    normalize_games(STATE.config)
                if body.get("mods_dir"):
                    g["mods_dir"] = str(body["mods_dir"]).strip()
                if body.get("saves_dir"):
                    g["saves_dir"] = str(body["saves_dir"]).strip()
                if body.get("data_dir"):
                    # The runtime's title data folder (profile, settings, saves): VICTORY_DATA_DIR.
                    g["data_dir"] = str(body["data_dir"]).strip().strip('"')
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
            skipped = 0
            with STATE.lock:
                if isinstance(b.get("tracked_repos"), list):
                    clean_repos = _sanitize_imported_repos(b["tracked_repos"])
                    skipped += len(b["tracked_repos"]) - len(clean_repos)
                    if merge:
                        cur_r = {r["repo"]: r for r in STATE.config.get("tracked_repos", []) if isinstance(r, dict) and r.get("repo")}
                        for r in clean_repos:
                            cur_r[r["repo"]] = r
                        STATE.config["tracked_repos"] = list(cur_r.values())
                    else:
                        STATE.config["tracked_repos"] = clean_repos
                if isinstance(b.get("presets"), dict):
                    clean_presets = _sanitize_imported_presets(b["presets"])
                    skipped += len(b["presets"]) - len(clean_presets)
                    if merge:
                        STATE.config.setdefault("presets", {}).update(clean_presets)
                    else:
                        STATE.config["presets"] = clean_presets
                if isinstance(b.get("mods"), list):
                    clean_mods = [cm for cm in (_sanitize_imported_mod(m) for m in b["mods"]) if cm is not None]
                    skipped += len(b["mods"]) - len(clean_mods)
                    if merge:
                        cur_m = {m["id"]: m for m in STATE.config.get("mods", []) if isinstance(m, dict) and m.get("id")}
                        for m in clean_mods:
                            cur_m[m["id"]] = m
                        STATE.config["mods"] = list(cur_m.values())
                    else:
                        STATE.config["mods"] = clean_mods
                if b.get("tracker_url"):
                    STATE.config["tracker_url"] = str(b["tracker_url"]).strip()
                STATE.save_config()
            if skipped:
                STATE.append_log(f"[config] Import skipped {skipped} invalid entr{'y' if skipped == 1 else 'ies'}.")
            return self._send_json(200, {"ok": True, "skipped": skipped, "state": STATE.snapshot()})

        if path == "/api/dialog/pick-file":
            return self._send_json(200, _pick_os_path("file", str(body.get("title", "Select File")), str(body.get("filetypes", "all"))))
        if path == "/api/dialog/pick-folder":
            return self._send_json(200, _pick_os_path("folder", str(body.get("title", "Select Folder"))))

        if path == "/api/workshop/scan":
            return self._send_json(200, scan_workshop_repos())
        if path == "/api/workshop/import-repos":
            res = import_watched_repos(str(body.get("text", "")), list(body.get("repos") or []), bool(body.get("pin", False)))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/community/share":
            res = community_share(body)
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/community/fork-upstream":
            res = set_fork_upstream(body)
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/community/refresh":
            res = refresh_community_live(force=bool(body.get("force", True)))
            return self._send_json(200, {**res, "state": get_community_state()})
        if path == "/api/community/live":
            with STATE.lock:
                ap = STATE.config.setdefault("app_prefs", {})
                ap["community_live_list"] = bool(body.get("enabled", True))
                STATE.save_config()
            return self._send_json(200, {"ok": True, "state": get_community_state()})
        if path == "/api/workshop/pin-repo":
            res = toggle_pin_repo(str(body.get("repo", "")), body.get("pinned"))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/launcher/self-update":
            code, res = run_guarded_update("self-update", body)
            return self._send_json(code, res)
        if path == "/api/launcher/self-update-zip":
            code, res = run_guarded_update("zip", body)
            return self._send_json(code, res)
        if path == "/api/launcher/rollback":
            code, res = run_guarded_update("rollback", body)
            return self._send_json(code, res)
        if path == "/api/launcher/update-status/ack":
            return self._send_json(200, ack_update_status())
        if path == "/api/launcher/update-feed":
            res = set_update_feed(str(body.get("feed", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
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
            if _runtime_flavor(rt) == "victory" and runtime_exe.is_file() and game_dir.is_dir():
                job_res = start_prebuild(rt["id"])
                started_job = bool(job_res.get("ok"))
                msg = job_res.get("message") if started_job else f"Prepared shader cache directory ({job_res.get('error', 'busy')})."
            elif rt.get("supports_warm_cache", True) and runtime_exe.is_file() and game_exe.is_file():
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
                str(body.get("sort", "score")),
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
        if path == "/api/megafork/living":
            res = build_living_megafork(
                str(body.get("family", "victory")),
                bool(body.get("dry_run", True)),
                str(body.get("vendor", "") or ""),
                bool(body.get("auto_build", False)),
            )
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/megafork/living/settings":
            return self._send_json(200, set_living_megafork_settings(body if isinstance(body, dict) else {}))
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
            return self._send_json(200, start_background_job(f"clone:{safe}", ["git", "clone", "--filter=blob:none", f"https://github.com/{slug}.git", str(dest)], dest.parent))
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
            plan = generate_agent_plan(str(body.get("goal", "")), bool(body.get("use_llm", False)))
            if plan.get("ok"):
                plan["plan_id"] = store_agent_plan(list(plan.get("steps") or []))
            return self._send_json(200, plan)
        if path == "/api/ai/execute-plan":
            # Only steps from a plan this backend generated may run, each plan at most once.
            steps, err = take_agent_plan_steps(str(body.get("plan_id", "")), body.get("step_indexes"))
            if steps is None:
                return self._send_json(400, {"ok": False, "error": err})
            return self._send_json(200, execute_agent_plan(steps))
        if path == "/api/dev/prompt-bundle":
            return self._send_json(200, build_dev_prompt_bundle())

        if path == "/api/chat/handle":
            res = CHAT_HUB.set_handle(str(body.get("handle", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/chat/rooms":
            res = CHAT_HUB.add_room(str(body.get("name", "")), str(body.get("topic", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/chat/peers":
            peer_action = str(body.get("action") or "add").strip().lower()
            if peer_action == "test":
                res = CHAT_HUB.test_peer(str(body.get("url", "")))
                return self._send_json(200, res)
            if peer_action == "approve":
                res = CHAT_HUB.approve_peer(str(body.get("url", "")), str(body.get("name", "")))
            elif peer_action == "remove" or body.get("remove_id"):
                res = CHAT_HUB.remove_peer(str(body.get("url", "")), str(body.get("remove_id") or body.get("id") or ""))
            else:
                res = CHAT_HUB.add_peer(str(body.get("name", "")), str(body.get("url", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/chat/send":
            res = CHAT_HUB.send_text(str(body.get("room_id", "general-lobby")), str(body.get("text", "")), str(body.get("agent") or ""))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/chat/push-fork":
            res = CHAT_HUB.push_fork(str(body.get("room_id", "fork-approvals")), str(body.get("repo_key", "launcher")), str(body.get("note", "")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/chat/p2p-receive":
            # Prefer the exact raw bytes if the body reader kept them; otherwise re-serialize
            # (json.loads -> json.dumps round-trips the sender's json.dumps output byte-for-byte).
            raw_sig_body = getattr(self, "_raw_body", None)
            if not isinstance(raw_sig_body, (bytes, bytearray)):
                raw_sig_body = json.dumps(body).encode("utf-8") if body else b""
            ok_sig, sig_err = verify_mesh_signature(self.headers, bytes(raw_sig_body))
            if not ok_sig:
                return self._send_json(403, {"ok": False, "error": sig_err})
            accepted, msg = CHAT_HUB.receive_message(body, relay=False, remote=True)
            return self._send_json(200, {"ok": True, "accepted": accepted, "id": msg.get("id")})

        if path == "/api/shutdown":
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

        if path == "/api/ui/background/upload":
            raw = str(body.get("data_url") or "")
            b64 = raw.split(",", 1)[1] if raw.startswith("data:") and "," in raw else raw
            try:
                data = base64.b64decode(b64, validate=True)
            except (ValueError, binascii.Error):
                return self._send_json(400, {"ok": False, "error": "The image could not be read."})
            res = set_home_background(data)
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/ui/background/pick":
            picked = _pick_os_path("file", "Pick a Home background image", "image")
            if not picked.get("ok") or not picked.get("path"):
                return self._send_json(200, {"ok": False, "error": picked.get("error") or "No image picked."})
            try:
                data = Path(str(picked["path"])).read_bytes()[: HOME_BG_MAX_BYTES + 1]
            except OSError as e:
                return self._send_json(400, {"ok": False, "error": f"Could not read that file: {e}"})
            res = set_home_background(data)
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/ui/background/clear":
            return self._send_json(200, clear_home_background())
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

        if path == "/api/games/add":
            res = add_game(str(body.get("exe") or ""), str(body.get("name") or ""))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/games/select":
            res = select_game(str(body.get("id") or ""))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/presets/save-current":
            res = save_current_profile(str(body.get("name") or ""))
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
                if "active_game" in body:
                    g_sel = next((x for x in STATE.config.get("games") or [] if isinstance(x, dict) and x.get("id") == body["active_game"]), None)
                    if g_sel and _exe_file(str(g_sel.get("exe") or "")):
                        _apply_game_exe(STATE.config, str(g_sel["exe"]))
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
                            # Stored only in .vicedeck.local.json; "__KEEP__"/redacted placeholders keep the current value.
                            sv = str(mv if mv is not None else "").strip()
                            if sv == "__CLEAR__":
                                STATE.set_mesh_secret("")
                            elif sv and sv != "__KEEP__" and not _is_redacted_placeholder(sv):
                                STATE.set_mesh_secret(sv[:256])
                            mp["mesh_secret"] = ""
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
                            "vram_auto_tier",
                            "high_perf_power_plan",
                            "auto_backup_before_restore",
                            "backup_saves_before_play",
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
            with STATE.lock:
                taken_ids = {str(m.get("id")) for m in STATE.config.get("mods", []) if isinstance(m, dict)}
            mid = _unique_mod_id(_slugify_mod_id(name), taken_ids)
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
                slot = str(body.get("slot") or STATE.config.get("save_slot", "") or "").strip()
                if not slot:
                    return self._send_json(400, {"ok": False, "error": "Choose a save checkpoint to restore."})
                msg = restore_save_slot(slot)
                with STATE.lock:
                    STATE.config["save_slot"] = slot; STATE.save_config()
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
            res = STATE.download_runtime_release(str(body.get("runtime_id") or STATE.config.get("active_runtime", "")),
                                                 info_only=bool(body.get("info_only")))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/local/inspect":
            res = inspect_local(str(body.get("path") or ""))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/local/add":
            res = add_local_source(body)
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/local/discover":
            dirs = body.get("dirs") if isinstance(body.get("dirs"), list) else []
            return self._send_json(200, discover_local([str(d) for d in dirs][:8]))
        if path == "/api/local/rescan":
            res = rescan_local_runtime(str(body.get("id") or ""))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/local/remove":
            res = remove_local_runtime(str(body.get("id") or ""))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/runtime/find-downloadable":
            return self._send_json(200, find_downloadable_runtime(str(body.get("exclude") or STATE.config.get("active_runtime", ""))))
        if path == "/api/runtime/build":
            rt = STATE.get_runtime(body.get("runtime_id"))
            build_cmd = rt.get("build_cmd") if isinstance(rt.get("build_cmd"), list) and rt.get("build_cmd") else ["cargo", "build", *rt.get("build_args", [])]
            return self._send_json(200, start_background_job(f"build:{rt['id']}", [str(x) for x in build_cmd], _resolve_path(rt["repo_path"])))
        if path == "/api/runtime/warm-shaders":
            rt = STATE.get_runtime(body.get("runtime_id"))
            exe = _find_runtime_exe(rt)
            if not exe.is_file():
                return self._send_json(400, {"ok": False, "needs_runtime": True, "error": f"Runtime '{rt.get('name', rt['id'])}' is not built or downloaded yet (expected at {exe})."})
            res = start_prebuild(rt["id"])
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/bench/start":
            res = start_benchmark(int(body.get("duration_s") or 180), bool(body.get("auto_stop", True)))
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/bench/runtime-start":
            try:
                res = start_runtime_bench(int(body.get("duration_s") or 300))
            except UnknownRuntimeError as e:
                res = {"ok": False, "error": str(e)}
            return self._send_json(200 if res.get("ok") else 400, res)
        if path == "/api/bench/cancel":
            return self._send_json(200, cancel_benchmark())
        if path == "/api/bench/overview":
            return self._send_json(200, bench_overview(str(body.get("runtime_id") or "")))
        if path == "/api/prebuild/status":
            return self._send_json(200, prebuild_status(str(body.get("runtime_id") or "")))
        if path == "/api/prebuild/clear-skips":
            return self._send_json(200, clear_prebuild_skips(str(body.get("runtime_id") or "")))
        if path == "/api/runtime/warm-psos":
            rt = STATE.get_runtime(body.get("runtime_id"))
            exe = _find_runtime_exe(rt)
            if not exe.is_file():
                return self._send_json(400, {"ok": False, "needs_runtime": True, "error": f"Runtime '{rt.get('name', rt['id'])}' is not built or downloaded yet (expected at {exe})."})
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


BOOT_HEALTHY_MIN_UPTIME_S = 15.0


def _start_boot_health_marker(port: int, min_uptime: float = BOOT_HEALTHY_MIN_UPTIME_S) -> None:
    """Clear the pending-update marker only once the server really serves requests.

    Waits until a self-request to /api/health succeeds AND *min_uptime* seconds
    have passed, so an update that crashes shortly after binding still gets
    rolled back by the watchdog.
    """
    started = time.monotonic()
    local_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _wait_then_mark() -> None:
        served = False
        while not STATE._stop_event.is_set():
            if not served:
                try:
                    with local_opener.open(f"http://127.0.0.1:{port}/api/health", timeout=2.0) as resp:
                        served = getattr(resp, "status", 200) == 200
                except Exception:
                    served = False
            if served and time.monotonic() - started >= min_uptime:
                if updater.mark_boot_healthy(ROOT):
                    STATE.append_log("[self-update] Boot health confirmed; pending update marked healthy.")
                on_boot_health_confirmed()
                return
            if STATE._stop_event.wait(0.5):
                return

    threading.Thread(target=_wait_then_mark, name="ViceDeck-BootHealth", daemon=True).start()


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
    init_session_token()
    init_update_status_on_boot()
    TRAY.start()
    UPDATE_SENSOR.start()
    if os.name == "nt":
        threading.Thread(target=_remove_old_web_link_protocol, name="ViceDeck-Unregister", daemon=True).start()
    threading.Thread(target=STATE._ui_watch_loop, daemon=True).start()
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    STATE.http_server = server
    _SERVER_REFS["http_server"] = server
    _start_boot_health_marker(args.port)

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
