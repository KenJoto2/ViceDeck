"""Unit tests for app/p2p_mesh.py (pure P2P helpers)."""
from __future__ import annotations

import p2p_mesh


def test_describe_peer_error_http_codes() -> None:
    assert "mesh secret mismatch" in p2p_mesh.describe_peer_error(403, "Invalid mesh signature")
    assert "Invalid mesh signature" in p2p_mesh.describe_peer_error(403, "Invalid mesh signature")
    assert "18430" in p2p_mesh.describe_peer_error(404)
    assert "rate-limited" in p2p_mesh.describe_peer_error(429)
    assert "64 KB" in p2p_mesh.describe_peer_error(413)
    assert p2p_mesh.describe_peer_error(500) == "peer answered HTTP 500"


def test_describe_peer_error_network() -> None:
    assert p2p_mesh.describe_peer_error(None, "", "[Errno 111] Connection refused").startswith("connection refused")
    assert p2p_mesh.describe_peer_error(None, "", "timed out").startswith("timed out")
    assert p2p_mesh.describe_peer_error(None, "", "") == "unreachable"


def test_delivery_lifecycle() -> None:
    assert p2p_mesh.new_delivery(0) == {"state": "local", "total": 0, "sent": 0, "failed": []}
    assert p2p_mesh.new_delivery(2)["state"] == "sending"
    ok = {"url": "http://a:18430", "name": "A", "ok": True}
    bad = {"url": "http://b:18430", "name": "B", "ok": False, "error": "timed out"}
    assert p2p_mesh.finish_delivery(2, [ok, ok])["state"] == "sent"
    part = p2p_mesh.finish_delivery(2, [ok, bad])
    assert part["state"] == "partial" and part["sent"] == 1
    assert part["failed"] == [{"name": "B", "url": "http://b:18430", "error": "timed out"}]
    assert p2p_mesh.finish_delivery(1, [bad])["state"] == "failed"
    assert p2p_mesh.finish_delivery(0, [])["state"] == "local"


def test_delivery_label() -> None:
    assert p2p_mesh.delivery_label(None) == ""
    assert "local only" in p2p_mesh.delivery_label(p2p_mesh.new_delivery(0))
    assert p2p_mesh.delivery_label({"state": "sent", "total": 1, "sent": 1}) == "sent to 1/1 peer"
    assert p2p_mesh.delivery_label({"state": "partial", "total": 3, "sent": 2}) == "sent to 2/3 peers (1 failed)"
    assert p2p_mesh.delivery_label({"state": "failed", "total": 2, "sent": 0}) == "failed for all 2 peers"


def test_strip_local_fields() -> None:
    msg = {"id": "x", "text": "hi", "delivery": {"state": "sent"}}
    assert p2p_mesh.strip_local_fields(msg) == {"id": "x", "text": "hi"}
    assert "delivery" in msg  # original untouched


def test_shareable_addresses_ranking() -> None:
    out = p2p_mesh.shareable_addresses(["127.0.0.1", "100.101.1.2", "192.168.1.20", "192.168.1.20", "bogus", "8.8.4.4"], 18430)
    ips = [d["ip"] for d in out]
    assert ips == ["192.168.1.20", "100.101.1.2", "8.8.4.4", "127.0.0.1"]
    assert out[0]["url"] == "http://192.168.1.20:18430"
    assert out[-1]["kind"] == "same PC only"
    assert p2p_mesh.shareable_addresses(["::1"], 1)[0]["url"] == "http://[::1]:1"
