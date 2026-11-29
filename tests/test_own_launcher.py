"""KLBF Lab v26.11.9+ starts only from its own launcher: PLAY must open KLBF Lab.exe, never victory.exe directly,
and nothing ViceDeck sets may look like it reaches the game."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import runtime_adapters as ra
import server  # noqa: E402  (tests/conftest.py puts app/ on sys.path)
import setup_guide

APP = Path(__file__).resolve().parents[1] / "app"
KLBF = ra.load()["adapters"]["pastiijay/klbf-lab"]


def test_klbf_adapter_declares_its_own_launcher():
    own = ra.own_launcher(KLBF)
    assert own and own["exe"] == ["KLBF Lab.exe"] and own.get("missing")
    assert "own launcher" in ra.describe(KLBF, "native")


def test_only_exe_launchers_are_accepted():
    assert ra.own_launcher({"own_launcher": {"exe": ["KLBF Lab.cmd"]}}) is None  # never run .cmd/.bat shims
    assert ra.own_launcher({"own_launcher": {"exe": "Lab.exe"}})["exe"] == ["Lab.exe"]
    assert ra.own_launcher({}) is None and ra.own_launcher(None) is None


def test_other_adapters_have_no_own_launcher():
    # Only runtimes whose author enforces it get the hand-off; everything else keeps its native start.
    assert [s for s, a in ra.load()["adapters"].items() if ra.own_launcher(a)] == ["pastiijay/klbf-lab"]


def test_find_own_launcher_in_the_release_folder(tmp_path):
    rel = tmp_path / "release-bin" / "KLBF Lab"
    rel.mkdir(parents=True)
    (rel / "victory.exe").write_bytes(b"MZ")
    assert ra.find_own_launcher(KLBF, [tmp_path]) is None
    (rel / "KLBF Lab.exe").write_bytes(b"MZ")
    assert ra.find_own_launcher(KLBF, [tmp_path / "missing", tmp_path]) == rel / "KLBF Lab.exe"
    assert ra.handoff_command(rel / "KLBF Lab.exe") == [str(rel / "KLBF Lab.exe")]


def test_custom_mode_is_never_used_for_klbf():
    rt = {"id": "klbf_lab_amd", "upstream": "PastiiJay/klbf-lab"}
    assert ra.launch_mode(rt, {"runtime_launch_modes": {"klbf_lab_amd": "custom"}}) == "native"
    other = {"id": "core", "upstream": "Marvisak/VIctory"}
    assert ra.launch_mode(other, {"runtime_launch_modes": {"core": "custom"}}) == "custom"


@pytest.fixture
def klbf(monkeypatch, tmp_path: Path):
    cfg = json.loads((APP / "config.example.json").read_text(encoding="utf-8"))
    cfg["active_runtime"] = "klbf_lab_amd"
    cfg["runtime_launch_modes"] = {"klbf_lab_amd": "custom"}  # an old choice must not bring back the direct start
    cfg["runtime_overrides"] = {"klbf_lab_amd": {"framegen": True}}
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr(server, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(server, "USER_SOURCES_PATH", tmp_path / "workspace" / "user" / "user_sources.json")
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server.STATE, "config", server.STATE._load_config())
    monkeypatch.setattr(server.STATE, "snapshot", lambda: {})
    rel = tmp_path / "workspace" / "runtimes" / "klbf_lab_amd" / "release-bin" / "KLBF Lab"
    rel.mkdir(parents=True)
    (rel / "victory.exe").write_bytes(b"MZ")
    return rel


def test_play_opens_klbf_lab_exe_not_victory(klbf):
    (klbf / "KLBF Lab.exe").write_bytes(b"MZ")
    spec = server.build_launch_spec({})
    assert spec["ok"] and spec["handoff"]
    assert spec["cmd"] == [str(klbf / "KLBF Lab.exe")]  # no game exe, no --console, no --execute
    assert Path(spec["cwd"]) == klbf
    assert spec["eff_env"] == {} and spec["active_mods"] == []
    assert not any(k.startswith("VICTORY_") and k not in os.environ for k in spec["proc_env"])
    assert any("not used" in w for w in spec["warnings"])  # the saved frame generation override is called out


def test_missing_launcher_refuses_instead_of_starting_victory(klbf):
    spec = server.build_launch_spec({})
    assert not spec["ok"] and spec["needs_runtime"] and spec["cmd"] == []
    assert "KLBF Lab.exe" in spec["error"]


def test_graphics_page_shows_no_live_overrides(klbf):
    (klbf / "KLBF Lab.exe").write_bytes(b"MZ")
    info = server.runtime_launch_info("klbf_lab_amd")
    assert info["mode"] == "native" and info["has_custom"] is False
    assert info["flags"] == {} and info["overrides"] == {} and info["quick_presets"] == []
    assert info["handoff"]["found"] and info["handoff"]["exe"] == "KLBF Lab.exe"
    res = server.set_runtime_launch("klbf_lab_amd", mode="custom")
    assert not res["ok"] and "own launcher" in res["error"]


def test_bench_and_fsr_are_left_to_its_launcher(klbf):
    assert server.runtime_bench_info(server.STATE.get_runtime())["available"] is False
    assert not server.start_runtime_bench(300)["ok"]
    g = server.gpu_features_info("klbf_lab_amd")
    assert g["handoff"] and g["ffx"]["need"] == "" and g["suggest"] == {}
    reach = server.settings_reach(rt=server.STATE.get_runtime())
    assert reach["handoff"] and all(v is False for v in reach["controls"].values())
    assert "switch to Custom" not in reach["summary"]


def test_play_ready_needs_the_launcher_not_a_game_exe(klbf):
    rt = server.STATE.get_runtime()
    pr = server._play_readiness(server.STATE.config, rt)
    assert [m["id"] for m in pr["missing"]] == ["runtime_bin"]
    (klbf / "KLBF Lab.exe").write_bytes(b"MZ")
    assert server._play_readiness(server.STATE.config, rt)["ready"]


def test_setup_wizard_marks_it_as_opening_its_own_launcher():
    rts = [{"id": "klbf_lab_amd", "vendor": "amd", "own_launcher": "KLBF Lab.exe"}, {"id": "nv", "vendor": "nvidia"}]
    flat = {r["id"]: r for f in setup_guide.runtime_choices(rts)["families"] for r in f["runtimes"]}
    assert flat["klbf_lab_amd"]["own_launcher"] == "KLBF Lab.exe" and flat["nv"]["own_launcher"] == ""


def test_play_hands_off_without_tracking_a_session(klbf, monkeypatch):
    # KLBF Lab.exe starts PowerShell and exits at once: a tracked session would end in a 1 s "crash" or history row.
    (klbf / "KLBF Lab.exe").write_bytes(b"MZ")
    started = []
    monkeypatch.setattr(server.subprocess, "Popen", lambda cmd, **kw: started.append((cmd, kw)))
    monkeypatch.setattr(server, "backup_saves_before_play", lambda: (_ for _ in ()).throw(AssertionError("no session")))
    res = server.launch_game({})
    assert res["ok"] and res["handoff"] and "own launcher" in res["message"]
    assert started and started[0][0] == [str(klbf / "KLBF Lab.exe")] and Path(started[0][1]["cwd"]) == klbf
    assert server.STATE.game_proc is None or server.STATE.game_proc.poll() is not None
