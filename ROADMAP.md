# ViceDeck roadmap

ViceDeck ships in **phase pushes**. Each phase ends with a push to `main` (and a release when it is worth one).
The same list lives in `app/milestones.json`, which the app shows under Milestones.

| Phase | Name | Status |
| --- | --- | --- |
| 1 | **Local repos & files + KLBF quick wins** (critical) | ✅ ready |
| 2 | Crash-proof shader pre-build & save safety | ✅ ready |
| 3 | Native runtime launches, benchmark & evolving profiles | ✅ ready |
| 4 | Upscaler, frame gen & VRAM auto-tier | planned |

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

## Phase 4: Upscaler, frame gen & VRAM auto-tier
FSR / frame-gen settings where the runtime supports them, a guided FidelityFX SDK setup from AMD's official
release, and texture budgets picked from detected VRAM.

## Not planned
Code or binaries from repos that claim to use leaked console files are not added or copied.
