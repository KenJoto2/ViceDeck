"""Quick launch test through ViceDeck's own API: start -> menus -> in game -> walk -> measure fps -> stop.

Usage (ViceDeck running, e.g. ``python app/server.py --port 18977``):

    python tools/autotest.py --port 18977 --runtime local_lm_minivi_local --profile-ready
    python tools/autotest.py --port 18977 --runtime a --runtime b --mode native --measure 60

For each runtime it sets it active, presses Play, watches the session (the launch watcher's verdict,
the runtime's own fps lines and the game window title) and:
  * presses Enter at the start screen, only with --profile-ready and only in the first --menu-keys-s
    seconds. Use a game data folder that has already been through first-run setup: this tool never
    accepts terms or signs in, and blind Enter presses on a fresh profile could tick a terms box.
  * once the world is drawn (>= 300 draws/frame), holds W/A/S/D to check control, then samples fps
    for --measure seconds from the runtime's log and VRAM from nvidia-smi.
  * stops the session and writes workspace/runs/autotest-<time>.json.

Standard library only; keystrokes and window titles are Windows-only.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FPS_RE = re.compile(r"T(\d\d:\d\d:\d\d)\.\d+Z\s+INFO\s+\S*host\S*:\s+([\d.]+) fps, ([\d.]+) ms/frame.*?(\d+) draws/frame")
TITLE_RE = re.compile(r"([\d.]+) fps ([\d.]+) ms/frame (\d+) draws/frame")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
IN_GAME_DRAWS = 300
VK = {"Enter": 0x0D, "W": 0x57, "A": 0x41, "S": 0x53, "D": 0x44}


# ---- pure helpers (tested) ---------------------------------------------------------------
def fps_stats(samples: list[float]) -> dict[str, Any]:
    """Average, 1% low (mean of the slowest 1% of samples, at least one) and frame time."""
    s = sorted(x for x in samples if x > 0)
    if not s:
        return {"samples": 0, "avg_fps": None, "low1_fps": None, "frame_ms": None}
    k = max(1, len(s) // 100)
    avg = sum(s) / len(s)
    return {"samples": len(s), "avg_fps": round(avg, 2), "low1_fps": round(sum(s[:k]) / k, 2),
            "frame_ms": round(1000.0 / avg, 1)}


def world_samples(log_text: str) -> list[tuple[str, float, int]]:
    """(time, fps, draws) of frame lines that show the 3D world."""
    out = []
    for t, fps, _ms, draws in FPS_RE.findall(ANSI_RE.sub("", log_text)):
        if int(draws) >= IN_GAME_DRAWS:
            out.append((t, float(fps), int(draws)))
    return out


def parse_title(title: str) -> tuple[float, int] | None:
    m = TITLE_RE.search(title or "")
    return (float(m.group(1)), int(m.group(3))) if m else None


# ---- ViceDeck API -------------------------------------------------------------------------
class Api:
    def __init__(self, port: int) -> None:
        self.base = f"http://127.0.0.1:{port}"
        self.token = (ROOT / ".vicedeck.session").read_text(encoding="utf-8").strip()

    def call(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 300) -> dict[str, Any]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"X-ViceDeck-Token": self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return {"ok": False, "error": f"HTTP {e.code}: {e.read()[:300]!r}"}


# ---- Windows window + keys --------------------------------------------------------------
def _user32():
    return ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None


def window_of(pid: int) -> int:
    u = _user32()
    if not u:
        return 0
    found = ctypes.c_void_p(0)
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _l):
        owner = ctypes.c_ulong(0)
        u.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(ctypes.c_void_p(hwnd)) and u.GetWindowTextLengthW(ctypes.c_void_p(hwnd)) > 0:
            found.value = hwnd
            return False
        return True

    u.EnumWindows(proto(cb), 0)
    return int(found.value or 0)


def title_of(hwnd: int) -> str:
    u = _user32()
    if not u or not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(512)
    u.GetWindowTextW(ctypes.c_void_p(hwnd), buf, 512)
    return buf.value


def press(hwnd: int, key: str, hold_s: float = 0.15) -> None:
    """Focus the game window and press one key (the runtimes read the keyboard only while focused)."""
    u = _user32()
    if not u or not hwnd:
        return
    u.ShowWindow(ctypes.c_void_p(hwnd), 5)
    u.SetForegroundWindow(ctypes.c_void_p(hwnd))
    time.sleep(0.2)
    vk = VK[key]
    sc = u.MapVirtualKeyW(vk, 0)
    u.keybd_event(vk, sc, 0, 0)
    time.sleep(hold_s)
    u.keybd_event(vk, sc, 2, 0)


def vram_used_mb() -> int | None:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5, creationflags=0x08000000 if os.name == "nt" else 0)
        return int(out.stdout.strip().splitlines()[0])
    except Exception:
        return None


# ---- one runtime --------------------------------------------------------------------------
def newest(pattern: str, after: float) -> Path | None:
    hits = [p for p in ROOT.glob(pattern) if p.stat().st_mtime >= after - 2]
    return max(hits, key=lambda p: p.stat().st_mtime) if hits else None


def test_runtime(api: Api, rid: str, args: argparse.Namespace) -> dict[str, Any]:
    rec: dict[str, Any] = {"runtime_id": rid, "mode": args.mode or "as set", "reached_in_game": False, "control_checked": False}
    api.call("POST", "/api/settings", {"active_runtime": rid, "display_mode": args.display})
    if args.mode:
        rec["mode_set"] = api.call("POST", "/api/runtime/launch/set", {"runtime_id": rid, "mode": args.mode}).get("mode")
    pv = api.call("POST", "/api/launch/preview", {})
    rec["cmd"] = pv.get("cmd_str")
    t0 = time.time()
    play = api.call("POST", "/api/play", {})
    if not play.get("ok"):
        rec["error"] = play.get("error")
        return rec
    pid = int(play["pid"])
    rec["pid"] = pid
    hwnd, world_at, last_key, vram_peak = 0, None, 0.0, 0
    deadline = t0 + args.timeout
    while time.time() < deadline:
        time.sleep(2)
        if api.call("GET", "/api/health").get("status") != "RUNNING":
            rec["exited_early_s"] = round(time.time() - t0, 1)
            break
        hwnd = hwnd or window_of(pid)
        t = parse_title(title_of(hwnd))
        v = vram_used_mb()
        vram_peak = max(vram_peak, v or 0)
        if t and t[1] >= IN_GAME_DRAWS:
            world_at = world_at or time.time()
            if time.time() - world_at > 10:  # stays in the world, not one heavy loading frame
                break
        else:
            world_at = None
            if args.profile_ready and time.time() - t0 < args.menu_keys_s and time.time() - last_key > 8 and t and t[1] < 60:
                press(hwnd, "Enter")
                last_key = time.time()
    if world_at:
        rec["reached_in_game"] = True
        rec["load_s"] = round(world_at - t0, 1)
        draws_before = (parse_title(title_of(hwnd)) or (0, 0))[1]
        for key in ("W", "A", "S", "D"):
            press(hwnd, key, hold_s=2.5)
        rec["control_checked"] = True
        rec["draws_before_after_walk"] = [draws_before, (parse_title(title_of(hwnd)) or (0, 0))[1]]
        m_end = time.time() + args.measure
        while time.time() < m_end and api.call("GET", "/api/health").get("status") == "RUNNING":
            vram_peak = max(vram_peak, vram_used_mb() or 0)
            time.sleep(3)
    api.call("POST", "/api/stop", {})
    time.sleep(4)
    log = newest("logs/session_*.log", t0)
    watch = newest("workspace/runs/launch_*/watch.json", t0)
    text = log.read_text(encoding="utf-8", errors="replace") if log else ""
    world = world_samples(text)
    rec.update(fps_stats([f for _t, f, _d in world[-max(1, args.measure // 5):]] if world else []))
    rec["vram_peak_mb"] = vram_peak or None
    rec["session_log"] = str(log) if log else ""
    if watch:
        w = json.loads(watch.read_text(encoding="utf-8"))
        rec["watch"] = str(watch)
        rec["verdict"] = w.get("verdict")
        rec["peak_private_mb"] = max((e.get("private_mb") or 0) for e in w.get("timeline") or [{}]) or None
    crash = [ln for ln in text.splitlines()[-40:] if re.search(r"device removed|panicked|access violation|exited with code", ln, re.I)]
    rec["crash_lines"] = [ANSI_RE.sub("", c)[:240] for c in crash[:5]]
    rec["wall_s"] = round(time.time() - t0, 1)
    return rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=18420)
    ap.add_argument("--runtime", action="append", required=True, help="runtime id (repeat for several)")
    ap.add_argument("--mode", choices=["native", "custom"], default=None)
    ap.add_argument("--display", default="windowed")
    ap.add_argument("--timeout", type=int, default=420, help="seconds to reach the world")
    ap.add_argument("--measure", type=int, default=60, help="seconds of fps sampling once in game")
    ap.add_argument("--menu-keys-s", type=int, default=90)
    ap.add_argument("--profile-ready", action="store_true", help="the game data folder already finished first-run setup")
    args = ap.parse_args(argv)
    api = Api(args.port)
    results = []
    for rid in args.runtime:
        print(f"[autotest] {rid} ...", flush=True)
        r = test_runtime(api, rid, args)
        print(f"[autotest] {rid}: in game={r['reached_in_game']} avg={r.get('avg_fps')} 1%low={r.get('low1_fps')} "
              f"load={r.get('load_s')} s vram={r.get('vram_peak_mb')} MB", flush=True)
        results.append(r)
    out = ROOT / "workspace" / "runs" / f"autotest-{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"results": results}, indent=1), encoding="utf-8")
    print(f"[autotest] wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
