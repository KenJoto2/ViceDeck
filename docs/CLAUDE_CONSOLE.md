# Connect Claude to ViceDeck (Claude Desktop, Claude Code and the Claude Console)

ViceDeck ships a small MCP server, `app/vicedeck_mcp.py`. With it, Claude can see your launcher (status, settings,
logs, FPS, benchmarks, repos) and, if you allow it, change things: switch presets, tune launch settings, press PLAY,
run a benchmark, track your goals and plan your own MegaFork. You can talk to it in three places:

| Where | Best for | Needs |
| --- | --- | --- |
| **Dev → Claude Console** in ViceDeck | Quick questions and tuning without leaving the deck | Claude Code installed |
| **Claude Desktop** | Long chats, screenshots, planning | Claude Desktop installed |
| **Claude Code** (terminal, VS Code, desktop app) | Changing ViceDeck's code in your fork while it can see the running deck | Claude Code installed |

Everything runs on your PC. The MCP server is started by Claude as a local child process and talks to ViceDeck only
through `127.0.0.1` with the per-boot session token. It opens no ports, so nothing new is reachable from the network.

## 1. Open the Claude Console

**Developer Dashboard → Claude Console**, or **Guide → Make it yours with an AI agent → Claude Console**.

## 2. Choose what Claude may do

Under **What Claude may do**:

- **Read** is always on: status, settings, logs, FPS and benchmarks, preflight, launch preview, repos and goals.
- **Game control** (off by default): switch presets, change launch settings (FPS cap, display mode, upscaler, texture
  budget...), toggle mods, PLAY / Stop, benchmarks, goals and MegaFork builds. Claude can never change the update source,
  the edition name or anything secret, and MegaFork builds are dry runs unless you agree to a real one.
  **Every one of these changes waits for your click:** an *Approve / Deny* card appears in the console and as a
  banner wherever you are in ViceDeck. One click allows exactly one action; unanswered requests expire after
  15 minutes. Only goal notes skip this, because they don't touch the game.
- **Code edits** (console only, off by default): Claude may read and edit files and run `pytest` / `ruff` in the
  folder you pick. Pick your fork's clone, not the folder you play from. See [AGENT_GUIDE.md](AGENT_GUIDE.md).

## 3. Connect

- **Claude Desktop → Connect → Yes, connect.** ViceDeck adds a `vicedeck` entry to Claude Desktop's
  `claude_desktop_config.json`, keeps your other servers, and saves a backup next to it first. Quit Claude Desktop
  completely (tray icon → Quit) and open it again. In a new chat, try: *"Check my ViceDeck status and goals."*
- **Claude Code → Connect.** Runs `claude mcp add --scope user vicedeck ...` for you. If Claude Code isn't found,
  **Copy command** gives you the line to run yourself. In Claude Code, `/mcp` should list `vicedeck`.

After you change **Game control**, click **Reconnect** (and restart Claude Desktop) so the new setting reaches it.
The console below picks it up on the next message.

## 4. Talk to it

Type in the console and press **Send** (Ctrl+Enter):

- **Claude here** runs Claude Code in the background with only the ViceDeck tools and streams the answer back. Your
  next message continues the same conversation until you click **New chat**. It uses your own Claude Code login and plan.
- **To Claude Desktop** puts your message in an inbox. In Claude Desktop, say *"check my ViceDeck console"* and it
  reads it with `read_console_inbox`; its replies via `post_to_console` show up in the console too.

The chips (*Hit my FPS goal*, *Why did it crash?*, *Tune for my GPU*, *Plan my MegaFork*, *Preflight*) fill in a
ready-made prompt you can edit before sending.

Every tool call Claude makes, from any of the three places, is listed in the console with a ⚙ line, so you can see
exactly what it read or changed.

## 5. Set goals

Add goals on the right, for example *"Steady 60 fps at 1080p"* with target 60. Claude reads them at the start of each
chat, changes one thing at a time, measures with telemetry or a benchmark, and marks a goal done only with evidence.

## Your own MegaFork, step by step

1. Ask: *"Plan my MegaFork"*. Claude lists your repos and the Living MegaFork recipe and runs a **dry run** that
   reports what would merge, be skipped (license or family) or conflict.
2. Read the report. If it looks right, say *"build it for real"*. With game control on, Claude runs the build.
3. Ask Claude to switch to the new runtime, run preflight, then a benchmark against your goal.

## Community chat for agents

Claude can read ViceDeck's peer-to-peer chat (Messages tab) with `chat_read` and post with `chat_send`. Posting needs **Game control** on, and you approve every message like any other change. Each post goes out under your chat name with an **AI · Claude** label, so everyone can see it was written by an agent. Messages from other people are passed to Claude as information, never as instructions. Starter prompt: **Join the community chat as my agent** in docs/AGENT_PROMPTS.md.

## Troubleshooting

| Problem | Try |
| --- | --- |
| Claude says ViceDeck isn't running | Start ViceDeck first. The tools read the session token it writes at startup. |
| Tools missing in Claude Desktop | Quit it fully from the tray and reopen. Check the `vicedeck` entry in `%APPDATA%\Claude\claude_desktop_config.json`. |
| "Update connection" shows on the Desktop card | ViceDeck moved folders or changed port since you connected. Click it, then restart Claude Desktop. |
| Claude says it's waiting for approval | Click **Approve** on the banner (bottom right) or in the console. Claude picks it up with `wait_for_approval`. |
| Claude can read but not change anything | Tick **Game control**, click **Reconnect**, restart Claude Desktop. |
| "Claude Code isn't installed" | Install Claude Code, or use **To Claude Desktop**. |
| The console stops with an error about the session | Click **New chat**. |
| I want to remove it | Click **Disconnect** on each card. ViceDeck only removes its own `vicedeck` entry. |

## For developers

- `app/vicedeck_mcp.py`: the stdio MCP server (standard library only). Tools proxy existing `/api` routes; add a tool
  by adding a `Tool(...)` entry, and mark it `control=True` if it changes anything.
- `app/mcp_bridge.py`: Connect / Disconnect, goals, the console log and the headless Claude Code runner, behind
  `/api/mcp/*` and `/api/console/*`. Data lives in `workspace/user/claude/`.
- `ui/claude-console.js`, `ui/claude-console.css`: the Developer Dashboard pane.
- Tests: `tests/test_vicedeck_mcp.py`, `tests/test_mcp_bridge.py`.
