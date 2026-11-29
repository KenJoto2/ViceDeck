"""Launch timeline and session history (stdlib only, pure logic plus a small JSON file helper).

* **Timeline:** what PLAY is doing right now, step by step, instead of a single toast:
  back up saves -> stage mods -> start runtime -> compile shaders (first run of a build) -> in game.
  Each step is ``pending`` / ``active`` / ``done`` / ``skipped`` / ``failed`` with a one-line detail.
* **History:** every session that started, newest first (``workspace/cache/session_history.json``,
  last 30): when, how long, runtime, launch mode, preset or overrides, average fps, how it ended.
  "Launch same again" replays the stored ``launch`` block (runtime, mode, preset, overrides).
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

HISTORY_KEEP = 30
STEPS = (
    ("backup", "Back up saves"),
    ("stage", "Stage mods"),
    ("start", "Start runtime"),
    ("shaders", "Compile shaders"),
    ("in_game", "Game running"),
)
STATES = ("pending", "active", "done", "skipped", "failed")


def new_timeline(cold_cache: bool) -> dict[str, Any]:
    steps = [{"id": sid, "label": label, "state": "pending", "detail": ""} for sid, label in STEPS]
    if not cold_cache:
        steps[3].update(state="skipped", detail="Shaders for this runtime build are already compiled.")
    return {"started": time.time(), "steps": steps, "done": False}


def set_step(tl: dict[str, Any] | None, sid: str, state: str, detail: str | None = None) -> None:
    if not isinstance(tl, dict) or state not in STATES:
        return
    for st in tl.get("steps") or []:
        if st["id"] == sid:
            st["state"] = state
            if detail is not None:
                st["detail"] = str(detail)[:200]
            st["at"] = round(time.time() - float(tl.get("started") or time.time()), 1)
    if sid == "in_game" and state in ("done", "failed"):
        tl["done"] = True


def first_frame(tl: dict[str, Any] | None, fps: float) -> None:
    """The runtime printed its first fps line: shaders (if compiling) are under way and the game is running."""
    if not isinstance(tl, dict) or tl.get("done"):
        return
    by = {s["id"]: s for s in tl.get("steps") or []}
    if by.get("shaders", {}).get("state") == "pending":
        set_step(tl, "shaders", "active", "First start of this build: fps is low while shaders compile, then rises.")
    set_step(tl, "in_game", "done", f"{fps:.0f} fps")


def end_timeline(tl: dict[str, Any] | None, exit_code: int, crash_title: str = "") -> None:
    if not isinstance(tl, dict):
        return
    for st in tl.get("steps") or []:
        if st["state"] == "active":
            st["state"] = "done"
        elif st["state"] == "pending":
            st["state"] = "failed" if exit_code else "skipped"
            if exit_code and not st.get("detail"):
                st["detail"] = crash_title or f"Exited with code {exit_code} before this step."
    tl["done"] = True
    tl["exit_code"] = exit_code


def history_row(meta: dict[str, Any], summary: dict[str, Any] | None, exit_code: int, crash: dict[str, Any] | None,
                end: float | None = None) -> dict[str, Any]:
    end = end or time.time()
    start = float(meta.get("start") or end)
    rt = meta.get("runtime") or {}
    s = summary or {}
    return {
        "when": time.strftime("%Y-%m-%d %H:%M", time.localtime(start)),
        "start": round(start, 1),
        "duration_s": int(max(0.0, end - start)),
        "runtime_id": str(rt.get("id") or ""),
        "runtime_name": str(rt.get("name") or rt.get("id") or ""),
        "launch": dict(meta.get("launch") or {}),
        "avg_fps": s.get("avg_fps") if s.get("samples") or s.get("valid") else None,
        "low1_fps": s.get("low1_fps") if s.get("valid") else None,
        "cold_cache": bool(meta.get("cold_cache")),
        "reached_game": bool(meta.get("reached_game")),
        "gpu": str((meta.get("gpu") or {}).get("gpu_name") or ""),
        "exit_code": int(exit_code),
        "ended": "ok" if exit_code == 0 else "crash",
        "crash": str((crash or {}).get("title") or "") if exit_code else "",
        "vram_peak_mb": int(meta.get("vram_peak_mb") or 0) or None,
        "ram_peak_gb": float(meta.get("ram_peak_gb") or 0) or None,
    }


def load_history(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []
    except Exception:
        return []


def add_history(path: Path, row: dict[str, Any], keep: int = HISTORY_KEEP) -> list[dict[str, Any]]:
    rows = [row, *load_history(path)][:keep]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".session_history.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=1)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return rows
