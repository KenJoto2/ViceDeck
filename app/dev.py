import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
BACKOFF_START_S = 0.5
BACKOFF_MAX_S = 10.0
HEALTHY_RESET_S = 30.0


def mtimes() -> dict[Path, float]:
    """Snapshot mtimes of every app/*.py (new and deleted files count as changes)."""
    out: dict[Path, float] = {}
    for p in APP_DIR.glob("*.py"):
        try:
            out[p] = p.stat().st_mtime
        except OSError:
            continue
    return out


def start_server(port: int) -> subprocess.Popen[bytes]:
    env = os.environ.copy()
    env["VICEDECK_DEV"] = "1"
    env["VICEDECK_SUPERVISED"] = "1"
    return subprocess.Popen(
        [sys.executable, str(APP_DIR / "server.py"), "--dev", "--port", str(port)],
        cwd=str(ROOT),
        env=env,
    )


def open_native_window(port: int) -> None:
    subprocess.Popen(
        [sys.executable, str(APP_DIR / "vicedeck_window.py"), "--dev", "--port", str(port)],
        cwd=str(ROOT),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-compile live-reloading ViceDeck dev runner")
    parser.add_argument("--port", type=int, default=18420)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()

    proc: subprocess.Popen[bytes] | None = start_server(args.port)
    print(f"[dev] ViceDeck server started (PID {proc.pid if proc else 0}) on http://127.0.0.1:{args.port}/", flush=True)
    if not args.no_open:
        time.sleep(0.8)
        open_native_window(args.port)

    last = mtimes()
    started_at = time.monotonic()
    backoff = BACKOFF_START_S
    next_restart_at = 0.0
    try:
        while True:
            time.sleep(0.5)
            cur = mtimes()
            changed = sorted({p.name for p in set(cur) | set(last) if cur.get(p) != last.get(p)})
            if changed:
                last = cur
                print(f"[dev] Detected change in {', '.join(changed)}; restarting server.py...", flush=True)
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                proc = start_server(args.port)
                started_at = time.monotonic()
                backoff = BACKOFF_START_S
                next_restart_at = 0.0
                continue

            if proc is not None and proc.poll() is None:
                if time.monotonic() - started_at >= HEALTHY_RESET_S:
                    backoff = BACKOFF_START_S
                continue

            now = time.monotonic()
            if proc is not None:
                rc = proc.returncode
                uptime = now - started_at
                if uptime >= HEALTHY_RESET_S:
                    backoff = BACKOFF_START_S
                print(f"[dev] server.py exited with code {rc} after {uptime:.1f}s; restarting in {backoff:.1f}s...", flush=True)
                proc = None
                next_restart_at = now + backoff
                backoff = min(backoff * 2, BACKOFF_MAX_S)
            if now >= next_restart_at:
                proc = start_server(args.port)
                started_at = time.monotonic()
                print(f"[dev] server.py restarted (PID {proc.pid}).", flush=True)
    except KeyboardInterrupt:
        if proc is not None and proc.poll() is None:
            proc.terminate()


if __name__ == "__main__":
    main()
