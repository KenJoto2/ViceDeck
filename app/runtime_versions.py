"""Installed runtime builds: keep the previous downloads, list them, roll back (stdlib only, file helpers).

Layout under ``workspace/runtimes/<id>/``:

* ``release-bin/``            the build PLAY uses (unchanged path, so pinned exe paths keep working)
* ``builds/<build-id>/``      earlier builds, kept when a new release is downloaded (last ``KEEP`` of them)
* ``.vicedeck_build.json``    inside each build folder: tag, asset, sha256, installed time

Rolling back swaps ``release-bin`` with a kept build (two renames; the current one is kept in ``builds/``).
Nothing here downloads or runs anything. Removing a kept build only deletes folders ViceDeck created.
"""
from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

KEEP = 2
META = ".vicedeck_build.json"
CURRENT = "release-bin"


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(s or "")).strip("._")[:60] or "build"


def read_meta(build_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads((Path(build_dir) / META).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_meta(build_dir: Path, tag: str, asset: str = "", sha256: str = "", source: str = "") -> None:
    meta = {"tag": str(tag or ""), "asset": str(asset or ""), "sha256": str(sha256 or ""), "source": str(source or ""),
            "installed": time.strftime("%Y-%m-%d %H:%M")}
    try:
        (Path(build_dir) / META).write_text(json.dumps(meta, indent=1), encoding="utf-8")
    except OSError:
        pass


def _size_mb(d: Path) -> float:
    total = 0
    try:
        for p in d.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
    except OSError:
        pass
    return round(total / (1024 * 1024), 1)


def keep_previous(rt_root: Path, old_dir: Path, keep: int = KEEP) -> str:
    """Move the build that was just replaced (``old_dir``) into ``builds/`` and prune to ``keep``. Returns its id."""
    rt_root, old_dir = Path(rt_root), Path(old_dir)
    if not old_dir.is_dir():
        return ""
    if keep <= 0:
        shutil.rmtree(old_dir, ignore_errors=True)
        return ""
    meta = read_meta(old_dir)
    builds = rt_root / "builds"
    builds.mkdir(parents=True, exist_ok=True)
    bid = f"{_safe(meta.get('tag') or 'previous')}-{time.strftime('%Y%m%d-%H%M%S')}"
    target = builds / bid
    if target.exists():
        target = builds / f"{bid}-{uuid.uuid4().hex[:4]}"
    old_dir.rename(target)
    prune(rt_root, keep)
    return target.name


def list_builds(rt_root: Path) -> list[dict[str, Any]]:
    rt_root = Path(rt_root)
    out: list[dict[str, Any]] = []
    cur = rt_root / CURRENT
    if cur.is_dir():
        m = read_meta(cur)
        out.append({"id": CURRENT, "tag": m.get("tag") or "", "installed": m.get("installed") or "", "size_mb": _size_mb(cur),
                    "in_use": True, "sha256": m.get("sha256") or ""})
    builds = rt_root / "builds"
    if builds.is_dir():
        kept = sorted((d for d in builds.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
        for d in kept:
            m = read_meta(d)
            out.append({"id": d.name, "tag": m.get("tag") or "", "installed": m.get("installed") or "", "size_mb": _size_mb(d),
                        "in_use": False, "sha256": m.get("sha256") or ""})
    return out


def prune(rt_root: Path, keep: int = KEEP) -> list[str]:
    builds = Path(rt_root) / "builds"
    if not builds.is_dir():
        return []
    kept = sorted((d for d in builds.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
    removed = []
    for d in kept[max(0, keep):]:
        shutil.rmtree(d, ignore_errors=True)
        removed.append(d.name)
    return removed


def _kept_dir(rt_root: Path, build_id: str) -> Path | None:
    if not build_id or build_id == CURRENT or "/" in build_id or "\\" in build_id or build_id.startswith("."):
        return None
    d = (Path(rt_root) / "builds" / build_id)
    try:
        if d.resolve().parent != (Path(rt_root) / "builds").resolve() or not d.is_dir():
            return None
    except OSError:
        return None
    return d


def rollback(rt_root: Path, build_id: str) -> dict[str, Any]:
    """Make a kept build the one PLAY uses; the current build is kept in ``builds/``."""
    rt_root = Path(rt_root)
    target = _kept_dir(rt_root, build_id)
    if target is None:
        return {"ok": False, "error": "That build is not kept here."}
    cur = rt_root / CURRENT
    tmp = rt_root / f".swap_{uuid.uuid4().hex[:8]}"
    if cur.exists():
        cur.rename(tmp)
    try:
        target.rename(cur)
    except OSError as e:
        if tmp.exists() and not cur.exists():
            tmp.rename(cur)
        return {"ok": False, "error": f"Could not switch builds: {e}"}
    kept_id = keep_previous(rt_root, tmp, keep=KEEP + 1) if tmp.exists() else ""
    prune(rt_root, KEEP + 1)
    meta = read_meta(cur)
    return {"ok": True, "tag": meta.get("tag") or "", "kept": kept_id}


def remove(rt_root: Path, build_id: str) -> dict[str, Any]:
    target = _kept_dir(Path(rt_root), build_id)
    if target is None:
        return {"ok": False, "error": "Only kept (not in use) builds can be removed."}
    shutil.rmtree(target, ignore_errors=True)
    return {"ok": not target.exists(), "removed": build_id}
