"""Community repo list: pure helpers shared by the server, tools/community.py and tests.

The list lives in version control at ``community/repos.json`` (with a byte-identical
copy at ``ui/community/repos.json`` for the GitHub Pages preview). Anyone can propose
a repo through the GitHub issue form or a PR made with ``tools/community.py add``; a
maintainer flips ``status`` from ``pending`` to ``accepted``. Accepted entries are
merged into the curated catalog at runtime, tagged ``community``. They never overwrite
a curated ``tracked_repos`` entry, and an unknown/unreviewed license keeps them out of
merges (``combinable: false``) until someone records a compatible SPDX id.

Stdlib only; this module must not import server.py.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

SCHEMA_VERSION = 1
LIST_REL = "community/repos.json"
UI_LIST_REL = "ui/community/repos.json"
ISSUE_TEMPLATE = "repo-submission.yml"
ISSUE_LABEL = "repo-submission"

FIELD_ORDER = ("repo", "url", "submitted_by", "note", "family", "vendor", "category", "license", "stars", "pushed_at", "added", "status")
REQUIRED_FIELDS = ("repo", "url", "submitted_by", "note", "added", "status")
OPTIONAL_FIELDS = ("family", "vendor", "category", "license")
# Filled in by the intake bot from the GitHub API (tools/community.py check-remote --apply).
METADATA_FIELDS = ("stars", "pushed_at")
VENDORS = ("nvidia", "amd", "cross", "standalone")
CATEGORIES = ("main", "megafork", "fork", "standalone")
STATUSES = ("pending", "accepted")
MAX_NOTE = 280
MAX_SHORT = 64

_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_FAMILY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_SPDX_RE = re.compile(r"^[A-Za-z0-9.+-]{1,64}$")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_GITHUB_HOSTS = {"github.com", "www.github.com"}
# First path segments on github.com that are not user/org names.
_RESERVED_OWNERS = {
    "about", "apps", "collections", "enterprise", "explore", "features", "issues", "login",
    "marketplace", "new", "notifications", "orgs", "pricing", "pulls", "search", "settings",
    "sponsors", "topics", "trending", "users",
}

# Conservative fallback when no license checker is injected (the server passes its
# own SPDX firewall). Unknown/empty licenses are never combinable.
_FALLBACK_COMPATIBLE = {
    "GPL-3.0", "GPL-3.0-ONLY", "GPL-3.0-OR-LATER", "GPL-3.0+", "GPL-2.0-OR-LATER", "GPL-2.0+",
    "LGPL-2.1-OR-LATER", "LGPL-3.0", "LGPL-3.0-ONLY", "LGPL-3.0-OR-LATER",
    "MIT", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "APACHE-2.0", "ISC", "ZLIB", "MPL-2.0", "UNLICENSE", "0BSD",
}


class CommunityError(ValueError):
    """Raised for an invalid repo reference or entry."""


# --------------------------------------------------------------------------- slugs

def _check_slug(owner: str, name: str) -> str:
    if name.lower().endswith(".git"):
        name = name[:-4]
    if not _OWNER_RE.match(owner):
        raise CommunityError(f"'{owner}' is not a valid GitHub owner name.")
    if owner.lower() in _RESERVED_OWNERS:
        raise CommunityError(f"'{owner}' is a GitHub page, not a repository owner.")
    if not _NAME_RE.match(name) or name in (".", ".."):
        raise CommunityError(f"'{name}' is not a valid GitHub repository name.")
    return f"{owner}/{name}"


def normalize_repo(raw: Any) -> str:
    """Return the canonical ``owner/name`` slug for a GitHub reference.

    Accepts ``owner/name``, ``https://github.com/owner/name[/...][.git]``,
    ``github.com/owner/name``, ``git@github.com:owner/name.git`` and
    ``ssh://git@github.com/owner/name``. Anything on another host, or a malformed
    slug, raises :class:`CommunityError`.
    """
    txt = str(raw or "").strip().strip("<>\"'").strip()
    if not txt:
        raise CommunityError("Empty repository reference.")
    if any(ch.isspace() for ch in txt):
        raise CommunityError(f"'{txt}' contains whitespace; paste one repository at a time.")

    m = re.match(r"^git@([^:/]+):(.+)$", txt)
    if m:
        host, path = m.group(1).lower(), m.group(2)
        if host not in _GITHUB_HOSTS:
            raise CommunityError(f"Only GitHub repositories are accepted (got host '{host}').")
    else:
        if re.match(r"^(?:github\.com|www\.github\.com)/", txt, re.IGNORECASE):
            txt = "https://" + txt
        if re.match(r"^[a-z][a-z0-9+.-]*://", txt, re.IGNORECASE):
            parts = urlsplit(txt)
            host = (parts.hostname or "").lower()
            if parts.scheme.lower() not in ("http", "https", "ssh", "git"):
                raise CommunityError(f"Unsupported URL scheme '{parts.scheme}'.")
            if host not in _GITHUB_HOSTS:
                raise CommunityError(f"Only GitHub repositories are accepted (got host '{host or '?'}').")
            path = parts.path
        else:
            if ":" in txt or txt.startswith((".", "/", "~")) or "\\" in txt:
                raise CommunityError(f"'{txt}' is not a GitHub URL or owner/repo slug.")
            path = txt
            if path.count("/") != 1:
                raise CommunityError(f"'{txt}' must look like owner/repo.")
    segs = [s for s in path.strip("/").split("/") if s]
    if len(segs) < 2:
        raise CommunityError(f"'{raw}' does not name a repository (need owner/repo).")
    return _check_slug(segs[0], segs[1])


def try_normalize(raw: Any) -> str:
    try:
        return normalize_repo(raw)
    except CommunityError:
        return ""


def repo_url(slug: str) -> str:
    return f"https://github.com/{slug}"


def today() -> str:
    return _dt.date.today().isoformat()


# ------------------------------------------------------------------------- entries

def _clean_text(value: Any, limit: int) -> str:
    txt = _CONTROL_RE.sub("", str(value or "")).replace("\r", "").replace("\n", " ").strip()
    return re.sub(r"\s{2,}", " ", txt)[:limit].strip()


def make_entry(raw_repo: Any, submitted_by: str, note: str, *, family: str = "", vendor: str = "",
               category: str = "", license: str = "", added: str = "", status: str = "pending") -> dict[str, Any]:
    """Build a canonical entry dict (raises CommunityError on bad input)."""
    slug = normalize_repo(raw_repo)
    entry: dict[str, Any] = {
        "repo": slug,
        "url": repo_url(slug),
        "submitted_by": _clean_text(submitted_by, MAX_SHORT),
        "note": _clean_text(note, MAX_NOTE),
        "family": _clean_text(family, 32).lower(),
        "vendor": _clean_text(vendor, 16).lower(),
        "category": _clean_text(category, 16).lower(),
        "license": _clean_text(license, 64),
        "added": (added or today()).strip(),
        "status": (status or "pending").strip().lower(),
    }
    entry = canonical_entry(entry)
    problems = validate_entry(entry)
    if problems:
        raise CommunityError("; ".join(problems))
    return entry


def canonical_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Key order fixed by FIELD_ORDER; empty optional fields dropped; unknown keys kept last."""
    out: dict[str, Any] = {}
    for key in FIELD_ORDER:
        if key not in entry:
            continue
        val = entry[key]
        if key in OPTIONAL_FIELDS + METADATA_FIELDS and (val is None or str(val).strip() == ""):
            continue
        out[key] = val
    for key in sorted(k for k in entry if k not in FIELD_ORDER):
        out[key] = entry[key]
    return out


def _valid_date(value: str) -> bool:
    if not _DATE_RE.match(value or ""):
        return False
    try:
        _dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def validate_entry(entry: Any) -> list[str]:
    if not isinstance(entry, dict):
        return ["entry is not an object"]
    label = str(entry.get("repo") or "?")
    problems: list[str] = []
    for key in REQUIRED_FIELDS:
        if not isinstance(entry.get(key), str) or not entry.get(key, "").strip():
            problems.append(f"{label}: missing '{key}'")
    for key in entry:
        if key not in FIELD_ORDER:
            problems.append(f"{label}: unknown field '{key}'")
    stars = entry.get("stars")
    if stars is not None and (isinstance(stars, bool) or not isinstance(stars, int) or stars < 0):
        problems.append(f"{label}: 'stars' must be a non-negative integer")
    pushed = entry.get("pushed_at")
    if pushed is not None and not (isinstance(pushed, str) and _valid_date(pushed)):
        problems.append(f"{label}: pushed_at must be YYYY-MM-DD")
    for key in FIELD_ORDER:
        val = entry.get(key)
        if key == "stars":
            continue
        if val is not None and not isinstance(val, str):
            problems.append(f"{label}: '{key}' must be a string")
        elif isinstance(val, str) and _CONTROL_RE.search(val):
            problems.append(f"{label}: '{key}' contains control characters")
    repo = entry.get("repo")
    if isinstance(repo, str) and repo:
        canon = try_normalize(repo)
        if not canon:
            problems.append(f"{label}: invalid GitHub slug")
        elif canon != repo:
            problems.append(f"{label}: repo must be written as '{canon}'")
        elif entry.get("url") != repo_url(canon):
            problems.append(f"{label}: url must be '{repo_url(canon)}'")
    if isinstance(entry.get("note"), str) and len(entry["note"]) > MAX_NOTE:
        problems.append(f"{label}: note longer than {MAX_NOTE} characters")
    if isinstance(entry.get("submitted_by"), str) and len(entry["submitted_by"]) > MAX_SHORT:
        problems.append(f"{label}: submitted_by longer than {MAX_SHORT} characters")
    added = entry.get("added")
    if isinstance(added, str) and added:
        try:
            if not _DATE_RE.match(added):
                raise ValueError
            _dt.date.fromisoformat(added)
        except ValueError:
            problems.append(f"{label}: added must be YYYY-MM-DD")
    if entry.get("status") not in STATUSES and isinstance(entry.get("status"), str) and entry.get("status"):
        problems.append(f"{label}: status must be one of {', '.join(STATUSES)}")
    if entry.get("vendor") and entry.get("vendor") not in VENDORS:
        problems.append(f"{label}: vendor must be one of {', '.join(VENDORS)}")
    if entry.get("category") and entry.get("category") not in CATEGORIES:
        problems.append(f"{label}: category must be one of {', '.join(CATEGORIES)}")
    if isinstance(entry.get("family"), str) and entry.get("family") and not _FAMILY_RE.match(entry["family"]):
        problems.append(f"{label}: family must be a short lowercase id (a-z, 0-9, _ or -)")
    if isinstance(entry.get("license"), str) and entry.get("license") and not _SPDX_RE.match(entry["license"]):
        problems.append(f"{label}: license must be an SPDX id such as GPL-3.0-or-later")
    return problems


def sort_entries(entries: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted((canonical_entry(e) for e in entries), key=lambda e: (str(e.get("repo", "")).lower(), str(e.get("repo", ""))))


def validate_list(entries: Any, tracked: Iterable[str] = ()) -> list[str]:
    """Validate a whole list: per-entry checks, duplicates, clashes with curated repos."""
    if not isinstance(entries, list):
        return ["'repos' must be a list"]
    problems: list[str] = []
    seen: set[str] = set()
    tracked_l = {str(t).lower() for t in tracked if t}
    for entry in entries:
        problems.extend(validate_entry(entry))
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("repo") or "").lower()
        if not key:
            continue
        if key in seen:
            problems.append(f"{entry.get('repo')}: duplicate entry")
        seen.add(key)
        if key in tracked_l:
            problems.append(f"{entry.get('repo')}: already in app/config.example.json tracked_repos (curated)")
    return problems


# ---------------------------------------------------------------------- file format

def parse_document(text: str) -> list[dict[str, Any]]:
    """Parse repos.json text (object with 'repos', or a bare list)."""
    data = json.loads(text.lstrip("﻿")) if text.strip() else {"repos": []}
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("repos"), list):
        return data["repos"]
    raise CommunityError("repos.json must be an object with a 'repos' list")


def dumps_document(entries: Iterable[dict[str, Any]]) -> str:
    doc = {
        "schema_version": SCHEMA_VERSION,
        "about": "Community-submitted repos for the ViceDeck catalog. Edit with tools/community.py; see CONTRIBUTING.md.",
        "repos": sort_entries(entries),
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def tracked_slugs(config: Any) -> list[str]:
    repos = (config or {}).get("tracked_repos") if isinstance(config, dict) else None
    return [str(r.get("repo")) for r in (repos or []) if isinstance(r, dict) and r.get("repo")]


# --------------------------------------------------------------------- catalog merge

def _fallback_license_ok(spdx: str) -> tuple[bool, str]:
    norm = str(spdx or "").strip().upper()
    if not norm:
        return False, "No license recorded; blocked from merges until a maintainer reviews it."
    if norm in _FALLBACK_COMPATIBLE:
        return True, f"{spdx} is compatible with GPL-3.0-or-later."
    return False, f"License '{spdx}' needs manual review before merges."


def merge_into_catalog(curated: Iterable[dict[str, Any]], community: Iterable[dict[str, Any]],
                       license_ok: Callable[[str], tuple[bool, str]] | None = None,
                       include_pending: bool = False) -> list[dict[str, Any]]:
    """Return catalog rows for accepted community entries not already curated.

    Curated entries always win (matched case-insensitively) and are never modified.
    Each row is tagged ``community: True`` / ``source: "Community List"``; rows whose
    license is missing or fails *license_ok* get ``combinable: False`` and
    ``firewall: "REVIEW"`` so merges stay blocked until reviewed.
    """
    check = license_ok or _fallback_license_ok
    curated_l = {str(c.get("repo", "")).lower() for c in curated if isinstance(c, dict)}
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in community:
        if not isinstance(entry, dict) or validate_entry(entry):
            continue
        status = entry.get("status")
        if status != "accepted" and not (include_pending and status == "pending"):
            continue
        key = entry["repo"].lower()
        if key in curated_l or key in seen:
            continue
        seen.add(key)
        lic = str(entry.get("license") or "")
        ok, reason = check(lic) if lic else (False, "No license recorded; blocked from merges until a maintainer reviews it.")
        if entry.get("vendor") == "standalone" or entry.get("category") == "standalone":
            ok, reason = False, "Marked standalone; isolated from combines."
        row: dict[str, Any] = {
            "repo": entry["repo"],
            "tag": (entry.get("note") or "Community submission")[:64],
            "category": entry.get("category") or "fork",
            "vendor": entry.get("vendor") or "cross",
            "license": lic,
            "combinable": bool(ok),
            "firewall": "PASS" if ok else "REVIEW",
            "firewall_reason": reason,
            "community": True,
            "community_status": status,
            "source": "Community List",
            "submitted_by": entry.get("submitted_by", ""),
            "note": entry.get("note", ""),
            "added": entry.get("added", ""),
            "url": entry["url"],
        }
        if entry.get("family"):
            row["family"] = entry["family"]
        if isinstance(entry.get("stars"), int):
            row["stars"] = entry["stars"]
        if entry.get("pushed_at"):
            row["pushed_at"] = entry["pushed_at"]
        rows.append(row)
    return rows


def find_entry(entries: Iterable[dict[str, Any]], slug: str) -> dict[str, Any] | None:
    key = str(slug or "").strip().lower()
    return next((e for e in entries if isinstance(e, dict) and str(e.get("repo", "")).lower() == key), None)


# ------------------------------------------------------------------- share / intake

def issue_url(upstream: str, entry: dict[str, Any]) -> str:
    """Prefilled GitHub issue-form URL (field ids match .github/ISSUE_TEMPLATE/repo-submission.yml)."""
    up = normalize_repo(upstream)
    slug = normalize_repo(entry.get("repo") or entry.get("url") or "")
    params = {
        "template": ISSUE_TEMPLATE,
        "labels": ISSUE_LABEL,
        "title": f"[repo] {slug}",
        "repo_url": repo_url(slug),
        "family": entry.get("family") or "",
        "vendor": entry.get("vendor") or "",
        "category": entry.get("category") or "",
        "description": entry.get("note") or "",
        "license": entry.get("license") or "",
        "submitter": entry.get("submitted_by") or "",
    }
    query = urlencode({k: v for k, v in params.items() if v}, quote_via=quote)
    return f"https://github.com/{up}/issues/new?{query}"


def _shell_quote(value: str) -> str:
    """Double-quoted argument that pastes safely into cmd.exe, PowerShell and POSIX shells.

    Drops the characters that are special inside double quotes in at least one of them
    (quote, backtick, dollar, bang, backslash); the JSON snippet keeps the exact text.
    """
    return '"' + re.sub(r'["`$!\\]', "", str(value)) + '"'


def cli_command(entry: dict[str, Any]) -> str:
    parts = ["python", "tools/community.py", "add", entry["repo"], "--by", _shell_quote(entry.get("submitted_by") or "you")]
    parts += ["--note", _shell_quote(entry.get("note") or "")]
    for key in OPTIONAL_FIELDS:
        if entry.get(key):
            parts += [f"--{key}", _shell_quote(entry[key])]
    return " ".join(parts)


def share_payload(upstream: str, entry: dict[str, Any]) -> dict[str, Any]:
    """Everything the UI needs to share one repo: issue URL (when upstream is a GitHub slug), JSON snippet, CLI line."""
    up = try_normalize(upstream)
    snippet = json.dumps(canonical_entry(entry), indent=2, ensure_ascii=False)
    return {
        "repo": entry["repo"],
        "issue_url": issue_url(up, entry) if up else "",
        "snippet": snippet,
        "cli": cli_command(entry),
        "upstream": up,
    }


# Labels as they appear in the rendered issue body (### <label>), mapped to entry keys.
ISSUE_FORM_LABELS = {
    "repository url": "repo",
    "code family": "family",
    "gpu vendor": "vendor",
    "type": "category",
    "what does it do?": "note",
    "license (spdx id)": "license",
    "credit as": "submitter",
}


def parse_issue_form(body: str) -> dict[str, str]:
    """Parse the markdown GitHub renders for an issue form into {key: value}."""
    out: dict[str, str] = {}
    current = ""
    buf: list[str] = []

    def _flush() -> None:
        if current:
            val = "\n".join(buf).strip()
            if val in ("_No response_", "None", "unsure", "Unsure"):
                val = ""
            out[current] = val

    for line in str(body or "").replace("\r\n", "\n").split("\n"):
        m = re.match(r"^###\s+(.+?)\s*$", line)
        if m:
            _flush()
            current = ISSUE_FORM_LABELS.get(m.group(1).strip().lower(), "")
            buf = []
            continue
        if current:
            buf.append(line)
    _flush()
    return out


def entry_from_issue(body: str, author_login: str, added: str = "") -> dict[str, Any]:
    """Turn an issue-form body into a pending entry (raises CommunityError)."""
    fields = parse_issue_form(body)
    login = re.sub(r"[^A-Za-z0-9-]", "", str(author_login or ""))[:39]
    credit = _clean_text(fields.get("submitter", ""), 40).lstrip("@")
    if credit and login and credit.lower() != login.lower():
        by = f"{credit} (@{login})"
    else:
        by = f"@{login}" if login else (credit or "anonymous")
    vendor = fields.get("vendor", "").split(" ")[0].lower()
    category = fields.get("category", "").split(" ")[0].lower()
    lic = fields.get("license", "").split(" ")[0]
    return make_entry(fields.get("repo", ""), by, fields.get("note", "") or "Community submission",
                      family=fields.get("family", "").split(" ")[0], vendor=vendor if vendor in VENDORS else "",
                      category=category if category in CATEGORIES else "", license=lic if _SPDX_RE.match(lic or "-") else "",
                      added=added, status="pending")


# ------------------------------------------------------------ remote repo checks

MAX_INACTIVE_DAYS = 365
_NO_SPDX = {"", "NOASSERTION", "OTHER", "NONE"}


def _iso_date(value: Any) -> str:
    """'2026-11-02T10:11:12Z' -> '2026-11-02' ('' when not a date)."""
    txt = str(value or "")[:10]
    return txt if _valid_date(txt) else ""


def _as_date(value: Any) -> _dt.date | None:
    if isinstance(value, _dt.date):
        return value
    txt = _iso_date(value)
    return _dt.date.fromisoformat(txt) if txt else None


def summarize_repo_api(api: Any) -> dict[str, Any]:
    """Keep only the fields we use from a GitHub ``GET /repos/{slug}`` response (untrusted input)."""
    if not isinstance(api, dict):
        return {}
    lic = api.get("license") if isinstance(api.get("license"), dict) else {}
    spdx = str(lic.get("spdx_id") or "").strip()
    stars = api.get("stargazers_count")
    return {
        "full_name": try_normalize(api.get("full_name") or ""),
        "archived": bool(api.get("archived")),
        "disabled": bool(api.get("disabled")),
        "private": bool(api.get("private")),
        "fork": bool(api.get("fork")),
        "stars": stars if isinstance(stars, int) and not isinstance(stars, bool) and stars >= 0 else 0,
        "pushed_at": _iso_date(api.get("pushed_at")),
        "license": spdx if _SPDX_RE.match(spdx or "-") and spdx.upper() not in _NO_SPDX else "",
        "description": _clean_text(api.get("description"), 200),
    }


def check_remote(api: Any, slug: str, entries: Iterable[dict[str, Any]] = (), tracked: Iterable[str] = (),
                 today_date: _dt.date | str | None = None, max_inactive_days: int = MAX_INACTIVE_DAYS) -> dict[str, Any]:
    """Validate a submission against its GitHub API record.

    Fails when the repo does not exist (no ``full_name``), is private/disabled/archived,
    has not been pushed for *max_inactive_days*, or (after following a rename) is already
    curated or listed. Returns ``{ok, reasons, repo, stars, pushed_at, license, comment}``.
    """
    want = try_normalize(slug)
    info = summarize_repo_api(api)
    now = _as_date(today_date) or _dt.date.today()
    reasons: list[str] = []
    canonical = info.get("full_name") or ""
    if not want:
        reasons.append(f"'{slug}' is not a valid GitHub owner/repo.")
    elif not canonical:
        reasons.append(f"github.com/{want} was not found (deleted, private, or misspelled).")
    else:
        if info["private"] or info["disabled"]:
            reasons.append(f"{canonical} is not publicly available.")
        if info["archived"]:
            reasons.append(f"{canonical} is archived (read-only); archived repos are not listed.")
        pushed = _as_date(info["pushed_at"])
        if not pushed:
            reasons.append(f"{canonical} has no push date; cannot confirm it is active.")
        elif (now - pushed).days > max_inactive_days:
            reasons.append(f"{canonical} was last pushed {pushed.isoformat()} ({(now - pushed).days} days ago); the limit is {max_inactive_days} days.")
        if canonical.lower() != want.lower():
            tracked_l = {str(t).lower() for t in tracked}
            others = [e for e in entries if str(e.get("repo", "")).lower() != want.lower()]
            if canonical.lower() in tracked_l:
                reasons.append(f"{want} now redirects to {canonical}, which is already curated.")
            elif find_entry(others, canonical):
                reasons.append(f"{want} now redirects to {canonical}, which is already on the community list.")
    ok = not reasons
    result = {
        "ok": ok,
        "reasons": reasons,
        "repo": canonical or want,
        "requested": want,
        "stars": info.get("stars", 0),
        "pushed_at": info.get("pushed_at", ""),
        "license": info.get("license", ""),
        "fork": info.get("fork", False),
    }
    result["comment"] = remote_check_comment(result)
    return result


def remote_check_comment(result: dict[str, Any]) -> str:
    repo = result.get("repo") or result.get("requested") or "?"
    if result.get("ok"):
        lic = result.get("license") or "none detected (stays blocked from merges until a maintainer records one)"
        moved = f"\n- Note: submitted as `{result['requested']}`, recorded under its current name." if result.get("requested") and result["requested"].lower() != repo.lower() else ""
        return (f"Automated check passed for `{repo}`.\n\n- Stars: {result.get('stars', 0)}\n- Last push: {result.get('pushed_at') or '?'}\n"
                f"- License (GitHub SPDX): {lic}{moved}\n\nA pull request adding it to `community/repos.json` as **pending** is on its way; a maintainer reviews and merges it.")
    bullet = "\n".join(f"- {r}" for r in result.get("reasons") or ["unknown problem"])
    return f"Automated check could not accept `{repo}`:\n\n{bullet}\n\nClosing this submission. Fix the issue and open a new one if it changes."


def apply_remote(entry: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Return *entry* updated with the canonical name, stars, pushed_at and (if empty) the detected license."""
    out = dict(entry)
    repo = try_normalize(result.get("repo") or "") or out["repo"]
    out["repo"], out["url"] = repo, repo_url(repo)
    out["stars"] = int(result.get("stars") or 0)
    if result.get("pushed_at"):
        out["pushed_at"] = result["pushed_at"]
    if not out.get("license") and result.get("license"):
        out["license"] = result["license"]
    return canonical_entry(out)


# ----------------------------------------------------- remote list (live) parsing

MAX_REMOTE_BYTES = 1024 * 1024


def sanitize_remote_list(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse a repos.json fetched from raw.githubusercontent.com; keep only valid entries."""
    if len(text) > MAX_REMOTE_BYTES:
        return [], ["remote list too large"]
    try:
        entries = parse_document(text)
    except (ValueError, CommunityError) as exc:
        return [], [f"remote list unreadable: {exc}"]
    good: list[dict[str, Any]] = []
    problems: list[str] = []
    seen: set[str] = set()
    for e in entries:
        p = validate_entry(e)
        if p:
            problems.extend(p[:2])
            continue
        if e["repo"].lower() in seen:
            continue
        seen.add(e["repo"].lower())
        good.append(canonical_entry(e))
    return good, problems


# ------------------------------------------------------------------- candidates

CANDIDATES_REL = "community/candidates.json"
UI_CANDIDATES_REL = "ui/community/candidates.json"
CANDIDATE_FIELDS = ("repo", "url", "description", "stars", "growth_7d", "pushed_at", "license", "topics", "matched", "first_seen", "last_seen", "history")


def sanitize_candidate(c: Any) -> dict[str, Any] | None:
    """Validate one candidate row (from candidates.json or a remote copy); None when unusable."""
    if not isinstance(c, dict):
        return None
    slug = try_normalize(c.get("repo") or "")
    if not slug:
        return None

    def _int(v: Any) -> int:
        return v if isinstance(v, int) and not isinstance(v, bool) else 0

    hist_in = c.get("history") if isinstance(c.get("history"), dict) else {}
    history = {d: _int(v) for d, v in hist_in.items() if isinstance(d, str) and _valid_date(d) and _int(v) >= 0}
    lic = str(c.get("license") or "")
    return {
        "repo": slug,
        "url": repo_url(slug),
        "description": _clean_text(c.get("description"), 200),
        "stars": max(0, _int(c.get("stars"))),
        "growth_7d": _int(c.get("growth_7d")),
        "pushed_at": _iso_date(c.get("pushed_at")),
        "license": lic if _SPDX_RE.match(lic or "-") else "",
        "topics": [t for t in (c.get("topics") or []) if isinstance(t, str) and _FAMILY_RE.match(t.lower()[:32])][:8],
        "matched": [_clean_text(m, 60) for m in (c.get("matched") or []) if isinstance(m, str)][:6],
        "first_seen": _iso_date(c.get("first_seen")),
        "last_seen": _iso_date(c.get("last_seen")),
        "history": dict(sorted(history.items())[-45:]),
    }


def sanitize_candidates_doc(text_or_doc: Any) -> tuple[dict[str, Any], list[str]]:
    """Return a clean ``{generated_at, candidates}`` document and the problems found."""
    problems: list[str] = []
    doc = text_or_doc
    if isinstance(text_or_doc, str):
        if len(text_or_doc) > MAX_REMOTE_BYTES:
            return {"generated_at": "", "candidates": []}, ["candidates too large"]
        try:
            doc = json.loads(text_or_doc.lstrip("﻿") or "{}")
        except ValueError as exc:
            return {"generated_at": "", "candidates": []}, [f"candidates unreadable: {exc}"]
    rows = doc.get("candidates") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        return {"generated_at": "", "candidates": []}, ["'candidates' must be a list"]
    out, seen = [], set()
    for c in rows:
        clean = sanitize_candidate(c)
        if not clean:
            problems.append(f"dropped invalid candidate {str(c)[:60]}")
            continue
        if clean["repo"].lower() in seen:
            problems.append(f"{clean['repo']}: duplicate candidate")
            continue
        seen.add(clean["repo"].lower())
        out.append(clean)
    return {"generated_at": _iso_date(doc.get("generated_at")), "candidates": out}, problems


def dumps_candidates(generated_at: str, candidates: Iterable[dict[str, Any]]) -> str:
    rows = [sanitize_candidate(c) for c in candidates]
    rows = [r for r in rows if r]
    rows.sort(key=lambda r: (-r["growth_7d"], -r["stars"], r["repo"].lower()))
    doc = {
        "schema_version": SCHEMA_VERSION,
        "about": "Review-only repos found by .github/workflows/discover.yml (tools/discover_candidates.py). Never auto-accepted; suggest one to add it.",
        "generated_at": generated_at,
        "candidates": rows,
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


# ------------------------------------------------------------------ live list URLs

# Public home of ViceDeck; only a fallback when neither config (launcher_upstream) nor
# the Pages build (pages-meta.json) names a repo. Forks override it via config.
DEFAULT_UPSTREAM = "KenJoto2/ViceDeck"
LIVE_TTL_SECONDS = 6 * 3600
_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,80}$")


def raw_list_urls(upstream: str, branch: str = "main") -> dict[str, str]:
    """raw.githubusercontent.com URLs of the community list + candidates ({} when invalid)."""
    slug = try_normalize(upstream)
    br = str(branch or "main").strip()
    if not slug or not _BRANCH_RE.match(br) or ".." in br:
        return {}
    base = f"https://raw.githubusercontent.com/{slug}/{quote(br, safe='/')}"
    return {"repos": f"{base}/{LIST_REL}", "candidates": f"{base}/{CANDIDATES_REL}"}
