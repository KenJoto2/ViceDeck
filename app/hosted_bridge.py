"""Hosted bridge: lets the ViceDeck web page (GitHub Pages) drive the ViceDeck service on this PC.

Security model (see GUIDE.md "Use ViceDeck from the web link"):
- The service still listens on 127.0.0.1 only, and the Host header must be 127.0.0.1/localhost (no DNS rebinding).
- Only allowlisted HTTPS origins (the official Pages site, the Pages site of the configured upstream, and any
  extra `hosted_origins` in config.json) may talk to it cross-origin. Browsers set the Origin header; web pages
  cannot fake it.
- An allowlisted origin gets nothing but /api/hello and the pairing endpoints until the person approves a pairing
  request inside the ViceDeck window on this PC. The page and the window both show the same 4-character code.
- Approval mints a random pairing token for that one origin. Only a SHA-256 hash is stored on disk. The token is
  handed out once, unused tokens expire after 30 days, and Settings can unpair every site at once.
- Pairing management (approve, deny, list, unpair) only works from the local window, never from a hosted page.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable

DEFAULT_ORIGINS: tuple[str, ...] = ("https://kenjoto2.github.io",)
REQUEST_TTL_S = 180
TOKEN_IDLE_TTL_S = 30 * 24 * 3600
MAX_PENDING = 4
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I
_NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{22,128}$")
_ORIGIN_RE = re.compile(r"^https://[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?(?::\d{1,5})?$")
_SLUG_RE = re.compile(r"^([A-Za-z0-9-]{1,39})/[A-Za-z0-9_.-]{1,100}$")


def normalize_origin(raw: Any) -> str:
    """Return a canonical https origin ("https://host[:port]") or "" if it is not one."""
    s = str(raw or "").strip().lower().rstrip("/")
    return s if _ORIGIN_RE.match(s) else ""


def pages_origin_for_slug(slug: Any) -> str:
    """owner/repo (or a github.com URL) -> https://owner.github.io, else ""."""
    s = str(slug or "").strip()
    s = re.sub(r"^https?://github\.com/", "", s, flags=re.IGNORECASE).removesuffix(".git").strip("/")
    m = _SLUG_RE.match(s)
    return f"https://{m.group(1).lower()}.github.io" if m else ""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class PairingStore:
    def __init__(self, path: Path, config_fn: Callable[[], dict[str, Any]] | None = None, clock: Callable[[], float] = time.time):
        self.path = Path(path)
        self._config_fn = config_fn or (lambda: {})
        self._now = clock
        self._lock = threading.Lock()
        self._pending: dict[str, dict[str, Any]] = {}  # request id -> request
        self._pairs: list[dict[str, Any]] = self._load()

    # --- origins -------------------------------------------------------------------------------------
    def allowed_origins(self) -> set[str]:
        cfg = self._config_fn() or {}
        out = {o for o in DEFAULT_ORIGINS}
        up = pages_origin_for_slug(cfg.get("launcher_upstream"))
        if up:
            out.add(up)
        extra = cfg.get("hosted_origins")
        if isinstance(extra, (list, tuple)):
            out.update(o for o in (normalize_origin(x) for x in extra) if o)
        if cfg.get("hosted_bridge_enabled") is False:
            return set()
        return out

    def is_allowed(self, origin: Any) -> bool:
        o = normalize_origin(origin)
        return bool(o) and o in self.allowed_origins()

    # --- persistence ---------------------------------------------------------------------------------
    def _load(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        pairs = data.get("pairs") if isinstance(data, dict) else None
        if not isinstance(pairs, list):
            return []
        return [p for p in pairs if isinstance(p, dict) and normalize_origin(p.get("origin")) and isinstance(p.get("hash"), str)]

    def _save(self) -> None:
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"pairs": self._pairs}, fh, indent=2)
            tmp.replace(self.path)
        except OSError:
            pass

    def _prune(self) -> None:
        now = self._now()
        for rid in [k for k, r in self._pending.items() if now - r["created"] > REQUEST_TTL_S]:
            del self._pending[rid]
        before = len(self._pairs)
        self._pairs = [p for p in self._pairs if now - float(p.get("last_used") or p.get("created") or 0) < TOKEN_IDLE_TTL_S]
        if len(self._pairs) != before:
            self._save()

    # --- pairing flow --------------------------------------------------------------------------------
    def request(self, origin: Any, nonce: Any, label: Any = "") -> dict[str, Any]:
        o = normalize_origin(origin)
        if not o or o not in self.allowed_origins():
            return {"ok": False, "error": "This site is not allowed to pair with ViceDeck."}
        n = str(nonce or "")
        if not _NONCE_RE.match(n):
            return {"ok": False, "error": "Bad pairing nonce."}
        with self._lock:
            self._prune()
            for r in self._pending.values():
                if r["origin"] == o and hmac.compare_digest(r["nonce"], n):
                    return {"ok": True, "id": r["id"], "code": r["code"], "expires_in": int(REQUEST_TTL_S - (self._now() - r["created"]))}
            if len(self._pending) >= MAX_PENDING:
                return {"ok": False, "error": "Too many pairing requests are waiting. Answer or close them in the ViceDeck window first."}
            rid = secrets.token_hex(8)
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))
            self._pending[rid] = {
                "id": rid, "origin": o, "nonce": n, "code": code, "created": self._now(),
                "label": re.sub(r"[^\w .,()/-]", "", str(label or ""))[:60], "state": "waiting", "token": "",
            }
            return {"ok": True, "id": rid, "code": code, "expires_in": REQUEST_TTL_S, "new": True}

    def pending(self) -> list[dict[str, Any]]:
        with self._lock:
            self._prune()
            return [
                {"id": r["id"], "origin": r["origin"], "code": r["code"], "label": r["label"], "expires_in": int(REQUEST_TTL_S - (self._now() - r["created"]))}
                for r in self._pending.values() if r["state"] == "waiting"
            ]

    def decide(self, rid: Any, allow: bool) -> dict[str, Any]:
        with self._lock:
            self._prune()
            r = self._pending.get(str(rid or ""))
            if not r or r["state"] != "waiting":
                return {"ok": False, "error": "That pairing request expired. Start again from the web page."}
            if not allow:
                r["state"] = "denied"
                return {"ok": True, "state": "denied"}
            token = secrets.token_urlsafe(32)
            now = self._now()
            self._pairs.append({"origin": r["origin"], "hash": _hash(token), "created": now, "last_used": now, "label": r["label"]})
            self._save()
            r["state"] = "granted"
            r["token"] = token
            return {"ok": True, "state": "granted", "origin": r["origin"]}

    def claim(self, origin: Any, nonce: Any) -> dict[str, Any]:
        """Polled by the web page. Hands the token over exactly once, and only to the origin that asked."""
        o = normalize_origin(origin)
        n = str(nonce or "")
        with self._lock:
            self._prune()
            for rid, r in list(self._pending.items()):
                if r["origin"] != o or not _NONCE_RE.match(n) or not hmac.compare_digest(r["nonce"], n):
                    continue
                if r["state"] == "granted":
                    del self._pending[rid]
                    return {"ok": True, "state": "granted", "token": r["token"]}
                if r["state"] == "denied":
                    del self._pending[rid]
                    return {"ok": True, "state": "denied"}
                return {"ok": True, "state": "waiting", "code": r["code"]}
        return {"ok": True, "state": "expired"}

    def verify(self, origin: Any, token: Any) -> bool:
        o = normalize_origin(origin)
        t = str(token or "")
        if not o or not t or len(t) > 200 or o not in self.allowed_origins():
            return False
        h = _hash(t)
        with self._lock:
            for p in self._pairs:
                if p.get("origin") == o and hmac.compare_digest(str(p.get("hash")), h):
                    now = self._now()
                    idle = now - float(p.get("last_used") or 0)
                    if idle >= TOKEN_IDLE_TTL_S:
                        return False
                    if idle > 3600:  # touch at most hourly
                        p["last_used"] = now
                        self._save()
                    return True
        return False

    def forget(self, origin: Any, token: Any) -> bool:
        """A paired page disconnecting itself: drop just its own token."""
        o = normalize_origin(origin)
        h = _hash(str(token or ""))
        with self._lock:
            before = len(self._pairs)
            self._pairs = [p for p in self._pairs if not (p.get("origin") == o and hmac.compare_digest(str(p.get("hash")), h))]
            if len(self._pairs) != before:
                self._save()
                return True
        return False

    def list_pairs(self) -> list[dict[str, Any]]:
        with self._lock:
            self._prune()
            return [{"origin": p["origin"], "label": p.get("label", ""), "created": p.get("created"), "last_used": p.get("last_used")} for p in self._pairs]

    def revoke(self, origins: Iterable[str] | None = None) -> int:
        with self._lock:
            keep_out = None if origins is None else {normalize_origin(o) for o in origins}
            before = len(self._pairs)
            self._pairs = [] if keep_out is None else [p for p in self._pairs if p.get("origin") not in keep_out]
            for r in self._pending.values():
                if keep_out is None or r["origin"] in keep_out:
                    r["state"] = "denied"
            self._save()
            return before - len(self._pairs)


# Endpoints a hosted origin may call before it is paired.
HOSTED_PUBLIC = {("GET", "/api/hello"), ("GET", "/api/health"), ("GET", "/api/pair/claim"), ("POST", "/api/pair/request")}
# Endpoints only the local window may call, even with a valid pairing.
LOCAL_ONLY_PREFIX = "/api/pair/"


def cors_headers(origin: str, preflight: bool, private_network: bool) -> list[tuple[str, str]]:
    out = [("Access-Control-Allow-Origin", origin), ("Vary", "Origin")]
    if preflight:
        out += [
            ("Access-Control-Allow-Methods", "GET, POST"),
            ("Access-Control-Allow-Headers", "Content-Type, X-ViceDeck-Pair"),
            ("Access-Control-Max-Age", "600"),
        ]
        if private_network:
            # Chrome Private Network Access preflight (public site -> 127.0.0.1).
            out.append(("Access-Control-Allow-Private-Network", "true"))
    return out


# --- vicedeck:// protocol (Windows, per user, no admin) ---------------------------------------------
PROTOCOL = "vicedeck"


def protocol_command(root: Path, python_exe: str) -> str:
    exe = Path(python_exe)
    pyw = exe.with_name("pythonw.exe")
    runner = pyw if pyw.is_file() else exe
    return f'"{runner}" "{Path(root) / "app" / "protocol_handler.py"}" "%1"'


def register_protocol(root: Path, python_exe: str) -> dict[str, Any]:
    """Register vicedeck:// for the current user so the web page can start ViceDeck. Windows only."""
    if os.name != "nt":
        return {"ok": False, "error": "vicedeck:// links are only registered on Windows."}
    try:
        import winreg  # type: ignore[import-not-found]

        cmd = protocol_command(root, python_exe)
        base = rf"Software\Classes\{PROTOCOL}"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + r"\shell\open\command") as k:
                if winreg.QueryValueEx(k, "")[0] == cmd:
                    return {"ok": True, "changed": False}
        except OSError:
            pass
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:ViceDeck")
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r"\DefaultIcon") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, str(Path(root) / "ui" / "assets" / "tray-icon.ico"))
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r"\shell\open\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)
        return {"ok": True, "changed": True}
    except Exception as exc:  # registry locked down by policy, etc.
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
