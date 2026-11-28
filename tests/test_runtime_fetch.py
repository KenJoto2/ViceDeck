"""Runtime release lookup: retries, rate-limit fallback, asset choice, error messages."""
from __future__ import annotations

import io
import urllib.error

import pytest

import runtime_fetch as rf

SLUG = "Owner/VIctory"


def _http_error(code: int, headers: dict | None = None) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://api.github.com/x", code, "err", headers or {}, io.BytesIO(b""))


def _asset(name: str, **kw) -> dict:
    return {"name": name, "browser_download_url": f"https://github.com/{SLUG}/releases/download/v1/{name}", **kw}


class FakeResp(io.BytesIO):
    def __init__(self, data: bytes, url: str):
        super().__init__(data)
        self._url = url
        self.headers = {}

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, pages: dict):
        self.pages = pages
        self.calls: list[str] = []

    def open(self, req, timeout=0):
        url = req.full_url
        self.calls.append(url)
        val = self.pages.get(url)
        if isinstance(val, Exception):
            raise val
        if val is None:
            raise _http_error(404)
        final, body = val
        return FakeResp(body.encode(), final)


def test_score_prefers_windows_zip_and_rejects_others():
    assert rf.score_asset("victory-linux-x86_64.tar.gz") is None
    assert rf.score_asset("victory-macos.zip") is None
    assert rf.score_asset("victory-setup.exe") is None
    assert rf.score_asset("victory.zip.sha256") is None
    assert rf.score_asset("notes.txt") is None
    picked = rf.pick_asset([_asset("victory-src.zip"), _asset("victory-windows-x64.zip"), _asset("victory.exe")])
    assert picked["name"] == "victory-windows-x64.zip"


def test_normalize_asset_drops_foreign_hosts_and_bad_names():
    assert rf.normalize_asset({"name": "a.zip", "browser_download_url": "https://evil.example/a.zip"}, SLUG) is None
    assert rf.normalize_asset({"name": "..", "browser_download_url": f"https://github.com/{SLUG}/x"}, SLUG) is None
    a = rf.normalize_asset(_asset("a.zip", digest="sha256:" + "A" * 64, size=5), SLUG)
    assert a["digest"] == "sha256:" + "a" * 64 and a["size"] == 5


def test_latest_with_windows_asset_is_used_directly():
    calls = []

    def api(url):
        calls.append(url)
        return {"tag_name": "v2", "assets": [_asset("victory-win64.zip")]}

    rel = rf.resolve_release(SLUG, api, FakeOpener({}))
    assert rel["tag_name"] == "v2" and rel["asset"]["name"] == "victory-win64.zip"
    assert len(calls) == 1


def test_newest_without_windows_assets_scans_older_and_prereleases():
    def api(url):
        if url.endswith("/releases/latest"):
            return {"tag_name": "v3", "assets": [_asset("victory-linux.tar.gz")]}
        return [
            {"tag_name": "v3", "assets": [_asset("victory-linux.tar.gz")]},
            {"tag_name": "v3-rc", "prerelease": True, "assets": [_asset("victory-windows.zip")]},
            {"tag_name": "draft", "draft": True, "assets": [_asset("x-windows.zip")]},
        ]

    rel = rf.resolve_release(SLUG, api, FakeOpener({}))
    assert rel["tag_name"] == "v3-rc" and rel["prerelease"]
    assert any("v3" in n for n in rel["notes"])


def test_only_prereleases_latest_404_then_list():
    def api(url):
        if url.endswith("/releases/latest"):
            raise _http_error(404)
        return [{"tag_name": "v0.1-pre", "prerelease": True, "assets": [_asset("victory.exe")]}]

    assert rf.resolve_release(SLUG, api, FakeOpener({}))["asset"]["name"] == "victory.exe"


def test_no_releases_is_a_clear_error():
    def api(url):
        if url.endswith("/releases/latest"):
            raise _http_error(404)
        return []

    with pytest.raises(rf.FetchError) as ei:
        rf.resolve_release(SLUG, api, FakeOpener({}))
    assert ei.value.kind == "no_release" and "Clone & build" in ei.value.hint


def test_rate_limited_api_falls_back_to_release_page():
    def api(url):
        raise _http_error(403)

    page = (f'<a href="/{SLUG}/releases/download/v5/victory-windows.zip">zip</a>'
            f'<a href="/{SLUG}/releases/download/v5/victory-windows.zip.sha256">sha</a>'
            f'<a href="/{SLUG}/archive/refs/tags/v5.zip">Source code</a>')
    opener = FakeOpener({
        f"https://github.com/{SLUG}/releases/latest": (f"https://github.com/{SLUG}/releases/tag/v5", "<html/>"),
        f"https://github.com/{SLUG}/releases/expanded_assets/v5": (f"https://github.com/{SLUG}/releases/expanded_assets/v5", page),
    })
    rel = rf.resolve_release(SLUG, api, opener)
    assert rel["tag_name"] == "v5" and rel["asset"]["name"] == "victory-windows.zip"
    assert rel["source"] == "github.com release page"
    assert [a["name"] for a in rel["assets"]] == ["victory-windows.zip", "victory-windows.zip.sha256"]
    assert rf.checksum_sibling(rel["assets"], "victory-windows.zip")["name"].endswith(".sha256")


def test_rate_limited_and_page_says_no_release():
    def api(url):
        raise _http_error(403)

    opener = FakeOpener({f"https://github.com/{SLUG}/releases/latest": (f"https://github.com/{SLUG}/releases", "<html/>")})
    with pytest.raises(rf.FetchError) as ei:
        rf.resolve_release(SLUG, api, opener)
    assert ei.value.kind == "no_release"


def test_rate_limited_and_offline_mentions_token():
    def api(url):
        raise _http_error(403)

    opener = FakeOpener({f"https://github.com/{SLUG}/releases/latest": urllib.error.URLError("getaddrinfo failed")})
    with pytest.raises(rf.FetchError) as ei:
        rf.resolve_release(SLUG, api, opener)
    assert ei.value.kind == "rate_limited" and "token" in ei.value.hint


def test_missing_repo_and_bad_slug():
    def api(url):
        raise _http_error(404)

    with pytest.raises(rf.FetchError) as ei:
        rf.resolve_release(SLUG, api, FakeOpener({}))
    assert ei.value.kind == "no_repo"
    with pytest.raises(rf.FetchError):
        rf.resolve_release("not a slug", api, FakeOpener({}))


def test_retries_transient_then_succeeds_without_real_sleep():
    n = {"i": 0}
    slept = []

    def flaky():
        n["i"] += 1
        if n["i"] < 3:
            raise urllib.error.URLError("Connection reset by peer")
        return "ok"

    assert rf.with_retries(flaky, attempts=3, sleep=slept.append) == "ok"
    assert slept == [1.5, 3.0]


def test_retries_do_not_repeat_permanent_errors():
    n = {"i": 0}

    def bad():
        n["i"] += 1
        raise _http_error(404)

    with pytest.raises(urllib.error.HTTPError):
        rf.with_retries(bad, attempts=4, sleep=lambda s: None)
    assert n["i"] == 1


def test_network_errors_are_described_plainly():
    assert rf.describe_network_error(urllib.error.URLError("[SSL: CERTIFICATE_VERIFY_FAILED]"))[0] == "tls"
    assert rf.describe_network_error(urllib.error.URLError("getaddrinfo failed"))[0] == "dns"
    assert rf.describe_network_error(TimeoutError("timed out"))[0] == "timeout"


def test_safe_member_path_blocks_traversal(tmp_path):
    assert rf.safe_member_path(tmp_path, "../x.exe") is None
    assert rf.safe_member_path(tmp_path, "C:/x.exe") is None
    assert rf.safe_member_path(tmp_path, "bin\\victory.exe") == (tmp_path / "bin" / "victory.exe").resolve()
