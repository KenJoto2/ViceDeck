"""Runtimes' own benchmarks and per-runtime compatibility verdicts (stdlib only, pure logic + file reads).

Two runtimes measure themselves; ViceDeck starts them in that mode and reads the result instead of guessing:

* **KLBF Lab BM-v1** (PastiiJay/klbf-lab, docs/klbf/BENCH-BM-V1.md): ``KLBF_BENCH=bm-v1`` runs a fixed 5:00 scene
  from save slot 1 with input locked, then writes ``bench-results/KLBF-Bench-BM-v1-<date>-<serial>.json`` next to
  ``victory.exe`` (or in ``KLBF_BENCH_DIR``) and exits. Fields used: ``stamp`` (CERTIFIED / PARTIAL / INVALID),
  ``fps.avg|median|low_1pct``, ``duration_s``, ``freezes_over_200ms``, ``serial``, ``share``.
* **VIctory-Hydra world bench** (ToLIManl/VIctory-Hydra, crates/victory-gpu/src/bench.rs):
  ``VICTORY_BENCH_WORLD_S=<s>`` waits for the first world frame, warms up, measures, prints
  ``BENCH_RESULT: boot_s=.. world_s=.. frames=.. median_fps=.. mean_fps=.. p99_ms=..`` and exits 0
  (``BENCH_TIMEOUT:`` and exit 3 when the world never appears).

Verdicts (like RPCS3 / Ryujinx compatibility lists, but from *your* runs on *your* GPU):
``plays`` / ``in_game`` / ``starts`` / ``broken`` / ``untested``.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_KV = re.compile(r"([a-z_0-9]+)=([-\d.]+)")
KLBF_GLOB = "KLBF-Bench-BM-v1*.json"
PLAYS_FPS = 25.0
PLAYS_MIN_S = 600


def parse_hydra_line(line: str) -> dict[str, Any] | None:
    """``BENCH_RESULT`` / ``BENCH_WORLD_ENTERED`` / ``BENCH_TIMEOUT`` lines from VIctory-Hydra, else None."""
    text = str(line or "")
    for tag, event in (("BENCH_RESULT:", "result"), ("BENCH_WORLD_ENTERED:", "world_entered"), ("BENCH_TIMEOUT:", "timeout")):
        i = text.find(tag)
        if i >= 0:
            vals: dict[str, Any] = {"event": event}
            for k, v in _KV.findall(text[i + len(tag):]):
                try:
                    vals[k] = float(v)
                except ValueError:
                    continue
            return vals
    return None


def hydra_summary(res: dict[str, Any]) -> dict[str, Any]:
    """BENCH_RESULT -> ViceDeck summary (same keys as benchmark.summarize). Hydra prints no 1 % low, so it is
    approximated from the p99 frame time (1000 / p99_ms) and labelled that way in the UI."""
    frames = int(res.get("frames") or 0)
    mean = float(res.get("mean_fps") or 0)
    p99 = float(res.get("p99_ms") or 0)
    out = {"method": "Hydra world bench", "samples": frames, "duration_s": round(float(res.get("world_s") or 0), 1),
           "valid": frames >= 300 and mean > 0}
    if out["valid"]:
        out.update(avg_fps=round(mean, 2), median_fps=round(float(res.get("median_fps") or 0), 2),
                   low1_fps=round(1000.0 / p99, 2) if p99 > 0 else 0.0, low1_from_p99=True, p99_ms=round(p99, 1), freezes=0,
                   boot_s=round(float(res.get("boot_s") or 0), 1))
    else:
        out["reason"] = f"Only {frames} frames measured; not comparable."
    return out


def newest_klbf_result(results_dir: Path, since_ts: float = 0.0) -> Path | None:
    d = Path(results_dir)
    if not d.is_dir():
        return None
    try:
        files = [p for p in d.glob(KLBF_GLOB) if p.is_file() and p.stat().st_mtime >= since_ts]
    except OSError:
        return None
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def read_klbf_result(path: Path) -> dict[str, Any]:
    """KLBF BM-v1 result JSON -> ViceDeck summary. Only CERTIFIED runs count as comparable (KLBF's own rule)."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as e:
        return {"method": "KLBF BM-v1", "valid": False, "reason": f"Could not read the result file ({e})."}
    if not isinstance(d, dict) or d.get("bench") != "KLBF Lab Bench" or not isinstance(d.get("fps"), dict):
        return {"method": "KLBF BM-v1", "valid": False, "reason": "Not a KLBF Lab Bench result file."}
    fps = d["fps"]
    stamp = str(d.get("stamp") or "")
    out: dict[str, Any] = {"method": "KLBF BM-v1", "stamp": stamp, "serial": str(d.get("serial") or ""),
                           "share": str(d.get("share") or ""), "duration_s": float(d.get("duration_s") or 0),
                           "samples": int(d.get("frames") or 0), "valid": stamp == "CERTIFIED", "file": Path(path).name}
    try:
        out.update(avg_fps=round(float(fps.get("avg") or 0), 2), median_fps=round(float(fps.get("median") or 0), 2),
                   low1_fps=round(float(fps.get("low_1pct") or 0), 2), freezes=int(d.get("freezes_over_200ms") or 0))
    except (TypeError, ValueError):
        out.update(valid=False, reason="Result file has unreadable fps figures.")
    if not out["valid"] and "reason" not in out:
        out["reason"] = {"PARTIAL": "Stopped before 5:00 (F10 or window closed); not comparable.",
                         "INVALID": "5:00 done but a KLBF check failed (black frames, a long stall or device lost)."}.get(
            stamp, f"Verdict '{stamp or 'none'}'; only CERTIFIED runs are compared.")
    return out


def verdict(sessions: list[dict[str, Any]], bench_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compatibility verdict for one runtime on one GPU from its history rows and bench rows (newest first)."""
    benches = [b for b in bench_rows if (b.get("summary") or {}).get("valid")]
    best_bench = max((float(b["summary"].get("avg_fps") or 0) for b in benches), default=0.0)
    if not sessions and not benches:
        return {"verdict": "untested", "label": "Not tried yet", "why": "No sessions on this PC yet."}
    reached = [s for s in sessions if s.get("reached_game") or s.get("avg_fps")]
    long_good = [s for s in reached if int(s.get("duration_s") or 0) >= PLAYS_MIN_S and float(s.get("avg_fps") or 0) >= PLAYS_FPS]
    if best_bench >= PLAYS_FPS or long_good:
        why = f"Benchmark {best_bench:.0f} fps avg." if best_bench >= PLAYS_FPS else \
            f"{len(long_good)} session(s) of 10+ min at {max(float(s['avg_fps']) for s in long_good):.0f} fps or more."
        return {"verdict": "plays", "label": "Plays", "why": why}
    if reached or benches:
        top = max([float(s.get("avg_fps") or 0) for s in reached] + [best_bench])
        return {"verdict": "in_game", "label": "In game", "why": f"Reaches gameplay; best average so far {top:.0f} fps." if top else "Reaches gameplay."}
    recent = sessions[:3]
    if recent and all(s.get("ended") == "crash" for s in recent):
        crash = next((s.get("crash") for s in recent if s.get("crash")), "")
        return {"verdict": "broken", "label": "Crashes", "why": f"The last {len(recent)} start(s) crashed before gameplay{f': {crash}' if crash else ''}."}
    return {"verdict": "starts", "label": "Starts", "why": "Starts, but no fps output was seen, so ViceDeck can't tell if it reached gameplay."}
