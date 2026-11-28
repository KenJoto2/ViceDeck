"""Pure helpers for the ViceDeck P2P chat mesh (stdlib only, no server state).

Kept separate from server.py so they can be unit-tested without booting the
launcher. server.py uses them for per-message delivery status, the peer
connection test and the node-address hints shown in the Messages tab.
"""
from __future__ import annotations

import ipaddress
from typing import Any

# Human-readable reasons for the HTTP codes a peer's P2P listener can return.
_HTTP_REASONS = {
    403: "rejected: mesh secret mismatch (both sides need the same Mesh Passphrase)",
    404: "not a ViceDeck P2P port (use the peer's P2P port, default 18430, not the 18420 control port)",
    413: "rejected: message too large (64 KB cap)",
    429: "rate-limited by the peer (more than 20 messages in 10 s)",
}


def describe_peer_error(code: int | None = None, server_error: str = "", exc: str = "") -> str:
    """Turn a failed peer request into one short sentence for the UI."""
    if code:
        base = _HTTP_REASONS.get(int(code), f"peer answered HTTP {int(code)}")
        detail = str(server_error or "").strip()
        if detail and int(code) == 403:
            return f"{base} [{detail[:80]}]"
        return base
    low = str(exc or "").lower()
    if "refused" in low:
        return "connection refused: ViceDeck is not running there, or the P2P port is different"
    if "timed out" in low or "timeout" in low:
        return "timed out: check the address, VPN, and that the peer's firewall allows the P2P port"
    if "name or service not known" in low or "getaddrinfo" in low or "nodename" in low:
        return "unknown host name"
    if "unreachable" in low:
        return "network unreachable"
    return (str(exc).strip()[:120] or "unreachable") if exc else "unreachable"


def new_delivery(total: int) -> dict[str, Any]:
    """Initial delivery record for a message relayed to ``total`` trusted peers."""
    total = max(0, int(total))
    return {"state": "sending" if total else "local", "total": total, "sent": 0, "failed": []}


def finish_delivery(total: int, results: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize per-peer send results ({"url", "name", "ok", "error"}) into a delivery record.

    state: "local" (no trusted peers), "sent" (all delivered), "partial", or "failed".
    """
    total = max(0, int(total))
    sent = sum(1 for r in results if r.get("ok"))
    failed = [
        {"name": str(r.get("name") or r.get("url") or "peer")[:40], "url": str(r.get("url") or "")[:200], "error": str(r.get("error") or "")[:160]}
        for r in results if not r.get("ok")
    ][:16]
    if total == 0:
        state = "local"
    elif sent == total:
        state = "sent"
    elif sent == 0:
        state = "failed"
    else:
        state = "partial"
    return {"state": state, "total": total, "sent": sent, "failed": failed}


def delivery_label(delivery: dict[str, Any] | None) -> str:
    """Short text such as 'sent to 2/3 peers'. Mirrors the Messages tab badge."""
    if not isinstance(delivery, dict):
        return ""
    state = delivery.get("state")
    total = int(delivery.get("total") or 0)
    sent = int(delivery.get("sent") or 0)
    if state == "local" or total == 0:
        return "local only (no trusted peers yet)"
    if state == "sending":
        return f"sending to {total} peer{'s' if total != 1 else ''}..."
    if state == "sent":
        return f"sent to {sent}/{total} peer{'s' if total != 1 else ''}"
    if state == "failed":
        return f"failed for all {total} peer{'s' if total != 1 else ''}"
    return f"sent to {sent}/{total} peers ({total - sent} failed)"


def strip_local_fields(msg: dict[str, Any]) -> dict[str, Any]:
    """Copy of a chat message without fields that only make sense on this machine."""
    return {k: v for k, v in msg.items() if k not in ("delivery",)}


def shareable_addresses(candidates: list[str], port: int) -> list[dict[str, str]]:
    """Rank candidate local IPs into node URLs a friend could add.

    Private LAN and VPN ranges (Tailscale 100.64/10, ZeroTier usually 10.x / 172.x)
    come first; loopback last with a note that it only works on the same PC.
    """
    seen: set[str] = set()
    out: list[tuple[int, dict[str, str]]] = []
    for raw in candidates:
        ip_s = str(raw or "").strip()
        if not ip_s or ip_s in seen:
            continue
        try:
            ip = ipaddress.ip_address(ip_s)
        except ValueError:
            continue
        seen.add(ip_s)
        host = f"[{ip_s}]" if ip.version == 6 else ip_s
        url = f"http://{host}:{int(port)}"
        if ip.is_loopback:
            rank, kind = 9, "same PC only"
        elif ip.version == 4 and ip in ipaddress.ip_network("100.64.0.0/10"):
            rank, kind = 1, "VPN (Tailscale/CGNAT)"
        elif ip.is_private:
            rank, kind = 0 if ip.version == 4 else 5, "LAN / VPN"
        elif ip.is_link_local:
            rank, kind = 8, "link-local"
        else:
            rank, kind = 4, "public (needs port forwarding)"
        out.append((rank, {"ip": ip_s, "url": url, "kind": kind}))
    out.sort(key=lambda t: t[0])
    return [d for _, d in out]
