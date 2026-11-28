"""Settings each runtime really reads (app/runtime_caps.py) and the shipped-content migration."""
from __future__ import annotations

import json
import re
from pathlib import Path

import runtime_caps as rc
import user_data as ud

APP = Path(__file__).resolve().parents[1] / "app"
EXAMPLE = json.loads((APP / "config.example.json").read_text(encoding="utf-8"))
LEGACY = json.loads((APP / "legacy_defaults.json").read_text(encoding="utf-8"))


def _server_dict(name: str) -> dict[str, str]:
    src = (APP / "server.py").read_text(encoding="utf-8")
    m = re.search(rf"^{name}: dict\[str, str\] = (\{{.*?\n\}})", src, re.M | re.S)
    return eval(m.group(1))  # noqa: S307 - literal dict from our own source


VD_MAP = _server_dict("VD_TO_UPSTREAM")
DERIVED = _server_dict("DERIVED_SETTINGS")
ALL_READ = set().union(*rc.load()["runtimes"].values())


def _read_somewhere(key: str) -> bool:
    name = rc.setting_name(key, VD_MAP)
    return not name or name in ALL_READ or DERIVED.get(key, "") in ALL_READ


def test_every_shipped_preset_and_mod_setting_is_read_by_some_runtime():
    dead = []
    for pid, p in EXAMPLE["presets"].items():
        dead += [f"preset {pid}: {k}" for k in p.get("env", {}) if not _read_somewhere(k)]
    for sec in ("mods", "mods_warehouse"):
        for m in EXAMPLE.get(sec, []):
            dead_keys = [k for k in (m.get("env_overrides") or {}) if not _read_somewhere(k)]
            if dead_keys and m.get("runtime_support") == "none_known":
                assert "No current runtime reads" in m["description"], m["id"]  # says so plainly
                continue
            dead += [f"{sec} {m['id']}: {k}" for k in dead_keys]
    assert not dead, dead


def test_shipped_runtimes_have_a_settings_list_where_source_was_readable():
    known = {r["id"]: rc.reads_for(r)[1] is not None for r in EXAMPLE["runtimes"] if not r.get("retired")}
    for rid in ("nvidia_rtx_prebuilt", "victory_core", "klbf_lab_amd", "hydra_megafork", "project_mandy"):
        assert known[rid], rid


def test_reach_report_lists_ignored_settings():
    rt = {"upstream": "https://github.com/PastiiJay/klbf-lab"}
    rep = rc.reach_report({"VD_RENDER_SCALE": "0.5", "VD_CARD_BUFFERS_MB": "1024", "VD_FPS_CAP": "60",
                           "VD_GAME_DIR": "x", "VD_MP_ENABLED": "1"}, rt, VD_MAP, DERIVED)
    assert rep["known"] and rep["runtime"] == "pastiijay/klbf-lab"
    assert "VD_CARD_BUFFERS_MB" in rep["used"]
    assert {i["key"] for i in rep["ignored"]} == {"VD_RENDER_SCALE", "VD_FPS_CAP"}  # internal keys never reported
    assert "do nothing" in rc.summary_line(rep)


def test_derived_names_count_as_read():
    rt = {"upstream": "trustno1-coder/VIctory-NVIDIA"}
    rep = rc.reach_report({"VD_FPS_CAP": "60", "VD_TEXTURE_STREAMING_MB": "4096"}, rt, VD_MAP, DERIVED)
    assert rep["used"] == ["VD_FPS_CAP", "VD_TEXTURE_STREAMING_MB"] and not rep["ignored"]


def test_unknown_runtime_passes_everything():
    rep = rc.reach_report({"VD_RENDER_SCALE": "0.5"}, {"upstream": "someone/new-fork", "local": True}, VD_MAP, DERIVED)
    assert rep["known"] is False and "passed as-is" in rc.summary_line(rep)


def test_legacy_values_update_only_unedited_items():
    old_cfg = json.loads(json.dumps(EXAMPLE))
    for pid, old in LEGACY["presets"].items():
        old_cfg["presets"][pid]["env"] = json.loads(json.dumps(old["env"]))
    edited = next(iter(LEGACY["presets"]))
    old_cfg["presets"][edited]["env"]["VD_RENDER_SCALE"] = "0.9"  # the user tuned this one
    mods = {m["id"]: m for m in old_cfg["mods"]}
    for mid, old in LEGACY["mods"].items():
        mods[mid].update(json.loads(json.dumps(old)))
    del old_cfg["presets"]["cross_low_latency"]  # a removed item stays removed
    assert ud.migrate_shipped_content(old_cfg, EXAMPLE, LEGACY)
    for pid in LEGACY["presets"]:
        if pid == edited:
            assert old_cfg["presets"][pid]["env"]["VD_RENDER_SCALE"] == "0.9"
            assert "VD_LEVELS_MAX_DIM" in old_cfg["presets"][pid]["env"]
        else:
            assert old_cfg["presets"][pid]["env"] == EXAMPLE["presets"][pid]["env"]
    assert mods["nvidia_vram_guard"]["env_overrides"] == {m["id"]: m for m in EXAMPLE["mods"]}["nvidia_vram_guard"]["env_overrides"]
    assert "cross_low_latency" not in old_cfg["presets"]
    assert not ud.migrate_shipped_content(old_cfg, EXAMPLE, LEGACY)  # idempotent
