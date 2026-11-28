"""User-added sources survive updates, rollbacks and a lost or broken config.json (app/user_data.py)."""
from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

import updater
import user_data as ud

APP = Path(__file__).resolve().parents[1] / "app"
EXAMPLE = json.loads((APP / "config.example.json").read_text(encoding="utf-8"))


def _server_protected() -> set[str]:
    src = (APP / "server.py").read_text(encoding="utf-8")
    m = re.search(r"^PROTECTED_USER_PATHS = (\{[^}]*\})", src, re.M)
    return set(eval(m.group(1)))  # noqa: S307 - literal set from our own source


def _user_cfg() -> dict:
    cfg = json.loads(json.dumps(EXAMPLE))
    cfg["runtimes"].append({"id": "local_my_fork", "name": "My fork", "local": True, "repo_path": "D:/src/my-fork", "family": "victory"})
    cfg["runtimes"].append({"id": "megafork_custom", "name": "My MegaFork", "repo_path": "./workspace/megafork/x"})
    cfg["presets"]["my_tweak"] = {"label": "Mine", "env": {"VICTORY_FRAMEGEN": "1"}, "local": True}
    cfg["tracked_repos"].append({"repo": "Someone/their-fork", "tag": "Added by me"})
    cfg["local_scan_dirs"] = ["E:/Games/runtimes"]
    return cfg


def test_registry_holds_only_user_items():
    reg = ud.extract_user_items(_user_cfg(), EXAMPLE)
    assert [r["id"] for r in reg["runtimes"]] == ["local_my_fork", "megafork_custom"]
    assert list(reg["presets"]) == ["my_tweak"]
    assert [r["repo"] for r in reg["tracked_repos"]] == ["Someone/their-fork"]
    assert reg["local_scan_dirs"] == ["E:/Games/runtimes"]


def test_rehydrate_restores_missing_and_never_replaces():
    reg = ud.extract_user_items(_user_cfg(), EXAMPLE)
    fresh = json.loads(json.dumps(EXAMPLE))
    fresh["presets"]["my_tweak"] = {"label": "Edited later", "env": {}}
    restored = ud.rehydrate(fresh, reg)
    assert "runtime:local_my_fork" in restored and "repo:Someone/their-fork" in restored
    assert fresh["presets"]["my_tweak"]["label"] == "Edited later"  # existing entry kept as is
    assert fresh["local_scan_dirs"] == ["E:/Games/runtimes"]
    n = len(fresh["runtimes"])
    assert ud.rehydrate(fresh, reg) == [] and len(fresh["runtimes"]) == n  # idempotent
    # Nothing shipped is ever removed by a rehydrate.
    assert {r["id"] for r in EXAMPLE["runtimes"]} <= {r["id"] for r in fresh["runtimes"]}


def test_registry_file_round_trip(tmp_path):
    path = tmp_path / "workspace" / "user" / "user_sources.json"
    ud.save_registry(path, _user_cfg(), EXAMPLE)
    assert ud.load_registry(path)["runtimes"][0]["id"] == "local_my_fork"
    assert ud.load_registry(tmp_path / "missing.json") == {}


def test_broken_config_is_kept_aside_and_last_good_copy_used(tmp_path):
    cfg_p = tmp_path / "config.json"
    cfg_p.write_text(json.dumps(_user_cfg()), encoding="utf-8")
    ud.backup_before_save(cfg_p)
    cfg_p.write_text('{"runtimes": [ broken', encoding="utf-8")
    ud.backup_before_save(cfg_p)  # a broken file never overwrites the good backup
    cfg, note = ud.read_config_safely(cfg_p)
    assert cfg is not None and any(r["id"] == "local_my_fork" for r in cfg["runtimes"])
    assert "config.json.bak" in note
    aside = list(tmp_path.glob("config.corrupt-*.json"))
    assert aside and "broken" in aside[0].read_text(encoding="utf-8")


def test_broken_config_without_backup_starts_from_defaults(tmp_path):
    cfg_p = tmp_path / "config.json"
    cfg_p.write_text("[]", encoding="utf-8")
    cfg, note = ud.read_config_safely(cfg_p)
    assert cfg is None and "defaults" in note
    assert ud.read_config_safely(tmp_path / "nope.json") == (None, "missing")


def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, body in files.items():
            zf.writestr("ViceDeck-main/" + name, body)
    return buf.getvalue()


def test_zip_update_and_rollback_keep_user_data(tmp_path):
    protected = _server_protected()
    assert {"config.json", "config.json.bak", "workspace"} <= protected
    (tmp_path / "app").mkdir()
    (tmp_path / "ui").mkdir()
    (tmp_path / "app" / "server.py").write_text("V = 1\n", encoding="utf-8")
    (tmp_path / "ui" / "index.html").write_text("<html>1", encoding="utf-8")
    user_files = {
        "config.json": json.dumps(_user_cfg()),
        "config.json.bak": json.dumps(_user_cfg()),
        "workspace/user/user_sources.json": json.dumps(ud.extract_user_items(_user_cfg(), EXAMPLE)),
        "workspace/local/my-runtime/victory.exe": "MZ",
        "workspace/local/my_tweak.json": "{}",
    }
    for rel, body in user_files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    payload = _zip({"app/server.py": "V = 2\n", "ui/index.html": "<html>2", "config.json": "{}",
                    "config.json.bak": "{}", "workspace/user/user_sources.json": "{}"})
    assert updater.stage_and_apply_zip_update(payload, tmp_path, protected)["ok"]
    for rel, body in user_files.items():
        assert (tmp_path / rel).read_text(encoding="utf-8") == body, rel
    assert updater.rollback_last_update(tmp_path, protected)["ok"]
    for rel, body in user_files.items():
        assert (tmp_path / rel).read_text(encoding="utf-8") == body, rel


def test_user_files_are_gitignored():
    ignore = (APP.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
    for pat in ("config.json", "config.json.bak", "config.corrupt-*.json", "workspace/"):
        assert pat in ignore
