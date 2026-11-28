"""Which settings each runtime actually reads (stdlib only, pure logic).

``runtime_caps.json`` lists, per upstream repo, the setting names (without the ``VICTORY_`` /
``MANDY_`` / ... prefix) that the runtime's source reads from its environment. It comes from the
28 Nov 2026 launcher study (GitHub code search plus raw source of 11 runtimes).

ViceDeck still passes every setting (an unknown fork may read more), but uses this to:

* tell you which preset / graphics settings the active runtime will ignore (Preview Launch Command,
  preflight, the PROFILE menu), instead of implying they work;
* translate a few ViceDeck settings to the names runtimes really read (see ``DERIVED``).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CAPS_PATH = Path(__file__).resolve().parent / "runtime_caps.json"
# ViceDeck-internal or launch-template keys: not runtime settings, never reported as ignored.
INTERNAL_KEYS = {"VD_CONSOLE_PROFILE", "VD_GAME_DIR", "VD_OVERLAY_DIR", "VD_CRASH_DUMP_DIR", "VD_EXIT_FILE", "VD_WINDOW_SIZE"}
INTERNAL_PREFIXES = ("VD_MP_", "VD_ASI", "VD_EDITION", "VD_SESSION")
_RUNTIME_PREFIXES = ("VICTORY_", "MANDY_", "LEONIDA_", "KELVAROQ_", "XCL_", "MINIVI_")

_cache: dict[str, Any] = {}


def load(path: Path = CAPS_PATH) -> dict[str, Any]:
    key = str(path)
    if key not in _cache:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:
            data = {}
        rts = data.get("runtimes") if isinstance(data, dict) else None
        _cache[key] = {"checked": str(data.get("checked") or "") if isinstance(data, dict) else "",
                       "runtimes": {str(k).lower(): set(v) for k, v in (rts or {}).items() if isinstance(v, list)}}
    return _cache[key]


def _slug(raw: Any) -> str:
    s = str(raw or "").strip().rstrip("/")
    if "github.com/" in s:
        s = s.split("github.com/", 1)[1]
    if s.endswith(".git"):
        s = s[:-4]
    parts = [p for p in s.split("/") if p]
    return f"{parts[0]}/{parts[1]}".lower() if len(parts) >= 2 else ""


def reads_for(rt: dict[str, Any], caps: dict[str, Any] | None = None) -> tuple[str, set[str] | None]:
    """``(slug, names)`` for a runtime; names is ``None`` when ViceDeck has no list for it."""
    caps = caps or load()
    for raw in (rt.get("upstream"), rt.get("repo"), rt.get("caps_from")):
        slug = _slug(raw)
        if slug and slug in caps["runtimes"]:
            names = caps["runtimes"][slug]
            return slug, (names or None)
    return _slug(rt.get("upstream") or rt.get("repo")), None


def setting_name(key: str, vd_map: dict[str, str]) -> str:
    """Runtime-side name (no prefix) a ViceDeck env key becomes, or "" for internal keys."""
    if key in INTERNAL_KEYS or key.startswith(INTERNAL_PREFIXES):
        return ""
    if key in vd_map:
        key = vd_map[key]
    elif key.startswith("VD_"):
        return key[3:]
    for p in _RUNTIME_PREFIXES:
        if key.startswith(p):
            return key[len(p):]
    return ""


def reach_report(env: dict[str, Any], rt: dict[str, Any], vd_map: dict[str, str],
                 derived: dict[str, str] | None = None, caps: dict[str, Any] | None = None) -> dict[str, Any]:
    """Which of ``env``'s settings the runtime reads. ``derived`` maps a key to an extra name ViceDeck also sets."""
    caps = caps or load()
    slug, names = reads_for(rt, caps)
    out: dict[str, Any] = {"runtime": slug, "known": names is not None, "checked": caps.get("checked", ""), "used": [], "ignored": []}
    if names is None:
        return out
    for key in sorted(env):
        name = setting_name(key, vd_map)
        if not name:
            continue
        alt = (derived or {}).get(key, "")
        if name in names:
            out["used"].append(key)
        elif alt and alt in names:
            out["used"].append(key)
        else:
            out["ignored"].append({"key": key, "as": name})
    return out


def summary_line(rep: dict[str, Any]) -> str:
    if not rep.get("known"):
        return "ViceDeck has no settings list for this runtime yet; all settings are passed as-is."
    ign = rep.get("ignored") or []
    if not ign:
        return f"All {len(rep.get('used') or [])} settings are read by this runtime."
    names = ", ".join(i["as"] for i in ign[:6]) + (" ..." if len(ign) > 6 else "")
    return f"{len(ign)} setting(s) are not read by this runtime and do nothing: {names}."
