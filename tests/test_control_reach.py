"""Settings controls report whether the active runtime really reads them (no placebo controls)."""
from __future__ import annotations

import runtime_caps
import server


def test_native_mode_marks_every_engine_control_as_off() -> None:
    out = server.control_reach({"upstream": "anyone/anything"}, native=True)
    assert set(out) == set(server.SETTINGS_CONTROL_KEYS)
    assert all(v is False for v in out.values())


def test_unknown_runtime_is_unknown_not_off() -> None:
    out = server.control_reach({"upstream": "nobody/not-a-runtime-xyz"})
    assert all(v is None for v in out.values())


def test_known_runtime_matches_its_settings_list() -> None:
    caps = runtime_caps.load()
    rt = None
    for slug in (caps.get("runtimes") or {}):
        cand = {"upstream": slug}
        if runtime_caps.reads_for(cand)[1] is not None:
            rt = cand
            break
    assert rt, "runtime_caps.json should list at least one runtime"
    names = runtime_caps.reads_for(rt)[1]
    out = server.control_reach(rt)
    for key, val in out.items():
        name = runtime_caps.setting_name(key, server.VD_TO_UPSTREAM)
        alt = server.DERIVED_SETTINGS.get(key, "")
        assert val == (bool(name and name in names) or bool(alt and alt in names))
