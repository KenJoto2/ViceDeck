#!/usr/bin/env python3
"""Manage the community repo list (community/repos.json + ui/community/repos.json).

    python tools/community.py add <github-url-or-owner/repo> --by <name> --note "what it does"
                                  [--family F] [--vendor nvidia|amd|cross|standalone]
                                  [--category main|megafork|fork|standalone] [--license SPDX]
    python tools/community.py validate          # exit 1 on any problem (used by CI)
    python tools/community.py list [--status pending|accepted]
    python tools/community.py accept <owner/repo> [--license SPDX]
    python tools/community.py sync              # rewrite both copies in canonical form
    python tools/community.py from-issue --body-file issue.md --author <login>   # used by .github/workflows/community.yml
    python tools/community.py check-remote --slug owner/repo --json-file api.json [--apply] [--result-out r.json]
                                  # validate a saved `gh api repos/<slug>` response (exists, not archived,
                                  # pushed within 365 days, not a duplicate); --apply records stars/pushed_at/license

Both copies are always written together and kept byte-identical. Entries are sorted by
repo (case-insensitive). Repos already curated in app/config.example.json are rejected.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "app"))

import community_repos as cm  # noqa: E402  (app/community_repos.py)


class Store:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.main = self.root / cm.LIST_REL
        self.ui = self.root / cm.UI_LIST_REL
        self.config = self.root / "app" / "config.example.json"

    def load(self) -> list[dict]:
        if not self.main.exists():
            return []
        return cm.parse_document(self.main.read_text(encoding="utf-8"))

    def tracked(self) -> list[str]:
        if not self.config.exists():
            return []
        return cm.tracked_slugs(json.loads(self.config.read_text(encoding="utf-8-sig")))

    def save(self, entries: list[dict]) -> None:
        text = cm.dumps_document(entries)
        for path in (self.main, self.ui):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))


def _fail(msg: str) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return 1


def cmd_add(store: Store, args: argparse.Namespace) -> int:
    try:
        entry = cm.make_entry(args.repo, args.by, args.note, family=args.family or "", vendor=args.vendor or "",
                              category=args.category or "", license=args.license or "", added=args.date or "",
                              status=args.status)
    except cm.CommunityError as exc:
        return _fail(str(exc))
    return _insert(store, entry)


def _duplicate_reason(store: Store, slug: str) -> str:
    if cm.find_entry(store.load(), slug):
        return f"{slug} is already on the community list."
    if slug.lower() in {t.lower() for t in store.tracked()}:
        return f"{slug} is already curated in app/config.example.json tracked_repos."
    return ""


def _insert(store: Store, entry: dict) -> int:
    entries = store.load()
    dup = _duplicate_reason(store, entry["repo"])
    if dup:
        return _fail(dup)
    entries.append(entry)
    store.save(entries)
    print(f"added {entry['repo']} ({entry['status']}) -> {cm.LIST_REL} + {cm.UI_LIST_REL}")
    return 0


def cmd_from_issue(store: Store, args: argparse.Namespace) -> int:
    body = Path(args.body_file).read_text(encoding="utf-8") if args.body_file != "-" else sys.stdin.read()
    try:
        entry = cm.entry_from_issue(body, args.author, added=args.date or "")
        reason = _duplicate_reason(store, entry["repo"])
    except cm.CommunityError as exc:
        entry, reason = None, str(exc)
    if reason:
        _write_result(args.result_out, {"ok": False, "reasons": [reason], "repo": entry["repo"] if entry else "",
                                        "comment": f"Automated check could not accept this submission:\n\n- {reason}\n\nClosing it; open a new issue if something changes."})
        return _fail(reason)
    rc = _insert(store, entry)
    if rc == 0 and args.slug_out:
        Path(args.slug_out).write_text(entry["repo"] + "\n", encoding="utf-8")
    if rc == 0:
        _write_result(args.result_out, {"ok": True, "repo": entry["repo"], "reasons": [], "comment": ""})
    return rc


def _write_result(path: str | None, result: dict) -> None:
    if path:
        Path(path).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def cmd_check_remote(store: Store, args: argparse.Namespace) -> int:
    try:
        api = json.loads(Path(args.json_file).read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        api = {}
    entries = store.load()
    result = cm.check_remote(api, args.slug, entries, store.tracked(), today_date=args.date or None,
                             max_inactive_days=args.max_inactive_days)
    if result["ok"] and args.apply:
        entry = cm.find_entry(entries, result["requested"])
        if entry is None:
            result = {**result, "ok": False, "reasons": [f"{result['requested']} is not in the working list; run from-issue/add first."]}
            result["comment"] = cm.remote_check_comment(result)
        else:
            entries = [e for e in entries if e is not entry] + [cm.apply_remote(entry, result)]
            store.save(entries)
    _write_result(args.result_out, result)
    print(result["comment"])
    return 0 if result["ok"] else 2


def validate(store: Store) -> list[str]:
    problems: list[str] = []
    if not store.main.exists():
        return [f"{cm.LIST_REL} is missing"]
    raw = store.main.read_bytes()
    try:
        entries = cm.parse_document(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        return [f"{cm.LIST_REL}: {exc}"]
    problems.extend(cm.validate_list(entries, store.tracked()))
    # Compare text, not bytes: a Windows checkout with core.autocrlf turns LF into CRLF.
    if not problems and raw.decode("utf-8").replace("\r\n", "\n") != cm.dumps_document(entries):
        problems.append(f"{cm.LIST_REL} is not in canonical form (sorted, 2-space JSON); run: python tools/community.py sync")
    if not store.ui.exists():
        problems.append(f"{cm.UI_LIST_REL} is missing; run: python tools/community.py sync")
    elif store.ui.read_bytes() != raw:
        problems.append(f"{cm.UI_LIST_REL} differs from {cm.LIST_REL}; run: python tools/community.py sync")
    problems.extend(validate_candidates(store))
    return problems


def validate_candidates(store: Store) -> list[str]:
    """candidates.json is optional; when present both copies must match and every row must be valid."""
    main, ui = store.root / cm.CANDIDATES_REL, store.root / cm.UI_CANDIDATES_REL
    if not main.exists() and not ui.exists():
        return []
    if not main.exists() or not ui.exists() or main.read_bytes() != ui.read_bytes():
        return [f"{cm.UI_CANDIDATES_REL} must be a byte-identical copy of {cm.CANDIDATES_REL} (python tools/discover_candidates.py rewrites both)"]
    text = main.read_text(encoding="utf-8")
    doc, problems = cm.sanitize_candidates_doc(text)
    if not problems and text != cm.dumps_candidates(doc["generated_at"], doc["candidates"]):
        problems.append(f"{cm.CANDIDATES_REL} is not in canonical form; regenerate it with tools/discover_candidates.py")
    return [f"{cm.CANDIDATES_REL}: {p}" for p in problems]


def cmd_validate(store: Store, _args: argparse.Namespace) -> int:
    problems = validate(store)
    for p in problems:
        print(f"::error file={cm.LIST_REL}::{p}" if _in_actions() else f"problem: {p}")
    if problems:
        return 1
    n = len(store.load())
    print(f"ok: {n} community entr{'y' if n == 1 else 'ies'}, both copies identical")
    return 0


def _in_actions() -> bool:
    import os
    return os.environ.get("GITHUB_ACTIONS") == "true"


def cmd_list(store: Store, args: argparse.Namespace) -> int:
    for e in store.load():
        if args.status and e.get("status") != args.status:
            continue
        extra = " ".join(f"{k}={e[k]}" for k in cm.OPTIONAL_FIELDS if e.get(k))
        print(f"{e.get('status', '?'):9} {e.get('repo')}  by {e.get('submitted_by')}  {extra}\n          {e.get('note', '')}")
    return 0


def cmd_accept(store: Store, args: argparse.Namespace) -> int:
    entries = store.load()
    slug = cm.try_normalize(args.repo) or args.repo
    entry = cm.find_entry(entries, slug)
    if not entry:
        return _fail(f"{args.repo} is not on the community list.")
    entry["status"] = "accepted"
    if args.license:
        entry["license"] = args.license
    probs = cm.validate_entry(cm.canonical_entry(entry))
    if probs:
        return _fail("; ".join(probs))
    store.save(entries)
    lic = entry.get("license") or "none recorded (stays blocked from merges until set)"
    print(f"accepted {entry['repo']} (license: {lic})")
    return 0


def cmd_sync(store: Store, _args: argparse.Namespace) -> int:
    store.save(store.load())
    print(f"rewrote {cm.LIST_REL} and {cm.UI_LIST_REL}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(REPO_ROOT), help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", help="add a repo (status pending unless --status accepted)")
    a.add_argument("repo")
    a.add_argument("--by", required=True, help="who is submitting (GitHub handle or name)")
    a.add_argument("--note", required=True, help="one line: what the repo does")
    a.add_argument("--family")
    a.add_argument("--vendor", choices=cm.VENDORS)
    a.add_argument("--category", choices=cm.CATEGORIES)
    a.add_argument("--license", help="SPDX id, e.g. GPL-3.0-or-later")
    a.add_argument("--status", choices=cm.STATUSES, default="pending")
    a.add_argument("--date", help="YYYY-MM-DD (default today)")

    fi = sub.add_parser("from-issue", help="add a pending entry from a repo-submission issue body")
    fi.add_argument("--body-file", required=True)
    fi.add_argument("--author", required=True)
    fi.add_argument("--date")
    fi.add_argument("--slug-out", help="write the normalized slug to this file")
    fi.add_argument("--result-out", help="write {ok, reasons, comment} JSON here")

    cr = sub.add_parser("check-remote", help="validate a saved GitHub API repo response for a submission")
    cr.add_argument("--slug", required=True)
    cr.add_argument("--json-file", required=True, help="output of `gh api repos/<slug>` (empty/invalid = not found)")
    cr.add_argument("--apply", action="store_true", help="record stars/pushed_at/license (and a renamed slug) in the list")
    cr.add_argument("--result-out")
    cr.add_argument("--date", help="today's date for the activity check (YYYY-MM-DD)")
    cr.add_argument("--max-inactive-days", type=int, default=cm.MAX_INACTIVE_DAYS)

    sub.add_parser("validate", help="check both copies; exit 1 on problems")
    ls = sub.add_parser("list")
    ls.add_argument("--status", choices=cm.STATUSES)
    ac = sub.add_parser("accept")
    ac.add_argument("repo")
    ac.add_argument("--license")
    sub.add_parser("sync", help="rewrite both copies canonically")

    args = ap.parse_args(argv)
    store = Store(Path(args.root))
    handlers = {"add": cmd_add, "from-issue": cmd_from_issue, "check-remote": cmd_check_remote, "validate": cmd_validate, "list": cmd_list,
                "accept": cmd_accept, "sync": cmd_sync}
    try:
        return handlers[args.cmd](store, args)
    except (OSError, ValueError) as exc:
        return _fail(str(exc))


if __name__ == "__main__":
    sys.exit(main())
