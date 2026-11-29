#!/usr/bin/env python3
"""Build the lightweight ViceDeck release ZIP (stdlib only).

Produces ``dist/ViceDeck-<launcher_version>.zip`` with a single top folder
``ViceDeck/`` holding only what an end user needs to run the launcher, plus a
``release-manifest.json`` (version + sha256 per file) inside the archive and a
``dist/ViceDeck-<ver>.zip.sha256`` checksum file next to it.

Usage:
    python tools/build_release.py [--out DIR] [--include-screenshots]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parent.parent
TOP_FOLDER = "ViceDeck"
MANIFEST_NAME = "release-manifest.json"

# Explicit allow-list: (glob relative to repo root, recursive?)
INCLUDE_FILES = [
    "Launch-ViceDeck.bat",
    "README.md",
    "GUIDE.md",
    "LICENSE",
    "index.html",
    "app/launch.sh",
    "app/config.example.json",
    "app/news_sources.json",
    "app/milestones.json",
    "app/requirements.txt",
    "app/DESIGN.md",
    "app/repo_intel.json",
    "app/runtime_caps.json",
    "app/legacy_defaults.json",
    "app/runtime_adapters.json",
    "megafork/vicedeck-living.json",
    "docs/REPO_FAMILIES.md",
    "docs/vicedeck-logo.png",
    "docs/hero/vicedeck-hero.png",
    "community/repos.json",
    "community/candidates.json",
    "CONTRIBUTING.md",
    "FORKING.md",
    "AGENTS.md",
    "CLAUDE.md",
    "docs/AGENT_GUIDE.md",
    "docs/AGENT_PROMPTS.md",
    "docs/CLAUDE_CONSOLE.md",
    "SECURITY.md",
    "CHANGELOG.md",
]
INCLUDE_GLOBS = [
    "app/*.py",
    "ui/**/*",
]
SCREENSHOT_GLOB = "docs/screenshots/*"

# Never ship these even if an include pattern matches (user state, secrets, caches).
EXCLUDED_NAMES = {
    "config.json",
    ".vicedeck.local.json",
    ".vicedeck.session",
    ".vicedeck.pairings.json",
    "chat_store.json",
    "approvals.json",
    "update_state.json",
    ".update_pending.json",
    ".update_status.json",
    ".update_manifest.json",
    ".update_git_rollback.json",
    "pages-meta.json",
    ".DS_Store",
    "Thumbs.db",
}
EXCLUDED_DIR_PARTS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "workspace",
    "logs",
    "dist",
    ".update_backup",
    ".edge-profile",
    "node_modules",
    "downloads",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".tmp", ".log", ".exe", ".dll", ".zip"}
EXECUTABLE_FILES = {"app/launch.sh"}
CRLF_FILES = {"Launch-ViceDeck.bat"}
# Fixed timestamp keeps archives reproducible for identical inputs.
ZIP_DATE_TIME = (2020, 1, 1, 0, 0, 0)


def read_version(root: Path = REPO_ROOT) -> str:
    cfg = json.loads((root / "app" / "config.example.json").read_text(encoding="utf-8-sig"))
    version = str(cfg.get("launcher_version") or "").strip()
    if not version:
        raise SystemExit("app/config.example.json has no launcher_version")
    return version


def is_excluded(rel: str) -> bool:
    parts = PurePosixPath(rel).parts
    if not parts:
        return True
    name = parts[-1]
    if name in EXCLUDED_NAMES or Path(name).suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    if any(p in EXCLUDED_DIR_PARTS or p.startswith(".update_staging") for p in parts[:-1]):
        return True
    if name.startswith(".env") or name.endswith((".pem", ".key")):
        return True
    return False


def collect_files(root: Path = REPO_ROOT, include_screenshots: bool = False) -> list[str]:
    found: set[str] = set()
    for rel in INCLUDE_FILES:
        if not (root / rel).is_file():
            raise SystemExit(f"Required release file missing: {rel}")
        found.add(rel)
    globs = list(INCLUDE_GLOBS) + ([SCREENSHOT_GLOB] if include_screenshots else [])
    for pattern in globs:
        for path in root.glob(pattern):
            if path.is_file() and not path.is_symlink():
                found.add(path.relative_to(root).as_posix())
    for core in ("app/server.py", "ui/index.html", "ui/app.js"):
        if core not in found:
            raise SystemExit(f"Core file missing from release set: {core}")
    return sorted(rel for rel in found if not is_excluded(rel))


def file_bytes(root: Path, rel: str) -> bytes:
    data = (root / rel).read_bytes()
    if rel in CRLF_FILES:
        # Normalize to CRLF regardless of how the checkout stored line endings.
        data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return data


def _zip_info(arcname: str, executable: bool = False) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(arcname, date_time=ZIP_DATE_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3  # Unix, so external_attr permission bits are honored
    mode = 0o755 if executable else 0o644
    info.external_attr = (0o100000 | mode) << 16
    return info


def read_commit(root: Path = REPO_ROOT) -> str:
    """Commit the release is built from (CI's GITHUB_SHA, else git HEAD), or ""."""
    sha = os.environ.get("GITHUB_SHA", "").strip()
    if not sha and (root / ".git").exists():
        try:
            sha = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                                 text=True, timeout=10).stdout.strip()
        except Exception:
            sha = ""
    return sha.lower() if re.fullmatch(r"[0-9a-fA-F]{40}", sha) else ""


def build(out_dir: Path, include_screenshots: bool = False, root: Path = REPO_ROOT) -> Path:
    version = read_version(root)
    files = collect_files(root, include_screenshots)
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"ViceDeck-{version}.zip"

    manifest_files = []
    payloads: list[tuple[str, bytes]] = []
    for rel in files:
        data = file_bytes(root, rel)
        payloads.append((rel, data))
        manifest_files.append({"path": rel, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    manifest = {
        "name": "ViceDeck",
        "version": version,
        "commit": read_commit(root),
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "top_folder": TOP_FOLDER,
        "file_count": len(manifest_files),
        "files": manifest_files,
    }

    tmp_path = zip_path.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel, data in payloads:
            zf.writestr(_zip_info(f"{TOP_FOLDER}/{rel}", rel in EXECUTABLE_FILES), data)
        zf.writestr(_zip_info(f"{TOP_FOLDER}/{MANIFEST_NAME}"), json.dumps(manifest, indent=2) + "\n")
    tmp_path.replace(zip_path)

    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    (out_dir / f"{zip_path.name}.sha256").write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
    return zip_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the ViceDeck release ZIP.")
    parser.add_argument("--out", default=str(REPO_ROOT / "dist"), help="output directory (default: ./dist)")
    parser.add_argument("--include-screenshots", action="store_true", help="also bundle docs/screenshots/")
    args = parser.parse_args(argv)
    zip_path = build(Path(args.out).resolve(), include_screenshots=args.include_screenshots)
    size_kb = zip_path.stat().st_size / 1024
    print(f"Built {zip_path} ({size_kb:.0f} KB)")
    print(f"Checksum {zip_path}.sha256")
    return 0


if __name__ == "__main__":
    sys.exit(main())
