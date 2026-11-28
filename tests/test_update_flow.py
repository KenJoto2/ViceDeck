"""Tests for the Restart-to-Update helpers in app/updater.py (status file, checksums, feeds)."""
from __future__ import annotations

import hashlib
import io
import json
import time
import zipfile

import pytest

import updater


def _release_zip(files: dict[str, bytes], version: str = "2.4.0", tamper: str = "") -> bytes:
    manifest = {
        "name": "ViceDeck",
        "version": version,
        "files": [{"path": p, "size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for p, b in files.items()],
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, body in files.items():
            zf.writestr(f"ViceDeck/{path}", body + (b"!" if path == tamper else b""))
        zf.writestr("ViceDeck/release-manifest.json", json.dumps(manifest))
    return buf.getvalue()


def test_status_write_merge_and_history(tmp_path):
    assert updater.read_update_status(tmp_path) == {}
    st = updater.write_update_status(tmp_path, replace=True, phase="downloading", kind="update", from_version="2.3.0")
    assert st["phase"] == "downloading" and st["from_version"] == "2.3.0"
    st = updater.write_update_status(tmp_path, phase="verifying", message="x")
    st = updater.write_update_status(tmp_path, phase="verifying", message="y")
    assert st["kind"] == "update" and st["message"] == "y"
    assert [h["phase"] for h in st["history"]] == ["downloading", "verifying"]
    assert updater.read_update_status(tmp_path)["message"] == "y"
    st = updater.write_update_status(tmp_path, replace=True, phase="restarting")
    assert "kind" not in st and [h["phase"] for h in st["history"]] == ["restarting"]


def test_status_rejects_unknown_phase_and_survives_corruption(tmp_path):
    with pytest.raises(ValueError):
        updater.write_update_status(tmp_path, phase="bogus")
    (tmp_path / ".update_status.json").write_text("{not json", encoding="utf-8")
    assert updater.read_update_status(tmp_path) == {}
    assert updater.write_update_status(tmp_path, phase="done")["phase"] == "done"


def test_in_progress_and_rollback_window():
    now = time.time()
    assert updater.update_in_progress({"phase": "applying", "updated_at": now})
    assert not updater.update_in_progress({"phase": "applying", "updated_at": now - 3600})
    assert not updater.update_in_progress({"phase": "done", "updated_at": now})
    ok = {"phase": "done", "result": "success", "rollback_until": now + 60}
    assert updater.rollback_available(ok)
    assert not updater.rollback_available({**ok, "rollback_until": now - 1})
    assert not updater.rollback_available({**ok, "result": "reverted"})


def test_status_file_is_never_touched_by_zip_updates(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "ui").mkdir()
    (tmp_path / "app" / "server.py").write_text("A = 1\n", encoding="utf-8")
    (tmp_path / "ui" / "index.html").write_text("<html>", encoding="utf-8")
    updater.write_update_status(tmp_path, phase="applying", kind="update")
    payload = _release_zip({"app/server.py": b"A = 2\n", "ui/index.html": b"<html>2", ".update_status.json": b"{}"})
    phases: list[str] = []
    res = updater.stage_and_apply_zip_update(payload, tmp_path, {"config.json"}, progress=phases.append)
    assert res["ok"] and phases == ["verifying", "backup", "applying"]
    assert updater.read_update_status(tmp_path)["kind"] == "update"
    assert ".update_status.json" not in res["updated_files"]


def test_progress_callback_errors_are_ignored(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "ui").mkdir()

    def boom(_phase):
        raise RuntimeError("ui gone")

    res = updater.stage_and_apply_zip_update(
        _release_zip({"app/server.py": b"A = 2\n", "ui/index.html": b"x"}), tmp_path, set(), progress=boom
    )
    assert res["ok"]


def test_parse_and_verify_sha256():
    data = b"vicedeck"
    digest = hashlib.sha256(data).hexdigest()
    other = "0" * 64
    text = f"{other}  ViceDeck-2.3.0.zip\n{digest.upper()} *ViceDeck-2.4.0.zip\n"
    assert updater.parse_sha256_text(text, "ViceDeck-2.4.0.zip") == digest
    assert updater.parse_sha256_text(text, "dist/ViceDeck-2.3.0.zip") == other
    assert updater.parse_sha256_text(text) == other
    assert updater.parse_sha256_text(digest) == digest
    assert updater.parse_sha256_text("no digest here") == ""
    assert updater.verify_sha256(data, digest) and updater.verify_sha256(data, f"  {digest.upper()} ")
    assert not updater.verify_sha256(data, other)
    assert not updater.verify_sha256(data, "not-a-digest")


def test_inspect_update_zip_manifest():
    files = {"app/server.py": b"print(1)\n", "app/config.example.json": b'{"launcher_version": "2.4.0"}', "ui/index.html": b"<html>"}
    good = updater.inspect_update_zip(_release_zip(files))
    assert good["ok"] and good["manifest"] and good["checked"] == 3 and good["version"] == "2.4.0"
    bad = updater.inspect_update_zip(_release_zip(files, tamper="ui/index.html"))
    assert not bad["ok"] and "ui/index.html" in bad["error"]
    assert not updater.inspect_update_zip(b"not a zip")["ok"]
    # GitHub source zipballs have no manifest: nothing to check, version read from config.example.json.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("repo-main/app/config.example.json", '{"launcher_version": "2.5.0"}')
    plain = updater.inspect_update_zip(buf.getvalue())
    assert plain["ok"] and not plain["manifest"] and plain["version"] == "2.5.0"


def test_inspect_detects_missing_member():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("ViceDeck/release-manifest.json", json.dumps({"version": "1", "files": [{"path": "app/x.py", "sha256": "0" * 64}]}))
    res = updater.inspect_update_zip(buf.getvalue())
    assert not res["ok"] and "app/x.py" in res["error"]


def test_versions():
    assert updater.version_tuple("v2.10.1-beta") == (2, 10, 1)
    assert updater.is_newer_version("2.10.0", "2.9.9")
    assert updater.is_newer_version("2.4", "2.3.9")
    assert not updater.is_newer_version("2.4.0", "2.4")
    assert not updater.is_newer_version("garbage", "1.0")
    assert updater.is_newer_version("1.0", "")
    assert updater.version_from_zip_name("dist/ViceDeck-2.4.0.zip") == "2.4.0"
    assert updater.version_from_zip_name("ViceDeck-v3.0.0-rc1.zip") == "3.0.0-rc1"
    assert updater.version_from_zip_name("other.zip") == ""


def test_pick_release_assets():
    assets = [
        {"name": "ViceDeck-2.3.0.zip", "browser_download_url": "https://x/2.3.0.zip"},
        {"name": "ViceDeck-2.4.0.zip", "browser_download_url": "https://x/2.4.0.zip"},
        {"name": "ViceDeck-2.4.0.zip.sha256", "browser_download_url": "https://x/2.4.0.zip.sha256"},
        {"name": "notes.txt", "browser_download_url": "https://x/notes.txt"},
    ]
    assert updater.pick_release_assets(assets) == ("https://x/2.4.0.zip", "https://x/2.4.0.zip.sha256")
    assert updater.pick_release_assets([assets[0]]) == ("https://x/2.3.0.zip", "")
    assert updater.pick_release_assets(None) == ("", "")


def test_resolve_local_feed(tmp_path):
    assert not updater.resolve_local_feed(str(tmp_path))["ok"]
    (tmp_path / "ViceDeck-2.3.0.zip").write_bytes(b"a")
    (tmp_path / "ViceDeck-2.10.0.zip").write_bytes(b"b")
    (tmp_path / "ViceDeck-2.10.0.zip.sha256").write_text("x", encoding="utf-8")
    res = updater.resolve_local_feed(str(tmp_path))
    assert res["ok"] and res["version"] == "2.10.0" and res["sha256_path"].endswith(".sha256")
    one = updater.resolve_local_feed((tmp_path / "ViceDeck-2.3.0.zip").as_uri())
    assert one["ok"] and one["version"] == "2.3.0" and one["sha256_path"] == ""
    assert not updater.resolve_local_feed(str(tmp_path / "missing.zip"))["ok"]
