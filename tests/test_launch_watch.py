"""Launch watcher (app/launch_watch.py) and the Series S compose fix for black screens."""
from __future__ import annotations

import json
import re
from pathlib import Path

import launch_watch as lw
import runtime_adapters as ra

APP = Path(__file__).resolve().parents[1] / "app"

MENU_LINE = "2026-11-28T08:25:00.946824Z  INFO victory_gpu::host: 30.0 fps, 33.3 ms/frame (0.3 preparing), 19 draws/frame, dropped 0"
WORLD_LINE = "2026-11-28T08:40:00.000000Z  INFO victory_gpu::host: 3.2 fps, 307.9 ms/frame (100.3 preparing), 1980 draws/frame, dropped 0"


def _watch(tmp_path: Path, **kw) -> lw.LaunchWatch:
    return lw.LaunchWatch(123, tmp_path / "launch_x", sampler=None, shooter=None, **kw)


def test_classify_signatures():
    assert lw.classify(MENU_LINE) == "fps"
    assert lw.classify("ERROR victory_gpu: DXGI_ERROR_DEVICE_REMOVED (TDR)") == "device_removed"
    assert lw.classify("thread 'main' panicked at crates/x.rs:1") == "panic"
    assert lw.classify("Exception 0xc0000005 access violation reading") == "access_violation"
    assert lw.classify("open G:\\update.rpf: The system cannot find the file specified. (os error 2)") == "missing_file"
    assert lw.classify("INFO compiling pipelines 120/300") == "shader_compile"
    assert lw.compile_progress("INFO compiling pipelines 120/300") == 40.0
    assert lw.classify("INFO victory_hle::modules::xuser: XUserAddAsync") == ""
    # A setting report at INFO level is not a failure (seen on a real MiniVI start).
    tdr_info = "2026-11-28T08:51:48.575524Z  INFO victory_gpu::tdr: GPU timeout detection (TdrLevel, TdrDelay) level=default"
    assert lw.classify(tdr_info) == ""
    # "room" is not OOM (cool_fox warns when texture slots wait for space).
    assert lw.classify("2026-11-28T09:28:10Z  WARN victory_gpu::draw: textures picked by index: the card has no room for more; they wait") == ""
    assert lw.classify("memory allocation of 2097152 bytes failed") == "out_of_memory"  # cool_fox's last line, 19 GB in
    xcl = "xcl: Shader preparation: 1888 of 26503 records translated after 297 s"
    assert lw.classify(xcl) == "shader_compile" and lw.compile_progress(xcl) == 7.1


def test_menus_then_in_game(tmp_path):
    w = _watch(tmp_path)
    w.feed(MENU_LINE)
    assert w.tick().startswith("menus / intro")
    w.feed(WORLD_LINE)
    assert w.tick().startswith("in game")


def test_black_risk_is_named(tmp_path):
    w = _watch(tmp_path, black_risk=True)
    w.feed(MENU_LINE)
    assert "VICTORY_COMPOSE" in w.tick()


def test_frozen_when_quiet(tmp_path):
    w = _watch(tmp_path, freeze_s=60)
    w.feed(MENU_LINE)
    w.state["last_line_at"] -= 75
    w.state["cpu_pct"] = 0.0
    assert lw.verdict(w.state, freeze_s=60) == "frozen: no output 75 s, CPU 0%"


def test_compiling_and_failure(tmp_path):
    w = _watch(tmp_path)
    w.feed("INFO warming shader pipelines 40%")
    assert w.tick() == "compiling shaders 40%"
    w.feed("ERROR out of video memory while creating heap")
    assert w.tick() == "failed: out of memory"


def test_writes_timeline_and_logs_changes(tmp_path):
    seen: list[str] = []
    w = _watch(tmp_path, log=seen.append)
    for line in (MENU_LINE, MENU_LINE, WORLD_LINE):
        w.feed(line)
        w.tick()
    w.stop(0)
    data = json.loads((tmp_path / "launch_x" / "watch.json").read_text(encoding="utf-8"))
    assert data["verdict"] == "exited (code 0)" and data["state"]["draws"] == 1980
    assert [s.split("] ", 1)[1].split(" (")[0] for s in seen] == ["menus / intro", "in game", "exited"]


def test_series_s_launch_composes_the_interface_plane():
    src = (APP / "server.py").read_text(encoding="utf-8")
    assert '"VD_COMPOSE": "VICTORY_COMPOSE"' in src
    assert re.search(r'if _is_series_s\(env_map\["VD_CONSOLE_PROFILE"\]\):\s+#[^\n]*\n(\s+#[^\n]*\n)*\s+env_map\.setdefault\("VD_COMPOSE", "1"\)', src)


def test_minivi_native_start_matches_its_script():
    ad = ra.load()["adapters"]["androtim/minivi"]
    assert "play" not in ad["native"]  # the MiniVI CLI has no play command (exit code 2)
    assert ra.author_env(ad, "series-s") == {"VICTORY_COMPOSE": "1"}
    assert ra.author_env(None) == {}


def test_native_start_keeps_the_users_data_folder():
    assert ra.native_data_dir_env("./workspace/data", "C:/vd/workspace/data") == {}
    assert ra.native_data_dir_env("", "") == {}
    assert ra.native_data_dir_env("C:/Games/victory-data", "C:/Games/victory-data") == {"VICTORY_DATA_DIR": "C:/Games/victory-data"}


def test_playstation_pad_hint():
    ds = (r"HID\VID_054C&PID_0CE6&MI_03\7&1", "HID-compliant game controller")
    xbox = (r"HID\VID_045E&PID_0B12&IG_00\7&2", "Xbox Controller")
    assert lw.classify_pads([ds])["hint"] == lw.PAD_HINT
    assert lw.classify_pads([ds, xbox])["hint"] == ""  # an Xbox pad is there too: nothing to say
    assert lw.classify_pads([])["playstation"] is False
    assert "Steam Input or DS4Windows" in lw.PAD_HINT
