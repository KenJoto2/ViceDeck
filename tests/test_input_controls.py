"""Auto Controls: keyboard, mouse and controller together. Every setting it adds must be one the runtime's
source reads (no placebo), and engines it can't change must say so."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import input_controls as ic
import runtime_adapters as ra
import runtime_caps as rc
import server  # noqa: E402  (tests/conftest.py puts app/ on sys.path)
import user_data

APP = Path(__file__).resolve().parents[1] / "app"
EXAMPLE = json.loads((APP / "config.example.json").read_text(encoding="utf-8"))
LEGACY = json.loads((APP / "legacy_defaults.json").read_text(encoding="utf-8"))
CAPS = rc.load()["runtimes"]
PREFIX = "VICTORY_"


def _mod(cfg):
    return next(m for m in cfg["mods"] if m.get("builtin") == ic.MOD_KEY)


def test_every_added_setting_is_read_by_that_runtime():
    caps = {k.lower(): set(v) for k, v in CAPS.items()}
    for slug, p in ic.PROFILES.items():
        for name in p["env"]:
            assert name.startswith(PREFIX) and name[len(PREFIX):] in caps[slug], (slug, name)
        assert p["status"] in ("adds", "default", "keyboard_until_pad")
        assert (p["status"] == "adds") == bool(p["env"]), slug  # "adds" only when it really adds something


def test_profiles_cover_every_adapter():
    # A new engine adapter must get an input profile (or be knowingly left out), so the card never guesses.
    missing = set(ra.load()["adapters"]) - set(ic.PROFILES) - {"stellarr-studio/kelvaroq"}
    assert not missing, missing


def test_hydra_gets_gta_keyboard_and_mouse_look():
    rt = {"upstream": "https://github.com/ToLIManl/VIctory-Hydra"}
    assert ic.auto_env(rt) == {"VICTORY_KBM_GTA": "1"}
    s = ic.summary({**rt, "name": "Hydra (VIctory fork)"})
    assert s["status"] == "adds" and s["env"] and "F2" in s["text"] and s["chip"].endswith("Hydra")


def test_engines_that_already_merge_add_nothing():
    for up in ("trustno1-coder/VIctory-NVIDIA", "fxceless/victory-fork", "Androtim/MiniVI", "xcl-dev/xcl", "ProjectLeonida/mandy"):
        s = ic.summary({"upstream": up})
        assert s["status"] == "default" and s["env"] == {}, up


def test_engines_it_cannot_change_say_so():
    s = ic.summary({"upstream": "Marvisak/VIctory", "name": "VIctory"})
    assert s["status"] == "keyboard_until_pad" and "No setting changes this" in s["text"]
    klbf = ic.summary({"upstream": "PastiiJay/klbf-lab"}, handoff="KLBF Lab")
    assert klbf["status"] == "handoff" and klbf["env"] == {} and "own launcher" in klbf["text"]
    assert ic.summary({"upstream": "someone/new-fork"})["status"] == "unknown"
    assert ic.auto_env({"upstream": "someone/new-fork"}) == {}


def test_shipped_mod_is_on_by_default_and_sets_no_dead_settings():
    m = _mod(EXAMPLE)
    assert m["enabled"] and m["env_overrides"] == {} and m["config_fields"] == []
    assert ic.enabled(EXAMPLE)
    off = json.loads(json.dumps(EXAMPLE))
    _mod(off)["enabled"] = False
    assert not ic.enabled(off)
    assert not ic.enabled({**EXAMPLE, "master_mods_enabled": False})
    assert json.loads((APP.parent / "ui" / "config.example.json").read_text(encoding="utf-8")) == EXAMPLE


@pytest.mark.parametrize("desc", [
    "Routes foreground mouse look cleanly with WASD / Enter keybindings while preventing spin when unfocused or alt-tabbed.",
    "Routes foreground mouse look cleanly with WASD / Enter keybindings while preventing spin when unfocused or alt-tabbed. No current runtime reads its setting(s); kept for forks that add them.",
])
def test_old_kbm_mouse_camera_mod_becomes_auto_controls(desc):
    old = {"id": "kbm_mouse_camera", "name": "KBM + Mouse Camera", "version": "v1.4", "enabled": True,
           "description": desc, "update_note": "Up to date",
           "env_overrides": {"VD_MOUSE_CAMERA": "1", "VD_SHOW_AFTER": "1"},
           "config_fields": [{"key": "VD_MOUSE_CAMERA", "label": "Foreground Mouse Capture", "type": "select", "options": ["1", "0"], "value": "1"},
                             {"key": "VD_SHOW_AFTER", "label": "Auto-Show Game Window", "type": "select", "options": ["1", "0"], "value": "1"}]}
    cfg = {"mods": [old]}
    assert user_data.migrate_shipped_content(cfg, EXAMPLE, LEGACY)
    m = cfg["mods"][0]
    assert m["builtin"] == ic.MOD_KEY and m["env_overrides"] == {} and m["config_fields"] == []
    assert m["name"] == _mod(EXAMPLE)["name"] and m["enabled"] is True
    assert ic.enabled(cfg)


def test_user_edits_to_the_old_mod_are_kept():
    cfg = {"mods": [{"id": "kbm_mouse_camera", "name": "My mouse mod", "enabled": False, "description": "mine",
                     "env_overrides": {"VD_MOUSE_CAMERA": "0"}}]}
    user_data.migrate_shipped_content(cfg, EXAMPLE, LEGACY)
    m = cfg["mods"][0]
    assert m["name"] == "My mouse mod" and m["description"] == "mine" and m["env_overrides"] == {"VD_MOUSE_CAMERA": "0"}
    assert m["enabled"] is False and not ic.enabled(cfg)


def test_mnk_flag_goes_through_set_for_victory_nvidia():
    ad = ra.load()["adapters"]["trustno1-coder/victory-nvidia"]
    env, args, dropped = ra.native_env(ad, ra.override_env(ad, {"mnk": True}))
    assert args == ["--set", "VICTORY_MNK=1"] and not env and not dropped
    hyd = ra.load()["adapters"]["tolimanl/victory-hydra"]
    assert ra.override_env(hyd, {"mouse_sens": "1.5", "mouse_invert_y": True}) == {"VICTORY_MOUSE_SENS": "1.5", "VICTORY_MOUSE_INVERT_Y": "1"}
    assert ra.override_env(hyd, {"mouse_sens": "9"}) == {}  # only listed speeds


@pytest.fixture
def hydra(monkeypatch, tmp_path: Path):
    cfg = json.loads(json.dumps(EXAMPLE))
    cfg["active_runtime"] = "hydra_megafork"
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr(server, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(server, "USER_SOURCES_PATH", tmp_path / "workspace" / "user" / "user_sources.json")
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server.STATE, "config", server.STATE._load_config())
    monkeypatch.setattr(server.STATE, "snapshot", lambda: {})
    return server.STATE.config


def test_play_on_hydra_turns_on_mouse_look(hydra):
    spec = server.build_launch_spec({})
    assert spec["proc_env"].get("VICTORY_KBM_GTA") == "1"
    assert server.build_launch_spec({"safe_mode": True})["proc_env"].get("VICTORY_KBM_GTA") != "1"


def test_play_without_the_mod_adds_nothing(hydra, monkeypatch):
    monkeypatch.delenv("VICTORY_KBM_GTA", raising=False)
    _mod(hydra)["enabled"] = False
    assert "VICTORY_KBM_GTA" not in server.build_launch_spec({})["proc_env"]


def test_play_custom_mode_also_gets_it(hydra):
    hydra["runtime_launch_modes"] = {"hydra_megafork": "custom"}
    assert server.build_launch_spec({})["proc_env"].get("VICTORY_KBM_GTA") == "1"
