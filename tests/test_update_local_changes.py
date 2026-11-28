"""Git-mode updates never dead-end on local edits (app/updater.py classify/set_aside/restore + server)."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import updater


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, msg: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg)


def _w(p: Path, text: str | bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text if isinstance(text, bytes) else text.encode())


@pytest.fixture
def repos(tmp_path):
    up = tmp_path / "upstream"
    up.mkdir()
    _git(up, "init", "-q", "-b", "main")
    _w(up / "app/a.py", "A = 1\n")
    _w(up / "app/b.py", "B = 1\n")
    _w(up / "ui/c.js", "let c = 1;\n")
    _w(up / ".gitignore", "workspace/\nconfig.json\n")
    _commit(up, "one")
    local = tmp_path / "local"
    subprocess.run(["git", "clone", "-q", str(up), str(local)], check=True)
    # upstream moves on
    _w(up / "app/a.py", "A = 2\n")
    _w(up / "ui/c.js", "let c = 2;\n")
    _w(up / "app/new.py", "NEW = 1\n")
    _w(up / "ui/new.js", "let n = 1;\n")
    _commit(up, "two")
    # local edits of every kind
    _w(local / "app/a.py", b"A = 2\r\n")            # same as update (CRLF only)
    _w(local / "app/b.py", "B = 'mine'\n")          # only mine
    _w(local / "ui/c.js", "let c = 'mine';\n")      # both changed
    _w(local / "app/new.py", "NEW = 1\n")           # untracked, equal to incoming
    _w(local / "ui/new.js", "let n = 'mine';\n")    # untracked, differs from incoming
    _w(local / "config.json", '{"keep": true}')      # protected user file
    _w(local / "workspace/user/user_sources.json", '{"runtimes": ["mine"]}')
    _w(local / "notes.txt", "my own untracked file\n")
    _git(local, "fetch", "-q", str(up), "main")
    return up, local


PROTECTED = {"config.json", "workspace", ".git"}


def test_classify(repos):
    _, local = repos
    c = updater.classify_local_changes(local, "FETCH_HEAD", PROTECTED)
    assert c["ok"] and c["needs_choice"]
    assert sorted(c["same"]) == ["app/a.py", "app/new.py"]
    assert c["mine"] == ["app/b.py"]
    assert sorted(c["both"]) == ["ui/c.js", "ui/new.js"]
    paths = {e["path"] for e in c["entries"]}
    assert "config.json" not in paths and "notes.txt" not in paths


def test_keep_flow_fast_forwards_and_restores(repos):
    _, local = repos
    c = updater.classify_local_changes(local, "FETCH_HEAD", PROTECTED)
    aside = updater.set_aside_local_changes(local, c, stamp="t1")
    assert aside["ok"], aside
    assert _git(local, "status", "--porcelain", "--untracked-files=no") == ""
    _git(local, "merge", "--ff-only", "-q", "FETCH_HEAD")
    kept = updater.restore_local_changes(local, aside, kinds=("mine",))
    assert kept == ["app/b.py"]
    assert (local / "app/b.py").read_text() == "B = 'mine'\n"
    assert (local / "ui/c.js").read_text() == "let c = 2;\n"
    assert (local / "ui/new.js").read_text() == "let n = 1;\n"
    bdir = Path(aside["backup_dir"])
    assert (bdir / "files/ui/c.js").read_text() == "let c = 'mine';\n"
    assert (bdir / "files/ui/new.js").read_text() == "let n = 'mine';\n"
    assert (bdir / "manifest.json").is_file()
    assert aside["backup_rel"].startswith("workspace/backups/local-changes/")
    # user data untouched
    assert (local / "config.json").read_text() == '{"keep": true}'
    assert (local / "workspace/user/user_sources.json").read_text() == '{"runtimes": ["mine"]}'
    assert (local / "notes.txt").is_file()


def test_restore_all_puts_everything_back(repos):
    _, local = repos
    before = {p: (local / p).read_bytes() for p in ("app/a.py", "app/b.py", "ui/c.js", "app/new.py", "ui/new.js")}
    c = updater.classify_local_changes(local, "FETCH_HEAD", PROTECTED)
    aside = updater.set_aside_local_changes(local, c, stamp="t2")
    updater.restore_local_changes(local, aside, kinds=None)
    assert {p: (local / p).read_bytes() for p in before} == before


def test_deleted_file_kept_deleted(repos):
    _, local = repos
    (local / "app/b.py").unlink()
    c = updater.classify_local_changes(local, "FETCH_HEAD", PROTECTED)
    assert "app/b.py" in c["mine"]
    aside = updater.set_aside_local_changes(local, c, stamp="t3")
    assert (local / "app/b.py").is_file()
    _git(local, "merge", "--ff-only", "-q", "FETCH_HEAD")
    updater.restore_local_changes(local, aside, kinds=("mine",))
    assert not (local / "app/b.py").exists()


def test_backups_are_pruned(repos):
    _, local = repos
    c = updater.classify_local_changes(local, "FETCH_HEAD", PROTECTED)
    for i in range(7):
        a = updater.set_aside_local_changes(local, c, stamp=f"2026-{i:02d}")
        updater.restore_local_changes(local, a, kinds=None)
    base = local.joinpath(*updater.LOCAL_CHANGES_DIR)
    assert len([d for d in base.iterdir() if d.is_dir()]) == 5


# ---- end to end through server.apply_launcher_self_update ----
import server  # noqa: E402


@pytest.fixture
def srv(repos, monkeypatch):
    up, local = repos
    monkeypatch.setattr(server, "ROOT", local)
    monkeypatch.setattr(server.STATE, "save_config", lambda *a, **k: None)
    monkeypatch.setattr(server.STATE, "append_log", lambda *a, **k: None)
    monkeypatch.setattr(server, "_update_progress", lambda *a, **k: None)
    info = {"upstream": up.resolve().as_uri(), "branch": "main", "channel": "branch", "mode": "git", "local_sha": "", "remote_sha": "",
            "update_available": True, "protected_paths": sorted(server.PROTECTED_USER_PATHS), "feed": ""}
    monkeypatch.setattr(server, "check_launcher_update", lambda *a, **k: dict(info))
    return up, local


def test_server_asks_then_keeps(srv):
    _, local = srv
    head0 = _git(local, "rev-parse", "HEAD")
    r = server.apply_launcher_self_update(restart=False)
    assert not r["ok"] and r["needs_choice"]
    assert r["local_changes"]["mine"] == ["app/b.py"]
    assert "Nothing was changed" in r["error"]
    assert _git(local, "rev-parse", "HEAD") == head0
    assert (local / "ui/c.js").read_text() == "let c = 'mine';\n"
    r = server.apply_launcher_self_update(restart=False, local_policy="keep")
    assert r["ok"], r
    assert _git(local, "rev-parse", "HEAD") != head0
    assert (local / "app/b.py").read_text() == "B = 'mine'\n"
    assert (local / "ui/c.js").read_text() == "let c = 2;\n"
    lc = r["local_changes"]
    assert lc["kept"] == ["app/b.py"] and sorted(lc["replaced"]) == ["ui/c.js", "ui/new.js"]
    assert (local / lc["backup"] / "files/ui/c.js").is_file()
    assert (local / "config.json").read_text() == '{"keep": true}'


def test_server_only_same_files_updates_without_asking(srv):
    up, local = srv
    for p in ("app/b.py", "ui/c.js", "ui/new.js"):
        src = up / p
        _w(local / p, src.read_bytes()) if p != "app/b.py" else _git(local, "checkout", "--", p)
    r = server.apply_launcher_self_update(restart=False)
    assert r["ok"], r
    assert (local / "ui/new.js").read_text() == "let n = 1;\n"
    assert _git(local, "status", "--porcelain", "--untracked-files=no") == ""


def test_server_discard(srv):
    _, local = srv
    r = server.apply_launcher_self_update(restart=False, local_policy="discard")
    assert r["ok"], r
    assert (local / "app/b.py").read_text() == "B = 1\n"
    assert "app/b.py" in r["local_changes"]["replaced"]


def test_server_bad_python_rolls_back_and_restores(srv):
    up, local = srv
    _w(up / "app/a.py", "def broken(:\n")
    _commit(up, "three")
    head0 = _git(local, "rev-parse", "HEAD")
    r = server.apply_launcher_self_update(restart=False, local_policy="keep")
    assert not r["ok"] and "syntax" in r["error"]
    assert _git(local, "rev-parse", "HEAD") == head0
    assert (local / "ui/c.js").read_text() == "let c = 'mine';\n"
    assert (local / "ui/new.js").read_text() == "let n = 'mine';\n"


def test_server_unrelated_history_installs_files_and_moves_head(tmp_path, monkeypatch):
    """A downloaded copy that was `git init`-ed has no shared history with upstream (Campton's case)."""
    up = tmp_path / "up"
    up.mkdir()
    _git(up, "init", "-q", "-b", "main")
    _w(up / "app/a.py", "A = 2\n")
    _w(up / "app/new.py", "NEW = 1\n")
    _w(up / ".gitignore", "workspace/\nconfig.json\n")
    _commit(up, "upstream")
    local = tmp_path / "dl"
    local.mkdir()
    _git(local, "init", "-q", "-b", "main")
    _w(local / "app/a.py", "A = 1\n")
    _w(local / ".gitignore", "workspace/\nconfig.json\n")
    _commit(local, "2.1")
    _w(local / "app/a.py", b"A = 2\r\n")      # already the new code, uncommitted
    _w(local / "app/new.py", "NEW = 1\n")     # untracked new file, same as upstream
    _w(local / "config.json", '{"keep": true}')
    _w(local / "workspace/user/user_sources.json", "{}")
    monkeypatch.setattr(server, "ROOT", local)
    monkeypatch.setattr(server.STATE, "save_config", lambda *a, **k: None)
    monkeypatch.setattr(server.STATE, "append_log", lambda *a, **k: None)
    monkeypatch.setattr(server, "_update_progress", lambda *a, **k: None)
    info = {"upstream": up.resolve().as_uri(), "branch": "main", "channel": "branch", "mode": "git", "local_sha": "", "remote_sha": "",
            "update_available": True, "protected_paths": sorted(server.PROTECTED_USER_PATHS), "feed": ""}
    monkeypatch.setattr(server, "check_launcher_update", lambda *a, **k: dict(info))
    r = server.apply_launcher_self_update(restart=False)
    assert r["ok"], r
    assert _git(local, "rev-parse", "HEAD") == _git(up, "rev-parse", "HEAD")
    assert _git(local, "status", "--porcelain", "--untracked-files=no") == ""
    assert (local / "config.json").read_text() == '{"keep": true}'
    assert (local / "workspace/user/user_sources.json").is_file()
    # the next update is a normal fast-forward
    _w(up / "app/a.py", "A = 3\n")
    _commit(up, "next")
    r = server.apply_launcher_self_update(restart=False)
    assert r["ok"], r
    assert (local / "app/a.py").read_text() == "A = 3\n"
