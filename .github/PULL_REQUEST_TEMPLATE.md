## What does this change?

<!-- One or two sentences. Link the issue it closes, e.g. "Closes #123". -->

## Type

- [ ] Community repo (only `community/repos.json` + `ui/community/repos.json`, made with `python tools/community.py add ...`)
- [ ] Bug fix
- [ ] Feature / UI
- [ ] Docs
- [ ] Workflow / tooling

## Checklist

- [ ] `python -m py_compile app/*.py tools/*.py`
- [ ] `node --check ui/app.js`
- [ ] `ruff check app tools tests`
- [ ] `python -m pytest -q`
- [ ] `python tools/community.py validate` (if `community/` changed)
- [ ] `app/config.example.json` and `ui/config.example.json` are still byte-identical (if config changed)
- [ ] The GitHub Pages preview (`ui/` without a backend) still works (if UI changed)
- [ ] No secrets, tokens, game files or other copyrighted assets are included
- [ ] `CHANGELOG.md` updated under **Unreleased** (for user-visible changes)

## Screenshots / notes for reviewers

<!-- UI changes: before/after screenshots. Anything risky: say how you tested it. -->
