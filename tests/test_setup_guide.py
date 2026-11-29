"""Unit tests for app/setup_guide.py (setup wizard helpers)."""
from __future__ import annotations

from pathlib import Path

import setup_guide

PRESETS = {k: {"label": k.upper()} for k in ("nvidia_8gb_speed", "nvidia_12gb_quality", "amd_rdna3_speed", "amd_8gb_rdna2_balanced", "cross_low_latency")}


def test_assess_empty_and_missing(tmp_path: Path) -> None:
    assert setup_guide.assess_game_exe("", tmp_path)["level"] == "error"
    r = setup_guide.assess_game_exe(str(tmp_path / "nope" / "game.exe"), tmp_path)
    assert not r["ok"] and "doesn't exist" in r["message"]


def test_assess_folder_picks_the_game_exe(tmp_path: Path) -> None:
    (tmp_path / "MiamiSimulator.exe").write_bytes(b"x" * 10)
    (tmp_path / "setup.exe").write_bytes(b"x")
    (tmp_path / "readme.txt").write_text("hi")
    r = setup_guide.assess_game_exe(str(tmp_path), tmp_path)
    assert r["ok"] and r["picked_from_folder"] and Path(r["resolved"]).name == "MiamiSimulator.exe"


def test_assess_folder_with_several_programs_lists_them(tmp_path: Path) -> None:
    (tmp_path / "Launcher.exe").write_bytes(b"x" * 10)
    (tmp_path / "Engine.exe").write_bytes(b"x" * 2000)
    r = setup_guide.assess_game_exe(str(tmp_path), tmp_path)
    assert not r["ok"] and "2 programs" in r["message"]
    assert [Path(s).name for s in r["suggestions"]] == ["Engine.exe", "Launcher.exe"]  # biggest first


def test_assess_missing_file_in_existing_folder(tmp_path: Path) -> None:
    (tmp_path / "Game.exe").write_bytes(b"x")
    r = setup_guide.assess_game_exe(str(tmp_path / "Gmae.exe"), tmp_path)
    assert not r["ok"] and "Did you mean" in r["message"]
    assert [Path(s).name for s in r["suggestions"]] == ["Game.exe"]


def test_assess_found_ok_and_warnings(tmp_path: Path) -> None:
    big = tmp_path / "MiamiSimulator.exe"
    big.write_bytes(b"\0" * (setup_guide.MIN_GAME_BYTES + 10))
    (tmp_path / "common.rpf").write_bytes(b"r")  # game data next to the exe
    ok = setup_guide.assess_game_exe("MiamiSimulator.exe", tmp_path)  # relative to root
    assert ok["ok"] and ok["level"] == "ok" and "MiamiSimulator.exe" in ok["message"]
    helper = tmp_path / "vc_redist.x64.exe"
    helper.write_bytes(b"x" * 100)
    w = setup_guide.assess_game_exe(str(helper), tmp_path)
    assert w["ok"] and w["level"] == "warn" and "installer" in w["message"] and "KB" in w["message"]
    odd = tmp_path / "game.bin"
    odd.write_bytes(b"\0" * (setup_guide.MIN_GAME_BYTES + 1))
    r = setup_guide.assess_game_exe(str(odd), tmp_path)
    assert not r["ok"] and "isn't a program" in r["message"]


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


# ----- Messy real-world layouts (community report, 29 Nov 2026) -------------------------------------------
BIG = b"\0" * (setup_guide.MIN_GAME_BYTES + 10)


def _game(folder: Path, exe: str | None = "game_scarlett_master.exe") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "MicrosoftGame.config").write_text("<Game/>")
    (folder / "common.rpf").write_bytes(b"r" * 100)
    if exe:
        (folder / exe).write_bytes(BIG)
    return folder


def test_exe_in_a_subfolder_is_found_from_the_top_folder(tmp_path: Path) -> None:
    _game(tmp_path / "MiamiSim" / "Content")
    r = setup_guide.assess_game_exe(str(tmp_path / "MiamiSim"), tmp_path)
    assert r["ok"] and r["level"] == "ok" and r["picked_from_folder"]
    assert Path(r["resolved"]).name == "game_scarlett_master.exe" and "subfolder Content" in r["message"]


def test_nested_extraction_folders(tmp_path: Path) -> None:
    _game(tmp_path / "MiamiSim (1)" / "MiamiSim" / "MiamiSim" / "Game")
    r = setup_guide.assess_game_exe(str(tmp_path / "MiamiSim (1)"), tmp_path)
    assert r["ok"] and Path(r["resolved"]).parent.name == "Game"


def test_renamed_exe_is_still_found(tmp_path: Path) -> None:
    _game(tmp_path / "MS", exe="MiamiSim_v1.02_Fixed.exe")
    (tmp_path / "MS" / "crashreporter.exe").write_bytes(BIG)  # helper: ignored
    r = setup_guide.assess_game_exe(str(tmp_path / "MS"), tmp_path)
    assert r["ok"] and Path(r["resolved"]).name == "MiamiSim_v1.02_Fixed.exe"
    cand = setup_guide.find_game_candidates([tmp_path])
    assert [Path(p).name for p in cand["found"]] == ["MiamiSim_v1.02_Fixed.exe"]


def test_exe_copied_out_alone_warns(tmp_path: Path) -> None:
    _game(tmp_path / "GameData", exe=None)
    lonely = tmp_path / "Desktop" / "game_scarlett_master.exe"
    lonely.parent.mkdir()
    lonely.write_bytes(BIG)
    r = setup_guide.assess_game_exe(str(lonely), tmp_path)
    assert r["ok"] and r["level"] == "warn" and "put it back" in r["message"]


def test_zip_not_extracted(tmp_path: Path) -> None:
    import zipfile
    z = tmp_path / "MiamiSim.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("MiamiSim/game_scarlett_master.exe", "x")
    r = setup_guide.assess_game_exe(str(z), tmp_path)
    assert not r["ok"] and "still zipped" in r["message"] and "Extract All" in r["message"]
    assert "game_scarlett_master.exe" in r["message"]
    folder = setup_guide.assess_game_exe(str(tmp_path), tmp_path)
    assert not folder["ok"] and "zipped file (MiamiSim.zip)" in folder["message"]
    cand = setup_guide.find_game_candidates([tmp_path])
    assert cand["archives"] == [str(z)] and "still zipped" in setup_guide.find_message(cand)


def test_antivirus_removed_the_exe(tmp_path: Path) -> None:
    game = _game(tmp_path / "MS", exe=None)
    gone = setup_guide.assess_game_exe(str(game / "game_scarlett_master.exe"), tmp_path)
    assert not gone["ok"] and "Protection history" in gone["message"]
    folder = setup_guide.assess_game_exe(str(game), tmp_path)
    assert not folder["ok"] and "missing" in folder["message"] and "Restore" in folder["message"]
    cand = setup_guide.find_game_candidates([tmp_path])
    assert cand["missing_exe"] == [str(game)] and "Protection history" in setup_guide.find_message(cand)


def test_empty_exe_and_shortcut_are_refused(tmp_path: Path) -> None:
    game = _game(tmp_path / "MS", exe=None)
    (game / "game_scarlett_master.exe").write_bytes(b"")
    r = setup_guide.assess_game_exe(str(game / "game_scarlett_master.exe"), tmp_path)
    assert not r["ok"] and "0 bytes" in r["message"]
    lnk = tmp_path / "Miami Simulator.lnk"
    lnk.write_bytes(b"L")
    r = setup_guide.assess_game_exe(str(lnk), tmp_path)
    assert not r["ok"] and "shortcut" in r["message"]


def test_quoted_path_and_folder_without_game(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("hi")
    r = setup_guide.assess_game_exe(f'"{tmp_path}"', tmp_path)
    assert not r["ok"] and "No game .exe in this folder" in r["message"]
    gone = setup_guide.assess_game_exe(str(tmp_path / "nope" / "x.exe"), tmp_path)
    assert not gone["ok"] and "doesn't exist" in gone["message"]
