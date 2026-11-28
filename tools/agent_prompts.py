"""Generate docs/AGENT_PROMPTS.md from ui/agent-prompts.json (the starter prompts shown in the Guide tab).

Usage:
    python tools/agent_prompts.py           # rewrite docs/AGENT_PROMPTS.md
    python tools/agent_prompts.py --check   # exit 1 if the doc is out of date or the JSON is invalid
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PROMPTS_PATH = ROOT / "ui" / "agent-prompts.json"
DOC_PATH = ROOT / "docs" / "AGENT_PROMPTS.md"

CATEGORIES: dict[str, str] = {
    "start": "Start here",
    "make-it-yours": "Make it yours",
    "content": "Add content (no code)",
    "code": "Change the code",
    "maintain": "Keep your fork healthy",
}
ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")


def load_prompts(path: Path = PROMPTS_PATH) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    prompts = data.get("prompts")
    if not isinstance(prompts, list) or not prompts:
        raise ValueError("agent-prompts.json: 'prompts' must be a non-empty list")
    return prompts


def validate(prompts: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for i, p in enumerate(prompts):
        pid = str(p.get("id", ""))
        where = f"prompts[{i}] ({pid or 'no id'})"
        if not ID_RE.match(pid):
            errors.append(f"{where}: id must be lowercase kebab-case")
        if pid in seen:
            errors.append(f"{where}: duplicate id")
        seen.add(pid)
        if p.get("category") not in CATEGORIES:
            errors.append(f"{where}: unknown category {p.get('category')!r}")
        for key in ("title", "summary", "prompt"):
            if not str(p.get(key, "")).strip():
                errors.append(f"{where}: missing {key}")
        if "```" in str(p.get("prompt", "")):
            errors.append(f"{where}: prompt must not contain ``` fences")
    if prompts and prompts[0].get("id") != "orient":
        errors.append("the first prompt must be 'orient'")
    return errors


def render(prompts: list[dict[str, Any]]) -> str:
    out = [
        "# Starter prompts for AI coding agents",
        "",
        "<!-- Generated from ui/agent-prompts.json by tools/agent_prompts.py. Edit the JSON, not this file. -->",
        "",
        "Copy a prompt into Claude Code, Codex, Cursor or any coding agent opened in your ViceDeck fork. Replace the",
        "parts in `<angle brackets>`. Start every new session with **Start here**, so the agent reads",
        "[AGENTS.md](../AGENTS.md) before it edits anything. The full walkthrough is [AGENT_GUIDE.md](AGENT_GUIDE.md).",
        "",
        "In the app, the same prompts are in **Guide → Make it yours with an AI agent**, where **Copy** also adds a short",
        "block about your edition and setup.",
        "",
    ]
    for cat, label in CATEGORIES.items():
        items = [p for p in prompts if p.get("category") == cat]
        if not items:
            continue
        out.append(f"- **{label}:** " + ", ".join(f"[{p['title']}](#{p['id']})" for p in items))
    out.append("")
    for cat, label in CATEGORIES.items():
        items = [p for p in prompts if p.get("category") == cat]
        if not items:
            continue
        out += [f"## {label}", ""]
        for p in items:
            out += [
                f'<a id="{p["id"]}"></a>',
                "",
                f"### {p['title']}",
                "",
                p["summary"].strip(),
                "",
                "```text",
                p["prompt"].strip(),
                "```",
                "",
            ]
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="fail if docs/AGENT_PROMPTS.md is stale or the JSON is invalid")
    args = ap.parse_args(argv)
    prompts = load_prompts()
    errors = validate(prompts)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    text = render(prompts)
    if args.check:
        current = DOC_PATH.read_text(encoding="utf-8") if DOC_PATH.exists() else ""
        if current != text:
            print("docs/AGENT_PROMPTS.md is out of date: run python tools/agent_prompts.py", file=sys.stderr)
            return 1
        print(f"OK: {len(prompts)} prompts, doc up to date")
        return 0
    DOC_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOC_PATH.write_bytes(text.encode("utf-8"))
    print(f"Wrote {DOC_PATH.relative_to(ROOT)} ({len(prompts)} prompts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
