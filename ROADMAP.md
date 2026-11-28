# ViceDeck roadmap

ViceDeck ships in **phase pushes**. Each phase ends with a push to `main` (and a release when it is worth one).
The same list lives in `app/milestones.json`, which the app shows under Milestones.

| Phase | Name | Status |
| --- | --- | --- |
| 1 | **Local repos & files + KLBF quick wins** (critical) | ✅ ready |
| 2 | Crash-proof shader pre-build & save safety | ✅ ready |
| 3 | Native runtime launches, benchmark & evolving profiles | ✅ ready |
| 4 | Upscaler, frame gen & VRAM auto-tier + launcher truth | ✅ ready |
| 5 | Readiness-first Home, runtime versions & launch timeline | ✅ ready |
| 6 | Compatibility verdicts, fps from runtime logs, command palette | planned |

## Phase 1: Local repos & files + KLBF quick wins
- **Add local repo / files** (Repositories card, Mods tab, setup wizard): a runtime checkout or build folder, a `.zip`,
  a single `.exe`, a mod folder or a preset `.json`. ViceDeck reads the files (never runs them) and tells you what it is,
  which family (VIctory / Leonida-Mandy / independent), how sure it is and why.
- **Find repos on this PC**: looks in Downloads, Desktop, Documents, GitHub/source folders and next to ViceDeck.
- Local runtimes play like any other: presets, Build (cargo / cmake), shader warm-up, license firewall. Rescan
  records each version it sees, so ViceDeck keeps a growing picture of each source.
- **KLBF Lab** (PastiiJay/klbf-lab, GPL-3.0-or-later) as an AMD runtime and watched repo, with two AMD presets
  ("FSR + Frame Gen" and "Safe, no SDK"). Credit to PastiiJay and the forks KLBF Lab credits.
- Runtimes with no download now say so plainly and offer a same-family runtime that has one, or Clone & Build.
- Preflight rows are marked **Required**, **Recommended** or **Optional**, each with one line on what to do.

## Phase 2: Crash-proof shader pre-build & save safety
Ideas credited to KLBF Lab: resume the pipeline pre-build after a driver crash, remember and skip pipelines that
crash, and back up saves before every launch.

## Phase 3: Native runtime launches, benchmark & evolving profiles
- **Runtime adapters:** every runtime starts the way its author does by default (e.g. `victory play`), keeping its
  tuned settings; ViceDeck only adds overrides the runtime supports, so it is never slower than the exe on its own.
  Presets are the opt-in Custom mode, and ViceDeck shows which settings a runtime ignores.
- Your own folders, runtimes, presets and repos are kept safe through updates, rollbacks, resets and a broken config.
- **Benchmark** (Settings → Workspace): a fixed-length run (1–5 min after a 30 s warm-up) that reports average fps,
  1% low, frame-time p99 and freezes from the runtime's own fps output, and says plainly when a run is not comparable.
- Every play session of a minute or more is recorded the same way, so results build up without extra effort.
- Results are kept per runtime, preset, GPU and driver. The wizard, preflight and the Benchmark card recommend the
  preset that did best on **your** PC (benchmarks count more than sessions; crashes count against a preset).
Method credited to KLBF Lab's BM-v1.

## Phase 4: Upscaler, frame gen & VRAM auto-tier + launcher truth
- Upscaling, frame generation and texture-budget overrides grouped by topic, shown only where the active runtime
  supports them (VIctory-NVIDIA `--dlss`, `--framegen`, `--fg-type`; KLBF Lab FSR frame gen and the no-SDK fallback).
- A guided AMD FidelityFX SDK setup (folder check, official link, never downloaded by ViceDeck); KLBF Lab's
  Series S start is guarded because it crashes without the SDK.
- VRAM tiers suggest a texture budget from detected video memory (one click in native mode, automatic in Custom).
- Launcher truth from the UX review: PLAY shows "Finish setup" until it can work, checks the game first and asks
  before downloads; native mode dims controls that have no effect; mod cards show per-runtime reach; sample posts
  never count as live sentiment; one default window size; GPU question when detection fails; "Find it for me".

## Phase 5: Readiness-first Home, runtime versions & launch timeline
- A Home game card: what PLAY still needs, the live launch timeline, or your last session with "Launch same again".
- Launch timeline: back up saves → stage mods → start runtime → compile shaders (first run) → in game.
- Session history (last 30) with fps and how each session ended.
- Runtime versions: the previous downloads are kept (last 2) and can be switched back to in one click.
- Deep links for every page and sub-page.

## Phase 6: Compatibility verdicts, runtimes' own benchmarks & command palette
- A verdict per runtime on your GPU (Plays / In game / Starts / Crashes / Not tried), built only from your own sessions and benchmarks.
- Runtimes that measure themselves are started in that mode and their result is read back: KLBF Lab BM-v1 (result JSON, only CERTIFIED runs compared) and VIctory-Hydra's world bench (`BENCH_RESULT`).
- Ctrl+K is a command palette: Play or Stop, open the log, run preflight, open the benchmark, switch runtime.

## Phase 7: A calmer Home, mod profiles, lighter navigation & the real launch matrix (in progress)
- ✅ Home on one animated background (replaceable image, drift or still, pauses while playing), decluttered.
- Named mod profiles with drag-to-reorder load order, fewer top-level pages, and every launch format (native, custom,
  dev docked) verified on a real PC with the game installed.

## Phase 8: A standalone window, every time
- ✅ Double-click `Launch-ViceDeck.bat` and ViceDeck opens in its own window: pywebview if installed, otherwise an
  Edge/Chrome app window (built into Windows 10/11). The browser is only the last resort or `--browser`.
- ✅ An install that already has a real game set skips the first-run wizard.

## Not planned
Code or binaries from repos that claim to use leaked console files are not added or copied.
