#!/usr/bin/env python3
"""Two-node P2P smoke test for ViceDeck (stdlib only).

Copies a ViceDeck install (a git checkout, an extracted repo ZIP or a release
folder) into two scratch folders, gives each its own control/P2P ports and the
same mesh secret, boots both servers, and checks the P2P claims made in
GUIDE.md end to end:

  1. both nodes boot; the control API needs the session token (401 without it)
  2. the P2P port answers /api/chat/ping only when the ping is signed with the mesh secret
  3. node A adds node B by URL (manual peer add) and the peer shows as trusted + online
  4. A sends a text message -> it arrives on B, and A records delivery "sent to 1/1"
  5. B has NOT added A, so B's reply stays local (one hop, peers must add each other)
  6. B adds A -> B's reply now arrives on A
  7. connection test (peers action "test") reports latency
  8. push-fork message (repo key "launcher"; a throwaway git repo is created in A's copy)
  9. agent card share arrives on B with a secret-free agent_card
 10. a message signed with the WRONG secret, and an unsigned one, are rejected with 403
 11. a remote message for an unknown room lands in #general-lobby (remote peers cannot create rooms)
 12. the P2P listener rate-limits bursts (HTTP 429) and refuses non-chat paths (404)
 13. UDP LAN discovery (best effort: broadcast may not loop back in sandboxes -> SKIP)

Usage:
    python tools/p2p_smoke.py [--repo PATH] [--keep] [--secret S] [--timeout 45]

Exit code is 0 when no step FAILs.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

TOKEN_HEADER = "X-ViceDeck-Token"
SESSION_FILE = ".vicedeck.session"
COPY_IGNORE = shutil.ignore_patterns(
    ".git", "workspace", "logs", "dist", "__pycache__", "*.pyc", "config.json", "chat_store.json",
    "approvals.json", "update_state.json", ".vicedeck.local.json", ".vicedeck.session", ".update_backup",
    "node_modules", ".pytest_cache", ".ruff_cache",
)


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, status: str, step: str, detail: str = "") -> None:
        self.rows.append((status, step, detail))
        print(f"  [{status:<4}] {step}" + (f" - {detail}" if detail else ""), flush=True)

    def check(self, ok: bool, step: str, detail: str = "") -> bool:
        self.add("PASS" if ok else "FAIL", step, detail)
        return ok

    @property
    def failed(self) -> bool:
        return any(s == "FAIL" for s, _, _ in self.rows)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def sign(secret: str, body: bytes, ts: int | None = None) -> dict[str, str]:
    """Same scheme as server.py: HMAC-SHA256(secret, ts + "." + body)."""
    ts_s = str(int(time.time()) if ts is None else ts)
    mac = hmac.new(secret.encode(), ts_s.encode() + b"." + body, hashlib.sha256).hexdigest()
    return {"X-ViceDeck-Ts": ts_s, "X-ViceDeck-Sig": mac}


def http(method: str, url: str, body: Any = None, headers: dict[str, str] | None = None, raw: bytes | None = None, timeout: float = 8.0) -> tuple[int, Any]:
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    hdrs = dict(headers or {})
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", "replace")
            code = resp.status
    except urllib.error.HTTPError as he:
        text = he.read().decode("utf-8", "replace")
        code = he.code
    except Exception as exc:  # connection refused, timeout...
        return 0, {"error": str(exc)}
    try:
        return code, json.loads(text) if text else {}
    except ValueError:
        return code, {"raw": text[:200]}


class Node:
    def __init__(self, name: str, root: Path, port: int, p2p_port: int) -> None:
        self.name, self.root, self.port, self.p2p_port = name, root, port, p2p_port
        self.proc: subprocess.Popen[bytes] | None = None
        self.token = ""

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def p2p(self) -> str:
        return f"http://127.0.0.1:{self.p2p_port}"

    def api(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        return http(method, self.base + path, body if body is not None else ({} if method == "POST" else None), {TOKEN_HEADER: self.token})

    def chat(self) -> dict[str, Any]:
        return self.api("GET", "/api/chat/state")[1]


def prepare(src: Path, dest: Path, port: int, p2p_port: int, secret: str) -> Node:
    shutil.copytree(src, dest, ignore=COPY_IGNORE)
    example = json.loads((dest / "app" / "config.example.json").read_text(encoding="utf-8-sig"))
    example["setup_completed"] = True
    mp = example.setdefault("multiplayer", {})
    mp["p2p_port"] = p2p_port
    mp["udp_discovery"] = True
    ap = example.setdefault("app_prefs", {})
    ap["auto_check_updates"] = False
    ap["auto_open_browser"] = False
    (dest / "config.json").write_text(json.dumps(example, indent=2), encoding="utf-8")
    (dest / ".vicedeck.local.json").write_text(json.dumps({"mesh_secret": secret}), encoding="utf-8")
    return Node(dest.name, dest, port, p2p_port)


def boot(node: Node, timeout: float) -> bool:
    env = dict(os.environ, VICEDECK_NO_AUTO_UPDATE_POLL="1", VICEDECK_NO_BROWSER="1", PYTHONDONTWRITEBYTECODE="1")
    log = open(node.root / "smoke-server.log", "wb")  # noqa: SIM115 - closed with the process
    node.proc = subprocess.Popen([sys.executable, str(node.root / "app" / "server.py"), "--port", str(node.port)],
                                 cwd=str(node.root), env=env, stdout=log, stderr=subprocess.STDOUT)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if node.proc.poll() is not None:
            return False
        code, _ = http("GET", node.base + "/api/health", timeout=2)
        tok = node.root / SESSION_FILE
        if code == 200 and tok.is_file() and tok.read_text(encoding="utf-8").strip():
            node.token = tok.read_text(encoding="utf-8").strip()
            return True
        time.sleep(0.4)
    return False


def shutdown(node: Node) -> None:
    if not node.proc:
        return
    if node.proc.poll() is None:
        node.api("POST", "/api/shutdown")
        try:
            node.proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            node.proc.terminate()
            try:
                node.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                node.proc.kill()


def wait_for(pred: Any, timeout: float = 8.0, step: float = 0.25) -> Any:
    deadline = time.time() + timeout
    while time.time() < deadline:
        val = pred()
        if val:
            return val
        time.sleep(step)
    return None


def find_msg(chat: dict[str, Any], needle: str, room: str | None = None) -> dict[str, Any] | None:
    rooms = chat.get("messages_by_room") or {}
    for rid, msgs in rooms.items():
        if room and rid != room:
            continue
        for m in msgs:
            if needle in str(m.get("text") or ""):
                return m
    return None


def init_git_repo(root: Path) -> bool:
    if not shutil.which("git"):
        return False
    env = dict(os.environ, GIT_AUTHOR_NAME="smoke", GIT_AUTHOR_EMAIL="smoke@local", GIT_COMMITTER_NAME="smoke", GIT_COMMITTER_EMAIL="smoke@local")
    try:
        for args in (["init", "-q", "-b", "main"], ["add", "app", "ui"], ["commit", "-q", "-m", "p2p smoke commit"]):
            subprocess.run(["git", *args], cwd=str(root), env=env, check=True, capture_output=True, timeout=60)
        return True
    except Exception:
        return False


def run(repo: Path, secret: str, keep: bool, timeout: float) -> int:
    rep = Report()
    scratch = Path(tempfile.mkdtemp(prefix="vd-p2p-smoke-"))
    print(f"ViceDeck P2P smoke test\n  source:  {repo}\n  scratch: {scratch}", flush=True)
    a = prepare(repo, scratch / "node-a", free_port(), free_port(), secret)
    b = prepare(repo, scratch / "node-b", free_port(), free_port(), secret)
    nodes = [a, b]
    try:
        have_git = init_git_repo(a.root)
        for n in nodes:
            if not rep.check(boot(n, timeout), f"boot {n.name}", f"control :{n.port}, P2P :{n.p2p_port}"):
                print((n.root / "smoke-server.log").read_text(encoding="utf-8", errors="replace")[-3000:])
                return 1

        code, _ = http("GET", a.base + "/api/chat/state")
        rep.check(code == 401, "control API rejects requests without the session token", f"HTTP {code}")

        code, body = http("GET", b.p2p + "/api/chat/ping", headers=sign(secret, b""))
        rep.check(code == 200 and body.get("ok"), "signed ping to B's P2P port", f"HTTP {code} {body.get('peer', '')}")
        code, _ = http("GET", b.p2p + "/api/chat/ping")
        rep.check(code == 403, "unsigned ping rejected when a mesh secret is set", f"HTTP {code}")
        code, _ = http("GET", b.p2p + "/api/chat/ping", headers=sign("wrong-secret", b""))
        rep.check(code == 403, "ping signed with the wrong secret rejected", f"HTTP {code}")

        code, res = a.api("POST", "/api/chat/peers", {"name": "Node B", "url": f"127.0.0.1:{b.p2p_port}"})
        peer_b = next((p for p in (res.get("peers") or []) if str(p.get("url", "")).endswith(f":{b.p2p_port}")), None)
        rep.check(code == 200 and bool(peer_b) and peer_b.get("trusted") and peer_b.get("online"), "A adds B by host:port (manual peer add)",
                  f"{(peer_b or {}).get('url')} online={(peer_b or {}).get('online')} {(peer_b or {}).get('latency_ms')}ms")

        code, res = a.api("POST", "/api/chat/send", {"room_id": "general-lobby", "text": "hello from A (smoke)"})
        rep.check(code == 200 and res.get("ok"), "A sends a text message", f"HTTP {code}")
        got = wait_for(lambda: find_msg(b.chat(), "hello from A (smoke)", "general-lobby"))
        rep.check(bool(got), "message arrives on B in #general-lobby", f"author={(got or {}).get('author')}")
        mid = (res.get("message") or {}).get("id")

        def delivery() -> dict[str, Any] | None:
            m = next((m for m in (a.chat().get("messages_by_room") or {}).get("general-lobby", []) if m.get("id") == mid), None)
            d = (m or {}).get("delivery")
            return d if d and d.get("state") != "sending" else None
        d = wait_for(delivery, timeout=6)
        if d is None:
            rep.add("FAIL", "A records per-message delivery status", "no delivery field (older build?)")
        else:
            rep.check(d.get("sent") == 1 and d.get("total") == 1, "A records per-message delivery status", json.dumps(d))

        code, res = b.api("POST", "/api/chat/send", {"room_id": "general-lobby", "text": "reply from B before trust"})
        time.sleep(1.5)
        rep.check(find_msg(a.chat(), "reply from B before trust") is None, "B -> A stays local until B adds A (one hop, peers must add each other)")

        def discovered() -> dict[str, Any] | None:
            return next((p for p in b.chat().get("peers") or [] if p.get("discovered") and not p.get("trusted")
                         and str(p.get("url", "")).endswith(f":{a.p2p_port}")), None)
        disc = wait_for(discovered, timeout=22, step=1.0)
        if disc:
            rep.add("PASS", "UDP LAN discovery: B sees A as a discovered (untrusted) peer", disc.get("url", ""))
            code, res = b.api("POST", "/api/chat/peers", {"action": "approve", "url": disc["url"], "name": disc.get("name", "")})
            approved = next((p for p in res.get("peers") or [] if p.get("url") == disc["url"]), {})
            rep.check(code == 200 and bool(approved.get("trusted")), "B approves the discovered peer A (now trusted)", f"HTTP {code}")
        else:
            rep.add("SKIP", "UDP LAN discovery", "no broadcast seen within 22s (broadcast often does not loop back in containers; test on a real LAN)")
            code, res = b.api("POST", "/api/chat/peers", {"action": "add", "name": "Node A", "url": a.p2p})
            rep.check(code == 200, "B adds A manually", f"HTTP {code}")
        b.api("POST", "/api/chat/send", {"room_id": "general-lobby", "text": "reply from B after trust"})
        rep.check(bool(wait_for(lambda: find_msg(a.chat(), "reply from B after trust"))), "B's reply now arrives on A")

        code, res = a.api("POST", "/api/chat/peers", {"action": "test", "url": b.p2p})
        rep.check(code == 200 and res.get("test", {}).get("ok"), "connection test reports latency", json.dumps(res.get("test")))

        if have_git:
            code, res = a.api("POST", "/api/chat/push-fork", {"room_id": "fork-approvals", "repo_key": "launcher", "note": "smoke fork push"})
            ok_push = code == 200 and res.get("ok")
            rep.check(ok_push, "A pushes a fork card (repo key 'launcher')", f"HTTP {code} {res.get('error', '')}")
            if ok_push:
                got = wait_for(lambda: find_msg(b.chat(), "smoke fork push", "fork-approvals"))
                rep.check(bool(got and got.get("type") == "fork_push" and (got.get("fork") or {}).get("sha")), "fork card arrives on B with branch + SHA",
                          json.dumps((got or {}).get("fork")))
        else:
            rep.add("SKIP", "push-fork", "git not available")

        agents = (a.api("GET", "/api/state")[1].get("config") or {}).get("agents") or []
        if agents:
            agent_id = agents[0].get("id")
            code, res = a.api("POST", "/api/agents/share-peer", {"id": agent_id, "room_id": "general-lobby"})
            rep.check(code == 200 and res.get("ok"), "A shares an agent card", f"agent={agent_id}")

            def card_on_b() -> dict[str, Any] | None:
                for m in (b.chat().get("messages_by_room") or {}).get("general-lobby", []):
                    if (m.get("agent_card") or {}).get("name") == (res.get("card") or {}).get("name"):
                        return m
                return None
            got = wait_for(card_on_b)
            card = (got or {}).get("agent_card") or {}
            rep.check(bool(got) and not any(k in card for k in ("api_key", "key", "secret")), "agent card arrives on B without secrets", ", ".join(sorted(card)))
        else:
            rep.add("SKIP", "agent card share", "no agents in config")

        body = json.dumps({"id": "smoke-wrong-1", "room_id": "general-lobby", "author": "Mallory", "text": "forged"}).encode()
        code, _ = http("POST", b.p2p + "/api/chat/p2p-receive", raw=body, headers=sign("not-the-secret", body))
        rep.check(code == 403, "message signed with the wrong secret rejected", f"HTTP {code}")
        code, _ = http("POST", b.p2p + "/api/chat/p2p-receive", raw=body)
        rep.check(code == 403, "unsigned message rejected", f"HTTP {code}")
        rep.check(find_msg(b.chat(), "forged") is None, "rejected messages never reach the chat log")
        old = int(time.time()) - 3600
        code, _ = http("POST", b.p2p + "/api/chat/p2p-receive", raw=body, headers=sign(secret, body, old))
        rep.check(code == 403, "replayed/old signature (1h skew) rejected", f"HTTP {code}")

        body = json.dumps({"id": "smoke-room-1", "room_id": "made-up-room", "author": "Peer", "text": "unknown room msg"}).encode()
        code, _ = http("POST", b.p2p + "/api/chat/p2p-receive", raw=body, headers=sign(secret, body))
        chat_b = b.chat()
        rooms_b = {r["id"] for r in chat_b.get("rooms") or []}
        rep.check(code == 200 and "made-up-room" not in rooms_b and bool(find_msg(chat_b, "unknown room msg", "general-lobby")),
                  "remote message for an unknown room lands in #general-lobby (no remote room creation)")

        code, _ = http("POST", b.p2p + "/api/settings", body={})
        rep.check(code == 404, "P2P port refuses control routes", f"HTTP {code}")
        codes = []
        for i in range(30):
            bb = json.dumps({"id": f"smoke-burst-{i}", "room_id": "general-lobby", "text": f"burst {i}"}).encode()
            codes.append(http("POST", b.p2p + "/api/chat/p2p-receive", raw=bb, headers=sign(secret, bb))[0])
        rep.check(429 in codes, "burst of 30 messages is rate-limited", f"{codes.count(200)} accepted, {codes.count(429)} x 429")
        big = json.dumps({"id": "smoke-big", "text": "x" * 70000}).encode()
        time.sleep(10.5)  # let the rate-limit window pass
        code, _ = http("POST", b.p2p + "/api/chat/p2p-receive", raw=big, headers=sign(secret, big))
        rep.check(code == 413, "payload over 64 KB rejected", f"HTTP {code}")

        # Secret mismatch end to end: B switches to another passphrase, A's delivery must report the failure.
        (b.root / ".vicedeck.local.json").write_text(json.dumps({"mesh_secret": secret + "-changed"}), encoding="utf-8")
        code, res = a.api("POST", "/api/chat/send", {"room_id": "general-lobby", "text": "after secret change"})
        mid = (res.get("message") or {}).get("id")
        d = wait_for(delivery, timeout=6)
        rep.check(bool(d) and d.get("state") == "failed" and "secret" in json.dumps(d.get("failed")), "secret mismatch shows as a failed delivery on the sender",
                  json.dumps((d or {}).get("failed")))
        rep.check(find_msg(b.chat(), "after secret change") is None, "receiver with a different secret drops the message")
        code, res = a.api("POST", "/api/chat/peers", {"action": "test", "url": b.p2p})
        rep.check(not res.get("test", {}).get("ok") and "secret" in str(res.get("test", {}).get("error")), "connection test explains the mismatch",
                  str(res.get("test", {}).get("error")))
    finally:
        for n in nodes:
            shutdown(n)
        if keep:
            print(f"  kept scratch folder: {scratch}")
        else:
            shutil.rmtree(scratch, ignore_errors=True)
    fails = sum(1 for s, _, _ in rep.rows if s == "FAIL")
    print(f"\nRESULT: {'FAIL' if fails else 'PASS'} ({len(rep.rows)} steps, {fails} failed)")
    return 1 if fails else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parent.parent), help="ViceDeck folder to copy (default: this checkout)")
    ap.add_argument("--secret", default="smoke-mesh-secret", help="mesh secret written to both nodes")
    ap.add_argument("--keep", action="store_true", help="keep the scratch folders for inspection")
    ap.add_argument("--timeout", type=float, default=45.0, help="seconds to wait for each server to boot")
    args = ap.parse_args()
    repo = Path(args.repo).resolve()
    if not (repo / "app" / "server.py").is_file():
        print(f"error: {repo} does not look like a ViceDeck folder (app/server.py missing)", file=sys.stderr)
        return 2
    return run(repo, args.secret, args.keep, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
