"""Community repo list: normalization, validation, dedupe, catalog merge, issue intake, CLI."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import community_repos as cm
import importlib.util

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_cli():
    spec = importlib.util.spec_from_file_location("community_cli", REPO_ROOT / "tools" / "community.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cli = _load_cli()


# ------------------------------------------------------------------ normalization

@pytest.mark.parametrize("raw", [
    "owner/repo",
    "https://github.com/owner/repo",
    "http://github.com/owner/repo/",
    "https://www.github.com/owner/repo.git",
    "https://github.com/owner/repo/tree/main/src",
    "https://github.com/owner/repo?tab=readme#top",
    "github.com/owner/repo",
    "git@github.com:owner/repo.git",
    "ssh://git@github.com/owner/repo.git",
    "  <https://github.com/owner/repo>  ",
])
def test_normalize_accepts_github_forms(raw):
    assert cm.normalize_repo(raw) == "owner/repo"


def test_normalize_keeps_case_and_dots():
    assert cm.normalize_repo("https://github.com/Some-Org/My.Repo_v2") == "Some-Org/My.Repo_v2"


@pytest.mark.parametrize("raw", [
    "", "owner", "owner/repo/extra", "https://gitlab.com/owner/repo", "git@gitlab.com:owner/repo.git",
    "https://github.com.evil.example/owner/repo", "ftp://github.com/owner/repo", "file:///tmp/repo",
    "-bad/repo", "own er/repo", "owner/..", "https://github.com/orgs/foo", "https://github.com/owner",
    "C:\\code\\repo", "./owner/repo", "owner/re po", "a" * 40 + "/repo",
])
def test_normalize_rejects(raw):
    with pytest.raises(cm.CommunityError):
        cm.normalize_repo(raw)


# --------------------------------------------------------------------- validation

def _entry(**over):
    base = dict(repo="owner/repo", url="https://github.com/owner/repo", submitted_by="tester", note="does a thing",
                added="2026-11-28", status="pending")
    base.update(over)
    return base


def test_make_entry_canonical_and_drops_empty_optionals():
    e = cm.make_entry("git@github.com:Owner/Repo.git", "me", "  multi\nline  note ", vendor="NVIDIA", added="2026-01-02")
    assert list(e) == ["repo", "url", "submitted_by", "note", "vendor", "added", "status"]
    assert e["repo"] == "Owner/Repo" and e["url"] == "https://github.com/Owner/Repo"
    assert e["note"] == "multi line note" and e["vendor"] == "nvidia" and e["status"] == "pending"


@pytest.mark.parametrize("over,needle", [
    ({"url": "https://github.com/other/repo"}, "url must be"),
    ({"repo": "https://github.com/owner/repo"}, "must be written as"),
    ({"status": "maybe"}, "status"),
    ({"vendor": "intel"}, "vendor"),
    ({"category": "misc"}, "category"),
    ({"added": "28/11/2026"}, "YYYY-MM-DD"),
    ({"added": "2026-02-30"}, "YYYY-MM-DD"),
    ({"license": "GPL 3"}, "SPDX"),
    ({"family": "Big Family"}, "family"),
    ({"note": "x" * 300}, "note longer"),
    ({"submitted_by": ""}, "missing 'submitted_by'"),
    ({"extra": "1"}, "unknown field"),
    ({"note": "bad\x07bell"}, "control"),
])
def test_validate_entry_problems(over, needle):
    probs = cm.validate_entry(_entry(**over))
    assert any(needle in p for p in probs), probs


def test_validate_list_dupes_and_curated_clash():
    entries = [_entry(), _entry(repo="Owner/Repo", url="https://github.com/Owner/Repo"), _entry(repo="cur/ated", url="https://github.com/cur/ated")]
    probs = cm.validate_list(entries, tracked=["CUR/ATED"])
    assert any("duplicate" in p for p in probs)
    assert any("already in app/config.example.json" in p for p in probs)
    assert cm.validate_list([_entry()], tracked=[]) == []


def test_dumps_sorted_deterministic():
    a = _entry(repo="zeta/x", url="https://github.com/zeta/x")
    b = _entry(repo="Alpha/y", url="https://github.com/Alpha/y")
    one, two = cm.dumps_document([a, b]), cm.dumps_document([b, a])
    assert one == two and one.endswith("\n")
    assert [e["repo"] for e in cm.parse_document(one)] == ["Alpha/y", "zeta/x"]


# ----------------------------------------------------------------- catalog merge

def test_merge_never_overwrites_curated_and_skips_pending():
    curated = [{"repo": "Cur/Ated", "tag": "curated", "license": "GPL-3.0"}]
    community = [
        _entry(repo="cur/ated", url="https://github.com/cur/ated", status="accepted", license="MIT"),
        _entry(repo="a/pending", url="https://github.com/a/pending"),
        _entry(repo="a/ok", url="https://github.com/a/ok", status="accepted", license="MIT", family="victory"),
        _entry(repo="a/nolic", url="https://github.com/a/nolic", status="accepted"),
        _entry(repo="a/gpl2", url="https://github.com/a/gpl2", status="accepted", license="GPL-2.0-only"),
        {"repo": "broken"},
    ]
    rows = cm.merge_into_catalog(curated, community)
    by = {r["repo"]: r for r in rows}
    assert set(by) == {"a/ok", "a/nolic", "a/gpl2"}
    assert curated == [{"repo": "Cur/Ated", "tag": "curated", "license": "GPL-3.0"}]
    assert by["a/ok"]["combinable"] is True and by["a/ok"]["community"] is True and by["a/ok"]["family"] == "victory"
    assert by["a/nolic"]["combinable"] is False and by["a/nolic"]["firewall"] == "REVIEW"
    assert by["a/gpl2"]["combinable"] is False
    assert {r["repo"] for r in cm.merge_into_catalog(curated, community, include_pending=True)} >= {"a/pending"}


def test_merge_uses_injected_license_checker_and_standalone_isolated():
    community = [
        _entry(repo="a/b", url="https://github.com/a/b", status="accepted", license="WTFPL"),
        _entry(repo="a/s", url="https://github.com/a/s", status="accepted", license="MIT", vendor="standalone"),
    ]
    rows = cm.merge_into_catalog([], community, license_ok=lambda spdx: (True, "ok by checker"))
    by = {r["repo"]: r for r in rows}
    assert by["a/b"]["combinable"] is True and by["a/b"]["firewall_reason"] == "ok by checker"
    assert by["a/s"]["combinable"] is False


# ------------------------------------------------------------------ share / intake

def test_issue_url_encoding_round_trips():
    e = cm.make_entry("https://github.com/o/r", "Jo & Co", "Fixes #12: 8GB + RT?", family="victory", vendor="amd", license="MIT")
    url = cm.issue_url("https://github.com/Up/Stream.git", e)
    parts = urlsplit(url)
    assert parts.netloc == "github.com" and parts.path == "/Up/Stream/issues/new"
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert q["template"] == "repo-submission.yml" and q["labels"] == "repo-submission"
    assert q["repo_url"] == "https://github.com/o/r" and q["description"] == "Fixes #12: 8GB + RT?"
    assert q["submitter"] == "Jo & Co" and q["vendor"] == "amd" and q["title"] == "[repo] o/r"
    assert "+" not in parts.query  # spaces encoded as %20, literal + as %2B
    with pytest.raises(cm.CommunityError):
        cm.issue_url("", e)


def test_share_payload_without_upstream_still_gives_snippet_and_cli():
    e = cm.make_entry("o/r", 'Ev"il $x', "note", vendor="cross")
    p = cm.share_payload("", e)
    assert p["issue_url"] == "" and json.loads(p["snippet"])["repo"] == "o/r"
    assert p["cli"].startswith("python tools/community.py add o/r --by ") and "$" not in p["cli"] and '\\"' not in p["cli"]


ISSUE_BODY = """### Repository URL

https://github.com/Some/Repo

### Code family

victory

### GPU vendor

amd

### Type

megafork

### What does it do?

Merges the AMD forks.
Second line.

### License (SPDX id)

_No response_

### Credit as

Some Person
"""


def test_entry_from_issue():
    e = cm.entry_from_issue(ISSUE_BODY, "octo-cat", added="2026-11-28")
    assert e["repo"] == "Some/Repo" and e["status"] == "pending" and e["vendor"] == "amd" and e["category"] == "megafork"
    assert e["family"] == "victory" and "license" not in e
    assert e["submitted_by"] == "Some Person (@octo-cat)" and e["note"] == "Merges the AMD forks. Second line."


def test_entry_from_issue_rejects_non_github():
    with pytest.raises(cm.CommunityError):
        cm.entry_from_issue(ISSUE_BODY.replace("https://github.com/Some/Repo", "https://gitlab.com/x/y"), "u")


# ----------------------------------------------------------------------------- CLI

@pytest.fixture()
def tmp_root(tmp_path):
    (tmp_path / "app").mkdir()
    shutil.copy(REPO_ROOT / "app" / "config.example.json", tmp_path / "app" / "config.example.json")
    return tmp_path


def _run(root, *argv):
    return cli.main(["--root", str(root), *argv])


def test_cli_add_validate_accept_roundtrip(tmp_root, capsys):
    assert _run(tmp_root, "add", "https://github.com/Fresh/Thing", "--by", "me", "--note", "x", "--date", "2026-11-28") == 0
    assert _run(tmp_root, "add", "fresh/thing", "--by", "me", "--note", "x") == 1  # dupe
    assert _run(tmp_root, "add", "https://gitlab.com/a/b", "--by", "me", "--note", "x") == 1
    curated = cm.tracked_slugs(json.loads((tmp_root / "app" / "config.example.json").read_text(encoding="utf-8-sig")))[0]
    assert _run(tmp_root, "add", curated, "--by", "me", "--note", "x") == 1
    assert _run(tmp_root, "validate") == 0
    assert _run(tmp_root, "accept", "https://github.com/fresh/thing", "--license", "MIT") == 0
    main = (tmp_root / cm.LIST_REL).read_bytes()
    assert main == (tmp_root / cm.UI_LIST_REL).read_bytes()
    assert cm.parse_document(main.decode())[0]["status"] == "accepted"


def test_cli_validate_catches_drift_and_unsorted(tmp_root):
    assert _run(tmp_root, "add", "b/b", "--by", "me", "--note", "x") == 0
    assert _run(tmp_root, "add", "a/a", "--by", "me", "--note", "x") == 0
    (tmp_root / cm.UI_LIST_REL).write_text("{}", encoding="utf-8")
    assert _run(tmp_root, "validate") == 1
    doc = json.loads((tmp_root / cm.LIST_REL).read_text(encoding="utf-8"))
    doc["repos"].reverse()
    (tmp_root / cm.LIST_REL).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    assert _run(tmp_root, "sync") == 0 and _run(tmp_root, "validate") == 0


def test_cli_from_issue(tmp_root, tmp_path):
    body = tmp_path / "body.md"
    body.write_text(ISSUE_BODY, encoding="utf-8")
    slug_out = tmp_path / "slug.txt"
    assert _run(tmp_root, "from-issue", "--body-file", str(body), "--author", "octo", "--slug-out", str(slug_out)) == 0
    assert slug_out.read_text().strip() == "Some/Repo"
    assert _run(tmp_root, "validate") == 0


# ------------------------------------------------------------ repo files themselves

def test_repo_copies_are_byte_identical():
    assert (REPO_ROOT / cm.LIST_REL).read_bytes() == (REPO_ROOT / cm.UI_LIST_REL).read_bytes()


def test_repo_list_validates():
    assert cli.validate(cli.Store(REPO_ROOT)) == []


def test_issue_template_field_ids_match_share_params():
    tpl = (REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / cm.ISSUE_TEMPLATE)
    if not tpl.exists():
        pytest.skip(".github not shipped in this tree")
    text = tpl.read_text(encoding="utf-8")
    for field_id in ("repo_url", "family", "vendor", "category", "description", "license", "submitter"):
        assert f"id: {field_id}" in text
    for label in cm.ISSUE_FORM_LABELS:
        assert label in text.lower()
