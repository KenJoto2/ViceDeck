#!/usr/bin/env python3
"""Fresh-install smoke test for ViceDeck ZIP archives (stdlib only).

Accepts either a GitHub "Download ZIP"-style archive (top folder such as
``ViceDeck-main/``) or the release ZIP from ``tools/build_release.py``
(top folder ``ViceDeck/``). For each archive it:

  1. extracts into a fresh temp dir and finds the install root (the folder with app/server.py)
  2. py_compiles app/*.py
  3. starts ``python app/server.py --port <free port>`` with VICEDECK_NO_AUTO_UPDATE_POLL=1
  4. waits for /api/health, loads / (capturing the ``vd_session`` cookie when the server sets one)
  5. reads /api/state (with cookie / X-ViceDeck-Token from <root>/.vicedeck.session when present)
  6. checks config.json was auto-created from app/config.example.json
  7. POSTs /api/workspace/init and checks the workspace folders exist
  8. GETs /api/preflight and POSTs /api/launch/preview
  9. GETs every local script/style/image referenced by ui/index.html
 10. runs ``python app/vicedeck_window.py --check``
 11. shuts the server down via /api/shutdown (falls back to terminate)

Prints PASS/WARN/FAIL/SKIP per step; exit code is 0 only if no step FAILed.

Usage:
    python tools/fresh_install_check.py dist/ViceDeck-2.3.0.zip [more.zip ...] [--keep] [--strict-window]
"""
from __future__ import annotations

import argparse
import json
import os
import py_compile
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any

COOKIE_NAME = "vd_session"
TOKEN_HEADER = "X-ViceDeck-Token"
SESSION_FILE = ".vicedeck.session"
HEALTH_TIMEOUT_S = 45.0


class Report:
    def __init__(self, label: str) -> None:
        self.label = label
        self.rows: list[tuple[str, str, str]] = []

    def add(self, status: str, step: str, detail: str = "") -> None:
        self.rows.append((status, step, detail))
        line = f"  [{status:<4}] {step}"
        if detail:
            line += f" - {detail}"
        print(line, flush=True)

    @property
    def failed(self) -> bool:
        return any(status == "FAIL" for status, _, _ in self.rows)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def safe_extract(zip_path: Path, dest: Path) -> None:
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.infolist():
            name = member.filename.replace("\\", "/")
            parts = PurePosixPath(name).parts
            if name.startswith("/") or ".." in parts or (len(name) > 1 and name[1] == ":"):
                raise ValueError(f"unsafe path in archive: {member.filename!r}")
            target = (dest / name).resolve()
            if not target.is_relative_to(dest_resolved):
                raise ValueError(f"unsafe path in archive: {member.filename!r}")
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            mode = (member.external_attr >> 16) & 0o777
            if mode and os.name != "nt":
                os.chmod(target, mode)


def find_root(base: Path) -> Path | None:
    if (base / "app" / "server.py").is_file():
        return base
    for depth in range(1, 4):
        for candidate in sorted(base.glob("/".join(["*"] * depth))):
            if candidate.is_dir() and (candidate / "app" / "server.py").is_file():
                return candidate
    return None


class AssetParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.assets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        amap = {k.lower(): (v or "") for k, v in attrs}
        url = ""
        if tag in ("script", "img", "source") and amap.get("src"):
            url = amap["src"]
        elif tag == "link" and amap.get("href"):
            rel = amap.get("rel", "").lower()
            if any(word in rel for word in ("stylesheet", "icon", "preload", "manifest", "apple-touch-icon")):
                url = amap["href"]
        if url and not re.match(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", url, re.IGNORECASE):
            self.assets.append(url.split("#", 1)[0].split("?", 1)[0])


class Client:
    """Tiny HTTP client that carries the session cookie and token header."""

    def __init__(self, base: str, root: Path) -> None:
        self.base = base
        self.root = root
        self.cookies: dict[str, str] = {}
        self.token = ""

    def load_session_file(self) -> None:
        path = self.root / SESSION_FILE
        if self.token or not path.is_file():
            return
        raw = path.read_text(encoding="utf-8", errors="replace").strip()
        token = raw
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                token = str(data.get("token") or data.get("session") or data.get(COOKIE_NAME) or "")
            elif isinstance(data, str):
                token = data
        except ValueError:
            pass
        self.token = token.strip()

    def _absorb_cookies(self, headers: Any) -> None:
        for header in headers.get_all("Set-Cookie") or []:
            pair = header.split(";", 1)[0]
            if "=" in pair:
                key, value = pair.split("=", 1)
                self.cookies[key.strip()] = value.strip()
        if self.cookies.get(COOKIE_NAME):
            self.token = self.token or self.cookies[COOKIE_NAME]

    def request(self, method: str, path: str, body: Any = None, auth: bool = True, timeout: float = 30.0) -> tuple[int, bytes, Any]:
        data = None
        headers = {"Accept": "application/json, text/html;q=0.9, */*;q=0.5", "Origin": self.base, "Referer": self.base + "/"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if auth:
            if self.cookies:
                headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            if self.token:
                headers[TOKEN_HEADER] = self.token
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=timeout) as resp:
                self._absorb_cookies(resp.headers)
                return resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read() or b"", exc.headers

    def json(self, method: str, path: str, body: Any = None, auth: bool = True) -> tuple[int, Any]:
        status, raw, _ = self.request(method, path, body, auth=auth)
        try:
            return status, json.loads(raw.decode("utf-8"))
        except ValueError:
            return status, None


def _tail(path: Path, lines: int = 25) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join("      | " + line for line in text[-lines:])


def check_archive(zip_path: Path, keep: bool = False, strict_window: bool = False, python: str = sys.executable) -> bool:
    report = Report(zip_path.name)
    print(f"\n== Fresh install check: {zip_path}", flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="vicedeck-fresh-"))
    proc: subprocess.Popen | None = None
    log_path = tmp / "server.log"
    try:
        # 1. Extract & locate root
        try:
            safe_extract(zip_path, tmp / "x")
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            report.add("FAIL", "extract archive", str(exc))
            return False
        root = find_root(tmp / "x")
        if root is None:
            report.add("FAIL", "locate install root", "no folder containing app/server.py")
            return False
        report.add("PASS", "extract archive", f"root = {root.relative_to(tmp / 'x').as_posix() or '.'}")
        for leftover in ("config.json", ".vicedeck.local.json", "chat_store.json", "approvals.json", "workspace", "logs", ".git"):
            if (root / leftover).exists():
                report.add("FAIL", "archive is clean", f"ships user/VCS state: {leftover}")
                break
        else:
            report.add("PASS", "archive is clean", "no config.json / workspace / logs / secrets / .git")
        launcher = root / "Launch-ViceDeck.bat"
        if launcher.is_file():
            raw = launcher.read_bytes()
            lf_only = raw.count(b"\n") - raw.count(b"\r\n")
            report.add("PASS" if lf_only == 0 else "WARN", "Launch-ViceDeck.bat line endings",
                       "CRLF" if lf_only == 0 else f"{lf_only} LF-only lines (cmd.exe prefers CRLF)")
        else:
            report.add("FAIL", "Launch-ViceDeck.bat present", "missing")

        # 2. py_compile
        bad = []
        for py_file in sorted((root / "app").glob("*.py")):
            try:
                py_compile.compile(str(py_file), cfile=str(tmp / "check.pyc"), doraise=True)
            except py_compile.PyCompileError as exc:
                bad.append(f"{py_file.name}: {exc.msg.strip().splitlines()[-1] if exc.msg else exc}")
        report.add("FAIL" if bad else "PASS", "py_compile app/*.py", "; ".join(bad))
        if bad:
            return False

        example_path = root / "app" / "config.example.json"
        config_path = root / "config.json"

        # 3. Launch server
        port = free_port()
        env = dict(os.environ)
        env.update({"VICEDECK_NO_AUTO_UPDATE_POLL": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"})
        env.pop("VICEDECK_DEV", None)
        log_f = open(log_path, "wb")
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0
        proc = subprocess.Popen(
            [python, str(root / "app" / "server.py"), "--port", str(port)],
            cwd=str(root), env=env, stdout=log_f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        log_f.close()
        client = Client(f"http://127.0.0.1:{port}", root)
        deadline = time.time() + HEALTH_TIMEOUT_S
        healthy = False
        last_err = ""
        while time.time() < deadline:
            if proc.poll() is not None:
                last_err = f"server exited with code {proc.returncode}"
                break
            try:
                status, data = client.json("GET", "/api/health", auth=False)
                if status == 200 and isinstance(data, dict) and data.get("ok"):
                    healthy = True
                    break
                if status in (401, 403):
                    # Server is up but health is behind session auth; retry once with the token file.
                    client.load_session_file()
                    status, data = client.json("GET", "/api/health")
                    if status == 200:
                        healthy = True
                        break
                last_err = f"HTTP {status}"
            except OSError as exc:
                last_err = str(exc)
            time.sleep(0.3)
        if not healthy:
            report.add("FAIL", "server starts and /api/health ok", f"{last_err}\n{_tail(log_path)}")
            return False
        report.add("PASS", "server starts and /api/health ok", f"port {port}")

        # 4. GET / (session cookie)
        status, body, _ = client.request("GET", "/", auth=False)
        if status == 200 and b"<html" in body.lower():
            detail = f"{COOKIE_NAME} cookie set" if client.cookies.get(COOKIE_NAME) else f"no {COOKIE_NAME} cookie (server without session auth)"
            report.add("PASS", "GET / serves the UI", detail)
            if b'content="live"' not in body:
                report.add("WARN", "UI backend marker", "index.html not flagged vicedeck-backend=live")
        else:
            report.add("FAIL", "GET / serves the UI", f"HTTP {status}")
        client.load_session_file()

        # 5. /api/state
        status, state = client.json("GET", "/api/state")
        if status == 200 and isinstance(state, dict):
            report.add("PASS", "GET /api/state", f"{len(state)} keys" + (" (token auth)" if client.token else ""))
        else:
            report.add("FAIL", "GET /api/state", f"HTTP {status}" + ("" if client.token else " (no session token found)"))
        if client.token:
            status, _ = client.json("GET", "/api/state", auth=False)
            report.add("PASS" if status in (401, 403) else "FAIL", "/api/state rejects requests without token", f"HTTP {status}")
        else:
            report.add("SKIP", "/api/state rejects requests without token", "server exposes no session token")

        # 6. config.json auto-created
        if config_path.is_file():
            try:
                cfg = json.loads(config_path.read_text(encoding="utf-8-sig"))
                example = json.loads(example_path.read_text(encoding="utf-8-sig"))
                missing = sorted(k for k in example if k not in cfg)
                if missing:
                    report.add("FAIL", "config.json auto-created from example", f"missing keys: {', '.join(missing[:8])}")
                else:
                    report.add("PASS", "config.json auto-created from example", f"{len(cfg)} top-level keys")
            except ValueError as exc:
                report.add("FAIL", "config.json auto-created from example", f"invalid JSON: {exc}")
        else:
            report.add("FAIL", "config.json auto-created from example", "config.json not found")

        # 7. Workspace init
        status, data = client.json("POST", "/api/workspace/init", {})
        if status == 200 and isinstance(data, dict) and data.get("ok"):
            folders = data.get("folders") or []
            missing_dirs = [str(f.get("path")) for f in folders if isinstance(f, dict) and f.get("path") and not Path(str(f["path"])).is_dir()]
            if not (root / "workspace").is_dir():
                missing_dirs.append("workspace/")
            if missing_dirs:
                report.add("FAIL", "POST /api/workspace/init creates folders", "missing: " + ", ".join(missing_dirs))
            else:
                report.add("PASS", "POST /api/workspace/init creates folders", f"{len(folders)} folders")
        else:
            report.add("FAIL", "POST /api/workspace/init creates folders", f"HTTP {status}")

        # 8. Preflight + launch preview
        status, data = client.json("GET", "/api/preflight")
        if status == 200 and isinstance(data, dict):
            checks = data.get("checks") or []
            report.add("PASS", "GET /api/preflight", f"{len(checks)} checks" if checks else "")
        else:
            report.add("FAIL", "GET /api/preflight", f"HTTP {status}")
        status, data = client.json("POST", "/api/launch/preview", {})
        if status == 200 and isinstance(data, dict):
            note = "ok" if data.get("ok") else f"not launchable yet: {str(data.get('error') or '')[:90]}"
            report.add("PASS", "POST /api/launch/preview", note)
        else:
            report.add("FAIL", "POST /api/launch/preview", f"HTTP {status}")

        # 8b. Restart-to-Update status endpoint reports the installed version
        status, data = client.json("GET", "/api/launcher/update-status")
        if status == 200 and isinstance(data, dict) and data.get("ok"):
            want = ""
            try:
                want = str(json.loads((root / "app" / "config.example.json").read_text(encoding="utf-8-sig")).get("launcher_version") or "")
            except (OSError, ValueError):
                pass
            got = str(data.get("version") or "")
            ok = bool(got) and (not want or got == want) and not data.get("in_progress")
            report.add("PASS" if ok else "FAIL", "GET /api/launcher/update-status", f"version {got or '?'}" + ("" if ok else f" (expected {want or 'a version'}, in_progress={data.get('in_progress')})"))
        elif status == 404:
            report.add("SKIP", "GET /api/launcher/update-status", "older build without the endpoint")
        else:
            report.add("FAIL", "GET /api/launcher/update-status", f"HTTP {status}")

        # 9. Static assets referenced by ui/index.html
        parser = AssetParser()
        parser.feed((root / "ui" / "index.html").read_text(encoding="utf-8", errors="replace"))
        broken = []
        for asset in dict.fromkeys(parser.assets):
            path = "/" + asset.lstrip("./").lstrip("/")
            status, body, _ = client.request("GET", path)
            if status != 200 or not body:
                broken.append(f"{asset} ({status})")
        if broken:
            report.add("FAIL", "UI static assets load", ", ".join(broken))
        else:
            report.add("PASS", "UI static assets load", f"{len(parser.assets)} assets")

        # 10. Window host self-check
        try:
            res = subprocess.run([python, str(root / "app" / "vicedeck_window.py"), "--check"], cwd=str(root), env=env,
                                 capture_output=True, text=True, timeout=60)
            out = (res.stdout + res.stderr).strip().splitlines()
            line = out[-1] if out else ""
            if res.returncode == 0:
                report.add("PASS", "vicedeck_window.py --check", line)
            elif "tkinter=False" in line and "pywebview=False" in line and not strict_window:
                report.add("WARN", "vicedeck_window.py --check", f"no tkinter/pywebview in this Python (browser fallback only): {line}")
            else:
                report.add("FAIL", "vicedeck_window.py --check", f"exit {res.returncode}: {line}")
        except (OSError, subprocess.TimeoutExpired) as exc:
            report.add("FAIL", "vicedeck_window.py --check", str(exc))

        # 11. Clean shutdown
        try:
            status, _ = client.json("POST", "/api/shutdown", {})
        except OSError as exc:
            status = 0
            report.add("WARN", "POST /api/shutdown", str(exc))
        try:
            proc.wait(timeout=15)
            report.add("PASS" if status == 200 else "WARN", "server shuts down cleanly", f"HTTP {status}, exit code {proc.returncode}")
        except subprocess.TimeoutExpired:
            report.add("FAIL", "server shuts down cleanly", f"still running 15s after /api/shutdown (HTTP {status})")
        log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
        if "Traceback (most recent call last)" in log_text:
            report.add("WARN", "server log has no tracebacks", "\n" + _tail(log_path, 40))
        return not report.failed
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        fails = sum(1 for s, _, _ in report.rows if s == "FAIL")
        print(f"== {'FAIL' if report.failed else 'PASS'}: {zip_path.name} ({len(report.rows)} steps, {fails} failed)", flush=True)
        if keep:
            print(f"   kept extracted install at {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test a ViceDeck ZIP as a fresh install.")
    parser.add_argument("zips", nargs="+", help="release zip and/or GitHub-style repo zip")
    parser.add_argument("--keep", action="store_true", help="keep the extracted temp install for inspection")
    parser.add_argument("--strict-window", action="store_true", help="treat a missing tkinter/pywebview as FAIL")
    parser.add_argument("--python", default=sys.executable, help="interpreter used to run the install (default: this one)")
    args = parser.parse_args(argv)
    ok = True
    for raw in args.zips:
        zip_path = Path(raw).resolve()
        if not zip_path.is_file():
            print(f"[FAIL] {raw}: not a file")
            ok = False
            continue
        ok = check_archive(zip_path, keep=args.keep, strict_window=args.strict_window, python=args.python) and ok
    print("\nOVERALL:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
