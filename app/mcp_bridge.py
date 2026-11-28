"""Claude bridge for ViceDeck: one-click MCP connect for Claude Desktop / Claude Code, and the in-app Claude Console.

Standard library only, no imports from ``server.py``. ``server.py`` creates one ``Bridge`` and forwards
``/api/mcp/*`` and ``/api/console/*`` to ``Bridge.handle``; those routes inherit the session-token guard.

- **Connect:** writes a ``vicedeck`` entry into Claude Desktop's ``claude_desktop_config.json`` (backed up first,
  other servers kept) or registers it with ``claude mcp add --scope user``. The entry starts ``app/vicedeck_mcp.py``,
  which talks to ViceDeck over 127.0.0.1 with the session token. Nothing listens on the network.
- **Console:** a prompt area in Dev -> Claude Console. Messages go either to a headless Claude Code run
  (``claude -p`` with only the ViceDeck MCP server, streamed back into the console) or to an inbox that Claude Desktop
  reads with the ``read_console_inbox`` tool. Every MCP tool call is shown in the console's activity feed.
- **Goals:** what the user wants from their setup (``steady 60 fps``...), shared by both paths.

All state lives under ``workspace/user/claude/`` (protected from updates). The prompt is sent to Claude Code on
stdin, never on a command line, and ``.cmd``/``.bat`` shims are never executed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Callable

SERVER_KEY = "vicedeck"
MAX_ENTRIES = 600
MAX_PROMPT = 16_000
MAX_GOALS = 20
APPROVAL_TTL_S = 15 * 60
MAX_PENDING_APPROVALS = 10
HARNESS_MAX_TURNS = 40
HARNESS_TIMEOUT_S = 30 * 60
CODE_EDIT_TOOLS = ["Read", "Glob", "Grep", "Edit", "Write", "Bash(python -m pytest:*)", "Bash(ruff check:*)",
                   "Bash(git status:*)", "Bash(git diff:*)"]
ALWAYS_DENIED = ["WebFetch", "WebSearch"]
HIDDEN_TOOLS = {"ToolSearch", "TodoWrite", "Task", "Agent"}
HARNESS_SYSTEM_PROMPT = (
    "You are running inside ViceDeck's Claude Console. ViceDeck is a Windows launcher for Xbox compatibility-layer "
    "runtimes of Miami Simulator. Use the vicedeck MCP tools to inspect and control it. Start with vicedeck_status and "
    "get_goals. Change one thing at a time and measure (get_performance, start_benchmark) before you claim an "
    "improvement. Only launch the game, run a benchmark or build a MegaFork with dry_run false when the user asked "
    "for it in this conversation. Every game-control action waits until the user clicks Approve in ViceDeck; if a tool says it is waiting, tell the user what you asked for and call wait_for_approval. Mark goals done only with evidence. If you edit code, follow AGENTS.md, keep user "
    "data out of update paths, and run the tests. Keep replies short and plain."
)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def console_python(exe: str) -> str:
    """MCP clients need a console Python with real stdio, so swap pythonw.exe for python.exe when it exists."""
    p = Path(exe)
    if p.name.lower() == "pythonw.exe":
        alt = p.with_name("python.exe")
        if alt.exists():
            return str(alt)
    return str(p)


# ---------------------------------------------------------------------------
# Locating Claude Desktop and Claude Code
# ---------------------------------------------------------------------------
def desktop_config_candidates(env: dict[str, str] | None = None, home: Path | None = None, platform: str | None = None) -> list[Path]:
    env = dict(os.environ if env is None else env)
    home = home or Path.home()
    platform = platform or sys.platform
    out: list[Path] = []
    if platform.startswith("win"):
        appdata = env.get("APPDATA") or str(home / "AppData" / "Roaming")
        out.append(Path(appdata) / "Claude" / "claude_desktop_config.json")
        local = Path(env.get("LOCALAPPDATA") or str(home / "AppData" / "Local"))
        packages = local / "Packages"
        if packages.is_dir():  # Microsoft Store (MSIX) install keeps a virtualized AppData
            for pkg in sorted(packages.glob("Claude_*")):
                out.append(pkg / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json")
    elif platform == "darwin":
        out.append(home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json")
    else:
        out.append(Path(env.get("XDG_CONFIG_HOME") or str(home / ".config")) / "Claude" / "claude_desktop_config.json")
    return out


def resolve_claude_cli(which: Callable[[str], str | None] = shutil.which, home: Path | None = None, platform: str | None = None) -> list[str]:
    """Return argv for the Claude Code CLI without going through a shell, or [] when it isn't installed.

    On Windows, npm installs a ``claude.cmd`` shim. Batch files re-parse their arguments, so instead of running the
    shim we run ``node cli.js`` from the package next to it. The native installer ships a real ``claude.exe``.
    """
    home = home or Path.home()
    platform = platform or sys.platform
    win = platform.startswith("win")
    found = which("claude")
    if found:
        p = Path(found)
        if not win or p.suffix.lower() == ".exe":
            return [str(p)]
        cli = p.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js"
        node = which("node")
        if cli.is_file() and node and Path(node).suffix.lower() == ".exe":
            return [node, str(cli)]
    for cand in ([home / ".local" / "bin" / "claude.exe"] if win else [home / ".local" / "bin" / "claude", home / ".claude" / "local" / "claude"]):
        if cand.is_file():
            return [str(cand)]
    return []


# ---------------------------------------------------------------------------
# Bridge
# ---------------------------------------------------------------------------
class Bridge:
    def __init__(self, root: Path, port: Callable[[], int] | int, python_exe: str, data_dir: Path | None = None,
                 claude_cmd: list[str] | None = None, desktop_paths: list[Path] | None = None,
                 log: Callable[[str], None] | None = None) -> None:
        self.root = Path(root)
        self._port = port
        self.python = console_python(python_exe)
        self.dir = Path(data_dir) if data_dir else self.root / "workspace" / "user" / "claude"
        self._claude_cmd = claude_cmd
        self._desktop_paths = desktop_paths
        self._log = log or (lambda _m: None)
        self.lock = threading.RLock()
        self.entries: deque[dict[str, Any]] = deque(maxlen=MAX_ENTRIES)
        self.seq = 0
        self.proc: subprocess.Popen[str] | None = None
        self.run_id = ""
        self.approvals: dict[str, dict[str, Any]] = {}
        self._load_console()

    # -- paths and settings --------------------------------------------------
    @property
    def port(self) -> int:
        return int(self._port() if callable(self._port) else self._port)

    @property
    def mcp_script(self) -> Path:
        return self.root / "app" / "vicedeck_mcp.py"

    def _p(self, name: str) -> Path:
        return self.dir / name

    def settings(self) -> dict[str, Any]:
        s = _read_json(self._p("settings.json"), {})
        if not isinstance(s, dict):
            s = {}
        return {
            "allow_control": bool(s.get("allow_control", False)),
            "allow_code_edits": bool(s.get("allow_code_edits", False)),
            "code_dir": str(s.get("code_dir") or ""),
            "session_id": str(s.get("session_id") or ""),
            "consented_at": str(s.get("consented_at") or ""),
        }

    def _save_settings(self, **changes: Any) -> dict[str, Any]:
        s = self.settings()
        s.update(changes)
        _atomic_write(self._p("settings.json"), json.dumps(s, indent=2))
        return s

    def claude_cmd(self) -> list[str]:
        return list(self._claude_cmd) if self._claude_cmd is not None else resolve_claude_cli()

    def desktop_paths(self) -> list[Path]:
        return list(self._desktop_paths) if self._desktop_paths is not None else desktop_config_candidates()

    def server_entry(self, allow_control: bool) -> dict[str, Any]:
        args = [str(self.mcp_script), "--root", str(self.root), "--port", str(self.port)]
        if allow_control:
            args.append("--allow-control")
        return {"command": self.python, "args": args}

    # -- console log ---------------------------------------------------------
    def _load_console(self) -> None:
        path = self._p("console.jsonl")
        try:
            lines = path.read_text(encoding="utf-8").splitlines()[-MAX_ENTRIES:]
        except OSError:
            return
        for ln in lines:
            try:
                e = json.loads(ln)
            except ValueError:
                continue
            if isinstance(e, dict):
                self.seq = max(self.seq, int(e.get("n") or 0))
                self.entries.append(e)

    def add(self, role: str, text: str, source: str = "", **extra: Any) -> dict[str, Any]:
        with self.lock:
            self.seq += 1
            e = {"n": self.seq, "ts": _now(), "role": role, "source": source, "text": str(text)[:20000], **extra}
            self.entries.append(e)
            try:
                path = self._p("console.jsonl")
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists() and path.stat().st_size > 2_000_000:
                    keep = "\n".join(json.dumps(x, ensure_ascii=False) for x in list(self.entries)[-200:]) + "\n"
                    _atomic_write(path, keep)
                else:
                    with path.open("a", encoding="utf-8", newline="\n") as fh:
                        fh.write(json.dumps(e, ensure_ascii=False) + "\n")
            except OSError as exc:
                self._log(f"[claude] console log write failed: {exc}")
            return e

    def poll(self, since: int) -> dict[str, Any]:
        with self.lock:
            items = [e for e in self.entries if int(e.get("n") or 0) > since]
            running = self.proc is not None and self.proc.poll() is None
            self._expire_approvals()
            pending = [self._public_approval(a) for a in self.approvals.values() if a["status"] == "pending"]
            return {"ok": True, "entries": items, "seq": self.seq, "running": running, "run_id": self.run_id if running else "", "pending_approvals": pending,
                    "session_id": self.settings()["session_id"]}

    # -- goals ---------------------------------------------------------------
    def goals(self) -> list[dict[str, Any]]:
        g = _read_json(self._p("goals.json"), [])
        return [x for x in g if isinstance(x, dict)] if isinstance(g, list) else []

    def goals_action(self, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        action = str(body.get("action") or "set")
        gid = str(body.get("id") or "").strip()
        with self.lock:
            goals = self.goals()
            if action == "set":
                text = str(body.get("text") or "").strip()[:300]
                if not text:
                    return 400, {"ok": False, "error": "Goal text is required."}
                tfps = body.get("target_fps")
                try:
                    tfps = int(tfps) if tfps not in (None, "") else None
                except (TypeError, ValueError):
                    tfps = None
                cur = next((g for g in goals if g.get("id") == gid), None) if gid else None
                if cur:
                    cur.update({"text": text, "target_fps": tfps, "updated": _now()})
                else:
                    if len(goals) >= MAX_GOALS:
                        return 400, {"ok": False, "error": f"Up to {MAX_GOALS} goals. Remove one first."}
                    cur = {"id": uuid.uuid4().hex[:8], "text": text, "target_fps": tfps, "status": "active", "note": "", "created": _now(), "updated": _now()}
                    goals.append(cur)
                self.add("system", f"Goal set: {text}" + (f" (target {tfps} fps)" if tfps else ""), "goals")
            elif action in ("done", "blocked", "active", "remove"):
                cur = next((g for g in goals if g.get("id") == gid), None)
                if not cur:
                    return 404, {"ok": False, "error": f"No goal with id {gid!r}."}
                if action == "remove":
                    goals = [g for g in goals if g.get("id") != gid]
                    self.add("system", f"Goal removed: {cur.get('text')}", "goals")
                else:
                    cur.update({"status": action, "note": str(body.get("note") or "")[:500], "updated": _now()})
                    self.add("system", f"Goal {action}: {cur.get('text')}" + (f" ({cur['note']})" if cur.get("note") else ""), "goals")
            else:
                return 400, {"ok": False, "error": f"Unknown goal action {action!r}."}
            _atomic_write(self._p("goals.json"), json.dumps(goals, indent=2, ensure_ascii=False))
            return 200, {"ok": True, "goals": goals}

    # -- Claude Desktop / Claude Code connection -----------------------------
    def status(self) -> dict[str, Any]:
        s = self.settings()
        desk = []
        for p in self.desktop_paths():
            cfg = _read_json(p, None)
            entry = (cfg or {}).get("mcpServers", {}).get(SERVER_KEY) if isinstance(cfg, dict) else None
            desk.append({
                "path": str(p),
                "installed": p.parent.is_dir(),
                "connected": bool(entry),
                "allow_control": bool(entry and "--allow-control" in (entry.get("args") or [])),
                "stale": bool(entry and entry != self.server_entry("--allow-control" in (entry.get("args") or []))),
            })
        cmd = self.claude_cmd()
        return {
            "ok": True,
            "settings": s,
            "mcp_script": str(self.mcp_script),
            "python": self.python,
            "port": self.port,
            "desktop": {"installed": any(d["installed"] for d in desk), "connected": any(d["connected"] for d in desk), "configs": desk},
            "claude_code": {"available": bool(cmd), "cli": " ".join(cmd), "add_command": self.claude_code_add_command(s["allow_control"])},
            "goals": self.goals(),
        }

    def claude_code_add_command(self, allow_control: bool) -> str:
        e = self.server_entry(allow_control)
        q = lambda a: f'"{a}"' if (" " in a or not a) else a  # noqa: E731 - display only, never executed
        return "claude mcp add --scope user " + SERVER_KEY + " -- " + " ".join(q(x) for x in [e["command"], *e["args"]])

    def connect_desktop(self, allow_control: bool) -> tuple[int, dict[str, Any]]:
        paths = self.desktop_paths()
        targets = [p for p in paths if p.parent.is_dir()] or paths[:1]
        if not targets:
            return 400, {"ok": False, "error": "No Claude Desktop config location for this OS."}
        written, backups = [], []
        for path in targets:
            cfg: Any = {}
            if path.exists():
                try:
                    cfg = json.loads(path.read_text(encoding="utf-8") or "{}")
                except ValueError:
                    return 409, {"ok": False, "error": f"{path} isn't valid JSON, so ViceDeck won't overwrite it. Fix or delete it, then try again."}
                if not isinstance(cfg, dict):
                    return 409, {"ok": False, "error": f"{path} doesn't hold a JSON object."}
                bak = path.with_name(f"claude_desktop_config.vicedeck-backup-{time.strftime('%Y%m%d-%H%M%S')}.json")
                shutil.copy2(path, bak)
                backups.append(str(bak))
            servers = cfg.get("mcpServers")
            if not isinstance(servers, dict):
                servers = {}
            servers[SERVER_KEY] = self.server_entry(allow_control)
            cfg["mcpServers"] = servers
            _atomic_write(path, json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
            written.append(str(path))
        self._save_settings(allow_control=allow_control, consented_at=_now())
        self.add("system", f"Connected Claude Desktop ({'read + game control' if allow_control else 'read-only'}). Quit and reopen Claude Desktop to load it.", "connect")
        return 200, {"ok": True, "written": written, "backups": backups,
                     "next": "Quit Claude Desktop completely (tray icon -> Quit) and open it again. Then look for 'vicedeck' under the tools menu."}

    def disconnect_desktop(self) -> tuple[int, dict[str, Any]]:
        removed = []
        for path in self.desktop_paths():
            cfg = _read_json(path, None)
            if isinstance(cfg, dict) and isinstance(cfg.get("mcpServers"), dict) and SERVER_KEY in cfg["mcpServers"]:
                del cfg["mcpServers"][SERVER_KEY]
                _atomic_write(path, json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
                removed.append(str(path))
        self.add("system", "Disconnected Claude Desktop." if removed else "Claude Desktop wasn't connected.", "connect")
        return 200, {"ok": True, "removed": removed}

    def _run_cli(self, args: list[str], timeout: float = 60) -> subprocess.CompletedProcess[str]:
        return subprocess.run([*self.claude_cmd(), *args], capture_output=True, text=True, timeout=timeout,
                              cwd=str(self.root), creationflags=_no_window(), encoding="utf-8", errors="replace")

    def connect_code(self, allow_control: bool) -> tuple[int, dict[str, Any]]:
        cmd_str = self.claude_code_add_command(allow_control)
        if not self.claude_cmd():
            return 200, {"ok": False, "manual": True, "command": cmd_str,
                         "error": "Claude Code isn't installed (or isn't on PATH). Install it, or run this command yourself."}
        e = self.server_entry(allow_control)
        try:
            self._run_cli(["mcp", "remove", "--scope", "user", SERVER_KEY], timeout=30)
            res = self._run_cli(["mcp", "add", "--scope", "user", SERVER_KEY, "--", e["command"], *e["args"]])
        except (OSError, subprocess.SubprocessError) as exc:
            return 200, {"ok": False, "manual": True, "command": cmd_str, "error": f"Couldn't run Claude Code: {exc}"}
        if res.returncode != 0:
            return 200, {"ok": False, "manual": True, "command": cmd_str, "error": (res.stderr or res.stdout or "claude mcp add failed").strip()[:500]}
        self._save_settings(allow_control=allow_control, consented_at=_now())
        self.add("system", f"Connected Claude Code ({'read + game control' if allow_control else 'read-only'}). New Claude Code sessions can use the vicedeck tools.", "connect")
        return 200, {"ok": True, "command": cmd_str, "next": "Start a new Claude Code session and run /mcp to see 'vicedeck'."}

    def disconnect_code(self) -> tuple[int, dict[str, Any]]:
        if not self.claude_cmd():
            return 200, {"ok": False, "manual": True, "command": f"claude mcp remove --scope user {SERVER_KEY}", "error": "Claude Code isn't installed."}
        try:
            res = self._run_cli(["mcp", "remove", "--scope", "user", SERVER_KEY], timeout=30)
        except (OSError, subprocess.SubprocessError) as exc:
            return 200, {"ok": False, "error": str(exc)}
        self.add("system", "Disconnected Claude Code.", "connect")
        return 200, {"ok": res.returncode == 0, "output": (res.stdout or res.stderr).strip()[:300]}

    # -- approvals: every game-control action waits for the user's click --------
    def _expire_approvals(self) -> None:
        now = time.time()
        for a in self.approvals.values():
            if a["status"] == "pending" and now - a["created_ts"] > APPROVAL_TTL_S:
                a["status"] = "expired"
                self.add("approval", a["summary"], "approval", approval_id=a["id"], status="expired")
        for aid in [k for k, a in self.approvals.items() if a["status"] != "pending" and now - a["created_ts"] > 2 * APPROVAL_TTL_S]:
            del self.approvals[aid]

    def _public_approval(self, a: dict[str, Any]) -> dict[str, Any]:
        return {k: a[k] for k in ("id", "tool", "args", "summary", "status", "created", "decided")}

    def approval_request(self, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        tool = str(body.get("tool") or "").strip()[:80]
        summary = str(body.get("summary") or tool).strip()[:300]
        args = body.get("args") if isinstance(body.get("args"), dict) else {}
        if not tool:
            return 400, {"ok": False, "error": "tool is required"}
        with self.lock:
            self._expire_approvals()
            if sum(1 for a in self.approvals.values() if a["status"] == "pending") >= MAX_PENDING_APPROVALS:
                return 429, {"ok": False, "error": "Too many requests are waiting for approval. Approve or deny some in ViceDeck first."}
            aid = uuid.uuid4().hex[:10]
            self.approvals[aid] = {"id": aid, "tool": tool, "args": args, "summary": summary, "status": "pending",
                                   "created": _now(), "created_ts": time.time(), "decided": ""}
            self.add("approval", summary, "approval", approval_id=aid, status="pending", tool=tool,
                     input=json.dumps(args, ensure_ascii=False)[:400])
            return 200, {"ok": True, "id": aid, "status": "pending"}

    def approval_get(self, aid: str) -> tuple[int, dict[str, Any]]:
        with self.lock:
            self._expire_approvals()
            a = self.approvals.get(aid)
            if not a:
                return 404, {"ok": False, "error": f"No approval request {aid!r} (it may have expired)."}
            return 200, {"ok": True, **self._public_approval(a)}

    def approval_decide(self, aid: str, approve: bool) -> tuple[int, dict[str, Any]]:
        with self.lock:
            self._expire_approvals()
            a = self.approvals.get(aid)
            if not a:
                return 404, {"ok": False, "error": "That request is gone (it may have expired)."}
            if a["status"] != "pending":
                return 409, {"ok": False, "error": f"Already {a['status']}."}
            a["status"] = "approved" if approve else "denied"
            a["decided"] = _now()
            self.add("approval", a["summary"], "approval", approval_id=aid, status=a["status"])
            return 200, {"ok": True, **self._public_approval(a)}

    def approval_consume(self, aid: str) -> tuple[int, dict[str, Any]]:
        """Mark an approved request as used, so one click allows exactly one action."""
        with self.lock:
            a = self.approvals.get(aid)
            if not a or a["status"] != "approved":
                return 409, {"ok": False, "error": "Not approved."}
            a["status"] = "done"
            return 200, {"ok": True, **self._public_approval(a)}

    def approvals_pending(self) -> dict[str, Any]:
        with self.lock:
            self._expire_approvals()
            return {"ok": True, "pending": [self._public_approval(a) for a in self.approvals.values() if a["status"] == "pending"]}

    # -- inbox (Claude Desktop path) ----------------------------------------
    def inbox(self, consume: bool) -> dict[str, Any]:
        with self.lock:
            msgs = [e for e in self.entries if e.get("role") == "user" and e.get("source") == "desktop" and not e.get("read")]
            if consume:
                for e in msgs:
                    e["read"] = True
            return {"ok": True, "messages": [{"ts": e["ts"], "text": e["text"]} for e in msgs], "goals": self.goals()}

    # -- harness (headless Claude Code) --------------------------------------
    def _harness_config(self, allow_control: bool) -> Path:
        path = self._p("harness-mcp.json")
        _atomic_write(path, json.dumps({"mcpServers": {SERVER_KEY: self.server_entry(allow_control)}}, indent=2))
        return path

    def harness_argv(self, s: dict[str, Any]) -> tuple[list[str], str]:
        cfg = self._harness_config(s["allow_control"])
        allowed = [f"mcp__{SERVER_KEY}"]
        cwd = str(self.root)
        if s["allow_code_edits"]:
            code_dir = Path(s["code_dir"] or self.root)
            if not code_dir.is_dir():
                raise ValueError(f"Code folder {code_dir} doesn't exist. Pick your fork's folder in the console settings.")
            cwd = str(code_dir)
            allowed += CODE_EDIT_TOOLS
        denied = list(ALWAYS_DENIED) + ([] if s["allow_code_edits"] else ["Edit", "Write", "NotebookEdit", "Bash"])
        argv = [*self.claude_cmd(), "-p", "--output-format", "stream-json", "--verbose",
                "--mcp-config", str(cfg), "--strict-mcp-config",
                "--allowedTools", *allowed, "--disallowedTools", *denied,
                "--append-system-prompt", HARNESS_SYSTEM_PROMPT, "--max-turns", str(HARNESS_MAX_TURNS)]
        if s["session_id"]:
            argv += ["--resume", s["session_id"]]
        return argv, cwd

    def send(self, text: str, target: str) -> tuple[int, dict[str, Any]]:
        text = str(text or "").strip()
        if not text:
            return 400, {"ok": False, "error": "Type a message first."}
        if len(text) > MAX_PROMPT:
            return 400, {"ok": False, "error": f"Message is too long ({len(text)} characters, max {MAX_PROMPT})."}
        if target == "desktop":
            self.add("user", text, "desktop")
            return 200, {"ok": True, "queued": True,
                         "note": "Queued for Claude Desktop. In Claude Desktop, ask it to check the ViceDeck console (read_console_inbox)."}
        if not self.claude_cmd():
            return 400, {"ok": False, "error": "Claude Code isn't installed, so the console can't run Claude here. Install Claude Code, or send to Claude Desktop instead."}
        with self.lock:
            if self.proc is not None and self.proc.poll() is None:
                return 409, {"ok": False, "error": "Claude is still working on the last message. Wait, or press Stop."}
            s = self.settings()
            try:
                argv, cwd = self.harness_argv(s)
            except ValueError as exc:
                return 400, {"ok": False, "error": str(exc)}
            goals = [g for g in self.goals() if g.get("status") == "active"]
            prompt = text
            if not s["session_id"] and goals:
                prompt = "My current goals:\n" + "\n".join(f"- [{g['id']}] {g['text']}" for g in goals) + "\n\n" + text
            self.add("user", text, "harness")
            env = dict(os.environ)
            env.pop("VICEDECK_DEV", None)
            try:
                self.proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                             text=True, encoding="utf-8", errors="replace", env=env, creationflags=_no_window())
            except OSError as exc:
                self.proc = None
                self.add("error", f"Couldn't start Claude Code: {exc}", "harness")
                return 500, {"ok": False, "error": str(exc)}
            self.run_id = uuid.uuid4().hex[:8]
            proc, run_id = self.proc, self.run_id
        threading.Thread(target=self._pump, args=(proc, run_id, prompt), daemon=True, name="claude-harness").start()
        return 200, {"ok": True, "run_id": run_id}

    def _pump(self, proc: subprocess.Popen[str], run_id: str, prompt: str) -> None:
        err_tail: deque[str] = deque(maxlen=20)

        def read_err() -> None:
            assert proc.stderr is not None
            for ln in proc.stderr:
                err_tail.append(ln.rstrip())

        threading.Thread(target=read_err, daemon=True).start()
        try:
            assert proc.stdin is not None
            proc.stdin.write(prompt)
            proc.stdin.close()
        except OSError:
            pass
        timer = threading.Timer(HARNESS_TIMEOUT_S, lambda: self._kill(proc))
        timer.start()
        got_result = False
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                got_result = self.handle_stream_line(line, run_id) or got_result
        finally:
            timer.cancel()
            rc = proc.wait()
            if rc != 0 and not got_result:
                detail = "\n".join(err_tail)[-1500:] or f"exit code {rc}"
                if "resume" in detail.lower() or "session" in detail.lower():
                    self._save_settings(session_id="")
                self.add("error", f"Claude Code stopped: {detail}", "harness", run_id=run_id)
            with self.lock:
                if self.proc is proc:
                    self.proc = None

    def handle_stream_line(self, line: str, run_id: str = "") -> bool:
        """Turn one ``--output-format stream-json`` line into console entries. Returns True on the final result."""
        line = line.strip()
        if not line:
            return False
        try:
            ev = json.loads(line)
        except ValueError:
            return False
        if not isinstance(ev, dict):
            return False
        kind = ev.get("type")
        if kind == "system" and ev.get("subtype") == "init":
            sid = str(ev.get("session_id") or "")
            if sid:
                self._save_settings(session_id=sid)
            tools = [t for t in ev.get("tools") or [] if str(t).startswith(f"mcp__{SERVER_KEY}")]
            if not tools:
                self.add("error", "Claude started without the ViceDeck tools. Check that ViceDeck is running and Python can start app/vicedeck_mcp.py.", "harness", run_id=run_id)
        elif kind == "assistant":
            for block in (ev.get("message") or {}).get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text" and str(block.get("text") or "").strip():
                    self.add("assistant", block["text"], "harness", run_id=run_id)
                elif block.get("type") == "tool_use":
                    name = str(block.get("name") or "")
                    if name.startswith(f"mcp__{SERVER_KEY}__") or name in HIDDEN_TOOLS:
                        continue  # vicedeck tools are reported by vicedeck_mcp.py itself, with their result
                    short = name.split("__", 2)[-1] if name.startswith("mcp__") else name
                    self.add("tool", short, "harness", run_id=run_id, input=json.dumps(block.get("input") or {}, ensure_ascii=False)[:600])
        elif kind == "result":
            sid = str(ev.get("session_id") or "")
            if sid:
                self._save_settings(session_id=sid)
            if ev.get("is_error") or ev.get("subtype") not in (None, "success"):
                self.add("error", str(ev.get("result") or ev.get("subtype") or "Claude Code reported an error."), "harness", run_id=run_id)
            cost = ev.get("total_cost_usd")
            turns = ev.get("num_turns")
            meta = ", ".join(x for x in (f"{turns} turns" if turns else "", f"${cost:.3f}" if isinstance(cost, (int, float)) else "") if x)
            self.add("done", meta or "done", "harness", run_id=run_id)
            return True
        return False

    def _kill(self, proc: subprocess.Popen[str]) -> None:
        if proc.poll() is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=_no_window(), timeout=15)
            else:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except (OSError, subprocess.SubprocessError):
            pass

    def stop(self) -> dict[str, Any]:
        with self.lock:
            proc = self.proc
        if proc is None or proc.poll() is not None:
            return {"ok": True, "stopped": False}
        self._kill(proc)
        self.add("system", "Stopped.", "harness")
        return {"ok": True, "stopped": True}

    # -- HTTP dispatch -------------------------------------------------------
    def handle(self, method: str, path: str, query: dict[str, list[str]] | None = None, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]] | None:
        """Handle a /api/mcp/* or /api/console/* request. Returns (status, payload) or None if the path isn't ours."""
        if not (path.startswith("/api/mcp/") or path.startswith("/api/console/")):
            return None
        body = body if isinstance(body, dict) else {}
        query = query or {}
        try:
            if method == "GET":
                if path == "/api/mcp/status":
                    return 200, self.status()
                if path == "/api/console/poll":
                    try:
                        since = int((query.get("since") or ["0"])[0])
                    except ValueError:
                        since = 0
                    return 200, self.poll(since)
                if path == "/api/console/goals":
                    return 200, {"ok": True, "goals": self.goals()}
                if path == "/api/console/approvals":
                    return 200, self.approvals_pending()
                if path == "/api/console/approval":
                    return self.approval_get(str((query.get("id") or [""])[0]))
                return 404, {"ok": False, "error": f"Unknown endpoint {path}"}
            if path == "/api/mcp/connect":
                allow = bool(body.get("allow_control"))
                return self.connect_code(allow) if body.get("target") == "code" else self.connect_desktop(allow)
            if path == "/api/mcp/disconnect":
                return self.disconnect_code() if body.get("target") == "code" else self.disconnect_desktop()
            if path == "/api/mcp/settings":
                changes: dict[str, Any] = {}
                for key in ("allow_control", "allow_code_edits"):
                    if key in body:
                        changes[key] = bool(body[key])
                if "code_dir" in body:
                    cd = str(body.get("code_dir") or "").strip()
                    if cd and not Path(cd).is_dir():
                        return 400, {"ok": False, "error": f"{cd} isn't a folder."}
                    changes["code_dir"] = cd
                if changes.get("allow_control") is not None or changes.get("allow_code_edits"):
                    changes["consented_at"] = _now()
                s = self._save_settings(**changes)
                return 200, {"ok": True, "settings": s,
                             "note": "Reconnect Claude Desktop / Claude Code for a control change to reach them. The console uses it on the next message."}
            if path == "/api/console/send":
                return self.send(str(body.get("text") or ""), str(body.get("target") or "harness"))
            if path == "/api/console/stop":
                return 200, self.stop()
            if path == "/api/console/new":
                self._save_settings(session_id="")
                self.add("system", "New conversation.", "harness")
                return 200, {"ok": True}
            if path == "/api/console/clear":
                with self.lock:
                    self.entries.clear()
                    try:
                        _atomic_write(self._p("console.jsonl"), "")
                    except OSError:
                        pass
                return 200, {"ok": True}
            if path == "/api/console/goals":
                return self.goals_action(body)
            if path == "/api/console/inbox":
                return 200, self.inbox(bool(body.get("consume")))
            if path == "/api/console/post":
                text = str(body.get("text") or "").strip()
                if not text:
                    return 400, {"ok": False, "error": "text is required"}
                self.add("assistant", text[:8000], "mcp")
                return 200, {"ok": True}
            if path == "/api/console/approval/request":
                return self.approval_request(body)
            if path == "/api/console/approval/decide":
                return self.approval_decide(str(body.get("id") or ""), bool(body.get("approve")))
            if path == "/api/console/approval/consume":
                return self.approval_consume(str(body.get("id") or ""))
            if path == "/api/console/activity":
                tool = str(body.get("tool") or "")[:80]
                ok = bool(body.get("ok"))
                args = json.dumps(body.get("args") or {}, ensure_ascii=False)[:400]
                self.add("activity", tool, "mcp", ok=ok, input=args, summary=str(body.get("summary") or "")[:300])
                return 200, {"ok": True}
            return 404, {"ok": False, "error": f"Unknown endpoint {path}"}
        except OSError as exc:
            return 500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
