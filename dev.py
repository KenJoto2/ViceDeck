import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WATCH_FILES = [ROOT / "server.py"]


def mtimes() -> dict[Path, float]:
    return {p: (p.stat().st_mtime if p.exists() else 0.0) for p in WATCH_FILES}


def start_server(port: int) -> subprocess.Popen[bytes]:
    env = os.environ.copy()
    env["VICEDECK_DEV"] = "1"
    return subprocess.Popen(
        [sys.executable, str(ROOT / "server.py"), "--dev", "--port", str(port)],
        cwd=str(ROOT),
        env=env,
    )


def open_browser_app(port: int) -> None:
    url = f"http://127.0.0.1:{port}/"
    for edge in (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if edge.exists():
            subprocess.Popen(
                [
                    str(edge),
                    f"--app={url}",
                    "--window-size=1280,820",
                    f"--user-data-dir={ROOT / '.edge-profile'}",
                    "--no-first-run",
                ]
            )
            return
    import webbrowser
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-compile live-reloading ViceDeck dev runner")
    parser.add_argument("--port", type=int, default=18420)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()

    proc = start_server(args.port)
    print(f"[dev] ViceDeck server started (PID {proc.pid}) on http://127.0.0.1:{args.port}/", flush=True)
    if not args.no_open:
        time.sleep(0.8)
        open_browser_app(args.port)

    last = mtimes()
    try:
        while True:
            time.sleep(0.5)
            cur = mtimes()
            changed = [p.name for p in WATCH_FILES if cur[p] != last[p]]
            if changed or proc.poll() is not None:
                if changed:
                    print(f"[dev] Detected change in {', '.join(changed)}; restarting server.py...", flush=True)
                else:
                    print(f"[dev] server.py exited ({proc.poll()}); restarting...", flush=True)
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                last = cur
                proc = start_server(args.port)
    except KeyboardInterrupt:
        if proc.poll() is None:
            proc.terminate()


if __name__ == "__main__":
    main()
