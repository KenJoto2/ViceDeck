"""ViceDeck MCP server: protocol, tool tiers, token handling and the settings whitelist (no network)."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import vicedeck_mcp as vm  # noqa: E402


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeApi:
    """Stands in for urllib.request.urlopen against ViceDeck's control API."""

    def __init__(self, decision="approved"):
        self.decision = decision  # what the user "clicks" in ViceDeck
        self.requests: dict[str, dict] = {}
        self.calls: list[tuple[str, str, dict, dict]] = []
        self.state = {
            "status": "READY",
            "config": {"active_preset": "a", "presets": {"a": {"label": "A"}, "b": {"label": "B"}}, "fps_cap": 0,
                       "runtimes": [{"id": "rt", "name": "RT"}], "mods": [{"id": "m1", "enabled": True}],
                       "multiplayer": {"mesh_secret": "shh"}},
            "log_tail": [f"line {i}" for i in range(100)],
            "hw": {"gpu_name": "GPU"},
        }

    def __call__(self, req, timeout=0):
        body = json.loads(req.data) if req.data else {}
        path = req.full_url.split("18420", 1)[1]
        self.calls.append((req.get_method(), path, body, dict(req.header_items())))
        if path == "/api/state":
            return FakeResp(json.dumps(self.state).encode())
        if path == "/api/console/approval/request":
            rid = f"r{len(self.requests) + 1}"
            self.requests[rid] = {**body, "id": rid, "status": "pending"}
            return FakeResp(json.dumps({"ok": True, "id": rid}).encode())
        if path.startswith("/api/console/approval?id="):
            rec = self.requests[path.split("=", 1)[1]]
            if rec["status"] == "pending" and self.decision != "pending":
                rec["status"] = self.decision
            return FakeResp(json.dumps({"ok": True, **rec}).encode())
        if path == "/api/console/approval/consume":
            self.requests[body["id"]]["status"] = "done"
            return FakeResp(b'{"ok": true}')
        return FakeResp(json.dumps({"ok": True, "state": {"huge": True}, "echo": body}).encode())


def make(tmp_path, allow=False, decision="approved"):
    (tmp_path / ".vicedeck.session").write_text("tok123", encoding="utf-8")
    api = FakeApi(decision)
    srv = vm.McpServer(vm.ViceDeckClient(tmp_path, 18420, opener=api), allow)
    srv.sleep = lambda _s: None
    srv.approval_wait_s = 0.05
    return srv, api


def rpc(server, method, params=None, mid=1):
    return server.handle({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})


def test_initialize_and_tiers(tmp_path):
    ro, _ = make(tmp_path)
    init = rpc(ro, "initialize", {"protocolVersion": "2024-11-05"})["result"]
    assert init["protocolVersion"] == "2024-11-05"
    assert init["serverInfo"]["name"] == "vicedeck"
    names = {t["name"] for t in rpc(ro, "tools/list")["result"]["tools"]}
    assert "vicedeck_status" in names and "launch_game" not in names and "set_settings" not in names
    rw, _ = make(tmp_path, allow=True)
    tools = {t["name"]: t for t in rpc(rw, "tools/list")["result"]["tools"]}
    assert {"launch_game", "set_preset", "build_megafork", "start_benchmark"} <= set(tools)
    assert tools["vicedeck_status"]["annotations"]["readOnlyHint"] is True
    assert tools["stop_game"]["annotations"]["destructiveHint"] is True


def test_notifications_get_no_reply(tmp_path):
    srv, _ = make(tmp_path)
    assert srv.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_control_tool_hidden_without_consent(tmp_path):
    srv, api = make(tmp_path)
    res = rpc(srv, "tools/call", {"name": "launch_game", "arguments": {}})["result"]
    assert res["isError"] and "Allow game control" in res["content"][0]["text"]
    assert not any(c[1] == "/api/play" for c in api.calls)


def test_status_sends_token_and_redacts(tmp_path):
    srv, api = make(tmp_path)
    res = rpc(srv, "tools/call", {"name": "get_config_summary", "arguments": {}})["result"]
    assert not res["isError"]
    assert "shh" not in res["content"][0]["text"]
    method, path, _body, headers = api.calls[0]
    assert (method, path) == ("GET", "/api/state")
    assert headers.get("X-vicedeck-token") == "tok123"


def test_logs_are_capped(tmp_path):
    srv, _ = make(tmp_path)
    out = json.loads(rpc(srv, "tools/call", {"name": "get_logs", "arguments": {"lines": 3}})["result"]["content"][0]["text"])
    assert out["log_tail"] == ["line 97", "line 98", "line 99"]


def test_settings_whitelist_blocks_update_source(tmp_path):
    srv, api = make(tmp_path, allow=True)
    res = rpc(srv, "tools/call", {"name": "set_settings", "arguments": {"changes": {"launcher_upstream": "evil/repo"}}})["result"]
    assert res["isError"] and "Not allowed" in res["content"][0]["text"]
    assert not any(c[1] == "/api/settings" for c in api.calls)
    res = rpc(srv, "tools/call", {"name": "set_settings", "arguments": {"changes": {"fps_cap": "60", "async_compute": "true"}}})["result"]
    assert not res["isError"]
    sent = next(c[2] for c in api.calls if c[1] == "/api/settings")
    assert sent == {"fps_cap": 60, "async_compute": True}


def test_set_preset_validates_and_trims_state(tmp_path):
    srv, _ = make(tmp_path, allow=True)
    bad = rpc(srv, "tools/call", {"name": "set_preset", "arguments": {"preset_id": "zzz"}})["result"]
    assert bad["isError"] and "Known: a, b" in bad["content"][0]["text"]
    ok = rpc(srv, "tools/call", {"name": "set_preset", "arguments": {"preset_id": "b"}})["result"]
    assert not ok["isError"] and "huge" not in ok["content"][0]["text"]


def test_megafork_defaults_to_dry_run_and_never_auto_builds(tmp_path):
    srv, api = make(tmp_path, allow=True)
    rpc(srv, "tools/call", {"name": "build_megafork", "arguments": {"source_repos": ["a/b", "not a repo; rm -rf"]}})
    body = next(c[2] for c in api.calls if c[1] == "/api/megafork/build")
    assert body["dry_run"] is True and body["auto_build"] is False and body["source_repos"] == ["a/b"]


def test_tool_calls_are_reported_to_console(tmp_path):
    srv, api = make(tmp_path)
    rpc(srv, "tools/call", {"name": "vicedeck_status", "arguments": {}})
    assert any(c[1] == "/api/console/activity" and c[2]["tool"] == "vicedeck_status" for c in api.calls)


def test_missing_token_is_a_tool_error(tmp_path):
    srv = vm.McpServer(vm.ViceDeckClient(tmp_path, 18420, opener=FakeApi()), False)
    res = rpc(srv, "tools/call", {"name": "vicedeck_status", "arguments": {}})["result"]
    assert res["isError"] and "isn't running" in res["content"][0]["text"]


def test_stdio_loop(tmp_path):
    srv, _ = make(tmp_path)
    inp = io.StringIO("\n".join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}),
        "not json",
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "nope"}),
    ]) + "\n")
    out = io.StringIO()
    srv.serve(inp, out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert replies[0] == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert replies[1]["error"]["code"] == -32700
    assert replies[2]["error"]["code"] == -32601


def test_control_waits_for_approval_then_runs_once(tmp_path):
    srv, api = make(tmp_path, allow=True)
    res = rpc(srv, "tools/call", {"name": "launch_game", "arguments": {}})["result"]
    assert not res["isError"]
    paths = [c[1] for c in api.calls]
    assert paths.index("/api/console/approval/request") < paths.index("/api/console/approval/consume") < paths.index("/api/play")
    assert api.requests["r1"]["summary"].startswith("Press PLAY")


def test_denied_action_never_runs(tmp_path):
    srv, api = make(tmp_path, allow=True, decision="denied")
    res = rpc(srv, "tools/call", {"name": "set_preset", "arguments": {"preset_id": "b"}})["result"]
    assert res["isError"] and "declined" in res["content"][0]["text"]
    assert not any(c[1] == "/api/settings" for c in api.calls)


def test_pending_then_wait_for_approval(tmp_path):
    srv, api = make(tmp_path, allow=True, decision="pending")
    res = rpc(srv, "tools/call", {"name": "start_benchmark", "arguments": {"duration_s": 60}})["result"]
    assert not res["isError"] and "wait_for_approval" in res["content"][0]["text"]
    assert not any(c[1] == "/api/bench/start" for c in api.calls)
    api.decision = "approved"
    res = rpc(srv, "tools/call", {"name": "wait_for_approval", "arguments": {"request_id": "r1"}})["result"]
    assert not res["isError"]
    bench = [c for c in api.calls if c[1] == "/api/bench/start"]
    assert len(bench) == 1 and bench[0][2]["duration_s"] == 60


def test_invalid_requests_fail_before_bothering_the_user(tmp_path):
    srv, api = make(tmp_path, allow=True)
    rpc(srv, "tools/call", {"name": "set_preset", "arguments": {"preset_id": "zzz"}})
    rpc(srv, "tools/call", {"name": "set_settings", "arguments": {"changes": {"launcher_upstream": "x/y"}}})
    assert not api.requests


def test_goals_do_not_need_approval(tmp_path):
    srv, api = make(tmp_path, allow=True, decision="pending")
    res = rpc(srv, "tools/call", {"name": "set_goal", "arguments": {"text": "60 fps"}})["result"]
    assert not res["isError"] and not api.requests
