"""Runtimes' own benchmarks and compatibility verdicts (app/runtime_bench.py)."""
from __future__ import annotations

import json
import os
import time

import runtime_bench as rb


def test_parse_hydra_result_line():
    line = "[t] BENCH_RESULT: boot_s=41.2 world_s=60.0 frames=2900 median_fps=48.5 mean_fps=47.9 median_ms=20.6 mean_ms=20.9 p90_ms=24.1 p99_ms=33.3 avg_draws=1820"
    ev = rb.parse_hydra_line(line)
    assert ev["event"] == "result" and ev["frames"] == 2900.0 and ev["p99_ms"] == 33.3
    assert rb.parse_hydra_line("BENCH_WORLD_ENTERED: frame=812 boot_s=40.1 draws=1500")["event"] == "world_entered"
    assert rb.parse_hydra_line("BENCH_TIMEOUT: waited 300 s")["event"] == "timeout"
    assert rb.parse_hydra_line("fps 60.0") is None and rb.parse_hydra_line(None) is None


def test_hydra_summary_valid_marks_low1_as_p99_approximation():
    s = rb.hydra_summary({"frames": 2900, "mean_fps": 47.9, "median_fps": 48.5, "p99_ms": 33.3, "world_s": 60, "boot_s": 41.2})
    assert s["valid"] and s["avg_fps"] == 47.9 and s["low1_from_p99"] is True
    assert s["low1_fps"] == round(1000 / 33.3, 2) and s["boot_s"] == 41.2


def test_hydra_summary_too_few_frames_is_not_comparable():
    s = rb.hydra_summary({"frames": 120, "mean_fps": 20})
    assert not s["valid"] and "120 frames" in s["reason"]


def _klbf(tmp_path, name, **over):
    d = {"schema": 1, "bench": "KLBF Lab Bench", "stamp": "CERTIFIED", "serial": "KB-1", "share": "KLBF ...",
         "duration_s": 300.0, "frames": 13200, "freezes_over_200ms": 1,
         "fps": {"avg": 44.04, "median": 45.1, "low_1pct": 30.2, "low_5pct": 34.0, "min": 12, "max": 70}}
    d.update(over)
    p = tmp_path / name
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


def test_read_klbf_certified(tmp_path):
    s = rb.read_klbf_result(_klbf(tmp_path, "KLBF-Bench-BM-v1-a.json"))
    assert s["valid"] and s["avg_fps"] == 44.04 and s["low1_fps"] == 30.2 and s["freezes"] == 1 and s["stamp"] == "CERTIFIED"


def test_read_klbf_partial_and_garbage(tmp_path):
    s = rb.read_klbf_result(_klbf(tmp_path, "KLBF-Bench-BM-v1-b.json", stamp="PARTIAL"))
    assert not s["valid"] and "5:00" in s["reason"]
    bad = tmp_path / "KLBF-Bench-BM-v1-c.json"
    bad.write_text("{not json", encoding="utf-8")
    assert not rb.read_klbf_result(bad)["valid"]
    other = tmp_path / "x.json"
    other.write_text(json.dumps({"bench": "something else"}), encoding="utf-8")
    assert "Not a KLBF" in rb.read_klbf_result(other)["reason"]
    weird = _klbf(tmp_path, "KLBF-Bench-BM-v1-d.json", fps={"avg": "fast"})
    assert not rb.read_klbf_result(weird)["valid"]


def test_newest_klbf_result_respects_since(tmp_path):
    old = _klbf(tmp_path, "KLBF-Bench-BM-v1-old.json")
    t = time.time()
    os.utime(old, (t - 3600, t - 3600))
    assert rb.newest_klbf_result(tmp_path, t - 10) is None
    new = _klbf(tmp_path, "KLBF-Bench-BM-v1-new.json")
    assert rb.newest_klbf_result(tmp_path, t - 10) == new
    assert rb.newest_klbf_result(tmp_path / "missing") is None


def _sess(**k):
    base = {"duration_s": 120, "avg_fps": None, "reached_game": False, "ended": "ok", "crash": ""}
    base.update(k)
    return base


def test_verdicts():
    assert rb.verdict([], [])["verdict"] == "untested"
    assert rb.verdict([_sess(duration_s=900, avg_fps=40, reached_game=True)], [])["verdict"] == "plays"
    assert rb.verdict([_sess(avg_fps=18, reached_game=True)], [])["verdict"] == "in_game"
    crashes = [_sess(ended="crash", crash="D3D12 device removed")] * 3
    v = rb.verdict(crashes, [])
    assert v["verdict"] == "broken" and "D3D12" in v["why"]
    assert rb.verdict([_sess()], [])["verdict"] == "starts"
    bench = [{"summary": {"valid": True, "avg_fps": 44}}]
    assert rb.verdict([], bench)["verdict"] == "plays"
    assert rb.verdict(crashes, [{"summary": {"valid": False, "avg_fps": 60}}])["verdict"] == "broken"
