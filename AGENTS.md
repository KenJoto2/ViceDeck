# AGENTS.md: working on ViceDeck with an AI coding agent

This file is for AI coding agents (Claude Code, Codex, Cursor, Copilot, Aider, Gemini CLI and similar) and for the
people driving them. Read it before you change anything. `CLAUDE.md` imports this file, so Claude Code reads it too.

Humans: the step-by-step flow is in [docs/AGENT_GUIDE.md](docs/AGENT_GUIDE.md) and the copy-paste prompts are in
[docs/AGENT_PROMPTS.md](docs/AGENT_PROMPTS.md). Inside the app it's **Guide → Make it yours with an AI agent**.

## What ViceDeck is

A portable Windows launcher deck for Xbox compatibility-layer runtimes that run *Miami Simulator* on PC. It tracks
runtime forks on GitHub, downloads or builds them, applies GPU presets and mods, and launches the game. It is meant to
be forked: each fork is an **edition** with its own name, catalog and update channel (see [FORKING.md](FORKING.md)).

- **Backend:** Python 3.10+ standard library only. `app/server.py` is a `ThreadingHTTPServer` on `127.0.0.1:18420`
  that serves `ui/` and a JSON control API under `/api/*`, plus a server-sent events stream for live status.
- **Frontend:** plain HTML/CSS/JS in `ui/`, no build step and no framework. Scripts share globals from `ui/app.js`.
- **Window:** `app/vicedeck_window.py` hosts the UI in an Edge app window or optional pywebview, and falls back to the
  browser. `desktop/` is an optional Rust shell.
- **License:** GPL-3.0-or-later. Everything you add must be GPL-3.0 compatible.

## Run, test, check

```bash
# Run (Windows: double-click Launch-ViceDeck.bat)
python app/server.py --browser            # opens http://127.0.0.1:18420
python app/dev.py                         # dev mode: restarts the server when app/*.py changes

# What CI runs (.github/workflows/ci.yml). Run all of it before you say you're done.
python -m py_compile app/*.py tools/*.py
ruff check app tools tests
node --check ui/app.js                    # and every ui/*.js you touched
cmp app/config.example.json ui/config.example.json
python -m pytest -q
python tools/build_release.py && python tools/fresh_install_check.py   # if you touched packaging or defaults
```

Set `VICEDECK_NO_AUTO_UPDATE_POLL=1` when running tests or a dev server so it doesn't poll GitHub.

## Map of the code

| Path | What lives there |
| --- | --- |
| `app/server.py` | State, config load/migration, launch pipeline, every `/api` route, AI Workbench tools (`AGENT_TOOLS`), session token guard. Large: search it, don't read it top to bottom. |
| `app/config.example.json` | **Shipped defaults**: runtimes, presets, mods, warehouse, tracked repos, news, agents, theme. Copied to `config.json` on first run. `ui/config.example.json` must stay byte-identical. |
| `app/agents_vault.py` | Custom/friend AI agents (keys kept out of config) and the local git repo vault. No imports from `server.py`. |
| `app/updater.py` | Restart to Update: staging, protected paths, rollback. |
| `app/runtime_fetch.py` | Runtime downloads (release assets, checksums, retries). |
| `app/local_sources.py` | Detects local folders as runtimes, mods or presets (**Add local repo**). |
| `app/playability.py`, `app/setup_guide.py`, `app/shader_prebuild.py` | Preflight checks, setup wizard data, shader cache warmup. |
| `app/community_repos.py`, `community/` | Community repo list rules and data. |
| `app/megafork_recipe.py`, `megafork/` | MegaFork recipes: merging same-family forks. |
| `app/newsfeed.py`, `app/news_sources.json` | News tab feeds. `ui/news_sources.json` is a byte-identical copy. |
| `app/p2p_mesh.py` | LAN/VPN P2P chat (receive-only port, HMAC signed). |
| `ui/index.html`, `ui/app.js`, `ui/styles.css` | Main shell, tabs, state rendering. `app/DESIGN.md` has the design tokens. |
| `ui/guide.js`, `ui/guide.css` | Guide tab, setup wizard, guided tour. |
| `ui/agent-kit.js`, `ui/agent-prompts.json` | The in-app agent kit (this guide's starter prompts). |
| `app/vicedeck_mcp.py` | Stdio MCP server that Claude Desktop / Claude Code start. Proxies `/api` on 127.0.0.1 with the session token. |
| `app/mcp_bridge.py`, `ui/claude-console.js` | Connect Claude, goals and the Dev → Claude Console (`/api/mcp/*`, `/api/console/*`). See `docs/CLAUDE_CONSOLE.md`. |
| `tools/` | CLIs: `community.py`, `news_sources.py`, `agent_prompts.py`, `build_release.py`, `fresh_install_check.py`. |
| `tests/` | pytest suite. Tests use fixtures and never need the network. |

## Where to make common changes (safe extension points)

Most customizations are **data in `app/config.example.json`**, not code. Prefer data over code.

| You want to... | Change this | Also remember |
| --- | --- | --- |
| Rename the edition / follow your own fork | `edition_name`, `launcher_upstream`, `launcher_branch` in `app/config.example.json` | Copy to `ui/config.example.json` (`cp app/config.example.json ui/`). |
| Add a runtime | Append to `runtimes[]` (copy an existing entry: `id`, `name`, `upstream`, `license`, `vendor`, `family`, `repo_path`, `exe_candidates`, `launch_template`, `env_prefix`, `prebuilt`, `build_note`) | Add the repo to `tracked_repos[]`. Add the id to `_NEW_SHIPPED_ITEMS["runtimes"]` in `server.py` so existing installs get it once. |
| Add a GPU preset | Add a key under `presets{}` with `label`, `console`, `description`, `env{}` (`VD_*` switches) | Add the key to `_NEW_SHIPPED_ITEMS["presets"]`. |
| Make a mod | A **Warehouse template**: entry in `mods_warehouse[]` with `env_overrides` and/or `overlay_files`. Or a mod ZIP the user installs from **Mods → Install**. | Mods only stage files and env vars. They never run code at launch. |
| Theme the UI | Add a preset to `THEME_PRESETS` in `ui/app.js` **and** to the allowed set near `theme_preset` in `server.py`. Token colors live in `ui/styles.css` `:root`. | Default theme: `ui_customization.theme_preset` in config. Keep text contrast readable. |
| Add a news source | `python tools/news_sources.py add <handle> --label "..." --tags runtime` | The tool writes both copies of `news_sources.json`. |
| Curate the repo catalog | `tracked_repos[]` (curated) or `python tools/community.py add ...` (community list) | Run `python tools/community.py validate`. |
| Add a Guide section | `GUIDE_SECTIONS` in `ui/guide.js` and the long form in `GUIDE.md` | Keep both saying the same facts. |
| Add a sidebar shortcut | `ui_customization.custom_shortcuts[]` (`action`: `tab:<id>` or `devsub:<id>`) | No code needed. |
| Add a Claude (MCP) tool | A `Tool(...)` entry in `TOOLS` in `app/vicedeck_mcp.py`, calling an existing `/api` route | Set `control=True` if it changes anything. Add a test in `tests/test_vicedeck_mcp.py`. |
| Add a Workbench tool | `AGENT_TOOLS` in `server.py` plus its handler | Write or destructive tools must go through the approval plan. Add a test. |
| Add an API route | `do_GET` / `do_POST` in `server.py` | It inherits the session-token guard. Never add a route that bypasses it. |

## Rules (do not break these)

**Security**
1. The control API stays loopback-only (`127.0.0.1`). Never bind `0.0.0.0` and never widen the Host/Origin checks.
2. Every `/api` route except `/api/health` requires the session token (`X-ViceDeck-Token` header or `vd_session`
   cookie). Don't add exemptions, CORS headers or JSONP.
3. The P2P port only receives chat. It must never change settings, launch anything or install updates.
4. Secrets (GitHub token, agent API keys, mesh passphrase) live only in `.vicedeck.local.json`. Never write them to
   `config.json`, logs, bundles, release ZIPs, agent cards or the prompt bundle. Use the existing redaction helpers.
5. No `shell=True`. Build argument lists, validate slugs/refs/paths with the existing regexes and resolve paths with
   `_resolve_path`, then check they stay inside the workspace (no `..` escapes).
6. Release ZIPs ship no `.exe`, `.dll` or `.ps1`. The `.bat` only finds Python and starts `app/`.

**User data and updates**
7. These paths belong to the user and survive every update: `config.json`, `config.json.bak`, `workspace/`, `.vicedeck.local.json`,
   `chat_store.json`, `approvals.json`, `update_state.json`, `logs/`, `.git` (`PROTECTED_USER_PATHS` in `server.py`).
   Never write shipped files there, and never delete or overwrite them from update, install or migration code.
8. Change defaults in `app/config.example.json`, not in someone's `config.json`. New shipped items reach existing
   installs only through `_NEW_SHIPPED_ITEMS` (added once, never re-added after the user deletes them). Field fixes
   to shipped runtimes go through `_MANAGED_RUNTIME_FIELDS` / `_LEGACY_RUNTIME_DEFAULTS`, which keep user edits;
   changed preset / mod values go through `app/legacy_defaults.json` (only unedited items are updated).
9. User-added repos, runtimes, presets and folders must never be removed by an update or a list refresh. Mark stale
   or archived entries instead of deleting them; delete only entries whose repo no longer exists. User-owned items
   are mirrored to `workspace/user/user_sources.json` (`app/user_data.py`) and restored if `config.json` is lost.
10. Only claim a setting works if a runtime reads it: `app/runtime_caps.json` lists the names each runtime's source
   reads, and `tests/test_runtime_caps.py` fails when a shipped preset or mod uses a name no runtime reads.
   Runtimes start natively by default (`app/runtime_adapters.json`); a new runtime gets an adapter whose default
   command equals its author's documented direct start (`tests/test_runtime_adapters.py`). Overrides are adapter
   `flags` with either a CLI `arg` or a `VICTORY_*` `env`, plus a `group`; the Graphics page builds itself from them.
   UI controls that have no effect in the current launch mode are dimmed with the reason, never left looking live.

**Code and content**
11. Standard library only in `app/`. `pywebview` stays optional. No new runtime dependencies without the maintainer's OK.
12. Keep the byte-identical pairs in sync: `app/config.example.json` ↔ `ui/config.example.json`,
    `app/news_sources.json` ↔ `ui/news_sources.json`, `community/repos.json` ↔ `ui/community/repos.json`.
13. GPL-3.0 compatibility: only bring in code or recipes from repos with a compatible license, and credit them
    (`license` field, CHANGELOG). Never use code, files or binaries from projects built on leaked console SDKs or
    leaked game files. Never commit game files, keys or copyrighted assets.
14. Keep the GitHub Pages preview working: `ui/` must still load without the server (`PAGES_MODE` in `app.js`).
15. Windows first: use `pathlib`, hide subprocess windows (`CREATE_NO_WINDOW`), don't assume bash.
16. Add or update a test in `tests/` for every behavior change. Tests must not need the network.

**Claude / MCP bridge**
- `app/vicedeck_mcp.py` never opens a port and reaches ViceDeck only through `127.0.0.1` with the session token.
- Anything that changes state is a `control=True` tool, available only with `--allow-control` (the user's
  *Game control* switch), and each call waits for the user's Approve click in ViceDeck
  (`/api/console/approval/*`; one approval = one action). Only goal tools skip approval. `SETTABLE_KEYS` must never include the update source, edition, tracker URL or secrets.
- MegaFork builds from MCP are dry runs by default and never `auto_build`.
- The console passes the user's prompt to Claude Code on stdin, never on a command line, and never runs `.cmd`/`.bat`
  shims. Code-edit tools are off unless the user ticks *Code edits* and picks a folder.
- Connect only edits the `vicedeck` entry in Claude's config, after a backup, and refuses to touch invalid JSON.

## Before you say you're done

- [ ] CI commands above pass locally.
- [ ] Changed defaults are copied to the `ui/` twins, and new shipped ids are in `_NEW_SHIPPED_ITEMS`.
- [ ] No secrets, tokens or personal paths in the diff (`git diff | grep -iE "token|secret|api_key|C:\\\\Users"`).
- [ ] `CHANGELOG.md` has a line under *Unreleased*. User-facing changes are reflected in `GUIDE.md` / the Guide tab.
- [ ] You told the human how to try it: what to click in ViceDeck to see the change.

## Style

Python: type hints, small functions, `pathlib`, atomic JSON writes (`_atomic_write_json` pattern), clear error dicts
`{"ok": False, "error": "..."}` from API handlers. JS: no frameworks, escape all interpolated HTML with `esc()`/`h()`,
use the existing `api()` helper (it sends the session token). UI copy: short, plain, sentence case.
