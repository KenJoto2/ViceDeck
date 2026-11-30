"""Port Tracker (app/port_tracker.py): evidence tiers, stage ladder, leaderboard, PortWatch normalisation."""
from __future__ import annotations

import port_tracker as pt

FEED = {
    "updated": "2026-11-29T01:27:21Z",
    "efforts": [
        {"id": "victory-nvidia", "name": "VIctory-NVIDIA", "repo": "trustno1-coder/VIctory-NVIDIA", "verification": "portwatch",
         "gpu": ["NVIDIA"], "gta": {"loads": 1, "boots": 1, "menu": 1, "world": 1, "playable": 1, "story": 0.8, "render": 0.75,
                                    "fps": 20, "stability": 1},
         "summary": "An NVIDIA fork. PortWatch verified GTA VI at 20 fps <script>x</script>", "highlights": ["RTX 5070"]},
        {"name": "Kelvaroq", "repo": "stellarr-studio/kelvaroq", "verification": "", "gta": {"world": 1, "playable": 1, "fps": 10, "stability": 0.8}},
        {"name": "Gone", "repo": "x/gone", "verification": "portwatch", "nuked": True, "gta": {"fps": 22, "playable": 1, "world": 1}},
        {"name": "Claim30", "repo": "y/claim30", "verification": "self-reported", "gta": {"boots": 1, "world": 1, "playable": 1, "fps": 30, "stability": 0.95}},
        {"name": "MiniVI", "repo": "Androtim/MiniVI", "verification": "self-reported", "gta": {"boots": 1, "stability": "unknown"}},
    ],
}


def feed():
    return pt.normalize_portwatch(FEED)["efforts"]


def test_normalize_tiers_and_sanitises_text():
    e = feed()
    assert e[0]["verified"] and pt.community_tier(e[0]) == "community"
    assert pt.community_tier(e[1]) == "claim" and e[1]["verification"] == "self-reported"
    assert e[2]["removed"] is True
    assert e[4]["stability"] is None  # "unknown" is not a number
    assert "<" not in e[0]["summary"] and "GTA" not in e[0]["summary"] and "Miami Simulator" in e[0]["summary"]


def test_match_by_upstream_then_name():
    e = feed()
    assert pt.match_effort({"id": "nvidia_rtx_prebuilt", "upstream": "trustno1-coder/VIctory-NVIDIA"}, e)["name"] == "VIctory-NVIDIA"
    assert pt.match_effort({"id": "local_lm_minivi_local", "name": "LM MiniVI (local)"}, e)["repo"] == "Androtim/MiniVI"
    assert pt.match_effort({"id": "x", "upstream": "x/gone"}, e) is None  # removed repos never match


def _bench(avg, kind="bench", valid=True, **kw):
    return {"kind": kind, "runtime_id": "r", "score": avg * 0.8,
            "summary": {"valid": valid, "avg_fps": avg, "low1_fps": avg / 2, "freezes": 1, "duration_s": 300, **kw}}


def test_local_evidence_prefers_benchmarks_and_tracks_peaks():
    sessions = [{"duration_s": 700, "avg_fps": 31, "reached_game": True, "ended": "ok", "vram_peak_mb": 7800, "ram_peak_gb": 15.2},
                {"duration_s": 30, "avg_fps": None, "ended": "crash"}]
    ev = pt.local_evidence("r", sessions, [_bench(40, "session"), _bench(12)])
    assert ev["avg_fps"] == 12 and ev["best_kind"] == "bench"  # a benchmark beats a faster session
    assert ev["long30"] and ev["reached_game"] and ev["vram_peak_mb"] == 7800 and ev["ram_peak_gb"] == 15.2
    empty = pt.local_evidence("r", [{"duration_s": 3, "ended": "crash"}], [])
    assert empty["avg_fps"] is None and not empty["started"] and not empty["reached_game"]
    rough = pt.local_evidence("r", [{"duration_s": 170, "avg_fps": 12.44, "reached_game": True, "ended": "crash"}], [])
    assert rough["avg_fps"] is None and rough["rough_fps"] == 12.4  # shown, but never counted as a fair run


def test_ladder_uses_best_tier_and_claims_never_count():
    you = pt.local_evidence("r", [{"duration_s": 300, "avg_fps": 12, "reached_game": True, "ended": "ok"}], [_bench(12)])
    you["name"] = "Mine"
    lad = pt.stage_ladder([you], feed())
    tiers = {s["id"]: s["tier"] for s in lad["stages"]}
    assert tiers["boots"] == tiers["world"] == "you"
    assert tiers["fps20"] == "community"  # trustno1 at 20 fps, verified
    assert tiers["fps30"] == "claim"      # only a self-reported 30
    assert tiers["parity"] == "none"
    assert lad["current"] == 4 and lad["current_label"] == "20+ fps"


def test_leaderboard_orders_your_runs_first_and_adds_unmatched_feed_rows():
    e = feed()
    runtimes = [{"id": "nvidia_rtx_prebuilt", "name": "trustno1", "upstream": "trustno1-coder/VIctory-NVIDIA"},
                {"id": "klbf", "name": "KLBF", "upstream": "PastiiJay/klbf-lab"}]
    loc = pt.local_evidence("klbf", [], [_bench(12)])
    rows = pt.leaderboard(runtimes, {"klbf": loc}, {"klbf": {"verdict": "in_game", "label": "In game"}}, e)
    assert rows[0]["runtime_id"] == "klbf"
    t1 = next(r for r in rows if r["runtime_id"] == "nvidia_rtx_prebuilt")
    assert t1["community"]["fps"] == 20 and t1["stage"] == 4 and t1["verdict"] == "untested"
    names = [r["name"] for r in rows]
    assert "Kelvaroq" in names and "Gone" not in names and "MiniVI" not in names  # no fps -> not listed


def test_pc_summary_explains_missing_vram():
    s = pt.pc_summary({"gpu_name": "NVIDIA GeForce RTX 3070 Laptop GPU", "vram_total_mb": 8192}, {"avg_fps": 12}, True)
    assert "Low-overhead" in s["notes"][0]
    full = pt.pc_summary({"gpu_name": "NVIDIA", "vram_total_mb": 8192}, {"vram_peak_mb": 7900}, False)
    assert any("nearly full" in n for n in full["notes"])


def test_bundled_snapshot_is_valid_and_dated():
    import json
    from pathlib import Path
    snap = json.loads((Path(__file__).resolve().parent.parent / "ui" / "data" / "portwatch_snapshot.json").read_text(encoding="utf-8"))
    assert snap["updated"] and snap["saved_at"] and len(snap["efforts"]) >= 5
    assert all(set(e) >= {"name", "verified", "fps", "removed"} for e in snap["efforts"])
    text = json.dumps(snap)
    assert "GTA" not in text and "<" not in text
    lad = pt.stage_ladder([], snap["efforts"])
    assert lad["current"] >= 3  # real community data: the tab is never empty on first open


def test_refresh_tool_builds_a_dated_snapshot(tmp_path, monkeypatch):
    import json
    import refresh_port_tracker as rt
    src = tmp_path / "tracker.json"
    src.write_text(json.dumps(FEED), encoding="utf-8")
    out = tmp_path / "snap.json"
    monkeypatch.setattr(rt, "SNAPSHOT", out)
    assert rt.main(["--from", str(src)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["saved_at"] and data["source"] == "saved tracker.json" and len(data["efforts"]) == 5
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    assert rt.main(["--from", str(bad)]) == 1


def test_ladder_reports_your_stage_and_community_stage():
    e = feed()
    you = pt.local_evidence("r", [{"duration_s": 300, "avg_fps": 12, "reached_game": True, "ended": "ok"}], [])
    lad = pt.stage_ladder([you], e)
    assert lad["you_stage"] == 3  # boots, menus, world; 12 fps is short of stage 4
    assert lad["community_stage"] == 4  # VIctory-NVIDIA verified at 20 fps; the 30 fps claim never counts
    assert pt.stage_ladder([], e)["you_stage"] == 0


def test_recent_sessions_counts_crashes_newest_first():
    hist = [{"ended": "crash", "crash": "0xC0000409"}, {"ended": "ok"}, {"ended": "crash", "crash": "old"}] + [{"ended": "ok"}] * 10
    r = pt.recent_sessions(hist)
    assert r == {"sessions": 10, "crashes": 2, "last_crash": "0xC0000409"}
    assert pt.recent_sessions([]) == {"sessions": 0, "crashes": 0, "last_crash": ""}


def test_frame_gen_fps_never_fills_an_fps_stage():
    fg = {"verified": True, "fps": 40, "boots": 1, "menu": 1, "world": 1, "playable": 1, "stability": 1, "story": 1, "render": 1,
          "summary": "Runs at 40 fps with DLSS frame generation", "highlights": [], "blockers": []}
    assert pt.frame_gen_fps(fg) and pt.runtime_stage(None, fg) == 3
    clean = {**fg, "summary": "40 fps without frame generation"}
    assert not pt.frame_gen_fps(clean) and pt.runtime_stage(None, clean) == 5  # 1:1 still needs a cold-cache run


def test_parity_needs_a_cold_cache_result_and_stages_carry_dates():
    import datetime as dt
    e = {"verified": True, "name": "Perfect", "fps": 30, "boots": 1, "menu": 1, "world": 1, "playable": 1, "stability": 1, "story": 1, "render": 1,
         "summary": "", "highlights": [], "blockers": [], "assessed_at": "2026-10-01"}
    now = dt.datetime(2026, 11, 30, tzinfo=dt.timezone.utc)
    lad = pt.stage_ladder([], [e], now=now)
    assert lad["current"] == 5 and lad["stages"][5]["tier"] == "none"
    assert lad["stages"][0]["date"] == "2026-10-01" and lad["stages"][0]["stale"] is True
    lad = pt.stage_ladder([], [{**e, "cold_cache": True, "assessed_at": "2026-11-27"}], now=now)
    assert lad["current"] == 6 and lad["stages"][0]["stale"] is False
