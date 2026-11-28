#!/usr/bin/env python3
"""Refresh the committed GitHub stats snapshot used by the curated repo list.

Writes ``ui/data/repo-stats.json`` (stars, forks, last push, description, license)
for every repo in ``app/config.example.json`` (tracked_repos + runtime upstreams)
plus the optional community list ``ui/community/repos.json``. The Pages preview and
the live app show these numbers labelled "snapshot as of <generated_at>", so they
never pretend to be live.

Run by the maintainer or CI with a token (GITHUB_TOKEN / GH_TOKEN); without one it
uses the unauthenticated API (60 requests/hour). It fails soft: if api.github.com is
unreachable or rate-limited, previously captured entries are kept and the script
exits 0 (pass --strict to exit 1 instead). Stdlib only.

Usage:
    python tools/refresh_repo_stats.py [--out ui/data/repo-stats.json] [--strict] [--limit N]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG = REPO_ROOT / "app" / "config.example.json"
COMMUNITY = REPO_ROOT / "ui" / "community" / "repos.json"
DEFAULT_OUT = REPO_ROOT / "ui" / "data" / "repo-stats.json"
SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
API = "https://api.github.com/repos/"


def collect_slugs(config_path: Path = CONFIG, community_path: Path = COMMUNITY) -> list[str]:
    slugs: list[str] = []

    def add(s: Any) -> None:
        v = str(s or "").strip().removesuffix(".git")
        m = re.search(r"github\.com[/:]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", v)
        if m:
            v = m.group(1).removesuffix(".git")
        if SLUG_RE.match(v) and v.lower() not in {x.lower() for x in slugs}:
            slugs.append(v)

    try:
        cfg = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        cfg = {}
    for r in cfg.get("tracked_repos") or []:
        add((r or {}).get("repo"))
    for r in cfg.get("runtimes") or []:
        add((r or {}).get("upstream"))
    try:
        com = json.loads(community_path.read_text(encoding="utf-8-sig"))
        rows = com.get("repos") if isinstance(com, dict) else com
        for r in rows or []:
            add(r.get("repo") if isinstance(r, dict) else r)
    except (OSError, ValueError, AttributeError):
        pass
    return slugs


def fetch_repo(slug: str, token: str, timeout: float = 10.0) -> dict[str, Any]:
    req = urllib.request.Request(API + slug, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "ViceDeck-repo-stats",
        "X-GitHub-Api-Version": "2022-11-28",
        **({"Authorization": f"Bearer {token}"} if token else {}),
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        d = json.loads(resp.read().decode("utf-8"))
    lic = (d.get("license") or {}).get("spdx_id") or ""
    return {
        "stars": int(d.get("stargazers_count") or 0),
        "forks": int(d.get("forks_count") or 0),
        "open_issues": int(d.get("open_issues_count") or 0),
        "pushed_at": d.get("pushed_at") or "",
        "description": (d.get("description") or "")[:300],
        "license": "" if lic == "NOASSERTION" else lic,
        "default_branch": d.get("default_branch") or "",
        "archived": bool(d.get("archived")),
        "fork": bool(d.get("fork")),
        "parent": ((d.get("parent") or {}).get("full_name") or ""),
    }


def load_snapshot(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and isinstance(data.get("repos"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "generated_at": None, "source": "api.github.com", "repos": {}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--strict", action="store_true", help="exit 1 when nothing could be fetched")
    ap.add_argument("--limit", type=int, default=0, help="only refresh the first N repos")
    args = ap.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    slugs = collect_slugs()
    if args.limit:
        slugs = slugs[: args.limit]
    snap = load_snapshot(args.out)
    repos: dict[str, Any] = dict(snap.get("repos") or {})
    ok = failed = 0
    for slug in slugs:
        try:
            repos[slug] = fetch_repo(slug, token)
            ok += 1
        except urllib.error.HTTPError as exc:
            failed += 1
            if exc.code == 404:
                repos[slug] = {**repos.get(slug, {}), "missing": True}
            print(f"warn: {slug}: HTTP {exc.code}", file=sys.stderr)
            if exc.code in (401, 403, 429) and not ok:
                print("warn: GitHub API refused (rate limit or auth); keeping previous snapshot", file=sys.stderr)
                break
        except (urllib.error.URLError, OSError, ValueError) as exc:
            failed += 1
            print(f"warn: {slug}: {exc}", file=sys.stderr)
            if not ok:
                print("warn: api.github.com unreachable; keeping previous snapshot", file=sys.stderr)
                break
    if not ok:
        print(f"no stats fetched ({failed} failure(s)); {args.out} left unchanged")
        return 1 if args.strict else 0
    tracked = {s.lower() for s in slugs} if not args.limit else None
    if tracked is not None:
        repos = {k: v for k, v in repos.items() if k.lower() in tracked}
    out = {
        "version": 1,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "api.github.com",
        "note": "Snapshot written by tools/refresh_repo_stats.py; numbers are not live.",
        "repos": dict(sorted(repos.items(), key=lambda kv: kv[0].lower())),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {args.out} ({ok} refreshed, {failed} failed, {len(repos)} total)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
