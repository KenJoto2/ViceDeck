"""Upscaler / frame generation helpers: FidelityFX folder detection, VRAM tiers, adapter env overrides."""
from __future__ import annotations

import gpu_features as gf
import runtime_adapters as ra
import user_data

ADAPTERS = ra.load()["adapters"]


def _sdk(tmp_path, sub="Kits/FidelityFX/signedbin", framegen=True):
    d = tmp_path / sub
    d.mkdir(parents=True)
    (d / gf.FFX_LOADER).write_bytes(b"x")
    if framegen:
        (d / gf.FFX_FILES[1]).write_bytes(b"x")
    return d


def test_find_ffx_dir_accepts_sdk_root_and_signedbin(tmp_path):
    d = _sdk(tmp_path)
    root = gf.find_ffx_dir(str(tmp_path))
    assert root["ok"] and root["dir"] == str(d.resolve()) and root["framegen"]
    assert gf.find_ffx_dir(f'"{d}"')["dir"] == str(d.resolve())  # pasted with quotes
    assert gf.find_ffx_dir(str(d / gf.FFX_LOADER))["ok"]  # the DLL itself


def test_find_ffx_dir_upscaling_only_and_errors(tmp_path):
    _sdk(tmp_path, "fidelityfx", framegen=False)
    r = gf.find_ffx_dir(tmp_path)
    assert r["ok"] and not r["framegen"]
    assert gf.find_ffx_dir("")["error"] == "No folder set."
    assert gf.find_ffx_dir(tmp_path / "nope")["error"] == "Folder not found."
    empty = tmp_path / "empty"
    empty.mkdir()
    assert not gf.find_ffx_dir(empty)["ok"]


def test_vram_tiers():
    assert gf.vram_tier(6144)["texture_budget_mb"] == 2560
    assert gf.vram_tier(8192)["tier"] == "8gb" and gf.vram_tier(8192)["texture_budget_mb"] == 4096
    assert gf.vram_tier(12288)["texture_budget_mb"] == 6144
    big = gf.vram_tier(16376)
    assert big["tier"] == "16gb" and big["texture_budget_mb"] is None
    assert gf.vram_tier(None)["tier"] == "" and gf.vram_tier("bad")["tier"] == ""


def test_env_overrides_stay_out_of_the_command():
    ad = ADAPTERS["trustno1-coder/victory-nvidia"]
    ov = {"texture_budget_mb": "4096", "dlss": "quality"}
    assert ra.override_env(ad, ov) == {"VICTORY_TEXTURE_BUDGET_MB": "4096"}
    cmd = ra.native_command(ad, {"{runtime_exe}": "v.exe", "{game_exe}": "g.exe"}, ov)
    assert cmd == ["v.exe", "play", "--dlss", "quality", "g.exe"]
    assert ra.override_env(ad, {"texture_budget_mb": 100}) == {}  # below min
    # trustno1 clears VICTORY_*: the budget goes through --set, the FidelityFX folder is kept as env
    env, args, _ = ra.native_env(ad, {"VICTORY_TEXTURE_BUDGET_MB": "4096", "VICTORY_FIDELITYFX_DIR": "C:/ffx"})
    assert env == {"VICTORY_FIDELITYFX_DIR": "C:/ffx"} and args == ["--set", "VICTORY_TEXTURE_BUDGET_MB=4096"]
    klbf = ADAPTERS["pastiijay/klbf-lab"]
    assert ra.override_env(klbf, {"framegen": True, "ffx_simple": True}) == {"VICTORY_FRAMEGEN": "1", "VICTORY_FFX_SIMPLE": "1"}


def test_ffx_required_only_for_klbf_series_s():
    klbf = ADAPTERS["pastiijay/klbf-lab"]
    assert ra.ffx_required(klbf, {})
    assert not ra.ffx_required(klbf, {"console": "series-x"})
    assert ra.ffx_required(klbf, {"console": "series-s"})
    assert not ra.ffx_required(klbf, {"ffx_simple": True})
    assert not ra.ffx_required(ADAPTERS["trustno1-coder/victory-nvidia"], {})
    assert not ra.ffx_required(None, {})


def test_ffx_dir_survives_lost_config():
    reg = user_data.extract_user_items({"ffx_dir": "D:/AMD/signedbin"}, {})
    assert reg["ffx_dir"] == "D:/AMD/signedbin"
    cfg: dict = {}
    assert "ffx_dir:D:/AMD/signedbin" in user_data.rehydrate(cfg, reg)
    assert cfg["ffx_dir"] == "D:/AMD/signedbin"
    keep = {"ffx_dir": "E:/mine"}
    user_data.rehydrate(keep, reg)
    assert keep["ffx_dir"] == "E:/mine"  # never replaces


def test_find_game_exes_is_bounded_and_case_insensitive(tmp_path):
    import setup_guide
    deep = tmp_path / "SteamLibrary" / "steamapps" / "common" / "Miami Simulator"
    deep.mkdir(parents=True)
    (deep / "Game_Scarlett_Master.EXE").write_bytes(b"MZ")
    (tmp_path / "other.exe").write_bytes(b"MZ")
    hits = setup_guide.find_game_exes([tmp_path, tmp_path / "missing"])
    assert [h.lower() for h in hits] == [str(deep / "Game_Scarlett_Master.EXE").lower()]
    assert setup_guide.find_game_exes([tmp_path], max_depth=1) == []
    assert setup_guide.GPU_HINT_NAMES and all(setup_guide.gpu_vendor(n) == v for v, n in setup_guide.GPU_HINT_NAMES.items())
