"""Classify a local repo / folder / zip so ViceDeck can use it like a tracked repo (stdlib only).

``inspect_local_source(path)`` looks at files only (never runs anything from the folder) and returns:

* ``kind``: ``runtime`` (a compat-layer runtime: source checkout or prebuilt binaries), ``mod``
  (overlay files / ASI plugins / ini packs), ``preset`` (a JSON env preset), ``tool`` (a loader DLL
  or helper with no game runtime), or ``unknown``;
* ``family``: ``victory`` / ``leonida`` / ``independent`` / ``tool`` / ``""`` with the evidence used;
* runtime details: build system + build command, exe candidates already on disk, launch template,
  env prefix, whether the CLI takes display flags, git remote / branch / head;
* ``confidence`` (0-100), ``evidence`` (human-readable reasons) and ``warnings``.

The family rules mirror what was verified from the real repos (see app/repo_intel.json and
docs/REPO_FAMILIES.md), so a local fork of VIctory is recognised from its crate layout even when it
was renamed. Anything read from the folder is treated as untrusted text.
"""
from __future__ import annotations

import configparser
import json
import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any

MAX_SCAN_FILES = 20000
MAX_READ = 256 * 1024
REJECT_EXE_TOKENS = ("setup", "install", "unins", "redist", "vc_", "dotnet", "directx", "build-script", "rustc", "cargo", "cmake", "crashpad", "test")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".idea", ".vscode", "deps", "incremental", ".fingerprint"}
MOD_EXTS = {".asi", ".rpf", ".ini", ".xml", ".meta", ".ytd", ".ydr", ".yft", ".ymap", ".ytyp", ".dds", ".lua", ".dat"}
LOADER_DLLS = {"dinput8.dll", "version.dll", "winmm.dll", "dsound.dll", "d3d11.dll", "dxgi.dll", "xinput1_3.dll", "xinput1_4.dll"}

# Family signatures (evidence-weighted). Each entry: (family, points, test-name, predicate on context).
FAMILY_TEMPLATES: dict[str, dict[str, Any]] = {
    "victory": {"launch_template": ["{runtime_exe}", "run", "--console", "{console_profile}", "--execute", "{game_exe}"],
                "env_prefix": "VICTORY_", "display_flags": False, "exe_names": ["victory.exe", "victory-play.exe", "victory_sm.exe"]},
    "leonida": {"launch_template": ["{runtime_exe}", "{game_exe}"], "env_prefix": "LEONIDA_", "display_flags": False,
                "exe_names": ["leonida.exe", "gta6rt.exe"]},
    "kelvaroq": {"launch_template": ["{runtime_exe}", "play", "--console", "{console_profile}", "{game_exe}"],
                 "env_prefix": "VICTORY_", "display_flags": False, "exe_names": ["kelvaroq.exe", "Kelvaroq.exe"]},
    "xcl": {"launch_template": ["{runtime_exe}", "run", "{game_exe}"], "env_prefix": "XCL_", "display_flags": False, "exe_names": ["xcl.exe"]},
    "generic": {"launch_template": ["{runtime_exe}", "{game_exe}"], "env_prefix": "VD_", "display_flags": True, "exe_names": []},
}
FLAVOR_FAMILY = {"victory": "victory", "leonida": "leonida", "kelvaroq": "independent", "xcl": "independent", "generic": "independent"}


def _read(p: Path, limit: int = MAX_READ) -> str:
    try:
        with p.open("rb") as f:
            return f.read(limit).decode("utf-8", errors="replace")
    except Exception:
        return ""


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
    return s[:48] or "local"


def detect_license(root: Path) -> str:
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING", "LICENSE-MIT", "LICENSE-APACHE"):
        p = root / name
        if p.is_file():
            t = _read(p, 8192)
            if "GNU GENERAL PUBLIC LICENSE" in t.upper():
                if "Version 3" in t:
                    return "GPL-3.0-or-later" if "any later version" in _read(p, 60000) or "or later" in t.lower() else "GPL-3.0-only"
                if "Version 2" in t:
                    return "GPL-2.0-or-later" if "any later version" in _read(p, 60000) else "GPL-2.0-only"
            if "MIT License" in t or "Permission is hereby granted, free of charge" in t:
                return "MIT"
            if "Apache License" in t:
                return "Apache-2.0"
            if "Mozilla Public License" in t:
                return "MPL-2.0"
            return "NOASSERTION"
    cargo = root / "Cargo.toml"
    if cargo.is_file():
        m = re.search(r'^\s*license\s*=\s*"([^"]+)"', _read(cargo), re.M)
        if m:
            return m.group(1).strip()
    return ""


def _git_info(root: Path) -> dict[str, str]:
    info = {"remote": "", "slug": "", "branch": "", "head": ""}
    if not (root / ".git").exists():
        return info
    head_file = root / ".git" / "HEAD"
    if head_file.is_file():
        h = _read(head_file, 400).strip()
        if h.startswith("ref: refs/heads/"):
            info["branch"] = h.split("refs/heads/", 1)[1]
    cfg = root / ".git" / "config"
    if cfg.is_file():
        cp = configparser.ConfigParser(strict=False)
        try:
            cp.read_string(_read(cfg, 65536))
            for sec in ('remote "origin"', 'remote "upstream"'):
                if cp.has_section(sec) and cp.get(sec, "url", fallback=""):
                    info["remote"] = cp.get(sec, "url")
                    break
        except Exception:
            pass
    m = re.search(r"github\.com[:/]+([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$", info["remote"] or "")
    if m:
        info["slug"] = f"{m.group(1)}/{m.group(2)}"
    try:
        r = subprocess.run(["git", "-C", str(root), "rev-parse", "--short=10", "HEAD"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            info["head"] = r.stdout.strip()
    except Exception:
        pass
    return info


def _walk(root: Path) -> list[Path]:
    out: list[Path] = []
    stack = [root]
    while stack and len(out) < MAX_SCAN_FILES:
        d = stack.pop()
        try:
            entries = list(d.iterdir())
        except Exception:
            continue
        for e in entries:
            try:
                if e.is_symlink():
                    continue
                if e.is_dir():
                    # Cargo target/<profile>/build holds thousands of build-script outputs: skip it.
                    if e.name in SKIP_DIRS or (e.name == "build" and d.parent.name == "target"):
                        continue
                    stack.append(e)
                elif e.is_file():
                    out.append(e)
            except Exception:
                continue
    return out


def _acceptable_exe(p: Path) -> bool:
    low = p.name.lower()
    return low.endswith(".exe") and not any(t in low for t in REJECT_EXE_TOKENS)


def rank_exes(root: Path, files: list[Path], preferred: list[str]) -> list[str]:
    pref = [n.lower() for n in preferred]
    exes = [p for p in files if _acceptable_exe(p)]

    def key(p: Path) -> tuple:
        rel = p.relative_to(root).as_posix().lower()
        return (
            0 if p.name.lower() in pref else 1,
            pref.index(p.name.lower()) if p.name.lower() in pref else 99,
            0 if "/release/" in f"/{rel}" or rel.startswith("release") else 1,
            0 if "/deps/" not in f"/{rel}" else 1,
            rel.count("/"),
            -p.stat().st_size if p.exists() else 0,
        )

    exes.sort(key=key)
    return [p.relative_to(root).as_posix() for p in exes[:12]]


def _cargo_bins(root: Path) -> tuple[list[str], list[str]]:
    """(package/bin names, workspace member dirs) from Cargo manifests (regex, no toml dep on 3.10)."""
    names: list[str] = []
    members: list[str] = []
    for cargo in [root / "Cargo.toml", *sorted(root.glob("*/Cargo.toml")), *sorted(root.glob("*/*/Cargo.toml"))][:60]:
        t = _read(cargo)
        for m in re.finditer(r'^\s*name\s*=\s*"([A-Za-z0-9_-]+)"', t, re.M):
            names.append(m.group(1))
        mm = re.search(r"members\s*=\s*\[([^\]]*)\]", t, re.S)
        if mm:
            members += re.findall(r'"([^"]+)"', mm.group(1))
    return list(dict.fromkeys(names)), members


def classify_family(root: Path, files: list[Path], cargo_names: list[str], readme: str, git: dict[str, str]) -> tuple[str, list[str], int]:
    rels = {p.relative_to(root).as_posix().lower() for p in files[:MAX_SCAN_FILES]}
    names_low = {n.lower() for n in cargo_names}
    scores: dict[str, int] = {}
    ev: dict[str, list[str]] = {}

    def add(flavor: str, pts: int, why: str) -> None:
        scores[flavor] = scores.get(flavor, 0) + pts
        ev.setdefault(flavor, []).append(why)

    if "apps/victory/cargo.toml" in rels or "apps/victory/src/main.rs" in rels:
        add("victory", 60, "has apps/victory (VIctory crate layout)")
    if "victory" in names_low:
        add("victory", 30, "Cargo package named 'victory'")
    if any(r.endswith("victory.exe") for r in rels):
        add("victory", 25, "ships victory.exe")
    if re.search(r"\bvictory\b", readme, re.I):
        add("victory", 8, "README mentions VIctory")
    if "make_game.py" in rels or any(r.endswith("gta6rt.exe") for r in rels):
        add("leonida", 60, "has make_game.py / gta6rt (Leonida/Mandy layout)")
    if "d3d12/cargo.toml" in rels or "leonida" in names_low or any(r.endswith("leonida.exe") for r in rels):
        add("leonida", 35, "leonida crate / d3d12 runtime")
    if re.search(r"\b(leonida|mandy)\b", readme, re.I):
        add("leonida", 8, "README mentions Leonida/Mandy")
    if "kelvaroq" in names_low or any(r.endswith("kelvaroq.exe") for r in rels):
        add("kelvaroq", 60, "kelvaroq crate/binary")
    if "crates/xcl/cargo.toml" in rels or "xcl" in names_low or any(r.endswith("/xcl.exe") or r == "xcl.exe" for r in rels):
        add("xcl", 60, "xcl crate/binary")
    slug = (git.get("slug") or "").lower()
    if slug:
        for flavor, token in (("victory", "victory"), ("leonida", "leonida"), ("leonida", "mandy"), ("kelvaroq", "kelvaroq"), ("xcl", "/xcl")):
            if token in slug:
                add(flavor, 15, f"git remote {git['slug']}")
    if not scores:
        return "generic", [], 0
    best = max(scores, key=lambda k: scores[k])
    return best, ev[best], min(100, scores[best])


def classify_mod(root: Path, files: list[Path]) -> tuple[int, list[str], str]:
    """(score, evidence, sub-kind) for overlay/mod content."""
    score = 0
    ev: list[str] = []
    exts: dict[str, int] = {}
    for p in files:
        exts[p.suffix.lower()] = exts.get(p.suffix.lower(), 0) + 1
    names = {p.name.lower() for p in files}
    if exts.get(".asi"):
        score += 50
        ev.append(f"{exts['.asi']} .asi plugin(s)")
    if exts.get(".rpf"):
        score += 40
        ev.append(f"{exts['.rpf']} .rpf archive(s)")
    loaders = names & LOADER_DLLS
    if loaders:
        score += 25
        ev.append("loader DLL: " + ", ".join(sorted(loaders)))
    if "mod.json" in names or "vicedeck_mod.json" in names or "fxmanifest.lua" in names:
        score += 40
        ev.append("mod manifest file")
    content = sum(n for e, n in exts.items() if e in MOD_EXTS)
    if content and not exts.get(".rs") and not exts.get(".cpp"):
        score += min(30, content * 3)
        ev.append(f"{content} overlay/config file(s)")
    sub = "loader" if loaders and not exts.get(".asi") and not exts.get(".rpf") else "overlay"
    return score, ev, sub


def classify_preset(path: Path) -> tuple[bool, dict[str, Any]]:
    if path.suffix.lower() != ".json" or not path.is_file():
        return False, {}
    try:
        data = json.loads(_read(path, 512 * 1024))
    except Exception:
        return False, {}
    if not isinstance(data, dict):
        return False, {}
    env = data.get("env") if isinstance(data.get("env"), dict) else data.get("env_overrides") if isinstance(data.get("env_overrides"), dict) else None
    if env is None and all(isinstance(k, str) and k.startswith("VD_") for k in data.keys()) and data:
        env = data
    if not isinstance(env, dict) or not env:
        return False, {}
    clean = {str(k)[:64]: str(v)[:256] for k, v in env.items() if re.fullmatch(r"[A-Z][A-Z0-9_]{1,63}", str(k))}
    return bool(clean), {"name": str(data.get("name") or path.stem)[:80], "env": clean, "description": str(data.get("description") or "")[:300]}


def inspect_local_source(path: str | Path) -> dict[str, Any]:
    raw = str(path or "").strip().strip('"')
    if not raw:
        return {"ok": False, "error": "Enter a folder, repo checkout, .zip or preset .json path."}
    p = Path(raw).expanduser()
    if not p.exists():
        return {"ok": False, "error": f"Path not found: {p}"}
    p = p.resolve()
    res: dict[str, Any] = {"ok": True, "path": str(p), "name": p.stem if p.is_file() else p.name, "kind": "unknown", "family": "",
                           "flavor": "", "confidence": 0, "evidence": [], "warnings": [], "is_zip": False, "is_git": False}

    if p.is_file():
        low = p.name.lower()
        if low.endswith(".json"):
            ok, preset = classify_preset(p)
            if ok:
                res.update(kind="preset", confidence=90, preset=preset, evidence=[f"{len(preset['env'])} env setting(s)"])
                return res
            return {"ok": False, "error": "This .json is not a ViceDeck preset (needs an \"env\" object of VD_* settings)."}
        if low.endswith(".zip"):
            res["is_zip"] = True
            try:
                with zipfile.ZipFile(p) as zf:
                    names = [n for n in zf.namelist() if not n.endswith("/")][:MAX_SCAN_FILES]
            except zipfile.BadZipFile:
                return {"ok": False, "error": "This file is not a valid .zip."}
            lows = [n.lower() for n in names]
            exes = [n for n in names if n.lower().endswith(".exe") and not any(t in Path(n).name.lower() for t in REJECT_EXE_TOKENS)]
            if any(n.endswith(".asi") or n.endswith(".rpf") for n in lows) or (not exes and any(Path(n).suffix in MOD_EXTS for n in lows)):
                res.update(kind="mod", confidence=70, evidence=["archive holds mod/overlay files"], files=len(names))
            elif exes or any(n.endswith("cargo.toml") for n in lows):
                res.update(kind="runtime", confidence=60, evidence=["archive holds a runtime exe or Rust source"], files=len(names),
                           zip_exes=exes[:8])
            else:
                res.update(kind="unknown", confidence=10, files=len(names))
            res["warnings"].append("ZIPs are unpacked into workspace/local/ when added.")
            return res
        if low.endswith(".exe"):
            res.update(kind="runtime", confidence=50, flavor="generic", family="independent", exe_candidates=[p.name],
                       evidence=["a single executable"], root=str(p.parent))
            res.update(_runtime_fields("generic", p.parent, [p.name], {}, []))
            res["warnings"].append("Only the exe was given; ViceDeck cannot rebuild it.")
            return res
        if low.endswith((".asi", ".dll", ".rpf", ".ini")):
            res.update(kind="mod", confidence=60, evidence=[f"single {p.suffix} file"])
            return res
        return {"ok": False, "error": f"Unsupported file type: {p.suffix or p.name}"}

    files = _walk(p)
    res["files"] = len(files)
    git = _git_info(p)
    res["is_git"] = bool(git["remote"] or (p / ".git").exists())
    res["git"] = git
    readme = next((_read(p / n, 65536) for n in ("README.md", "readme.md", "README.txt", "README") if (p / n).is_file()), "")
    res["license"] = detect_license(p)
    cargo_names, members = _cargo_bins(p)
    has_cargo = (p / "Cargo.toml").is_file()
    has_cmake = (p / "CMakeLists.txt").is_file()
    has_make_game = (p / "make_game.py").is_file()
    flavor, fam_ev, fam_score = classify_family(p, files, cargo_names, readme, git)
    mod_score, mod_ev, mod_sub = classify_mod(p, files)
    exes = rank_exes(p, files, FAMILY_TEMPLATES[flavor]["exe_names"])
    runtime_score = fam_score + (30 if has_cargo or has_cmake or has_make_game else 0) + (20 if exes else 0)

    # Single preset json inside a folder?
    jsons = [f for f in files if f.suffix.lower() == ".json"]
    if len(files) <= 3 and jsons:
        ok, preset = classify_preset(jsons[0])
        if ok:
            res.update(kind="preset", confidence=80, preset=preset, evidence=[f"preset file {jsons[0].name}"])
            return res

    if runtime_score >= max(30, mod_score):
        res["kind"] = "runtime"
        res["flavor"] = flavor
        res["family"] = FLAVOR_FAMILY[flavor]
        res["confidence"] = min(100, runtime_score)
        res["evidence"] = fam_ev + (["Cargo workspace" if members else "Cargo project"] if has_cargo else []) + (["CMake project"] if has_cmake else []) + ([f"{len(exes)} runtime exe(s) already built"] if exes else [])
        res.update(_runtime_fields(flavor, p, exes, git, cargo_names, has_cargo=has_cargo, has_cmake=has_cmake, has_make_game=has_make_game))
        if not exes:
            res["warnings"].append("No runtime exe found yet: build it (Build button) before playing.")
        if flavor == "generic":
            res["warnings"].append("Unknown runtime family: launch template is a guess ({runtime_exe} {game_exe}); edit it in Settings if needed.")
        if res["license"] and ("GPL-2.0-only" in res["license"]):
            res["warnings"].append("GPL-2.0-only: kept standalone, never combined with GPL-3.0 runtimes.")
    elif mod_score >= 25:
        res.update(kind="tool" if mod_sub == "loader" else "mod", family="tool" if mod_sub == "loader" else "", confidence=min(100, mod_score), evidence=mod_ev)
    elif exes:
        res.update(kind="runtime", flavor="generic", family="independent", confidence=35, evidence=[f"{len(exes)} exe(s), no known family"])
        res.update(_runtime_fields("generic", p, exes, git, cargo_names))
        res["warnings"].append("Unknown runtime family: check the launch template after adding.")
    else:
        res["warnings"].append("Nothing recognisable: no runtime source/exe and no mod files.")
    return res


def _runtime_fields(flavor: str, root: Path, exes: list[str], git: dict[str, str], cargo_names: list[str],
                    has_cargo: bool = False, has_cmake: bool = False, has_make_game: bool = False) -> dict[str, Any]:
    tpl = FAMILY_TEMPLATES[flavor]
    out: dict[str, Any] = {
        "launch_template": list(tpl["launch_template"]),
        "env_prefix": tpl["env_prefix"],
        "display_flags": tpl["display_flags"],
        "exe_candidates": exes[:6] or [f"target/release/{n}" for n in tpl["exe_names"][:2]],
        "build_system": "cargo" if has_cargo else "cmake" if has_cmake else "make_game" if has_make_game else "",
    }
    if has_cargo:
        out["build_cmd"] = ["cargo", "build", "--release"]
    elif has_cmake:
        out["build_cmd"] = ["cmake", "--build", "build", "--config", "Release"]
        out["build_note"] = "First run: cmake -S . -B build (ViceDeck runs --build only)."
    elif has_make_game:
        out["build_note"] = "Leonida/Mandy builds from your game copy with Build.bat / make_game.py (run it once, outside ViceDeck)."
    if git.get("slug"):
        out["upstream"] = git["slug"]
    return out


def runtime_entry(info: dict[str, Any], name: str = "", existing_ids: set[str] | None = None) -> dict[str, Any]:
    """Build a config ``runtimes`` entry from an inspection result."""
    taken = existing_ids or set()
    base = "local_" + _slug(name or info.get("name") or "runtime")
    rid, i = base, 2
    while rid in taken:
        rid, i = f"{base}_{i}", i + 1
    root = info.get("root") or info.get("path")
    rt: dict[str, Any] = {
        "id": rid,
        "name": (name or f"{info.get('name')} (local)")[:80],
        "vendor": "cross",
        "family": info.get("family") or "independent",
        "repo_path": str(root),
        "branch": (info.get("git") or {}).get("branch") or "",
        "upstream": info.get("upstream") or "",
        "license": info.get("license") or "",
        "standalone_only": "GPL-2.0-only" in str(info.get("license") or ""),
        "exe_path": "",
        "exe_candidates": info.get("exe_candidates") or [],
        "cache_dir": f"./workspace/cache/{rid}",
        "launch_template": info.get("launch_template") or ["{runtime_exe}", "{game_exe}"],
        "env_prefix": info.get("env_prefix") or "VD_",
        "display_flags": bool(info.get("display_flags", True)),
        "prebuilt": False,
        "local": True,
        "local_flavor": info.get("flavor") or "",
        "notes": "Added from a local folder. " + "; ".join(info.get("evidence") or [])[:300],
    }
    if info.get("build_cmd"):
        rt["build_cmd"] = info["build_cmd"]
    if info.get("build_note"):
        rt["build_note"] = info["build_note"]
    return rt


QUICK_MARKERS = ("Cargo.toml", "make_game.py", "CMakeLists.txt", "victory.exe", "leonida.exe", "gta6rt.exe", "kelvaroq.exe", "xcl.exe")
DISCOVER_NAME_HINTS = ("victory", "leonida", "mandy", "kelvaroq", "xcl", "xbox", "miami", "vice", "klbf", "scarlett", "xen", "gta")


def default_discover_roots(home: Path | None = None, extra: list[str] | None = None) -> list[Path]:
    """Folders where people usually keep repo checkouts (only those that exist)."""
    h = home or Path.home()
    names = ["Downloads", "Desktop", "Documents", "source/repos", "Documents/GitHub", "GitHub", "git", "repos", "src", "dev", "Projects"]
    roots = [h / n for n in names] + [Path(e).expanduser() for e in (extra or []) if str(e).strip()]
    out: list[Path] = []
    for r in roots:
        try:
            if r.is_dir() and r.resolve() not in out:
                out.append(r.resolve())
        except Exception:
            continue
    return out


def _quick_candidate(d: Path) -> bool:
    try:
        if any((d / m).exists() for m in QUICK_MARKERS):
            return True
        if (d / ".git").exists() and any(t in d.name.lower() for t in DISCOVER_NAME_HINTS):
            return True
        for sub in ("target/release", "release-bin", "bin"):
            s = d / sub
            if s.is_dir() and any(s.glob("victory*.exe")):
                return True
    except Exception:
        return False
    return False


def discover_local_sources(roots: list[Path], skip: set[str] | None = None, max_depth: int = 3,
                           max_dirs: int = 4000, max_hits: int = 24) -> list[dict[str, Any]]:
    """Find runtime checkouts / builds under ``roots`` (cheap marker check, then full inspection of hits).

    Never descends into a hit (a repo's own sub-crates are not separate sources) or into SKIP_DIRS.
    """
    skip_l = {str(s).lower() for s in (skip or set())}
    hits: list[Path] = []
    seen = 0
    queue: list[tuple[Path, int]] = [(r, 0) for r in roots]
    while queue and seen < max_dirs and len(hits) < max_hits:
        d, depth = queue.pop(0)
        seen += 1
        if depth > 0 and _quick_candidate(d):
            hits.append(d)
            continue
        if depth >= max_depth:
            continue
        try:
            kids = sorted((k for k in d.iterdir() if k.is_dir() and not k.is_symlink()), key=lambda k: k.name.lower())
        except Exception:
            continue
        for k in kids:
            if k.name in SKIP_DIRS or k.name.startswith(".") or k.name.lower() in ("appdata", "windows", "program files", "$recycle.bin"):
                continue
            queue.append((k, depth + 1))
    out: list[dict[str, Any]] = []
    for h in hits:
        info = inspect_local_source(h)
        if not info.get("ok") or info.get("kind") != "runtime" or info.get("flavor") == "generic" and info.get("confidence", 0) < 50:
            continue
        out.append({"path": info["path"], "name": info.get("name"), "kind": info["kind"], "family": info.get("family"),
                    "flavor": info.get("flavor"), "confidence": info.get("confidence"), "evidence": info.get("evidence", [])[:4],
                    "exe_found": bool([e for e in info.get("exe_candidates") or [] if (h / e).is_file()]),
                    "upstream": info.get("upstream", ""), "license": info.get("license", ""),
                    "already_added": str(info["path"]).lower() in skip_l})
    out.sort(key=lambda r: (r["already_added"], -int(r.get("confidence") or 0)))
    return out
