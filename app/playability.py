"""Playability infrastructure helpers for ViceDeck.

Provides stdlib-only helpers for:
1. Manifest-tracked hardlink mod overlay staging and conflict detection.
2. Low-overhead GPU detection, RAM stats, and light telemetry polling.
3. Driver-stamped shader cache status checks, archiving, and purging.
4. OS-level playability controls (hybrid P-core affinity, power plans, process tree termination).
5. Read-only playability preflight diagnostics (TDR, disk space, VRAM, Game Mode/HAGS, VC++).
6. Crash exit-code diagnosis and PII-scrubbed diagnostic zip bundles.
"""

from __future__ import annotations

import ctypes
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
from typing import Any
import zipfile

if os.name == "nt":
    import winreg
else:  # pragma: no cover - POSIX import guard
    winreg = None  # type: ignore[assignment]


RESERVED_OVERLAY_FILES: frozenset[str] = frozenset({
    "vicedeck_active_mods.json",
    "vicedeck_mp.json",
    ".vicedeck_manifest.json",
})
MANIFEST_FILENAME = ".vicedeck_manifest.json"
DRIVER_STAMP_FILENAME = ".driver_stamp.json"

_GPU_CACHE: dict[str, Any] | None = None
_HAS_NVIDIA_SMI: bool | None = None

_SECRET_EXACT_KEYS: frozenset[str] = frozenset({
    "api_key",
    "github_token",
    "mesh_secret",
    "token",
    "secret",
    "password",
    "authorization",
})
_SECRET_SUBSTRINGS: tuple[str, ...] = (
    "api_key",
    "github_token",
    "mesh_secret",
    "password",
    "secret",
    "authorization",
)
_BEARER_RE = re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._\-~+/=]+")
_GH_TOKEN_RE = re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{8,}\b")
_WIN_USER_BACKSLASH_RE = re.compile(r"(?i)([A-Za-z]:\\Users\\)([^\\/:*?\"<>|\r\n\s]+)")
_WIN_USER_SLASH_RE = re.compile(r"(?i)([A-Za-z]:/Users/)([^/:*?\"<>|\r\n\s]+)")
_POSIX_HOME_RE = re.compile(r"(/(?:home|Users)/)([^/\r\n\s]+)")
_GUID_RE = re.compile(
    r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
)

HIGH_PERF_PLAN_GUID = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
ULTIMATE_PERF_PLAN_GUID = "e9a42b02-d5df-448d-aa00-03f14749eb61"


def _no_win_flag() -> int:
    """Return CREATE_NO_WINDOW on Windows so subprocesses stay hidden."""
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def _normalize_rel_path(raw: Any) -> str | None:
    """Normalize a relative overlay path using forward slashes; reject traversal/absolute paths."""
    if raw is None:
        return None
    text = str(raw).strip().replace("\\", "/")
    if not text or text.startswith("/"):
        return None
    if len(text) >= 2 and text[1] == ":" and text[0].isalpha():
        return None
    parts: list[str] = []
    for part in text.split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            return None
        parts.append(part)
    if not parts:
        return None
    rel = "/".join(parts)
    if rel in RESERVED_OVERLAY_FILES:
        return None
    return rel


def _safe_mod_dirname(mod: dict[str, Any]) -> str:
    raw = str(mod.get("id") or "custom").strip()
    if not raw or raw in {".", ".."} or "/" in raw or "\\" in raw or ":" in raw:
        cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._")
        return cleaned or "custom"
    return raw


def _collect_mod_disk_files(mod_dir: Path) -> dict[str, Path]:
    """Return mapping of normalized relative path -> file path inside a mod directory."""
    found: dict[str, Path] = {}
    if not mod_dir.is_dir():
        return found
    for item in sorted(mod_dir.rglob("*")):
        if not item.is_file():
            continue
        rel = _normalize_rel_path(item.relative_to(mod_dir).as_posix())
        if rel is not None:
            found[rel] = item
    return found


def _prune_empty_dirs(root_dir: Path) -> None:
    """Remove empty subdirectories beneath root_dir without removing root_dir itself."""
    if not root_dir.is_dir():
        return
    dirs = [p for p in root_dir.rglob("*") if p.is_dir()]
    for d in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
        try:
            d.rmdir()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# 1. Manifest-Tracked Hardlink Mod Overlay
# ---------------------------------------------------------------------------

def compute_mod_conflicts(mods_dir: Path, mods: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Non-destructively detect file path collisions among enabled mods in priority order.

    Later enabled mods in ``mods`` take higher priority and win over earlier mods.
    Inspects both ``mod.get("overlay_files")`` keys and existing files on disk
    under ``mods_dir / "overlay" / <mod_id>``.
    """
    overlay_dir = Path(mods_dir) / "overlay"
    providers: dict[str, list[tuple[str, str]]] = {}

    for mod in mods or []:
        if not isinstance(mod, dict) or not mod.get("enabled"):
            continue
        mod_id = _safe_mod_dirname(mod)
        mod_name = str(mod.get("name") or mod_id)
        mod_dir = overlay_dir / mod_id

        rels: set[str] = set()
        for raw_rel in (mod.get("overlay_files") or {}).keys():
            rel = _normalize_rel_path(raw_rel)
            if rel is not None:
                rels.add(rel)
        rels.update(_collect_mod_disk_files(mod_dir).keys())

        for rel in rels:
            providers.setdefault(rel, []).append((mod_id, mod_name))

    conflicts: list[dict[str, Any]] = []
    for rel in sorted(providers):
        chain = providers[rel]
        if len(chain) < 2:
            continue
        winner_id, winner_name = chain[-1]
        conflicts.append({
            "rel_path": rel,
            "winner_mod": winner_id,
            "winner_name": winner_name,
            "loser_mods": [mid for mid, _ in chain[:-1]],
        })
    return conflicts


_TEXT_CONFIG_SUFFIXES = (".ini", ".json", ".txt", ".cfg", ".toml", ".xml", ".yaml", ".yml")
_TEXT_CONFIG_MAX_BYTES = 1024 * 1024


def _is_small_text_config(path: Path) -> bool:
    """Small text configs get copied (not hardlinked) so the game editing them can't alter the mod source."""
    try:
        return path.suffix.lower() in _TEXT_CONFIG_SUFFIXES and path.stat().st_size < _TEXT_CONFIG_MAX_BYTES
    except OSError:
        return False


def stage_overlay_manifest(
    mods_dir: Path,
    data_dir: Path,
    mods: list[dict[str, Any]],
    master_enabled: bool,
    mp_cfg: dict[str, Any],
    play_mode: str = "single_player",
) -> dict[str, Any]:
    """Stage active mod overlay files via hardlinks (with copy2 fallback) and track manifest state.

    Only files ViceDeck staged previously (listed in the manifest) are removed when they leave
    the active mod set; unknown files written by the runtime/game are never deleted. Small text
    configs are copied instead of hardlinked so in-place edits never mutate the mod source.
    Prunes empty directories and writes ``.vicedeck_manifest.json``,
    ``vicedeck_active_mods.json``, and ``vicedeck_mp.json``.
    """
    mods_dir = Path(mods_dir)
    data_dir = Path(data_dir)
    overlay_dir = mods_dir / "overlay"
    overlay_dir.mkdir(parents=True, exist_ok=True)
    data_overlay = data_dir / "overlay"
    data_overlay.mkdir(parents=True, exist_ok=True)
    data_overlay_resolved = data_overlay.resolve()

    manifest_path = data_overlay / MANIFEST_FILENAME
    prev_staged: set[str] = set()
    if manifest_path.is_file():
        try:
            prev_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(prev_data, dict):
                for entry in prev_data.get("staged") or []:
                    rel = _normalize_rel_path(entry)
                    if rel is not None:
                        prev_staged.add(rel)
        except Exception:
            pass

    active_mods_meta: list[dict[str, Any]] = []
    active_map: dict[str, Path] = {}
    providers: dict[str, list[tuple[str, str]]] = {}

    if master_enabled:
        for mod in mods or []:
            if not isinstance(mod, dict) or not mod.get("enabled"):
                continue
            mod_id = _safe_mod_dirname(mod)
            mod_name = str(mod.get("name") or mod_id)
            active_mods_meta.append({
                "id": mod.get("id"),
                "name": mod.get("name"),
                "version": mod.get("version", "v1.0"),
                "category": mod.get("category", "community"),
                "env_overrides": mod.get("env_overrides", {}),
            })

            mod_dir = overlay_dir / mod_id
            mod_dir_resolved = mod_dir.resolve()
            for raw_rel, body in (mod.get("overlay_files") or {}).items():
                rel = _normalize_rel_path(raw_rel)
                if rel is None:
                    continue
                dst_m = (mod_dir / rel).resolve()
                if not dst_m.is_relative_to(mod_dir_resolved):
                    continue
                if not dst_m.is_file():
                    dst_m.parent.mkdir(parents=True, exist_ok=True)
                    dst_m.write_text(str(body), encoding="utf-8")

            for rel, src_path in _collect_mod_disk_files(mod_dir).items():
                active_map[rel] = src_path
                providers.setdefault(rel, []).append((mod_id, mod_name))

    conflicts: list[dict[str, Any]] = []
    for rel in sorted(providers):
        chain = providers[rel]
        if len(chain) >= 2:
            winner_id, winner_name = chain[-1]
            conflicts.append({
                "rel_path": rel,
                "winner_mod": winner_id,
                "winner_name": winner_name,
                "loser_mods": [mid for mid, _ in chain[:-1]],
            })

    removed: list[str] = []
    for rel in sorted(prev_staged - set(active_map.keys())):
        target = (data_overlay / rel).resolve()
        if not target.is_relative_to(data_overlay_resolved):
            continue
        if target.parent == data_overlay_resolved and target.name in RESERVED_OVERLAY_FILES:
            continue
        if target.is_file() or target.is_symlink():
            try:
                target.unlink()
                removed.append(rel)
            except OSError:
                pass

    _prune_empty_dirs(data_overlay)

    hardlink_count = 0
    copy_count = 0
    staged_rels = sorted(active_map.keys())
    for rel in staged_rels:
        src_path = active_map[rel]
        dst_path = (data_overlay / rel).resolve()
        if not dst_path.is_relative_to(data_overlay_resolved):
            continue
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        if dst_path.exists() or dst_path.is_symlink():
            try:
                dst_path.unlink()
            except OSError:
                pass
        if _is_small_text_config(src_path):
            shutil.copy2(src_path, dst_path)
            copy_count += 1
            continue
        try:
            os.link(src_path, dst_path)
            hardlink_count += 1
        except OSError:
            shutil.copy2(src_path, dst_path)
            copy_count += 1

    manifest_payload = {
        "staged": staged_rels,
        "conflicts": conflicts,
        "hardlink_count": hardlink_count,
        "copy_count": copy_count,
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2), encoding="utf-8")

    (data_overlay / "vicedeck_active_mods.json").write_text(
        json.dumps({"active_mods": active_mods_meta, "count": len(active_mods_meta)}, indent=2),
        encoding="utf-8",
    )

    # Never write credentials into the game-visible overlay (mesh secret lives in .vicedeck.local.json).
    mp_out = {
        k: v for k, v in dict(mp_cfg or {}).items()
        if not any(sub in str(k).lower() for sub in ("secret", "token", "key", "password"))
    }
    if play_mode == "single_player":
        mp_out["enabled"] = False
    (data_overlay / "vicedeck_mp.json").write_text(
        json.dumps(mp_out, indent=2),
        encoding="utf-8",
    )

    return {
        "staged": staged_rels,
        "removed": removed,
        "conflicts": conflicts,
        "hardlink_count": hardlink_count,
        "copy_count": copy_count,
        "active_mods_meta": active_mods_meta,
    }


# ---------------------------------------------------------------------------
# 2. GPU Detection & Zero-Stutter Helpers
# ---------------------------------------------------------------------------

def _infer_gpu_vendor(name: str) -> str:
    low = (name or "").lower()
    if any(tok in low for tok in ("nvidia", "geforce", "rtx", "gtx", "quadro", "tesla")):
        return "nvidia"
    if any(tok in low for tok in ("amd", "radeon", "rx ")):
        return "amd"
    if any(tok in low for tok in ("intel", "arc", "uhd", "iris")):
        return "intel"
    return "unknown"


def _query_nvidia_smi() -> dict[str, Any] | None:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu,driver_version",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
            creationflags=_no_win_flag(),
        ).strip()
        if not out:
            return None
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        if len(parts) < 6:
            return None
        return {
            "gpu_name": parts[0] or "NVIDIA GPU",
            "vendor": "nvidia",
            "driver_version": parts[5],
            "vram_used_mb": _safe_int(parts[1]),
            "vram_total_mb": _safe_int(parts[2], 8192),
            "gpu_util": _safe_int(parts[3]),
            "gpu_temp": _safe_int(parts[4]),
        }
    except Exception:
        return None


def detect_gpu_once() -> dict[str, Any]:
    """Probe the primary GPU once and cache vendor, driver version, and VRAM stats."""
    global _GPU_CACHE, _HAS_NVIDIA_SMI
    if _GPU_CACHE is not None:
        return dict(_GPU_CACHE)

    nv = _query_nvidia_smi()
    if nv is not None:
        _HAS_NVIDIA_SMI = True
        _GPU_CACHE = dict(nv)
        return dict(_GPU_CACHE)

    _HAS_NVIDIA_SMI = False
    info: dict[str, Any] = {
        "gpu_name": "Unknown GPU",
        "vendor": "unknown",
        "driver_version": "",
        "vram_used_mb": 0,
        "vram_total_mb": 8192,
        "gpu_util": 0,
        "gpu_temp": 0,
    }

    if os.name == "nt":
        ps = (
            "Get-CimInstance Win32_VideoController | "
            "Where-Object { $_.AdapterRAM -gt 0 } | "
            "Sort-Object AdapterRAM -Descending | "
            "Select-Object -First 1 Name,AdapterRAM,DriverVersion | "
            "ConvertTo-Json -Compress"
        )
        try:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", ps],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=3,
                creationflags=_no_win_flag(),
            ).strip()
            if out:
                obj = json.loads(out)
                if isinstance(obj, list) and obj:
                    obj = obj[0]
                if isinstance(obj, dict):
                    name = str(obj.get("Name") or "").strip()
                    if name:
                        info["gpu_name"] = name
                        info["vendor"] = _infer_gpu_vendor(name)
                    if obj.get("DriverVersion"):
                        info["driver_version"] = str(obj["DriverVersion"]).strip()
                    if obj.get("AdapterRAM"):
                        mb = int(int(obj["AdapterRAM"]) / (1024 * 1024))
                        if mb > 256:
                            info["vram_total_mb"] = mb
        except Exception:
            pass

    _GPU_CACHE = dict(info)
    return dict(_GPU_CACHE)


class _MEMORYSTATUSEX(ctypes.Structure):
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
    """Return fast OS-level physical memory usage (ram_total_gb, ram_used_gb, ram_pct)."""
    if os.name == "nt":
        try:
            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                total_gb = round(stat.ullTotalPhys / (1024**3), 1)
                used_gb = round((stat.ullTotalPhys - stat.ullAvailPhys) / (1024**3), 1)
                return {
                    "ram_total_gb": total_gb,
                    "ram_used_gb": used_gb,
                    "ram_pct": int(stat.dwMemoryLoad),
                }
        except Exception:
            pass
        return {"ram_total_gb": 0.0, "ram_used_gb": 0.0, "ram_pct": 0}

    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            kv: dict[str, int] = {}
            for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if ":" not in line:
                    continue
                k, rest = line.split(":", 1)
                toks = rest.strip().split()
                if toks:
                    kv[k.strip()] = int(toks[0]) * 1024
            total_b = kv.get("MemTotal", 0)
            avail_b = kv.get("MemAvailable")
            if avail_b is None:
                avail_b = kv.get("MemFree", 0) + kv.get("Buffers", 0) + kv.get("Cached", 0)
            if total_b > 0:
                used_b = max(0, total_b - avail_b)
                return {
                    "ram_total_gb": round(total_b / (1024**3), 1),
                    "ram_used_gb": round(used_b / (1024**3), 1),
                    "ram_pct": int(round((used_b / total_b) * 100)),
                }
        except Exception:
            pass
    return {"ram_total_gb": 16.0, "ram_used_gb": 0.0, "ram_pct": 0}


def poll_gpu_light(
    cached_gpu: dict[str, Any] | None,
    game_running: bool,
    low_overhead: bool,
) -> dict[str, Any]:
    """Return combined GPU and RAM stats without spawning processes during low-overhead play.

    Probes via ``detect_gpu_once()`` only when ``cached_gpu`` is None. When
    ``game_running and low_overhead`` is True, all subprocess calls are skipped.
    Otherwise, ``nvidia-smi`` is polled only if ``detect_gpu_once()`` confirmed it exists.
    """
    gpu = dict(cached_gpu) if cached_gpu is not None else detect_gpu_once()
    if not (game_running and low_overhead) and _HAS_NVIDIA_SMI is True:
        fresh = _query_nvidia_smi()
        if fresh is not None:
            gpu = fresh
    ram = get_system_ram_stats()
    return {**gpu, **ram}


# ---------------------------------------------------------------------------
# 3. Shader Cache Hygiene
# ---------------------------------------------------------------------------

SHADER_STATUS_SCAN_LIMIT = 5000


def _scan_shader_cache_files(cache_dir: Path, limit: int | None = None) -> tuple[list[Path], int]:
    """All cache files (for archive/purge). With ``limit``, stop after that many entries: the status view runs
    inside /api/state and must never walk a huge folder that a runtime's cache_dir happens to point at."""
    if not cache_dir.is_dir():
        return [], 0
    files: list[Path] = []
    total_bytes = 0
    for seen, p in enumerate(cache_dir.rglob("*")):
        if limit is not None and seen >= limit:
            break
        if not p.is_file():
            continue
        if p.parent == cache_dir and p.name == DRIVER_STAMP_FILENAME:
            continue
        files.append(p)
        try:
            total_bytes += p.stat().st_size
        except OSError:
            pass
    return files, total_bytes


def get_shader_cache_status(cache_dir: Path, current_driver: str) -> dict[str, Any]:
    """Inspect shader cache size, file count, and driver stamp mismatch state."""
    cache_dir = Path(cache_dir)
    current_driver_str = str(current_driver or "").strip()
    files, total_bytes = _scan_shader_cache_files(cache_dir, limit=SHADER_STATUS_SCAN_LIMIT)
    file_count = len(files)

    stamp_path = cache_dir / DRIVER_STAMP_FILENAME
    stamped_driver = ""
    driver_changed = False

    if stamp_path.is_file():
        try:
            stamp_obj = json.loads(stamp_path.read_text(encoding="utf-8"))
            if isinstance(stamp_obj, dict):
                stamped_driver = str(stamp_obj.get("driver_version") or "").strip()
        except Exception:
            stamped_driver = ""
        if stamped_driver and current_driver_str and stamped_driver != current_driver_str:
            driver_changed = True
    elif file_count > 0 and current_driver_str:
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            stamp_path.write_text(
                json.dumps(
                    {
                        "driver_version": current_driver_str,
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            stamped_driver = current_driver_str
        except OSError:
            pass

    return {
        "cache_dir": str(cache_dir),
        "file_count": file_count,
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "stamped_driver": stamped_driver,
        "current_driver": current_driver_str,
        "driver_changed": driver_changed,
    }


def archive_and_purge_shader_cache(
    cache_dir: Path,
    current_driver: str,
    archive: bool = True,
) -> dict[str, Any]:
    """Optionally zip existing shader cache files, purge cache_dir, and stamp current_driver."""
    cache_dir = Path(cache_dir)
    current_driver_str = str(current_driver or "").strip()
    files, total_bytes = _scan_shader_cache_files(cache_dir)
    removed_files = len(files)
    archive_path = ""

    if archive and removed_files > 0:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        zip_path = cache_dir.parent / f"cache_backup_{ts}.zip"
        cache_dir.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in files:
                arcname = p.relative_to(cache_dir).as_posix()
                zf.write(p, arcname=arcname)
        archive_path = str(zip_path)

    if cache_dir.exists():
        shutil.rmtree(cache_dir, ignore_errors=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    stamp_path = cache_dir / DRIVER_STAMP_FILENAME
    stamp_path.write_text(
        json.dumps(
            {
                "driver_version": current_driver_str,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    return {
        "ok": True,
        "removed_files": removed_files,
        "freed_mb": round(total_bytes / (1024 * 1024), 2),
        "archive_path": archive_path,
        "status": get_shader_cache_status(cache_dir, current_driver_str),
    }


# ---------------------------------------------------------------------------
# 4. Real OS Playability Controls
# ---------------------------------------------------------------------------

class _GROUP_AFFINITY(ctypes.Structure):
    _fields_ = [
        ("Mask", ctypes.c_size_t),
        ("Group", ctypes.c_uint16),
        ("Reserved", ctypes.c_uint16 * 3),
    ]


class _PROCESSOR_RELATIONSHIP(ctypes.Structure):
    _fields_ = [
        ("Flags", ctypes.c_ubyte),
        ("EfficiencyClass", ctypes.c_ubyte),
        ("Reserved", ctypes.c_ubyte * 20),
        ("GroupCount", ctypes.c_uint16),
        ("GroupMask", _GROUP_AFFINITY * 1),
    ]


class _SLPI_EX_HEADER(ctypes.Structure):
    _fields_ = [
        ("Relationship", ctypes.c_int32),
        ("Size", ctypes.c_uint32),
        ("Processor", _PROCESSOR_RELATIONSHIP),
    ]


def apply_p_core_affinity(pid: int) -> dict[str, Any]:
    """Pin a Windows process to P-cores (highest EfficiencyClass) on hybrid CPUs."""
    if os.name != "nt":
        return {"applied": False, "hybrid": False, "reason": "non_windows"}
    if not pid or int(pid) <= 0:
        return {"applied": False, "hybrid": False, "reason": "invalid_pid"}

    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        get_lpi_ex = kernel32.GetLogicalProcessorInformationEx
        get_lpi_ex.argtypes = [ctypes.c_int32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        get_lpi_ex.restype = ctypes.c_int

        buf_len = ctypes.c_uint32(0)
        # RelationProcessorCore == 0
        get_lpi_ex(0, None, ctypes.byref(buf_len))
        if buf_len.value == 0:
            return {"applied": False, "hybrid": False, "reason": "query_failed"}

        raw_buf = (ctypes.c_ubyte * buf_len.value)()
        if not get_lpi_ex(0, ctypes.byref(raw_buf), ctypes.byref(buf_len)):
            return {"applied": False, "hybrid": False, "reason": "query_failed"}

        base_addr = ctypes.addressof(raw_buf)
        offset = 0
        cores: list[tuple[int, int]] = []
        group_affinity_size = ctypes.sizeof(_GROUP_AFFINITY)
        proc_header_offset = 8 + _PROCESSOR_RELATIONSHIP.GroupMask.offset

        while offset + 8 <= buf_len.value:
            hdr = _SLPI_EX_HEADER.from_address(base_addr + offset)
            rec_size = hdr.Size
            if rec_size < 8 or offset + rec_size > buf_len.value:
                break
            if hdr.Relationship == 0:
                eff_class = int(hdr.Processor.EfficiencyClass)
                group_count = int(hdr.Processor.GroupCount)
                for g_idx in range(group_count):
                    ga_off = offset + proc_header_offset + (g_idx * group_affinity_size)
                    if ga_off + group_affinity_size > offset + rec_size:
                        break
                    ga = _GROUP_AFFINITY.from_address(base_addr + ga_off)
                    if ga.Group == 0 and ga.Mask:
                        cores.append((eff_class, int(ga.Mask)))
            offset += rec_size

        distinct_classes = {ec for ec, _ in cores}
        if len(distinct_classes) <= 1:
            return {
                "applied": False,
                "hybrid": False,
                "core_count": len(cores),
                "reason": "non_hybrid_cpu",
            }

        max_ec = max(distinct_classes)
        p_masks = [mask for ec, mask in cores if ec == max_ec]
        combined_mask = 0
        for m in p_masks:
            combined_mask |= m
        if combined_mask == 0:
            return {"applied": False, "hybrid": True, "reason": "empty_p_core_mask"}

        open_proc = kernel32.OpenProcess
        open_proc.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        open_proc.restype = ctypes.c_void_p

        set_aff = kernel32.SetProcessAffinityMask
        set_aff.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        set_aff.restype = ctypes.c_int

        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [ctypes.c_void_p]
        close_handle.restype = ctypes.c_int

        # PROCESS_SET_INFORMATION (0x0200) | PROCESS_QUERY_INFORMATION (0x0400)
        handle = open_proc(0x0200 | 0x0400, 0, int(pid))
        if not handle:
            return {"applied": False, "hybrid": True, "reason": "open_process_failed"}
        try:
            ok = bool(set_aff(handle, combined_mask))
        finally:
            close_handle(handle)

        if not ok:
            return {"applied": False, "hybrid": True, "reason": "set_affinity_failed"}

        return {
            "applied": True,
            "hybrid": True,
            "mask": hex(combined_mask),
            "p_core_count": len(p_masks),
            "logical_p_cores": combined_mask.bit_count(),
        }
    except Exception as exc:
        return {"applied": False, "hybrid": False, "reason": str(exc)}


class SessionPowerPlan:
    """Temporarily activates High/Ultimate Performance power plan and restores the original."""

    def __init__(self) -> None:
        self._original_guid: str | None = None
        self._active_guid: str | None = None
        self._switched: bool = False

    def _run_powercfg(self, args: list[str]) -> tuple[int, str]:
        proc = subprocess.run(
            ["powercfg", *args],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=_no_win_flag(),
        )
        return proc.returncode, (proc.stdout or "")

    def activate(self, enable: bool) -> dict[str, Any]:
        """Switch to Ultimate or High Performance power plan when enable is True."""
        if not enable:
            return {"applied": False, "reason": "disabled"}
        if os.name != "nt":
            return {"applied": False, "reason": "non_windows"}

        try:
            if self._original_guid is None:
                rc, out = self._run_powercfg(["/getactivescheme"])
                if rc != 0:
                    return {"applied": False, "reason": "getactivescheme_failed"}
                m = _GUID_RE.search(out)
                if not m:
                    return {"applied": False, "reason": "original_guid_not_found"}
                self._original_guid = m.group(1).lower()

            _, list_out = self._run_powercfg(["/list"])
            available = {g.lower() for g in _GUID_RE.findall(list_out)}

            candidates: list[str] = []
            if ULTIMATE_PERF_PLAN_GUID in available:
                candidates.append(ULTIMATE_PERF_PLAN_GUID)
            if HIGH_PERF_PLAN_GUID in available or not candidates:
                candidates.append(HIGH_PERF_PLAN_GUID)

            if self._original_guid in candidates and self._original_guid == candidates[0]:
                return {
                    "applied": True,
                    "switched": False,
                    "guid": self._original_guid,
                    "original_guid": self._original_guid,
                }

            for target_guid in candidates:
                if target_guid == self._original_guid:
                    continue
                rc, _ = self._run_powercfg(["/setactive", target_guid])
                if rc == 0:
                    self._active_guid = target_guid
                    self._switched = True
                    return {
                        "applied": True,
                        "switched": True,
                        "guid": target_guid,
                        "original_guid": self._original_guid,
                    }

            return {
                "applied": False,
                "reason": "setactive_failed",
                "original_guid": self._original_guid,
            }
        except Exception as exc:
            return {"applied": False, "reason": str(exc)}

    def restore(self) -> dict[str, Any]:
        """Restore the original Windows power plan if this instance switched it."""
        if os.name != "nt":
            return {"restored": False, "reason": "non_windows"}
        if not self._switched or not self._original_guid:
            return {"restored": False, "reason": "not_switched"}

        orig = self._original_guid
        try:
            rc, _ = self._run_powercfg(["/setactive", orig])
            self._switched = False
            self._active_guid = None
            self._original_guid = None
            return {"restored": rc == 0, "guid": orig}
        except Exception as exc:
            self._switched = False
            return {"restored": False, "guid": orig, "reason": str(exc)}


def kill_process_tree(pid: int) -> bool:
    """Terminate a process and all of its child processes cleanly across Windows and POSIX."""
    if not pid or int(pid) <= 0:
        return False
    pid = int(pid)
    if os.name == "nt":
        try:
            res = subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                creationflags=_no_win_flag(),
            )
            if res.returncode == 0:
                return True
        except Exception:
            pass
        try:
            os.kill(pid, signal.SIGTERM)
            return True
        except OSError:
            return False

    try:
        pgid = os.getpgid(pid)
        if pgid == os.getpgrp():
            # Child shares the launcher's process group: never signal our own group.
            os.kill(pid, signal.SIGTERM)
            return True
        os.killpg(pgid, signal.SIGTERM)
        return True
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
            return True
        except OSError:
            return False


# ---------------------------------------------------------------------------
# 5. Read-Only Playability Preflight Diagnostics
# ---------------------------------------------------------------------------

def _read_reg_dword(hive: Any, subkey: str, value_name: str) -> int | None:
    if os.name != "nt" or winreg is None:
        return None
    try:
        with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return int(val)
    except OSError:
        return None


def _nearest_existing_path(path: Path) -> Path:
    cur = Path(path)
    if cur.exists():
        return cur
    for parent in cur.parents:
        if parent.exists():
            return parent
    return Path.cwd()


def probe_playability_diagnostics(
    workspace_dir: Path,
    vram_mb: int,
    active_preset: str,
) -> list[dict[str, Any]]:
    """Run read-only OS, storage, and GPU preset diagnostics for preflight display."""
    checks: list[dict[str, Any]] = []
    preset_str = str(active_preset or "")
    vram_val = int(vram_mb or 0)

    # 1. TDR Delay
    if os.name == "nt" and winreg is not None:
        tdr = _read_reg_dword(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
            "TdrDelay",
        )
        tdr_ok = tdr is not None and tdr >= 8
        tdr_entry: dict[str, Any] = {
            "id": "tdr_delay",
            "label": "GPU Driver TDR Timeout",
            "ok": tdr_ok,
            "detail": (
                f"TdrDelay is {tdr}s (>= 8s)"
                if tdr_ok
                else f"TdrDelay is {tdr if tdr is not None else 'default (2s)'}; recommend >= 8s to avoid shader-compile DXGI timeouts"
            ),
            "action_tab": "settings",
        }
        if not tdr_ok:
            tdr_entry["fix_hint"] = (
                'reg add "HKLM\\SYSTEM\\CurrentControlSet\\Control\\GraphicsDrivers" '
                "/v TdrDelay /t REG_DWORD /d 8 /f"
            )
        checks.append(tdr_entry)
    else:
        checks.append({
            "id": "tdr_delay",
            "label": "GPU Driver TDR Timeout",
            "ok": True,
            "detail": "Windows TDR registry check not applicable on this OS",
            "action_tab": "settings",
        })

    # 2. Disk Space
    probe_dir = _nearest_existing_path(Path(workspace_dir))
    try:
        usage = shutil.disk_usage(probe_dir)
        free_gb = round(usage.free / (1024**3), 1)
        disk_ok = usage.free >= 10 * (1024**3)
        disk_entry: dict[str, Any] = {
            "id": "disk_space",
            "label": "Workspace Free Disk Space",
            "ok": disk_ok,
            "detail": (
                f"{free_gb} GB free on workspace drive"
                if disk_ok
                else f"Only {free_gb} GB free (< 10 GB recommended for shader caches and overlays)"
            ),
            "action_tab": "settings",
        }
        if not disk_ok:
            disk_entry["fix_hint"] = "Free at least 10 GB on the workspace drive or move workspace_dir."
    except OSError as exc:
        disk_entry = {
            "id": "disk_space",
            "label": "Workspace Free Disk Space",
            "ok": False,
            "detail": f"Unable to check disk usage: {exc}",
            "action_tab": "settings",
        }
    checks.append(disk_entry)

    # 3. VRAM Headroom vs Preset
    preset_low = preset_str.lower()
    vram_warn = "12gb" in preset_low and vram_val <= 9000
    vram_entry: dict[str, Any] = {
        "id": "vram_headroom",
        "label": "VRAM Headroom vs Active Preset",
        "ok": not vram_warn,
        "detail": (
            f"Preset '{preset_str}' targets 12GB+ VRAM but GPU reports {vram_val} MB; switch to an 8GB speed/balanced preset"
            if vram_warn
            else f"Preset '{preset_str or 'default'}' matches {vram_val} MB VRAM headroom"
        ),
        "action_tab": "settings",
    }
    if vram_warn:
        vram_entry["fix_hint"] = "Select 'nvidia_8gb_speed', 'nvidia_8gb_balanced', or 'amd_8gb_rdna2_balanced'."
    checks.append(vram_entry)

    # 4. Windows Game Mode & HAGS (strictly read-only)
    if os.name == "nt" and winreg is not None:
        gm = _read_reg_dword(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\GameBar",
            "AutoGameModeEnabled",
        )
        hags = _read_reg_dword(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
            "HwSchMode",
        )
        gm_label = "On" if gm != 0 else "Off"
        hags_label = "On" if hags == 2 else ("Off" if hags == 1 else "Default")
        gm_hags_ok = gm != 0
        gm_entry: dict[str, Any] = {
            "id": "win_game_mode_hags",
            "label": "Windows Game Mode & HAGS",
            "ok": gm_hags_ok,
            "detail": f"Game Mode: {gm_label} · Hardware-Accelerated GPU Scheduling (HAGS): {hags_label}",
            "action_tab": "settings",
        }
        if not gm_hags_ok:
            gm_entry["fix_hint"] = "Enable Windows Game Mode in Settings -> Gaming -> Game Mode."
        checks.append(gm_entry)
    else:
        checks.append({
            "id": "win_game_mode_hags",
            "label": "Windows Game Mode & HAGS",
            "ok": True,
            "detail": "Windows Game Mode / HAGS check not applicable on this OS",
            "action_tab": "settings",
        })

    # 5. Visual C++ Runtime
    if os.name == "nt":
        sys_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        vc_dll = sys_root / "System32" / "vcruntime140.dll"
        vc_ok = vc_dll.is_file()
        vc_entry: dict[str, Any] = {
            "id": "vc_runtime",
            "label": "Visual C++ x64 Runtime",
            "ok": vc_ok,
            "detail": (
                f"Found {vc_dll}"
                if vc_ok
                else f"Missing {vc_dll}; required by compiled native runtimes and ASI plugins"
            ),
            "action_tab": "settings",
        }
        if not vc_ok:
            vc_entry["fix_hint"] = "Install Microsoft Visual C++ 2015-2022 Redistributable (x64)."
        checks.append(vc_entry)
    else:
        checks.append({
            "id": "vc_runtime",
            "label": "Visual C++ x64 Runtime",
            "ok": True,
            "detail": "VC++ runtime check not applicable on this OS",
            "action_tab": "settings",
        })

    return checks


# ---------------------------------------------------------------------------
# 6. Crash Exit-Code Intelligence & PII-Scrubbed Diagnostic Bundle
# ---------------------------------------------------------------------------

_KNOWN_CRASH_CODES: dict[int, tuple[str, str, list[str], bool]] = {
    0x887A0005: (
        "DXGI_ERROR_DEVICE_REMOVED (0x887A0005)",
        "The GPU device was reset or removed, typically due to VRAM exhaustion, unstable overclock, or driver fault.",
        [
            "Switch to an 8GB VRAM Guard preset (1024px mip cap, 1024 MB card buffer).",
            "Archive & purge the shader cache if GPU drivers were recently updated.",
            "Disable unstable GPU core/memory overclocks and retry.",
        ],
        True,
    ),
    0x887A0006: (
        "DXGI_ERROR_DEVICE_HUNG (0x887A0006)",
        "The GPU stopped responding within the Windows TDR timeout (often caused by heavy shader compilation).",
        [
            "Set Windows TdrDelay to 8 seconds or higher.",
            "Lower VD_PIPELINE_WAIT_MS / enable async shader warmup.",
            "Purge stale shader caches and test with Safe Mode if crashes persist.",
        ],
        True,
    ),
    0xC0000005: (
        "Access Violation (0xC0000005)",
        "The process attempted an invalid memory access, often triggered by conflicting overlay mods, ASI plugins, or stale caches.",
        [
            "Re-launch in Safe Mode (with overlay mods disabled) to isolate mod conflicts.",
            "Check mod overlay conflict report and disable overlapping ASI/INI packs.",
            "Archive & purge the shader cache and verify game/runtime files.",
        ],
        True,
    ),
    0xC0000135: (
        "Missing DLL / VC++ Runtime (0xC0000135)",
        "Windows could not load a required dynamic library (STATUS_DLL_NOT_FOUND), commonly vcruntime140.dll.",
        [
            "Install the Microsoft Visual C++ 2015-2022 Redistributable (x64).",
            "Verify the runtime binary and game directory contain all expected DLL dependencies.",
        ],
        False,
    ),
    0xC000007B: (
        "Bad program file (0xC000007B)",
        "Windows couldn't load the program: a file is damaged, only partly extracted, or a 32-bit DLL is mixed in with 64-bit files.",
        [
            "Extract the game and the game engine again from the original download, into a fresh folder.",
            "Install the Microsoft Visual C++ 2015-2022 Redistributable (x64), then restart your PC.",
        ],
        False,
    ),
    0xC0000142: (
        "A DLL failed to start (0xC0000142)",
        "A library the program needs failed to start, usually a missing or broken Visual C++ runtime or an overlay hooking in.",
        [
            "Install the Microsoft Visual C++ 2015-2022 Redistributable (x64), then restart your PC.",
            "Close overlays (Discord, MSI Afterburner/RivaTuner, Steam) and try Launch Safe Mode.",
        ],
        True,
    ),
    2: (
        "The engine didn't understand how it was started (exit code 2)",
        "The game engine refused the command ViceDeck started it with. That happens when the engine is an older or newer "
        "build than ViceDeck expects, or when the program picked as the engine is not the engine.",
        [
            "Get the engine again in the Setup Wizard (Game engine step) so you have its current build.",
            "Check that the engine path points at the engine's own .exe, not the game, a launcher or an installer.",
        ],
        False,
    ),
    101: (
        "The game engine hit an internal error (exit code 101)",
        "The engine stopped on an error inside its own code (a Rust 'panic'). Its last message, shown below, says where.",
        [
            "Get the engine again in the Setup Wizard (Game engine step): a newer build may already fix it.",
            "Press Launch Safe Mode (one run with mods off). If that works, a mod is the cause.",
            "Still stuck? Share the engine's last message with the engine's author (its GitHub Issues page) or in the ViceDeck Fluxer.",
        ],
        True,
    ),
    0xC000001D: (
        "Your processor can't run this engine (0xC000001D)",
        "The engine used a processor instruction your CPU doesn't have, almost always AVX2 (missing on CPUs from before about "
        "2013 and on some budget chips). No setting can fix that.",
        [
            "Search your CPU's model name plus 'AVX2'. If it has no AVX2, ask the engine's author for a build without it, or pick a different engine in the Setup Wizard.",
            "If your CPU does have AVX2: update Windows, and if the PC is a virtual machine, turn on CPU passthrough.",
        ],
        False,
    ),
    0xC0000409: (
        "The engine shut itself down (0xC0000409)",
        "The engine found a problem it can't recover from and closed on purpose. For these engines that is usually running "
        "out of memory or an internal error; its last message, shown below, says which.",
        [
            "If the last message says 'memory allocation ... failed': close other programs and let Windows manage the page file "
            "(Settings > System > About > Advanced system settings > Performance Settings > Advanced > Virtual memory). 16 GB of RAM is the practical minimum.",
            "Get the engine again in the Setup Wizard (Game engine step), and update your graphics driver.",
            "Press Launch Safe Mode (one run with mods off). If that works, a mod is the cause.",
        ],
        True,
    ),
    0xC0000017: (
        "Out of memory (0xC0000017)",
        "Windows ran out of memory for the engine (RAM plus page file).",
        [
            "Close other programs, and let Windows manage the page file size (Settings > System > About > Advanced system settings > Performance Settings > Advanced > Virtual memory).",
            "Pick a lighter graphics profile (the 8 GB or low-end one).",
        ],
        True,
    ),
    0xC000012D: (
        "Out of memory (0xC000012D)",
        "Windows' memory limit (RAM plus page file) was reached, so the engine couldn't get the memory it asked for.",
        [
            "Let Windows manage the page file size (Settings > System > About > Advanced system settings > Performance Settings > Advanced > Virtual memory), or make it bigger.",
            "Close other programs and pick a lighter graphics profile.",
        ],
        True,
    ),
    0xC0000022: (
        "Windows blocked the engine (0xC0000022)",
        "Access was denied to a file the engine needs, usually antivirus, Controlled folder access, or the game sitting in a protected folder.",
        [
            "Open Windows Security > Virus & threat protection > Protection history. If a game or engine file is listed and you trust it, Restore it.",
            "Move the game and engine out of Program Files and OneDrive (for example to C:\\Games).",
        ],
        False,
    ),
    0xC0000006: (
        "A file couldn't be read from the drive (0xC0000006)",
        "Windows couldn't read part of the engine or game from disk: a removed USB drive, a failing disk, or a OneDrive file that isn't downloaded.",
        [
            "Keep the game and engine on an internal drive, outside OneDrive (for example C:\\Games).",
            "If they are already there, extract both again from the original download.",
        ],
        False,
    ),
    0x80000003: (
        "The engine stopped on a check that failed (0x80000003)",
        "The engine hit an internal check (an 'assert' or breakpoint) and stopped. Its last message, shown below, says which.",
        [
            "Get the engine again in the Setup Wizard (Game engine step): it may be a debug or broken build.",
            "Press Launch Safe Mode (one run with mods off). If that works, a mod is the cause.",
        ],
        True,
    ),
    0xC0000374: (
        "Memory got corrupted (0xC0000374)",
        "Something inside the engine's process wrote over memory it didn't own, most often a mod, an ASI plugin or an overlay hooking in.",
        [
            "Press Launch Safe Mode (one run with mods off). If that works, a mod is the cause.",
            "Close overlays (Discord, MSI Afterburner/RivaTuner, Steam, OBS) and try again.",
        ],
        True,
    ),
    0xC00000FD: (
        "Stack Overflow (0xC00000FD)",
        "A thread exhausted its call stack, often due to recursive plugin hooks or corrupted runtime/overlay state.",
        [
            "Test launching in Safe Mode without third-party ASI or overlay hooks.",
            "Verify runtime build integrity and reset custom launch arguments.",
        ],
        True,
    ),
}


# What a runtime's last log lines say when it quits at startup -> (cause in plain words, what to do).
_STARTUP_LOG_HINTS: list[tuple[tuple[str, ...], str, str]] = [
    (("vcruntime", "msvcp", "vcomp", "api-ms-win-crt", "ucrtbase"),
     "A Microsoft Visual C++ file is missing.",
     "Install the Microsoft Visual C++ 2015-2022 Redistributable (x64) from aka.ms/vs/17/release/vc_redist.x64.exe, then restart your PC."),
    (("contains a virus", "potentially unwanted", "winerror 225", "os error 225", "access is denied", "os error 5)", "permission denied"),
     "Windows blocked a file (antivirus or permissions).",
     "Open Windows Security > Virus & threat protection > Protection history. If a game or engine file is listed and you trust it, Restore it. Don't put the game in Program Files."),
    (("no such file", "cannot find the file", "cannot find the path", "file not found", "failed to open", "os error 2)", "os error 3)"),
     "The engine couldn't find a file it needs, usually part of the game files.",
     "Keep the game's .exe in the folder with the rest of the game files, and make sure the extraction finished. Then pick the game again with + Add game files..."),
    (("invalid pe", "not a valid", "bad image", "unsupported executable", "unsupported title", "invalid header", "unknown format"),
     "The engine doesn't recognise that .exe as the game.",
     "Pick the game's main .exe (the biggest one in the game folder), not a launcher, installer or a file from another game."),
    (("vk_error", "vulkan error", "failed to create device", "createdevice failed", "dxgi_error", "no suitable gpu",
      "no suitable adapter", "feature level", "device lost"),
     "The graphics card or driver couldn't start the engine.",
     "Update your graphics driver (NVIDIA, AMD or Intel), and plug the monitor into the graphics card, not the motherboard."),
    (("unrecognized subcommand", "unexpected argument", "unrecognized option", "unknown option", "unknown argument",
      "invalid value for", "found argument"),
     "The engine didn't understand the command ViceDeck started it with, so its build doesn't match what ViceDeck expects.",
     "Get the engine again in the Setup Wizard (Game engine step) so you have its current build, and check the engine path points at the engine's own .exe."),
    (("memory allocation of", "out of memory", "outofmemory", "e_outofmemory", "cannot allocate memory", "failed to allocate"),
     "The PC ran out of memory while the engine was starting.",
     "Close other programs and let Windows manage the page file (Settings > System > About > Advanced system settings > Performance Settings > Advanced > Virtual memory). Pick a lighter graphics profile; 16 GB of RAM is the practical minimum."),
    (("panicked at",),
     "The engine hit an internal error (a 'panic'); its last message says where.",
     "Get the engine again in the Setup Wizard (Game engine step), since a newer build may fix it. If not, share the engine's last message with its author or in the ViceDeck Fluxer."),
]


_TRACE_PREFIX_RE = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s+")
_LOG_NOISE_RE = re.compile(r"RUST_BACKTRACE|for more information, try|^usage:|^\s*$", re.I)
_LOG_ERROR_RE = re.compile(
    r"\b(error|panicked|fatal|failed|failure|exception|cannot|can't|could not|couldn't|not found|unrecognized|"
    r"unexpected argument|denied|missing|unsupported|abort(ed)?)\b", re.I)


def engine_last_error(log_tail: list[str]) -> str:
    """The engine's most telling error line from the end of its log (timestamp stripped), or ''."""
    for raw in reversed(list(log_tail or [])):
        line = str(raw).strip()
        if not line or _LOG_NOISE_RE.search(line) or line.startswith("[launcher]"):
            continue
        if _TRACE_PREFIX_RE.match(line):
            if " ERROR " not in line[:48]:
                continue  # the engine's own INFO/WARN lines: only its ERROR level counts
            line = _TRACE_PREFIX_RE.sub("", line)
        elif not _LOG_ERROR_RE.search(line):
            continue
        return line if len(line) <= 260 else line[:257] + "..."
    return ""


# Module names Windows records for a crash -> (what that module is, what to do).
_FAULT_MODULE_HINTS: list[tuple[tuple[str, ...], str, str]] = [
    (("vcruntime", "msvcp", "ucrtbase", "api-ms-win-crt", "concrt", "vcomp"),
     "a Microsoft Visual C++ file",
     "Install (or Repair) the Microsoft Visual C++ 2015-2022 Redistributable (x64) from aka.ms/vs/17/release/vc_redist.x64.exe, then restart your PC."),
    (("nvwgf", "nvoglv", "nvd3dum", "nvgpucomp", "nvlddmkm", "nvapi", "amdxc", "amdvlk", "atiumd", "atidxx", "amdxx",
      "igxel", "igd10", "igc64", "igdumd", "igd12", "intelocl"),
     "the graphics driver",
     "Do a clean install of the latest graphics driver from NVIDIA, AMD or Intel (in the installer pick Custom > Clean install), then restart."),
    (("rtsshooks", "discordhook", "gameoverlayrenderer", "graphics-hook", "obs-", "nvspcap", "overlay", "reshade",
      "mshook", "fraps", "bdcamvk", "action_x64"),
     "an overlay or screen recorder hooking into the game",
     "Close overlays and recorders (Discord, MSI Afterburner/RivaTuner, Steam, OBS, GeForce Experience) and try again."),
]


def windows_fault_module(exe_name: str, since_s: float = 30.0) -> str:
    """The module Windows Error Reporting blamed for the latest crash of *exe_name* (Application log, event 1000), or ''."""
    if os.name != "nt" or not exe_name:
        return ""
    safe = re.sub(r"[^A-Za-z0-9._ -]", "", exe_name)
    ps = (
        f"$s=(Get-Date).AddSeconds(-{int(max(5, since_s))});"
        "Get-WinEvent -FilterHashtable @{LogName='Application';Id=1000;StartTime=$s} -MaxEvents 10 -ErrorAction SilentlyContinue | "
        f"Where-Object {{ $_.Properties[0].Value -ieq '{safe}' }} | Select-Object -First 1 | "
        "ForEach-Object { $_.Properties[3].Value }"
    )
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip()
    except Exception:
        return ""
    return out.splitlines()[0].strip()[:120] if out else ""


def _fault_module_finding(module: str, engine_exe: str = "") -> tuple[str, str] | None:
    low = (module or "").lower()
    if not low:
        return None
    for needles, what, fix in _FAULT_MODULE_HINTS:
        if any(n in low for n in needles):
            return (f"Windows recorded the crash inside {module}, which is {what}.", fix)
    if engine_exe and low == engine_exe.lower():
        return (f"Windows recorded the crash inside the engine itself ({module}).",
                "Get the engine again in the Setup Wizard (Game engine step). If it still crashes, share the Diagnostic ZIP with the engine's author or in the ViceDeck Fluxer.")
    return None


def _startup_findings(log_tail: list[str], game_check: dict[str, Any] | None) -> list[tuple[str, str]]:
    findings: list[tuple[str, str]] = []
    if game_check and (not game_check.get("ok") or game_check.get("level") == "warn"):
        findings.append(("There's a problem with the game files: " + str(game_check.get("message") or "the .exe can't be used."),
                         "Fix the game files first (see above), then pick the game again with + Add game files..."))
    text = "\n".join(log_tail or []).lower()
    for needles, cause, fix in _STARTUP_LOG_HINTS:
        if any(n in text for n in needles):
            findings.append((cause, fix))
    return findings


RAPID_EXIT_CHECKLIST = [
    "Game files: the .exe must be the full game, extracted (not still zipped) and in the same folder as the rest of the game files. Re-pick it with + Add game files...",
    "Visual C++: install the Microsoft Visual C++ 2015-2022 Redistributable (x64), then restart your PC.",
    "Antivirus: check Windows Security > Virus & threat protection > Protection history for game or engine files it removed.",
    "Graphics driver: update it from NVIDIA, AMD or Intel.",
    "Mods: press Launch Safe Mode (one run with mods off). If that works, a mod is the cause.",
    "Still stuck? Press Export Diagnostic ZIP and share it in the ViceDeck Fluxer so someone can look.",
]


def diagnose_exit_code(
    rc: int,
    uptime_s: float,
    log_tail: list[str],
    game_check: dict[str, Any] | None = None,
    fault_module: str = "",
    engine_exe: str = "",
) -> dict[str, Any] | None:
    """Analyze a non-zero process exit code and return structured crash guidance in plain words.

    *game_check* is ``setup_guide.assess_game_exe`` for the game that was started; a problem there (and anything
    the last log lines give away) is listed first."""
    if rc == 0:
        return None

    u32 = int(rc) & 0xFFFFFFFF
    hex_code = f"0x{u32:08X}"
    tail = list(log_tail or [])[-25:]
    rapid_crash = float(uptime_s) < 10.0

    engine_said = engine_last_error(tail)
    findings = _startup_findings(tail, game_check) if rapid_crash else []
    fault = _fault_module_finding(fault_module, engine_exe)
    if fault and fault not in findings:
        findings.append(fault)
    if u32 in _KNOWN_CRASH_CODES:
        title, likely_cause, recs, safe_mode = _KNOWN_CRASH_CODES[u32]
        recommendations = list(recs)
        if rapid_crash:
            likely_cause = f"{likely_cause} It closed {uptime_s:.1f} seconds after starting."
            safe_mode = True
        if findings:
            likely_cause = f"{likely_cause} Most likely: {findings[0][0]}"
    elif rapid_crash:
        title = f"The game closed right away ({uptime_s:.1f} s)"
        if findings:
            likely_cause = "The game engine started and quit before the game could open. Most likely: " + findings[0][0]
        elif engine_said:
            likely_cause = ("The game engine started and quit before the game could open. Its last message (below) is the best "
                            "clue. If it doesn't make the cause clear, check the things below in order.")
        elif fault_module:
            likely_cause = (f"The game engine started and quit before the game could open. Windows recorded the crash inside "
                            f"{fault_module}. Check the things below in order.")
        else:
            likely_cause = ("The game engine started and quit before the game could open. That almost always means one of the "
                            "things below, roughly from most to least likely. Check them in order.")
        recommendations = list(RAPID_EXIT_CHECKLIST)
        safe_mode = True
    else:
        title = f"Unexpected Exit ({hex_code})"
        likely_cause = f"The process exited with non-zero status {rc} ({hex_code}) after {uptime_s:.1f}s."
        recommendations = [
            "Review the trailing session log lines for errors.",
            "Generate a diagnostic bundle if the issue recurs.",
        ]
        safe_mode = False

    if findings:
        fixes = [fix for _, fix in findings]
        recommendations = fixes + [r for r in recommendations if r not in fixes]
    return {
        "exit_code": int(rc),
        "hex_code": hex_code,
        "title": title,
        "likely_cause": likely_cause,
        "recommendations": recommendations,
        "suggest_safe_mode": safe_mode,
        "engine_said": engine_said,
        "fault_module": fault_module,
        "uptime_s": round(float(uptime_s), 1),
        "tail": tail,
    }


def _scrub_text(text: str) -> str:
    s = _BEARER_RE.sub(r"\1[REDACTED]", text)
    s = _GH_TOKEN_RE.sub("[REDACTED_TOKEN]", s)
    s = _WIN_USER_BACKSLASH_RE.sub(r"\1<USER>", s)
    s = _WIN_USER_SLASH_RE.sub(r"\1<USER>", s)
    s = _POSIX_HOME_RE.sub(r"\1<USER>", s)
    return s


def _is_secret_key(key: str) -> bool:
    low = key.strip().lower()
    if low in _SECRET_EXACT_KEYS or low.endswith("_token"):
        return True
    return any(sub in low for sub in _SECRET_SUBSTRINGS)


def _scrub_value(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            k_str = str(k)
            if _is_secret_key(k_str):
                out[k_str] = "[REDACTED]" if v not in ("", None) else ""
            else:
                out[k_str] = _scrub_value(v)
        return out
    if isinstance(value, list):
        return [_scrub_value(item) for item in value]
    if isinstance(value, tuple):
        return [_scrub_value(item) for item in value]
    if isinstance(value, str):
        return _scrub_text(value)
    return value


def _read_latest_log(logs_dir: Path, max_bytes: int = 512 * 1024) -> str:
    logs_path = Path(logs_dir)
    if not logs_path.is_dir():
        return "(no logs directory found)\n"
    candidates = [p for p in logs_path.iterdir() if p.is_file()]
    if not candidates:
        return "(no session log files found)\n"
    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    try:
        size = latest.stat().st_size
        with latest.open("rb") as fh:
            if size > max_bytes:
                fh.seek(-max_bytes, os.SEEK_END)
            raw = fh.read()
        text = raw.decode("utf-8", errors="replace")
        return _scrub_text(text)
    except OSError as exc:
        return f"(failed to read latest log: {_scrub_text(str(exc))})\n"


def build_diagnostic_bundle_zip(
    root: Path,
    config: dict,
    preflight: dict,
    hw_stats: dict,
    logs_dir: Path,
    last_crash: dict | None,
) -> bytes:
    """Build an in-memory PII-scrubbed diagnostic zip archive for troubleshooting."""
    _ = Path(root)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "config_redacted.json",
            json.dumps(_scrub_value(config or {}), indent=2, default=str),
        )
        zf.writestr(
            "preflight.json",
            json.dumps(_scrub_value(preflight or {}), indent=2, default=str),
        )
        zf.writestr(
            "hw_stats.json",
            json.dumps(_scrub_value(hw_stats or {}), indent=2, default=str),
        )
        zf.writestr(
            "last_crash.json",
            json.dumps(_scrub_value(last_crash), indent=2, default=str),
        )
        zf.writestr("latest_session.log", _read_latest_log(Path(logs_dir)))
    return buf.getvalue()
