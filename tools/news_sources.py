#!/usr/bin/env python3
"""Edit the shared News sources list (X handles, RSS feeds, #topics) with version control.

Writes app/news_sources.json and its byte-identical Pages copy ui/news_sources.json.

Usage:
    python tools/news_sources.py list
    python tools/news_sources.py add <handle> [--label "Name"] [--tags runtime,dev]
    python tools/news_sources.py remove <handle>
    python tools/news_sources.py add-topic "#Topic"      | remove-topic "#Topic"
    python tools/news_sources.py add-feed <https-url> [--label ..] | remove-feed <url>
    python tools/news_sources.py check   # validate + verify app/ and ui/ copies match

Handles must match ^[A-Za-z0-9_]{1,15}$ (a leading @ or an x.com URL is accepted).
Then commit the two files: git add app/news_sources.json ui/news_sources.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "app"))

import newsfeed  # noqa: E402

APP_FILE = REPO_ROOT / "app" / "news_sources.json"
UI_FILE = REPO_ROOT / "ui" / "news_sources.json"


def _read(path: Path) -> dict:
    if not path.is_file():
        return newsfeed.empty()
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write(data: dict) -> None:
    clean, problems = newsfeed.validate(data)
    if problems:
        for p in problems:
            print(f"warning: {p}", file=sys.stderr)
    text = newsfeed.dumps(clean)
    for p in (APP_FILE, UI_FILE):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {APP_FILE.relative_to(REPO_ROOT)} and {UI_FILE.relative_to(REPO_ROOT)}")


def cmd_list(data: dict) -> int:
    clean, problems = newsfeed.validate(data)
    print(f"X handles ({len(clean['x_handles'])}):")
    for h in clean["x_handles"]:
        ex = "  [example]" if h.get("example") else ""
        print(f"  @{h['handle']:<16} {h['label']}  tags={','.join(h['tags']) or '-'}{ex}")
    print(f"RSS feeds ({len(clean['rss_feeds'])}):")
    for f in clean["rss_feeds"]:
        print(f"  {f['url']}  ({f['label']})")
    print(f"Topics: {' '.join(clean['topics']) or '-'}")
    for p in problems:
        print(f"warning: {p}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("check")
    a = sub.add_parser("add")
    a.add_argument("handle")
    a.add_argument("--label", default="")
    a.add_argument("--tags", default="")
    r = sub.add_parser("remove")
    r.add_argument("handle")
    at = sub.add_parser("add-topic")
    at.add_argument("topic")
    rt = sub.add_parser("remove-topic")
    rt.add_argument("topic")
    af = sub.add_parser("add-feed")
    af.add_argument("url")
    af.add_argument("--label", default="")
    rf = sub.add_parser("remove-feed")
    rf.add_argument("url")
    args = ap.parse_args(argv)

    data = _read(APP_FILE)
    if args.cmd == "list":
        return cmd_list(data)
    if args.cmd == "check":
        _, problems = newsfeed.validate(data)
        ok = True
        for p in problems:
            print(f"problem: {p}")
            ok = False
        if not UI_FILE.is_file() or UI_FILE.read_bytes() != APP_FILE.read_bytes():
            print("problem: ui/news_sources.json differs from app/news_sources.json (run any edit command to resync)")
            ok = False
        print("ok" if ok else "news_sources.json needs attention")
        return 0 if ok else 1

    data.setdefault("x_handles", [])
    data.setdefault("rss_feeds", [])
    data.setdefault("topics", [])
    if args.cmd == "add":
        h = newsfeed.normalize_handle(args.handle)
        if not h:
            print(f"error: invalid X handle {args.handle!r} (want ^[A-Za-z0-9_]{{1,15}}$)", file=sys.stderr)
            return 2
        tags = [t for t in args.tags.replace(" ", ",").split(",") if t]
        rows = [x for x in data["x_handles"] if newsfeed.normalize_handle(str((x or {}).get("handle", "") if isinstance(x, dict) else x)).lower() != h.lower()]
        existing = next((x for x in data["x_handles"] if isinstance(x, dict) and newsfeed.normalize_handle(str(x.get("handle", ""))).lower() == h.lower()), None)
        entry = {"handle": h, "label": args.label or (existing or {}).get("label") or h, "tags": tags or (existing or {}).get("tags") or []}
        if existing is not None:
            idx = data["x_handles"].index(existing)
            rows.insert(idx, entry)
            print(f"updated @{h}")
        else:
            rows.append(entry)
            print(f"added @{h}")
        data["x_handles"] = rows
    elif args.cmd == "remove":
        h = newsfeed.normalize_handle(args.handle) or args.handle.lstrip("@")
        before = len(data["x_handles"])
        data["x_handles"] = [x for x in data["x_handles"] if newsfeed.normalize_handle(str(x.get("handle", "") if isinstance(x, dict) else x)).lower() != h.lower()]
        if len(data["x_handles"]) == before:
            print(f"error: @{h} is not in the list", file=sys.stderr)
            return 1
        print(f"removed @{h}")
    elif args.cmd == "add-topic":
        t = args.topic if args.topic.startswith("#") else f"#{args.topic}"
        if not newsfeed.TOPIC_RE.match(t):
            print(f"error: invalid topic {args.topic!r}", file=sys.stderr)
            return 2
        if t.lower() not in {str(x).lower() for x in data["topics"]}:
            data["topics"].append(t)
    elif args.cmd == "remove-topic":
        t = args.topic if args.topic.startswith("#") else f"#{args.topic}"
        data["topics"] = [x for x in data["topics"] if str(x).lower() != t.lower()]
    elif args.cmd == "add-feed":
        if not args.url.startswith("https://"):
            print("error: feed URL must start with https://", file=sys.stderr)
            return 2
        data["rss_feeds"] = [f for f in data["rss_feeds"] if (f.get("url") if isinstance(f, dict) else f) != args.url]
        data["rss_feeds"].append({"url": args.url, "label": args.label or args.url})
    elif args.cmd == "remove-feed":
        data["rss_feeds"] = [f for f in data["rss_feeds"] if (f.get("url") if isinstance(f, dict) else f) != args.url]
    _write(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
