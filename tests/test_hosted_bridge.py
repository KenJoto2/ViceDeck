"""Web link pairing (app/hosted_bridge.py + the Handler gate in server.py)."""
from __future__ import annotations

import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import pytest

import hosted_bridge as hb

SITE = "https://kenjoto2.github.io"
NONCE = "n" * 32


def test_origin_rules() -> None:
    assert hb.normalize_origin("HTTPS://KenJoto2.github.io/") == SITE
    assert hb.normalize_origin("http://kenjoto2.github.io") == ""
    assert hb.normalize_origin("null") == ""
    assert hb.pages_origin_for_slug("https://github.com/SomeOne/ViceDeck.git") == "https://someone.github.io"
    store = hb.PairingStore(__import__("pathlib").Path("/nonexistent/x.json"), lambda: {"launcher_upstream": "fork/ViceDeck", "hosted_origins": ["https://me.example", "javascript:x"]})
    assert store.allowed_origins() == {SITE, "https://fork.github.io", "https://me.example"}
    off = hb.PairingStore(__import__("pathlib").Path("/nonexistent/x.json"), lambda: {"hosted_bridge_enabled": False})
    assert not off.is_allowed(SITE)


def test_pairing_flow(tmp_path) -> None:
    now = [1000.0]
    store = hb.PairingStore(tmp_path / "p.json", clock=lambda: now[0])
    assert not store.request("https://evil.example", NONCE)["ok"]
    assert not store.request(SITE, "short")["ok"]
    req = store.request(SITE, NONCE)
    assert req["ok"] and len(req["code"]) == 4
    assert store.request(SITE, NONCE)["id"] == req["id"]  # same nonce -> same request
    assert store.claim(SITE, NONCE)["state"] == "waiting"
    assert store.claim("https://evil.example", NONCE)["state"] == "expired"
    assert store.decide(req["id"], True)["state"] == "granted"
    got = store.claim(SITE, NONCE)
    assert got["state"] == "granted" and got["token"]
    assert store.claim(SITE, NONCE)["state"] == "expired"  # handed out once
    tok = got["token"]
    assert store.verify(SITE, tok)
    assert not store.verify("https://fork.github.io", tok)
    assert tok not in (tmp_path / "p.json").read_text()  # only the hash is stored
    assert hb.PairingStore(tmp_path / "p.json", clock=lambda: now[0]).verify(SITE, tok)  # survives restart
    now[0] += hb.TOKEN_IDLE_TTL_S + 10
    assert not store.verify(SITE, tok)


def test_deny_expire_revoke(tmp_path) -> None:
    now = [0.0]
    store = hb.PairingStore(tmp_path / "p.json", clock=lambda: now[0])
    r = store.request(SITE, NONCE)
    store.decide(r["id"], False)
    assert store.claim(SITE, NONCE)["state"] == "denied"
    r = store.request(SITE, "m" * 32)
    now[0] += hb.REQUEST_TTL_S + 1
    assert not store.decide(r["id"], True)["ok"]
    r = store.request(SITE, "k" * 32)
    store.decide(r["id"], True)
    tok = store.claim(SITE, "k" * 32)["token"]
    assert store.revoke() == 1 and not store.verify(SITE, tok)
    for i in range(hb.MAX_PENDING):
        assert store.request(SITE, f"{i}" * 30)["ok"]
    assert not store.request(SITE, "z" * 30)["ok"]


@pytest.fixture()
def live(tmp_path, monkeypatch):
    import server

    monkeypatch.setattr(server, "PAIRING", hb.PairingStore(tmp_path / "pairs.json", lambda: {}))
    monkeypatch.setattr(server.TRAY, "_open_launcher_ui", lambda: None)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]

    def call(method, path, origin=None, headers=None, body=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        h = {"Host": host or f"127.0.0.1:{port}"}
        if origin:
            h["Origin"] = origin
        if body is not None:
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        c.request(method, path, body=None if body is None else json.dumps(body), headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            data = {}
        return r.status, dict(r.getheaders()), data

    yield server, call
    httpd.shutdown()


def test_server_gate(live) -> None:
    server, call = live
    # Foreign sites and DNS rebinding stay blocked.
    assert call("GET", "/api/hello", origin="https://evil.example")[0] == 403
    assert call("OPTIONS", "/api/state", origin="https://evil.example")[0] == 403
    assert call("GET", "/api/hello", origin=SITE, host="evil.example:18420")[0] == 403
    # Preflight from the web link, incl. Chrome Private Network Access.
    st, hd, _ = call("OPTIONS", "/api/state", origin=SITE, headers={"Access-Control-Request-Private-Network": "true"})
    assert st == 204 and hd["Access-Control-Allow-Origin"] == SITE and hd["Access-Control-Allow-Private-Network"] == "true"
    # Before pairing: hello works, everything else is refused.
    st, hd, d = call("GET", "/api/hello", origin=SITE)
    assert st == 200 and d["vicedeck"] and d["pairing"] and not d["paired"] and hd["Access-Control-Allow-Origin"] == SITE
    assert call("GET", "/api/state", origin=SITE)[0] == 401
    assert call("POST", "/api/settings", origin=SITE, body={})[0] == 401
    # The page cannot approve itself or list pairings.
    st, _, req = call("POST", "/api/pair/request", origin=SITE, body={"nonce": NONCE})
    assert st == 200 and req["code"]
    assert call("POST", "/api/pair/decide", origin=SITE, body={"id": req["id"], "allow": True})[0] == 403
    assert call("GET", "/api/pair/pending", origin=SITE)[0] == 403
    # Local window without its session cookie can't either.
    assert call("GET", "/api/pair/pending")[0] == 401
    tok_local = server.get_session_token()
    local = {"X-ViceDeck-Token": tok_local}
    st, _, pend = call("GET", "/api/pair/pending", headers=local)
    assert pend["pending"][0]["code"] == req["code"]
    assert call("POST", "/api/pair/decide", headers=local, body={"id": req["id"], "allow": True})[2]["state"] == "granted"
    tok = call("GET", f"/api/pair/claim?nonce={NONCE}", origin=SITE)[2]["token"]
    # Paired: the page can use the API, but a session cookie from the page is not enough on its own.
    pair = {"X-ViceDeck-Pair": tok}
    assert call("GET", "/api/hello", origin=SITE, headers=pair)[2]["paired"] is True
    assert call("GET", "/api/health", origin=SITE, headers=pair)[0] == 200
    assert call("GET", "/api/approvals", origin=SITE, headers=pair)[0] == 200
    assert call("GET", "/api/approvals", origin=SITE, headers=local)[0] == 401
    assert call("POST", "/api/pair/revoke", origin=SITE, headers=pair, body={})[0] == 403
    # Disconnect drops only this token.
    assert call("POST", "/api/pair/forget", origin=SITE, headers=pair, body={})[2]["ok"] is True
    assert call("GET", "/api/approvals", origin=SITE, headers=pair)[0] == 401
