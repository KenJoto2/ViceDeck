"""Living ViceDeck MegaFork recipe + repo intel: data integrity, validation, and an API end-to-end run."""
from __future__ import annotations

import ast
import copy
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import megafork_recipe as mr

REPO_ROOT = Path(__file__).resolve().parent.parent
RECIPE = REPO_ROOT / "megafork" / "vicedeck-living.json"
RECIPE_UI = REPO_ROOT / "ui" / "megafork" / "vicedeck-living.json"
INTEL = REPO_ROOT / "app" / "repo_intel.json"
INTEL_UI = REPO_ROOT / "ui" / "repo_intel.json"
CONFIG = REPO_ROOT / "app" / "config.example.json"
CONFIG_UI = REPO_ROOT / "ui" / "config.example.json"


def _config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def _recipe() -> dict:
    return json.loads(RECIPE.read_text(encoding="utf-8"))


# --- shipped data ---------------------------------------------------------------------------

def test_ui_copies_are_byte_identical():
    assert RECIPE.read_bytes() == RECIPE_UI.read_bytes(), "copy megafork/vicedeck-living.json to ui/megafork/"
    assert INTEL.read_bytes() == INTEL_UI.read_bytes(), "copy app/repo_intel.json to ui/repo_intel.json"
    assert CONFIG.read_bytes() == CONFIG_UI.read_bytes(), "copy app/config.example.json to ui/config.example.json"


def test_shipped_recipe_is_valid_against_config():
    res = mr.validate_recipe(_recipe(), _config()["tracked_repos"])
    assert res["ok"], res["errors"]
    assert set(res["stacks"]) == {"victory", "leonida"}


def test_every_donor_is_same_family_and_license_compatible():
    tracked = {t["repo"].lower(): t for t in _config()["tracked_repos"]}
    for stack in _recipe()["stacks"]:
        fam = stack["family"]
        base = stack["base"]["repo"].lower()
        assert tracked[base]["family"] == fam
        for donor in stack["donors"]:
            entry = tracked.get(donor["repo"].lower())
            assert entry is not None, f"{donor['repo']} should be a tracked repo"
            assert entry["family"] == fam, donor["repo"]
            assert mr.license_verdict(donor.get("license") or entry["license"], stack["target_license"])[0], donor["repo"]
            assert donor.get("reason"), donor["repo"]
            assert donor.get("vendor") in ("nvidia", "amd", "cross")
        excluded = {e["repo"].lower() for e in stack["exclude"]}
        assert not excluded & {d["repo"].lower() for d in stack["donors"]}


def test_recipe_runtime_fields_match_base_runtime():
    runtimes = {str(r.get("upstream", "")).lower(): r for r in _config()["runtimes"]}
    victory = mr.get_stack(_recipe(), "victory")
    rt = runtimes["marvisak/victory"]
    assert victory["launch_template"] == rt["launch_template"]
    assert victory["env_prefix"] == rt["env_prefix"]
    assert victory["display_flags"] is rt["display_flags"] is False


def test_license_allow_list_matches_server():
    tree = ast.parse((REPO_ROOT / "app" / "server.py").read_text(encoding="utf-8"))
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ("_GPL3_COMPATIBLE_SPDX", "_NO_LICENSE_SPDX"):
            call = node.value
            assert isinstance(call, ast.Call)
            found[node.targets[0].id] = frozenset(ast.literal_eval(call.args[0]))
    assert found["_GPL3_COMPATIBLE_SPDX"] == mr.GPL3_COMPATIBLE_SPDX
    assert found["_NO_LICENSE_SPDX"] == mr.NO_LICENSE_SPDX


def test_repo_intel_covers_tracked_repos_with_sources():
    intel = json.loads(INTEL.read_text(encoding="utf-8"))
    assert intel["fetched_at"]
    by_repo = {r["repo"].lower(): r for r in intel["repos"]}
    for tr in _config()["tracked_repos"]:
        entry = by_repo.get(tr["repo"].lower())
        assert entry is not None, tr["repo"]
        if not entry["reachable"]:
            assert entry.get("unreachable_detail")
            continue
        for field in ("gist", "family", "license", "build", "binaries", "env_vars", "cli", "lineage", "history"):
            assert field in entry, (tr["repo"], field)
            assert isinstance(entry[field].get("source"), list), (tr["repo"], field)
        assert entry["gist"]["source"], tr["repo"]
        # Config must agree with the researched family/license wherever research reached the repo.
        assert entry["family"]["value"] == tr["family"], tr["repo"]
        assert entry["license"]["value"] == tr["license"], tr["repo"]


# --- validation logic -----------------------------------------------------------------------

def test_validation_flags_family_license_and_structure_problems():
    recipe = _recipe()
    bad = copy.deepcopy(recipe)
    victory = mr.get_stack(bad, "victory")
    victory["donors"].append({"repo": "stellarr-studio/kelvaroq", "vendor": "cross", "reason": "wrong family"})
    victory["donors"].append({"repo": "someone/gpl2-fork", "family": "victory", "license": "GPL-2.0-only", "reason": "x"})
    victory["donors"].append({"repo": "ToLIManl/VIctory-Hydra", "reason": "excluded"})
    victory["launch_template"] = ["{runtime_exe}"]
    bad["schema"] = 99
    res = mr.validate_recipe(bad, _config()["tracked_repos"])
    assert not res["ok"]
    rows = {r["repo"]: r["status"] for r in res["stacks"]["victory"]["donors"]}
    assert rows["stellarr-studio/kelvaroq"] == "family_mismatch"
    assert rows["someone/gpl2-fork"] == "blocked"
    assert rows["ToLIManl/VIctory-Hydra"] == "excluded"
    joined = "\n".join(res["errors"])
    assert "schema" in joined and "launch_template" in joined


def test_recipe_family_disagreeing_with_config_is_a_mismatch():
    recipe = copy.deepcopy(_recipe())
    mr.get_stack(recipe, "victory")["donors"][0]["family"] = "leonida"
    res = mr.validate_recipe(recipe, _config()["tracked_repos"])
    assert res["stacks"]["victory"]["donors"][0]["status"] == "family_mismatch"


def test_independent_family_stack_is_rejected():
    recipe = copy.deepcopy(_recipe())
    recipe["stacks"].append({**copy.deepcopy(mr.get_stack(recipe, "victory")), "family": "independent", "donors": [], "exclude": [],
                             "base": {"repo": "stellarr-studio/kelvaroq", "license": "GPL-3.0-or-later"}})
    res = mr.validate_recipe(recipe, _config()["tracked_repos"])
    assert any("no git-mergeable" in e for e in res["errors"])


def test_stack_plan_vendor_filter_and_merge_report_order():
    plan = mr.stack_plan(_recipe(), "victory", _config()["tracked_repos"], vendor="amd")
    assert plan["ok"] and plan["base_repo"] == "Marvisak/VIctory"
    statuses = {r["repo"]: r["status"] for r in plan["rows"]}
    assert statuses["trustno1-coder/VIctory-NVIDIA"] == "skipped_vendor"
    assert statuses["fxceless/victory-fork"] == "candidate"
    assert "DexNom/VIctory" in plan["candidates"]
    report = [{"repo": "DexNom/VIctory", "status": "unrelated", "detail": "no common history"},
              {"repo": "fxceless/victory-fork", "status": "merged", "detail": "ok"}]
    merged = mr.merge_reports(plan, report)
    assert [r["repo"] for r in merged] == [r["repo"] for r in plan["rows"]]
    by = {r["repo"]: r["status"] for r in merged}
    assert by["DexNom/VIctory"] == "unrelated" and by["fxceless/victory-fork"] == "merged"
    assert by["DoubleGhosty/cool_fox"] == "not_run"
    assert mr.stack_plan(_recipe(), "nope")["ok"] is False


def test_load_recipe_override_and_errors(tmp_path, monkeypatch):
    data, path = mr.load_recipe(REPO_ROOT)
    assert path == RECIPE and data["id"] == "vicedeck-living"
    alt = tmp_path / "alt.json"
    alt.write_text(json.dumps({"schema": 1, "version": "t", "stacks": []}), encoding="utf-8")
    monkeypatch.setenv(mr.RECIPE_ENV_VAR, str(alt))
    assert mr.load_recipe(REPO_ROOT)[1] == alt
    monkeypatch.setenv(mr.RECIPE_ENV_VAR, str(tmp_path / "missing.json"))
    with pytest.raises(mr.RecipeError):
        mr.load_recipe(REPO_ROOT)
    monkeypatch.delenv(mr.RECIPE_ENV_VAR)
    (tmp_path / "megafork").mkdir()
    (tmp_path / "megafork" / "vicedeck-living.json").write_text("[1]", encoding="utf-8")
    with pytest.raises(mr.RecipeError):
        mr.load_recipe(tmp_path)


def test_license_verdict_mirror():
    assert mr.license_verdict("GPL-3.0-or-later")[0]
    assert mr.license_verdict("MIT")[0]
    assert not mr.license_verdict("GPL-2.0-only")[0]
    assert not mr.license_verdict("GPL-3.0-or-later AND GPL-2.0-only")[0]
    assert not mr.license_verdict("")[0]
    assert not mr.license_verdict("AGPL-3.0")[0]


# --- end to end through the live API with local bare repos ----------------------------------

GPL3_TEXT = "GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n"


def _git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout


def _make_repo(work: Path, name: str, files: dict[str, str], clone_from: Path | None = None) -> Path:
    src = work / f"{name}-src"
    if clone_from is not None:
        _git(work, "clone", "-q", str(clone_from), str(src))
    else:
        src.mkdir()
        _git(src, "init", "-q", "-b", "main")
    for rel, text in files.items():
        (src / rel).write_text(text, encoding="utf-8")
    _git(src, "add", "-A")
    _git(src, "commit", "-q", "-m", f"{name} commit")
    bare = work / f"{name}.git"
    _git(work, "clone", "-q", "--bare", str(src), str(bare))
    return bare


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_living_megafork_api_end_to_end(tmp_path):
    work = tmp_path / "repos"
    work.mkdir()
    base = _make_repo(work, "base", {"LICENSE": GPL3_TEXT, "Cargo.toml": "[workspace]\n", "core.txt": "base\n"})
    donor_a = _make_repo(work, "donor-a", {"a.txt": "nvidia tune\n"}, clone_from=base)
    donor_b = _make_repo(work, "donor-b", {"b.txt": "amd tune\n"}, clone_from=base)
    unrelated = _make_repo(work, "unrelated", {"LICENSE": GPL3_TEXT, "other.txt": "separate codebase\n"})
    recipe = {
        "schema": 1, "id": "e2e", "version": "test", "stacks": [{
            "family": "victory", "name": "E2E Living", "vendor": "cross", "target_license": "GPL-3.0-or-later",
            "base": {"repo": str(base), "license": "GPL-3.0-or-later", "reason": "base"},
            "donors": [
                {"repo": str(donor_a), "family": "victory", "vendor": "nvidia", "license": "GPL-3.0-or-later", "reason": "related A"},
                {"repo": str(donor_b), "family": "victory", "vendor": "amd", "license": "GPL-3.0-or-later", "reason": "related B"},
                {"repo": str(unrelated), "family": "victory", "vendor": "cross", "license": "GPL-3.0-or-later", "reason": "claims victory, no shared history"},
                {"repo": "someone/gpl2-only", "family": "victory", "vendor": "cross", "license": "GPL-2.0-only", "reason": "license blocked"},
            ],
            "exclude": [], "build": {"tool": "cargo", "args": ["--release"]},
            "exe_candidates": ["target/release/victory.exe"],
            "launch_template": ["{runtime_exe}", "run", "--console", "{console_profile}", "--execute", "{game_exe}"],
            "display_flags": False, "env_prefix": "VICTORY_", "refresh": {"mode": "dry_run_notify"},
        }],
    }
    recipe_path = tmp_path / "recipe.json"
    recipe_path.write_text(json.dumps(recipe), encoding="utf-8")

    install = tmp_path / "install"
    for sub in ("app", "ui", "megafork"):
        shutil.copytree(REPO_ROOT / sub, install / sub, ignore=shutil.ignore_patterns("__pycache__"))
    port = _free_port()
    env = {**os.environ, "VICEDECK_NO_AUTO_UPDATE_POLL": "1", "VICEDECK_MEGAFORK_RECIPE": str(recipe_path), "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.Popen([sys.executable, str(install / "app" / "server.py"), "--port", str(port)], cwd=install, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base_url = f"http://127.0.0.1:{port}"

    def call(path: str, body: dict | None = None) -> tuple[int, dict]:
        token = (install / ".vicedeck.session").read_text(encoding="utf-8").strip()
        req = urllib.request.Request(base_url + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-ViceDeck-Token": token, "Content-Type": "application/json"},
                                     method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as he:
            return he.code, json.loads(he.read())

    try:
        deadline = time.time() + 45
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(base_url + "/api/health", timeout=2):
                    break
            except Exception:
                time.sleep(0.3)
        else:
            pytest.fail("server did not start")

        code, rec = call("/api/megafork/recipe")
        assert code == 200 and rec["recipe"]["id"] == "e2e"

        code, dry = call("/api/megafork/living", {"family": "victory", "dry_run": True})
        assert code == 200, dry
        st = {Path(d["repo"]).name: d["status"] for d in dry["donors"]}
        assert st == {"donor-a.git": "ready", "donor-b.git": "ready", "unrelated.git": "ready", "gpl2-only": "blocked"}

        code, res = call("/api/megafork/living", {"family": "victory", "dry_run": False})
        assert code == 200, res
        st = {Path(d["repo"]).name: d["status"] for d in res["donors"]}
        assert st == {"donor-a.git": "merged", "donor-b.git": "merged", "unrelated.git": "unrelated", "gpl2-only": "blocked"}
        assert res["counts"] == {"merged": 2, "unrelated": 1, "blocked": 1}
        repo_dir = install / "workspace" / "runtimes" / "e2e-living"
        assert (repo_dir / "a.txt").is_file() and (repo_dir / "b.txt").is_file() and not (repo_dir / "other.txt").exists()

        code, rec = call("/api/megafork/recipe")
        assert rec["last"]["victory"]["counts"]["merged"] == 2
        cfg = json.loads((install / "config.json").read_text(encoding="utf-8"))
        rt = next(r for r in cfg["runtimes"] if r["id"] == res["runtime_id"])
        assert rt["family"] == "victory" and rt["display_flags"] is False and rt["living_recipe"]["version"] == "test"

        code, s = call("/api/megafork/living/settings", {"auto_refresh": True})
        assert code == 200 and s["settings"]["auto_refresh"] is True
        code, bad = call("/api/megafork/living", {"family": "independent", "dry_run": True})
        assert code == 400 and "No living stack" in bad["error"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
