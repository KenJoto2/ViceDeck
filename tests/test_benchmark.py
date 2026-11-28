"""Benchmark summaries and learned preset recommendations (app/benchmark.py)."""
from __future__ import annotations

import benchmark as bm


def _samples(fps_list, start=0.0, step=1.0):
    return [(start + i * step, f, 1000.0 / f if f else 0.0) for i, f in enumerate(fps_list)]


def test_summary_avg_low_and_freezes():
    fps = [30.0] * 98 + [10.0, 0.5]
    s = bm.summarize(_samples(fps), 0, 99)
    assert s["valid"] and s["samples"] == 100
    assert 29 < s["avg_fps"] < 30 and s["low1_fps"] == 0.5 and s["freezes"] == 1
    gap = _samples([30.0] * 30) + _samples([30.0] * 30, start=40)
    g = bm.summarize(gap, 0, 69)
    assert g["freezes"] == 1


def test_summary_invalid_without_fps_lines():
    s = bm.summarize([], 0, 180)
    assert not s["valid"] and "fps" in s["reason"]
    sparse = bm.summarize(_samples([30.0] * 10, step=10), 0, 100)
    assert not sparse["valid"]


def test_window_excludes_warmup():
    samples = _samples([5.0] * 30) + _samples([40.0] * 60, start=30)
    s = bm.summarize(samples, 30, 89)
    assert s["avg_fps"] == 40.0


def _row(kind, preset, avg, low, gpu="AMD Radeon RX 9070 XT", exit_code=0, rid="klbf_lab_amd"):
    summ = bm.summarize(_samples([avg] * 99 + [low]), 0, 99)
    return bm.make_row(kind, {"id": rid, "name": "KLBF"}, preset, {"gpu_name": gpu, "vram_total_mb": 16384}, summ, "t", exit_code)


def test_best_presets_learns_from_own_results():
    rows = [
        _row("bench", "klbf_amd_safe", 20, 10),
        _row("bench", "klbf_amd_fsr_framegen", 30, 15),
        _row("session", "amd_rdna3_speed", 40, 30),  # one session is not enough evidence
        _row("bench", "klbf_amd_fsr_framegen", 90, 80, gpu="NVIDIA GeForce RTX 4070"),  # other GPU ignored
    ]
    best = bm.best_presets(rows, "amd radeon rx 9070 xt")
    assert best["klbf_lab_amd"]["preset"] == "klbf_amd_fsr_framegen" and best["klbf_lab_amd"]["benches"] == 1
    rows.append(_row("session", "amd_rdna3_speed", 40, 30))
    assert bm.best_presets(rows, "AMD Radeon RX 9070 XT")["klbf_lab_amd"]["preset"] == "amd_rdna3_speed"


def test_crashes_count_against_a_preset():
    rows = [_row("bench", "a", 30, 25), _row("bench", "b", 31, 25), _row("session", "b", 0, 0, exit_code=3221225477)]
    best = bm.best_presets(rows, "AMD Radeon RX 9070 XT")
    assert best["klbf_lab_amd"]["preset"] == "a"


def test_history_and_cap():
    rows = []
    for i in range(bm.MAX_RESULTS + 5):
        rows = bm.add_result(rows, {"runtime_id": "x" if i % 2 else "y", "i": i})
    assert len(rows) == bm.MAX_RESULTS
    h = bm.history_for(rows, "x", limit=3)
    assert len(h) == 3 and h[0]["i"] > h[1]["i"]
