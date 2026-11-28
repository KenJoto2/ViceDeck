"""Tests for tools/build_release.py: the release ZIP is light, clean, and self-verifying."""
from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pytest

import build_release
import fresh_install_check

REPO_ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_PARTS = {"config.json", ".vicedeck.local.json", ".vicedeck.session", "chat_store.json", "approvals.json",
                   "update_state.json", ".update_pending.json", "workspace", "logs", ".git", "__pycache__", "dist",
                   ".update_backup", "desktop", "tests", "tools", ".github", "screenshots", "downloads", "pages-meta.json"}


@pytest.fixture(scope="module")
def release_zip(tmp_path_factory):
    out = tmp_path_factory.mktemp("dist")
    return build_release.build(out)


def test_release_zip_layout(release_zip):
    version = build_release.read_version()
    assert release_zip.name == f"ViceDeck-{version}.zip"
    with zipfile.ZipFile(release_zip) as zf:
        names = zf.namelist()
    assert all(n.startswith("ViceDeck/") for n in names)
    rels = {n[len("ViceDeck/"):] for n in names}
    for required in ("Launch-ViceDeck.bat", "README.md", "GUIDE.md", "LICENSE", "index.html", "app/server.py",
                     "app/launch.sh", "app/config.example.json", "ui/index.html", "ui/app.js", "docs/vicedeck-logo.png",
                     "release-manifest.json"):
        assert required in rels, required


def test_release_zip_has_no_ignored_or_user_files(release_zip):
    with zipfile.ZipFile(release_zip) as zf:
        for name in zf.namelist():
            parts = set(name.split("/")[1:])
            assert not (parts & FORBIDDEN_PARTS), name
            assert not name.endswith((".pyc", ".tmp", ".exe", ".zip"))


def test_manifest_hashes_match(release_zip):
    with zipfile.ZipFile(release_zip) as zf:
        manifest = json.loads(zf.read("ViceDeck/release-manifest.json"))
        assert manifest["version"] == build_release.read_version()
        listed = {entry["path"] for entry in manifest["files"]}
        actual = {n[len("ViceDeck/"):] for n in zf.namelist()} - {"release-manifest.json"}
        assert listed == actual
        for entry in manifest["files"]:
            data = zf.read("ViceDeck/" + entry["path"])
            assert hashlib.sha256(data).hexdigest() == entry["sha256"], entry["path"]
            assert len(data) == entry["size"]


def test_sidecar_checksum_matches(release_zip):
    sidecar = release_zip.with_name(release_zip.name + ".sha256").read_text(encoding="utf-8").split()
    assert sidecar[1] == release_zip.name
    assert sidecar[0] == hashlib.sha256(release_zip.read_bytes()).hexdigest()


def test_launcher_crlf_and_launch_sh_executable(release_zip):
    with zipfile.ZipFile(release_zip) as zf:
        bat = zf.read("ViceDeck/Launch-ViceDeck.bat")
        assert b"\r\n" in bat and bat.count(b"\n") == bat.count(b"\r\n")
        info = zf.getinfo("ViceDeck/app/launch.sh")
        assert (info.external_attr >> 16) & 0o111


def test_user_files_in_tree_are_never_packaged(tmp_path):
    root = tmp_path / "repo"
    for rel in build_release.INCLUDE_FILES + ["app/server.py", "ui/index.html", "ui/app.js"]:
        src = REPO_ROOT / rel
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    # Simulate a used install: user state, caches and Pages build output lying around.
    (root / "config.json").write_text("{}", encoding="utf-8")
    (root / "app" / "__pycache__").mkdir()
    (root / "app" / "__pycache__" / "server.cpython-312.pyc").write_bytes(b"x")
    (root / "ui" / "downloads").mkdir()
    (root / "ui" / "downloads" / "ViceDeck-Standalone.zip").write_bytes(b"x")
    (root / "ui" / "pages-meta.json").write_text("{}", encoding="utf-8")
    (root / "ui" / "notes.tmp").write_text("x", encoding="utf-8")
    files = build_release.collect_files(root)
    assert "config.json" not in files
    assert not any("__pycache__" in f or "downloads" in f or f.endswith((".tmp", "pages-meta.json")) for f in files)
    assert "ui/app.js" in files


def test_fresh_install_helpers(tmp_path):
    base = tmp_path / "x"
    (base / "ViceDeck-main" / "app").mkdir(parents=True)
    (base / "ViceDeck-main" / "app" / "server.py").write_text("", encoding="utf-8")
    assert fresh_install_check.find_root(base) == base / "ViceDeck-main"
    parser = fresh_install_check.AssetParser()
    parser.feed('<link rel="stylesheet" href="styles.css"><script src="app.js?v=1"></script>'
                '<img src="https://example.com/x.png"><img src="assets/a.png"><a href="b.html">b</a>')
    assert parser.assets == ["styles.css", "app.js", "assets/a.png"]


@pytest.mark.slow
def test_fresh_install_of_release_zip(release_zip):
    """End-to-end: extract the release zip, boot the server, exercise the API, shut down."""
    assert fresh_install_check.check_archive(release_zip)
