"""Benchmark + play-session results and "best preset for this PC" (stdlib only, pure logic).

Samples come from the runtime's own fps lines (``FPS_RE`` in server.py): ``(t_seconds, fps, frame_ms)``.

* ``summarize(samples, start, end)``: avg fps, 1% low, frame-time p99, freezes, coverage and a
  validity flag. Method "VD-Bench-1": warm-up excluded by the caller, freezes = a gap of more than
  ``FREEZE_GAP_S`` between fps reports or a report under ``FREEZE_FPS`` (idea credited to KLBF Lab's
  BM-v1: fixed length, avg + 1% low + freezes, report honestly).
* results history: one row per benchmark or play session, keyed by runtime x preset x GPU x driver.
* ``best_presets(results, gpu)``: per runtime, the preset with the best score on this GPU, preferring
  benchmarks over sessions and needing a minimum of evidence, so recommendations improve from your
  own runs instead of a vendor guess.
"""
from __future__ import annotations

import statistics
from typing import Any

METHOD = "VD-Bench-1"
FREEZE_GAP_S = 2.5
FREEZE_FPS = 1.0
MIN_SESSION_S = 60
MIN_SAMPLES = 20
MAX_RESULTS = 400
DURATIONS = (60, 120, 180, 300)


def summarize(samples: list[tuple[float, float, float]], start: float | None = None, end: float | None = None) -> dict[str, Any]:
    win = [s for s in samples if (start is None or s[0] >= start) and (end is None or s[0] <= end)]
    span = (end if end is not None else (win[-1][0] if win else 0.0)) - (start if start is not None else (win[0][0] if win else 0.0))
    out: dict[str, Any] = {"method": METHOD, "samples": len(win), "duration_s": round(max(0.0, span), 1)}
    if len(win) < 2:
        out.update(valid=False, reason="The runtime reported no fps (it may not print fps lines, or the game did not reach gameplay).")
        return out
    fps = [s[1] for s in win]
    ms = [s[2] for s in win if s[2] > 0]
    freezes = sum(1 for a, b in zip(win, win[1:]) if b[0] - a[0] > FREEZE_GAP_S) + sum(1 for f in fps if f < FREEZE_FPS)
    low_n = max(1, len(fps) // 100)
    low1 = statistics.fmean(sorted(fps)[:low_n])
    p99 = sorted(ms)[min(len(ms) - 1, int(len(ms) * 0.99))] if ms else 0.0
    covered = sum(min(b[0] - a[0], FREEZE_GAP_S) for a, b in zip(win, win[1:]))
    out.update(
        avg_fps=round(statistics.fmean(fps), 2), low1_fps=round(low1, 2), median_fps=round(statistics.median(fps), 2),
        max_fps=round(max(fps), 2), p99_frame_ms=round(p99, 2), freezes=freezes,
        coverage=round(covered / span, 2) if span > 0 else 0.0,
    )
    out["valid"] = len(win) >= MIN_SAMPLES and out["coverage"] >= 0.6
    if not out["valid"]:
        out["reason"] = "Too few fps reports in the window for a fair number." if len(win) < MIN_SAMPLES else "Too many gaps in fps reports (loading screens or a stall)."
    return out


def score(row: dict[str, Any]) -> float:
    """Single number for ranking: average fps, pulled down by poor lows and freezes."""
    s = row.get("summary") or {}
    avg, low = float(s.get("avg_fps") or 0), float(s.get("low1_fps") or 0)
    dur_min = max(1.0, float(s.get("duration_s") or 60) / 60)
    freeze_rate = float(s.get("freezes") or 0) / dur_min
    return round(0.7 * avg + 0.3 * low - 2.0 * freeze_rate, 2)


def make_row(kind: str, runtime: dict[str, Any], preset_id: str, gpu: dict[str, Any], summary: dict[str, Any],
             at: str, exit_code: int | None = None, runtime_build: str = "", env_digest: str = "") -> dict[str, Any]:
    return {
        "kind": kind, "at": at, "runtime_id": runtime.get("id"), "runtime_name": runtime.get("name"),
        "family": runtime.get("family"), "runtime_build": runtime_build, "preset": preset_id,
        "gpu": str(gpu.get("gpu_name") or ""), "vram_mb": int(gpu.get("vram_total_mb") or 0),
        "driver": str(gpu.get("driver_version") or ""), "env_digest": env_digest,
        "exit_code": exit_code, "summary": summary, "score": score({"summary": summary}) if summary.get("valid") else None,
    }


def add_result(results: list[dict[str, Any]], row: dict[str, Any]) -> list[dict[str, Any]]:
    results = [r for r in results if isinstance(r, dict)] + [row]
    return results[-MAX_RESULTS:]


def _same_gpu(a: str, b: str) -> bool:
    return bool(a) and bool(b) and a.strip().lower() == b.strip().lower()


def best_presets(results: list[dict[str, Any]], gpu_name: str, presets: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """{runtime_id: {preset, score, runs, kind, avg_fps, low1_fps, why}} from valid rows on this GPU.

    Benchmarks count fully; play sessions count at half weight and need two sessions. Rows from a
    crash (non-zero exit) count against the combo.
    """
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in results:
        if not _same_gpu(str(r.get("gpu") or ""), gpu_name):
            continue
        if presets is not None and r.get("preset") not in presets:
            continue
        groups.setdefault((str(r.get("runtime_id")), str(r.get("preset"))), []).append(r)
    best: dict[str, dict[str, Any]] = {}
    for (rid, pid), rows in groups.items():
        valid = [r for r in rows if (r.get("summary") or {}).get("valid") and r.get("score") is not None]
        benches = [r for r in valid if r.get("kind") in ("bench", "runtime_bench")]
        sessions = [r for r in valid if r.get("kind") == "session"]
        crashes = sum(1 for r in rows if r.get("exit_code") not in (None, 0))
        if not benches and len(sessions) < 2:
            continue
        weights = [(r["score"], 1.0) for r in benches] + [(r["score"], 0.5) for r in sessions]
        total_w = sum(w for _, w in weights)
        sc = sum(s * w for s, w in weights) / total_w - 5.0 * crashes / max(1, len(rows))
        avg = statistics.fmean(float(r["summary"]["avg_fps"]) for r in valid)
        low = statistics.fmean(float(r["summary"]["low1_fps"]) for r in valid)
        cand = {"preset": pid, "score": round(sc, 2), "runs": len(valid), "benches": len(benches), "crashes": crashes,
                "avg_fps": round(avg, 1), "low1_fps": round(low, 1),
                "why": f"{len(benches)} benchmark(s), {len(sessions)} session(s) on this GPU: {avg:.1f} fps avg, {low:.1f} 1% low"
                       + (f", {crashes} crash(es)" if crashes else "")}
        if rid not in best or cand["score"] > best[rid]["score"]:
            best[rid] = cand
    return best


def history_for(results: list[dict[str, Any]], runtime_id: str = "", limit: int = 30) -> list[dict[str, Any]]:
    rows = [r for r in results if not runtime_id or r.get("runtime_id") == runtime_id]
    return list(reversed(rows[-limit:]))
