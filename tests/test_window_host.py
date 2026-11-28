"""The launcher must open ViceDeck in its own window without pywebview (Edge/Chrome app mode)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import vicedeck_window as vw  # noqa: E402


def test_app_window_args_use_app_mode_and_own_profile(tmp_path: Path) -> None:
    args = vw.app_window_args("msedge.exe", 18420, tmp_path)
    assert args[0] == "msedge.exe"
    assert "--app=http://127.0.0.1:18420/?host=app" in args
    assert f"--user-data-dir={tmp_path}" in args


def test_app_window_profile_lives_outside_the_install(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    prof = vw.app_window_profile_dir()
    assert prof == tmp_path / "ViceDeck" / "app-window"
    assert vw.ROOT not in prof.parents


def test_falls_back_to_app_window_when_pywebview_missing(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(vw, "ensure_server", lambda port, dev: None)
    monkeypatch.setattr(vw, "_configured_window_mode", lambda: "auto")
    monkeypatch.setattr(vw, "launch_pywebview", lambda port, owned: calls.append("pywebview") or False)
    monkeypatch.setattr(vw, "launch_app_window", lambda port, owned: calls.append("app") or True)
    monkeypatch.setattr(vw, "launch_tkinter_host", lambda *a, **k: calls.append("tk"))
    monkeypatch.setattr(sys, "argv", ["vicedeck_window.py", "--port", "18420"])
    vw.main()
    assert calls == ["pywebview", "app"]


def test_browser_only_as_last_resort(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(vw, "ensure_server", lambda port, dev: None)
    monkeypatch.setattr(vw, "_configured_window_mode", lambda: "auto")
    monkeypatch.setattr(vw, "launch_pywebview", lambda port, owned: False)
    monkeypatch.setattr(vw, "launch_app_window", lambda port, owned: False)
    monkeypatch.setattr(vw, "launch_tkinter_host", lambda *a, **k: calls.append("tk"))
    monkeypatch.setattr(sys, "argv", ["vicedeck_window.py"])
    vw.main()
    assert calls == ["tk"]
