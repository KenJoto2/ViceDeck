# Changelog

All notable changes to ViceDeck are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) for `launcher_version` (in `app/config.example.json`).
Release tags (`vX.Y.Z`) trigger `.github/workflows/release.yml`.

## [Unreleased] — round 2

### Added
- **Community repo list in version control**: `community/repos.json` (+ byte-identical `ui/` copy for Pages),
  `tools/community.py` (`add` / `validate` / `list` / `accept` / `sync` / `from-issue` / `check-remote`),
  rules in `app/community_repos.py`. Accepted entries merge into the catalog with a COMMUNITY badge and a
  Community filter chip; curated entries always win; unknown or incompatible licenses stay blocked from merges.
- **Share to Community** in Repositories: prefilled "Suggest a repo" GitHub issue, JSON snippet, or CLI line for a PR.
- **GitHub intake**: issue form `repo-submission.yml`; `community.yml` validates PRs and turns labeled
  submissions into pending PRs after checking the repo on GitHub (exists, not archived, pushed within 365 days,
  not a duplicate) and commenting the result; failed submissions are closed with a reason.
- **Daily discovery**: `discover.yml` + `tools/discover_candidates.py` search GitHub for keywords/topics in
  `community/discovery.json`, rank by 7-day star growth and open one rolling review PR (`discovery/daily`).
  Candidates are review-only and appear under a Candidates chip with + Watch / Suggest.
- **Live list**: the deck fetches `community/repos.json` + `candidates.json` from the followed repo on
  raw.githubusercontent.com (validated, cached ~6 h, bundled fallback); Pages uses its own repo's raw files.
- **First-class forks**: guided ⑂ Fork modal (fork → Follow my fork sets `launcher_upstream` → rename edition →
  Pages → release tags), "Edition · following owner/repo" line in Settings, `FORKING.md`, `CONTRIBUTING.md`.
- **Living ViceDeck MegaFork**: repo-family research (`app/repo_intel.json`, `docs/REPO_FAMILIES.md`), versioned
  per-family recipe (`megafork/vicedeck-living.json`), `/api/megafork/recipe` and living-build API, MegaFork Studio card.
- **Restart to Update** UI: stateful topbar/Home/Session indicators, staged progress, serialized and verified updates.
- **Setup wizard and guided tour**: live game-exe check, GPU-based preset, "Get a runtime" step (download or
  clone & build with live log and Cancel), preflight with fix-it actions ending on Play; 8-stop spotlight tour.
- **Guide tab + GUIDE.md rewrite** (12 searchable sections incl. P2P walkthrough, troubleshooting, FAQ, glossary).
- **P2P**: per-message delivery status ("sent to N/M" with reasons), peer connection Test, node address hints,
  `tools/p2p_smoke.py` two-node check (30 steps).
- **News / X accounts**: shared handle list `app/news_sources.json` (+ `ui/` copy) edited with
  `tools/news_sources.py`; personal follows stay in config.json; offline samples are labelled, never attributed.
- **Pages demo fidelity**: curated list re-synced from `ui/config.example.json` each load, repo README peek,
  stats snapshot `ui/data/repo-stats.json` (`tools/refresh_repo_stats.py`), clearer download fallbacks.
- Community health files: `SECURITY.md`, `CODE_OF_CONDUCT.md`, this changelog, PR template, bug/feature issue
  forms, Dependabot for GitHub Actions.

### Fixed
- **Runtime downloads are robust** (`app/runtime_fetch.py`): retries with backoff for dropped/slow connections and
  cut-off downloads; when GitHub's anonymous API limit (60/hour per network) is used up, falls back to the public
  release page; scans recent releases and pre-releases for a Windows build instead of failing on the newest one;
  .7z via 7-Zip or Windows tar; extracts into a staging folder and swaps it in only when it holds a runtime .exe
  (a bad download never breaks a working runtime); pins unusually named runtime exes; plain error + next step.
- **Play fetches a missing runtime automatically** and retries once; runtimes that must be built locally
  (Project Mandy) say so and open the wizard's Get a runtime step.
- **Existing installs now receive runtime fixes**: corrected runtime fields from `config.example.json`
  (display flags, launch templates, exe names, env prefixes) are migrated into config.json unless the user
  changed them; this removes the `--windowed` argument error VIctory-family runtimes hit on Play.
- Update sensor leaves anonymous GitHub quota free for downloads (4 repos per cycle without a token, pauses
  when fewer than 15 requests remain).

### Changed
- `launcher_upstream` defaults to `KenJoto2/ViceDeck`; forks change it in Settings or the Fork dialog.
- Release manifest stamps the source commit; fresh ZIP installs use it as the installed SHA.
- Runtimes with `"display_flags": false` no longer get `--windowed` / `--fullscreen`; config corrections for
  several runtime families and licenses.

## [2.3.0] — 2026-11-28 — round 1 (hardening)

### Security
- Session-token auth on the local API (`vd_session` cookie / `X-ViceDeck-Token`), Host/Origin checks,
  JSON-only POST bodies, 500 handling.
- HMAC-signed P2P mesh with the secret in `.vicedeck.local.json`, trusted-only relay, abuse limits.
- Secret-looking config keys redacted from `/api/state`, exports and diagnostics; secrets stripped from
  `vicedeck_mp.json`.
- Agent plans stored server-side and executed once by `plan_id`; `approve_commit` tool removed.
- Mod ids validated, mod deletion confined to the overlay root, hardened config import and mod archive install;
  save restore never runs on Play and keeps timestamped backups.

### Added
- SPDX license firewall for combines and MegaForks; full-history MegaFork per code family (unrelated donors skipped).
- ff-only git self-update, boot-health marker and `vicedeck_window.py --server-only` watchdog with crash rollback;
  ZIP updates prune stale files and keep a rollback record.
- `tools/build_release.py` (light release ZIP + manifest + sha256), `tools/make_repo_zip.py`,
  `tools/fresh_install_check.py`; CI (Ubuntu + Windows, Python 3.10/3.13, ruff, pytest, node --check,
  release build + fresh-install check) and the tag release workflow; pytest suite.
- Runtime `family` fields in config; honest Warehouse config templates; rising-repos ranking.

### Fixed
- Launch refuses to start without a runtime; safe Popen, env twins, runtime-arg placement, verified release
  downloads, job cancel; own process group on POSIX so Stop never kills the launcher.
- Launchers: `.bat` ERRORLEVEL parse-time bug, `--port` validation, `py -3` first, pause on errors; CRLF `.bat`.
- `dev.py` watches all `app/*.py` with crash back-off; desktop wrapper uses a configurable port and a real
  `/api/health` check.
- Docs: license/Python/tab/repo-count drift, honest update and Warehouse wording, security model and fresh
  install sections.

[Unreleased]: https://github.com/KenJoto2/ViceDeck/compare/v2.3.0...HEAD
[2.3.0]: https://github.com/KenJoto2/ViceDeck/releases/tag/v2.3.0
