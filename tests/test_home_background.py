"""Home background setting and the user's own image (app/server.py: _sanitize_ui_customization, set/clear_home_background)."""
from __future__ import annotations

import io

import pytest

import server


def test_sanitize_defaults_and_bounds():
    uc = server._sanitize_ui_customization({}, {})
    assert (uc["home_bg"], uc["home_bg_motion"], uc["home_bg_dim"]) == ("default", "drift", 30)
    uc = server._sanitize_ui_customization({"home_bg": "nope", "home_bg_motion": "spin", "home_bg_dim": 500}, {})
    assert (uc["home_bg"], uc["home_bg_motion"], uc["home_bg_dim"]) == ("default", "drift", 70)
    keep = server._sanitize_ui_customization({"accent_primary": "#112233"}, {"home_bg": "skyline", "home_bg_dim": 10})
    assert keep["home_bg"] == "skyline" and keep["home_bg_dim"] == 10


def test_ext_detection():
    assert server._home_bg_ext(b"\xff\xd8\xff\xe0rest") == ".jpg"
    assert server._home_bg_ext(b"\x89PNG\r\n\x1a\nrest") == ".png"
    assert server._home_bg_ext(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == ".webp"
    assert server._home_bg_ext(b"RIFF\x00\x00\x00\x00AVI ") == ""
    assert server._home_bg_ext(b"<svg") == ""


@pytest.fixture
def bg_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "HOME_BG_DIR", tmp_path / "user")
    monkeypatch.setattr(server.STATE, "save_config", lambda *a, **k: None)
    monkeypatch.setitem(server.STATE.config, "ui_customization", {"home_bg": "default"})
    return tmp_path / "user"


def _png() -> bytes:
    from PIL import Image  # noqa: PLC0415 - only for this test
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (10, 20, 30)).save(buf, "PNG")
    return buf.getvalue()


def test_set_and_clear(bg_dir):
    pytest.importorskip("PIL")
    r = server.set_home_background(_png())
    assert r["ok"] and (bg_dir / "home-bg.png").is_file()
    assert server.STATE.config["ui_customization"]["home_bg"] == "custom" and server.home_bg_info()["custom"]
    jpg = b"\xff\xd8\xff\xe0" + b"0" * 64
    assert server.set_home_background(jpg)["ok"]
    assert not (bg_dir / "home-bg.png").exists() and (bg_dir / "home-bg.jpg").is_file()  # only one stored image
    r = server.clear_home_background()
    assert r["ok"] and not list(bg_dir.glob("home-bg.*"))
    assert server.STATE.config["ui_customization"]["home_bg"] == "default"


def test_rejects_non_images_and_huge(bg_dir):
    assert not server.set_home_background(b"")["ok"]
    assert not server.set_home_background(b"GIF89a....")["ok"]
    assert not server.set_home_background(b"\xff\xd8\xff" + b"0" * (server.HOME_BG_MAX_BYTES + 1))["ok"]
    assert not bg_dir.exists() or not list(bg_dir.glob("home-bg.*"))


def test_default_asset_shipped_and_small():
    p = server.UI_DIR / "assets" / "home-bg" / "default.jpg"
    assert p.is_file() and p.stat().st_size < 400_000
    assert (server.UI_DIR / "assets" / "hero-simple.jpg").is_file()  # fallback when default.jpg is removed
