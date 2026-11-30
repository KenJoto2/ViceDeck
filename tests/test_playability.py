"""Tests for pure helpers in app/playability.py (no server import)."""
from __future__ import annotations

import json

import pytest

import playability as pb


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("scripts/a.ini", "scripts/a.ini"),
        ("scripts\\sub\\b.asi", "scripts/sub/b.asi"),
        ("./x//y/./z.txt", "x/y/z.txt"),
        ("  plain.ini  ", "plain.ini"),
    ],
)
def test_normalize_rel_path_accepts(raw, expected):
    assert pb._normalize_rel_path(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [None, "", "   ", "/etc/passwd", "\\abs\\path", "C:/Windows/x.dll", "c:evil", "../up.ini", "a/../../b", "a/..", ".", "./",
     "vicedeck_mp.json", "vicedeck_active_mods.json", ".vicedeck_manifest.json"],
)
def test_normalize_rel_path_rejects(raw):
    assert pb._normalize_rel_path(raw) is None


def _mod(mod_id, files=None, enabled=True, name=None):
    return {"id": mod_id, "name": name or mod_id, "enabled": enabled, "overlay_files": files or {}}


def _stage(tmp_path, mods, master=True):
    return pb.stage_overlay_manifest(tmp_path / "mods", tmp_path / "data", mods, master, {"enabled": True}, "single_player")


def test_stage_overlay_stages_files_and_metadata(tmp_path):
    res = _stage(tmp_path, [_mod("alpha", {"scripts/alpha.ini": "A=1"}), _mod("off", {"off.ini": "x"}, enabled=False)])
    data_overlay = tmp_path / "data" / "overlay"
    assert res["staged"] == ["scripts/alpha.ini"]
    assert (data_overlay / "scripts" / "alpha.ini").read_text(encoding="utf-8") == "A=1"
    assert not (data_overlay / "off.ini").exists()
    assert res["conflicts"] == []
    manifest = json.loads((data_overlay / pb.MANIFEST_FILENAME).read_text(encoding="utf-8"))
    assert manifest["staged"] == ["scripts/alpha.ini"]
    active = json.loads((data_overlay / "vicedeck_active_mods.json").read_text(encoding="utf-8"))
    assert [m["id"] for m in active["active_mods"]] == ["alpha"]
    mp = json.loads((data_overlay / "vicedeck_mp.json").read_text(encoding="utf-8"))
    assert mp["enabled"] is False  # single-player forces multiplayer off


def test_stage_overlay_removes_previously_staged_files(tmp_path):
    _stage(tmp_path, [_mod("alpha", {"a.ini": "1"}), _mod("beta", {"deep/b.ini": "2"})])
    data_overlay = tmp_path / "data" / "overlay"
    assert (data_overlay / "deep" / "b.ini").is_file()

    res = _stage(tmp_path, [_mod("alpha", {"a.ini": "1"}), _mod("beta", {"deep/b.ini": "2"}, enabled=False)])
    assert "deep/b.ini" in res["removed"]
    assert not (data_overlay / "deep" / "b.ini").exists()
    assert not (data_overlay / "deep").exists()  # empty dirs pruned
    assert (data_overlay / "a.ini").is_file()


def test_stage_overlay_master_switch_off_unstages_everything(tmp_path):
    _stage(tmp_path, [_mod("alpha", {"a.ini": "1"})])
    res = _stage(tmp_path, [_mod("alpha", {"a.ini": "1"})], master=False)
    assert res["staged"] == []
    assert not (tmp_path / "data" / "overlay" / "a.ini").exists()


def test_stage_overlay_conflict_later_mod_wins(tmp_path):
    res = _stage(tmp_path, [_mod("first", {"shared.ini": "first"}), _mod("second", {"shared.ini": "second"})])
    assert len(res["conflicts"]) == 1
    conflict = res["conflicts"][0]
    assert conflict["rel_path"] == "shared.ini"
    assert conflict["winner_mod"] == "second"
    assert conflict["loser_mods"] == ["first"]
    assert (tmp_path / "data" / "overlay" / "shared.ini").read_text(encoding="utf-8") == "second"


def test_stage_overlay_ignores_traversal_overlay_keys(tmp_path):
    res = _stage(tmp_path, [_mod("evil", {"../../escape.ini": "x", "/abs.ini": "y", "ok.ini": "z"})])
    assert res["staged"] == ["ok.ini"]
    assert not (tmp_path / "escape.ini").exists()
    assert not (tmp_path / "mods" / "escape.ini").exists()


def test_stage_overlay_sanitizes_unsafe_mod_id(tmp_path):
    _stage(tmp_path, [_mod("../../outside", {"a.ini": "1"})])
    assert not (tmp_path / "outside").exists()
    staged_dirs = [p.name for p in (tmp_path / "mods" / "overlay").iterdir()]
    assert all(".." not in name and "/" not in name for name in staged_dirs)


def test_diagnose_exit_code_zero_is_none():
    assert pb.diagnose_exit_code(0, 100.0, []) is None


def test_diagnose_exit_code_known_code_from_negative_int():
    # Windows reports 0xC0000005 as a negative signed int via some APIs.
    res = pb.diagnose_exit_code(-1073741819, 120.0, ["line"] * 40)
    assert res["hex_code"] == "0xC0000005"
    assert "Access Violation" in res["title"]
    assert res["suggest_safe_mode"] is True
    assert len(res["tail"]) == 25


def test_diagnose_exit_code_rapid_and_unknown():
    rapid = pb.diagnose_exit_code(3, 2.0, [])
    assert rapid["suggest_safe_mode"] is True
    assert "closed right away" in rapid["title"]
    assert any("Visual C++" in r for r in rapid["recommendations"])
    slow = pb.diagnose_exit_code(3, 600.0, [])
    assert slow["suggest_safe_mode"] is False
    assert slow["hex_code"] == "0x00000003"


def test_diagnose_dll_missing_rapid_forces_safe_mode():
    res = pb.diagnose_exit_code(0xC0000135, 1.0, [])
    assert "Missing DLL" in res["title"]
    assert res["suggest_safe_mode"] is True
    assert res["recommendations"]


def test_rapid_exit_names_the_likely_cause_first():
    """A 0.9 s exit: the game-file problem and what the log gives away come before the generic checklist."""
    res = pb.diagnose_exit_code(1, 0.9, ["[victory] loading title", "error: vcruntime140_1.dll was not found"])
    assert "Visual C++" in res["likely_cause"] or "file" in res["likely_cause"]
    assert "Visual C++" in res["recommendations"][0]
    bad_game = {"ok": True, "level": "warn", "message": "Found game.exe, but no game files are next to it."}
    res = pb.diagnose_exit_code(1, 0.9, [], bad_game)
    assert "game files" in res["likely_cause"] and "+ Add game files" in res["recommendations"][0]
    assert len(res["recommendations"]) == len(set(res["recommendations"]))
    plain = pb.diagnose_exit_code(1, 0.9, [], {"ok": True, "level": "ok", "message": "Found game.exe (90 MB)."})
    assert "Check them in order" in plain["likely_cause"]


def test_bad_image_code_is_plain():
    res = pb.diagnose_exit_code(0xC000007B, 0.5, [])
    assert "Extract the game" in res["recommendations"][0]


def test_rapid_exit_shows_the_engines_own_error():
    """A real early exit (old engine build, rc 2): the engine's words and the matching fix, not the generic list."""
    tail = ["error: unrecognized subcommand 'play'", "", "Usage: victory.exe <COMMAND>", "", "For more information, try '--help'."]
    res = pb.diagnose_exit_code(2, 0.4, tail)
    assert res["engine_said"] == "error: unrecognized subcommand 'play'"
    assert "didn't understand" in res["title"]
    assert "Setup Wizard" in res["recommendations"][0]


def test_out_of_memory_abort_names_memory():
    tail = ["2026-11-28T09:51:58.363166Z  INFO victory_gpu::pipeline::host: host mesh pipeline",
            "memory allocation of 2097152 bytes failed",
            "note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace"]
    res = pb.diagnose_exit_code(0xC0000409, 3.0, tail)
    assert res["engine_said"] == "memory allocation of 2097152 bytes failed"
    assert "out of memory" in res["likely_cause"]
    assert "page file" in res["recommendations"][0]


def test_engine_last_error_skips_info_lines():
    tail = ["2026-11-28T08:55:50.390657Z ERROR victory_gpu::host: host GPU device removed",
            "2026-11-28T08:55:51.000000Z  INFO victory_gpu::land: landing failed 0 times"]
    assert pb.engine_last_error(tail) == "ERROR victory_gpu::host: host GPU device removed"
    assert pb.engine_last_error(["[victory] loading title"]) == ""


def test_unknown_rapid_exit_with_engine_message_points_at_it():
    res = pb.diagnose_exit_code(7, 1.0, ["Error: title key store could not be opened"])
    assert "last message" in res["likely_cause"]
    assert "Check them in order" not in res["likely_cause"]


def test_fault_module_from_windows_is_first_fix():
    res = pb.diagnose_exit_code(0xC0000005, 2.0, [], fault_module="VCRUNTIME140.dll", engine_exe="victory.exe")
    assert "Visual C++" in res["recommendations"][0]
    assert res["fault_module"] == "VCRUNTIME140.dll"
    res = pb.diagnose_exit_code(0xC0000005, 2.0, [], fault_module="nvwgf2umx.dll")
    assert "graphics driver" in res["recommendations"][0]


def test_illegal_instruction_names_avx2():
    res = pb.diagnose_exit_code(0xC000001D, 0.3, [])
    assert "AVX2" in res["likely_cause"]
