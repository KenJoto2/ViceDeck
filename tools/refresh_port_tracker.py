"""Refresh the Port Tracker's bundled PortWatch snapshot (ui/data/portwatch_snapshot.json, also used by the web preview).

ViceDeck ships this snapshot so the Port Tracker tab shows real community data on first open, even offline.
The app still downloads the live feed in the background (cached 6 h in workspace/cache/portwatch_tracker.json)
and uses whichever copy is newer.

Usage:
    python tools/refresh_port_tracker.py                 # download https://portwatch-vi.xyz/data/tracker.json
    python tools/refresh_port_tracker.py --from FILE     # use a tracker.json you saved (e.g. from a browser)
    python tools/refresh_port_tracker.py --check         # print what the snapshot holds, change nothing

Only the fields the tracker shows are kept (port_tracker.normalize_portwatch: sanitised text, no avatars or links).
Commit the updated ui/data/portwatch_snapshot.json afterwards.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import port_tracker  # noqa: E402

SNAPSHOT = ROOT / "ui" / "data" / "portwatch_snapshot.json"
URL = "https://portwatch-vi.xyz/data/tracker.json"


def build(raw: dict, source: str) -> dict:
    data = port_tracker.normalize_portwatch(raw)
    data["source"] = source
    data["saved_at"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    return data


def describe(data: dict) -> str:
    eff = data.get("efforts") or []
    live = [e for e in eff if not e.get("removed")]
    ver = sorted((e for e in live if e.get("verified") and e.get("fps")), key=lambda e: -e["fps"])
    top = ", ".join(f"{e['name']} {e['fps']:g} fps" for e in ver[:4]) or "none"
    return (f"PortWatch data from {data.get('updated') or '?'} (saved {data.get('saved_at') or '?'}): "
            f"{len(eff)} efforts, {len(eff) - len(live)} removed, verified with fps: {top}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="src", help="read a saved tracker.json instead of downloading")
    ap.add_argument("--url", default=URL)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        print(describe(json.loads(SNAPSHOT.read_text(encoding="utf-8"))))
        return 0
    if a.src:
        raw = json.loads(Path(a.src).read_text(encoding="utf-8"))
        source = "saved tracker.json"
    else:
        req = urllib.request.Request(a.url, headers={"User-Agent": "ViceDeck/2.1"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = json.loads(resp.read(8 * 1024 * 1024).decode("utf-8"))
        source = a.url
    if not isinstance(raw, dict) or not raw.get("efforts"):
        print("That file has no 'efforts' list; the snapshot was not changed.", file=sys.stderr)
        return 1
    data = build(raw, source)
    SNAPSHOT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(describe(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
