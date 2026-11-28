"""Unit tests for app/setup_guide.py (setup wizard helpers)."""
from __future__ import annotations

from pathlib import Path

import setup_guide

PRESETS = {k: {"label": k.upper()} for k in ("nvidia_8gb_speed", "nvidia_12gb_quality", "amd_rdna3_speed", "amd_8gb_rdna2_balanced", "cross_low_latency")}


def test_assess_empty_and_missing(tmp_path: Path) -> None:
    assert setup_guide.assess_game_exe("", tmp_path)["level"] == "error"
    r = setup_guide.assess_game_exe(str(tmp_path / "nope" / "game.exe"), tmp_path)
    assert not r["ok"] and "does not exist" in r["message"]


def test_assess_folder_suggests_exes(tmp_path: Path) -> None:
    (tmp_path / "MiamiSimulator.exe").write_bytes(b"x" * 10)
    (tmp_path / "setup.exe").write_bytes(b"x")
    (tmp_path / "readme.txt").write_text("hi")
    r = setup_guide.assess_game_exe(str(tmp_path), tmp_path)
    assert not r["ok"] and "folder" in r["message"]
    assert [Path(s).name for s in r["suggestions"]] == ["MiamiSimulator.exe"]


def test_assess_missing_file_in_existing_folder(tmp_path: Path) -> None:
    (tmp_path / "Game.exe").write_bytes(b"x")
    r = setup_guide.assess_game_exe(str(tmp_path / "Gmae.exe"), tmp_path)
    assert not r["ok"] and "check the file name" in r["message"]
    assert [Path(s).name for s in r["suggestions"]] == ["Game.exe"]


def test_assess_found_ok_and_warnings(tmp_path: Path) -> None:
    big = tmp_path / "MiamiSimulator.exe"
    big.write_bytes(b"\0" * (setup_guide.MIN_GAME_BYTES + 10))
    ok = setup_guide.assess_game_exe("MiamiSimulator.exe", tmp_path)  # relative to root
    assert ok["ok"] and ok["level"] == "ok" and "MiamiSimulator.exe" in ok["message"]
    helper = tmp_path / "vc_redist.x64.exe"
    helper.write_bytes(b"x" * 100)
    w = setup_guide.assess_game_exe(str(helper), tmp_path)
    assert w["ok"] and w["level"] == "warn" and "installer" in w["message"] and "KB" in w["message"]
    odd = tmp_path / "game.bin"
    odd.write_bytes(b"\0" * (setup_guide.MIN_GAME_BYTES + 1))
    assert "unusual" in setup_guide.assess_game_exe(str(odd), tmp_path)["message"]


def test_gpu_vendor() -> None:
    assert setup_guide.gpu_vendor("AMD Radeon RX 7800 XT") == "amd"
    assert setup_guide.gpu_vendor("NVIDIA GeForce RTX 4070") == "nvidia"
    assert setup_guide.gpu_vendor("Intel(R) Arc A770") == "intel"
    assert setup_guide.gpu_vendor("") == "unknown"


def test_recommend_preset() -> None:
    assert setup_guide.recommend_preset("Radeon RX 6600", 8192, PRESETS)["preset"] == "amd_8gb_rdna2_balanced"
    assert setup_guide.recommend_preset("Radeon RX 7900", 20480, PRESETS)["preset"] == "amd_rdna3_speed"
    assert setup_guide.recommend_preset("GeForce RTX 4070", 12288, PRESETS)["preset"] == "nvidia_12gb_quality"
    assert setup_guide.recommend_preset("GeForce RTX 3070", 8192, PRESETS)["preset"] == "nvidia_8gb_speed"
    assert setup_guide.recommend_preset("GeForce GTX 1650", 4096, PRESETS)["preset"] == "cross_low_latency"
    r = setup_guide.recommend_preset("", None, PRESETS)
    assert r["preset"] == "cross_low_latency" and "not detected" in r["reason"]
    fb = setup_guide.recommend_preset("GeForce RTX 4090", 24576, {"only": {"label": "Only"}})
    assert fb["preset"] == "only" and "not in your config" in fb["reason"]


def test_runtime_choices() -> None:
    rts = [
        {"id": "mandy", "family": "leonida", "vendor": "cross", "featured": True},
        {"id": "victory_core", "family": "victory", "vendor": "cross"},
        {"id": "amd_diag", "family": "victory", "vendor": "amd", "build_args": ["--release"]},
        {"id": "nv_diag", "family": "victory", "vendor": "nvidia"},
        {"id": "nv_release", "family": "victory", "vendor": "nvidia"},
        {"id": "xcl", "family": "isolated", "vendor": "standalone", "standalone_only": True},
    ]
    out = setup_guide.runtime_choices(rts, "nvidia")
    assert out["recommended"] == {"amd": "amd_diag", "nvidia": "nv_release", "cross": "mandy"}
    assert out["for_you"] == "nv_release"
    assert [f["family"] for f in out["families"]] == ["leonida", "victory", "isolated"]
    amd = next(r for f in out["families"] for r in f["runtimes"] if r["id"] == "amd_diag")
    assert amd["has_build"] is True
    # An installed runtime wins its vendor slot; unknown GPUs get the cross pick.
    rts[3]["exe_exists"] = True
    out2 = setup_guide.runtime_choices(rts, "unknown")
    assert out2["recommended"]["nvidia"] == "nv_diag" and out2["for_you"] == "mandy"


def test_find_game_next_to_vicedeck(tmp_path):
    """People often unzip ViceDeck next to the game: the folder ViceDeck sits in is searched too."""
    from setup_guide import default_game_roots, find_game_exes
    vd = tmp_path / "ViceDeck"
    vd.mkdir()
    game = tmp_path / "Odd Games" / "Miami Sim (copy)" / "MiamiSimulator.exe"
    game.parent.mkdir(parents=True)
    game.write_bytes(b"MZ")
    roots = default_game_roots(home=tmp_path / "nohome", drives="", extra=[vd.parent])
    assert str(game) in find_game_exes(roots)
