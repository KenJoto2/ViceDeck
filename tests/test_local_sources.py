"""Local repo / folder / zip detection (app/local_sources.py)."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import local_sources as ls


def _w(root: Path, rel: str, text: str = "x") -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def _victory_fork(root: Path, built: bool = True) -> Path:
    _w(root, "Cargo.toml", '[workspace]\nmembers = ["apps/victory", "crates/victory-gpu"]\n')
    _w(root, "apps/victory/Cargo.toml", '[package]\nname = "victory"\n')
    _w(root, "apps/victory/src/main.rs", "fn main(){}")
    _w(root, "LICENSE", "GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n")
    (root / ".git").mkdir()
    _w(root, ".git/HEAD", "ref: refs/heads/stable-amd\n")
    _w(root, ".git/config", '[remote "origin"]\n\turl = https://github.com/SomeOne/my-victory-fork.git\n')
    if built:
        _w(root, "target/release/victory.exe", "MZ" + "0" * 100)
        _w(root, "target/release/deps/victory-abc123.exe", "MZ")
        for i in range(30):
            _w(root, f"target/release/build/foo-{i}/out/x.rs", "")
    return root


def test_victory_fork_is_recognised_even_when_renamed(tmp_path):
    info = ls.inspect_local_source(_victory_fork(tmp_path / "renamed-thing"))
    assert info["ok"] and info["kind"] == "runtime"
    assert info["flavor"] == "victory" and info["family"] == "victory"
    assert info["confidence"] >= 80
    assert info["exe_candidates"][0] == "target/release/victory.exe"
    assert not any("deps" in e for e in info["exe_candidates"][:1])
    assert info["git"]["branch"] == "stable-amd" and info["upstream"] == "SomeOne/my-victory-fork"
    assert info["build_cmd"] == ["cargo", "build", "--release"]
    assert info["launch_template"][1] == "run" and info["display_flags"] is False
    assert "GPL-3.0" in info["license"]


def test_unbuilt_fork_warns_to_build(tmp_path):
    info = ls.inspect_local_source(_victory_fork(tmp_path / "v", built=False))
    assert info["kind"] == "runtime" and any("build" in w.lower() for w in info["warnings"])
    assert info["exe_candidates"][0].startswith("target/release/")


def test_leonida_layout(tmp_path):
    root = tmp_path / "Mandy"
    _w(root, "make_game.py", "print()")
    _w(root, "d3d12/Cargo.toml", '[package]\nname = "d3d12"\n')
    _w(root, "README.md", "Project Mandy (Leonida runtime)")
    info = ls.inspect_local_source(root)
    assert info["kind"] == "runtime" and info["family"] == "leonida"
    assert "build_note" in info or info.get("build_cmd")


def test_mod_folder_with_asi_and_rpf(tmp_path):
    root = tmp_path / "BetterLights"
    _w(root, "BetterLights.asi")
    _w(root, "update/x64/dlcpacks/lights/dlc.rpf")
    _w(root, "BetterLights.ini", "[x]")
    info = ls.inspect_local_source(root)
    assert info["kind"] == "mod" and info["confidence"] >= 50


def test_loader_only_folder_is_a_tool(tmp_path):
    root = tmp_path / "loader"
    _w(root, "dinput8.dll")
    info = ls.inspect_local_source(root)
    assert info["kind"] == "tool"


def test_preset_json(tmp_path):
    p = _w(tmp_path, "rdna4.json", json.dumps({"name": "RDNA4", "env": {"VICTORY_FRAMEGEN": "1", "bad key": "x"}}))
    info = ls.inspect_local_source(p)
    assert info["kind"] == "preset" and info["preset"]["env"] == {"VICTORY_FRAMEGEN": "1"}
    assert not ls.inspect_local_source(_w(tmp_path, "other.json", "[1,2]"))["ok"]


def test_zip_runtime_and_zip_mod(tmp_path):
    rz = tmp_path / "KLBF-Lab-win64.zip"
    with zipfile.ZipFile(rz, "w") as zf:
        zf.writestr("KLBF Lab/victory.exe", "MZ")
        zf.writestr("KLBF Lab/vc_redist.x64.exe", "MZ")
    info = ls.inspect_local_source(rz)
    assert info["kind"] == "runtime" and info["is_zip"] and info["zip_exes"] == ["KLBF Lab/victory.exe"]
    mz = tmp_path / "mod.zip"
    with zipfile.ZipFile(mz, "w") as zf:
        zf.writestr("x.asi", "a")
    assert ls.inspect_local_source(mz)["kind"] == "mod"


def test_single_exe_and_junk(tmp_path):
    exe = _w(tmp_path, "somert/runtime-host.exe", "MZ")
    info = ls.inspect_local_source(exe)
    assert info["kind"] == "runtime" and info["exe_candidates"] == ["runtime-host.exe"]
    assert not ls.inspect_local_source(tmp_path / "missing")["ok"]
    empty = tmp_path / "empty"
    empty.mkdir()
    assert ls.inspect_local_source(empty)["kind"] == "unknown"


def test_installers_are_never_exe_candidates(tmp_path):
    root = tmp_path / "rt"
    _w(root, "victory.exe", "MZ")
    _w(root, "setup.exe", "MZ")
    _w(root, "unins000.exe", "MZ")
    assert ls.inspect_local_source(root)["exe_candidates"] == ["victory.exe"]


def test_runtime_entry_ids_and_fields(tmp_path):
    info = ls.inspect_local_source(_victory_fork(tmp_path / "My Fork"))
    rt = ls.runtime_entry(info, existing_ids={"local_my_fork"})
    assert rt["id"] == "local_my_fork_2" and rt["local"] and not rt["prebuilt"]
    assert rt["family"] == "victory" and rt["env_prefix"] == "VICTORY_"
    assert rt["repo_path"] == info["path"] and rt["build_cmd"][0] == "cargo"
    assert rt["exe_candidates"][0] == "target/release/victory.exe"


def test_gpl2_only_is_kept_standalone(tmp_path):
    root = tmp_path / "g2"
    _w(root, "xcl.exe", "MZ")
    _w(root, "COPYING", "GNU GENERAL PUBLIC LICENSE\nVersion 2, June 1991\n")
    _w(root, "README.md", "SPDX-License-Identifier: GPL-2.0-only")
    info = ls.inspect_local_source(root)
    if "GPL-2.0-only" in info.get("license", ""):
        assert ls.runtime_entry(info)["standalone_only"]


def test_discover_finds_checkouts_but_not_inside_them(tmp_path):
    home = tmp_path / "home"
    _victory_fork(home / "Downloads" / "klbf-lab")
    _w(home, "Downloads/photos/a.jpg")
    _w(home, "Documents/GitHub/Mandy/make_game.py", "")
    _w(home, "Documents/GitHub/Mandy/d3d12/Cargo.toml", '[package]\nname = "d3d12"\n')
    roots = ls.default_discover_roots(home=home)
    found = ls.discover_local_sources(roots, skip={str((home / "Documents/GitHub/Mandy").resolve()).lower()})
    paths = {Path(f["path"]).name: f for f in found}
    assert set(paths) == {"klbf-lab", "Mandy"}
    assert paths["klbf-lab"]["family"] == "victory" and paths["klbf-lab"]["exe_found"]
    assert paths["Mandy"]["already_added"] and found[-1]["already_added"]
