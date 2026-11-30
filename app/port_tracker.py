"""Port Tracker: how close each runtime is to playing Miami Simulator like the console does (stdlib only, pure logic).

Every number carries the evidence tier it came from, so the UI never mixes guesses with measurements:

* ``you``       measured on this PC by ViceDeck (session history + benchmark rows, see benchmark.py / runtime_bench.py)
* ``community`` verified by PortWatch (``verification == "portwatch"`` in https://portwatch-vi.xyz/data/tracker.json)
* ``claim``     self-reported by a fork's author or one tester (README / forum); shown, never counted

Stages (pass/fail checkpoints, no percentage): a stage is filled by the best tier that proves it.
An estimate (``claim``) can never fill a stage or win a ranking.
"""
from __future__ import annotations

import re
from typing import Any

TIERS = ("you", "community", "claim", "none")
CONSOLE_FPS = 30.0       # the console version's frame-rate target; stage 5/6 use it
STAGE4_FPS = 20.0
STAGE5_MIN_S = 600       # "30 fps for 10 minutes"
PARITY_MIN = 0.95        # PortWatch story / render / stability scores needed for 1:1
STALE_DAYS = 30          # evidence older than this is shown as stale (still counts, but flagged)

STAGES = (
    {"id": "boots", "n": 1, "label": "Boots", "need": "The runtime starts the game without crashing at once."},
    {"id": "menu", "n": 2, "label": "Menus", "need": "The game reaches its menus."},
    {"id": "world", "n": 3, "label": "In world", "need": "The open world is on screen (the runtime prints fps, or PortWatch confirmed it)."},
    {"id": "fps20", "n": 4, "label": "20+ fps", "need": f"{STAGE4_FPS:.0f} fps or more on average in a fair run, counting only frames the game draws (no frame generation)."},
    {"id": "fps30", "n": 5, "label": "30 fps, 10 min", "need": f"{CONSOLE_FPS:.0f} fps for 10+ minutes (or a {CONSOLE_FPS:.0f} fps benchmark), no frame generation."},
    {"id": "parity", "n": 6, "label": "1:1", "need": "Console frame rate held without frame generation, also on a first run with an empty shader cache; picture matches, story finishable, no crashes."},
)

_SAFE = re.compile(r"[^\w\s.,:;()/+%&'\"!?#@-]", re.UNICODE)


def _clean(text: Any, limit: int = 220) -> str:
    """Feed text is untrusted: plain characters only, collapsed whitespace, length-capped, game title neutralised."""
    t = _SAFE.sub("", str(text or ""))
    t = re.sub(r"\bGTA\s*(VI|6)\b|\bGrand Theft Auto\s*(VI|6)?\b", "Miami Simulator", t, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", t).strip()[:limit]


def _num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------- community (PortWatch)

def normalize_portwatch(raw: dict[str, Any]) -> dict[str, Any]:
    """tracker.json -> {"updated", "efforts": [...]} with only the fields the tracker shows."""
    out = []
    for eff in (raw or {}).get("efforts") or []:
        if not isinstance(eff, dict):
            continue
        g = eff.get("gta") or eff.get("game") or {}
        if not isinstance(g, dict):
            g = {}
        ver = str(eff.get("verification") or "").strip().lower()
        stab = g.get("stability")
        out.append({
            "id": _clean(eff.get("id"), 60),
            "name": _clean(eff.get("name") or eff.get("repo"), 60),
            "repo": _clean(eff.get("repo"), 100),
            "verified": ver == "portwatch",
            "verification": ver or "self-reported",
            "removed": bool(eff.get("nuked")),
            "private": not str(eff.get("repo") or "").strip(),
            "gpu": [_clean(x, 20) for x in (eff.get("gpu") or []) if x][:4],
            "fps": round(_num(g.get("fps")), 1),
            "loads": _num(g.get("loads")), "boots": _num(g.get("boots")), "menu": _num(g.get("menu")),
            "world": _num(g.get("world")), "playable": _num(g.get("playable")),
            "story": _num(g.get("story")), "render": _num(g.get("render")),
            "stability": None if isinstance(stab, str) else round(_num(stab), 2),
            "cold_cache": bool(g.get("cold_cache") or g.get("coldCache")),  # a first-run (empty shader cache) result; PortWatch doesn't publish one yet
            "assessed_at": _clean(eff.get("assessedAt"), 20),
            "summary": _clean(eff.get("summary"), 260),
            "highlights": [_clean(x, 200) for x in (eff.get("highlights") or [])][:3],
            "blockers": [_clean(x, 200) for x in (eff.get("blockers") or [])][:3],
        })
    return {"updated": _clean((raw or {}).get("updated"), 30), "efforts": out}


_FG = re.compile(r"frame[ -]?gen", re.IGNORECASE)
_NO_FG = re.compile(r"(without|no|off|disabled)\s+(any\s+)?frame[ -]?gen|frame[ -]?gen(eration)?\s+(off|disabled)", re.IGNORECASE)


def frame_gen_fps(eff: dict[str, Any]) -> bool:
    """True when a build's notes mention frame generation without saying its fps was measured without it.
    Generated frames raise the counter but not responsiveness, so that fps can't fill an fps stage."""
    text = " . ".join([str(eff.get("summary") or ""), *map(str, eff.get("highlights") or []), *map(str, eff.get("blockers") or [])])
    return bool(_FG.search(text)) and not _NO_FG.search(text)


def rendered_fps(eff: dict[str, Any]) -> float:
    return 0.0 if frame_gen_fps(eff) else _num(eff.get("fps"))


def evidence_age_days(date_text: str, now: Any = None) -> int | None:
    import datetime as _dt
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(date_text or ""))
    if not m:
        return None
    now = now or _dt.datetime.now(_dt.timezone.utc)
    then = _dt.datetime(int(m[1]), int(m[2]), int(m[3]), tzinfo=_dt.timezone.utc)
    return max(0, (now - then).days)


def community_tier(eff: dict[str, Any]) -> str:
    return "community" if eff.get("verified") else "claim"


def match_effort(runtime: dict[str, Any], efforts: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Same repo as the runtime's upstream, else the repo's name inside the runtime's name/id (MiniVI, cool_fox...)."""
    up = str(runtime.get("upstream") or "").strip().lower()
    live = [e for e in efforts if not e.get("removed")]
    if up:
        for e in live:
            if e.get("repo", "").lower() == up:
                return e
    hay = f"{runtime.get('id', '')} {runtime.get('name', '')}".lower().replace("-", "_")
    for e in live:
        tail = e.get("repo", "").split("/")[-1].lower().replace("-", "_")
        if len(tail) >= 4 and tail not in ("victory", "anybox") and tail in hay:
            return e
    return None


# --------------------------------------------------------------------------- your PC

def local_evidence(runtime_id: str, sessions: list[dict[str, Any]], bench_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Best fair numbers for one runtime on this GPU. ``sessions``/``bench_rows`` are already filtered to it."""
    valid = [r for r in bench_rows if (r.get("summary") or {}).get("valid")]
    benches = [r for r in valid if r.get("kind") in ("bench", "runtime_bench")]
    pool = benches or valid
    best = max(pool, key=lambda r: _num((r.get("summary") or {}).get("avg_fps")), default=None)
    s = (best or {}).get("summary") or {}
    long30 = [x for x in sessions if int(x.get("duration_s") or 0) >= STAGE5_MIN_S and _num(x.get("avg_fps")) >= CONSOLE_FPS]
    peaks = [x for x in sessions if x.get("vram_peak_mb") or x.get("ram_peak_gb")]
    last = sessions[0] if sessions else None
    return {
        "runtime_id": runtime_id,
        "runs": len(sessions), "fair_runs": len(valid), "benchmarks": len(benches),
        "started": any(x.get("ended") == "ok" or int(x.get("duration_s") or 0) >= 20 or x.get("reached_game") for x in sessions) or bool(valid),
        "reached_game": any(x.get("reached_game") or _num(x.get("avg_fps")) > 0 for x in sessions) or bool(valid),
        "avg_fps": round(_num(s.get("avg_fps")), 1) if best else None,
        "low1_fps": round(_num(s.get("low1_fps")), 1) if best else None,
        "low1_from_p99": bool(s.get("low1_from_p99")),
        "freezes": s.get("freezes") if best else None,
        "duration_s": s.get("duration_s") if best else None,
        "method": s.get("method") or "", "stamp": s.get("stamp") or "",
        "best_kind": (best or {}).get("kind") or "",
        "score": (best or {}).get("score"),
        "rough_fps": None if best else (round(max((_num(x.get("avg_fps")) for x in sessions), default=0.0), 1) or None),
        "long30": bool(long30) or (bool(benches) and _num(s.get("avg_fps")) >= CONSOLE_FPS),
        "vram_peak_mb": max((int(x.get("vram_peak_mb") or 0) for x in peaks), default=0) or None,
        "ram_peak_gb": max((_num(x.get("ram_peak_gb")) for x in peaks), default=0.0) or None,
        "last": last,
    }


# --------------------------------------------------------------------------- stages

def _stage_checks(loc: dict[str, Any] | None, eff: dict[str, Any] | None) -> dict[str, tuple[bool, bool]]:
    """{stage_id: (proved_on_this_pc, proved_by_feed)}."""
    loc = loc or {}
    e = eff or {}
    fps = rendered_fps(e)
    stab = e.get("stability")
    avg = _num(loc.get("avg_fps"))
    return {
        "boots": (bool(loc.get("started")), _num(e.get("boots")) >= 1),
        "menu": (bool(loc.get("reached_game")), _num(e.get("menu")) >= 1),
        "world": (bool(loc.get("reached_game")), _num(e.get("world")) >= 1),
        "fps20": (avg >= STAGE4_FPS, fps >= STAGE4_FPS and _num(e.get("playable")) >= 1),
        "fps30": (bool(loc.get("long30")), fps >= CONSOLE_FPS and stab is not None and stab >= 0.9),
        # 1:1 also needs a first-run (cold shader cache) result: the console never stutters on new shaders.
        "parity": (False, bool(e.get("cold_cache")) and fps >= CONSOLE_FPS and min(_num(e.get("story")), _num(e.get("render")), _num(stab)) >= PARITY_MIN),
    }


def stage_ladder(locals_: list[dict[str, Any]], efforts: list[dict[str, Any]], now: Any = None) -> dict[str, Any]:
    """Overall ladder across every runtime: each stage takes the best tier anyone reached, with who proved it and when."""
    stages = []
    for st in STAGES:
        best_tier, proof, date = "none", "", ""
        for loc in locals_:
            if _stage_checks(loc, None)[st["id"]][0]:
                best_tier, proof = "you", loc.get("name") or loc.get("runtime_id", "")
                date = str((loc.get("last") or {}).get("when") or "")[:10]
                break
        if best_tier == "none":
            for tier in ("community", "claim"):
                hits = [e for e in efforts if not e.get("removed") and community_tier(e) == tier and _stage_checks(None, e)[st["id"]][1]]
                if hits:
                    top = max(hits, key=lambda e: _num(e.get("fps")))
                    best_tier = tier
                    proof = f"{top.get('name') or top.get('repo')}" + (f" · {top['fps']:g} fps" if top.get("fps") else "")
                    date = str(top.get("assessed_at") or "")[:10]
                    break
        age = evidence_age_days(date, now)
        stages.append({**st, "tier": best_tier, "proof": proof, "date": date, "age_days": age, "stale": age is not None and age > STALE_DAYS})
    current = 0
    for s in stages:
        if s["tier"] in ("you", "community"):
            current = s["n"]
        else:
            break
    you_stage = max((runtime_stage(loc, None) for loc in locals_), default=0)
    feed_stage = max((runtime_stage(None, e) for e in efforts if not e.get("removed") and community_tier(e) == "community"), default=0)
    return {"stages": stages, "current": current, "total": len(STAGES),
            "current_label": stages[current - 1]["label"] if current else "Not started",
            "you_stage": you_stage, "community_stage": feed_stage}


def recent_sessions(history: list[dict[str, Any]], n: int = 10) -> dict[str, Any]:
    """Crash count over the newest sessions on this GPU (history is newest first)."""
    rows = list(history or [])[:n]
    crashes = [r for r in rows if r.get("ended") == "crash"]
    return {"sessions": len(rows), "crashes": len(crashes), "last_crash": str((crashes[0] if crashes else {}).get("crash") or "")}


def runtime_stage(loc: dict[str, Any] | None, eff: dict[str, Any] | None) -> int:
    """Highest contiguous stage this one runtime has proven (you or community)."""
    n = 0
    checks = _stage_checks(loc, eff)
    for st in STAGES:
        you, feed = checks[st["id"]]
        if you or (feed and eff and community_tier(eff) == "community"):
            n = st["n"]
        else:
            break
    return n


# --------------------------------------------------------------------------- leaderboard

def leaderboard(runtimes: list[dict[str, Any]], locals_by_id: dict[str, dict[str, Any]], verdicts: dict[str, Any],
                efforts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per runtime ViceDeck knows, plus PortWatch efforts with an fps figure that no runtime matched."""
    rows, used = [], set()
    for rt in runtimes:
        rid = str(rt.get("id") or "")
        loc = locals_by_id.get(rid)
        eff = match_effort(rt, efforts)
        if eff:
            used.add(eff.get("repo") or eff.get("name"))
        v = verdicts.get(rid) or {"verdict": "untested", "label": "Not tried yet", "why": "No sessions on this PC yet."}
        rows.append({
            "kind": "runtime", "runtime_id": rid, "name": str(rt.get("name") or rid), "family": rt.get("family") or "",
            "vendor": rt.get("vendor") or "", "upstream": rt.get("upstream") or "", "installed": bool(rt.get("installed", True)),
            "verdict": v.get("verdict"), "verdict_label": v.get("label"), "verdict_why": v.get("why"),
            "you": loc, "community": eff, "stage": runtime_stage(loc, eff),
        })
    for e in efforts:
        if e.get("removed") or (e.get("repo") or e.get("name")) in used or not e.get("fps"):
            continue
        rows.append({"kind": "community", "runtime_id": "", "name": e.get("name") or e.get("repo"), "family": "", "vendor": "/".join(e.get("gpu") or []),
                     "upstream": e.get("repo") or "", "installed": False, "verdict": "untested", "verdict_label": "Not in ViceDeck",
                     "verdict_why": "Tracked by PortWatch; add it under Repositories to test it here.", "you": None, "community": e,
                     "stage": runtime_stage(None, e)})

    def key(r: dict[str, Any]) -> tuple:
        you = r.get("you") or {}
        e = r.get("community") or {}
        mine = _num(you.get("score")) if you.get("score") is not None else _num(you.get("avg_fps"))
        feed = _num(e.get("fps")) if e and e.get("verified") else 0.0
        return (-(1 if you.get("avg_fps") else 0), -mine, -r["stage"], -feed, r["name"].lower())
    rows.sort(key=key)
    return rows


def pc_summary(hw: dict[str, Any], last: dict[str, Any] | None, low_overhead: bool) -> dict[str, Any]:
    """Live hardware plus the newest session's numbers, with honest notes about what was not sampled."""
    hw = hw or {}
    last = last or {}
    vram_peak = last.get("vram_peak_mb")
    notes = []
    if not vram_peak:
        if low_overhead:
            notes.append("VRAM is not sampled during play while Low-overhead game mode is on (Settings → Performance).")
        elif "nvidia" not in str(hw.get("gpu_name") or "").lower():
            notes.append("VRAM use can only be read on NVIDIA cards today.")
        else:
            notes.append("No VRAM peak recorded yet: play once with this version.")
    vt = int(hw.get("vram_total_mb") or 0)
    if vram_peak and vt and vram_peak >= 0.92 * vt:
        notes.append("VRAM was nearly full, so textures spill into system RAM and fps dips.")
    return {
        "gpu": hw.get("gpu_name") or "", "driver": hw.get("driver") or hw.get("driver_version") or "",
        "vram_total_mb": vt or None, "ram_total_gb": hw.get("ram_total_gb") or None,
        "last": {k: last.get(k) for k in ("when", "runtime_name", "runtime_id", "duration_s", "avg_fps", "low1_fps",
                                           "vram_peak_mb", "ram_peak_gb", "ended", "crash", "reached_game")} if last else None,
        "notes": notes,
    }
