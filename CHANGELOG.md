# Changelog

All notable changes to ViceDeck are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) for `launcher_version` (in `app/config.example.json`).
Release tags (`vX.Y.Z`) trigger `.github/workflows/release.yml`.

## [Unreleased] — Crash banner names the real cause of an early exit

### Changed
- **"The game engine started and quit" now says why.** The crash banner shows the engine's own last error line (for example `error: unrecognized subcommand 'play'` or `memory allocation of 2097152 bytes failed`) and puts the matching fix first, instead of the generic checklist.
- **More exit codes explained:** 2 (engine build doesn't match the launch command), 101 (engine panic), 0xC000001D (CPU without AVX2), 0xC0000409 (engine aborted, usually out of memory), 0xC0000017/0xC000012D (out of memory), 0xC0000022 (blocked by Windows), 0xC0000006 (file couldn't be read from the drive), 0x80000003 (failed check), 0xC0000374 (memory corrupted by a mod or overlay).
- **On Windows, a crash also looks up which DLL Windows blamed** (Application log, event 1000). A Visual C++ file, the graphics driver, or an overlay such as RivaTuner or Discord each get their own fix. The module name is written to the session log and the Diagnostic ZIP.

## [Unreleased] — Repo catalog refresh (30 Nov)

### Changed
- **Repositories: fresh live check of every listed repo (30 Nov).** Stars, last push and releases are updated for all 25 curated repos and the community list (`ui/data/repo-stats.json` now carries a dated snapshot of 87 repos). Newest releases: VIctory-NVIDIA v2026.11.30.03, KLBF Lab v26.11.21, ScarlettPort v0.6.0.
- **16 new repos listed**, including edsuuu/VI-BR-PORT (8 GB NVIDIA build with launcher and engine zips), ITzNomadic/VIctory (RDNA 1 and GPUs without mesh shaders), KyleS98/VIctory-Neo, tshadofr/Leila, bymsec/victory-rx580, VIctory-BigCheese (16 GB RAM) and AMD/Linux forks. **15 more** wait for review (pending). Repos that credit code from forks GitHub removed, or Project Mandy, say so in their note; one that carries RAZDA4A-XEN fixes is watch-only with no license recorded, so it can never be combined.
- Kemerd/VIctory-NVIDIA-RT moved to **Kemerd/Broadside-RT**. boykopovar/AnyBox and SixM-labs/SixM are marked archived.
- The discovery scan skips 14 more Leonida re-uploads and spam "GTA 6 PC port" repos, and searches "xbox series runtime", "victory nvidia" and "victory amd".

### Removed
- Four repos deleted on GitHub (404): LakshanSivakumar/Native-Victory-macOS, Grimkaaah/Victory-Grimkaaah, zm0kiemedia/Neptune_VI, ZSlayerHQ/zslayer-pc-port-runtime. On existing installs only the untouched shipped Native-Victory-macOS entry is dropped; a copy you added or edited stays.

## [Unreleased] — Auto Controls: keyboard, mouse and controller together

### Added
- **Auto Controls mod, on by default.** Play with keyboard, mouse or a controller and switch any time; the game follows whichever you touch. Its card says what it does on your engine, read from each engine's source: most VIctory forks (VIctory-NVIDIA, fxceless, MiniVI, cool_fox, Vice-Tay, the megafork) already merge the keyboard and every controller into one pad; xcl and Project Mandy also add mouse look by default; on **Hydra** ViceDeck turns on its GTA-style keyboard and mouse look (`VICTORY_KBM_GTA`: WASD, mouse look locked with F2 or ~, Esc frees it, left/right click for the triggers) with the controller still live. Upstream VIctory and KLBF Lab turn the keyboard off while a controller is plugged in and have no setting for it, and the card says so; KLBF Lab opens its own launcher, so ViceDeck can't change it there.
- **Engine settings > Controls:** VIctory-NVIDIA's *Mouse and keyboard mode* (mouse look and `bindings.ini` keys; the controller is ignored while it is on), and Hydra's mouse look speed and invert.

### Changed
- The old **KBM + Mouse Camera** mod set `VICTORY_MOUSE_CAMERA`, which no engine reads. Unedited copies become Auto Controls on the next start; a copy you edited is left as it is.

## [Unreleased] — Finding the game: folders, zips and missing .exe files

### Fixed
- **KLBF Lab starts again from PLAY.** KLBF Lab v26.11.9 refuses to start from any launcher but its own (it showed *"KLBF Lab starts only from its own launcher"*). ViceDeck now hands off: PLAY opens `KLBF Lab.exe` from the downloaded release, with nothing added, and you pick the game folder, preset, upscaler, frame generation and benchmark there. Because nothing ViceDeck sets reaches it, its engine overrides, quick presets, FidelityFX card, profiles, mod settings and the runtime bench button are hidden or marked *set in its launcher*, Custom mode is off for it, and the setup wizard tags it *opens its own launcher*. If `KLBF Lab.exe` is missing, PLAY says so instead of starting `victory.exe`. Reported by Halthior.
- **Picking the game folder works.** The Setup Wizard (new **Pick the folder instead...**), **+ Add game files...** and Settings accept the folder you extracted the game into. ViceDeck searches it and its subfolders (nested `Game (1)/Game/Game` extractions too) and uses the game's `.exe` when one stands out, or lists the candidates, biggest first. Before, only the top level of a folder was checked.
- **Clear reasons instead of "not found".** A still-zipped download, a 0-byte `.exe`, a shortcut, a non-program file, an `.exe` copied away from its game files, and a game folder whose `.exe` Windows Security removed each get a plain-words message with the fix (Extract All, Protection history → Restore, put it back with the game files). A `.zip` or empty file can no longer be saved as the game.
- **Find it for me** also finds renamed copies (*miami* or *scarlett* in the name), searches one level deeper, and reports zipped downloads and game folders with a missing `.exe`.
- PLAY, preflight and the wizard reuse the same explanation when the saved `.exe` disappears later.
- **"The game closed right away" in plain words.** When the game engine quits in its first seconds, the red panel now says what most likely happened and what to do, in order: problems ViceDeck sees with the game files, clues from the engine's last log lines (missing Visual C++ file, a file blocked by antivirus, a missing game file, an unrecognised .exe, a graphics driver failure), then a short checklist (game files, Visual C++, Windows Security, graphics driver, Safe Mode, share the Diagnostic ZIP). Exit codes 0xC000007B and 0xC0000142 are explained too.

## [Unreleased] — Removed: the web link pairing

### Removed
- **"Connect to my PC" from the website** (the Preview banner with Connect to my PC / Get ViceDeck), the `vicedeck://` link handler, the pairing endpoints and their CORS rules, the Settings > Web link card and the install-as-app manifest. ViceDeck runs only from its own window again. The `vicedeck://` entry an earlier build added for your Windows user is removed the next time ViceDeck starts.

## [Unreleased] — Phase 19: Messages opens on the ViceDeck Fluxer community

### Added
- **Messages > Community** shows the official ViceDeck Fluxer (releases, builds, mods, help) as a read-only feed, with **Join on Fluxer** to take part. The feed comes from a public read-only relay; the bot token never ships in ViceDeck. When the relay can't be reached, the tab says so and offers Retry.
- **Messages > P2P & Servers** keeps the peer-to-peer chat (including Claude's labelled agent posts) as a side tab, with an unread count. Your last choice is remembered.

## [Unreleased] — Phase 18: Port Tracker

### Added
- **Port Tracker tab** (sidebar, under Home): "How close are we to 1:1 for any PC?" A six-stage progress ladder (Boots, Menus, In world, 20+ fps, 30 fps for 10 min, 1:1) instead of a made-up percentage, your PC's last session (fps, VRAM and RAM peaks), and a runtime leaderboard that puts your measured fps next to PortWatch's number. Every number is tagged **Measured on your PC**, **Verified by PortWatch** or **Claim**; claims are shown but never fill a stage or win a ranking. Server: `app/port_tracker.py`, `/api/port-tracker`; UI: `ui/port-tracker.js`, `ui/port-tracker.css`.
- **Runtime drill-down**: click a row for its best fair run, recent results, PortWatch's highlights and blockers, how many settings its source really reads, and plain-language "Why is porting hard?" cards (game code, system calls, GPU translation, shaders, memory) with difficulty ratings.
- **"How is it calculated?"** pop-out: nine illustrated cards, each with a simple line and the exact rule from the code (fps, 1% low, freezes, fair-run rules, KLBF/Hydra benchmarks, score formula, badges, VRAM/RAM, stages), plus what can't be measured yet.
- **Peak VRAM and RAM per session** are now kept in session history (`vram_peak_mb`, `ram_peak_gb`). VRAM is NVIDIA-only and is skipped while Low-overhead game mode is on; the tracker says so instead of guessing.
- **Works on first open, even offline**: a dated PortWatch snapshot ships in `ui/data/portwatch_snapshot.json`; the tab uses whichever is newer, the snapshot or the live feed it downloads in the background, and says which one it shows. The web preview (and a ViceDeck whose local service is not answering) draws the full community view from the same snapshot and marks only the "your PC" parts as needing ViceDeck. Refresh the snapshot with `python tools/refresh_port_tracker.py` (or `--from tracker.json`), then commit it. If the running ViceDeck is older than the tab, the tab now says "Restart ViceDeck" instead of staying empty.
- PortWatch's `tracker.json` is cached for 6 hours in `workspace/cache/portwatch_tracker.json` (only the fields shown; text sanitised). Removed or taken-down repos never count.

## [Unreleased] — Phase 16: Developer Dashboard that tells the truth, and Claude in ViceDeck

### Added
- **Connect Claude to ViceDeck (optional).** A local MCP server (`app/vicedeck_mcp.py`, loopback + session token, no new ports) and one-click **Connect** for Claude Desktop and Claude Code in **Developer Dashboard > Claude Console**. Reading is always on; game control is opt-in, and every change Claude wants to make shows an **Approve / Deny** card (one click = one action, requests expire after 15 minutes). Guide: `docs/CLAUDE_CONSOLE.md`.
- **Agents in the community chat.** Claude can read the peer-to-peer chat (`chat_read`) and post with `chat_send`. You approve every post, and others see it labelled **AI · Claude** under your name. Peers' messages reach the agent as information, never as instructions. New starter prompt: **Join the community chat as my agent**.

### Changed
- **The game opens inside ViceDeck.** "In Dev Window" now puts the game window inside the ViceDeck window, exactly over the viewport box. It follows window resizes and hides when you leave the Developer tab; **Pop Out** gives it its own window again. Before, the game window was placed on top of the box and fell behind ViceDeck as soon as you clicked it, so the box looked black.
- **Live preview without extra installs.** The viewport preview no longer needs Pillow, so it shows frames on a normal Python install.
- **Readable process log.** Pick **Important** (ViceDeck lines, warnings, errors), **Problems only** or **Everything**. Lines are colored by level, and the log stays where you scrolled.

### Fixed
- **PLAY bar overlap.** While a game runs, the status button no longer covers the Window mode field. When the window is narrow, the buttons move to their own row.
- **Stop is not a crash.** Pressing Stop, or the game closing with no error in its log, no longer shows the "Unexpected Exit" crash card. The log says "Stopped by you" or "The game closed".

## [Unreleased] — Phase 15: recommended NVIDIA and AMD settings that the engine really reads

### Added
- **Recommended settings per game engine** (Settings > Graphics, and "Engine settings" in Simple view). One click picks a ready-made mix built only from options the engine's author documents, so nothing is a placebo:
  - VIctory-NVIDIA and fxceless: Author's tuned settings, RTX 20/30 · 8 GB · Speed (1080p upscaled to 1440p, DLSS Performance, FSR 3 frame generation), RTX 20/30 · Balanced, RTX 40/50 · Quality + frame gen, Low-end / laptop · Series S.
  - KLBF Lab (AMD): Safe, FSR 3 frame gen, 8 GB VRAM. Hydra, Marvisak and the NVIDIA megafork: Series X / Series S / 8 GB.
  - The pick that fits your graphics card is marked "for your GPU".
- **Get NVIDIA DLSS files / Get AMD FSR 3 files** buttons run the engine's own `get-dlss` / `get-fsr` (from NVIDIA's and AMD's GitHub) when you click them.

### Fixed
- In Simple view the "Graphics profile" picker is replaced by the engine's own settings while the engine uses them, because ViceDeck profiles have no effect then.
- Background jobs get no console input, so a helper that asks a question can't hang either.

## [Unreleased] — Phase 14: the game starts again, and ViceDeck says what is really happening

### Fixed
- **The game never appeared.** The VIctory engine asks "Download them now? [Y/n]" (NVIDIA's DLSS files) and "Turn MFG Unlocker on? [y/N]" on its console before the game starts. ViceDeck reads that console through a pipe, so nobody could answer and the game sat invisible at 0% CPU until it was killed. ViceDeck now answers No to these questions at start, so the game opens; nothing is downloaded without you. `victory get-dlss` fetches DLSS later.
- **"Playing..." while nothing was on screen.** The play bar now shows Starting... until the game window exists, and Not responding (with how long) when the process is frozen, from the same watcher that writes the Dev log.
- **Dev log spam.** "[watch] frozen: no output N s" was written every 3 seconds; it now appears when the state changes and at most once a minute while it stays the same.

### Added
- **Own taskbar icon.** The ViceDeck window gets its own taskbar button and the ViceDeck icon instead of grouping under Edge or Python.

## [Unreleased] — Phase 13: a News feed that looks like ViceDeck and does something

### Changed
- **Community feed.** Each post has a line icon and an accent color for its source (PortWatch amber, GitHub violet, X and feeds pink). The header names the source and what happened ("PortWatch · new effort spotted", "GitHub · new commits"), the repo is the title, and hashtags are no longer repeated. Sentiment only shows when a post reads positive or negative. PortWatch posts show their substance score as a small bar.
- **Actions on every post:** Open (on GitHub), **Follow** (adds the repo to Repositories > My list without leaving News; shows "Following" once added), View post, and Copy link.
- **Source chips with counts** (All, PortWatch, GitHub, X & feeds) replace the sentiment filter. Search stays.
- Section headers have small icons. ViceDeck updates show a colored kind label (Release, Mods, PortWatch) with a matching icon.

## [Unreleased] — Phase 12: Simple and Advanced settings, and a GAME FILES button

### Changed
- **Settings opens in Simple.** One page with what changes your game: game engine, where graphics settings come from (the engine's own or your profile), graphics profile, game window and size, frame rate limit, four "while you play" options, and automatic updates. Changes save as soon as you make them. Settings the engine ignores stay greyed out, the same as in Advanced. **Advanced** is the full page as before (launch options, multiplayer, folders, environment, theme). The choice is remembered, and links into a specific Advanced section (tour, Guide, search) switch to Advanced by themselves. (`ui/settings-simple.js` mirrors the real controls, so there is one save path.)
- **PLAY bar: TITLE is now GAME FILES.** With no game chosen it is a single **+ Add game files…** button. Once you pick the .exe it shows that file's name, with "Add or change game files…" in the same menu. The placeholder "Miami Simulator" entry is gone.

## [Unreleased] — Phase 11: setup anyone can finish, and calmer Repositories and News

### Changed
- **Setup is three steps and ends ready to play.** 1) *Your game*: "Find it for me" or "Choose the file myself". 2) *Game engine*: ViceDeck shows the one it picked for your graphics card (for an RTX card, the VIctory-NVIDIA prebuilt) with a single **Download and set up** button; **Next** says "Download and continue" and downloads it if you haven't. 3) *Play*: only what still blocks PLAY, then a big Play button. Graphics settings, other engines, folders and starter mods are still there, folded under "more" links. Before, you could finish setup without ever downloading an engine, which left Home saying "Get a runtime".
- Plain words: "runtime" is now "game engine" in setup, Home and the PLAY bar ("PROFILE · ENGINE DEFAULTS", "SET BY ENGINE").
- **Repositories redesigned.** A short header with **+ Add repo** and **Refresh**, four tabs (My list, Find new, Updates, Build your own), one list with filters above it and bulk actions below it, and adding repos (paste, details, from this PC) in one card that opens from + Add repo. The community list is one line at the bottom.
- **News simplified.** A one-line community mood, the posts feed, and ViceDeck updates side by side. Following accounts and links fold away. Posts read Positive / Neutral / Negative instead of Bullish / Cautious.

### Removed
- **Project Mandy is no longer featured.** The spotlight card, Home slide, kicker text, sidebar shortcut and "featured" badge are gone (a one-time migration, `server.defeature_mandy`). Mandy stays in the list as a normal repo and engine.

## [Unreleased] — Phase 10: pick your game and profile from the PLAY bar, and a service that never freezes

### Fixed
- **Setup "Next" stuck / "background service is not answering".** Every state refresh counted the files in the game folder with a full recursive scan while holding the service's lock. When the game exe sits in a big folder (for example Downloads\WideSpace), that scan took minutes and froze every other request, so the wizard's Next timed out. Folder sizes are now counted with a capped scan (at most 4,000 entries or 0.25 s) and the game folder is not scanned at all; the shader-cache status and the saves list are capped the same way. `/api/state` now answers in well under a second even when the game folder holds hundreds of thousands of files. (`server._bounded_dir_stats`; tests in `tests/test_games_profiles.py`.)

### Added
- **TITLE menu:** lists your games, plus **+ Choose game .exe...** (opens the file picker and makes that exe what PLAY starts) and **Run setup...**. Picking a title really switches the exe PLAY launches. Titles you add are kept across updates; shipped placeholder titles with no game behind them are hidden. (`/api/games/add`, `/api/games/select`)
- **PROFILE menu:** **+ Save as new profile...** copies the current profile into one of your own (kept across updates), and **Manage profiles in Settings...**. In native launch mode PROFILE is no longer locked: you can still pick or save profiles, the label says they are not applied, and **Use profiles at launch** switches the runtime to ViceDeck settings mode so they are. (`/api/presets/save-current`)
- **Multiplayer** is disabled, with the reason in its tooltip, when the active runtime does not read ViceDeck's multiplayer settings (`mp_reach` in `/api/state`).
- Narrow windows (below 860 px) turn the sidebar into an icon rail so the PLAY bar keeps its room.

## [Unreleased] — Phase 9: setup that never stalls, a play bar that fits, no placebo controls

### Fixed
- **Setup wizard Next can no longer fail silently.** It shows "Saving...", waits at most 15 s, and if the step could not be saved it says why in the wizard (for example when ViceDeck's background service has stopped) instead of doing nothing. A render error after a successful save no longer blocks moving to the next step. When the backend stops answering, the app keeps the last good screen and says so once, instead of rendering an empty state.
- **The PLAY bar fits any window size.** Its controls sit in a grid that moves to two rows below 1240 px, labels and values truncate cleanly, and Single Player / Multiplayer are never cut off.
- A config-recovery notice called an undefined function and could break the state refresh.

### Changed
- **No placebo controls in Settings and the PLAY bar.** In native launch mode (the runtime's own settings) the footer WINDOW MODE, and Settings → FPS cap, shader backend, upscaler, ray tracing, texture pool, the four engine checkboxes, process priority, P-core pinning, window size and display mode are disabled with a "set by runtime" / "off in native mode" tag, because ViceDeck really does not apply them there. In Custom mode, each engine control the active runtime does not read (per `app/runtime_caps.json`) is dimmed and tagged "no effect here", with the runtime named in the tooltip. (`/api/settings/reach` now returns `controls`; `server.control_reach`.)
- The Home news card no longer calls PortWatch, GitHub and RSS posts "X / Twitter sentiment": it reads **Community pulse** and names its sources, and its preview text is never a built-in sample.

## [Unreleased] — Phase 8: a standalone window, every time

### Fixed
- **ViceDeck opens in its own window again instead of your browser.** `pywebview` is optional and the launcher never installs it, so on a PC without it ViceDeck used to fall back to a small Tk controller plus your default browser. The window host now tries, in order: the frameless pywebview window, then an **Edge (or Chrome/Brave) app window** with no tabs or address bar (Edge ships with Windows 10/11, so nothing to install), and only then the browser. The app window uses its own profile in `%LOCALAPPDATA%\ViceDeck\app-window`, outside the ViceDeck folder, so updates and re-downloads never reset it. Closing the window stops ViceDeck as before. In the app window ViceDeck's own min/max/close buttons hide, since the window has a normal title bar. (`app/vicedeck_window.py`: `launch_app_window`, `app_window_args`; tests in `tests/test_window_host.py`.)
- **pywebview that is installed but cannot start** (missing WebView2 or pythonnet, unsupported Python) no longer crashes the launcher; it falls through to the app window.
- **The setup wizard no longer reopens on every start** for an install that already points at a real game exe but never saved the wizard's final step. (`tests/test_first_run.py`)

### Changed
- `--check` also reports which app-window browser was found. Settings → App → Window Host Mode *Auto* now reads "own app window (pywebview, else Edge/Chrome app window)". README and GUIDE describe the new start flow and add two troubleshooting rows (opens in browser; presets gone).

## [Unreleased] — Phase 7 (part 4): updates that never dead-end, and a clear Home

### Fixed
- **Updating a git install with local edits no longer stops at "uncommitted changes".** ViceDeck now fetches first and sorts every changed file: files already identical to the update (ignoring line endings) are just updated; files only you changed are kept across the update; files both you and the update changed take the update's version. If you edited anything, the update dialog lists the files and offers **Keep my changes and update** or **Use the update's files**. Either way every changed file is copied to `workspace/backups/local-changes/<time>/` first (last 5 kept), untracked files an update would add are handled the same way, and protected user paths (config, workspace, added folders, secrets, chat) are never touched. A failed fast-forward or syntax check puts your files back exactly. A folder that was `git init`-ed from a download (no history shared with upstream) is updated through the ZIP path (backup, syntax check, rollback) and then follows upstream, so later updates fast-forward normally. (`updater.classify_local_changes`, `set_aside_local_changes`, `restore_local_changes`; tests in `tests/test_update_local_changes.py`.)

### Changed
- **One place to restart for an update:** the top-bar button. The Home "update ready" banner and the Session panel's Restart button are gone (the Session panel just says an update is ready). Settings → App says "Check for updates…", and Ctrl+K "update" clicks the top-bar button.
- **Home is clear:** the title block (kicker, big title, runtime line), the Setup button, the ⋯ menu and the quick-shortcut chips were removed. Everything they opened is still there: the setup wizard (Settings, Guide, the game card's setup steps, Ctrl+K), Paths & files (Settings, Ctrl+K), Fork (top bar, Ctrl+K), Change Home background (Settings → Customize, Ctrl+K), Project Mandy (Repositories spotlight, Ctrl+K) and your quick shortcuts (Ctrl+K, by name). The runtime name stays on the game card. The web demo keeps its Download button.
- **Top bar:** the Focus button is gone. Ctrl+K "Focus the game window" and Developer → game viewport → Pop Out do the same.
- **First run is friendlier:** the setup wizard no longer opens on a red "File not found" for the shipped placeholder path; it says the game is not set yet and how to find it. **Find it for me** also searches the folder ViceDeck sits in (people often unzip it next to the game) and OneDrive Desktop/Documents, and when nothing is found it says so in the wizard, not only in a toast.
- **Repo watcher:** crossducking/RAZDA4A-XEN is now on the built-in list (aimed at lower-end rigs, fixes foliage pop-in; a tester reports a steady 30 fps at 1080p). Its README says it is built on leaked files; ViceDeck only watches it and never copies its code.
- **The Home news card is roomier and has thumbnails:** a repo's GitHub preview card for upstream updates, shipped art for presets, telemetry and releases, and a family glyph otherwise.

## [Unreleased] — Phase 7 (part 1): an animated Home background and a calmer Home

### Added
- **Animated Home background** (`ui/home-bg.js`): the image fills Home (right of the side pane, above the PLAY bar) with a slow drift, a breathing sunset glow, an occasional light sheen and slight mouse parallax. Only `transform` and `opacity` animate, and it pauses while a game runs, when Home is not shown or the window is in the background, and for `prefers-reduced-motion`.
- **Home background setting** (Settings → Customize → Home background): *Default art* (`ui/assets/home-bg/default.jpg`, one replaceable file; if it is removed Home falls back to ViceDeck's skyline), *ViceDeck skyline*, or *My own image* (JPEG/PNG/WebP, resized to 2560 px at most and stored in `workspace/user/home-bg.*`, so updates and rollbacks keep it). Motion (slow drift / still) and Darken (0–70 %). `/api/ui/background`, `/api/ui/background/upload`, `/api/ui/background/pick`, `/api/ui/background/clear`; `ui_customization.home_bg`, `home_bg_motion`, `home_bg_dim`.

### Changed
- **Home is decluttered:** one full-height stage instead of a framed hero plus two cards. The title sits top left; **Setup** and a **⋯** menu (paths and files, fork your edition, change background) replace three buttons; the game card and a slimmer news dock sit at the bottom; **Quick mods** and **Community** moved into two buttons that open a panel on demand. On Home, the update banner is one line ("View changes" still lists everything).
- Pinned shortcuts no longer show their icon twice when the label already starts with it.
- **A livelier background:** on the default art the palm crowns sway gently (each crown is the same picture, masked and rocked a fraction of a degree around its trunk), a small flock of birds with flapping wings crosses the sky now and then, and soft haze drifts by. Birds also fly over the skyline; none of it runs on your own image, while a game runs, off Home or with reduced motion.
- **Sidebar:** dark smoked glass (a faint, heavily blurred hint of the Home picture under a near-opaque tint), larger labels (14 px, 42 px rows, rounder) and new bold, rounded minimalist icons.

## [Unreleased] — Phase 6: compatibility verdicts, runtimes' own benchmarks and a command palette

### Added
- **Compatibility verdicts** (`app/runtime_bench.py`): each runtime card and the Home card show how that runtime does on *your* GPU, from your own sessions and benchmarks: **Plays** (a benchmark at 25+ fps, or a 10+ minute session at 25+ fps), **In game** (reaches gameplay), **Starts** (no fps output seen), **Crashes** (the last starts all crashed before gameplay, with the reason) or **Not tried**. Hover a badge for why.
- **The runtime's own benchmark** (Settings → Workspace → Benchmark): when the active runtime measures itself, **Use the runtime's own bench** starts it in that mode and records what it reports. KLBF Lab: `KLBF_BENCH=bm-v1` (fixed 5:00 scene, input locked) and the `KLBF-Bench-BM-v1-*.json` it writes; only CERTIFIED runs are compared, PARTIAL and INVALID say why. VIctory-Hydra: `VICTORY_BENCH_WORLD_S`, read from its `BENCH_RESULT` line; Hydra prints no 1% low, so it is approximated from the p99 frame time and labelled "≈ from p99". The first start of a new build is shown but not compared (shaders compile during it). `/api/bench/runtime-start`; the bench blocks live in `app/runtime_adapters.json`.
- **Command palette** (Ctrl+K): type an action (play, stop, logs, preflight, benchmark, graphics, history, setup) or a runtime name to switch to it; Enter runs the top match and `>` lists every action.

### Changed
- Hydra's `BENCH_WORLD_ENTERED` line marks "Game running" on the launch timeline, and any fps line now counts as reaching gameplay in session history.
- Runtime benchmark results count as benchmarks for "Best for this PC".

## [Unreleased] — Phase 5: Home game card, launch timeline, session history and runtime versions

### Added
- **Home game card** (on the hero): the active runtime, its launch mode and build tag, and either what PLAY still needs (one button per missing step), the live launch timeline, or your last session (when, how long, fps, how it ended) with **Launch same again** and a **History** list.
- **Launch timeline** (`app/session_flow.py`): PLAY shows each step as it happens: back up saves → stage mods → start runtime → compile shaders (first start of a build only) → in game (the runtime's first fps line). A crash marks the step it stopped at with the decoded reason.
- **Session history** (`workspace/cache/session_history.json`, last 30): every session with duration, runtime, launch mode, preset/overrides, average fps and exit. **Launch same again** restores that runtime, launch mode, preset, overrides and display mode, then plays. `/api/sessions/history`, `/api/sessions/replay`.
- **Runtime versions** (`app/runtime_versions.py`, **Versions** on each runtime card): downloading a new release keeps the previous build (last 2) under `workspace/runtimes/<id>/builds/`, with tag, date and size. **Use this build** switches back (the current one is kept, so you can switch forward again); **Remove** deletes only a kept build. `/api/runtime/builds`, `/api/runtime/builds/action`.
- **Deep links:** the address keeps the page and sub-page (`#settings/graphics`, `#dev/runtimes`), so Back works and links can open a page directly.

### Changed
- The hero subtitle says "Runtime's own settings" instead of a preset name while the runtime starts natively.

## [Unreleased] — Phase 4: upscaling, frame generation, VRAM tiers and launcher truth

### Added
- **Upscaling & frame generation through the runtime adapters** (Settings → Graphics & Launch): overrides are grouped into *Picture & profile*, *Upscaling*, *Frame generation* and *Video memory*, and only the ones the active runtime supports are shown. VIctory-NVIDIA gains `--fg-type auto|dlss|fsr`; KLBF Lab gains AMD FSR frame generation (`VICTORY_FRAMEGEN`) and "Upscale without the SDK" (`VICTORY_FFX_SIMPLE`). Setting-type overrides go through the runtime's own `--set` on runtimes that reset inherited settings.
- **AMD FidelityFX SDK, guided** (`app/gpu_features.py`): pick or paste the SDK folder (its root, `Kits/FidelityFX/signedbin`, or a runtime's `fidelityfx` folder); ViceDeck checks the DLLs, says whether frame generation is possible and passes the folder as `VICTORY_FFX_DIR` (KLBF Lab) or `VICTORY_FIDELITYFX_DIR` (VIctory-NVIDIA). It links AMD's official release page and never downloads the SDK itself. KLBF Lab's README start (Series S + FSR) crashes without it, so PLAY, preflight and the Graphics card warn until it is set, the fallback is on or the console is switched to series-x. `/api/gpu/features`, `/api/gpu/ffx/set`, `/api/gpu/ffx/pick`.
- **VRAM tiers:** detected video memory maps to a texture budget (6 GB → 2560 MB, 8 GB → 4096 MB, 10–12 GB → 6144 MB, 16 GB+ → the runtime's default). Native mode offers it as a one-click override; Custom mode applies it automatically while the texture pool is left at its shipped 2048 MB ("Size textures to my GPU", `app_prefs.vram_auto_tier`).
- **PLAY tells the truth about readiness:** the sidebar shows SETUP and PLAY becomes "Finish setup · N left" until the game exe and a runtime exist; clicking it opens the wizard at the missing step.
- **Setup wizard:** "Find it for me" looks for the game's exe in the usual Steam, Xbox app, Epic, Downloads and Desktop folders (read-only, depth- and time-limited). When the GPU can't be detected, step 2 asks NVIDIA / AMD / Intel and how much video memory, and recommends from the answer.
- Mod cards show how many of their settings reach the active runtime ("1 of 3 settings reach KLBF Lab · Custom mode only"), or "Files only".
- `tests/test_readme_truth.py` checks README numbers (Settings tabs, wizard steps, default window) against the app.

### Changed
- PLAY checks the game exe before the runtime, and asks before any runtime download, showing name, version, size and source.
- In native launch mode, controls that only feed ViceDeck's preset (footer PROFILE and WINDOW MODE, Graphics preset fields, priority, P-core pinning, the frame-pacing checkboxes) are dimmed with the reason, and Quick Mods says mod settings are off (files still staged).
- X sentiment counts live posts only; built-in sample posts are shown as examples and no longer produce a "Live" percentage.
- One default window size (1280×720) for server, UI and wizard. "Chat ready · 0 friends connected" instead of "5 P2P Channels Active". The top bar says "VRAM not detected" instead of showing a guessed 8 GB.
- Preflight is split into *To play* and *For building (optional, collapsed)*.
- Living Overlay Folder Pack no longer sets an unrelated P-core setting (updated on existing installs if unedited). Mod cards drop invented ratings/versions in favour of load order and reach.
- The FidelityFX SDK folder is kept with your own items (`workspace/user/user_sources.json`).
- Keyboard focus ring and reduced-motion support in the main stylesheet.

## [Unreleased] — Phase 3: native runtime launches, benchmark & presets that learn from your PC

### Added
- **Benchmark** (`app/benchmark.py`, Settings → Workspace → Benchmark; method "VD-Bench-1", idea credited to KLBF Lab's BM-v1): starts the game with the active runtime and preset, skips a 30 s warm-up, then measures a fixed window (1, 2, 3 or 5 minutes) from the runtime's own fps lines: average fps, 1% low, median, frame-time p99 and freezes (a gap over 2.5 s between reports, or under 1 fps). Runs with too few reports or too many gaps are kept but marked "not comparable" with the reason. Cancel records nothing. `/api/bench/start`, `/api/bench/cancel`, `/api/bench/overview`.
- **Play sessions count too:** every PLAY of a minute or more is summarised the same way (first 20 s skipped) and stored as a session result, with the exit code.
- **Best preset for this PC:** results are stored per runtime × preset × GPU × driver (`workspace/cache/bench_results.json`, last 400). Benchmarks count fully, sessions at half weight (two needed), crashes count against a preset. The setup wizard, preflight and the Benchmark card recommend the best preset from your own runs before the vendor default, with a one-line reason and a "Use it" button.
- **Your own sources stay safe** (`app/user_data.py`): user-owned items (local runtimes/presets, MegaFork runtimes, custom presets, added repos, extra scan folders) are mirrored to `workspace/user/user_sources.json` on every save, and `config.json.bak` keeps the last good config. A missing or unreadable `config.json` is kept aside as `config.corrupt-<time>.json`, the backup is restored and your items are re-added, with a notice. Updates, rollbacks, refreshes and migrations never remove user items (tests in `tests/test_user_data.py`).
- Local folders that go missing are shown as "folder not found" instead of being dropped.
- **Fork sweep data** (28 Nov README check): 14 community entries (clean 8 GB and mod-menu forks, 4 modding tools, 2 launchers, 5 multiplayer projects as watch-only), risk notes on cool_fox and Hydra (code from repos GitHub removed), lineage-risk forks and VIctory-LITE moved to review with a note instead of deleted, `docs/FORK_INTEL.md`. Tracked repos with a risk note show a ⚠ RISK badge.

- **Runtime adapters, native launch by default** (`app/runtime_adapters.py`, `app/runtime_adapters.json`): each runtime is started the way its author documents (VIctory-NVIDIA and fxceless: `victory play <game>`, which applies their ~138 tuned settings and the F1 menu; Marvisak, KLBF Lab, Hydra, NVIDIA MegaFork: `victory run <game> --execute`; Kelvaroq and XCL from their READMEs, marked unconfirmed). ViceDeck adds only overrides the runtime supports (CLI flags such as `--series-s`, `--dlss`, `--fps`, and `--set` for runtimes that reset inherited settings) plus learned pipeline skips; no preset env, folder redirection, priority class, core pinning or window moves. The old preset launch is the opt-in "Custom: ViceDeck preset" mode. Tests check every adapter's default command equals the author's direct start and adds no environment.
- **First-run notice:** the first start of a runtime build says shaders are compiling and low fps is temporary; that run is not used for recommendations. Benchmarks can now recommend "Runtime's own settings" against your presets.
- **Settings that really reach the runtime** (`app/runtime_caps.py`, `app/runtime_caps.json`, from the launcher study's read of 11 runtimes' source): the Graphics settings, Preview Launch Command and preflight say which preset / graphics settings the active runtime ignores, and warn when the runtime's own `victory-settings.txt` can override the preset. The FPS cap is also sent as `FRAME_INTERVAL_MS`, the texture pool as `TEXTURE_BUDGET_MB`, write-combined readback skip as `WC_NO_BACK` and title stats as `TITLE_FPS`, the names current forks read.
- **Make it yours with an AI agent:** `AGENTS.md` (+ `CLAUDE.md`) teaches coding agents (Claude Code, Codex, Cursor, Copilot) ViceDeck's architecture, safe extension points and rules; `docs/AGENT_GUIDE.md` walks through fork → agent → test → launch; 14 starter prompts in Guide → *Make it yours with an AI agent* (and `docs/AGENT_PROMPTS.md`), where **Copy** adds an *About my setup* block without keys or paths.

### Changed
- The game log reader no longer flushes to disk on every line, so a runtime that logs a lot is never held up by ViceDeck.
- Repos are only removed from the shipped lists when they no longer exist; others are marked retired, pending or risky.
- Shipped presets and mods no longer use settings no runtime reads (`LEVELS_MAX_DIM`, `LEVELS_RECLAIM`, `RESIDENCY`, `AMD_WAVE64`, `DESCRIPTOR_SYNC_FAST`, `BAKE_CACHE_MB`); VRAM presets use `LEVELS_ON_DEMAND=1` instead. Existing installs get the new values only where the preset or mod is unedited (`app/legacy_defaults.json`). Mods whose settings no runtime reads are labelled "No runtime reads it". "Reset settings" keeps your own sources.

## [Unreleased] — Phase 2: crash-proof shader pre-build & save safety

### Added
- **Crash-proof shader pre-build** (`app/shader_prebuild.py`, idea credited to KLBF Lab): 🔥 Pre-Warm on VIctory-family runtimes runs `translate --cache --pipelines` and, when the GPU driver crashes, notes the pipeline being compiled, adds it to `workspace/cache/<runtime>/skip-pipelines.txt` and resumes (finished work stays in the runtime cache). Stops when it finishes, stops making progress, or after 6 attempts. Learned pipelines (plus a runtime's own `prebuild-crashed.txt`) are passed as `VICTORY_SKIP_PIPELINES` when you play. Status, progress and a "Clear skip list" button in Settings → Workspace → Shader Cache. `/api/prebuild/status`, `/api/prebuild/clear-skips`.
- **Save backup before every PLAY** (`app_prefs.backup_saves_before_play`, on by default): copies the live saves to `auto_before_play_<time>` checkpoints, skipped when nothing changed, keeps the last 10 (`auto_play_backups_keep`). Shown with an "auto" tag in the saves list; Restore works as usual.

### Fixed
- Windows CI: JSON data files are kept LF (`.gitattributes`) and the community list is compared as text, so `test_repo_list_validates` passes on Windows checkouts.
- Pre-Warm on VIctory-family runtimes no longer calls a `warm` subcommand those runtimes do not have.

### Changed
- README and docs/REPO_FAMILIES.md updated after the repo refresh (KLBF Lab row, MiniVI build-only, retired repos table).

## [Unreleased] — Phase 1 (critical): local repos & files + KLBF quick wins

### Added
- **Add local repo / files** (`app/local_sources.py`, `ui/local-sources.js`, `/api/local/*`): add a runtime checkout or build folder, `.zip`, `.exe`, mod folder or preset `.json` you already have. Detection reads files only and reports type, family (VIctory / Leonida-Mandy / Kelvaroq / XCL / generic), confidence, evidence and warnings; local runtimes get the right launch template, env prefix, exe candidates and build command (`build_cmd`: cargo or cmake). Entry points: Repositories card, Mods tab, setup wizard runtime step.
- **Find on this PC** (`/api/local/discover`): finds runtime checkouts/builds in Downloads, Desktop, Documents, GitHub/source folders and next to ViceDeck (plus `local_scan_dirs` in config).
- Local source history (`workspace/cache/local_intel.json`): every add/rescan records commit, exes, family and confidence.
- **KLBF Lab** (`PastiiJay/klbf-lab`, GPL-3.0-or-later) as runtime `klbf_lab_amd`, a watched repo and repo-intel entry, plus presets `klbf_amd_fsr_framegen` and `klbf_amd_safe`. Added once to existing installs (`_shipped_seen` remembers it, so removing it sticks). Credit: PastiiJay and the forks KLBF Lab credits.
- Preflight rows now carry `need` (required / recommended / optional) and a one-line `todo`; the UI shows FIX / SUGGESTED / OPTIONAL and a summary line.
- `ROADMAP.md` and phase milestones (Phase 1 to 4) in `app/milestones.json`.
- `.github/workflows/fluxer-bot.yml`: posts releases, repo submissions and newly accepted community repos to Fluxer (needs `FLUXER_RELEASES_WEBHOOK` / `FLUXER_FEED_WEBHOOK` secrets; skips when unset).

### Changed
- Repo list refreshed from a live check on 2026-11-28: removed ItsNotRexed/Leonida (deleted, fork network DMCA'd), Belobug/VIctory-Belobug-AMD and avatarmanz/VIctory-7900XTX (removed by GitHub), Zettrox/ztrx (gone). Their runtimes stay as `retired` so old settings load, and are hidden from pickers. Runtimes whose upstream publishes no Windows release (MiniVI, VIctory core, Hydra, megafork, XCL, Xbox2Windows) are marked build-only. New runtime **NVIDIA RTX Prebuilt** (`trustno1-coder/VIctory-NVIDIA`) is the default for new installs; the setup wizard prefers installed, then downloadable runtimes. 46 rising repos added to the community list; taken-down and leak-based repos added to the discovery reject list.

### Fixed
- Download Release on a runtime with no releases (HTTP 404 / no Windows asset) now says "… has no ready-made download" and offers a same-family runtime that has one, or Clone & Build, from the runtime card, PLAY and the setup wizard.
- Shader warm-up for VIctory-family runtimes uses `victory translate --cache --pipelines --jobs N shaders.rpf` (the old `shaders` subcommand does not exist there).
- `/api/runtime/build` honours a runtime's `build_cmd`.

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
