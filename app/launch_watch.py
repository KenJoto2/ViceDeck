"""Launch watcher: tells a frozen or black game apart from one that is busy, in menus or in game.

Fed with every line the runtime prints (``feed``), it samples the process's CPU and memory every few
seconds, grabs a window screenshot about every 15 s and keeps a timeline in
``workspace/runs/<launch-id>/watch.json``. ``verdict`` turns what it saw into one short line for the
Dev log ("compiling shaders 40%", "frozen: no output 60 s, CPU 0%", "in game").

Standard library only. Process sampling and screenshots are Windows-only and degrade to nothing
elsewhere. Nothing here imports server.py.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
FPS_RE = re.compile(r"(?P<fps>[\d.]+)\s+fps,\s+(?P<ms>[\d.]+)\s+ms/frame.*?(?P<draws>[\d.]+)\s+draws/frame", re.I)
PCT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
COUNT_RE = re.compile(r"(\d+)\s*(?:/|of)\s*(\d+)")

# Freeze / failure signatures, checked in this order. Each: (kind, regex).
SIGNATURES: list[tuple[str, re.Pattern[str]]] = [
    ("device_removed", re.compile(r"device[ _-]?removed|DXGI_ERROR_DEVICE_(REMOVED|HUNG|RESET)|\bTDR\b.*\b(fired|occurred|happened)|GPU (hang|timed out)", re.I)),
    ("out_of_memory", re.compile(r"out of (video )?memory|E_OUTOFMEMORY|VRAM (exhausted|full)|allocation (of \d+ bytes )?failed|\bOOM\b", re.I)),
    ("access_violation", re.compile(r"access violation|0xc0000005|EXCEPTION_ACCESS_VIOLATION|segmentation fault", re.I)),
    ("panic", re.compile(r"\bpanicked at\b|thread '.*' panicked|\bFATAL\b", re.I)),
    ("missing_file", re.compile(r"(file|path) not found|cannot find the (file|path)|No such file|missing file|os error 2\b", re.I)),
    ("shader_compile", re.compile(r"(compil|translat|warm)\w*\s.*\b(shader|pipeline|pso)s?\b|\b(shader|pipeline|pso)s?\b.*\b(compil|translat|warm)\w*", re.I)),
]
FAILURES = {"device_removed", "out_of_memory", "access_violation", "panic", "missing_file"}
# Log levels that never report a failure (a runtime's INFO line may name "TDR" or memory settings).
QUIET_LEVEL_RE = re.compile(r"^\S*\s+(INFO|DEBUG|TRACE)\s")

# A frame line with at least this many draws is the 3D world, not an interface plane (menus run at ~20-50).
IN_GAME_DRAWS = 300


def classify(line: str) -> str:
    """Kind of a runtime log line: a signature name, "fps", or ""."""
    clean = ANSI_RE.sub("", line)
    if FPS_RE.search(clean):
        return "fps"
    quiet = bool(QUIET_LEVEL_RE.search(clean))
    for kind, rx in SIGNATURES:
        if quiet and kind in FAILURES:
            continue
        if rx.search(clean):
            return kind
    return ""


def compile_progress(line: str) -> float | None:
    """Percent done of a shader/pipeline compile line, if it says so."""
    clean = ANSI_RE.sub("", line)
    m = PCT_RE.search(clean)
    if m:
        return max(0.0, min(100.0, float(m.group(1))))
    m = COUNT_RE.search(clean)
    if m and int(m.group(2)) > 0:
        return round(100.0 * int(m.group(1)) / int(m.group(2)), 1)
    return None


def verdict(state: dict[str, Any], now: float | None = None, freeze_s: float = 60.0) -> str:
    """One short line from a watch state (see LaunchWatch.state)."""
    now = time.time() if now is None else now
    if not state.get("alive", True):
        rc = state.get("exit_code")
        return f"exited (code {rc})" if rc is not None else "exited"
    fail = state.get("failure")
    if fail:
        return f"failed: {fail.replace('_', ' ')}"
    quiet = now - float(state.get("last_line_at") or state.get("started_at") or now)
    cpu = state.get("cpu_pct")
    if quiet >= freeze_s:
        cpu_txt = f", CPU {cpu:.0f}%" if isinstance(cpu, (int, float)) else ""
        return f"frozen: no output {int(quiet)} s{cpu_txt}"
    if state.get("repeat_count", 0) >= 50 and state.get("last_kind") not in ("fps",):
        return f"stuck: the same line {state['repeat_count']} times"
    if state.get("compiling") and now - float(state.get("compile_at") or 0) < 20:
        pct = state.get("compile_pct")
        return f"compiling shaders {pct:.0f}%" if isinstance(pct, (int, float)) else "compiling shaders"
    draws = state.get("draws")
    fps = state.get("fps")
    if isinstance(draws, (int, float)) and draws >= IN_GAME_DRAWS:
        return f"in game ({fps:.0f} fps)" if isinstance(fps, (int, float)) else "in game"
    if isinstance(draws, (int, float)) and fps is not None:
        if state.get("black_risk"):
            return "black screen likely: Series S interface plane is not composed (VICTORY_COMPOSE is off)"
        return f"menus / intro ({fps:.0f} fps, {int(draws)} draws): press Enter in the game window to continue"
    return "starting"


# --------------------------------------------------------------------------------------------
# Windows process sampling (ctypes, no psutil).
# --------------------------------------------------------------------------------------------
def _sample_process(pid: int) -> dict[str, Any] | None:
    if os.name != "nt" or not pid:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            ft = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(h, *[ctypes.byref(f) for f in ft]):
                return None
            cpu_100ns = sum((f.dwHighDateTime << 32 | f.dwLowDateTime) for f in ft[2:])

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                    (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                                   "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                                   "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]

            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            ok = k32.K32GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
            return {"cpu_s": cpu_100ns / 1e7, "ws_mb": round(pmc.WorkingSetSize / 2**20, 1) if ok else None,
                    "private_mb": round(pmc.PagefileUsage / 2**20, 1) if ok else None}
        finally:
            k32.CloseHandle(h)
    except Exception:
        return None


_SHOT_PS = r"""
param([int]$ProcId, [string]$Out)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class VdW { [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
[DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint f);
public struct RECT { public int L,T,R,B; } }
"@
$p = Get-Process -Id $ProcId -ErrorAction SilentlyContinue
if (-not $p -or $p.MainWindowHandle -eq 0) { "nowindow"; exit }
$r = New-Object VdW+RECT; [VdW]::GetWindowRect($p.MainWindowHandle, [ref]$r) | Out-Null
$w = $r.R - $r.L; $h = $r.B - $r.T
if ($w -le 0 -or $h -le 0) { "nowindow"; exit }
$bmp = New-Object System.Drawing.Bitmap $w, $h
$g = [System.Drawing.Graphics]::FromImage($bmp); $hdc = $g.GetHdc()
[VdW]::PrintWindow($p.MainWindowHandle, $hdc, 2) | Out-Null; $g.ReleaseHdc($hdc)
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
"$($r.L),$($r.T),$w,$h"
"""


def _screenshot(pid: int, out: Path, script: Path) -> dict[str, Any] | None:
    """PNG of the process's main window via PrintWindow; returns its rect, or None."""
    if os.name != "nt":
        return None
    try:
        if not script.is_file():
            script.write_text(_SHOT_PS, encoding="utf-8")
        res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
                              "-ProcId", str(int(pid)), "-Out", str(out)],
                             capture_output=True, text=True, timeout=20, creationflags=0x08000000)
        txt = (res.stdout or "").strip().splitlines()
        if not txt or txt[-1] == "nowindow" or not out.is_file():
            return {"window": False}
        x, y, w, h = (int(v) for v in txt[-1].split(","))
        return {"window": True, "x": x, "y": y, "w": w, "h": h, "file": out.name}
    except Exception:
        return None


# --------------------------------------------------------------------------------------------
# Controllers: VICTORY-family runtimes read gamepads through XInput only, so a PlayStation pad
# (Sony USB vendor id 054C) is invisible to the game unless Steam Input or DS4Windows shows it as an
# Xbox pad.
# --------------------------------------------------------------------------------------------
PAD_HINT = "PlayStation controller found: this game needs it shown as an Xbox pad. Turn on Steam Input or DS4Windows."
_SONY_RE = re.compile(r"VID_054C", re.I)
_XINPUT_RE = re.compile(r"IG_\d|XINPUT|VID_045E", re.I)


def classify_pads(devices: list[tuple[str, str]]) -> dict[str, Any]:
    """``devices``: (instance id, friendly name) of present HID/game devices."""
    sony = [n for i, n in devices if _SONY_RE.search(i)]
    xinput = [n for i, n in devices if _XINPUT_RE.search(i)]
    return {"playstation": bool(sony), "xinput": bool(xinput), "names": sorted(set(sony + xinput))[:6],
            "hint": PAD_HINT if sony and not xinput else ""}


def detect_pads(timeout_s: float = 8.0) -> dict[str, Any]:
    """Connected gamepads (Windows; empty elsewhere). Never raises."""
    if os.name != "nt":
        return classify_pads([])
    ps = ("Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | "
          "Where-Object { $_.InstanceId -match 'VID_054C|VID_045E|IG_' } | "
          "ForEach-Object { $_.InstanceId + '|' + $_.FriendlyName }")
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                             capture_output=True, text=True, timeout=timeout_s, creationflags=0x08000000)
        rows = [ln.split("|", 1) for ln in (res.stdout or "").splitlines() if "|" in ln]
        return classify_pads([(a.strip(), b.strip()) for a, b in rows])
    except Exception:
        return classify_pads([])


class LaunchWatch:
    """Watches one game session. Call feed() for every runtime line and stop() when it ends."""

    def __init__(self, pid: int, out_dir: Path, *, log: Callable[[str], None] | None = None,
                 interval_s: float = 3.0, shot_every_s: float = 15.0, freeze_s: float = 60.0,
                 black_risk: bool = False, sampler: Callable[[int], dict[str, Any] | None] = _sample_process,
                 shooter: Callable[[int, Path, Path], dict[str, Any] | None] | None = _screenshot) -> None:
        self.pid = int(pid)
        self.out_dir = Path(out_dir)
        self.log = log or (lambda _m: None)
        self.interval_s, self.shot_every_s, self.freeze_s = interval_s, shot_every_s, freeze_s
        self.sampler, self.shooter = sampler, shooter
        self.lock = threading.Lock()
        now = time.time()
        self.state: dict[str, Any] = {"pid": self.pid, "alive": True, "started_at": now, "last_line_at": now, "lines": 0,
                                      "fps": None, "draws": None, "cpu_pct": None, "ws_mb": None, "private_mb": None,
                                      "failure": "", "compiling": False, "compile_pct": None, "compile_at": 0.0,
                                      "repeat_count": 0, "last_kind": "", "black_risk": bool(black_risk), "exit_code": None}
        self.timeline: list[dict[str, Any]] = []
        self.events: deque[dict[str, Any]] = deque(maxlen=200)
        self._last_line = ""
        self._last_verdict = ""
        self._last_logged_key = ""
        self._last_logged_at = 0.0
        self.on_tick: Callable[[str], None] | None = None
        self._last_cpu: tuple[float, float] | None = None
        self._last_shot = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- input ----
    def feed(self, line: str) -> None:
        clean = ANSI_RE.sub("", line).strip()
        if not clean:
            return
        now = time.time()
        kind = classify(clean)
        with self.lock:
            st = self.state
            st["lines"] += 1
            st["last_line_at"] = now
            body = clean[27:] if len(clean) > 27 and clean[4] == "-" else clean  # drop the timestamp when comparing
            st["repeat_count"] = st["repeat_count"] + 1 if body == self._last_line else 0
            self._last_line = body
            st["last_kind"] = kind
            if kind == "fps":
                m = FPS_RE.search(clean)
                if m:
                    st["fps"], st["draws"] = float(m.group("fps")), float(m.group("draws"))
            elif kind == "shader_compile":
                st["compiling"], st["compile_at"] = True, now
                pct = compile_progress(clean)
                if pct is not None:
                    st["compile_pct"] = pct
            elif kind in FAILURES and not st["failure"]:
                st["failure"] = kind
                self.events.append({"t": round(now - st["started_at"], 1), "kind": kind, "line": clean[:300]})
            if "world_entered" in clean:
                st["draws"] = max(float(st["draws"] or 0), IN_GAME_DRAWS)

    # ---- sampling ----
    def tick(self, now: float | None = None) -> str:
        now = time.time() if now is None else now
        sample = self.sampler(self.pid) if self.sampler else None
        with self.lock:
            st = self.state
            if sample:
                if self._last_cpu and now > self._last_cpu[1]:
                    ncpu = os.cpu_count() or 1
                    st["cpu_pct"] = round(max(0.0, sample["cpu_s"] - self._last_cpu[0]) / (now - self._last_cpu[1]) * 100.0 / ncpu, 1)
                self._last_cpu = (sample["cpu_s"], now)
                st["ws_mb"], st["private_mb"] = sample.get("ws_mb"), sample.get("private_mb")
        shot = None
        if self.shooter and st["alive"] and now - self._last_shot >= self.shot_every_s:
            self._last_shot = now
            self.out_dir.mkdir(parents=True, exist_ok=True)
            shot = self.shooter(self.pid, self.out_dir / f"shot_{int(now - st['started_at']):04d}s.png", self.out_dir / "_shot.ps1")
        with self.lock:
            v = verdict(self.state, now, self.freeze_s)
            entry = {"t": round(now - self.state["started_at"], 1), "verdict": v,
                     **{k: self.state[k] for k in ("fps", "draws", "cpu_pct", "ws_mb", "private_mb", "lines")}}
            if shot:
                entry["shot"] = shot
            self.timeline.append(entry)
            if len(self.timeline) > 2000:
                del self.timeline[:500]
        self._last_verdict = v
        # Log a verdict when it changes kind; a repeat of the same kind ("frozen: no output N s") at most once a minute.
        key = re.sub(r"\d+(\.\d+)?", "#", v)
        if key != self._last_logged_key or now - self._last_logged_at >= 60.0:
            self._last_logged_key, self._last_logged_at = key, now
            self.log(f"[watch] {v}")
        if self.on_tick:
            try:
                self.on_tick(v)
            except Exception:
                pass
        return v

    def write(self) -> Path | None:
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            out = self.out_dir / "watch.json"
            with self.lock:
                data = {"pid": self.pid, "state": dict(self.state), "verdict": self._last_verdict,
                        "events": list(self.events), "timeline": list(self.timeline)}
            tmp = out.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            tmp.replace(out)
            return out
        except OSError:
            return None

    # ---- thread ----
    def _run(self) -> None:
        last_write = 0.0
        while not self._stop.wait(self.interval_s):
            self.tick()
            if time.time() - last_write > 10:
                self.write(); last_write = time.time()

    def start(self) -> LaunchWatch:
        self._thread = threading.Thread(target=self._run, name="launch-watch", daemon=True)
        self._thread.start()
        return self

    def stop(self, exit_code: int | None = None) -> str:
        self._stop.set()
        with self.lock:
            self.state["alive"] = False
            self.state["exit_code"] = exit_code
        v = self.tick()
        self.write()
        return v
