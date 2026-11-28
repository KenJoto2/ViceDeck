"""Robust GitHub release lookup + download helpers for runtime binaries (stdlib only).

Why this exists: runtime downloads used to make a single anonymous call to
``api.github.com/repos/<r>/releases/latest``. That fails for many users because
the anonymous API quota (60 requests/hour per IP, shared with the update sensor
and anyone else behind the same NAT/VPN) runs out, because some repos only have
pre-releases or a newest release without Windows assets, and because one dropped
connection aborted the whole download. This module adds:

* retries with backoff for transient network/5xx errors (and short 429 waits),
* a non-API fallback that reads the public release pages on github.com
  (``/releases/latest`` redirect + ``/releases/expanded_assets/<tag>``), which
  does not consume API quota,
* scanning several recent releases (including pre-releases) for a usable
  Windows asset instead of giving up on the newest one,
* plain-language error messages with the reason and the next step.

Everything returned from GitHub is treated as untrusted data: only asset names,
URLs on GitHub hosts, sizes and digests are kept.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
USER_AGENT = "ViceDeck-RuntimeFetch/2.4"
TRANSIENT_HTTP = {500, 502, 503, 504, 520, 522, 524}
SUPPORTED_EXTS = (".zip", ".exe", ".7z", ".tar.gz", ".tgz")
NON_WINDOWS_TOKENS = ("linux", "darwin", "macos", "osx", "ubuntu", "aarch64", "arm64", "android", ".appimage")
WINDOWS_TOKENS = ("win64", "win32", "windows", "-win", "_win", "win-", "win_", "msvc", "x86_64-pc-windows", "pc-windows")
SKIP_SUFFIXES = (".appimage", ".dmg", ".deb", ".rpm", ".pkg", ".sha256", ".sha256sum", ".sig", ".asc", ".minisig", ".txt", ".json", ".md")


class FetchError(Exception):
    """A user-facing failure with a short machine-readable ``kind``."""

    def __init__(self, kind: str, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.hint = hint

    def as_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "error": self.message, "hint": self.hint}


# --------------------------------------------------------------------------- HTTP

def describe_network_error(exc: BaseException) -> tuple[str, str]:
    """Map low-level exceptions to (kind, plain sentence)."""
    text = str(exc)
    low = text.lower()
    if isinstance(exc, urllib.error.HTTPError):
        return f"http_{exc.code}", f"GitHub answered HTTP {exc.code} ({exc.reason})."
    if "certificate" in low or "ssl" in low:
        return "tls", ("A secure connection to GitHub could not be verified (often antivirus HTTPS scanning, "
                       "a corporate proxy, or a wrong system clock).")
    if "timed out" in low or isinstance(exc, TimeoutError):
        return "timeout", "The connection to GitHub timed out."
    if "getaddrinfo" in low or "name or service not known" in low or "nodename" in low or "no address" in low:
        return "dns", "This PC could not look up github.com (offline, DNS or firewall)."
    if "refused" in low or "unreachable" in low or "reset" in low or "aborted" in low:
        return "network", "The connection to GitHub was refused or dropped (firewall, VPN or proxy)."
    if "proxy" in low or "407" in low:
        return "proxy", "A proxy blocked or needs credentials for the connection to GitHub."
    return "network", f"Network error talking to GitHub: {text[:160]}"


def is_transient(exc: BaseException) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in TRANSIENT_HTTP or exc.code == 429
    kind, _ = describe_network_error(exc)
    return kind in ("timeout", "network")


def with_retries(fn: Callable[[], Any], attempts: int = 3, base_delay: float = 1.5,
                 sleep: Callable[[float], None] = time.sleep, log: Callable[[str], None] | None = None) -> Any:
    """Run ``fn`` retrying transient failures with exponential backoff."""
    last: BaseException | None = None
    for i in range(max(1, attempts)):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - re-raised below
            last = exc
            if i == attempts - 1 or not is_transient(exc):
                raise
            delay = base_delay * (2 ** i)
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                try:
                    delay = max(delay, min(15.0, float(exc.headers.get("Retry-After") or 0)))
                except Exception:
                    pass
            if log:
                log(f"[runtime] {describe_network_error(exc)[1]} Retrying in {delay:.0f}s ({i + 2}/{attempts})...")
            sleep(delay)
    raise last  # pragma: no cover


def _open(opener: Any, url: str, headers: dict[str, str], timeout: int) -> Any:
    req = urllib.request.Request(url, headers=headers)
    return opener.open(req, timeout=timeout)


def http_get_text(opener: Any, url: str, timeout: int = 20, limit: int = 4 * 1024 * 1024,
                  headers: dict[str, str] | None = None) -> tuple[str, str]:
    """GET a text page; returns (final_url, text). Raises urllib errors."""
    h = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.5"}
    h.update(headers or {})
    with _open(opener, url, h, timeout) as resp:
        final = resp.geturl() if hasattr(resp, "geturl") else url
        data = resp.read(limit + 1)
    if len(data) > limit:
        data = data[:limit]
    return final, data.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- assets

def normalize_asset(raw: Any, slug: str) -> dict[str, Any] | None:
    """Keep only safe fields of an API asset or an HTML-scraped one."""
    if not isinstance(raw, dict):
        return None
    name = Path(str(raw.get("name") or "")).name.strip()
    url = str(raw.get("browser_download_url") or raw.get("url") or "").strip()
    if not name or name in (".", "..") or len(name) > 200:
        return None
    try:
        p = urllib.parse.urlparse(url)
    except Exception:
        return None
    if p.scheme != "https" or (p.hostname or "").lower() not in ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"):
        return None
    out: dict[str, Any] = {"name": name, "browser_download_url": url}
    size = raw.get("size")
    if isinstance(size, int) and size >= 0:
        out["size"] = size
    digest = str(raw.get("digest") or "").strip()
    if digest.lower().startswith("sha256:") and re.fullmatch(r"[0-9a-fA-F]{64}", digest[7:]):
        out["digest"] = "sha256:" + digest[7:].lower()
    return out


def score_asset(name: str) -> int | None:
    """Score a release asset for a Windows runtime; None = not usable."""
    low = name.lower()
    if not low.endswith(SUPPORTED_EXTS) or low.endswith(SKIP_SUFFIXES):
        return None
    is_win = any(w in low for w in WINDOWS_TOKENS)
    if any(t in low for t in NON_WINDOWS_TOKENS) and not is_win:
        return None
    if re.search(r"(^|[^a-z])(setup|installer|install|unins|redist|vc_redist|dotnet)([^a-z]|$)", low):
        return None
    score = 0
    if is_win:
        score += 50
    if any(t in low for t in ("x86_64", "x64", "amd64")):
        score += 10
    if low.endswith(".zip"):
        score += 20
    elif low.endswith(".exe"):
        score += 18
    elif low.endswith(".7z"):
        score += 12
    else:
        score += 8
    if any(g in low for g in ("release", "bin", "portable")):
        score += 10
    if any(b in low for b in ("pdb", "debug", "symbols", "src", "source", "dbg")):
        score -= 25
    return score


def pick_asset(assets: list[dict[str, Any]]) -> dict[str, Any] | None:
    scored = [(score_asset(str(a.get("name") or "")), a) for a in assets]
    usable = [(s, a) for s, a in scored if s is not None]
    if not usable:
        return None
    usable.sort(key=lambda it: (it[0], -len(str(it[1].get("name") or ""))), reverse=True)
    return usable[0][1]


def checksum_sibling(assets: list[dict[str, Any]], asset_name: str) -> dict[str, Any] | None:
    want = {f"{asset_name}.sha256".lower(), f"{asset_name}.sha256sum".lower()}
    for a in assets:
        if str(a.get("name") or "").lower() in want:
            return a
    for a in assets:  # a combined SHA256SUMS file
        if str(a.get("name") or "").lower() in ("sha256sums", "sha256sums.txt", "checksums.txt", "checksums.sha256"):
            return a
    return None


# --------------------------------------------------------------------------- HTML fallback

_DL_HREF = re.compile(r'href="(/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+/releases/download/[^"#?]+)"')
_TAG_FROM_URL = re.compile(r"/releases/tag/([^/?#]+)")


def parse_expanded_assets(page: str, slug: str) -> list[dict[str, Any]]:
    """Extract downloadable assets from github.com/<slug>/releases/expanded_assets/<tag> HTML."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    prefix = f"/{slug.lower()}/releases/download/"
    for m in _DL_HREF.finditer(page or ""):
        href = html.unescape(m.group(1))
        if not href.lower().startswith(prefix) or href in seen:
            continue
        seen.add(href)
        name = urllib.parse.unquote(href.rsplit("/", 1)[-1])
        a = normalize_asset({"name": name, "browser_download_url": "https://github.com" + href}, slug)
        if a:
            out.append(a)
    return out


def tag_from_release_url(url: str) -> str:
    m = _TAG_FROM_URL.search(url or "")
    return urllib.parse.unquote(m.group(1)) if m else ""


def resolve_release_via_html(opener: Any, slug: str, log: Callable[[str], None] | None = None) -> dict[str, Any] | None:
    """Find the latest release and its assets without the API. None = repo has no releases."""
    try:
        final, _ = with_retries(lambda: http_get_text(opener, f"https://github.com/{slug}/releases/latest", limit=256 * 1024), log=log)
    except urllib.error.HTTPError as he:
        if he.code == 404:
            return None
        raise
    tag = tag_from_release_url(final)
    if not tag:
        return None  # redirected back to /releases => no published (non-pre) release
    _, page = with_retries(lambda: http_get_text(opener, f"https://github.com/{slug}/releases/expanded_assets/{urllib.parse.quote(tag, safe='')}"), log=log)
    return {"tag_name": tag, "assets": parse_expanded_assets(page, slug), "source": "github.com release page"}


# --------------------------------------------------------------------------- resolution

def resolve_release(slug: str, api_get: Callable[[str], Any], opener: Any,
                    log: Callable[[str], None] | None = None, max_releases: int = 10) -> dict[str, Any]:
    """Return {"tag_name", "assets", "asset", "source", "notes": [...]} or raise FetchError.

    ``api_get(url)`` returns parsed JSON (and raises urllib errors); ``opener`` is used for
    the github.com page fallback.
    """
    if not SLUG_RE.match(slug or ""):
        raise FetchError("bad_repo", f"'{slug}' is not a GitHub owner/repo.", "Fix the runtime's upstream in config.")
    notes: list[str] = []
    api_failure: BaseException | None = None
    releases: list[dict[str, Any]] = []
    api_no_releases = False

    try:
        latest = with_retries(lambda: api_get(f"https://api.github.com/repos/{slug}/releases/latest"), log=log)
        if isinstance(latest, dict):
            releases.append(latest)
    except urllib.error.HTTPError as he:
        if he.code != 404:
            api_failure = he
    except Exception as exc:  # noqa: BLE001
        api_failure = exc

    if api_failure is None:
        # Newest release may be missing Windows assets (or there are only pre-releases): scan a few more.
        first = releases[0] if releases else None
        if first is None or pick_asset([a for a in (normalize_asset(x, slug) for x in first.get("assets") or []) if a]) is None:
            try:
                lst = with_retries(lambda: api_get(f"https://api.github.com/repos/{slug}/releases?per_page={max_releases}"), log=log)
                if isinstance(lst, list):
                    releases.extend(r for r in lst if isinstance(r, dict) and not r.get("draft"))
                if not releases:
                    api_no_releases = True
            except urllib.error.HTTPError as he:
                if he.code == 404:
                    raise FetchError("no_repo", f"GitHub says {slug} does not exist or is private.",
                                     "Check the runtime's upstream, or add a GitHub token if the repo is private.")
                api_failure = he
            except Exception as exc:  # noqa: BLE001
                api_failure = exc

    if api_failure is not None:
        kind, sentence = describe_network_error(api_failure)
        rate_limited = isinstance(api_failure, urllib.error.HTTPError) and api_failure.code in (403, 429)
        notes.append(("GitHub API rate limit reached; " if rate_limited else sentence + " ") + "trying the public release page instead.")
        if log:
            log(f"[runtime] {notes[-1]}")
        try:
            rel = resolve_release_via_html(opener, slug, log=log)
        except Exception as exc:  # noqa: BLE001
            k2, s2 = describe_network_error(exc)
            if rate_limited:
                raise FetchError("rate_limited", "GitHub refused the API request (usually the hourly limit for your network) and the release page could not be read either.",
                                 "Wait up to an hour, or add a GitHub token (Developer Dashboard) to raise the limit to 5,000/hour.") from exc
            raise FetchError(k2, s2, "Check your internet connection, VPN/proxy and firewall, then try again.") from exc
        if rel is None:
            raise FetchError("no_release", f"{slug} has no published releases to download.",
                             "Use Clone & build in the setup wizard, or pick a runtime that publishes releases.")
        releases = [rel]

    if api_no_releases or not releases:
        raise FetchError("no_release", f"{slug} has no published releases to download.",
                         "Use Clone & build in the setup wizard, or pick a runtime that publishes releases.")

    seen_tags: list[str] = []
    for rel in releases[: max_releases + 1]:
        assets = [a for a in (normalize_asset(x, slug) for x in rel.get("assets") or []) if a]
        tag = str(rel.get("tag_name") or "latest")[:120]
        if tag in seen_tags:
            continue
        seen_tags.append(tag)
        chosen = pick_asset(assets)
        if chosen:
            if tag != seen_tags[0]:
                notes.append(f"Newest release {seen_tags[0]} has no Windows download; using {tag}.")
            return {"tag_name": tag, "assets": assets, "asset": chosen, "prerelease": bool(rel.get("prerelease")),
                    "source": rel.get("source") or "GitHub API", "notes": notes}
    raise FetchError("no_windows_asset",
                     f"{slug} has releases ({', '.join(seen_tags[:3])}) but none include a Windows download (.zip/.exe/.7z).",
                     "Use Clone & build in the setup wizard to compile it from source.")


# --------------------------------------------------------------------------- extraction

def extract_7z(archive: Path, dest: Path, timeout: int = 600) -> tuple[bool, str]:
    """Extract a .7z with 7-Zip if installed, else Windows' bsdtar (tar.exe). Returns (ok, detail)."""
    tools: list[list[str]] = []
    for exe in ("7z", "7za", "7zz"):
        p = shutil.which(exe)
        if p:
            tools.append([p, "x", "-y", f"-o{dest}", str(archive)])
    for guess in (r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe"):
        if Path(guess).is_file():
            tools.append([guess, "x", "-y", f"-o{dest}", str(archive)])
    tar = shutil.which("tar")
    if tar:
        tools.append([tar, "-xf", str(archive), "-C", str(dest)])
    last = "no 7-Zip or tar found"
    for cmd in tools:
        try:
            kw: dict[str, Any] = {}
            if hasattr(subprocess, "CREATE_NO_WINDOW"):
                kw["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, **kw)
            if r.returncode == 0:
                return True, Path(cmd[0]).name
            last = (r.stdout or b"").decode("utf-8", errors="replace")[-200:] or f"exit {r.returncode}"
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
    return False, last


def safe_member_path(dest: Path, name: str) -> Path | None:
    rel = Path(name.replace("\\", "/"))
    if not name or rel.is_absolute() or ".." in rel.parts or (rel.parts and rel.parts[0].endswith(":")):
        return None
    out = (dest / rel).resolve()
    return out if out.is_relative_to(dest.resolve()) else None


def to_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)
