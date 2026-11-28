"""Living ViceDeck MegaFork recipe: loading, validation and per-family build plans.

Pure stdlib and import-free of ``server.py`` so it can be unit-tested on its own.
``server.py`` passes its authoritative ``license_compat_verdict`` in as ``verdict``;
the local :func:`license_verdict` mirrors it (a test keeps the allow-lists in sync).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

RECIPE_SCHEMA = 1
RECIPE_ENV_VAR = "VICEDECK_MEGAFORK_RECIPE"
RECIPE_REL_PATHS = ("megafork/vicedeck-living.json", "ui/megafork/vicedeck-living.json")
KNOWN_FAMILIES = frozenset({"victory", "leonida", "independent", "isolated", "tool"})
MERGEABLE_FAMILIES = frozenset({"victory", "leonida"})
REFRESH_MODES = frozenset({"off", "dry_run_notify"})

# Keep identical to server._GPL3_COMPATIBLE_SPDX / _NO_LICENSE_SPDX (tests/test_megafork_recipe.py checks).
GPL3_COMPATIBLE_SPDX = frozenset({
    "GPL-3.0", "GPL-3.0-ONLY", "GPL-3.0-OR-LATER", "GPL-3.0+",
    "GPL-2.0-OR-LATER", "GPL-2.0+",
    "LGPL-2.1-OR-LATER", "LGPL-2.1+",
    "LGPL-3.0", "LGPL-3.0-ONLY", "LGPL-3.0-OR-LATER", "LGPL-3.0+",
    "MIT", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "APACHE-2.0", "ISC", "ZLIB",
    "MPL-2.0", "UNLICENSE", "0BSD",
})
NO_LICENSE_SPDX = frozenset({"", "NONE", "NOASSERTION", "OTHER", "UNKNOWN", "PROPRIETARY", "STANDALONE"})

Verdict = Callable[[str, str], "tuple[bool, str]"]


class RecipeError(ValueError):
    """The recipe file is missing, unreadable or structurally invalid."""


def normalize_spdx(raw: Any) -> str:
    return str(raw or "").strip().upper().replace(" ", "-")


def license_verdict(source_license: str, target_license: str = "GPL-3.0-or-later") -> tuple[bool, str]:
    """Mirror of ``server.license_compat_verdict`` (same rules, no network)."""
    src = normalize_spdx(source_license)
    tgt = normalize_spdx(target_license) or "GPL-3.0-OR-LATER"
    shown = str(source_license or "").strip() or "no license"
    if tgt in ("GPL-2.0", "GPL-2.0-ONLY", "GPL-2"):
        return False, "Target runtime is GPL-2.0-only and stays isolated from cross-branch combines."
    if src in NO_LICENSE_SPDX:
        return False, "No license detected -> cannot redistribute combined code; review manually."
    if src in ("GPL-2.0", "GPL-2.0-ONLY", "GPL-2"):
        return False, f"{shown} is GPL-2.0-only (bare GPL-2.0 counts as -only) and is incompatible with GPL-3.0."
    if src.startswith("AGPL"):
        if tgt.startswith("AGPL"):
            return True, f"{shown} may be combined into an AGPL target."
        return False, f"{shown} is AGPL; combining it would force the target to AGPL. Blocked."
    if src in GPL3_COMPATIBLE_SPDX:
        return True, f"{shown} is compatible with {target_license or 'GPL-3.0-or-later'}."
    return False, f"License '{shown}' is not on the GPL-3.0 compatibility allow-list; review manually."


def recipe_candidates(root: Path, override: str | os.PathLike[str] | None = None) -> list[Path]:
    """Paths tried in order: explicit override, $VICEDECK_MEGAFORK_RECIPE, repo copy, ui/ copy."""
    out: list[Path] = []
    for raw in (override, os.environ.get(RECIPE_ENV_VAR)):
        if raw:
            p = Path(raw)
            out.append(p if p.is_absolute() else (root / p))
    out.extend(root / rel for rel in RECIPE_REL_PATHS)
    return out


def load_recipe(root: Path, override: str | os.PathLike[str] | None = None) -> tuple[dict[str, Any], Path]:
    """Load the first existing recipe; raises :class:`RecipeError` with a readable message."""
    explicit = bool(override or os.environ.get(RECIPE_ENV_VAR))
    cands = recipe_candidates(root, override)
    if explicit and not cands[0].is_file():
        raise RecipeError(f"MegaFork recipe override not found: {cands[0]}")
    for path in cands:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise RecipeError(f"Could not read MegaFork recipe {path.name}: {exc}") from exc
        if not isinstance(data, dict):
            raise RecipeError(f"MegaFork recipe {path.name} must be a JSON object.")
        return data, path
    raise RecipeError("No MegaFork recipe found (expected megafork/vicedeck-living.json).")


def _slug(entry: Any) -> str:
    if isinstance(entry, dict):
        return str(entry.get("repo") or "").strip()
    return str(entry or "").strip()


def _tracked_index(tracked_repos: Any) -> dict[str, dict[str, Any]]:
    idx: dict[str, dict[str, Any]] = {}
    for tr in tracked_repos or []:
        if isinstance(tr, dict) and tr.get("repo"):
            idx[str(tr["repo"]).strip().lower()] = tr
    return idx


def _resolve_family(entry: dict[str, Any], tracked: dict[str, dict[str, Any]]) -> tuple[str, str]:
    """Return (family, conflict_detail). Recipe value wins only when config agrees or is silent."""
    own = str(entry.get("family") or "").strip().lower()
    cfg = str((tracked.get(_slug(entry).lower()) or {}).get("family") or "").strip().lower()
    if own and cfg and own != cfg:
        return own, f"recipe says '{own}' but config tracked_repos says '{cfg}'"
    return own or cfg, ""


def _resolve_license(entry: dict[str, Any], tracked: dict[str, dict[str, Any]]) -> str:
    return str(entry.get("license") or (tracked.get(_slug(entry).lower()) or {}).get("license") or "").strip()


def _donor_status(donor: dict[str, Any], stack: dict[str, Any], tracked: dict[str, dict[str, Any]],
                  verdict: Verdict, excluded: set[str], vendor: str = "") -> dict[str, Any]:
    family = str(stack.get("family") or "").lower()
    slug = _slug(donor)
    row: dict[str, Any] = {
        "repo": slug,
        "vendor": str(donor.get("vendor") or "cross"),
        "reason": str(donor.get("reason") or ""),
        "optional": bool(donor.get("optional")),
    }
    fam, conflict = _resolve_family(donor, tracked)
    lic = _resolve_license(donor, tracked)
    row["family"] = fam
    row["license"] = lic
    if slug.lower() in excluded:
        row.update(status="excluded", detail="Listed in this stack's exclude list.")
    elif conflict:
        row.update(status="family_mismatch", detail=conflict)
    elif not fam:
        row.update(status="family_mismatch", detail=f"Unknown code family; only '{family}' repos can merge into this stack.")
    elif fam != family:
        row.update(status="family_mismatch", detail=f"{slug} is '{fam}', not '{family}': unrelated history, combine at runtime level instead.")
    else:
        ok, why = verdict(lic, str(stack.get("target_license") or "GPL-3.0-or-later"))
        if not ok:
            row.update(status="blocked", detail=f"License Firewall: {why}")
        elif vendor and vendor != "cross" and row["vendor"] not in (vendor, "cross"):
            row.update(status="skipped_vendor", detail=f"Vendor '{row['vendor']}' left out of the '{vendor}' profile.")
        else:
            row.update(status="candidate", detail=why)
    return row


def validate_recipe(recipe: Any, tracked_repos: Any = (), verdict: Verdict | None = None) -> dict[str, Any]:
    """Structural + per-donor validation. ``ok`` is False when any error is found."""
    verdict = verdict or license_verdict
    tracked = _tracked_index(tracked_repos)
    errors: list[str] = []
    warnings: list[str] = []
    stacks_out: dict[str, Any] = {}
    if not isinstance(recipe, dict):
        return {"ok": False, "errors": ["Recipe must be a JSON object."], "warnings": [], "stacks": {}}
    if recipe.get("schema") != RECIPE_SCHEMA:
        errors.append(f"Unsupported recipe schema {recipe.get('schema')!r} (expected {RECIPE_SCHEMA}).")
    if not str(recipe.get("version") or "").strip():
        errors.append("Recipe needs a 'version'.")
    stacks = recipe.get("stacks")
    if not isinstance(stacks, list) or not stacks:
        errors.append("Recipe needs a non-empty 'stacks' list.")
        stacks = []
    seen: set[str] = set()
    for i, stack in enumerate(stacks):
        if not isinstance(stack, dict):
            errors.append(f"stacks[{i}] must be an object.")
            continue
        family = str(stack.get("family") or "").strip().lower()
        where = f"stack '{family or i}'"
        if not family:
            errors.append(f"stacks[{i}] is missing 'family'.")
            continue
        if family in seen:
            errors.append(f"Duplicate stack for family '{family}'.")
        seen.add(family)
        if family not in KNOWN_FAMILIES:
            warnings.append(f"{where}: unknown family '{family}'.")
        elif family not in MERGEABLE_FAMILIES:
            errors.append(f"{where}: family '{family}' has no git-mergeable forks.")
        base = stack.get("base")
        if not isinstance(base, dict) or "/" not in _slug(base) and not Path(_slug(base)).exists():
            errors.append(f"{where}: 'base.repo' must be owner/repo (or a local path).")
            base = base if isinstance(base, dict) else {}
        base_fam, base_conflict = _resolve_family({**base, "family": base.get("family") or family}, tracked)
        if base_conflict or (base_fam and base_fam != family):
            errors.append(f"{where}: base {_slug(base)} family mismatch ({base_conflict or base_fam}).")
        tgt = str(stack.get("target_license") or "GPL-3.0-or-later")
        base_ok, base_why = verdict(_resolve_license(base, tracked), tgt)
        if not base_ok:
            errors.append(f"{where}: base blocked by License Firewall: {base_why}")
        donors = stack.get("donors")
        if not isinstance(donors, list):
            errors.append(f"{where}: 'donors' must be a list.")
            donors = []
        excluded = {_slug(e).lower() for e in (stack.get("exclude") or []) if _slug(e)}
        rows: list[dict[str, Any]] = []
        donor_seen: set[str] = set()
        for j, donor in enumerate(donors):
            if not isinstance(donor, dict) or not _slug(donor):
                errors.append(f"{where}: donors[{j}] needs a 'repo'.")
                continue
            key = _slug(donor).lower()
            if key in donor_seen or key == _slug(base).lower():
                errors.append(f"{where}: donor {_slug(donor)} is duplicated or equals the base.")
                continue
            donor_seen.add(key)
            if not str(donor.get("reason") or "").strip():
                warnings.append(f"{where}: donor {_slug(donor)} has no 'reason'.")
            row = _donor_status(donor, stack, tracked, verdict, excluded)
            if row["status"] in ("family_mismatch", "blocked", "excluded"):
                errors.append(f"{where}: donor {row['repo']}: {row['detail']}")
            rows.append(row)
        for key in ("exe_candidates", "launch_template"):
            val = stack.get(key)
            if not isinstance(val, list) or not val or not all(isinstance(v, str) and v for v in val):
                errors.append(f"{where}: '{key}' must be a non-empty list of strings.")
        lt = stack.get("launch_template") or []
        if isinstance(lt, list) and lt and ("{runtime_exe}" not in lt or not any("{game_exe}" in str(t) for t in lt)):
            errors.append(f"{where}: launch_template must contain {{runtime_exe}} and {{game_exe}}.")
        build = stack.get("build")
        if not isinstance(build, dict) or not isinstance(build.get("args"), list):
            errors.append(f"{where}: 'build.args' must be a list.")
        if not str(stack.get("env_prefix") or "").endswith("_"):
            errors.append(f"{where}: 'env_prefix' must end with '_'.")
        refresh = stack.get("refresh") or {}
        if not isinstance(refresh, dict) or str(refresh.get("mode") or "off") not in REFRESH_MODES:
            errors.append(f"{where}: refresh.mode must be one of {sorted(REFRESH_MODES)}.")
        stacks_out[family] = {"base": _slug(base), "donors": rows, "exclude": sorted(excluded)}
    return {"ok": not errors, "errors": errors, "warnings": warnings, "stacks": stacks_out}


def get_stack(recipe: dict[str, Any], family: str) -> dict[str, Any] | None:
    fam = str(family or "").strip().lower()
    return next((s for s in recipe.get("stacks") or [] if isinstance(s, dict) and str(s.get("family") or "").lower() == fam), None)


def stack_plan(recipe: dict[str, Any], family: str, tracked_repos: Any = (), verdict: Verdict | None = None,
               vendor: str = "") -> dict[str, Any]:
    """Split a stack's donors into merge candidates and pre-filtered rows (report order = recipe order)."""
    verdict = verdict or license_verdict
    stack = get_stack(recipe, family)
    if stack is None:
        fams = [str(s.get("family")) for s in recipe.get("stacks") or [] if isinstance(s, dict)]
        return {"ok": False, "error": f"No living stack for family '{family}'. Available: {', '.join(fams) or 'none'}."}
    tracked = _tracked_index(tracked_repos)
    excluded = {_slug(e).lower() for e in (stack.get("exclude") or []) if _slug(e)}
    base = stack.get("base") or {}
    rows = [_donor_status(d, stack, tracked, verdict, excluded, vendor=str(vendor or "").lower())
            for d in stack.get("donors") or [] if isinstance(d, dict) and _slug(d)]
    return {
        "ok": True,
        "family": str(stack.get("family")).lower(),
        "name": str(stack.get("name") or f"ViceDeck Living ({family})"),
        "vendor": str(vendor or stack.get("vendor") or "cross"),
        "base_repo": _slug(base),
        "base_branch": str(base.get("branch") or "auto"),
        "target_license": str(stack.get("target_license") or "GPL-3.0-or-later"),
        "candidates": [r["repo"] for r in rows if r["status"] == "candidate"],
        "rows": rows,
        "stack": stack,
    }


def merge_reports(plan: dict[str, Any], build_report: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Combine pre-filter rows with build_megafork's per-repo report, keeping recipe order."""
    by_repo = {str(r.get("repo") or "").lower(): r for r in build_report or [] if isinstance(r, dict)}
    out: list[dict[str, Any]] = []
    for row in plan.get("rows") or []:
        merged = dict(row)
        hit = by_repo.pop(row["repo"].lower(), None)
        if hit is not None:
            merged["status"] = str(hit.get("status") or merged["status"])
            merged["detail"] = str(hit.get("detail") or merged.get("detail") or "")
        elif merged["status"] == "candidate":
            merged["status"] = "not_run"
        out.append(merged)
    for extra in by_repo.values():
        out.append({"repo": extra.get("repo", ""), "status": extra.get("status", ""), "detail": extra.get("detail", "")})
    return out


def stack_repos(recipe: dict[str, Any]) -> dict[str, set[str]]:
    """family -> lower-cased base + donor slugs (used by the update sensor hook)."""
    out: dict[str, set[str]] = {}
    for stack in recipe.get("stacks") or []:
        if not isinstance(stack, dict):
            continue
        fam = str(stack.get("family") or "").lower()
        repos = {_slug(stack.get("base")).lower()} | {_slug(d).lower() for d in stack.get("donors") or [] if _slug(d)}
        out[fam] = {r for r in repos if r}
    return out
