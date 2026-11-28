"""Round-2 community additions: remote checks, discovery candidates, live-list sanitizing."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

import community_repos as cm

REPO_ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cli = _load("community_cli2", "tools/community.py")
disc = _load("discover_cli", "tools/discover_candidates.py")
API_OK = json.loads((FIX / "repo_api_ok.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- check_remote

def test_check_remote_ok_records_metadata():
    r = cm.check_remote(API_OK, "some/repo", today_date="2026-11-28")
    assert r["ok"] and r["stars"] == 42 and r["pushed_at"] == "2026-10-01" and r["license"] == "MIT"
    assert "Stars: 42" in r["comment"]


@pytest.mark.parametrize("patch,needle", [
    ({"archived": True}, "archived"),
    ({"pushed_at": "2025-01-01T00:00:00Z"}, "last pushed"),
    ({"pushed_at": None}, "no push date"),
    ({"private": True}, "not publicly"),
    ({"full_name": None}, "not found"),
])
def test_check_remote_failures(patch, needle):
    api = {**API_OK, **patch}
    r = cm.check_remote(api, "Some/Repo", today_date="2026-11-28")
    assert not r["ok"] and any(needle in x for x in r["reasons"]), r
    assert "Closing" in r["comment"]


def test_check_remote_not_found_payload():
    r = cm.check_remote({"message": "Not Found"}, "a/b", today_date="2026-11-28")
    assert not r["ok"] and "not found" in r["reasons"][0]


def test_check_remote_rename_to_curated_or_listed():
    api = {**API_OK, "full_name": "Cur/Ated"}
    assert not cm.check_remote(api, "old/name", tracked=["cur/ated"], today_date="2026-11-28")["ok"]
    listed = [{"repo": "Cur/Ated"}]
    assert not cm.check_remote(api, "old/name", entries=listed, today_date="2026-11-28")["ok"]
    ok = cm.check_remote(api, "old/name", today_date="2026-11-28")
    assert ok["ok"] and ok["repo"] == "Cur/Ated"


def test_license_noassertion_dropped():
    assert cm.summarize_repo_api({**API_OK, "license": {"spdx_id": "NOASSERTION"}})["license"] == ""


@pytest.fixture()
def tmp_root(tmp_path):
    (tmp_path / "app").mkdir()
    shutil.copy(REPO_ROOT / "app" / "config.example.json", tmp_path / "app" / "config.example.json")
    return tmp_path


def test_cli_check_remote_apply(tmp_root, tmp_path):
    root = str(tmp_root)
    assert cli.main(["--root", root, "add", "some/repo", "--by", "me", "--note", "x", "--date", "2026-11-28"]) == 0
    api = tmp_path / "api.json"
    api.write_text(json.dumps(API_OK), encoding="utf-8")
    out = tmp_path / "res.json"
    assert cli.main(["--root", root, "check-remote", "--slug", "some/repo", "--json-file", str(api), "--apply",
                     "--date", "2026-11-28", "--result-out", str(out)]) == 0
    entry = cm.parse_document((tmp_root / cm.LIST_REL).read_text(encoding="utf-8"))[0]
    assert entry["repo"] == "Some/Repo" and entry["stars"] == 42 and entry["license"] == "MIT" and entry["pushed_at"] == "2026-10-01"
    assert json.loads(out.read_text())["ok"] is True
    assert cli.main(["--root", root, "validate"]) == 0
    api.write_text("", encoding="utf-8")  # gh api failure -> empty file
    assert cli.main(["--root", root, "check-remote", "--slug", "x/y", "--json-file", str(api), "--result-out", str(out)]) == 2
    assert json.loads(out.read_text())["ok"] is False


def test_cli_from_issue_duplicate_writes_result(tmp_root, tmp_path):
    body = tmp_path / "b.md"
    curated = cm.tracked_slugs(json.loads((tmp_root / "app" / "config.example.json").read_text(encoding="utf-8-sig")))[0]
    body.write_text(f"### Repository URL\n\nhttps://github.com/{curated}\n\n### What does it do?\n\nx\n", encoding="utf-8")
    res = tmp_path / "r.json"
    assert cli.main(["--root", str(tmp_root), "from-issue", "--body-file", str(body), "--author", "u", "--result-out", str(res)]) == 1
    data = json.loads(res.read_text())
    assert data["ok"] is False and "already curated" in data["comment"]


def test_stars_must_be_int():
    e = {"repo": "a/b", "url": "https://github.com/a/b", "submitted_by": "x", "note": "y", "added": "2026-01-01", "status": "pending"}
    assert cm.validate_entry({**e, "stars": 5, "pushed_at": "2026-01-01"}) == []
    assert cm.validate_entry({**e, "stars": "5"})
    assert cm.validate_entry({**e, "stars": True})
    assert cm.validate_entry({**e, "pushed_at": "yesterday"})


# --------------------------------------------------------------- discovery

def _disc_root(tmp_path):
    root = tmp_path / "repo"
    for rel in ("app/config.example.json", cm.LIST_REL, "community/discovery.json"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / rel, root / rel)
    return root


def test_extract_items_sanitizes():
    api = json.loads((FIX / "discovery" / "xenia.json").read_text(encoding="utf-8"))
    rows = disc.extract_items(api)
    assert [r["repo"] for r in rows] == ["newdev/xbox-compat", "ItsNotRexed/Leonida"]  # archived + bad slug dropped
    assert "\n" not in rows[0]["description"] and "\x07" not in rows[0]["description"]


def test_build_queries():
    cfg = disc.load_config(REPO_ROOT)
    qs = disc.build_queries(cfg, dt.date(2026, 11, 28))
    assert any(label.startswith("topic:") for label, _ in qs)
    assert all("archived:false" in q and "pushed:>=" in q for _, q in qs)


def test_discovery_offline_run_and_star_growth(tmp_path):
    root = _disc_root(tmp_path)
    assert disc.main(["--root", str(root), "--fixtures", str(FIX / "discovery"), "--date", "2026-11-20"]) == 0
    doc, problems = cm.sanitize_candidates_doc((root / cm.CANDIDATES_REL).read_text(encoding="utf-8"))
    assert problems == []
    repos = [c["repo"] for c in doc["candidates"]]
    # curated (Leonida), community-listed (LNX-victory), archived and bad slugs are excluded
    assert repos == ["newdev/xbox-compat", "quiet/tool"]
    first = doc["candidates"][0]
    assert first["matched"] == ["topic-miami-simulator", "xenia"] and first["topics"] == ["xenia"] and first["license"] == "GPL-3.0"
    assert (root / cm.CANDIDATES_REL).read_bytes() == (root / cm.UI_CANDIDATES_REL).read_bytes()
    assert cli.validate_candidates(cli.Store(root)) == []

    # a week later the repo has more stars -> growth ranks it; rejected list removes quiet/tool
    fx2 = tmp_path / "fx2"
    fx2.mkdir()
    (fx2 / "xenia.json").write_text(json.dumps({"items": [
        {"full_name": "newdev/xbox-compat", "stargazers_count": 150, "pushed_at": "2026-11-26T00:00:00Z"},
        {"full_name": "quiet/tool", "stargazers_count": 9, "pushed_at": "2026-11-26T00:00:00Z"},
    ]}), encoding="utf-8")
    cfgp = root / "community" / "discovery.json"
    cfg = json.loads(cfgp.read_text(encoding="utf-8"))
    cfg["rejected"] = ["https://github.com/quiet/tool"]
    cfgp.write_text(json.dumps(cfg), encoding="utf-8")
    assert disc.main(["--root", str(root), "--fixtures", str(fx2), "--date", "2026-11-26"]) == 0
    doc, _ = cm.sanitize_candidates_doc((root / cm.CANDIDATES_REL).read_text(encoding="utf-8"))
    assert [c["repo"] for c in doc["candidates"]] == ["newdev/xbox-compat"]
    c = doc["candidates"][0]
    assert c["growth_7d"] == 30 and c["history"] == {"2026-11-20": 120, "2026-11-26": 150} and c["first_seen"] == "2026-11-20"


def test_discovery_forgets_stale(tmp_path):
    prev = [{"repo": "a/b", "stars": 1, "last_seen": "2026-09-01", "history": {"2026-09-01": 1}}]
    assert disc.merge_snapshot(prev, [], dt.date(2026, 11, 28), set()) == []


def test_growth_helper():
    h = {"2026-11-01": 1, "2026-11-22": 10, "2026-11-28": 25}
    assert disc.growth(h, dt.date(2026, 11, 28)) == 15
    assert disc.growth({"2026-11-28": 5}, dt.date(2026, 11, 28)) == 0


# ---------------------------------------------------------- live list parsing

def test_sanitize_remote_list_keeps_valid_only():
    text = json.dumps({"repos": [
        {"repo": "a/b", "url": "https://github.com/a/b", "submitted_by": "x", "note": "ok", "added": "2026-01-01", "status": "accepted"},
        {"repo": "<img src=x>", "url": "javascript:alert(1)", "submitted_by": "x", "note": "bad", "added": "2026-01-01", "status": "accepted"},
        {"repo": "a/b", "url": "https://github.com/a/b", "submitted_by": "x", "note": "dupe", "added": "2026-01-01", "status": "accepted"},
    ]})
    good, problems = cm.sanitize_remote_list(text)
    assert [g["note"] for g in good] == ["ok"] and problems
    assert cm.sanitize_remote_list("not json")[0] == []
    assert cm.sanitize_remote_list("x" * (cm.MAX_REMOTE_BYTES + 1))[1] == ["remote list too large"]


def test_sanitize_candidates_doc_rejects_garbage():
    doc, problems = cm.sanitize_candidates_doc({"candidates": [{"repo": "javascript:x"}, {"repo": "a/b", "stars": "9", "history": {"bad": 1, "2026-01-01": -3, "2026-01-02": 4}}]})
    assert [c["repo"] for c in doc["candidates"]] == ["a/b"] and doc["candidates"][0]["stars"] == 0
    assert doc["candidates"][0]["history"] == {"2026-01-02": 4} and problems


def test_repo_candidates_file_valid():
    assert cli.validate_candidates(cli.Store(REPO_ROOT)) == []


def test_raw_urls():
    assert cm.raw_list_urls("KenJoto2/ViceDeck", "main") == {
        "repos": "https://raw.githubusercontent.com/KenJoto2/ViceDeck/main/community/repos.json",
        "candidates": "https://raw.githubusercontent.com/KenJoto2/ViceDeck/main/community/candidates.json",
    }
    assert cm.raw_list_urls("not a slug", "main") == {}
    assert cm.raw_list_urls("a/b", "bad branch;rm") == {}
