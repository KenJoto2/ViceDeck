"""Footer TITLE / PROFILE really change what PLAY starts, and the state scan can't hang on a huge game folder."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

import server  # noqa: E402  (tests/conftest.py puts app/ on sys.path)


@pytest.fixture
def boot(monkeypatch, tmp_path: Path):
    def _boot(cfg: dict) -> dict:
        cfg_path = tmp_path / "config.json"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        monkeypatch.setattr(server, "CONFIG_PATH", cfg_path)
        monkeypatch.setattr(server, "USER_SOURCES_PATH", tmp_path / "workspace" / "user" / "user_sources.json")
        monkeypatch.setattr(server, "ROOT", tmp_path)
        monkeypatch.setattr(server.STATE, "config", server.STATE._load_config())
        monkeypatch.setattr(server.STATE, "snapshot", lambda: {})  # full snapshot needs runtimes; not under test
        return server.STATE.config
    return _boot


def _exe(tmp_path: Path, name: str) -> Path:
    p = tmp_path / name / "MiamiSimulator.exe"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"MZ")
    return p


PLACEHOLDER = "./workspace/miami-simulator/MiamiSimulator.exe"
SHIPPED = [{"id": "miami_sim", "name": "Miami Simulator", "exe": PLACEHOLDER},
           {"id": "miami_sim_perf", "name": "Miami Simulator (Low-VRAM)", "exe": PLACEHOLDER}]


def test_active_title_points_at_real_exe(boot, tmp_path):
    real = _exe(tmp_path, "game")
    cfg = boot({"setup_completed": True, "active_game": "miami_sim", "games": SHIPPED, "game": {"exe": str(real)}})
    assert [g["id"] for g in cfg["games"]] == ["miami_sim"]  # placeholder copy without a game dropped
    assert cfg["games"][0]["exe"] == str(real)


def test_add_game_then_select_switches_play_exe(boot, tmp_path):
    a, b = _exe(tmp_path, "a"), _exe(tmp_path, "b")
    boot({"setup_completed": True, "active_game": "miami_sim", "games": SHIPPED, "game": {"exe": str(a)}})
    res = server.add_game(str(b), "Second install")
    assert res["ok"] and res["game"]["user_added"]
    assert server.STATE.config["game"]["exe"] == str(b.resolve())
    assert server.select_game("miami_sim")["ok"]
    assert server.STATE.config["game"]["exe"] == str(a)
    saved = json.loads(server.CONFIG_PATH.read_text(encoding="utf-8"))
    assert any(g["id"] == res["game"]["id"] for g in saved["games"])  # persisted


def test_add_game_rejects_missing_file(boot, tmp_path):
    boot({"setup_completed": True, "game": {"exe": ""}})
    assert not server.add_game(str(tmp_path / "nope.exe"))["ok"]
    assert not server.select_game("does_not_exist")["ok"]


def test_add_game_accepts_the_extracted_folder(boot, tmp_path):
    """+ Add game files... with a folder: the game .exe inside it (any subfolder) is what PLAY starts."""
    exe = tmp_path / "MiamiSim (1)" / "MiamiSim" / "game_scarlett_master.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ" * 10)
    boot({"setup_completed": True, "game": {"exe": ""}})
    res = server.add_game(str(tmp_path / "MiamiSim (1)"))
    assert res["ok"] and server.STATE.config["game"]["exe"] == str(exe.resolve())
    assert server.STATE.config["game"]["game_dir"] == str(exe.parent.resolve())


def test_add_game_refuses_a_zip_with_a_plain_reason(boot, tmp_path):
    z = tmp_path / "MiamiSim.zip"
    z.write_bytes(b"PK")
    boot({"setup_completed": True, "game": {"exe": ""}})
    res = server.add_game(str(z))
    assert not res["ok"] and "Extract All" in res["error"]
    assert server.STATE.config["game"]["exe"] == ""


def test_missing_game_exe_problem_is_explained(boot, tmp_path):
    folder = tmp_path / "MS"
    folder.mkdir()
    (folder / "MicrosoftGame.config").write_text("<Game/>")
    cfg = boot({"setup_completed": True, "game": {"exe": str(folder / "game_scarlett_master.exe")}})
    assert "Protection history" in server._game_exe_problem(cfg)
    assert "Not set yet" in server._game_exe_problem({"game": {"exe": ""}})


def test_save_current_profile_copies_env(boot):
    boot({"setup_completed": True, "active_preset": "p1",
          "presets": {"p1": {"label": "Mine", "console": "series-s", "env": {"VICTORY_RENDER_SCALE": "0.5"}}}})
    res = server.save_current_profile("RTX speed")
    assert res["ok"]
    p = server.STATE.config["presets"][res["preset_id"]]
    assert p["user_added"] and p["env"]["VICTORY_RENDER_SCALE"] == "0.5"
    assert server.STATE.config["active_preset"] == res["preset_id"]
    assert not server.save_current_profile("  ")["ok"]


def test_bounded_dir_stats_caps_big_folders(tmp_path):
    for i in range(60):
        (tmp_path / f"f{i}.bin").write_bytes(b"x")
    t = time.monotonic()
    count, _mb, capped = server._bounded_dir_stats(tmp_path, max_entries=20)
    assert capped and count <= 20 and time.monotonic() - t < 1
    assert server._bounded_dir_stats(tmp_path)[:1] == (60,)


def test_defeature_mandy_runs_once_and_keeps_it_listed():
    cfg = {"featured_slides": [{"id": "project_mandy_featured"}, {"id": "other"}],
           "runtimes": [{"id": "project_mandy", "featured": True}],
           "tracked_repos": [{"repo": "ProjectLeonida/mandy", "featured": True, "pinned": True, "badge": "FEATURED · MANDY"}, {"repo": "a/b"}],
           "news": [{"title": "Featured: Project Mandy (ProjectLeonida/mandy) Integrated"}, {"title": "keep"}],
           "ui_customization": {"hero_kicker": server.OLD_HERO_KICKER, "custom_shortcuts": [{"id": "sc_mandy", "label": "★ Project Mandy"}, {"id": "x"}]}}
    assert server.defeature_mandy(cfg)
    assert [s["id"] for s in cfg["featured_slides"]] == ["other"]
    assert cfg["runtimes"][0]["featured"] is False
    assert [r["repo"] for r in cfg["tracked_repos"]] == ["a/b", "ProjectLeonida/mandy"]  # still listed, just not first
    assert "badge" not in cfg["tracked_repos"][1] and cfg["tracked_repos"][1]["pinned"] is False
    assert [n["title"] for n in cfg["news"]] == ["keep"]
    assert cfg["ui_customization"]["hero_kicker"] == server.NEW_HERO_KICKER
    assert [x["id"] for x in cfg["ui_customization"]["custom_shortcuts"]] == ["x"]
    cfg["tracked_repos"][1]["pinned"] = True  # the user's own choice afterwards survives
    assert not server.defeature_mandy(cfg) and cfg["tracked_repos"][1]["pinned"] is True


def test_retire_gone_repos_drops_only_the_untouched_shipped_entry():
    gone = {"repo": "LakshanSivakumar/Native-Victory-macOS", "tag": "Metal / macOS Port Fork"}
    mine = {"repo": "LakshanSivakumar/Native-Victory-macOS", "tag": "My macOS notes"}
    cfg = {"tracked_repos": [{"repo": "a/b"}, gone]}
    assert server.retire_gone_repos(cfg) and cfg["tracked_repos"] == [{"repo": "a/b"}]
    assert not server.retire_gone_repos(cfg)
    cfg = {"tracked_repos": [mine, dict(gone, local=True)]}
    assert not server.retire_gone_repos(cfg) and len(cfg["tracked_repos"]) == 2
