"""Tests for app/updater.py ZIP staging, rollback, and path validation."""
from __future__ import annotations

import io
import json
import zipfile

import pytest

import updater

PROTECTED = {"config.json", "workspace", ".vicedeck.local.json", "chat_store.json", "approvals.json", "update_state.json", "logs", ".git"}


def _zip(files: dict[str, str | bytes], prefix: str = "ViceDeck-main/") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, body in files.items():
            zf.writestr(prefix + name, body)
    return buf.getvalue()


def _make_install(root):
    (root / "app").mkdir(parents=True)
    (root / "ui").mkdir()
    (root / "app" / "server.py").write_text("VERSION = 'old'\n", encoding="utf-8")
    (root / "ui" / "index.html").write_text("<html>old</html>", encoding="utf-8")
    (root / "config.json").write_text('{"user": "keep"}', encoding="utf-8")
    (root / "workspace").mkdir()
    (root / "workspace" / "save.dat").write_text("precious", encoding="utf-8")


def test_stage_apply_and_rollback_round_trip(tmp_path):
    _make_install(tmp_path)
    payload = _zip({
        "app/server.py": "VERSION = 'new'\n",
        "app/new_helper.py": "X = 1\n",
        "ui/index.html": "<html>new</html>",
        "config.json": '{"user": "overwritten"}',
        "workspace/save.dat": "clobbered",
    })
    res = updater.stage_and_apply_zip_update(payload, tmp_path, PROTECTED)
    assert res["ok"] is True
    assert sorted(res["updated_files"]) == ["app/new_helper.py", "app/server.py", "ui/index.html"]
    assert (tmp_path / "app" / "server.py").read_text(encoding="utf-8") == "VERSION = 'new'\n"
    # Protected user state is never touched.
    assert json.loads((tmp_path / "config.json").read_text(encoding="utf-8")) == {"user": "keep"}
    assert (tmp_path / "workspace" / "save.dat").read_text(encoding="utf-8") == "precious"
    # Watchdog marker + backup exist, staging dir cleaned up.
    assert (tmp_path / ".update_pending.json").is_file()
    assert not (tmp_path / ".update_staging").exists()
    backups = updater.list_update_backups(tmp_path)
    assert backups and backups[0]["backup_id"] == res["backup_id"]

    rb = updater.rollback_last_update(tmp_path, PROTECTED)
    assert rb["ok"] is True
    assert (tmp_path / "app" / "server.py").read_text(encoding="utf-8") == "VERSION = 'old'\n"
    assert (tmp_path / "ui" / "index.html").read_text(encoding="utf-8") == "<html>old</html>"
    assert not (tmp_path / "app" / "new_helper.py").exists()
    assert "app/new_helper.py" in rb["removed_added_files"]
    assert not (tmp_path / ".update_pending.json").exists()


def test_syntax_error_aborts_before_touching_files(tmp_path):
    _make_install(tmp_path)
    payload = _zip({"app/server.py": "def broken(:\n", "ui/index.html": "<html>new</html>"})
    with pytest.raises(ValueError, match="syntax"):
        updater.stage_and_apply_zip_update(payload, tmp_path, PROTECTED)
    assert (tmp_path / "app" / "server.py").read_text(encoding="utf-8") == "VERSION = 'old'\n"
    assert (tmp_path / "ui" / "index.html").read_text(encoding="utf-8") == "<html>old</html>"
    assert not (tmp_path / ".update_pending.json").exists()
    assert not (tmp_path / ".update_staging").exists()


def test_incomplete_launcher_bundle_rejected(tmp_path):
    _make_install(tmp_path)
    payload = _zip({"app/server.py": "VERSION = 'new'\n", "app/vicedeck_window.py": "Y = 2\n"})
    with pytest.raises(ValueError):
        updater.stage_and_apply_zip_update(payload, tmp_path, PROTECTED)
    assert (tmp_path / "app" / "server.py").read_text(encoding="utf-8") == "VERSION = 'old'\n"


def test_bad_zip_and_traversal_entries_rejected(tmp_path):
    _make_install(tmp_path)
    with pytest.raises(ValueError):
        updater.stage_and_apply_zip_update(b"not a zip", tmp_path, PROTECTED)
    evil = _zip({"../../escape.py": "X = 1\n", "app/server.py": "V = 1\n", "ui/index.html": "x"}, prefix="")
    with pytest.raises(ValueError):
        updater.stage_and_apply_zip_update(evil, tmp_path, PROTECTED)
    assert not (tmp_path.parent / "escape.py").exists()


def test_rollback_without_backups_reports_error(tmp_path):
    res = updater.rollback_last_update(tmp_path, PROTECTED)
    assert res["ok"] is False


@pytest.mark.parametrize(
    "bad",
    ["", "/etc/passwd", "\\\\server\\share\\x", "C:/Windows/system32/x.dll", "c:x", "../x", "a/../../b", ".git/config", ".git/hooks/post-merge"],
)
def test_validate_rel_path_rejects(bad):
    with pytest.raises(ValueError):
        updater._validate_rel_path(bad)


@pytest.mark.parametrize("good, expected", [("app/server.py", "app/server.py"), ("ui\\assets\\x.png", "ui/assets/x.png"), ("README.md", "README.md")])
def test_validate_rel_path_accepts(good, expected):
    assert updater._validate_rel_path(good).as_posix() == expected
