"""Auto Controls: keyboard, mouse and controller together, switching to whichever the player touches.

Stdlib only, pure logic. What each runtime does was read from its own source on the default branch
(29 Nov 2026): ``crates/victory-hle/src/modules/gameinput.rs`` (and ``mnk.rs`` / ``lifecycle.rs``) for the
VIctory family, ``README.md`` for xcl and ``docs/gameinput.md`` for Project Mandy.

The game itself only reads gamepads, so every runtime turns the keyboard (and on some, the mouse) into a
gamepad. Most VIctory forks already merge the keyboard and every controller into one pad by default
(``VICTORY_ONE_PAD``, on unless set to 0), so switching is seamless with no setting. ViceDeck only adds a
setting where a runtime has an off-by-default switch that makes it better (Hydra's GTA-style keyboard and
mouse look). Runtimes that turn the keyboard off once a controller is plugged in can't be changed by a
setting, and are reported as such. Nothing here is a placebo: ``env`` is empty unless the runtime reads it.
"""
from __future__ import annotations

from typing import Any

MOD_KEY = "auto_controls"  # the shipped mod with "builtin": "auto_controls" switches this on or off

_ONE_PAD = "Keyboard and every controller drive one shared pad, so the game follows whichever you touch."
_KEY_ONLY = "Keyboard and controller work together; there is no mouse look."

# status: "adds" (ViceDeck turns on the runtime's own switch), "default" (built in, nothing to add),
# "keyboard_until_pad" (keyboard stops while a controller is plugged in; no setting changes that).
PROFILES: dict[str, dict[str, Any]] = {
    "tolimanl/victory-hydra": {
        "status": "adds", "env": {"VICTORY_KBM_GTA": "1"}, "mouse": True,
        "text": "Turns on Hydra's GTA-style keyboard and mouse: WASD to move, mouse look (press F2 or ~ to lock "
                "the mouse, Esc to free it), left and right click for the triggers. A controller keeps working "
                "alongside it.",
        "source": "gameinput.rs: VICTORY_KBM_GTA (off by default), VICTORY_ONE_PAD (on by default)",
    },
    "trustno1-coder/victory-nvidia": {
        "status": "default", "env": {}, "mouse": False,
        "text": _KEY_ONLY + " For mouse look, turn on Mouse and keyboard mode in the engine settings (or its F1 "
                "menu); the controller is ignored while that mode is on.",
        "source": "gameinput.rs one_pad(); mnk.rs (VICTORY_MNK skips XInput)",
    },
    "fxceless/victory-fork": {
        "status": "default", "env": {}, "mouse": False, "text": _KEY_ONLY,
        "source": "gameinput.rs one_pad()",
    },
    "androtim/minivi": {
        "status": "default", "env": {}, "mouse": False, "text": _KEY_ONLY,
        "source": "gameinput.rs one_pad()",
    },
    "doubleghosty/cool_fox": {
        "status": "default", "env": {}, "mouse": False, "text": _KEY_ONLY,
        "source": "gameinput.rs one_pad()",
    },
    "taynangt/vice-tay": {
        "status": "default", "env": {}, "mouse": False, "text": _KEY_ONLY,
        "source": "gameinput.rs one_pad()",
    },
    "rorodev6/victory-nvidia-megafork": {
        "status": "default", "env": {}, "mouse": False, "text": _KEY_ONLY,
        "source": "gameinput.rs one_pad()",
    },
    "xcl-dev/xcl": {
        "status": "default", "env": {}, "mouse": True,
        "text": "Keyboard, mouse and controller work together by default (the mouse is the right stick).",
        "source": "README.md Controls (keyboard_mouse in xcl.toml)",
    },
    "projectleonida/mandy": {
        "status": "default", "env": {}, "mouse": True,
        "text": "Keyboard, mouse look and controllers work together by default.",
        "source": "docs/gameinput.md (LEONIDA_KEYBOARD_PAD, LEONIDA_ONE_PAD)",
    },
    "marvisak/victory": {
        "status": "keyboard_until_pad", "env": {}, "mouse": False,
        "text": "The keyboard only works while no controller is plugged in, and there is no mouse look. "
                "No setting changes this in this engine.",
        "source": "gameinput.rs header: keyboard drives a stand-in pad while no pad is connected",
    },
    "pastiijay/klbf-lab": {
        "status": "keyboard_until_pad", "env": {}, "mouse": False,
        "text": "The keyboard only works while no controller is plugged in, and there is no mouse look. "
                "No setting changes this in this engine.",
        "source": "gameinput.rs header: keyboard drives a stand-in pad while no pad is connected",
    },
}


def _slug(raw: Any) -> str:
    s = str(raw or "").strip().rstrip("/")
    if "github.com/" in s:
        s = s.split("github.com/", 1)[1]
    if s.endswith(".git"):
        s = s[:-4]
    parts = [p for p in s.split("/") if p]
    return f"{parts[0]}/{parts[1]}".lower() if len(parts) >= 2 else ""


def profile_for(rt: dict[str, Any] | None) -> dict[str, Any] | None:
    for raw in ((rt or {}).get("adapter"), (rt or {}).get("upstream"), (rt or {}).get("repo")):
        slug = _slug(raw)
        if slug in PROFILES:
            return {**PROFILES[slug], "runtime": slug}
    return None


def enabled(cfg: dict[str, Any]) -> bool:
    """On while the shipped Auto Controls mod is enabled (and mods are not switched off as a whole)."""
    if not cfg.get("master_mods_enabled", True):
        return False
    return any(isinstance(m, dict) and m.get("builtin") == MOD_KEY and m.get("enabled") for m in cfg.get("mods") or [])


def auto_env(rt: dict[str, Any] | None) -> dict[str, str]:
    """Settings Auto Controls adds for this runtime: only ones its source reads."""
    p = profile_for(rt)
    return {str(k): str(v) for k, v in (p or {}).get("env", {}).items()}


def summary(rt: dict[str, Any] | None, on: bool = True, handoff: str = "") -> dict[str, Any]:
    """What Auto Controls does on this runtime, for the mod card."""
    name = str((rt or {}).get("name") or "this engine").split(" (")[0]
    p = profile_for(rt)
    if handoff:
        return {"status": "handoff", "on": on, "env": {},
                "chip": f"not used with {handoff}",
                "text": f"{handoff} starts only from its own launcher, so ViceDeck can't change its controls. "
                        + (p["text"] if p else "")}
    if not p:
        return {"status": "unknown", "on": on, "env": {}, "chip": "not checked for this engine",
                "text": f"ViceDeck hasn't checked how {name} handles input yet, so it adds nothing."}
    chip = {"adds": f"adds mouse look on {name}", "default": f"built into {name}",
            "keyboard_until_pad": f"{name}: keyboard off while a controller is in"}[p["status"]]
    return {"status": p["status"], "on": on, "env": auto_env(rt) if on else {}, "chip": chip,
            "mouse": bool(p.get("mouse")), "text": p["text"]}
