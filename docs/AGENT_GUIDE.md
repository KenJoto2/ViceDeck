# Make ViceDeck your own with an AI coding agent

You don't need to be a programmer to build your own ViceDeck edition. Fork it, open the fork in an AI coding agent,
paste a starter prompt, try the result in the launcher, and ship it. This page walks through that loop once. After
that it takes a few minutes per change.

In the app: **Guide → Make it yours with an AI agent** has these steps, a **Copy my setup** button and every starter
prompt with a **Copy** button.

## Two ways to customize

| | Settings only | Your own edition (fork) |
| --- | --- | --- |
| What | Presets, mods, theme, shortcuts, tracked repos, news follows, set in the app | Anything: defaults, new runtimes, new features, your name on it |
| Where it's stored | Your `config.json` and `workspace/` | Your fork on GitHub |
| Survives updates | Yes, always | Yes, and your users get your changes through Restart to Update |
| Needs an agent | No | Helps a lot |

If the app already lets you do it in **Settings → Customize & Theme**, **Mods** or **Repositories**, do it there.
Use an agent when you want to change what ViceDeck *ships*, or add something it can't do yet.

## What you need

- A GitHub account and **Git** (GitHub Desktop is fine).
- **Python 3.10+**, which you already have if ViceDeck runs.
- An AI coding agent. Any of these work, because they all read [AGENTS.md](../AGENTS.md):
  - **Claude Code** (terminal, desktop app, VS Code or JetBrains): reads `CLAUDE.md`, which imports `AGENTS.md`.
  - **OpenAI Codex** (CLI or IDE): reads `AGENTS.md`.
  - **Cursor**, **Windsurf**, **GitHub Copilot agent mode**, **Aider**, **Gemini CLI**: open the folder and start
    with the *Start here* prompt, which tells the agent to read `AGENTS.md`.

## The loop

### 1. Fork

Click **⑂ Fork** in ViceDeck's top bar, then **Open fork page ↗**, and fork on GitHub. Back in the dialog, paste your
fork's URL and click **Follow my fork**, so Restart to Update pulls from your fork from now on. Details:
[FORKING.md](../FORKING.md).

### 2. Get your fork onto your PC

In GitHub Desktop: **File → Clone repository**, pick your fork. Or in a terminal:

```bash
git clone https://github.com/<you>/<your-fork>.git
cd <your-fork>
git remote add upstream https://github.com/KenJoto2/ViceDeck.git   # the project you forked from
```

Work in this clone, not in the folder you play from. Your play folder keeps your saves and settings, and your clone
is where you build.

### 3. Open it in your agent

- **Claude Code:** `cd <your-fork>` then `claude`. Or open the folder in the desktop app or VS Code.
- **Codex:** `cd <your-fork>` then `codex`.
- **Cursor / VS Code / Windsurf:** **File → Open Folder**, then open the agent or chat panel in agent mode.

### 4. Paste the *Start here* prompt

In ViceDeck, open **Guide → Make it yours with an AI agent** and click **Copy** on **Start here**. Paste it into the
agent and fill in your goal. The agent reads the rules, runs the tests and tells you its plan without changing
anything. If the plan looks right, say "go ahead".

Then use the prompt that matches what you want: rebrand, theme, add a runtime, write a preset, make a mod, add news
sources, curate repos, fix a bug and more. They're all in [AGENT_PROMPTS.md](AGENT_PROMPTS.md).

**Copy** puts a short *About my setup* block at the top of the prompt: your edition name, the fork you follow, your
version, active runtime and preset, and your GPU. It never includes tokens, keys or your passphrase. For bugs, also
paste **Dev Dashboard → Copy Prompt Bundle**, which adds logs and env switches.

### 5. Test

Ask the agent to run the checks from AGENTS.md, or run them yourself:

```bash
python -m pytest -q
ruff check app tools tests
```

Then start ViceDeck from your clone in dev mode, which reloads when Python files change:

```bash
python app/dev.py
```

Click through the change the agent described. If something's off, tell the agent what you saw. Screenshots help.

### 6. Launch and play

Press **▶ PLAY** in the dev copy to try it with the game. When you're happy, commit and push:

```bash
git checkout -b my-change
git add -A && git commit -m "Describe the change"
git push -u origin my-change
```

Open a pull request into your fork's `main` on GitHub and merge it (or commit straight to `main` if you work alone).
Your play folder picks it up through **Restart to Update**, because it follows your fork.

### 7. Share it (optional)

- Tag a release so users on the **release** channel get it: the *Ship a release* prompt, or FORKING.md section 5.
- Turn on GitHub Pages for a web preview of your edition.
- Think a change would help everyone? Open a pull request to the original project too.

## Or: let Claude drive the deck you're playing

You don't have to fork to get help. **Developer Dashboard → Claude Console** connects Claude Desktop or Claude Code
to your running ViceDeck. Claude can read your status, logs and FPS, track goals like *steady 60 fps*, and, if you
turn on **Game control**, switch presets, run benchmarks and plan your own MegaFork. The console also has a prompt
area that runs Claude right inside ViceDeck. See [CLAUDE_CONSOLE.md](CLAUDE_CONSOLE.md).

## Keep your fork current

Every so often, paste the **Pull in upstream updates** prompt. The agent merges the original project's fixes into a
branch, keeps your edition settings, and tells you what changed. Or click **Sync fork** on GitHub when there are no
conflicts.

## What the agent will and won't do

`AGENTS.md` sets the rules every agent follows here. In short:

- It keeps the control API locked to your PC and behind the session token.
- It never puts tokens, keys or your passphrase in config, logs or commits.
- It changes shipped defaults (`app/config.example.json`), never your personal `config.json`, `workspace/` or saves,
  so updates can't wipe what you've set up.
- It only brings in GPL-3.0-compatible code and refuses code built on leaked SDK or game files.
- It runs the tests before it says it's done.

You're still the one who decides. Read what the agent proposes, and ask "why?" whenever a change surprises you. Use the
**Review before I push** prompt before anything goes public.

## Troubleshooting

| Problem | Try |
| --- | --- |
| The agent edits `config.json` | Remind it: "Follow AGENTS.md rule 8. Change app/config.example.json instead." |
| CI fails on `cmp app/config.example.json ui/config.example.json` | `cp app/config.example.json ui/config.example.json` |
| My new runtime or preset doesn't show up in my play folder | Its id must be in `_NEW_SHIPPED_ITEMS` in `app/server.py`. Existing installs only get new items that way. |
| The app says the session expired after a restart | Normal: the UI reloads once to pick up the new token. |
| The agent can't reach GitHub | Paste the README or license text into the chat yourself. |
| I broke my play folder | Use **Roll back** in the update panel within 10 minutes of an update, or point **Main ViceDeck Upstream Repo** (Settings → App, Updates & Edition) back at the original project. |
