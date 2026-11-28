"""Launch timeline, session history and kept runtime builds (app/session_flow.py, app/runtime_versions.py)."""
from __future__ import annotations

import time

import runtime_versions as rv
import session_flow as sf


def _states(tl):
    return {s["id"]: s["state"] for s in tl["steps"]}


def test_timeline_warm_build_skips_shaders_and_finishes_on_first_frame():
    tl = sf.new_timeline(cold_cache=False)
    assert _states(tl)["shaders"] == "skipped"
    sf.set_step(tl, "backup", "done", "Saved")
    sf.set_step(tl, "stage", "skipped")
    sf.set_step(tl, "start", "done")
    sf.first_frame(tl, 58.4)
    st = _states(tl)
    assert st["in_game"] == "done" and tl["done"] and st["shaders"] == "skipped"
    assert tl["steps"][4]["detail"] == "58 fps"


def test_timeline_cold_build_and_crash():
    tl = sf.new_timeline(cold_cache=True)
    sf.set_step(tl, "start", "done")
    sf.set_step(tl, "bogus", "done")  # unknown ids are ignored
    sf.set_step(tl, "start", "weird")  # unknown states are ignored
    sf.end_timeline(tl, 3221225477, "Access violation")
    st = _states(tl)
    assert st["start"] == "done" and st["in_game"] == "failed" and st["shaders"] == "failed"
    assert tl["steps"][4]["detail"] == "Access violation" and tl["exit_code"] == 3221225477
    tl2 = sf.new_timeline(cold_cache=True)
    sf.first_frame(tl2, 9)
    assert _states(tl2)["shaders"] == "active"
    sf.end_timeline(tl2, 0)
    assert _states(tl2)["shaders"] == "done"


def test_history_keeps_newest_first_and_replay_block(tmp_path):
    p = tmp_path / "h.json"
    meta = {"start": time.time() - 600, "runtime": {"id": "klbf_lab_amd", "name": "KLBF Lab"}, "cold_cache": False,
            "launch": {"runtime_id": "klbf_lab_amd", "mode": "native", "overrides": {"console": "series-x"}, "preset": "x"}}
    row = sf.history_row(meta, {"samples": 40, "valid": True, "avg_fps": 61.2, "low1_fps": 40}, 0, None)
    assert row["duration_s"] >= 599 and row["avg_fps"] == 61.2 and row["ended"] == "ok" and row["launch"]["overrides"] == {"console": "series-x"}
    crash = sf.history_row(meta, {"samples": 0}, 1, {"title": "GPU hang"})
    assert crash["avg_fps"] is None and crash["crash"] == "GPU hang" and crash["ended"] == "crash"
    for i in range(35):
        sf.add_history(p, {**row, "n": i})
    rows = sf.load_history(p)
    assert len(rows) == sf.HISTORY_KEEP and rows[0]["n"] == 34
    assert sf.load_history(tmp_path / "missing.json") == []


def _build(root, name, tag):
    d = root / name
    d.mkdir(parents=True)
    (d / "victory.exe").write_bytes(tag.encode() * 100)
    rv.write_meta(d, tag, "victory.zip", "ab" * 32)
    return d


def test_keep_previous_list_rollback_remove(tmp_path):
    root = tmp_path / "rt"
    _build(root, "release-bin", "v1")
    # new download: v1 replaced by v2, v1 kept
    (root / "release-bin").rename(root / ".old")
    _build(root, "release-bin", "v2")
    kept = rv.keep_previous(root, root / ".old")
    assert kept.startswith("v1-")
    builds = rv.list_builds(root)
    assert [b["tag"] for b in builds] == ["v2", "v1"] and builds[0]["in_use"] and not builds[1]["in_use"]
    res = rv.rollback(root, kept)
    assert res["ok"] and res["tag"] == "v1"
    assert (root / "release-bin" / "victory.exe").read_bytes().startswith(b"v1")
    assert {b["tag"] for b in rv.list_builds(root)} == {"v1", "v2"}  # v2 kept, can switch back
    v2 = next(b["id"] for b in rv.list_builds(root) if not b["in_use"])
    assert not rv.rollback(root, "release-bin")["ok"] and not rv.rollback(root, "../x")["ok"]
    assert not rv.remove(root, "release-bin")["ok"]
    assert rv.remove(root, v2)["ok"] and len(rv.list_builds(root)) == 1


def test_prune_keeps_last_n(tmp_path):
    root = tmp_path / "rt"
    for i in range(4):
        d = _build(tmp_path, f"old{i}", f"v{i}")
        time.sleep(0.01)
        rv.keep_previous(root, d)
    kept = [b for b in rv.list_builds(root) if not b["in_use"]]
    assert len(kept) == rv.KEEP and kept[0]["tag"] == "v3"
