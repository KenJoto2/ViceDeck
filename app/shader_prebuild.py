"""Crash-proof shader / pipeline pre-build bookkeeping (stdlib only, no process handling here).

Idea credited to KLBF Lab (PastiiJay/klbf-lab): the GPU driver's shader compiler can crash on a few
pipelines. Instead of giving up, ViceDeck reruns the runtime's own resumable pre-build
(``victory translate --cache --pipelines``), learns which pipeline was being compiled when it crashed,
and passes those to the runtime as ``VICTORY_SKIP_PIPELINES`` on the next attempt and when playing.

This module is pure logic so it can be tested without a GPU:

* ``parse_progress(line)``: ``(done, total)`` or ``(pct, 100)`` from runtime output, else ``None``;
* ``suspect_pipeline(lines)``: the pipeline hash being compiled just before a crash;
* skip list load / save / merge (one 16-hex id per line, ``#`` comments allowed);
* ``record_attempt`` / ``should_retry``: per-runtime state kept in ``workspace/cache/prebuild_state.json``.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

PIPELINE_ID_RE = re.compile(r"\b(?:0x)?([0-9a-fA-F]{16})\b")
_RATIO_RE = re.compile(r"(\d{1,7})\s*(?:/|of)\s*(\d{1,7})")
_PCT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
_CONTEXT_WORDS = ("pipeline", "pso", "shader", "compil", "translat", "dxil")
CRASH_HINTS = ("amdxc64", "nvwgf2umx", "igc64", "access violation", "0xc0000005", "device removed", "dxgi_error", "panicked", "exception")
DEFAULT_MAX_ATTEMPTS = 6
CRASH_FILE_NAMES = ("prebuild-crashed.txt", "skip-pipelines.txt")


def parse_progress(line: str) -> tuple[int, int] | None:
    low = line.lower()
    if not any(w in low for w in _CONTEXT_WORDS):
        return None
    m = _RATIO_RE.search(line)
    if m:
        done, total = int(m.group(1)), int(m.group(2))
        if 0 < total and done <= total:
            return done, total
    m = _PCT_RE.search(line)
    if m:
        pct = float(m.group(1))
        if 0 <= pct <= 100:
            return int(pct), 100
    return None


def suspect_pipeline(lines: list[str], window: int = 60) -> str:
    """Hash of the pipeline that was being compiled when the process died ("" if unclear).

    Looks at the last ``window`` lines, newest first, for a 16-hex id on a line that talks about a
    pipeline / shader. A crash-hint line (driver DLL, access violation) in the tail makes the guess
    stronger but is not required: an exit while compiling is enough.
    """
    tail = [ln for ln in lines[-window:] if ln.strip()]
    for ln in reversed(tail):
        low = ln.lower()
        if any(w in low for w in _CONTEXT_WORDS):
            m = PIPELINE_ID_RE.search(ln)
            if m:
                return m.group(1).lower()
    return ""


def crash_hint(lines: list[str], window: int = 40) -> str:
    for ln in reversed(lines[-window:]):
        low = ln.lower()
        for h in CRASH_HINTS:
            if h in low:
                return ln.strip()[:200]
    return ""


def load_skip(path: Path) -> list[str]:
    out: list[str] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return out
    for raw in re.split(r"[\s,;]+", re.sub(r"#[^\n]*", "", text)):
        m = PIPELINE_ID_RE.fullmatch(raw.strip())
        if m and m.group(1).lower() not in out:
            out.append(m.group(1).lower())
    return out


def save_skip(path: Path, ids: list[str], note: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    head = "# Pipelines skipped because they crashed the GPU driver's shader compiler (ViceDeck).\n"
    if note:
        head += f"# {note}\n"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(head + "".join(f"{i}\n" for i in dict.fromkeys(ids)), encoding="utf-8")
    tmp.replace(path)


def merge_crash_files(paths: list[Path]) -> list[str]:
    """Union of pipeline ids from the runtime's own crash files (e.g. KLBF's prebuild-crashed.txt)."""
    ids: list[str] = []
    for p in paths:
        for i in load_skip(p):
            if i not in ids:
                ids.append(i)
    return ids


def skip_env_value(ids: list[str], existing: str = "") -> str:
    """Comma-separated list for VICTORY_SKIP_PIPELINES, merged with a value the user already set."""
    merged: list[str] = []
    for raw in re.split(r"[\s,;]+", existing or "") + list(ids):
        m = PIPELINE_ID_RE.fullmatch(str(raw).strip())
        if m and m.group(1).lower() not in merged:
            merged.append(m.group(1).lower())
    return ",".join(merged)


def new_state(runtime_id: str, runtime_head: str = "") -> dict[str, Any]:
    return {"runtime_id": runtime_id, "runtime_head": runtime_head, "attempts": [], "status": "running",
            "progress": None, "skipped": [], "completed_at": "", "message": ""}


def record_attempt(state: dict[str, Any], exit_code: int | None, lines: list[str], cancelled: bool = False,
                   at: str = "") -> dict[str, Any]:
    """Update ``state`` after one run of the pre-build; returns the attempt record."""
    prog = None
    for ln in reversed(lines[-200:]):
        prog = parse_progress(ln)
        if prog:
            break
    suspect = "" if (cancelled or exit_code == 0) else suspect_pipeline(lines)
    att = {"at": at, "exit_code": exit_code, "progress": list(prog) if prog else None, "suspect": suspect,
           "hint": "" if exit_code == 0 else crash_hint(lines), "cancelled": cancelled}
    state.setdefault("attempts", []).append(att)
    if prog:
        state["progress"] = list(prog)
    if suspect and suspect not in state.setdefault("skipped", []):
        state["skipped"].append(suspect)
    if cancelled:
        state["status"], state["message"] = "cancelled", "Cancelled. Run it again to resume where it stopped."
    elif exit_code == 0:
        state["status"], state["completed_at"] = "done", at
        n = len(state.get("skipped") or [])
        state["message"] = "Pre-build finished." + (f" {n} pipeline(s) that crashed the driver are skipped." if n else "")
    return att


def should_retry(state: dict[str, Any], max_attempts: int = DEFAULT_MAX_ATTEMPTS) -> tuple[bool, str]:
    """Retry after a crash while it keeps making progress or learning a new crashing pipeline."""
    atts = state.get("attempts") or []
    if not atts:
        return True, ""
    last = atts[-1]
    if last.get("cancelled") or last.get("exit_code") == 0:
        return False, ""
    if len(atts) >= max_attempts:
        return False, f"Stopped after {len(atts)} attempts. Update your GPU driver or runtime, then run it again; it resumes."
    if len(atts) >= 2:
        prev = atts[-2]
        learned = bool(last.get("suspect")) and last.get("suspect") != prev.get("suspect")
        moved = last.get("progress") and last.get("progress") != prev.get("progress")
        if not learned and not moved:
            return False, "Crashed twice at the same point without a pipeline to skip. See the log; try a lighter preset or a newer driver."
    return True, ""


def crash_file_candidates(*dirs: Path) -> list[Path]:
    out: list[Path] = []
    for d in dirs:
        if not d:
            continue
        for n in CRASH_FILE_NAMES:
            p = Path(d) / n
            if p not in out:
                out.append(p)
    return out
