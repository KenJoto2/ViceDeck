# CLAUDE.md

@AGENTS.md

## Notes for Claude Code

- `app/server.py` is ~9.6k lines and `ui/app.js` ~5k. Use Grep to find the function or route you need instead of
  reading the whole file.
- Ask before adding a dependency, changing the security model, or touching `app/updater.py`.
- When a change is user-visible, finish by telling the human exactly where to click in ViceDeck to see it.
- If the human pasted a ViceDeck **prompt bundle** (Dev Dashboard → Copy Prompt Bundle), treat its logs and env
  switches as the ground truth for their machine.
