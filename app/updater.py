"""Self-update, ETag-cached GitHub client, atomic ZIP staging, and rollback utilities.

Pure Python 3.10+ standard-library module with zero imports from ``server.py``.
"""

from __future__ import annotations

import ctypes
import hashlib
import hmac
import io
import json
import os
import py_compile
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

_STAGING_DIRNAME = ".update_staging"
_BACKUP_ROOT_DIRNAME = ".update_backup"
_PENDING_FILENAME = ".update_pending.json"
_RELEASE_MANIFEST_FILENAME = ".update_manifest.json"
_GIT_ROLLBACK_FILENAME = ".update_git_rollback.json"
_STATUS_FILENAME = ".update_status.json"
# Only files under these top-level folders are ever deleted by a ZIP update
# (when they were part of the previous release but are gone from the new one).
_PRUNABLE_TOP_DIRS = ("app", "ui")
_MAX_BACKUPS = 2

_RATE_LIMIT_LOCK = threading.Lock()
_RATE_LIMIT: dict[str, Any] = {
    "limit": None,
    "remaining": None,
    "reset": None,
    "last_updated": 0.0,
    "last_status": None,
}
_CACHE_LOCK = threading.Lock()

_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    """Write bytes to *target* atomically via a same-directory temp file + ``os.replace``."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _atomic_write_json(target: Path, payload: Any) -> None:
    """Serialize *payload* to JSON and write it atomically to *target*."""
    raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    _atomic_write_bytes(target, raw)


def _update_rate_limit_from_headers(headers: Any, status: int) -> None:
    """Update module rate-limit snapshot from HTTP response/error headers."""
    if headers is None:
        with _RATE_LIMIT_LOCK:
            _RATE_LIMIT["last_updated"] = time.time()
            _RATE_LIMIT["last_status"] = status
        return

    def _parse_int(name: str) -> int | None:
        val = headers.get(name)
        if val is None:
            return None
        try:
            return int(str(val).strip())
        except (TypeError, ValueError):
            return None

    limit = _parse_int("X-RateLimit-Limit")
    remaining = _parse_int("X-RateLimit-Remaining")
    reset = _parse_int("X-RateLimit-Reset")

    with _RATE_LIMIT_LOCK:
        if limit is not None:
            _RATE_LIMIT["limit"] = limit
        if remaining is not None:
            _RATE_LIMIT["remaining"] = remaining
        if reset is not None:
            _RATE_LIMIT["reset"] = reset
        _RATE_LIMIT["last_updated"] = time.time()
        _RATE_LIMIT["last_status"] = status


def get_rate_limit_status() -> dict[str, Any]:
    """Return a thread-safe snapshot of tracked GitHub rate-limit headers plus ``reset_in_s``."""
    with _RATE_LIMIT_LOCK:
        snap = dict(_RATE_LIMIT)
    reset = snap.get("reset")
    if isinstance(reset, (int, float)) and reset > 0:
        snap["reset_in_s"] = max(0, int(reset - time.time()))
    else:
        snap["reset_in_s"] = 0
    return snap


def _load_etag_cache(cache_path: Path) -> dict[str, Any]:
    """Load the on-disk ETag cache dictionary safely."""
    if not cache_path.exists():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def github_get_json(
    url: str,
    headers: dict[str, str],
    cache_path: Path,
    timeout: int = 8,
) -> tuple[Any, dict[str, Any]]:
    """Fetch JSON from GitHub with persistent ETag caching and rate-limit tracking.

    Attaches ``If-None-Match`` when a cached ETag exists. Returns cached data on
    ``304 Not Modified`` (consuming zero quota) and falls back to stale cached
    data on ``403``/``429`` rate-limit responses when available.
    """
    cache_file = Path(cache_path)
    req_headers = dict(headers or {})

    with _CACHE_LOCK:
        cache_data = _load_etag_cache(cache_file)
        cached_entry = cache_data.get(url)
        if not isinstance(cached_entry, dict):
            cached_entry = None

    if cached_entry and cached_entry.get("etag"):
        req_headers["If-None-Match"] = str(cached_entry["etag"])

    req = urllib.request.Request(url, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200) or 200
            _update_rate_limit_from_headers(resp.headers, status)
            body = json.loads(resp.read().decode("utf-8"))
            etag = resp.headers.get("ETag") if resp.headers else None
            if etag:
                with _CACHE_LOCK:
                    fresh_cache = _load_etag_cache(cache_file)
                    fresh_cache[url] = {
                        "etag": str(etag),
                        "body": body,
                        "fetched_at": time.time(),
                    }
                    _atomic_write_json(cache_file, fresh_cache)
            return body, {
                "status": status,
                "from_cache": False,
                "rate_limited": False,
                "rate_limit": get_rate_limit_status(),
            }
    except urllib.error.HTTPError as exc:
        _update_rate_limit_from_headers(exc.headers, exc.code)
        if exc.code == 304 and cached_entry is not None and "body" in cached_entry:
            return cached_entry["body"], {
                "status": 304,
                "from_cache": True,
                "rate_limited": False,
                "rate_limit": get_rate_limit_status(),
            }
        if exc.code in (403, 429) and cached_entry is not None and "body" in cached_entry:
            return cached_entry["body"], {
                "status": exc.code,
                "from_cache": True,
                "stale": True,
                "rate_limited": True,
                "rate_limit": get_rate_limit_status(),
            }
        raise


def _normalize_protected(protected_paths: set[str]) -> set[str]:
    """Normalize protected path strings to clean POSIX relative forms."""
    out: set[str] = set()
    for item in protected_paths or set():
        norm = str(item).strip().replace("\\", "/").strip("/")
        if norm:
            out.add(norm)
    return out


def _is_protected_rel(rel_posix: str, protected: set[str]) -> bool:
    """Return True if *rel_posix* matches a protected path or updater internal state."""
    parts = PurePosixPath(rel_posix).parts
    if not parts:
        return True
    if parts[0] in {".git", _STAGING_DIRNAME, _BACKUP_ROOT_DIRNAME, _PENDING_FILENAME, _RELEASE_MANIFEST_FILENAME, _GIT_ROLLBACK_FILENAME, _STATUS_FILENAME}:
        return True
    if parts[0] in protected or rel_posix in protected:
        return True
    return any(rel_posix == p or rel_posix.startswith(p + "/") for p in protected)


def _validate_rel_path(rel_str: str) -> PurePosixPath:
    """Validate an archive-relative POSIX path, rejecting absolute or traversal paths."""
    norm = rel_str.replace("\\", "/")
    if not norm or norm.startswith("/"):
        raise ValueError(f"Absolute path not allowed in update archive: {rel_str!r}")
    if len(norm) >= 2 and norm[1] == ":" and norm[0].isalpha():
        raise ValueError(f"Drive-qualified path not allowed in update archive: {rel_str!r}")
    posix_p = PurePosixPath(norm)
    if posix_p.is_absolute() or ".." in posix_p.parts or "." in posix_p.parts:
        raise ValueError(f"Invalid relative path in update archive: {rel_str!r}")
    if posix_p.parts and posix_p.parts[0] == ".git":
        raise ValueError(f"Git internal path not allowed in update archive: {rel_str!r}")
    return posix_p


def _read_manifest(backup_dir: Path) -> dict[str, Any] | None:
    """Read a backup snapshot's ``manifest.json``, returning None if invalid."""
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def list_update_backups(root: Path) -> list[dict[str, Any]]:
    """Return newest-first list of update backup snapshots under *root*."""
    backup_root = Path(root) / _BACKUP_ROOT_DIRNAME
    if not backup_root.is_dir():
        return []
    snapshots: list[dict[str, Any]] = []
    for child in backup_root.iterdir():
        if not child.is_dir():
            continue
        manifest = _read_manifest(child)
        if not manifest:
            continue
        existing = manifest.get("existing_files") or []
        added = manifest.get("added_files") or []
        deleted = manifest.get("deleted_files") or []
        created_at = float(manifest.get("created_at") or child.stat().st_mtime)
        snapshots.append({
            "backup_id": str(manifest.get("backup_id") or child.name),
            "created_at": created_at,
            "file_count": len(existing) + len(added) + len(deleted),
            "deleted_count": len(deleted),
        })
    snapshots.sort(key=lambda item: (item["created_at"], item["backup_id"]), reverse=True)
    return snapshots


def _prune_old_backups(root: Path, max_backups: int = _MAX_BACKUPS) -> None:
    """Remove older backup snapshots beyond the newest *max_backups*."""
    backup_root = root / _BACKUP_ROOT_DIRNAME
    if not backup_root.is_dir():
        return
    snapshots = list_update_backups(root)
    for stale in snapshots[max_backups:]:
        stale_dir = backup_root / stale["backup_id"]
        if stale_dir.is_dir():
            shutil.rmtree(stale_dir, ignore_errors=True)


def _read_release_manifest(root: Path) -> list[str] | None:
    """Return the file list recorded for the currently installed release, or None."""
    path = Path(root) / _RELEASE_MANIFEST_FILENAME
    if not path.is_file():
        # Fresh release installs ship tools/build_release.py's release-manifest.json
        # ({"files": [{"path": ...}, ...]}); use it until our own manifest exists.
        path = Path(root) / "release-manifest.json"
        if not path.is_file():
            return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, list):
        return None
    out: list[str] = []
    for f in files:
        if isinstance(f, str):
            out.append(f)
        elif isinstance(f, dict) and isinstance(f.get("path"), str):
            out.append(f["path"])
    return out


def _write_release_manifest(root: Path, files: list[str] | None) -> None:
    """Record (or clear, when *files* is None) the installed release file list."""
    path = Path(root) / _RELEASE_MANIFEST_FILENAME
    if files is None:
        try:
            path.unlink()
        except OSError:
            pass
        return
    _atomic_write_json(path, {"updated_at": time.time(), "files": sorted(set(files))})


def _stale_release_files(prev_files: list[str] | None, new_files: set[str], root: Path, protected: set[str]) -> list[str]:
    """Files of the previous release (inside app/ or ui/) that the new archive no longer ships."""
    stale: list[str] = []
    for rel_posix in prev_files or []:
        try:
            posix_rel = _validate_rel_path(rel_posix)
        except ValueError:
            continue
        rel_posix = posix_rel.as_posix()
        if rel_posix in new_files or not posix_rel.parts or posix_rel.parts[0] not in _PRUNABLE_TOP_DIRS:
            continue
        if _is_protected_rel(rel_posix, protected):
            continue
        live = root / Path(*posix_rel.parts)
        if live.is_file() and not live.is_symlink():
            stale.append(rel_posix)
    return sorted(set(stale))


def stage_and_apply_zip_update(
    zip_bytes: bytes,
    root: Path,
    protected_paths: set[str],
    progress: Any = None,
) -> dict[str, Any]:
    """Apply a ZIP archive to *root* using 5-stage staging, py_compile validation, backup, atomic swap, and watchdog marker.

    *progress*, when given, is called with ``"verifying"``, ``"backup"`` and ``"applying"``
    as each stage starts (errors raised by it are ignored).
    """

    def _report(phase: str) -> None:
        if callable(progress):
            try:
                progress(phase)
            except Exception:
                pass

    root_path = Path(root).resolve()
    staging_dir = (root_path / _STAGING_DIRNAME).resolve()
    protected = _normalize_protected(protected_paths)

    shutil.rmtree(staging_dir, ignore_errors=True)
    staged_files: list[str] = []

    try:
        # Stage 1: Extract & Validate Zip
        _report("verifying")
        try:
            zf_ctx = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
        except zipfile.BadZipFile as exc:
            raise ValueError(f"Invalid update ZIP archive: {exc}") from exc

        with zf_ctx as zf:
            members = zf.infolist()
            for member in members:
                if ((member.external_attr >> 16) & 0o170000) == 0o120000:
                    raise ValueError(f"Symlink entry not allowed in update archive: {member.filename!r}")

            file_names = [m.filename.replace("\\", "/") for m in members if m.filename and not m.is_dir()]
            top_prefix = ""
            if file_names and all("/" in n for n in file_names):
                first_seg = file_names[0].split("/", 1)[0]
                if first_seg and all(n.startswith(first_seg + "/") for n in file_names):
                    top_prefix = first_seg + "/"

            staging_dir.mkdir(parents=True, exist_ok=True)
            for member in members:
                if member.is_dir():
                    continue
                raw_name = member.filename.replace("\\", "/")
                rel_str = raw_name[len(top_prefix):] if top_prefix and raw_name.startswith(top_prefix) else raw_name
                posix_rel = _validate_rel_path(rel_str)
                rel_posix = posix_rel.as_posix()

                if _is_protected_rel(rel_posix, protected):
                    continue

                dest_path = (staging_dir / Path(*posix_rel.parts)).resolve()
                if not dest_path.is_relative_to(staging_dir):
                    raise ValueError(f"Path traversal detected in update archive: {member.filename!r}")

                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src_f, dest_path.open("wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)
                staged_files.append(rel_posix)

        # Stage 2: Validate Tree & py_compile
        if not staged_files:
            raise ValueError("Update archive contains no applicable files.")

        staged_set = set(staged_files)
        has_app_dir = any(p.startswith("app/") for p in staged_set)
        has_ui_dir = any(p.startswith("ui/") for p in staged_set)
        is_launcher_bundle = (
            "app/server.py" in staged_set
            or (has_app_dir and (has_ui_dir or "app/vicedeck_window.py" in staged_set or "requirements.txt" in staged_set))
        )
        if is_launcher_bundle and has_app_dir:
            missing_core = [core for core in ("app/server.py", "ui/index.html") if core not in staged_set]
            if missing_core:
                raise ValueError(f"Incomplete launcher update archive; missing core file(s): {', '.join(missing_core)}")

        pyc_tmp = staging_dir / ".py_compile_check.pyc"
        for rel_posix in staged_files:
            if rel_posix.endswith(".py"):
                py_file = staging_dir / Path(*PurePosixPath(rel_posix).parts)
                try:
                    py_compile.compile(str(py_file), cfile=str(pyc_tmp), doraise=True)
                except py_compile.PyCompileError as exc:
                    raise ValueError(f"Python syntax check failed in {rel_posix}: {exc}") from exc

        # Stage 3: Backup Snapshot
        _report("backup")
        backup_root = root_path / _BACKUP_ROOT_DIRNAME
        backup_root.mkdir(parents=True, exist_ok=True)
        base_id = time.strftime("%Y%m%d_%H%M%S")
        backup_id = base_id
        suffix = 1
        while (backup_root / backup_id).exists():
            backup_id = f"{base_id}_{suffix}"
            suffix += 1
        backup_dir = backup_root / backup_id
        backup_dir.mkdir(parents=True, exist_ok=True)

        existing_files: list[str] = []
        added_files: list[str] = []
        prev_release = _read_release_manifest(root_path)
        deleted_files = _stale_release_files(prev_release, staged_set, root_path, protected)
        for rel_posix in deleted_files:
            rel_parts = PurePosixPath(rel_posix).parts
            bak_file = backup_dir / Path(*rel_parts)
            bak_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root_path / Path(*rel_parts), bak_file)
        for rel_posix in staged_files:
            if _is_protected_rel(rel_posix, protected):
                continue
            rel_parts = PurePosixPath(rel_posix).parts
            live_file = root_path / Path(*rel_parts)
            if live_file.exists() and live_file.is_file():
                bak_file = backup_dir / Path(*rel_parts)
                bak_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(live_file, bak_file)
                existing_files.append(rel_posix)
            else:
                added_files.append(rel_posix)

        _atomic_write_json(
            backup_dir / "manifest.json",
            {
                "backup_id": backup_id,
                "created_at": time.time(),
                "existing_files": existing_files,
                "added_files": added_files,
                "deleted_files": deleted_files,
                "prev_release_files": prev_release,
            },
        )
        _prune_old_backups(root_path, _MAX_BACKUPS)

        # Stage 4: Atomic Swap
        _report("applying")
        updated_files: list[str] = []
        for rel_posix in staged_files:
            if _is_protected_rel(rel_posix, protected):
                continue
            rel_parts = PurePosixPath(rel_posix).parts
            src_file = staging_dir / Path(*rel_parts)
            dst_file = root_path / Path(*rel_parts)
            _atomic_write_bytes(dst_file, src_file.read_bytes())
            updated_files.append(rel_posix)

        removed_files: list[str] = []
        for rel_posix in deleted_files:
            live = root_path / Path(*PurePosixPath(rel_posix).parts)
            try:
                live.unlink()
                removed_files.append(rel_posix)
            except OSError:
                pass
        _write_release_manifest(root_path, staged_files)

        # Stage 5: Watchdog Marker
        _atomic_write_json(
            root_path / _PENDING_FILENAME,
            {
                "backup_id": backup_id,
                "ts": time.time(),
                "files_count": len(updated_files),
            },
        )

        return {
            "ok": True,
            "updated_files": updated_files,
            "deleted_files": removed_files,
            "backup_id": backup_id,
            "backup_count": len(list_update_backups(root_path)),
        }
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)


def rollback_last_update(
    root: Path,
    protected_paths: set[str],
    backup_id: str = "",
) -> dict[str, Any]:
    """Restore files from a backup snapshot and remove newly added files from that update."""
    root_path = Path(root).resolve()
    backup_root = root_path / _BACKUP_ROOT_DIRNAME
    protected = _normalize_protected(protected_paths)

    target_id = backup_id.strip()
    if target_id.startswith("git:") or (not target_id and (root_path / ".git").exists() and (root_path / _GIT_ROLLBACK_FILENAME).is_file()):
        git_rec = read_git_update(root_path) or {}
        zip_snaps = list_update_backups(root_path)
        newest_zip = float(zip_snaps[0]["created_at"]) if zip_snaps else 0.0
        if target_id.startswith("git:") or float(git_rec.get("ts") or 0.0) >= newest_zip:
            return rollback_git_update(root_path)
    if not target_id:
        snapshots = list_update_backups(root_path)
        if not snapshots:
            return {"ok": False, "error": "No update backup snapshots found."}
        target_id = snapshots[0]["backup_id"]

    backup_dir = backup_root / target_id
    manifest = _read_manifest(backup_dir) if backup_dir.is_dir() else None
    if not manifest:
        return {"ok": False, "error": "No update backup snapshots found."}

    restored_files: list[str] = []
    removed_added_files: list[str] = []

    for rel_posix in manifest.get("existing_files") or []:
        if _is_protected_rel(rel_posix, protected):
            continue
        rel_parts = PurePosixPath(rel_posix).parts
        bak_file = backup_dir / Path(*rel_parts)
        if bak_file.is_file():
            dst_file = root_path / Path(*rel_parts)
            _atomic_write_bytes(dst_file, bak_file.read_bytes())
            restored_files.append(rel_posix)

    for rel_posix in manifest.get("deleted_files") or []:
        if _is_protected_rel(rel_posix, protected):
            continue
        rel_parts = PurePosixPath(rel_posix).parts
        bak_file = backup_dir / Path(*rel_parts)
        if bak_file.is_file():
            _atomic_write_bytes(root_path / Path(*rel_parts), bak_file.read_bytes())
            restored_files.append(rel_posix)

    for rel_posix in manifest.get("added_files") or []:
        if _is_protected_rel(rel_posix, protected):
            continue
        rel_parts = PurePosixPath(rel_posix).parts
        added_file = root_path / Path(*rel_parts)
        if added_file.is_file():
            added_file.unlink()
            removed_added_files.append(rel_posix)

    if "prev_release_files" in manifest:
        prev = manifest.get("prev_release_files")
        _write_release_manifest(root_path, prev if isinstance(prev, list) else None)

    mark_boot_healthy(root_path)
    return {
        "ok": True,
        "backup_id": target_id,
        "restored_files": restored_files,
        "removed_added_files": removed_added_files,
    }


def _git(root: Path, args: list[str], timeout: int = 30) -> tuple[int, str]:
    """Run ``git -C root ...`` returning ``(returncode, combined output)``."""
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            creationflags=flags,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return proc.returncode, (proc.stdout or "").strip()


def record_git_update(root: Path, old_head: str, new_head: str, branch: str = "") -> None:
    """Remember the pre-update HEAD so a git-mode update can be rolled back."""
    _atomic_write_json(
        Path(root) / _GIT_ROLLBACK_FILENAME,
        {"old_head": old_head, "new_head": new_head, "branch": branch, "ts": time.time()},
    )


def read_git_update(root: Path) -> dict[str, Any] | None:
    """Return the recorded git-mode update (old/new HEAD), or None."""
    path = Path(root) / _GIT_ROLLBACK_FILENAME
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def rollback_git_update(root: Path) -> dict[str, Any]:
    """Move HEAD back to the commit recorded before the last git-mode update.

    Uses ``git reset --keep`` so uncommitted local edits are preserved (git
    refuses instead of overwriting them).
    """
    root_path = Path(root).resolve()
    info = read_git_update(root_path)
    old_head = str((info or {}).get("old_head") or "").strip()
    if not old_head or not _SHA_RE.match(old_head):
        return {"ok": False, "error": "No recorded git update to roll back."}
    rc, out = _git(root_path, ["reset", "--keep", old_head])
    if rc != 0:
        return {"ok": False, "error": f"git reset --keep {old_head[:10]} failed: {out[:200]}"}
    try:
        (root_path / _GIT_ROLLBACK_FILENAME).unlink()
    except OSError:
        pass
    mark_boot_healthy(root_path)
    return {
        "ok": True,
        "mode": "git",
        "backup_id": f"git:{old_head[:10]}",
        "restored_head": old_head,
        "restored_files": [],
        "removed_added_files": [],
    }


def compile_check_files(root: Path, rel_paths: list[str]) -> str:
    """py_compile each existing ``.py`` file in *rel_paths*; return an error string or ''."""
    root_path = Path(root)
    fd, tmp_name = tempfile.mkstemp(prefix=".vd_pycheck.", suffix=".pyc")
    os.close(fd)
    try:
        for rel in rel_paths:
            if not rel.endswith(".py"):
                continue
            py_file = root_path / Path(*PurePosixPath(rel.replace("\\", "/")).parts)
            if not py_file.is_file():
                continue
            try:
                py_compile.compile(str(py_file), cfile=tmp_name, doraise=True)
            except py_compile.PyCompileError as exc:
                return f"{rel}: {exc}"
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
    return ""


# ---------------------------------------------------------------------------
# Local edits in a git checkout: never a dead end (28 Nov).
#
# Before a fast-forward, every tracked file the user changed (and every
# untracked file an incoming commit would add) is sorted into:
#   same  - already identical to the incoming version (ignoring CRLF/LF), safe to reset
#   mine  - edited locally, and the update does not touch it: kept across the update
#   both  - edited locally AND changed by the update: the update wins, the user's copy
#           stays in the backup folder and is reported by name
# Every file is copied to workspace/backups/local-changes/<stamp>/ first. Protected
# user paths (config, workspace, secrets, chat...) are never classified or touched.
# ---------------------------------------------------------------------------
LOCAL_CHANGES_DIR = ("workspace", "backups", "local-changes")
_MAX_LOCAL_BACKUPS = 5


def _git_bytes(root: Path, args: list[str], timeout: int = 30) -> bytes | None:
    """Run git and return raw stdout bytes, or None on failure (e.g. path not in that commit)."""
    flags = 0x08000000 if os.name == "nt" else 0
    try:
        proc = subprocess.run(["git", "-C", str(root), *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout if proc.returncode == 0 else None


def _git_paths(root: Path, args: list[str]) -> list[str] | None:
    out = _git_bytes(root, [*args, "-z"], timeout=60)
    if out is None:
        return None
    return [p for p in out.decode("utf-8", "surrogateescape").split("\0") if p]


def _eol_norm(data: bytes | None) -> bytes | None:
    return None if data is None else data.replace(b"\r\n", b"\n")


def _safe_rel(rel: str) -> Path | None:
    try:
        posix = _validate_rel_path(rel)
    except ValueError:
        return None
    return Path(*posix.parts)


def classify_local_changes(root: Path, target_ref: str, protected_paths: set[str]) -> dict[str, Any]:
    """Sort local edits against *target_ref* (usually FETCH_HEAD). Changes nothing."""
    root_path = Path(root)
    protected = _normalize_protected(protected_paths)
    dirty = _git_paths(root_path, ["diff", "--name-only", "--no-renames", "HEAD"])
    incoming = _git_paths(root_path, ["diff", "--name-only", "--no-renames", "HEAD", target_ref])
    untracked = _git_paths(root_path, ["ls-files", "--others", "--exclude-standard"])
    if dirty is None or incoming is None or untracked is None:
        return {"ok": False, "error": "Could not read the checkout's local changes with git."}
    incoming_set = set(incoming)
    candidates = [(p, True) for p in dirty] + [(p, False) for p in untracked if p in incoming_set]
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rel, tracked in candidates:
        rel = rel.replace("\\", "/")
        if rel in seen or _is_protected_rel(rel, protected) or _safe_rel(rel) is None:
            continue
        seen.add(rel)
        local_file = root_path / _safe_rel(rel)
        local = local_file.read_bytes() if local_file.is_file() else None
        theirs = _git_bytes(root_path, ["show", f"{target_ref}:{rel}"])
        if _eol_norm(local) == _eol_norm(theirs):
            kind = "same"
        elif tracked and rel not in incoming_set:
            kind = "mine"
        else:
            kind = "both"
        entries.append({"path": rel, "kind": kind, "tracked": tracked, "existed": local is not None})
    by = {k: [e["path"] for e in entries if e["kind"] == k] for k in ("same", "mine", "both")}
    return {"ok": True, "entries": entries, **by, "needs_choice": bool(by["mine"] or by["both"])}


def _prune_local_backups(base: Path) -> None:
    try:
        dirs = sorted([d for d in base.iterdir() if d.is_dir()], key=lambda d: d.name, reverse=True)
    except OSError:
        return
    for old in dirs[_MAX_LOCAL_BACKUPS:]:
        shutil.rmtree(old, ignore_errors=True)


def set_aside_local_changes(root: Path, classified: dict[str, Any], stamp: str = "") -> dict[str, Any]:
    """Back up every classified file, then return the checkout to a clean HEAD for those paths.

    Returns ``{"ok", "backup_dir", "backup_rel", "entries"}``. On any copy failure nothing in
    the checkout is changed.
    """
    root_path = Path(root)
    entries = list(classified.get("entries") or [])
    stamp = stamp or time.strftime("%Y%m%d-%H%M%S")
    base = root_path.joinpath(*LOCAL_CHANGES_DIR)
    backup_dir = base / stamp
    n = 1
    while backup_dir.exists():
        n += 1
        backup_dir = base / f"{stamp}-{n}"
    try:
        for e in entries:
            rel = _safe_rel(e["path"])
            src = root_path / rel
            if e.get("existed") and src.is_file():
                dst = backup_dir / "files" / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        backup_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(backup_dir / "manifest.json", {"created": time.time(), "entries": entries})
    except OSError as exc:
        shutil.rmtree(backup_dir, ignore_errors=True)
        return {"ok": False, "error": f"Could not back up your changed files ({exc}). Nothing was changed."}
    in_head: list[str] = []
    for e in entries:
        rel = e["path"]
        if e.get("tracked") and _git_bytes(root_path, ["cat-file", "-e", f"HEAD:{rel}"]) is not None:
            in_head.append(rel)
        else:
            if e.get("tracked"):
                _git(root_path, ["rm", "--cached", "-q", "--", rel])
            try:
                (root_path / _safe_rel(rel)).unlink()
            except OSError:
                pass
    for i in range(0, len(in_head), 100):
        rc, out = _git(root_path, ["checkout", "HEAD", "--", *in_head[i : i + 100]])
        if rc != 0:
            restore_local_changes(root_path, {"backup_dir": str(backup_dir), "entries": entries}, kinds=None)
            return {"ok": False, "error": f"Could not reset your changed files ({out[:160]}). Your files were put back; nothing was changed."}
    _prune_local_backups(base)
    try:
        rel_dir = backup_dir.relative_to(root_path).as_posix()
    except ValueError:
        rel_dir = str(backup_dir)
    return {"ok": True, "backup_dir": str(backup_dir), "backup_rel": rel_dir, "entries": entries}


def restore_local_changes(root: Path, aside: dict[str, Any], kinds: tuple[str, ...] | None = ("mine",)) -> list[str]:
    """Put backed-up files back. ``kinds=None`` restores every entry to its original state."""
    root_path = Path(root)
    backup_dir = Path(str(aside.get("backup_dir") or ""))
    restored: list[str] = []
    for e in aside.get("entries") or []:
        if kinds is not None and e.get("kind") not in kinds:
            continue
        rel = _safe_rel(e["path"])
        if rel is None:
            continue
        dst = root_path / rel
        try:
            if e.get("existed"):
                src = backup_dir / "files" / rel
                if src.is_file():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
                    restored.append(e["path"])
            elif dst.exists():
                dst.unlink()
                restored.append(e["path"])
        except OSError:
            continue
    return restored


def mark_boot_healthy(root: Path) -> bool:
    """Clear the pending watchdog marker if present; return True if one existed."""
    pending_path = Path(root) / _PENDING_FILENAME
    if not pending_path.exists():
        return False
    try:
        pending_path.unlink()
        return True
    except OSError:
        return False


def _format_commit_entry(raw_commit: dict[str, Any]) -> dict[str, Any]:
    """Normalize a GitHub API commit item into ``{sha, message, date, author}``."""
    commit_obj = raw_commit.get("commit") or {}
    author_obj = commit_obj.get("author") or {}
    committer_obj = commit_obj.get("committer") or {}
    raw_msg = str(commit_obj.get("message") or "")
    first_line = raw_msg.splitlines()[0][:120] if raw_msg else ""
    raw_date = str(committer_obj.get("date") or author_obj.get("date") or "")
    return {
        "sha": str(raw_commit.get("sha") or "")[:10],
        "message": first_line,
        "date": raw_date[:19].replace("T", " "),
        "author": str(author_obj.get("name") or (raw_commit.get("author") or {}).get("login") or ""),
    }


def fetch_update_changelog(
    upstream: str,
    local_sha: str,
    branch: str,
    headers: dict[str, str],
    cache_path: Path,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Fetch recent upstream commits via compare or branch commits API using ETag caching."""
    slug = (upstream or "").strip().strip("/")
    if not slug or "/" not in slug:
        return []
    clean_sha = (local_sha or "").strip()
    clean_branch = (branch or "main").strip()

    if _SHA_RE.match(clean_sha):
        compare_url = f"https://api.github.com/repos/{slug}/compare/{clean_sha}...{clean_branch}"
        try:
            data, _ = github_get_json(compare_url, headers, cache_path)
            commits = data.get("commits") if isinstance(data, dict) else None
            if isinstance(commits, list):
                recent = commits[-limit:][::-1] if limit > 0 else list(reversed(commits))
                return [_format_commit_entry(c) for c in recent if isinstance(c, dict)]
        except Exception:
            pass

    commits_url = f"https://api.github.com/repos/{slug}/commits?sha={clean_branch}&per_page={max(1, int(limit))}"
    try:
        data, _ = github_get_json(commits_url, headers, cache_path)
        if isinstance(data, list):
            return [_format_commit_entry(c) for c in data[:limit] if isinstance(c, dict)]
    except Exception:
        pass
    return []


def check_release_channel(
    upstream: str,
    channel: str,
    branch: str,
    headers: dict[str, str],
    cache_path: Path,
) -> dict[str, Any]:
    """Query GitHub for the latest release tag or branch tip using ETag caching."""
    slug = (upstream or "").strip().strip("/")
    clean_channel = (channel or "branch").strip().lower()
    clean_branch = (branch or "main").strip()

    if clean_channel == "release":
        url = f"https://api.github.com/repos/{slug}/releases/latest"
        data, _ = github_get_json(url, headers, cache_path)
        tag_name = str(data.get("tag_name") or "")
        zip_url = str(data.get("zipball_url") or "") or (
            f"https://github.com/{slug}/archive/refs/tags/{tag_name}.zip" if tag_name else ""
        )
        raw_date = str(data.get("published_at") or data.get("created_at") or "")
        asset_zip, asset_sha = pick_release_assets(data.get("assets"))
        return {
            "channel": "release",
            "ref": tag_name,
            "tag_name": tag_name,
            "zip_url": asset_zip or zip_url,
            "sha256_url": asset_sha,
            "release_asset": bool(asset_zip),
            "release_notes": str(data.get("body") or "")[:4000],
            "remote_sha": str(data.get("target_commitish") or ""),
            "subject": str(data.get("name") or tag_name).splitlines()[0][:120],
            "date": raw_date[:19].replace("T", " "),
        }

    url = f"https://api.github.com/repos/{slug}/commits/{clean_branch}"
    data, _ = github_get_json(url, headers, cache_path)
    commit_obj = data.get("commit") or {}
    committer_obj = commit_obj.get("committer") or {}
    raw_msg = str(commit_obj.get("message") or "")
    raw_date = str(committer_obj.get("date") or "")
    return {
        "channel": "branch",
        "ref": clean_branch,
        "tag_name": "",
        "zip_url": f"https://github.com/{slug}/archive/refs/heads/{clean_branch}.zip",
        "remote_sha": str(data.get("sha") or ""),
        "subject": raw_msg.splitlines()[0][:120] if raw_msg else "",
        "date": raw_date[:19].replace("T", " "),
    }


def wait_for_pid_exit(pid: int, timeout: float = 6.0) -> bool:
    """Wait up to *timeout* seconds for process *pid* to exit; return True if exited."""
    if pid <= 0 or pid == os.getpid():
        return True

    if os.name == "nt":
        synchronize = 0x00100000
        wait_object_0 = 0
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(synchronize, False, int(pid))
        if not handle:
            return True
        try:
            ms = max(0, int(timeout * 1000))
            res = kernel32.WaitForSingleObject(handle, ms)
            return res == wait_object_0
        finally:
            kernel32.CloseHandle(handle)

    deadline = time.monotonic() + max(0.0, float(timeout))
    while True:
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


# ---------------------------------------------------------------------------
# Update status file (.update_status.json), integrity checks and update feeds.
# Shared by server.py (writes stages while applying) and vicedeck_window.py
# (records an automatic rollback), so the UI can recover after a page reload.
# ---------------------------------------------------------------------------

UPDATE_PHASES = (
    "idle",
    "downloading",
    "verifying",
    "backup",
    "applying",
    "restarting",
    "health_check",
    "done",
    "failed",
    "rolled_back",
)
# Phases during which an update is still in flight (the UI keeps its progress modal open).
IN_PROGRESS_PHASES = frozenset({"downloading", "verifying", "backup", "applying", "restarting", "health_check"})
# Phases that happen inside the server process before it restarts.
PRE_RESTART_PHASES = frozenset({"downloading", "verifying", "backup", "applying"})
ROLLBACK_WINDOW_S = 600.0
_STATUS_LOCK = threading.Lock()
_SHA256_RE = re.compile(r"\b([0-9a-fA-F]{64})\b")
_VERSION_IN_NAME_RE = re.compile(r"ViceDeck[-_ ]v?(\d+(?:\.\d+){0,3}(?:[-.+][0-9A-Za-z.]+)?)\.zip$", re.IGNORECASE)


def read_update_status(root: Path) -> dict[str, Any]:
    """Return the persisted update status (``{}`` when missing or unreadable)."""
    path = Path(root) / _STATUS_FILENAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_update_status(root: Path, replace: bool = False, **fields: Any) -> dict[str, Any]:
    """Merge *fields* into the status file (or replace it) atomically; return the new status.

    An unknown ``phase`` value is rejected with ``ValueError`` so typos cannot strand the UI.
    """
    phase = fields.get("phase")
    if phase is not None and phase not in UPDATE_PHASES:
        raise ValueError(f"Unknown update phase: {phase!r}")
    with _STATUS_LOCK:
        current = {} if replace else read_update_status(root)
        current.update(fields)
        current["updated_at"] = time.time()
        if phase is not None:
            history = current.get("history") if isinstance(current.get("history"), list) else []
            if not history or history[-1].get("phase") != phase:
                history.append({"phase": phase, "ts": current["updated_at"]})
            current["history"] = history[-20:]
        _atomic_write_json(Path(root) / _STATUS_FILENAME, current)
        return current


def update_in_progress(status: dict[str, Any], stale_after_s: float = 900.0) -> bool:
    """True when *status* describes an update still in flight (and not abandoned long ago)."""
    if not isinstance(status, dict) or status.get("phase") not in IN_PROGRESS_PHASES:
        return False
    try:
        age = time.time() - float(status.get("updated_at") or 0.0)
    except (TypeError, ValueError):
        return False
    return age < stale_after_s


def rollback_available(status: dict[str, Any], now: float | None = None) -> bool:
    """True while a successful update is still inside its quick-rollback window."""
    if not isinstance(status, dict) or status.get("phase") != "done" or status.get("result") != "success":
        return False
    try:
        until = float(status.get("rollback_until") or 0.0)
    except (TypeError, ValueError):
        return False
    return (time.time() if now is None else now) < until


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_sha256_text(text: str, filename: str = "") -> str:
    """Extract a SHA-256 hex digest from ``sha256sum``-style text.

    Lines look like ``<hex>  <name>`` (``*name`` for binary mode). When *filename* is
    given, the line naming that file wins; otherwise (or if no line names it) the
    first digest found is returned. Returns ``''`` when there is none.
    """
    first = ""
    want = Path(str(filename or "")).name.lower()
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        m = _SHA256_RE.search(line)
        if not m:
            continue
        digest = m.group(1).lower()
        if not first:
            first = digest
        rest = line[m.end():].strip().lstrip("*").strip()
        if want and rest and Path(rest.replace("\\", "/")).name.lower() == want:
            return digest
    return first


def verify_sha256(data: bytes, expected: str) -> bool:
    """Constant-time compare of ``sha256(data)`` with an expected hex digest."""
    exp = str(expected or "").strip().lower()
    if not _SHA256_RE.fullmatch(exp):
        return False
    return hmac.compare_digest(sha256_hex(data), exp)


def _zip_top_prefix(names: list[str]) -> str:
    if names and all("/" in n for n in names):
        first_seg = names[0].split("/", 1)[0]
        if first_seg and all(n.startswith(first_seg + "/") for n in names):
            return first_seg + "/"
    return ""


def inspect_update_zip(zip_bytes: bytes) -> dict[str, Any]:
    """Read version info from an update ZIP and verify its ``release-manifest.json``.

    Returns ``{"ok", "version", "file_count", "manifest", "checked", "error"}``. ``manifest``
    is False when the archive carries no release manifest (GitHub source zipballs);
    then ``ok`` stays True and nothing is checked. With a manifest every listed file
    must be present with the recorded sha256, otherwise ``ok`` is False.
    """
    out: dict[str, Any] = {"ok": True, "version": "", "file_count": 0, "manifest": False, "checked": 0, "error": ""}
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except zipfile.BadZipFile as exc:
        return {**out, "ok": False, "error": f"Invalid update ZIP archive: {exc}"}
    with zf:
        names = [i.filename.replace("\\", "/") for i in zf.infolist() if not i.is_dir()]
        prefix = _zip_top_prefix(names)
        rel_map = {n[len(prefix):]: n for n in names}
        out["file_count"] = len([r for r in rel_map if r != "release-manifest.json"])
        cfg_name = rel_map.get("app/config.example.json")
        if cfg_name:
            try:
                cfg = json.loads(zf.read(cfg_name).decode("utf-8-sig"))
                out["version"] = str((cfg or {}).get("launcher_version") or "").strip()
            except Exception:
                pass
        man_name = rel_map.get("release-manifest.json")
        if not man_name:
            return out
        out["manifest"] = True
        try:
            manifest = json.loads(zf.read(man_name).decode("utf-8-sig"))
        except Exception as exc:
            return {**out, "ok": False, "error": f"release-manifest.json is unreadable: {exc}"}
        if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
            return {**out, "ok": False, "error": "release-manifest.json has no file list."}
        out["version"] = str(manifest.get("version") or out["version"]).strip()
        for entry in manifest["files"]:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                continue
            rel = entry["path"]
            expected = str(entry.get("sha256") or "").strip().lower()
            member = rel_map.get(rel)
            if member is None:
                return {**out, "ok": False, "error": f"Release manifest lists {rel} but the archive does not contain it."}
            if expected and not verify_sha256(zf.read(member), expected):
                return {**out, "ok": False, "error": f"Checksum mismatch for {rel} (archive is corrupt or was modified)."}
            out["checked"] += 1
    return out


def version_tuple(raw: str) -> tuple[int, ...]:
    """Loose numeric version key: ``'v2.10.1-beta'`` -> ``(2, 10, 1)``; ``()`` when unparseable."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", str(raw or ""))
    if not m:
        return ()
    return tuple(int(p) for p in m.group(1).split("."))


def is_newer_version(candidate: str, current: str) -> bool:
    """True when *candidate* is a strictly newer version than *current* (unknown current -> True)."""
    cand = version_tuple(candidate)
    if not cand:
        return False
    cur = version_tuple(current)
    if not cur:
        return True
    width = max(len(cand), len(cur))
    return cand + (0,) * (width - len(cand)) > cur + (0,) * (width - len(cur))


def version_from_zip_name(name: str) -> str:
    """``'ViceDeck-2.4.0.zip'`` -> ``'2.4.0'`` ('' when the name has no version)."""
    m = _VERSION_IN_NAME_RE.search(Path(str(name or "")).name)
    return m.group(1) if m else ""


def pick_release_assets(assets: Any) -> tuple[str, str]:
    """From a GitHub release ``assets`` list return ``(zip_url, sha256_url)`` for the ViceDeck ZIP.

    Prefers ``ViceDeck-<ver>.zip`` built by tools/build_release.py and its ``.sha256`` sibling.
    Returns empty strings when the release has no such asset.
    """
    if not isinstance(assets, list):
        return "", ""
    by_name: dict[str, str] = {}
    for a in assets:
        if isinstance(a, dict) and a.get("name") and a.get("browser_download_url"):
            by_name[str(a["name"])] = str(a["browser_download_url"])
    zips = sorted((n for n in by_name if _VERSION_IN_NAME_RE.search(n)), key=lambda n: version_tuple(version_from_zip_name(n)), reverse=True)
    if not zips:
        return "", ""
    name = zips[0]
    return by_name[name], by_name.get(f"{name}.sha256", "")


def resolve_local_feed(feed: str) -> dict[str, Any]:
    """Resolve a local update feed (a folder of release ZIPs, or one ZIP path / ``file://`` URL).

    Returns ``{"ok", "zip_path", "sha256_path", "version", "error"}`` describing the newest
    ``ViceDeck-<ver>.zip`` found. Remote (``http(s)://``) feeds are handled by the caller.
    """
    raw = str(feed or "").strip()
    if raw.lower().startswith("file://"):
        from urllib.parse import unquote, urlparse

        parsed = urlparse(raw)
        raw = unquote(parsed.path)
        if os.name == "nt" and re.match(r"^/[A-Za-z]:", raw):
            raw = raw[1:]
    path = Path(raw).expanduser()
    if path.is_dir():
        candidates = [p for p in path.iterdir() if p.is_file() and version_from_zip_name(p.name)]
        if not candidates:
            return {"ok": False, "error": f"No ViceDeck-<version>.zip found in {path}."}
        path = max(candidates, key=lambda p: (version_tuple(version_from_zip_name(p.name)), p.stat().st_mtime))
    elif not path.is_file():
        return {"ok": False, "error": f"Update feed not found: {path}"}
    sha_path = path.with_name(path.name + ".sha256")
    return {
        "ok": True,
        "zip_path": str(path),
        "sha256_path": str(sha_path) if sha_path.is_file() else "",
        "version": version_from_zip_name(path.name),
        "error": "",
    }
