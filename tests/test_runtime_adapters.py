"""Runtime adapters: native starts match the author's direct start, and only supported overrides are added."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import runtime_adapters as ra

APP = Path(__file__).resolve().parents[1] / "app"
EXAMPLE = json.loads((APP / "config.example.json").read_text(encoding="utf-8"))
ADAPTERS = ra.load()["adapters"]
SUBS = {"{runtime_exe}": "C:/rt/victory.exe", "{game_exe}": "D:/Game/game_scarlett_master.exe", "{game_dir}": "D:/Game", "{console_profile}": "series-s"}

# How each author documents starting the game directly (README / CLI source, 28 Nov 2026).
DIRECT = {
    "trustno1-coder/victory-nvidia": ["C:/rt/victory.exe", "play", "D:/Game/game_scarlett_master.exe"],
    "fxceless/victory-fork": ["C:/rt/victory.exe", "play", "D:/Game/game_scarlett_master.exe"],
    "marvisak/victory": ["C:/rt/victory.exe", "run", "D:/Game/game_scarlett_master.exe", "--execute"],
    "pastiijay/klbf-lab": ["C:/rt/victory.exe", "run", "--console", "series-s", "D:/Game/game_scarlett_master.exe", "--execute"],
    "tolimanl/victory-hydra": ["C:/rt/victory.exe", "run", "D:/Game/game_scarlett_master.exe", "--execute"],
    "xcl-dev/xcl": ["C:/rt/victory.exe", "run", "D:/Game"],
    "doubleghosty/cool_fox": ["C:/rt/victory.exe", "run", "D:/Game/game_scarlett_master.exe", "--console", "series-x", "--execute"],
    "androtim/minivi": ["C:/rt/victory.exe", "run", "D:/Game/game_scarlett_master.exe", "--execute", "--console", "series-s"],
}


@pytest.mark.parametrize("slug", sorted(ADAPTERS))
def test_native_start_adds_nothing_by_default(slug):
    ad = ADAPTERS[slug]
    assert ad["native"][0] == "{runtime_exe}" and any("{game" in t for t in ad["native"])
    cmd = ra.native_command(ad, SUBS)
    assert cmd == [SUBS.get(t, t) for t in ad["native"]]  # exactly the author's start, no extra flags
    env, args, dropped = ra.native_env(ad, {})
    assert env == {} and args == [] and dropped == []
    if slug in DIRECT:
        assert cmd == DIRECT[slug]
    for key, spec in (ad.get("flags") or {}).items():
        assert (spec.get("arg", "").startswith("--") or spec.get("env", "").startswith("VICTORY_")) and spec.get("label"), key
        assert spec.get("group") in ra.load()["groups"], key


def test_shipped_runtimes_have_native_adapters():
    by_id = {r["id"]: r for r in EXAMPLE["runtimes"]}
    for rid in ("nvidia_rtx_prebuilt", "victory_core", "klbf_lab_amd", "hydra_megafork", "nvidia_megafork_release"):
        assert ra.adapter_for(by_id[rid]) is not None, rid
        assert ra.launch_mode(by_id[rid], {}) == "native"
    assert ra.launch_mode(by_id["nvidia_rtx_prebuilt"], {"runtime_launch_modes": {"nvidia_rtx_prebuilt": "custom"}}) == "custom"
    unknown = {"id": "local_x", "upstream": "someone/new-fork"}
    assert ra.adapter_for(unknown) is None and ra.launch_mode(unknown, {"runtime_launch_modes": {"local_x": "native"}}) == "custom"


def test_play_overrides_and_env_go_through_flags():
    ad = ADAPTERS["trustno1-coder/victory-nvidia"]
    ov = {"series_s": True, "dlss": "balanced", "fps": "60", "res": "8k", "framegen": "", "bogus": 1}
    assert ra.clean_overrides(ad, ov) == {"series_s": True, "dlss": "balanced", "fps": 60}
    env, args, dropped = ra.native_env(ad, {"VICTORY_SKIP_PIPELINES": "00aa00aa00aa00aa", "VICTORY_CACHE_DIR": "C:/c"})
    assert env == {"VICTORY_CACHE_DIR": "C:/c"} and args == ["--set", "VICTORY_SKIP_PIPELINES=00aa00aa00aa00aa"] and not dropped
    cmd = ra.native_command(ad, SUBS, ov, args)
    assert cmd[:2] == ["C:/rt/victory.exe", "play"] and cmd[-1] == SUBS["{game_exe}"]
    assert cmd[2:-1] == ["--series-s", "--dlss", "balanced", "--fps", "60", "--set", "VICTORY_SKIP_PIPELINES=00aa00aa00aa00aa"]


def test_runtime_without_set_flag_reports_what_it_drops():
    ad = {"env": "clears", "kept_env": ["VICTORY_HOME"], "set_flag": ""}
    env, args, dropped = ra.native_env(ad, {"VICTORY_SKIP_PIPELINES": "x", "VICTORY_HOME": "h"})
    assert env == {"VICTORY_HOME": "h"} and args == [] and dropped == ["VICTORY_SKIP_PIPELINES"]


def test_run_family_console_override_keeps_execute_last():
    ad = ADAPTERS["marvisak/victory"]
    cmd = ra.native_command(ad, SUBS, {"console": "series-s"})
    assert cmd == ["C:/rt/victory.exe", "run", "--console", "series-s", SUBS["{game_exe}"], "--execute"]
    klbf = ra.native_command(ADAPTERS["pastiijay/klbf-lab"], SUBS, {"console": "series-x"})
    assert klbf.count("--console") == 1 and klbf[klbf.index("--console") + 1] == "series-x" and klbf[-1] == "--execute"
    env, args, _ = ra.native_env(ad, {"VICTORY_SKIP_PIPELINES": "x"})
    assert env == {"VICTORY_SKIP_PIPELINES": "x"} and args == []  # inheriting runtimes read the environment


def test_describe_is_plain():
    assert "author's own settings" in ra.describe(ADAPTERS["trustno1-coder/victory-nvidia"], "native")
    assert "not yet confirmed" in ra.describe(ADAPTERS["xcl-dev/xcl"], "native")
    assert "preset" in ra.describe(None, "custom")
