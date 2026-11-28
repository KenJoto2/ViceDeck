"""Shared News sources (X/Twitter handles, RSS feeds, #topics) for ViceDeck.

The version-controlled list lives in ``app/news_sources.json`` (with a byte-identical
copy in ``ui/news_sources.json`` for the GitHub Pages preview). It is the shared
default every install sees; a user's own follows stay local in ``config.json``
(``twitter_feed``) and are merged on top here. Stdlib only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
TAG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")
TOPIC_RE = re.compile(r"^#[A-Za-z0-9_]{1,50}$")
MAX_HANDLES = 200

_APP_DIR = Path(__file__).resolve().parent
DEFAULT_PATHS = (_APP_DIR / "news_sources.json", _APP_DIR.parent / "ui" / "news_sources.json")

_CACHE: dict[str, Any] = {"key": None, "data": None}


def normalize_handle(value: str) -> str:
    """'@Foo_Bar' / 'https://x.com/Foo_Bar' -> 'Foo_Bar'; returns '' when invalid."""
    v = str(value or "").strip()
    m = re.match(r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/?(?:[?#].*)?$", v, re.I)
    if m:
        v = m.group(1)
    v = v.lstrip("@").strip()
    return v if HANDLE_RE.match(v) else ""


def _clean_tags(tags: Any) -> list[str]:
    if isinstance(tags, str):
        tags = [t for t in re.split(r"[,\s]+", tags) if t]
    out: list[str] = []
    for t in tags if isinstance(tags, list) else []:
        s = str(t).strip().lower().lstrip("#")
        if TAG_RE.match(s) and s not in out:
            out.append(s)
    return out[:8]


def validate(data: Any) -> tuple[dict[str, Any], list[str]]:
    """Return (clean_data, problems). Invalid entries are dropped, never fatal."""
    problems: list[str] = []
    if not isinstance(data, dict):
        return empty(), ["news_sources root must be a JSON object"]
    clean = empty()
    if "_note" in data:
        clean["_note"] = str(data.get("_note") or "")
    seen: set[str] = set()
    for idx, row in enumerate(data.get("x_handles") or []):
        if isinstance(row, str):
            row = {"handle": row}
        if not isinstance(row, dict):
            problems.append(f"x_handles[{idx}] is not an object")
            continue
        h = normalize_handle(str(row.get("handle") or ""))
        if not h:
            problems.append(f"x_handles[{idx}] has an invalid handle {row.get('handle')!r} (want ^[A-Za-z0-9_]{{1,15}}$)")
            continue
        if h.lower() in seen:
            problems.append(f"x_handles[{idx}] duplicates @{h}")
            continue
        seen.add(h.lower())
        entry: dict[str, Any] = {"handle": h, "label": str(row.get("label") or h).strip()[:80], "tags": _clean_tags(row.get("tags"))}
        if row.get("example"):
            entry["example"] = True
        clean["x_handles"].append(entry)
    for idx, row in enumerate(data.get("rss_feeds") or []):
        if isinstance(row, str):
            row = {"url": row}
        url = str((row or {}).get("url") or "").strip() if isinstance(row, dict) else ""
        if not url.startswith("https://"):
            problems.append(f"rss_feeds[{idx}] must be an https:// URL")
            continue
        clean["rss_feeds"].append({"url": url, "label": str(row.get("label") or url).strip()[:80]})
    for t in data.get("topics") or []:
        s = str(t).strip()
        s = s if s.startswith("#") else f"#{s}"
        if TOPIC_RE.match(s) and s.lower() not in {x.lower() for x in clean["topics"]}:
            clean["topics"].append(s)
        else:
            problems.append(f"topic {t!r} skipped")
    for tpl in data.get("handle_feed_templates") or []:
        s = str(tpl).strip()
        if s.startswith("https://") and "{handle}" in s:
            clean["handle_feed_templates"].append(s)
        else:
            problems.append(f"handle_feed_template {tpl!r} must be https:// and contain {{handle}}")
    clean["x_handles"] = clean["x_handles"][:MAX_HANDLES]
    return clean, problems


def empty() -> dict[str, Any]:
    return {"version": 1, "x_handles": [], "rss_feeds": [], "topics": [], "handle_feed_templates": []}


def load(paths: tuple[Path, ...] | list[Path] | None = None) -> dict[str, Any]:
    """Load the first readable news_sources.json (cached by path + mtime)."""
    for p in paths or DEFAULT_PATHS:
        try:
            st = p.stat()
        except OSError:
            continue
        key = (str(p), st.st_mtime_ns, st.st_size)
        if _CACHE["key"] == key and _CACHE["data"] is not None:
            return json.loads(json.dumps(_CACHE["data"]))
        try:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        clean, _ = validate(raw)
        clean["_path"] = p.name
        _CACHE["key"], _CACHE["data"] = key, clean
        return json.loads(json.dumps(clean))
    return empty()


def merge_with_user(shared: dict[str, Any], user_cfg: dict[str, Any] | None) -> dict[str, Any]:
    """Merge the shared repo list with a user's local twitter_feed config.

    Returns {"x_handles": [{handle,label,tags,origin}], "handles": ["@h"...],
    "topics": [...], "rss_urls": [...], "rss_feeds": [{url,label,origin}], "muted": [...]}.
    Repo handles come first; the user's muted list hides shared entries locally.
    """
    user_cfg = user_cfg if isinstance(user_cfg, dict) else {}
    muted = {normalize_handle(m).lower() or str(m).strip().lower() for m in (user_cfg.get("muted") or []) if str(m).strip()}
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in shared.get("x_handles") or []:
        h = row["handle"]
        if h.lower() in seen or h.lower() in muted:
            continue
        seen.add(h.lower())
        rows.append({**row, "origin": "repo"})
    for raw in user_cfg.get("handles") or []:
        h = normalize_handle(str(raw))
        if not h or h.lower() in seen:
            continue
        seen.add(h.lower())
        rows.append({"handle": h, "label": h, "tags": ["followed"], "origin": "user"})
    topics: list[str] = []
    for t in list(shared.get("topics") or []) + list(user_cfg.get("topics") or []):
        s = str(t).strip()
        if s and s.lower() not in {x.lower() for x in topics} and s.lower() not in muted:
            topics.append(s)
    feeds: list[dict[str, Any]] = []
    for f in shared.get("rss_feeds") or []:
        feeds.append({**f, "origin": "repo"})
    for u in user_cfg.get("rss_urls") or []:
        s = str(u).strip()
        if s.startswith(("https://", "http://")) and s not in {f["url"] for f in feeds}:
            feeds.append({"url": s, "label": s, "origin": "user"})
    return {
        "x_handles": rows,
        "handles": [f"@{r['handle']}" for r in rows],
        "topics": topics,
        "rss_feeds": feeds,
        "rss_urls": [f["url"] for f in feeds],
        "muted": sorted(muted),
        "handle_feed_templates": list(shared.get("handle_feed_templates") or []),
    }


def dumps(data: dict[str, Any]) -> str:
    out = {k: v for k, v in data.items() if not k.startswith("_") or k == "_note"}
    ordered: dict[str, Any] = {}
    for k in ("_note", "version", "x_handles", "rss_feeds", "topics", "handle_feed_templates"):
        if k in out:
            ordered[k] = out[k]
    for k, v in out.items():
        ordered.setdefault(k, v)
    return json.dumps(ordered, indent=2, ensure_ascii=False) + "\n"
