"""Ready-made engine settings must only use flags the engine documents, and pick the right one for the GPU."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import playability  # noqa: E402
import runtime_adapters  # noqa: E402
import server  # noqa: E402


def test_every_quick_preset_uses_only_supported_values():
    for name, ad in runtime_adapters.load()["adapters"].items():
        ids = set()
        for qp in ad.get("quick_presets") or []:
            assert qp["id"] not in ids, (name, qp["id"])
            ids.add(qp["id"])
            ov = qp.get("overrides") or {}
            assert runtime_adapters.clean_overrides(ad, ov) == {k: (True if v is True else v) for k, v in ov.items()}, (name, qp["id"])
        if ad.get("quick_presets"):
            assert ad["quick_presets"][0]["overrides"] == {}, f"{name}: the author's settings come first"


def test_rtx_3070_gets_the_rtx_30_speed_pick(monkeypatch):
    monkeypatch.setattr(playability, "detect_gpu_once", lambda: {"gpu_name": "NVIDIA GeForce RTX 3070 Laptop GPU"})
    ad = runtime_adapters.load()["adapters"]["trustno1-coder/victory-nvidia"]
    info = server._quick_presets_info(ad, {})
    rec = [q["id"] for q in info["quick_presets"] if q["recommended"]]
    assert rec == ["rtx2030_speed"]
    assert [q["id"] for q in info["quick_presets"] if q["active"]] == ["author"]
    assert {t["id"] for t in info["tools"]} == {"get-dlss", "get-fsr"}


def test_saved_overrides_mark_the_matching_pick(monkeypatch):
    monkeypatch.setattr(playability, "detect_gpu_once", lambda: {})
    ad = runtime_adapters.load()["adapters"]["trustno1-coder/victory-nvidia"]
    qp = next(q for q in ad["quick_presets"] if q["id"] == "rtx2030_balanced")
    info = server._quick_presets_info(ad, dict(qp["overrides"]))
    assert [q["id"] for q in info["quick_presets"] if q["active"]] == ["rtx2030_balanced"]
    assert not any(q["recommended"] for q in info["quick_presets"])
