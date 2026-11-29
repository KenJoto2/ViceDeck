"""User-owned items that must survive updates, rollbacks, list refreshes and a lost or broken config.json.

Stdlib only, pure logic plus small file helpers, so it can be tested without the server.

ViceDeck keeps everything in ``config.json`` (never shipped, never touched by updates). This module adds
two safety nets on top of it:

* a **registry** of user-owned items, ``workspace/user/user_sources.json``, rewritten after every
  config save. "User-owned" means anything not shipped in ``config.example.json``: local runtimes and
  presets, MegaFork runtimes, custom presets, watched repos the user added, extra scan folders and
  the paths of local sources, per-runtime launch choices and the FidelityFX SDK folder. ``workspace/`` is gitignored and on the updater's protected list.
* a **last good copy**, ``config.json.bak``, written before each save.

When ``config.json`` is missing (new copy from the example) or unreadable (moved aside as
``config.corrupt-<time>.json``), ViceDeck restores from ``config.json.bak`` and then re-adds any
registry item that is missing. A normal load never re-adds things: if you remove an item in the app
or by hand, the registry follows on the next save.

Removing is never done here. Shipped items that disappear upstream are marked ``retired`` elsewhere,
not deleted, and user items are only removed when the user asks.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

REGISTRY_VERSION = 1
USER_LIST_KEYS = ("local_scan_dirs",)
# Per-runtime choices keyed by runtime id (launch mode, native overrides).
USER_DICT_KEYS = ("runtime_launch_modes", "runtime_overrides")
# Single values the user picked (folder of AMD's FidelityFX SDK).
USER_SCALAR_KEYS = ("ffx_dir",)


def _copy(v: Any) -> Any:
    return json.loads(json.dumps(v))


def _ids(items: Any, key: str = "id") -> set[str]:
    return {str(x.get(key)).lower() for x in items or [] if isinstance(x, dict) and x.get(key)}


def extract_user_items(cfg: dict[str, Any], example: dict[str, Any]) -> dict[str, Any]:
    """The user-owned part of ``cfg``: what is not shipped in ``example``."""
    ex_rt = _ids(example.get("runtimes"))
    ex_presets = {str(k) for k in (example.get("presets") or {})} if isinstance(example.get("presets"), dict) else set()
    ex_repos = _ids(example.get("tracked_repos"), "repo")
    runtimes = [_copy(r) for r in cfg.get("runtimes") or [] if isinstance(r, dict) and r.get("id")
                and (r.get("local") or str(r["id"]).lower() not in ex_rt)]
    presets = {k: _copy(v) for k, v in (cfg.get("presets") or {}).items()
               if isinstance(v, dict) and (v.get("local") or k not in ex_presets)} if isinstance(cfg.get("presets"), dict) else {}
    repos = [_copy(r) for r in cfg.get("tracked_repos") or [] if isinstance(r, dict) and r.get("repo")
             and str(r["repo"]).lower() not in ex_repos]
    out: dict[str, Any] = {"version": REGISTRY_VERSION, "runtimes": runtimes, "presets": presets, "tracked_repos": repos}
    for key in USER_LIST_KEYS:
        vals = [str(v) for v in cfg.get(key) or [] if str(v or "").strip()]
        out[key] = list(dict.fromkeys(vals))
    for key in USER_DICT_KEYS:
        out[key] = _copy(cfg.get(key)) if isinstance(cfg.get(key), dict) else {}
    for key in USER_SCALAR_KEYS:
        out[key] = str(cfg.get(key) or "")
    return out


def rehydrate(cfg: dict[str, Any], registry: dict[str, Any]) -> list[str]:
    """Add registry items missing from ``cfg`` (never replaces or removes). Returns what was restored."""
    restored: list[str] = []
    if not isinstance(registry, dict):
        return restored
    if not isinstance(cfg.get("runtimes"), list):
        cfg["runtimes"] = []
    rts = cfg["runtimes"]
    have = _ids(rts)
    for r in registry.get("runtimes") or []:
        if isinstance(r, dict) and r.get("id") and str(r["id"]).lower() not in have:
            rts.append(_copy(r))
            have.add(str(r["id"]).lower())
            restored.append(f"runtime:{r['id']}")
    if not isinstance(cfg.get("presets"), dict):
        cfg["presets"] = {}
    for k, v in (registry.get("presets") or {}).items():
        if isinstance(v, dict) and k not in cfg["presets"]:
            cfg["presets"][k] = _copy(v)
            restored.append(f"preset:{k}")
    if not isinstance(cfg.get("tracked_repos"), list):
        cfg["tracked_repos"] = []
    have_r = _ids(cfg["tracked_repos"], "repo")
    for r in registry.get("tracked_repos") or []:
        if isinstance(r, dict) and r.get("repo") and str(r["repo"]).lower() not in have_r:
            cfg["tracked_repos"].append(_copy(r))
            have_r.add(str(r["repo"]).lower())
            restored.append(f"repo:{r['repo']}")
    for key in USER_LIST_KEYS:
        cur = [str(v) for v in cfg.get(key) or []]
        for v in registry.get(key) or []:
            if str(v) not in cur:
                cur.append(str(v))
                restored.append(f"{key}:{v}")
        if cur or key in cfg:
            cfg[key] = cur
    for key in USER_DICT_KEYS:
        src = registry.get(key)
        if not isinstance(src, dict) or not src:
            continue
        dst = cfg.get(key) if isinstance(cfg.get(key), dict) else {}
        for k, v in src.items():
            if k not in dst:
                dst[k] = _copy(v)
                restored.append(f"{key}:{k}")
        cfg[key] = dst
    for key in USER_SCALAR_KEYS:
        val = str(registry.get(key) or "")
        if val and not str(cfg.get(key) or ""):
            cfg[key] = val
            restored.append(f"{key}:{val}")
    return restored


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_registry(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_registry(path: Path, cfg: dict[str, Any], example: dict[str, Any]) -> dict[str, Any]:
    reg = extract_user_items(cfg, example)
    reg["saved_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    old = load_registry(path)
    if {k: v for k, v in old.items() if k != "saved_at"} != {k: v for k, v in reg.items() if k != "saved_at"}:
        _atomic_write_text(Path(path), json.dumps(reg, indent=2))
    return reg


def read_config_safely(config_path: Path) -> tuple[dict[str, Any] | None, str]:
    """``(cfg, note)``. Moves an unreadable config aside and falls back to ``config.json.bak``.

    Returns ``(None, note)`` when neither is usable, so the caller starts from the example.
    """
    config_path = Path(config_path)
    bak = config_path.with_name(config_path.name + ".bak")
    if not config_path.is_file():
        return None, "missing"
    try:
        cfg = json.loads(config_path.read_text(encoding="utf-8-sig"))
        if isinstance(cfg, dict):
            return cfg, ""
        raise ValueError("config.json is not a JSON object")
    except Exception as e:
        aside = config_path.with_name(f"config.corrupt-{time.strftime('%Y%m%d-%H%M%S')}.json")
        try:
            os.replace(config_path, aside)
        except OSError:
            aside = config_path
        note = f"config.json could not be read ({str(e)[:120]}); kept it as {aside.name}"
        try:
            cfg = json.loads(bak.read_text(encoding="utf-8-sig"))
            if isinstance(cfg, dict):
                return cfg, note + "; restored the last good copy (config.json.bak)."
        except Exception:
            pass
        return None, note + "; started from defaults."


def backup_before_save(config_path: Path) -> None:
    """Copy the current config.json to config.json.bak if it is valid JSON (never back up a broken file)."""
    config_path = Path(config_path)
    try:
        text = config_path.read_text(encoding="utf-8-sig")
        if isinstance(json.loads(text), dict):
            _atomic_write_text(config_path.with_name(config_path.name + ".bak"), text)
    except Exception:
        pass


def migrate_shipped_content(cfg: dict[str, Any], example: dict[str, Any], legacy: dict[str, Any]) -> bool:
    """Update shipped presets / mods whose fields still hold an old shipped value (e.g. settings no runtime reads).

    Only an exact match with the old shipped value is replaced, so anything the user edited is kept.
    Items the user removed are not added back.
    """
    changed = False
    for section, items in legacy.items():
        if section.startswith("_") or not isinstance(items, dict):
            continue
        cur, ex = cfg.get(section), example.get(section)
        if isinstance(cur, dict) and isinstance(ex, dict):
            pairs = [(cur.get(i), ex.get(i), old) for i, old in items.items()]
        elif isinstance(cur, list) and isinstance(ex, list):
            by_cur = {str(x.get("id")): x for x in cur if isinstance(x, dict)}
            by_ex = {str(x.get("id")): x for x in ex if isinstance(x, dict)}
            pairs = [(by_cur.get(i), by_ex.get(i), old) for i, old in items.items()]
        else:
            continue
        for item, ex_item, old in pairs:
            if not isinstance(item, dict) or not isinstance(ex_item, dict) or not isinstance(old, dict):
                continue
            for field, old_val in old.items():
                # {"__one_of__": [...]}: the field shipped with several values over time; None = "not shipped before".
                olds = old_val["__one_of__"] if isinstance(old_val, dict) and isinstance(old_val.get("__one_of__"), list) else [old_val]
                if None in olds and field not in item and field in ex_item:
                    # Field added in a later release.
                    item[field] = json.loads(json.dumps(ex_item[field]))
                    changed = True
                elif field in item and item[field] in olds and field in ex_item and item[field] != ex_item[field]:
                    item[field] = json.loads(json.dumps(ex_item[field]))
                    changed = True
    return changed
