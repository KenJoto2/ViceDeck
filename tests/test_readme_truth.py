"""Numbers the README and shipped copy state must match the app (UX truth review, 28 Nov 2026)."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
INDEX = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
WORDS = {"four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}


def test_settings_tab_count():
    tabs = len(re.findall(r'data-setsub="', INDEX))
    for m in re.finditer(r"(\d+|four|five|six|seven|eight)[- ](?:focused )?tabs?\b", README, re.I):
        n = WORDS.get(m.group(1).lower()) or int(m.group(1))
        assert n == tabs, f"README says {m.group(0)!r}, the app has {tabs} Settings tabs"
    example = (ROOT / "app" / "config.example.json").read_text(encoding="utf-8")
    for m in re.finditer(r"(\d+)-tab Settings", example):
        assert int(m.group(1)) == tabs


def test_wizard_step_count():
    steps = len(re.findall(r'id="gwPane\d"', INDEX))
    for m in re.finditer(r"(\d+)-[Ss]tep (?:Setup )?[Ww]izard", README):
        assert int(m.group(1)) == steps, m.group(0)


def test_no_fixed_preflight_count():
    # Preflight rows depend on the runtime and PC, so the README must not promise a fixed number.
    assert not re.search(r"\d+-point checks", README)


def test_one_default_window_size():
    app_js = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
    server = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
    ui_default = re.search(r'const DEFAULT_WINDOW_SIZE = "(\d+x\d+)"', app_js).group(1)
    srv_default = re.search(r'^DEFAULT_WINDOW_SIZE = "(\d+x\d+)"', server, re.M).group(1)
    example = re.search(r'"window_size": "(\d+x\d+)"', (ROOT / "app" / "config.example.json").read_text(encoding="utf-8")).group(1)
    assert ui_default == srv_default == example
    assert '"800x450"' not in app_js.replace('dev_docked:800x450', '')
