# Contributing to ViceDeck

Thanks for helping. The most common contribution is **dropping a repo link** so other players see it in their
Repositories tab. You can do that in two ways; both end up as a line in `community/repos.json`, which lives in
version control like everything else.

## How the community list works

| File | What it is |
| --- | --- |
| `community/repos.json` | The list. One entry per GitHub repo, sorted by name. |
| `ui/community/repos.json` | A byte-identical copy that the GitHub Pages preview reads. `tools/community.py` writes both; CI fails if they differ. |
| `app/community_repos.py` | The rules: URL normalization, validation, and how entries merge into the catalog. |
| `tools/community.py` | The command-line tool for adding, validating and accepting entries. |

Each entry looks like this:

```json
{
  "repo": "owner/name",
  "url": "https://github.com/owner/name",
  "submitted_by": "your-handle",
  "note": "One line: what it does, which GPU it targets",
  "family": "victory",
  "vendor": "nvidia",
  "category": "fork",
  "license": "GPL-3.0-or-later",
  "added": "2026-11-28",
  "status": "pending"
}
```

`family`, `vendor` (`nvidia`, `amd`, `cross`, `standalone`), `category` (`main`, `megafork`, `fork`, `standalone`) and
`license` (an SPDX id) are optional. New entries start as `pending`. A maintainer changes them to `accepted`.

When ViceDeck starts, it merges the **accepted** entries into the curated catalog with a **COMMUNITY** badge. There
is also a **Community** filter chip in Repositories. Some rules apply:

- Curated entries in `app/config.example.json` always win. A community entry never overwrites one, and the CLI won't
  add a repo that is already curated.
- **License firewall:** if an entry has no license, or its license isn't GPL-3.0 compatible, it is shown with a
  **LICENSE REVIEW** tag and kept out of Aggregate, combine and MegaFork merges. To lift that, record a compatible
  SPDX id with `accept --license`.
- Only GitHub repositories are accepted. `https://`, `git@github.com:` and `owner/repo` forms are all normalized to
  `owner/repo`.

## From submission to everyone's deck

```
submit ──► bot checks ──► pending PR ──► maintainer merges ──► every deck updates within ~6 h
```

1. **Submit.** Use the *Suggest a repo* issue form on GitHub (https://github.com/KenJoto2/ViceDeck/issues/new/choose for
   the main project), the **📣 Share to Community** button in the app, or **Suggest** on a discovery candidate.
2. **Bot checks.** `community.yml` parses the form and calls the GitHub API for the repo. It checks that the repo
   exists and is public, that it isn't archived, that it was pushed within the last 365 days, and that it isn't
   already curated or listed (renamed repos are followed). It records the stars, the last push date and the SPDX
   license GitHub reports. The result is posted as a comment on your issue. If a check fails, the issue is closed
   with the reason.
3. **Pull request.** If the checks pass, the bot opens a PR (`community/issue-N`) that adds the repo as `pending`,
   with the check summary in the PR body.
4. **Merge.** A maintainer confirms the description and the license, runs `accept` (or edits `status`), and merges.
5. **Everyone's deck updates.** No release is needed. With **Live list** on (the default, next to the Community
   strip in Repositories), each deck fetches `community/repos.json` and `community/candidates.json` from the repo it
   follows on raw.githubusercontent.com, at most every ~6 hours or right away with **↻**. Fetched lists are validated
   and cached in `workspace/cache/community_live.json`, and the deck falls back to the bundled copy when offline. The
   GitHub Pages preview reads its own repo's raw files the same way.

### Daily discovery (staying current)

`discover.yml` runs every day, and also on demand from the Actions tab. It runs `tools/discover_candidates.py`, which
searches GitHub for the keywords and topics in `community/discovery.json`:

- It keeps only repos with at least `min_stars` stars that were pushed within `pushed_within_days`.
- It drops anything already curated, already on the community list, archived, or listed under `rejected`.
- It ranks the rest by 7-day star growth, using the per-day star history kept in `community/candidates.json`.
- It updates **one** rolling review PR on branch `discovery/daily`.

Candidates are **review-only**. They never enter the community list by themselves. In the deck they appear under the
**Candidates** chip with **+ Watch** (your own watchlist) and **Suggest** (opens the issue form). To hide a candidate
for good, add it to `rejected` in `community/discovery.json`. Offline test run:
`python tools/discover_candidates.py --fixtures tests/fixtures/discovery --dry-run`.

## Path 1: issue form (no git needed)

1. In ViceDeck, drop or paste repo links in **Repositories → Watchlist & Drop**, tick rows, or select some, then click
   **📣 Share to Community**. Or use **Suggest a repo ↗** on the web preview.
2. Click **Open prefilled issue ↗**. GitHub opens the *Suggest a repo* form with everything filled in. Submit it.
3. The `community.yml` workflow checks the repo on GitHub, comments the result, and opens a pull request that adds it
   as `pending`. A maintainer reviews the PR, checks the license and merges it.

The issue goes to whatever repo your ViceDeck follows (`launcher_upstream` in Settings → App, Updates & Edition).
Forks get submissions on their own repo, so nothing points back at a single upstream.

## Path 2: pull request with the CLI

```bash
git clone https://github.com/<you>/<your-fork>.git && cd <your-fork>
python tools/community.py add https://github.com/owner/name --by your-handle --note "8GB VRAM guard for RTX 30xx" \
    --family victory --vendor nvidia --category fork --license GPL-3.0-or-later
python tools/community.py validate
git checkout -b add-owner-name && git commit -am "community: add owner/name" && git push -u origin HEAD
```

Then open a PR. The **Share to Community** dialog in the app also gives you this exact `add` line and a JSON snippet
under **Copy CLI** and **Copy JSON**.

Other commands:

```bash
python tools/community.py list [--status pending|accepted]
python tools/community.py accept owner/name --license MIT   # maintainers
python tools/community.py sync                              # rewrite both copies canonically after a hand edit
```

`validate` exits with a non-zero code if it finds a problem: a malformed slug, a non-GitHub host, a duplicate, a repo
that is already curated, a bad date or enum, unsorted or non-canonical JSON, or the two copies being out of sync. CI
runs it on every PR that touches `community/`.

## For maintainers: one-time GitHub setup

- **Settings → Actions → General → Workflow permissions:** turn on *Allow GitHub Actions to create and approve pull
  requests*. Without it, the intake bot can't open PRs.
- Create the labels: `repo-submission` (the issue form applies it, but the label has to exist first) and `discovery`
  (the daily candidates PR uses it; without it the PR is opened unlabeled).
- Workflow permissions:
  - The intake job needs `contents: write`, `pull-requests: write` and `issues: write` (to comment and close).
  - The discovery job needs `contents: write` and `pull-requests: write`.
  - Both use only the built-in `GITHUB_TOKEN`; no secrets are required.
- PRs opened by the bot with `GITHUB_TOKEN` don't trigger other workflows, so the bot runs `validate` itself before it
  pushes. To get CI on a bot PR, close and reopen it.
- Reviewing the discovery PR: merge it to publish the ranking (decks then show the new candidates), or close it to
  skip a day. Either way, nothing is accepted automatically.
- To check a submission by hand:
  `gh api repos/owner/name > api.json && python tools/community.py check-remote --slug owner/name --json-file api.json`.

## Code contributions

- Python is stdlib-only, version 3.10 or newer. Windows is the primary target.
- Before opening a PR, run these:
  `python -m py_compile app/*.py tools/*.py`, `node --check ui/app.js`, `ruff check app tools tests`,
  `python -m pytest -q`.
- `app/config.example.json` and `ui/config.example.json` must stay byte-identical.
- The GitHub Pages preview (`ui/` with no backend) must keep working.

Want your own edition instead? See [FORKING.md](FORKING.md).
