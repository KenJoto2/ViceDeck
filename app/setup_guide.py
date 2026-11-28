"""Pure helpers for the first-run setup wizard (stdlib only, no server state).

- assess_game_exe: live validation of the game executable path typed in step 1
- recommend_preset: GPU -> preset recommendation with a plain-words reason (step 2)
- runtime_choices: runtimes grouped by family with one recommended per vendor (step 3)
- find_game_exes: "Find it for me" in step 1, a bounded scan of the usual game library folders
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

GAME_EXTS = (".exe", ".xex")
# File names that are almost never the game itself.
HELPER_MARKERS = ("setup", "unins", "install", "redist", "vcredist", "vc_redist", "crash", "report", "dxsetup", "updater", "uninstall", "easyanticheat", "helper")
MIN_GAME_BYTES = 1 * 1024 * 1024


def assess_game_exe(raw: str, root: Path) -> dict[str, Any]:
    """Check a game executable path. Relative paths resolve against the ViceDeck folder.

    Returns {"ok", "level" ("ok"|"warn"|"error"), "message", "resolved", "suggestions"}.
    ``ok`` is True when the file exists (warnings may still apply).
    """
    text = str(raw or "").strip().strip('"')
    if not text:
        return {"ok": False, "level": "error", "message": "Enter the path to the game's .exe (or use Browse...).", "resolved": "", "suggestions": []}
    if "\x00" in text:
        return {"ok": False, "level": "error", "message": "Invalid path.", "resolved": "", "suggestions": []}
    p = Path(os.path.expanduser(text))
    if not p.is_absolute():
        p = root / p
    try:
        resolved = p.resolve()
    except (OSError, RuntimeError):
        resolved = p
    out: dict[str, Any] = {"ok": False, "level": "error", "message": "", "resolved": str(resolved), "suggestions": []}
    if resolved.is_dir():
        found = []
        try:
            for entry in sorted(resolved.iterdir()):
                if entry.is_file() and entry.suffix.lower() in GAME_EXTS and not _is_helper(entry.name):
                    found.append(str(entry))
                if len(found) >= 8:
                    break
        except OSError:
            pass
        out["suggestions"] = found
        out["message"] = "That is a folder. Pick the game's .exe inside it" + (" (candidates below)." if found else "; no .exe found at the top level.")
        return out
    if not resolved.exists():
        parent = resolved.parent
        out["message"] = "File not found." + (" The folder exists, check the file name." if parent.is_dir() else " The folder does not exist either.")
        if parent.is_dir():
            try:
                out["suggestions"] = [str(e) for e in sorted(parent.iterdir()) if e.is_file() and e.suffix.lower() in GAME_EXTS and not _is_helper(e.name)][:8]
            except OSError:
                pass
        return out
    out["ok"] = True
    size = 0
    try:
        size = resolved.stat().st_size
    except OSError:
        pass
    warnings = []
    if resolved.suffix.lower() not in GAME_EXTS:
        warnings.append(f"'{resolved.suffix or 'no extension'}' is unusual; the game is normally an .exe")
    if _is_helper(resolved.name):
        warnings.append("this looks like an installer/helper, not the game")
    if 0 < size < MIN_GAME_BYTES:
        warnings.append(f"only {size // 1024} KB; the real game executable is usually much larger")
    if warnings:
        out["level"] = "warn"
        out["message"] = "Found, but " + "; ".join(warnings) + "."
    else:
        out["level"] = "ok"
        out["message"] = f"Found {resolved.name} ({size / (1024 * 1024):.1f} MB)."
    return out


def _is_helper(name: str) -> bool:
    low = name.lower()
    return any(m in low for m in HELPER_MARKERS)


# What the wizard asks when GPU detection fails; the name feeds recommend_preset like a detected one.
GPU_HINT_NAMES = {"nvidia": "NVIDIA GPU (you picked)", "amd": "AMD Radeon GPU (you picked)", "intel": "Intel GPU (you picked)"}


def gpu_vendor(gpu_name: str) -> str:
    low = str(gpu_name or "").lower()
    if any(k in low for k in ("amd", "radeon", "rx ")):
        return "amd"
    if any(k in low for k in ("nvidia", "geforce", "rtx", "gtx", "quadro")):
        return "nvidia"
    if any(k in low for k in ("intel", "arc ", "iris", "uhd")):
        return "intel"
    return "unknown"


def recommend_preset(gpu_name: str, vram_mb: int | None, presets: dict[str, Any]) -> dict[str, Any]:
    """Pick a preset id for the detected GPU and explain why in plain words."""
    vendor = gpu_vendor(gpu_name)
    try:
        vram = int(vram_mb or 0)
    except (TypeError, ValueError):
        vram = 0
    gb = f"{vram / 1024:.0f} GB" if vram else "unknown VRAM"
    if vendor == "amd":
        if vram and vram <= 9000:
            pid, why = "amd_8gb_rdna2_balanced", f"AMD card with {gb}: renders at 540p and upscales to 1080p so textures fit in video memory."
        else:
            pid, why = "amd_rdna3_speed", f"AMD card with {gb}: uses Wave64 compute tuning and 720p internal resolution for high frame rates."
    elif vendor == "nvidia":
        if vram >= 11500:
            pid, why = "nvidia_12gb_quality", f"NVIDIA card with {gb}: enough memory for 1080p with high-detail textures."
        elif vram >= 7500:
            pid, why = "nvidia_8gb_speed", f"NVIDIA card with {gb}: 540p internal resolution upscaled to 1080p keeps the frame rate steady."
        else:
            pid, why = "cross_low_latency", f"NVIDIA card with {gb}: under 8 GB, so the light windowed preset is safest."
    elif vendor == "intel":
        pid, why = "cross_low_latency", "Intel graphics: the light cross-vendor preset (windowed, low latency) is the safest start."
    else:
        pid, why = "cross_low_latency", "GPU not detected: starting with the light cross-vendor preset. You can change it any time in the footer PROFILE menu."
    if presets and pid not in presets:
        fallback = next(iter(presets), pid)
        why += f" (preset '{pid}' is not in your config, using '{fallback}'.)"
        pid = fallback
    label = str((presets.get(pid) or {}).get("label") or pid) if presets else pid
    return {"preset": pid, "label": label, "vendor": vendor, "vram_mb": vram, "reason": why}


def runtime_choices(runtimes: list[dict[str, Any]], user_vendor: str = "unknown") -> dict[str, Any]:
    """Group runtimes by code family and mark one recommended runtime per vendor (amd / nvidia / cross).

    Returns {"families": [{"family", "runtimes": [...]}], "recommended": {"amd": id, ...}, "for_you": id}.
    Standalone-only (GPL-2.0 isolated) runtimes are listed but never recommended.
    """
    families: dict[str, list[dict[str, Any]]] = {}
    for rt in runtimes or []:
        if not isinstance(rt, dict) or not rt.get("id") or rt.get("retired"):
            continue  # retired = upstream deleted / taken down; kept in config only so old settings load
        fam = str(rt.get("family") or "independent")
        families.setdefault(fam, []).append({
            "id": rt["id"],
            "name": str(rt.get("name") or rt["id"]),
            "vendor": str(rt.get("vendor") or "cross"),
            "upstream": str(rt.get("upstream") or ""),
            "license": str(rt.get("license") or ""),
            "notes": str(rt.get("notes") or "")[:200],
            "standalone_only": bool(rt.get("standalone_only")),
            "featured": bool(rt.get("featured")),
            "exe_exists": bool(rt.get("exe_exists")),
            "repo_exists": bool(rt.get("repo_exists")),
            "has_build": bool(rt.get("build_args")),
            "downloadable": rt.get("prebuilt") is not False,
        })

    def score(r: dict[str, Any]) -> int:
        # Installed beats downloadable beats featured: a first run should end in a working PLAY.
        return (8 if r["exe_exists"] else 0) + (5 if r["downloadable"] else 0) + (3 if r["featured"] else 0) + (2 if "release" in r["id"] else 0) + (1 if r["repo_exists"] else 0)

    recommended: dict[str, str] = {}
    flat = [r for rs in families.values() for r in rs if not r["standalone_only"]]
    for vendor in ("amd", "nvidia", "cross"):
        cands = [r for r in flat if r["vendor"] == vendor]
        if cands:
            recommended[vendor] = max(cands, key=score)["id"]
    uv = user_vendor if user_vendor in ("amd", "nvidia") else "cross"
    for_you = recommended.get(uv) or recommended.get("cross") or (flat[0]["id"] if flat else "")
    ordered = sorted(families.items(), key=lambda kv: (kv[0] in ("isolated",), kv[0]))
    return {"families": [{"family": f, "runtimes": rs} for f, rs in ordered], "recommended": recommended, "for_you": for_you}


# Names the game's executable has (dumped title and the community name); compared case-insensitively.
GAME_EXE_NAMES = ("game_scarlett_master.exe", "miamisimulator.exe", "miami simulator.exe")


def default_game_roots(home: Path | None = None, drives: str = "CDEFGH", extra: list[Path] | None = None) -> list[Path]:
    """Usual places a game folder lives on Windows: Steam, Xbox app, Epic, plus Downloads/Desktop/Games.

    *extra* adds caller-chosen folders, e.g. the folder ViceDeck was unzipped into (people often put
    the game right next to it)."""
    home = home or Path.home()
    roots = [home / "Downloads", home / "Desktop", home / "Games", home / "Documents",
             home / "OneDrive" / "Desktop", home / "OneDrive" / "Documents"]
    roots += [Path(p) for p in (extra or [])]
    if os.name == "nt":
        for d in drives:
            base = Path(f"{d}:/")
            roots += [base / "Program Files (x86)/Steam/steamapps/common", base / "SteamLibrary/steamapps/common",
                      base / "XboxGames", base / "Program Files/Epic Games", base / "Epic Games", base / "Games"]
    return roots


def find_game_exes(roots: list[Path], max_depth: int = 4, time_budget_s: float = 6.0, limit: int = 8) -> list[str]:
    """Look for the game's executable under ``roots`` (breadth-first, depth- and time-limited, read-only)."""
    deadline = time.monotonic() + time_budget_s
    names = set(GAME_EXE_NAMES)
    hits: list[str] = []
    seen: set[str] = set()
    queue: list[tuple[Path, int]] = [(Path(r), 0) for r in roots]
    while queue and time.monotonic() < deadline and len(hits) < limit:
        folder, depth = queue.pop(0)
        try:
            key = str(folder.resolve()).lower()
            if key in seen or not folder.is_dir():
                continue
            seen.add(key)
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for e in entries:
            try:
                if e.is_file() and e.name.lower() in names:
                    hits.append(e.path)
                elif e.is_dir(follow_symlinks=False) and depth < max_depth and not e.name.startswith((".", "$")) \
                        and e.name.lower() not in ("node_modules", "windows", "appdata", "__pycache__"):
                    queue.append((Path(e.path), depth + 1))
            except OSError:
                continue
    return hits
