"""Agent integration kit: AGENTS.md, starter prompts and the generated doc stay valid and in sync."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_tool():
    spec = importlib.util.spec_from_file_location("agent_prompts", ROOT / "tools" / "agent_prompts.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_prompts_json_is_valid():
    tool = _load_tool()
    prompts = tool.load_prompts()
    assert tool.validate(prompts) == []
    ids = {p["id"] for p in prompts}
    for required in ("orient", "rebrand", "runtime", "preset", "mod", "theme", "news", "debug", "sync", "review"):
        assert required in ids


def test_generated_doc_is_up_to_date():
    tool = _load_tool()
    expected = tool.render(tool.load_prompts())
    assert (ROOT / "docs" / "AGENT_PROMPTS.md").read_text(encoding="utf-8") == expected, (
        "docs/AGENT_PROMPTS.md is stale: run python tools/agent_prompts.py"
    )


def test_validate_catches_bad_entries():
    tool = _load_tool()
    bad = [
        {"id": "orient", "category": "start", "title": "t", "summary": "s", "prompt": "p"},
        {"id": "orient", "category": "nope", "title": "", "summary": "s", "prompt": "```x```"},
    ]
    errors = "\n".join(tool.validate(bad))
    assert "duplicate id" in errors
    assert "unknown category" in errors
    assert "missing title" in errors
    assert "fences" in errors


def test_claude_md_imports_agents_md():
    assert "@AGENTS.md" in (ROOT / "CLAUDE.md").read_text(encoding="utf-8")


def test_agents_md_protected_paths_match_server():
    """AGENTS.md must list every path the updater protects, so agents never write there."""
    server = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
    m = re.search(r"^PROTECTED_USER_PATHS\s*=\s*\{([^}]*)\}", server, re.MULTILINE)
    assert m, "PROTECTED_USER_PATHS not found in app/server.py"
    paths = re.findall(r'"([^"]+)"', m.group(1))
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for p in paths:
        assert f"`{p}" in agents, f"AGENTS.md does not mention protected path {p}"


def test_agents_md_references_existing_files():
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for rel in ("app/server.py", "app/config.example.json", "app/agents_vault.py", "app/updater.py", "ui/guide.js",
                "ui/agent-kit.js", "ui/agent-prompts.json", "tools/news_sources.py", "tools/community.py", "FORKING.md",
                "docs/AGENT_GUIDE.md", "docs/AGENT_PROMPTS.md"):
        assert rel in agents or rel.split("/")[-1] in agents
        assert (ROOT / rel).exists(), f"{rel} is referenced by AGENTS.md but missing"


def test_prompts_never_ask_for_secrets():
    data = json.loads((ROOT / "ui" / "agent-prompts.json").read_text(encoding="utf-8"))
    for p in data["prompts"]:
        text = p["prompt"].lower()
        assert not re.search(r"paste (your|my) (token|api key|password|passphrase)", text)
