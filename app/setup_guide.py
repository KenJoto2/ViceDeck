"""Pure helpers for the first-run setup wizard (stdlib only, no server state).

- assess_game_exe: live validation of the game executable path typed in step 1
- recommend_preset: GPU -> preset recommendation with a plain-words reason (step 2)
- runtime_choices: runtimes grouped by family with one recommended per vendor (step 3)
- find_game_candidates: "Find it for me" in step 1, a bounded scan of the usual game library folders
- scan_game_folder: what is inside a folder the user picked (nested .exe, zipped files, game data without .exe)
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


# Zipped downloads people forget to extract, and data files that sit next to the game's .exe.
ARCHIVE_EXTS = (".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".xz", ".001")
GAME_DATA_NAMES = ("microsoftgame.config", "appxmanifest.xml", "appxblockmap.xml", "resources.pri")
GAME_DATA_EXTS = (".rpf", ".pak", ".pck", ".xvc", ".xvd", ".arc", ".big")
# Hints in an .exe name that mean "probably the game", for dumps renamed by whoever shared them.
GAME_NAME_HINTS = ("miami", "scarlett")
BIG_FOLDER_BYTES = 100 * 1024 * 1024
SKIP_SCAN_DIRS = ("node_modules", "windows", "appdata", "__pycache__", "$recycle.bin", "system volume information")

QUARANTINE_HELP = ("Windows Security often deletes a game's .exe right after you extract it. Open Windows Security > "
                   "Virus & threat protection > Protection history. If the .exe is listed there and you trust where the "
                   "files came from, choose Actions > Restore, then pick it again here.")
EXTENSIONS_TIP = ("Tip: if file names don't end in .exe, Windows is hiding extensions. Look for the file whose Type says "
                  "Application.")
EXTRACT_HELP = "Right-click it and choose Extract All..., then pick the extracted folder here."


def _is_archive(name: str) -> bool:
    return name.lower().endswith(ARCHIVE_EXTS)


def _is_game_data(name: str) -> bool:
    low = name.lower()
    return low in GAME_DATA_NAMES or low.endswith(GAME_DATA_EXTS)


def _exe_rank(name: str, size: int) -> tuple:
    low = name.lower()
    known = 0 if low in GAME_EXE_NAMES else 1 if any(t in low for t in GAME_NAME_HINTS) else 2
    return (known, size < MIN_GAME_BYTES, -size, low)


def scan_game_folder(folder: Path, max_depth: int = 4, time_budget_s: float = 3.0, max_entries: int = 20000) -> dict[str, Any]:
    """Read-only look through a folder the user picked: game .exe candidates (best first, in any subfolder),
    zipped files that were never extracted, and whether game data sits there without an .exe."""
    deadline = time.monotonic() + time_budget_s
    exes: list[tuple[tuple, str]] = []
    archives: list[str] = []
    data_dirs: list[str] = []
    total = seen = 0
    queue: list[tuple[Path, int]] = [(Path(folder), 0)]
    while queue and time.monotonic() < deadline and seen < max_entries:
        cur, depth = queue.pop(0)
        try:
            entries = list(os.scandir(cur))
        except OSError:
            continue
        has_data = False
        for e in entries:
            seen += 1
            try:
                if e.is_file():
                    size = e.stat().st_size
                    total += size
                    low = e.name.lower()
                    if low.endswith(GAME_EXTS) and not _is_helper(e.name):
                        exes.append((_exe_rank(e.name, size), e.path))
                    elif _is_archive(low):
                        archives.append(e.path)
                    elif _is_game_data(low):
                        has_data = True
                elif e.is_dir(follow_symlinks=False) and depth < max_depth and not e.name.startswith((".", "$")) \
                        and e.name.lower() not in SKIP_SCAN_DIRS:
                    queue.append((Path(e.path), depth + 1))
            except OSError:
                continue
        if has_data:
            data_dirs.append(str(cur))
    exes.sort()
    return {"exes": [p for _, p in exes], "archives": archives[:8], "data_dirs": data_dirs[:8],
            "has_game_data": bool(data_dirs) or total >= BIG_FOLDER_BYTES, "total_bytes": total}


def _zip_exes(path: Path) -> list[str]:
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            return [n for n in z.namelist() if n.lower().endswith(".exe") and not _is_helper(Path(n).name)][:8]
    except (OSError, zipfile.BadZipFile, ValueError):
        return []


def _short(path: str | Path, base: Path) -> str:
    try:
        return str(Path(path).relative_to(base))
    except ValueError:
        return str(path)


def assess_game_exe(raw: str, root: Path) -> dict[str, Any]:
    """Check a game executable path. Relative paths resolve against the ViceDeck folder.

    Accepts the .exe itself or any folder above it: a folder is searched (subfolders too) and, when one game .exe
    stands out, that file is used (``picked_from_folder``). Every failure says in plain words what to do next.

    Returns {"ok", "level" ("ok"|"warn"|"error"), "message", "resolved", "suggestions", "picked_from_folder"}.
    ``ok`` is True when ``resolved`` is a usable program file (warnings may still apply).
    """
    text = str(raw or "").strip().strip('"').strip()
    if not text:
        return {"ok": False, "level": "error", "message": "Pick the game's .exe or the folder you extracted the game into.",
                "resolved": "", "suggestions": [], "picked_from_folder": False}
    if "\x00" in text:
        return {"ok": False, "level": "error", "message": "Invalid path.", "resolved": "", "suggestions": [], "picked_from_folder": False}
    p = Path(os.path.expanduser(text))
    if not p.is_absolute():
        p = root / p
    try:
        resolved = p.resolve()
    except (OSError, RuntimeError):
        resolved = p
    out: dict[str, Any] = {"ok": False, "level": "error", "message": "", "resolved": str(resolved), "suggestions": [],
                           "picked_from_folder": False}
    if resolved.is_dir():
        return _assess_folder(resolved, root, out)
    if not resolved.exists():
        return _assess_missing(resolved, out)
    return _assess_file(resolved, out)


def _assess_folder(folder: Path, root: Path, out: dict[str, Any]) -> dict[str, Any]:
    scan = scan_game_folder(folder)
    exes = scan["exes"]
    if exes:
        best = Path(exes[0])
        known = [e for e in exes if Path(e).name.lower() in GAME_EXE_NAMES or any(t in Path(e).name.lower() for t in GAME_NAME_HINTS)]
        clear_winner = len(exes) == 1 or len(known) == 1
        if clear_winner:
            res = _assess_file(best, dict(out, resolved=str(best)))
            if res["ok"]:
                where = _short(best.parent, folder)
                spot = f" in the subfolder {where}" if where not in (".", "") else " in that folder"
                res["message"] = res["message"].replace(f"Found {best.name}", f"Found {best.name}{spot}", 1)
                res["picked_from_folder"] = True
                res["suggestions"] = [e for e in exes if e != str(best)][:8]
            return res
        out["suggestions"] = exes[:8]
        out["message"] = f"Found {len(exes)} programs in that folder. Pick the game below; it's usually the biggest one."
        return out
    if scan["archives"]:
        names = ", ".join(Path(a).name for a in scan["archives"][:2])
        out["message"] = f"No .exe here yet, but there is a zipped file ({names}). {EXTRACT_HELP}"
        return out
    if scan["has_game_data"]:
        out["message"] = f"The game files are in this folder, but its .exe is missing. {QUARANTINE_HELP} {EXTENSIONS_TIP}"
        return out
    out["message"] = ("No game .exe in this folder or its subfolders. Pick the folder you extracted the game into "
                      "(the one with lots of game files), or use Find it for me.")
    return out


def _assess_missing(path: Path, out: dict[str, Any]) -> dict[str, Any]:
    parent = path.parent
    if not parent.is_dir():
        out["message"] = "That folder doesn't exist anymore (moved, renamed or on a drive that isn't plugged in). Pick the game again."
        return out
    scan = scan_game_folder(parent, max_depth=2)
    out["suggestions"] = scan["exes"][:8]
    if out["suggestions"]:
        out["message"] = f"{path.name} isn't there. Did you mean one of these?"
    elif scan["has_game_data"] or path.suffix.lower() in GAME_EXTS:
        out["message"] = f"{path.name} is gone from that folder. {QUARANTINE_HELP}"
    else:
        out["message"] = "File not found. The folder exists, check the file name."
    return out


def _assess_file(path: Path, out: dict[str, Any]) -> dict[str, Any]:
    name, suffix = path.name, path.suffix.lower()
    if suffix == ".lnk" or suffix == ".url":
        out["message"] = ("That's a shortcut, not the game itself. Right-click the shortcut > Open file location, "
                          "then pick the real .exe there.")
        return out
    if _is_archive(name):
        inside = _zip_exes(path) if suffix == ".zip" else []
        out["message"] = (f"{name} is still zipped, so the game can't start from it. {EXTRACT_HELP}"
                          + (f" It contains {Path(inside[0]).name}." if inside else ""))
        return out
    if suffix not in GAME_EXTS:
        out["message"] = f"{name} isn't a program ({suffix or 'no extension'}). Pick the game's .exe, or the folder it's in. {EXTENSIONS_TIP}"
        return out
    try:
        size = path.stat().st_size
    except OSError:
        size = -1
    if size == 0:
        out["message"] = (f"{name} is empty (0 bytes). The extraction didn't finish, or antivirus emptied it. "
                          "Extract the game again, then check Windows Security > Virus & threat protection > Protection history.")
        return out
    out["ok"] = True
    warnings = []
    if _is_helper(name):
        warnings.append("this looks like an installer or helper, not the game")
    if 0 < size < MIN_GAME_BYTES:
        warnings.append(f"it's only {size // 1024} KB; the real game is usually much larger")
    try:
        near = scan_game_folder(path.parent, max_depth=1, time_budget_s=1.5)
        lonely = not near["has_game_data"] and len(near["exes"]) <= 1
    except OSError:
        lonely = False
    if lonely:
        warnings.append("no game files are next to it. If you copied the .exe out on its own, put it back in the folder "
                        "with the rest of the game, because the game needs those files beside it")
    if warnings:
        out["level"] = "warn"
        out["message"] = f"Found {name}, but " + "; ".join(warnings) + "."
    else:
        out["level"] = "ok"
        out["message"] = f"Found {name} ({size / (1024 * 1024):.1f} MB)."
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
            # Starts only from its own launcher (KLBF Lab.exe): PLAY opens it, ViceDeck's options don't reach it.
            "own_launcher": str(rt.get("own_launcher") or ""),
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


def _looks_like_game(name: str) -> bool:
    low = name.lower()
    return low in GAME_EXE_NAMES or (low.endswith(".exe") and any(t in low for t in GAME_NAME_HINTS) and not _is_helper(low))


def find_game_candidates(roots: list[Path], max_depth: int = 5, time_budget_s: float = 6.0, limit: int = 8) -> dict[str, Any]:
    """"Find it for me": look under ``roots`` (breadth-first, depth- and time-limited, read-only) for the game's .exe,
    for zipped downloads that look like the game, and for game folders whose .exe is missing (antivirus)."""
    deadline = time.monotonic() + time_budget_s
    found: list[str] = []
    archives: list[str] = []
    no_exe: list[str] = []
    seen: set[str] = set()
    queue: list[tuple[Path, int]] = [(Path(r), 0) for r in roots]
    while queue and time.monotonic() < deadline and len(found) < limit:
        folder, depth = queue.pop(0)
        try:
            key = str(folder.resolve()).lower()
            if key in seen or not folder.is_dir():
                continue
            seen.add(key)
            entries = list(os.scandir(folder))
        except OSError:
            continue
        has_data = has_exe = False
        for e in entries:
            try:
                if e.is_file():
                    low = e.name.lower()
                    if _looks_like_game(e.name):
                        found.append(e.path)
                        has_exe = True
                    elif low.endswith(GAME_EXTS):
                        has_exe = True
                    elif _is_archive(low) and any(t in low for t in GAME_NAME_HINTS + ("simulator",)):
                        archives.append(e.path)
                    elif low == "microsoftgame.config":
                        has_data = True
                elif e.is_dir(follow_symlinks=False) and depth < max_depth and not e.name.startswith((".", "$")) \
                        and e.name.lower() not in SKIP_SCAN_DIRS:
                    queue.append((Path(e.path), depth + 1))
            except OSError:
                continue
        if has_data and not has_exe:
            no_exe.append(str(folder))
    return {"found": found[:limit], "archives": archives[:limit], "missing_exe": no_exe[:limit]}


def find_message(res: dict[str, Any]) -> str:
    """Plain-words summary of find_game_candidates for the wizard."""
    found, archives, no_exe = res.get("found") or [], res.get("archives") or [], res.get("missing_exe") or []
    if found:
        return f"Found {len(found)} match(es)." if len(found) > 1 else f"Found {Path(found[0]).name}."
    if archives:
        return f"Found {Path(archives[0]).name} in {Path(archives[0]).parent}, but it is still zipped. {EXTRACT_HELP}"
    if no_exe:
        return f"Found the game files in {no_exe[0]}, but the .exe is missing. {QUARANTINE_HELP}"
    return ("Not found next to ViceDeck or in the usual Steam, Xbox app, Epic, Downloads, Desktop or Documents folders. "
            "Use Choose the file myself... or Pick the folder instead... to show ViceDeck where you extracted the game.")


def find_game_exes(roots: list[Path], max_depth: int = 5, time_budget_s: float = 6.0, limit: int = 8) -> list[str]:
    """Look for the game's executable under ``roots``. Kept for callers that only need the .exe paths."""
    return find_game_candidates(roots, max_depth, time_budget_s, limit)["found"]
