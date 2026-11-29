"""Runs when a web page opens a vicedeck:// link (registered per user by app/hosted_bridge.py).

It only ever does one thing: start ViceDeck if it is not already running. Everything in the link after
"vicedeck://" is ignored on purpose, so a link can never pass commands, paths or settings to this PC.
Pairing with the web page still has to be approved inside the ViceDeck window.
"""

from __future__ import annotations

import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 18420


def running(port: int = PORT) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def main() -> int:
    if running():
        return 0
    bat = ROOT / "Launch-ViceDeck.bat"
    if os.name == "nt" and bat.is_file():
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        subprocess.Popen(["cmd.exe", "/c", str(bat)], cwd=str(ROOT), creationflags=flags, close_fds=True)
        return 0
    launch = ROOT / "app" / "launch.sh"
    if launch.is_file():
        subprocess.Popen(["sh", str(launch)], cwd=str(ROOT), start_new_session=True)
        return 0
    subprocess.Popen([sys.executable, str(ROOT / "app" / "server.py")], cwd=str(ROOT), start_new_session=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
