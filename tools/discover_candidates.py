#!/usr/bin/env python3
"""Daily discovery of new repos for review (run by .github/workflows/discover.yml).

    python tools/discover_candidates.py                 # live GitHub search (uses $GITHUB_TOKEN if set)
    python tools/discover_candidates.py --fixtures DIR  # offline: DIR/*.json are saved search responses
    python tools/discover_candidates.py --dry-run       # print the ranking, write nothing

Reads community/discovery.json (keywords, topics, min_stars, pushed_within_days, rejected),
queries the GitHub search API, drops anything already curated (app/config.example.json),
on the community list (community/repos.json) or rejected, and merges the results into
community/candidates.json (+ the byte-identical ui/ copy) with a per-day star history.
Candidates are ranked by 7-day star growth, then stars. They are review-only: nothing
here ever adds to the community list; a human suggests/accepts them.

API text is untrusted: only a handful of fields are kept, slugs are re-validated and
descriptions are cleaned and truncated (see community_repos.sanitize_candidate).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "app"))

import community_repos as cm  # noqa: E402

SEARCH_URL = "https://api.github.com/search/repositories"
DISCOVERY_REL = "community/discovery.json"


def load_config(root: Path) -> dict[str, Any]:
    raw = json.loads((root / DISCOVERY_REL).read_text(encoding="utf-8"))
    def _int(key: str, default: int, lo: int, hi: int) -> int:
        v = raw.get(key, default)
        return max(lo, min(hi, v)) if isinstance(v, int) and not isinstance(v, bool) else default
    return {
        "keywords": [str(k).strip()[:80] for k in raw.get("keywords", []) if str(k).strip()][:20],
        "topics": [str(t).strip().lower()[:50] for t in raw.get("topics", []) if str(t).strip()][:20],
        "min_stars": _int("min_stars", 3, 0, 100000),
        "pushed_within_days": _int("pushed_within_days", 120, 1, 3650),
        "per_query": _int("per_query", 30, 1, 100),
        "max_candidates": _int("max_candidates", 60, 1, 500),
        "forget_after_days": _int("forget_after_days", 30, 1, 365),
        "rejected": [s for s in (cm.try_normalize(r) for r in raw.get("rejected", [])) if s],
    }


def build_queries(cfg: dict[str, Any], today: dt.date) -> list[tuple[str, str]]:
    """[(label, q)] for the search API."""
    since = (today - dt.timedelta(days=cfg["pushed_within_days"])).isoformat()
    tail = f"pushed:>={since} stars:>={cfg['min_stars']} archived:false"
    out = [(kw, f"{kw} in:name,description,readme {tail}") for kw in cfg["keywords"]]
    out += [(f"topic:{t}", f"topic:{t} {tail}") for t in cfg["topics"]]
    return out


def extract_items(api: Any) -> list[dict[str, Any]]:
    """Sanitized rows from one search response (keeps only what we use)."""
    items = api.get("items") if isinstance(api, dict) else None
    out: list[dict[str, Any]] = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        info = cm.summarize_repo_api(it)
        if not info.get("full_name") or info["archived"] or info["disabled"] or info["private"]:
            continue
        topics = [t for t in (it.get("topics") or []) if isinstance(t, str)]
        out.append({"repo": info["full_name"], "stars": info["stars"], "pushed_at": info["pushed_at"],
                    "license": info["license"], "description": info["description"], "topics": topics})
    return out


def search(q: str, per_page: int, token: str = "", timeout: int = 20) -> dict[str, Any]:
    url = f"{SEARCH_URL}?{urllib.parse.urlencode({'q': q, 'sort': 'updated', 'order': 'desc', 'per_page': per_page})}"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "vicedeck-discovery", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as resp:
        return json.loads(resp.read(5 * 1024 * 1024).decode("utf-8"))


def growth(history: dict[str, int], today: dt.date, days: int = 7) -> int:
    """Stars gained since the oldest history point within *days* (0 with a single point)."""
    if not history:
        return 0
    cutoff = (today - dt.timedelta(days=days)).isoformat()
    window = sorted((d, s) for d, s in history.items() if d >= cutoff)
    if len(window) < 2:
        return 0
    return window[-1][1] - window[0][1]


def merge_snapshot(prev: list[dict[str, Any]], found: list[tuple[str, dict[str, Any]]], today: dt.date,
                   excluded: set[str], forget_after_days: int = 30, max_candidates: int = 60) -> list[dict[str, Any]]:
    """Fold today's search hits into the previous candidates and rank them."""
    day = today.isoformat()
    by_key: dict[str, dict[str, Any]] = {}
    for c in prev:
        clean = cm.sanitize_candidate(c)
        if clean and clean["repo"].lower() not in excluded:
            by_key[clean["repo"].lower()] = clean
    for label, item in found:
        key = item["repo"].lower()
        if key in excluded:
            continue
        cur = by_key.get(key) or {"repo": item["repo"], "first_seen": day, "history": {}, "matched": []}
        cur.update({k: item[k] for k in ("stars", "pushed_at", "license", "description", "topics")})
        cur["repo"] = item["repo"]
        cur["last_seen"] = day
        cur["history"] = {**(cur.get("history") or {}), day: item["stars"]}
        if label not in cur["matched"]:
            cur["matched"] = (cur.get("matched") or []) + [label]
        by_key[key] = cur
    forget = (today - dt.timedelta(days=forget_after_days)).isoformat()
    rows = []
    for c in by_key.values():
        if (c.get("last_seen") or "") < forget:
            continue
        c["growth_7d"] = growth(c.get("history") or {}, today)
        clean = cm.sanitize_candidate(c)
        if clean:
            rows.append(clean)
    rows.sort(key=lambda r: (-r["growth_7d"], -r["stars"], r["repo"].lower()))
    return rows[:max_candidates]


def excluded_slugs(root: Path, cfg: dict[str, Any]) -> set[str]:
    cfg_json = json.loads((root / "app" / "config.example.json").read_text(encoding="utf-8-sig"))
    out = {s.lower() for s in cm.tracked_slugs(cfg_json)}
    lst = root / cm.LIST_REL
    if lst.exists():
        out |= {str(e.get("repo", "")).lower() for e in cm.parse_document(lst.read_text(encoding="utf-8"))}
    out |= {r.lower() for r in cfg["rejected"]}
    return out


def load_previous(root: Path) -> list[dict[str, Any]]:
    path = root / cm.CANDIDATES_REL
    if not path.exists():
        return []
    doc, _problems = cm.sanitize_candidates_doc(path.read_text(encoding="utf-8"))
    return doc["candidates"]


def write_candidates(root: Path, day: str, rows: list[dict[str, Any]]) -> str:
    text = cm.dumps_candidates(day, rows)
    for rel in (cm.CANDIDATES_REL, cm.UI_CANDIDATES_REL):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
    return text


def collect(cfg: dict[str, Any], today: dt.date, fixtures: Path | None, token: str) -> tuple[list[tuple[str, dict[str, Any]]], list[str]]:
    found: list[tuple[str, dict[str, Any]]] = []
    errors: list[str] = []
    if fixtures is not None:
        for f in sorted(fixtures.glob("*.json")):
            try:
                api = json.loads(f.read_text(encoding="utf-8"))
            except ValueError as exc:
                errors.append(f"{f.name}: {exc}")
                continue
            found += [(f.stem, it) for it in extract_items(api)]
        return found, errors
    for label, q in build_queries(cfg, today):
        try:
            found += [(label, it) for it in extract_items(search(q, cfg["per_query"], token))]
        except (urllib.error.URLError, OSError, ValueError) as exc:
            errors.append(f"{label}: {exc}")
    return found, errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(REPO_ROOT))
    ap.add_argument("--fixtures", help="directory of saved search responses (*.json) instead of the network")
    ap.add_argument("--date", help="override today (YYYY-MM-DD)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.root)
    today = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
    cfg = load_config(root)
    found, errors = collect(cfg, today, Path(args.fixtures) if args.fixtures else None, os.environ.get("GITHUB_TOKEN", ""))
    for e in errors:
        print(f"warning: {e}", file=sys.stderr)
    if not found and errors and not args.fixtures:
        print("error: every search failed; leaving candidates.json untouched", file=sys.stderr)
        return 1
    rows = merge_snapshot(load_previous(root), found, today, excluded_slugs(root, cfg),
                          cfg["forget_after_days"], cfg["max_candidates"])
    for r in rows[:15]:
        print(f"{r['growth_7d']:+5d} ★{r['stars']:<6} {r['repo']}  [{', '.join(r['matched'])}]")
    if args.dry_run:
        return 0
    write_candidates(root, today.isoformat(), rows)
    print(f"wrote {len(rows)} candidate(s) -> {cm.CANDIDATES_REL} + {cm.UI_CANDIDATES_REL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
