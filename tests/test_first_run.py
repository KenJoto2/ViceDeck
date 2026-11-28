"""First run -> Play: an install that already points at a real game exe skips the setup wizard,
and presets the user added (e.g. restored from an older ViceDeck) survive in the user registry."""
from __future__ import annotations

import json
from pathlib import Path

import server  # noqa: E402  (tests/conftest.py puts app/ on sys.path)
import user_data


def _boot(monkeypatch, tmp_path: Path, cfg: dict) -> dict:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr(server, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(server, "USER_SOURCES_PATH", tmp_path / "workspace" / "user" / "user_sources.json")
    monkeypatch.setattr(server, "ROOT", tmp_path)
    return server.STATE._load_config()


def test_setup_marked_done_when_game_exe_exists(monkeypatch, tmp_path: Path) -> None:
    exe = tmp_path / "game" / "MiamiSimulator.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    cfg = _boot(monkeypatch, tmp_path, {"setup_completed": False, "game": {"exe": str(exe)}})
    assert cfg["setup_completed"] is True


def test_setup_wizard_still_shows_without_a_game(monkeypatch, tmp_path: Path) -> None:
    cfg = _boot(monkeypatch, tmp_path, {"setup_completed": False, "game": {"exe": str(tmp_path / "missing.exe")}})
    assert cfg["setup_completed"] is False


def test_user_presets_are_mirrored_to_registry(monkeypatch, tmp_path: Path) -> None:
    preset = {"label": "RTX 3070 8GB Speed (restored)", "console": "series-s", "env": {"VICTORY_RENDER_SCALE": "0.5"}}
    _boot(monkeypatch, tmp_path, {"setup_completed": True, "presets": {"rtx3070_8gb_speed": preset}})
    reg = user_data.load_registry(server.USER_SOURCES_PATH)
    assert reg["presets"]["rtx3070_8gb_speed"]["env"]["VICTORY_RENDER_SCALE"] == "0.5"
