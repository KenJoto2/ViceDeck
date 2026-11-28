"""tools/autotest.py helpers (no ViceDeck or game needed)."""
from __future__ import annotations

import autotest as at

LOG = "\n".join([
    "2026-11-28T09:00:00.0Z  INFO victory_gpu::host: 30.0 fps, 33.3 ms/frame (0.3 preparing), 19 draws/frame, dropped 0",
    "\x1b[2m2026-11-28T09:02:20.0Z\x1b[0m  INFO victory_gpu::host: 2.0 fps, 500.0 ms/frame (1 preparing), 1861 draws/frame, dropped 0",
    "2026-11-28T09:02:25.0Z  INFO victory_gpu::host: 4.0 fps, 250.0 ms/frame (1 preparing), 2142 draws/frame, dropped 0",
])


def test_world_samples_skip_menus():
    assert at.world_samples(LOG) == [("09:02:20", 2.0, 1861), ("09:02:25", 4.0, 2142)]


def test_fps_stats():
    st = at.fps_stats([2.0, 4.0, 3.0, 0.0])
    assert st == {"samples": 3, "avg_fps": 3.0, "low1_fps": 2.0, "frame_ms": 333.3}
    assert at.fps_stats([])["avg_fps"] is None


def test_parse_title():
    assert at.parse_title("Americas | VIctory 2 fps 407.0 ms/frame 1861 draws/frame") == (2.0, 1861)
    assert at.parse_title("Untitled") is None
