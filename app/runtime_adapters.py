"""Runtime adapters: start each runtime the way its author does, and add only overrides it supports.

Stdlib only, pure logic (tested without a GPU). Data: ``runtime_adapters.json``.

Two launch modes per runtime:

* **native** (default when an adapter exists): the author's own start, e.g. ``victory play <game>``,
  which is what double-clicking the exe does. The author's tuned settings and the runtime's own
  settings file (F1 menu) apply. ViceDeck adds nothing unless you set an override the adapter lists
  (a CLI flag such as ``--series-s``), plus the pipelines it learned to skip and your enabled mods.
  No preset, no folder redirection, no process tweaks: never slower than starting the exe yourself.
* **custom**: ViceDeck's preset settings as environment variables (the old behaviour). Opt-in.

Runtimes whose native mode clears inherited ``VICTORY_*`` variables (``env: clears``) get extra
settings through their own ``--set NAME=VALUE`` flag, or not at all if they have none.

Runtimes with ``own_launcher`` (KLBF Lab v26.11.9+) refuse to start from any other launcher. ViceDeck then
hands off: it opens the runtime's own launcher exe with nothing added, and every ViceDeck override is shown
as not applying (the runtime's launcher owns presets, upscaler, frame generation and its benchmark).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ADAPTERS_PATH = Path(__file__).resolve().parent / "runtime_adapters.json"
MODES = ("native", "custom")
_cache: dict[str, Any] = {}


def load(path: Path = ADAPTERS_PATH) -> dict[str, Any]:
    key = str(path)
    if key not in _cache:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:
            data = {}
        ads = data.get("adapters") if isinstance(data, dict) else None
        _cache[key] = {"checked": str((data or {}).get("checked") or ""), "groups": dict((data or {}).get("groups") or {}),
                       "adapters": {str(k).lower(): {**v, "slug": k} for k, v in (ads or {}).items() if isinstance(v, dict)}}
    return _cache[key]


def _slug(raw: Any) -> str:
    s = str(raw or "").strip().rstrip("/")
    if "github.com/" in s:
        s = s.split("github.com/", 1)[1]
    if s.endswith(".git"):
        s = s[:-4]
    parts = [p for p in s.split("/") if p]
    return f"{parts[0]}/{parts[1]}".lower() if len(parts) >= 2 else ""


def adapter_for(rt: dict[str, Any], data: dict[str, Any] | None = None) -> dict[str, Any] | None:
    data = data or load()
    for raw in (rt.get("adapter"), rt.get("upstream"), rt.get("repo")):
        slug = _slug(raw)
        if slug and slug in data["adapters"]:
            return data["adapters"][slug]
    return None


def own_launcher(adapter: dict[str, Any] | None) -> dict[str, Any] | None:
    """The runtime's own launcher spec when it only starts from there (``own_launcher`` in the adapter)."""
    spec = (adapter or {}).get("own_launcher")
    if not isinstance(spec, dict):
        return None
    names = spec.get("exe")
    names = [names] if isinstance(names, str) else list(names or [])
    names = [str(n) for n in names if str(n).lower().endswith(".exe")]  # .exe only: never .cmd/.bat shims
    return {**spec, "exe": names} if names else None


def find_own_launcher(adapter: dict[str, Any] | None, dirs: list[Path], max_depth: int = 3) -> Path | None:
    """Find the runtime's own launcher exe in ``dirs`` (each searched ``max_depth`` folders deep)."""
    spec = own_launcher(adapter)
    if not spec:
        return None
    wanted = [n.lower() for n in spec["exe"]]
    seen: set[str] = set()
    for base in dirs:
        try:
            base = Path(base)
            if not base.is_dir() or str(base.resolve()) in seen:
                continue
            seen.add(str(base.resolve()))
        except OSError:
            continue
        level = [base]
        for _depth in range(max_depth + 1):
            nxt: list[Path] = []
            for d in level:
                try:
                    kids = sorted(d.iterdir(), key=lambda p: p.name.lower())
                except OSError:
                    continue
                for name in wanted:
                    for k in kids:
                        if k.name.lower() == name and k.is_file():
                            return k
                nxt += [k for k in kids if k.is_dir() and not k.name.startswith(".")]
            level = nxt
    return None


def handoff_command(launcher: Path) -> list[str]:
    """Open the runtime's own launcher exactly as double-clicking it does: no arguments."""
    return [str(launcher)]


def launch_mode(rt: dict[str, Any], cfg: dict[str, Any], data: dict[str, Any] | None = None) -> str:
    if own_launcher(adapter_for(rt, data)):
        return "native"  # only its own launcher can start it: ViceDeck's Custom (preset) start is refused by the runtime
    chosen = str((cfg.get("runtime_launch_modes") or {}).get(str(rt.get("id")), "") or "")
    has_native = adapter_for(rt, data) is not None
    if chosen in MODES and (chosen == "custom" or has_native):
        return chosen
    return "native" if has_native else "custom"


def clean_overrides(adapter: dict[str, Any], overrides: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only overrides this adapter supports, with valid values."""
    out: dict[str, Any] = {}
    flags = adapter.get("flags") or {}
    for key, val in (overrides or {}).items():
        spec = flags.get(key)
        if not isinstance(spec, dict) or val in (None, "", False):
            continue
        kind = spec.get("type") or ("choice" if spec.get("choices") else "str")
        if kind == "bool":
            out[key] = True
        elif kind == "int":
            try:
                n = int(val)
            except (TypeError, ValueError):
                continue
            if int(spec.get("min", 0)) <= n <= int(spec.get("max", 1 << 30)):
                out[key] = n
        elif kind == "choice":
            if str(val) in [str(c) for c in spec.get("choices") or []]:
                out[key] = str(val)
    return out


def native_command(adapter: dict[str, Any], subs: dict[str, str], overrides: dict[str, Any] | None = None,
                   extra_args: list[str] | None = None) -> list[str]:
    """The author's start command with supported overrides; placeholders that resolve to "" are dropped."""
    cmd: list[str] = []
    for tok in adapter.get("native") or []:
        tok = str(tok)
        for k, v in subs.items():
            tok = tok.replace(k, v)
        if tok != "":
            cmd.append(tok)
    flags = adapter.get("flags") or {}
    added: list[str] = []
    for key, val in clean_overrides(adapter, overrides).items():
        if not flags[key].get("arg"):
            continue  # an environment setting (see override_env)
        arg = str(flags[key]["arg"])
        if val is True:
            if arg not in cmd:
                added.append(arg)
        elif arg in cmd and cmd.index(arg) + 1 < len(cmd):
            cmd[cmd.index(arg) + 1] = str(val)
        else:
            added += [arg, str(val)]
    added += list(extra_args or [])
    if added:
        # Options go right after the subcommand, so a trailing "--execute" or "-- game args" stays last.
        at = 2 if len(cmd) >= 2 else len(cmd)
        cmd = cmd[:at] + added + cmd[at:]
    return cmd


def override_env(adapter: dict[str, Any], overrides: dict[str, Any] | None) -> dict[str, str]:
    """Environment settings among the overrides (flags with ``env`` instead of ``arg``)."""
    flags = adapter.get("flags") or {}
    out: dict[str, str] = {}
    for key, val in clean_overrides(adapter, overrides).items():
        name = flags[key].get("env")
        if name:
            out[str(name)] = "1" if val is True else str(val)
    return out


def ffx_required(adapter: dict[str, Any] | None, overrides: dict[str, Any] | None) -> bool:
    """True when this start crashes without AMD's FidelityFX SDK (KLBF Lab: Series S + FSR, unless a fallback is set)."""
    if not adapter or adapter.get("ffx_need") != "series_s":
        return False
    ov = clean_overrides(adapter, overrides)
    if ov.get("ffx_simple"):
        return False
    if "console" in ov:
        return ov["console"] == "series-s"
    return "series-s" in [str(t) for t in adapter.get("native") or []]


def author_env(adapter: dict[str, Any] | None, console_profile: str = "") -> dict[str, str]:
    """Env vars the runtime author's own start script always sets (``native_env``).

    ``native_env_series_s`` is added only when the start uses the Series S profile.
    """
    if not adapter:
        return {}
    out = {str(k): str(v) for k, v in (adapter.get("native_env") or {}).items()}
    if str(console_profile).lower() in ("series-s", "profile-s") or "series-s" in [str(t) for t in adapter.get("native") or []]:
        out.update({str(k): str(v) for k, v in (adapter.get("native_env_series_s") or {}).items()})
    return out


DEFAULT_DATA_DIR = "./workspace/data"


def native_data_dir_env(configured: str, resolved: str) -> dict[str, str]:
    """The game data folder (profile, game settings, saves) the user picked, for a native start.

    It is the user's data, not tuning, so native mode keeps it; ViceDeck's own default is left out so the
    runtime uses its author's default location.
    """
    raw = str(configured or "").strip().replace("\\", "/").rstrip("/")
    if not raw or raw in (DEFAULT_DATA_DIR, "workspace/data"):
        return {}
    return {"VICTORY_DATA_DIR": str(resolved)}


def native_env(adapter: dict[str, Any], wanted: dict[str, str]) -> tuple[dict[str, str], list[str], list[str]]:
    """Split runtime env vars ViceDeck wants to add into ``(env, set_args, dropped)`` for native mode."""
    if adapter.get("env") != "clears":
        return dict(wanted), [], []
    kept = set(adapter.get("kept_env") or [])
    env: dict[str, str] = {}
    args: list[str] = []
    dropped: list[str] = []
    set_flag = str(adapter.get("set_flag") or "")
    for k, v in wanted.items():
        if k in kept:
            env[k] = v
        elif set_flag:
            args += [set_flag, f"{k}={v}"]
        else:
            dropped.append(k)
    return env, args, dropped


def describe(adapter: dict[str, Any] | None, mode: str) -> str:
    ol = own_launcher(adapter)
    if ol:
        label = ol.get("label") or "the runtime"
        return (f"{label} starts only from its own launcher, so PLAY opens {ol['exe'][0]}. Pick your game folder, preset, "
                f"upscaler, frame generation and benchmark there; ViceDeck's graphics options, profiles and mod settings do not reach it.")
    if not adapter:
        return "ViceDeck has no adapter for this runtime yet, so it starts it with ViceDeck's preset settings."
    if mode == "custom":
        return "Custom mode: ViceDeck's preset settings replace the runtime's own defaults."
    where = f" Change its settings with {adapter['settings_menu']}." if adapter.get("settings_menu") else ""
    if adapter.get("menu_wins"):
        where += " Choices saved in that menu win over ViceDeck's overrides."
    tail = "" if adapter.get("verified") else " (command from the runtime's docs; not yet confirmed on a real PC)"
    return f"{adapter.get('native_label') or 'Native'}: the author's own settings apply.{where}{tail}"
