"""Claude bridge: Desktop config writes, goals, inbox, CLI resolution and the headless Claude Code harness."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import mcp_bridge as mb  # noqa: E402

FAKE_CLAUDE = r'''
import json, sys
prompt = sys.stdin.read()
argv = sys.argv[1:]
open(sys.argv[0] + ".args.json", "w").write(json.dumps({"argv": argv, "prompt": prompt}))
print(json.dumps({"type": "system", "subtype": "init", "session_id": "sess-1", "tools": ["Read", "mcp__vicedeck__vicedeck_status"]}))
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__vicedeck__vicedeck_status", "input": {}},
                                                              {"type": "tool_use", "name": "Edit", "input": {"file_path": "x.py"}}]}}))
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "All good: 60 fps."}]}}))
print(json.dumps({"type": "result", "subtype": "success", "session_id": "sess-1", "num_turns": 2, "total_cost_usd": 0.01, "result": "All good"}))
'''


def make(tmp_path, claude_cmd=None, desktop=None):
    root = tmp_path / "vd"
    (root / "app").mkdir(parents=True)
    return mb.Bridge(root, 18420, sys.executable, claude_cmd=claude_cmd if claude_cmd is not None else [],
                     desktop_paths=desktop if desktop is not None else [tmp_path / "Claude" / "claude_desktop_config.json"])


def test_connect_desktop_keeps_other_servers_and_backs_up(tmp_path):
    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}), encoding="utf-8")
    b = make(tmp_path)
    code, res = b.handle("POST", "/api/mcp/connect", body={"target": "desktop", "allow_control": True})
    assert code == 200 and res["ok"] and res["backups"]
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["theme"] == "dark" and "other" in data["mcpServers"]
    entry = data["mcpServers"]["vicedeck"]
    assert entry["args"][0].endswith("vicedeck_mcp.py") and "--allow-control" in entry["args"] and "18420" in entry["args"]
    st = b.handle("GET", "/api/mcp/status")[1]
    assert st["desktop"]["connected"] and st["settings"]["allow_control"]
    b.handle("POST", "/api/mcp/disconnect", body={"target": "desktop"})
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert "vicedeck" not in data["mcpServers"] and "other" in data["mcpServers"]


def test_connect_refuses_to_clobber_invalid_json(tmp_path):
    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    cfg.parent.mkdir()
    cfg.write_text("{ broken", encoding="utf-8")
    code, res = make(tmp_path).handle("POST", "/api/mcp/connect", body={"target": "desktop"})
    assert code == 409 and not res["ok"]
    assert cfg.read_text(encoding="utf-8") == "{ broken"


def test_read_only_connect_has_no_control_flag(tmp_path):
    b = make(tmp_path)
    b.handle("POST", "/api/mcp/connect", body={"target": "desktop", "allow_control": False})
    data = json.loads((tmp_path / "Claude" / "claude_desktop_config.json").read_text(encoding="utf-8"))
    assert "--allow-control" not in data["mcpServers"]["vicedeck"]["args"]


def test_connect_code_without_cli_returns_manual_command(tmp_path):
    code, res = make(tmp_path).handle("POST", "/api/mcp/connect", body={"target": "code"})
    assert code == 200 and res["manual"] and res["command"].startswith("claude mcp add --scope user vicedeck -- ")


def test_goals_lifecycle(tmp_path):
    b = make(tmp_path)
    code, res = b.handle("POST", "/api/console/goals", body={"action": "set", "text": "60 fps", "target_fps": "60"})
    assert code == 200 and res["goals"][0]["target_fps"] == 60
    gid = res["goals"][0]["id"]
    res = b.handle("POST", "/api/console/goals", body={"action": "done", "id": gid, "note": "bench avg 63"})[1]
    assert res["goals"][0]["status"] == "done"
    assert b.handle("POST", "/api/console/goals", body={"action": "done", "id": "nope"})[0] == 404
    assert b.handle("POST", "/api/console/goals", body={"action": "set", "text": ""})[0] == 400
    b.handle("POST", "/api/console/goals", body={"action": "remove", "id": gid})
    assert b.handle("GET", "/api/console/goals")[1]["goals"] == []


def test_desktop_inbox_and_poll(tmp_path):
    b = make(tmp_path)
    code, res = b.handle("POST", "/api/console/send", body={"text": "hi desktop", "target": "desktop"})
    assert code == 200 and res["queued"]
    msgs = b.handle("POST", "/api/console/inbox", body={"consume": True})[1]["messages"]
    assert [m["text"] for m in msgs] == ["hi desktop"]
    assert b.handle("POST", "/api/console/inbox", body={"consume": True})[1]["messages"] == []
    b.handle("POST", "/api/console/activity", body={"tool": "set_preset", "ok": True, "args": {"preset_id": "x"}})
    entries = b.handle("GET", "/api/console/poll", {"since": ["0"]})[1]["entries"]
    assert [e["role"] for e in entries] == ["user", "activity"]
    # console survives a restart
    b2 = mb.Bridge(b.root, 18420, sys.executable, claude_cmd=[], desktop_paths=[])
    assert b2.handle("GET", "/api/console/poll", {"since": ["0"]})[1]["seq"] == 2


def test_harness_without_cli_explains(tmp_path):
    code, res = make(tmp_path).handle("POST", "/api/console/send", body={"text": "hi", "target": "harness"})
    assert code == 400 and "Claude Code isn't installed" in res["error"]


def test_harness_runs_cli_with_prompt_on_stdin(tmp_path):
    fake = tmp_path / "fake_claude.py"
    fake.write_text(FAKE_CLAUDE, encoding="utf-8")
    b = make(tmp_path, claude_cmd=[sys.executable, str(fake)])
    b.handle("POST", "/api/console/goals", body={"action": "set", "text": "Steady 60"})
    code, res = b.handle("POST", "/api/console/send", body={"text": "make it fast & \"safe\" | rm", "target": "harness"})
    assert code == 200, res
    for _ in range(100):
        if not b.poll(0)["running"] and any(e["role"] == "done" for e in b.entries):
            break
        time.sleep(0.05)
    got = json.loads((tmp_path / "fake_claude.py.args.json").read_text(encoding="utf-8"))
    argv = got["argv"]
    assert "make it fast" not in " ".join(argv)  # user text never on the command line
    assert "Steady 60" in got["prompt"] and got["prompt"].endswith('make it fast & "safe" | rm')
    assert "--strict-mcp-config" in argv and "mcp__vicedeck" in argv
    assert "Edit" in argv[argv.index("--disallowedTools"):]  # edits off by default
    roles = [(e["role"], e["text"]) for e in b.entries]
    assert ("assistant", "All good: 60 fps.") in roles
    assert ("tool", "Edit") in roles and not any(r == "tool" and "vicedeck_status" in t for r, t in roles)
    assert b.settings()["session_id"] == "sess-1"
    # next message resumes the same conversation
    b.handle("POST", "/api/console/send", body={"text": "again", "target": "harness"})
    for _ in range(100):
        if not b.poll(0)["running"]:
            break
        time.sleep(0.05)
    time.sleep(0.1)
    argv2 = json.loads((tmp_path / "fake_claude.py.args.json").read_text(encoding="utf-8"))["argv"]
    assert argv2[argv2.index("--resume") + 1] == "sess-1"


def test_code_edits_need_existing_folder(tmp_path):
    b = make(tmp_path, claude_cmd=[sys.executable, "-c", "pass"])
    assert b.handle("POST", "/api/mcp/settings", body={"code_dir": str(tmp_path / "missing")})[0] == 400
    b.handle("POST", "/api/mcp/settings", body={"allow_code_edits": True, "code_dir": str(tmp_path)})
    argv, cwd = b.harness_argv(b.settings())
    assert cwd == str(tmp_path) and "Edit" in argv[argv.index("--allowedTools"):argv.index("--disallowedTools")]


def test_resolve_cli_never_returns_a_batch_shim(tmp_path):
    shim = tmp_path / "npm" / "claude.cmd"
    shim.parent.mkdir()
    shim.write_text("@echo off", encoding="utf-8")
    which = {"claude": str(shim), "node": None}.get
    assert mb.resolve_claude_cli(which, home=tmp_path, platform="win32") == []
    cli = shim.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("", encoding="utf-8")
    node = str(tmp_path / "node.exe")
    which = {"claude": str(shim), "node": node}.get
    assert mb.resolve_claude_cli(which, home=tmp_path, platform="win32") == [node, str(cli)]


def test_desktop_paths_per_os(tmp_path):
    win = mb.desktop_config_candidates({"APPDATA": str(tmp_path / "Roaming"), "LOCALAPPDATA": str(tmp_path / "Local")}, tmp_path, "win32")
    assert win[0] == tmp_path / "Roaming" / "Claude" / "claude_desktop_config.json"
    mac = mb.desktop_config_candidates({}, tmp_path, "darwin")
    assert mac == [tmp_path / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"]


def test_unknown_paths_are_not_ours(tmp_path):
    assert make(tmp_path).handle("GET", "/api/state") is None


def test_approval_flow(tmp_path):
    b = make(tmp_path)
    code, res = b.handle("POST", "/api/console/approval/request", body={"tool": "launch_game", "summary": "Press PLAY", "args": {}})
    aid = res["id"]
    assert b.handle("GET", "/api/console/approvals")[1]["pending"][0]["summary"] == "Press PLAY"
    assert b.poll(0)["pending_approvals"][0]["id"] == aid
    assert b.handle("POST", "/api/console/approval/consume", body={"id": aid})[0] == 409  # not approved yet
    assert b.handle("POST", "/api/console/approval/decide", body={"id": aid, "approve": True})[1]["status"] == "approved"
    assert b.handle("POST", "/api/console/approval/decide", body={"id": aid, "approve": False})[0] == 409  # decided once
    assert b.handle("POST", "/api/console/approval/consume", body={"id": aid})[0] == 200
    assert b.handle("POST", "/api/console/approval/consume", body={"id": aid})[0] == 409  # one click, one action
    assert b.handle("GET", "/api/console/approval", {"id": [aid]})[1]["status"] == "done"
    assert [e.get("status") for e in b.entries if e["role"] == "approval"] == ["pending", "approved"]


def test_approvals_expire_and_are_capped(tmp_path):
    b = make(tmp_path)
    aid = b.handle("POST", "/api/console/approval/request", body={"tool": "stop_game"})[1]["id"]
    b.approvals[aid]["created_ts"] -= mb.APPROVAL_TTL_S + 1
    assert b.handle("GET", "/api/console/approval", {"id": [aid]})[1]["status"] == "expired"
    for _ in range(mb.MAX_PENDING_APPROVALS):
        b.handle("POST", "/api/console/approval/request", body={"tool": "launch_game"})
    assert b.handle("POST", "/api/console/approval/request", body={"tool": "launch_game"})[0] == 429
