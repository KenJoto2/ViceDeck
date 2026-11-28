"""Shared News sources list (app/news_sources.json), its CLI, and the repo-stats snapshot tool."""
from __future__ import annotations

import json
import urllib.error

import newsfeed
import news_sources as cli
import refresh_repo_stats as rrs
from conftest import REPO_ROOT


def test_app_and_ui_copies_are_byte_identical():
    app = REPO_ROOT / "app" / "news_sources.json"
    ui = REPO_ROOT / "ui" / "news_sources.json"
    assert app.read_bytes() == ui.read_bytes(), "run: python tools/news_sources.py list && copy app/news_sources.json ui/"


def test_committed_list_is_valid_and_canonical():
    raw = json.loads((REPO_ROOT / "app" / "news_sources.json").read_text(encoding="utf-8"))
    clean, problems = newsfeed.validate(raw)
    assert problems == []
    assert raw["version"] == 1 and clean["x_handles"]
    assert all(newsfeed.HANDLE_RE.match(h["handle"]) for h in clean["x_handles"])
    # The CLI's serializer must reproduce the committed file so edits stay minimal diffs.
    assert newsfeed.dumps(clean) == (REPO_ROOT / "app" / "news_sources.json").read_text(encoding="utf-8")


def test_normalize_handle():
    assert newsfeed.normalize_handle("@Foo_Bar") == "Foo_Bar"
    assert newsfeed.normalize_handle("https://x.com/Foo_Bar") == "Foo_Bar"
    assert newsfeed.normalize_handle("https://twitter.com/abc/") == "abc"
    assert newsfeed.normalize_handle("way_too_long_handle_name") == ""
    assert newsfeed.normalize_handle("bad-handle") == ""
    assert newsfeed.normalize_handle("") == ""


def test_validate_drops_bad_entries():
    clean, problems = newsfeed.validate({
        "x_handles": [{"handle": "ok_1", "tags": "Runtime, dev"}, {"handle": "no good"}, "plain", {"handle": "@OK_1"}],
        "rss_feeds": ["http://insecure", {"url": "https://example.com/feed.xml"}],
        "topics": ["Mandy", "#bad topic"],
        "handle_feed_templates": ["https://mirror.example/{handle}/rss", "https://nohandle.example"],
    })
    assert [h["handle"] for h in clean["x_handles"]] == ["ok_1", "plain"]
    assert clean["x_handles"][0]["tags"] == ["runtime", "dev"]
    assert [f["url"] for f in clean["rss_feeds"]] == ["https://example.com/feed.xml"]
    assert clean["topics"] == ["#Mandy"]
    assert clean["handle_feed_templates"] == ["https://mirror.example/{handle}/rss"]
    assert len(problems) == 5


def test_merge_with_user_keeps_user_follows_local_and_respects_mute():
    shared = {"x_handles": [{"handle": "A", "label": "A", "tags": []}, {"handle": "B", "label": "B", "tags": []}],
              "topics": ["#T"], "rss_feeds": [{"url": "https://s/feed", "label": "S"}]}
    user = {"handles": ["@a", "@Mine", "not valid!"], "topics": ["#t", "#U"], "rss_urls": ["https://u/feed"], "muted": ["B"]}
    m = newsfeed.merge_with_user(shared, user)
    assert [(r["handle"], r["origin"]) for r in m["x_handles"]] == [("A", "repo"), ("Mine", "user")]
    assert m["handles"] == ["@A", "@Mine"]
    assert m["topics"] == ["#T", "#U"]
    assert m["rss_urls"] == ["https://s/feed", "https://u/feed"]


def _point_cli_at(tmp_path, monkeypatch):
    src = (REPO_ROOT / "app" / "news_sources.json").read_text(encoding="utf-8")
    app, ui = tmp_path / "app" / "news_sources.json", tmp_path / "ui" / "news_sources.json"
    app.parent.mkdir()
    app.write_text(src, encoding="utf-8")
    monkeypatch.setattr(cli, "APP_FILE", app)
    monkeypatch.setattr(cli, "UI_FILE", ui)
    monkeypatch.setattr(cli, "REPO_ROOT", tmp_path)
    return app, ui


def test_cli_add_remove_roundtrip(tmp_path, monkeypatch, capsys):
    app, ui = _point_cli_at(tmp_path, monkeypatch)
    assert cli.main(["add", "@New_Handle", "--label", "New one", "--tags", "runtime,dev"]) == 0
    data = json.loads(app.read_text(encoding="utf-8"))
    assert data["x_handles"][-1] == {"handle": "New_Handle", "label": "New one", "tags": ["runtime", "dev"]}
    assert app.read_bytes() == ui.read_bytes()
    assert cli.main(["add", "https://x.com/New_Handle", "--label", "Renamed"]) == 0
    data = json.loads(app.read_text(encoding="utf-8"))
    assert [h["label"] for h in data["x_handles"] if h["handle"] == "New_Handle"] == ["Renamed"]
    assert cli.main(["remove", "new_handle"]) == 0
    assert "New_Handle" not in app.read_text(encoding="utf-8")
    assert cli.main(["remove", "new_handle"]) == 1
    assert cli.main(["add", "bad-handle!"]) == 2
    assert cli.main(["check"]) == 0
    capsys.readouterr()


def test_refresh_stats_collects_curated_slugs():
    slugs = rrs.collect_slugs()
    cfg = json.loads((REPO_ROOT / "app" / "config.example.json").read_text(encoding="utf-8"))
    for r in cfg["tracked_repos"]:
        assert r["repo"].lower() in {s.lower() for s in slugs}
    assert len(slugs) == len({s.lower() for s in slugs})


def test_refresh_stats_fails_soft_when_api_unreachable(tmp_path, monkeypatch):
    out = tmp_path / "repo-stats.json"
    out.write_text(json.dumps({"version": 1, "generated_at": "2026-01-01T00:00:00Z", "repos": {"a/b": {"stars": 3}}}), encoding="utf-8")
    before = out.read_text(encoding="utf-8")

    def boom(slug, token, timeout=10.0):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(rrs, "fetch_repo", boom)
    assert rrs.main(["--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == before
    assert rrs.main(["--out", str(out), "--strict"]) == 1


def test_refresh_stats_writes_snapshot(tmp_path, monkeypatch):
    out = tmp_path / "data" / "repo-stats.json"
    monkeypatch.setattr(rrs, "collect_slugs", lambda: ["a/b", "c/d"])
    monkeypatch.setattr(rrs, "fetch_repo", lambda slug, token, timeout=10.0: {"stars": len(slug), "pushed_at": "2026-11-01T00:00:00Z"})
    assert rrs.main(["--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["generated_at"] and set(data["repos"]) == {"a/b", "c/d"}


def test_committed_stats_snapshot_shape():
    data = json.loads((REPO_ROOT / "ui" / "data" / "repo-stats.json").read_text(encoding="utf-8"))
    assert data["version"] == 1 and isinstance(data["repos"], dict) and "generated_at" in data
