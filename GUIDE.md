# ViceDeck Operator Guide

ViceDeck is a portable, GPL-3.0-or-later launcher and runtime manager for **Miami Simulator** on AMD, NVIDIA and Intel GPUs. It does not include the game or a runtime: it helps you get a community runtime, tune it for your GPU, manage mods, and play, optionally coordinating with friends over a direct peer-to-peer chat.

The in-app **Guide** tab shows a condensed version of this file (Guide → search box). Both describe the same behavior; if they ever disagree, this file is the reference.

**Contents**

1. [Quick start: from ZIP to PLAY](#1-quick-start-from-zip-to-play)
2. [The setup wizard](#2-the-setup-wizard)
3. [The guided tour](#3-the-guided-tour)
4. [Playing: runtimes, presets and the launch guard](#4-playing-runtimes-presets-and-the-launch-guard)
5. [Play with a friend (P2P walkthrough)](#5-play-with-a-friend-p2p-walkthrough)
6. [Messages and P2P reference](#6-messages-and-p2p-reference)
7. [Mods, Warehouse and saves](#7-mods-warehouse-and-saves)
8. [Repositories, code families and MegaFork](#8-repositories-code-families-and-megafork)
9. [Updates and rollback](#9-updates-and-rollback)
10. [Agents, Dev Dashboard and tooling](#10-agents-dev-dashboard-and-tooling)
11. [Security model](#11-security-model)
12. [Settings reference](#12-settings-reference)
13. [Troubleshooting](#13-troubleshooting)
14. [FAQ](#14-faq)
15. [Glossary](#15-glossary)
16. [For developers: testing](#16-for-developers-testing)

---

## 1. Quick start: from ZIP to PLAY

**You need:** Windows 10/11 x64 (or Linux/macOS) with **Python 3.10+** (on Windows tick *Add python.exe to PATH*; the `py` launcher also works). **Git** is needed to clone runtimes and for git-based self-updates. **Rust/cargo** is only needed if you build VIctory-family runtimes from source.

1. **Download one ZIP** from [github.com/KenJoto2/ViceDeck](https://github.com/KenJoto2/ViceDeck) (look around first in the browser preview: [kenjoto2.github.io/ViceDeck](https://kenjoto2.github.io/ViceDeck/))
   - **Release ZIP** (recommended): `ViceDeck-<version>.zip` from [GitHub Releases](https://github.com/KenJoto2/ViceDeck/releases) (the Pages preview's **Download This Launcher** serves the same build as `ViceDeck-Standalone.zip`). One `ViceDeck/` folder with the launcher, `app/`, `ui/`, docs and `release-manifest.json` (SHA-256 of every file). Check the archive against the `.sha256` file next to it.
   - **Repo ZIP**: Code → Download ZIP. A `ViceDeck-main/` folder with the full source (`tools/`, `tests/`, `desktop/`, screenshots). Runs the same way.
2. **Extract the whole ZIP** to a normal folder you own (not inside the ZIP viewer, not `Program Files`). If Windows flags it, right-click the ZIP → Properties → **Unblock** before extracting.
3. **Start it:** double-click `Launch-ViceDeck.bat` (Linux/macOS: `bash app/launch.sh`). The first run creates `config.json` (from `app/config.example.json`), `workspace/` and `logs/`. No user state ships in either ZIP. ViceDeck opens in **its own window** after a few seconds: the frameless pywebview window if installed, otherwise an Edge/Chrome app window (no install needed on Windows 10/11). The small black console window that stays open is ViceDeck's log; closing the ViceDeck window stops it.
4. **Follow the setup wizard** (next section). It ends on a **Play** button.

Launcher options (both `.bat` and `launch.sh`): `--port N` (control port, default 18420), `--browser` (open in your browser instead of the app window), `--dev` (live reload), `--install-extras` (installs optional `pywebview` for a frameless window; not required, the Edge app window is used otherwise), `--help`. `launch.sh` also has `--check`.

---

## 2. The setup wizard

The wizard opens automatically on first run and any time from **Settings → ⚙ Setup Wizard**, **Home → Setup Wizard**, or **Guide → Run setup wizard**. Every step explains itself in plain words; you can go back by clicking a finished step, and **Skip setup** marks setup done without changing anything.

1. **Game & folders.** Paste or browse to the game's `.exe`. The path is checked as you type:
   - green: the file exists and looks like the game;
   - amber: it exists but looks wrong (an installer/redistributable/crash reporter, a tiny file, or not an `.exe`);
   - red: it can't be used, with the reason and the fix in plain words (still zipped, emptied or removed by antivirus, a shortcut, not a program).
   You can also pick the **folder** you extracted the game into (**Pick the folder instead...**): ViceDeck searches it, subfolders too, and uses the game's `.exe` when one stands out, or offers the candidates (biggest first).
   **Find it for me** looks for the game's `.exe` (also renamed copies with *miami* or *scarlett* in the name) in the usual Steam, Xbox app, Epic, Downloads and Desktop folders (read-only, a few seconds at most). It also tells you when it finds the game still zipped, or a game folder whose `.exe` is missing.
   The **workspace** (default `./workspace`) holds runtimes, mods, save checkpoints and caches; **Create folders** makes it now.
2. **GPU & display.** Shows the detected GPU and VRAM and recommends a preset with the reason (for example: *NVIDIA card with 8 GB: 540p internal resolution upscaled to 1080p keeps the frame rate steady*). AMD ≤ 9 GB → AMD 8GB RDNA2 Balanced; larger AMD → AMD RDNA3 Speed; NVIDIA ≥ 11.5 GB → NVIDIA 12GB+ Quality; NVIDIA 7.5–11.5 GB → NVIDIA 8GB Speed; smaller NVIDIA, Intel or undetected → Cross-Vendor Low-Latency. If the GPU can't be detected, the step asks which one you have (NVIDIA / AMD / Intel) and how much video memory, and recommends from your answer instead of guessing. Also pick the ViceDeck window mode and the game display mode.
3. **Get a runtime.** Runtimes are listed by **code family**, with one **recommended per vendor** (AMD / NVIDIA / any GPU) and a *best match for your GPU* marker. It also shows whether Git and cargo were found. For each runtime:
   - **Download release** fetches the newest prebuilt Windows asset from the project's GitHub Releases into `workspace/runtimes/<id>/release-bin/`. Fastest, but only works if the project publishes releases.
   - **Clone & build** (or **Clone source** for runtimes without a build step) clones with Git, then runs `cargo build` with the runtime's build arguments. The live log streams into the wizard, with a progress bar and **Cancel**.
   - **Skip for now** goes straight to preflight; you can get a runtime later from Repositories.
   Optional starter mods (MiamiNet P2P Co-Op Bridge config, Ultimate ASI Loader layout) can be staged here; both are config templates (see §7).
4. **Preflight & play.** Runs the launch checks. **Needed** items (game executable, runtime binary) block PLAY; **optional** ones (cargo, TdrDelay, Game Mode/HAGS, VC++ runtime, disk space, VRAM headroom) only help. Each failing check has a fix-it action: jump back to the right step, create folders, open the Git/Rust/Python/VC++ download page, or copy the exact registry/command fix. Finish with **▶ Play**, **Open Mods** or **Take the tour**.

---

## 3. The guided tour

An optional 8-stop spotlight tour: sidebar, Play bar, Mods, Repositories/MegaFork, Messages (P2P), Developer Dashboard, Guide, and Settings → App & Updates (where the Restart to Update flow, channel and local feed live). Start it from the end of the wizard, **Guide → Take the tour**, or **Settings → Guided Tour**. Keys: **→ / Enter** next, **←** back, **Esc** closes, **Tab** stays inside the tour card. Finishing or skipping remembers that you saw it (browser storage); it never starts on its own.

---

## 4. Playing: runtimes, presets and the launch guard

- **Runtime:** the community program that runs the game on PC (VIctory forks, Project Mandy/Leonida, Xbox2Windows, ...). PLAY starts the active runtime with your game exe using that runtime's own launch template and environment (`VICTORY_*`, `MANDY_*`, `XCL_*` mapped from ViceDeck's `VD_*` settings; shader caches point into `workspace/cache/`).
- **Launch guard:** until the game's `.exe` and a runtime exist, the sidebar shows **SETUP** and PLAY reads **Finish setup · N left**; clicking it opens the wizard at the missing step. PLAY checks the game first, then the runtime. If the runtime has a ready-made download, PLAY asks first, showing its name, version, size and source; nothing is downloaded without your OK. It never guesses at random `.exe` files. Shader pre-warm actions refuse the same way.
- **Launch mode (per runtime):** by default ViceDeck starts a runtime **the way its author does** ("Runtime's own settings"): for VIctory-NVIDIA that is `victory play <game>`, the same as double-clicking `victory.exe`, so its tuned settings and its F1 menu apply; for run-style forks it is their documented `victory run <game> --execute`. ViceDeck adds no preset, no folder redirection, no priority, core pinning or window changes, so it is never slower than starting the exe yourself. Under Settings → Graphics & Launch you can set the overrides that runtime supports (for example Series S profile, DLSS mode, FPS cap); empty means the author's setting. **Custom: ViceDeck preset** is the opt-in mode that applies a preset as environment settings instead. How each runtime starts lives in `app/runtime_adapters.json`; runtimes ViceDeck has no adapter for use Custom mode.
- **What has no effect in native mode:** the footer PROFILE and WINDOW MODE, the preset-only Graphics fields, process priority, P-core pinning and the frame-pacing checkboxes only feed Custom mode, so they are dimmed with the reason while a runtime starts natively. Mod files are still staged; mod *settings* apply in Custom mode. Each mod card says how many of its settings the active runtime reads.
- **Upscaling, frame generation and video memory:** the overrides box groups what the active runtime supports. VIctory-NVIDIA: DLSS mode, DLSS frame generation from the start, frame-generation type (auto picks DLSS on RTX 40+ and AMD FSR 3 elsewhere), FPS cap, resolution and texture budget. The runtime's own F1 menu choices win over these when it saves them. **KLBF Lab** (v26.11.9 and newer) starts only from its own launcher, so PLAY opens `KLBF Lab.exe` and you set its game folder, preset, upscaler, frame generation and benchmark there; ViceDeck's graphics options, profiles and mods don't reach it and are marked *set in its launcher*.
- **AMD FidelityFX SDK:** FSR 3 frame generation (and KLBF Lab's recommended Series S start, which crashes without it) needs AMD's FidelityFX SDK v2.4.0 or newer. Download it from AMD's official GitHub release page (linked in the card), unzip it, then **Pick folder** (the SDK root or `Kits/FidelityFX/signedbin`). ViceDeck checks the DLLs and passes the folder as `VICTORY_FFX_DIR` / `VICTORY_FIDELITYFX_DIR`. It never downloads the SDK itself.
- **VRAM tiers:** from detected video memory ViceDeck suggests a texture budget (6 GB → 2560 MB, 8 GB → 4096 MB, 10–12 GB → 6144 MB, 16 GB or more → the runtime's default). In native mode **Use … MB** adds it as an override; in Custom mode it applies automatically while the texture pool is at its shipped 2048 MB (untick *Size textures to my GPU* to stop that).
- **First start of a runtime build** compiles shaders while you play, so fps is low for the first minutes and then rises. ViceDeck says so at launch, and that run is kept in the history but not used for "Best for this PC".
- **Presets** (Custom mode) bundle runtime settings such as render scale, card buffer pool, pipeline workers and texture levels on demand. Change them in the footer **PROFILE** menu or Settings → Graphics & Launch. Not every runtime reads every setting: under the runtime picker ViceDeck shows which of your settings the active runtime ignores (from `app/runtime_caps.json`, built from each runtime's source), and **Preview Launch Command** and preflight say the same. The FPS cap and texture budget are also passed under the names current VIctory forks read (`FRAME_INTERVAL_MS`, `TEXTURE_BUDGET_MB`). If a runtime has its own `victory-settings.txt` (F1 menu), it can override the preset, and ViceDeck tells you.
- **Single Player / Multiplayer** (footer) sets `VD_MP_ENABLED` and writes `vicedeck_mp.json` with the multiplayer settings (port 18435, tickrate, UPnP, relay URL as `VD_MP_*`) for runtimes and co-op mods that read them. ViceDeck itself does not host game sessions.
- **Preview Launch Command** shows the exact command line, working folder and environment without launching.
- **During play:** Low-Overhead Game Mode pauses heavy background polling; optional P-core pinning and a session High-Performance power plan (restored on exit). **Stop** ends the whole process tree.
- **Benchmark and "Best for this PC":** Settings → Workspace → Benchmark runs the game for a fixed time (after a 30 s warm-up) and records average fps, 1% low and freezes from the runtime's fps output. Keep to the same route each time. Play sessions of a minute or more are recorded too. Once there is enough evidence (one benchmark, or two sessions) the wizard, preflight and the card recommend the preset that did best on your GPU; **Use it** switches to it. Runtimes that print no fps lines cannot be measured, and the card says so. When the active runtime measures itself (KLBF Lab BM-v1, VIctory-Hydra's world bench), **Use the runtime's own bench** starts it in that mode and records its own result instead: KLBF plays a fixed 5:00 scene with input locked and only CERTIFIED runs are compared; Hydra measures once 3D gameplay is on screen, and its 1% low is approximated from the p99 frame time.
- **Compatibility verdicts:** runtime cards and the Home card show **Plays**, **In game**, **Starts**, **Crashes** or **Not tried** for each runtime on your GPU, built only from your own sessions and benchmarks. Hover a badge to see why.
- **Command palette:** press Ctrl+K and type an action (play, logs, preflight, benchmark, history) or a runtime name to switch to it. Enter runs the top match; `>` lists every action.
- **Home:** the whole page sits on an animated background (a slow drift, palms swaying, an occasional flock of birds, a soft light sheen and a little parallax as you move the mouse). It pauses while a game is running, when you leave Home, and when your system asks for reduced motion. Home keeps only what you need to start playing: the title, the game card and the news dock. **Quick mods** and **Community** open from the two buttons at the bottom; **Setup** and the **⋯** menu (paths and files, fork your edition, change background) sit top right. Change the picture under Settings → Customize → **Home background**: the default art, ViceDeck's skyline, or **Choose image…** for your own (JPEG, PNG or WebP; it is kept in `workspace/user/` so updates never touch it). **Motion** switches between slow drift and still, and **Darken** makes text easier to read on bright pictures.
- **Home game card and launch timeline:** the card on Home shows the active runtime and launch mode. Until PLAY can work it lists what is missing (each opens the right wizard step). While starting, it shows each step: back up saves → stage mods → start runtime → compile shaders (first start of a build) → in game, and where a crash stopped it. Afterwards it shows your last session (length, average fps, how it ended) with **Launch same again**, which restores that session's runtime, launch mode, preset, overrides and display mode, and **History** (last 30 sessions).
- **Runtime versions:** each runtime card (Developer Dashboard → Runtimes) has **Versions**. When ViceDeck downloads a new release it keeps the previous two builds; **Use this build** switches back (the current one is kept), **Remove** deletes a kept build only.
- **Crashes:** non-zero exits are decoded (see §13), with **Launch Safe Mode** (mods off) and **Export Diagnostic ZIP** (PII-scrubbed).

---

## 5. Play with a friend (P2P walkthrough)

ViceDeck nodes talk to each other directly. There is no ViceDeck server in the middle, so each of you must be able to reach the other: the same home network (LAN), or a VPN such as **Tailscale** or **ZeroTier**. Opening the P2P port to the whole internet is not recommended.

1. **Both:** choose a **Mesh Passphrase** together and enter the same one in **Settings → Multiplayer & P2P → P2P Mesh Shared Secret**, then **Save & Apply**. It is stored only in `.vicedeck.local.json` and never sent; every message is signed with it.
2. **Both:** when Windows Firewall asks about Python, allow **Private networks**. That covers TCP **18430** (messages) and UDP **18429** (LAN discovery).
3. **You:** open **Messages**. In the right rail, under **Your node address (share this)**, copy the LAN or VPN address (for example `http://192.168.1.20:18430` or your Tailscale `http://100.x.y.z:18430`). Send it to your friend however you like.
4. **Friend:** clicks **+** in the Peers rail and pastes your address (`host:port` is enough; the port defaults to 18430). **You** add your friend's address the same way. On the same LAN you can instead click **Approve** on your friend under **Discovered**.
5. **Click Test** on the peer. You should see a latency in ms. Otherwise the reason is spelled out:
   - *mesh secret mismatch* → the passphrases differ;
   - *connection refused* → ViceDeck is not running there, or the port is wrong (use the P2P port 18430, never the 18420 control port);
   - *timed out* → wrong address, VPN down, or firewall.
6. **Send a message.** Under it you see *sent to 1/1 peer*, or which peer failed and why. Use **Push Fork ↑** to share the branch and commit you are running (`launcher` = ViceDeck itself, `runtime` = the active runtime; it must be a git checkout), or **Share Peer** on an agent (Dev → AI Workbench) to send a secret-free agent card.

**How far messages go:** one hop. Your node sends each message to the peers *you* trusted (added or approved). Receivers do not forward it, so in a group everyone adds everyone. Your friend's replies reach you only once they have added you. This chat is for coordinating; in-game multiplayer is up to the runtime and co-op mods.

---

## 6. Messages and P2P reference

| | |
|---|---|
| Control panel | `127.0.0.1:18420` (loopback only, session token required) |
| P2P listener | `0.0.0.0:18430` TCP, configurable. Serves only `GET /api/chat/ping` and `POST /api/chat/p2p-receive`; anything else is 404 |
| LAN discovery | UDP broadcast on `18429` every 10 s with your handle and P2P port; peers not seen for 45 s drop off. Toggle in Settings → Multiplayer & P2P |
| Signing | With a passphrase: `X-ViceDeck-Ts` + `X-ViceDeck-Sig` = HMAC-SHA256(passphrase, timestamp + "." + body). Older than 5 min → rejected. Unsigned or wrongly signed → 403 |
| Without a passphrase | Anyone who can reach your P2P port can post into your chat (the Messages rail warns about this) |
| Limits | 64 KB per request, 20 requests per 10 s per sender IP (then 429), text up to 1200 chars, 150 messages kept per channel, 32 channels |
| Channels | Remote peers cannot create channels on your node; a message for an unknown channel lands in `#general-lobby` |
| Peers | **Trusted** (you added or approved them) receive your messages. **Discovered** (seen on UDP) receive nothing until approved |
| Delivery | Each sent message shows *sending…*, *sent to N/M peers*, *failed* with the reason per peer, or *local only* when you have no trusted peers |
| Message types | text, fork push (repo key, label, branch, short SHA, subject, sanitized remote URL), agent cards (secret-free) |

The Messages rail shows your node addresses (LAN/VPN first, `127.0.0.1` marked *same PC only*), whether the P2P listener is running, whether a passphrase is set, and whether LAN discovery is on. If the P2P port is taken (for example a second ViceDeck copy on the same PC), it says so; change the P2P port and restart.

Developers can verify all of the above with `python tools/p2p_smoke.py` (§16).

---

## 7. Mods, Warehouse and saves

- **Install Mod ZIP / File** unpacks safely into `workspace/mods/overlay/<pack>/` and adds a toggle card. Load order is the list order (↑ / ↓).
- **Overlay staging:** at launch enabled mods are hardlinked (copied when across drives) into the overlay folder and tracked in `.vicedeck_manifest.json`. Files from disabled or removed mods are pruned at the next launch. Overlapping files appear in the **conflict** list.
- **Mods Warehouse (MP + Community)** has Multiplayer/Co-Op (MiamiNet P2P Co-Op Bridge, ViceRP Lobby Helper, Vicinity Voice config, Split-Screen enabler), Loaders & Tools (Ultimate ASI Loader bridge, RPF9 Explorer bridge, RageForge prep) and Performance & Visuals (VRAM clamp, shader warmup, low-latency input, sharpness/bloom, free-cam hotkeys).
  **These are config templates:** they write `.ini`/`.json` files into the overlay and set `VD_*` hints. They only take effect if your runtime or another mod reads them. ViceDeck does not patch the game and nothing here bypasses online checks. Tool bridges can optionally clone their GitHub repo into `workspace/tools/<id>/`.
- **Saves:** **Snapshot** copies the live save folder into a named checkpoint under the saves folder. Live saves are replaced **only** when you click **Restore** on a checkpoint; first, the current live saves are backed up as `pre_restore_YYYYMMDD_HHMMSS` (the newest 10 are kept). Turn the backup off with *Auto-Backup Saves Before Restore* in Settings → App. Restore replaces the folder (files not in the checkpoint are removed), it does not merge.
- **Shared Folder Mode** (Settings → App) mirrors approved saves, mods and runtime packages into a folder you choose, for teams sharing a drive.

---

## 8. Repositories, code families and MegaFork

- **Tracked repositories:** Project Mandy (`ProjectLeonida/mandy`) is featured at the top; every row can be saved locally, cloned/pulled into `workspace/runtimes/`, inspected, or activated as a runtime.
- **Code families:** each runtime has a `family`: `victory` (Marvisak/VIctory and its forks), `leonida` (Leonida, Project Mandy), `independent` (Xbox2Windows, Kelvaroq, ...) and `isolated` (GPL-2.0-only, e.g. xcl). Forks in the same family share git history and can be merged; different families cannot.
- **MegaFork Studio:** pick a base, add donor forks, and ViceDeck clones the base with full history, fetches each donor and merges it with `git merge --no-ff` onto a fresh branch. Each donor is reported as merged, **unrelated** (no common history, skipped: combine at runtime level instead), **conflict** (merge aborted and rolled back), **blocked** (license) or fetch error. The result is added as a new runtime you can build and select.
- **License firewall:** each donor's SPDX license is resolved and checked against the target's license; incompatible donors are blocked. `standalone_only` / GPL-2.0-only runtimes are never combined with anything.
- **Stack Aggregator & Approvals:** queue commits from several forks for review (optionally shared into `#fork-approvals`), or merge them onto an `aggregated-stack` branch.
- **Discovery & watchlist:** PortWatch (`https://portwatch-vi.xyz/data/tracker.json` by default) plus GitHub search rank candidate forks. Drop or paste GitHub links or `.txt`/`.json`/`.url` files to watch them.
- **Local repos & files (already on your PC):** Repositories → **+ Add local repo / files** (also in the Mods tab and the setup wizard's runtime step). Point it at a runtime repo checkout or build folder (VIctory, KLBF Lab, Mandy, any fork), a `.zip`, a single runtime `.exe`, a mod folder (`.asi`, `.rpf`, ini packs) or a preset `.json`. ViceDeck only reads the files (it never runs anything while checking) and shows what it found: type, code family, how sure it is (%), the evidence (crate layout, `apps/victory`, `make_game.py`, git remote, license) and any warnings. **Find on this PC** looks in Downloads, Desktop, Documents, GitHub/source folders and next to ViceDeck. A local runtime then works like any other: pick a preset, **Build** (cargo or cmake), **Play**, shader warm-up. **Rescan** after you pull or rebuild; ViceDeck records each version it sees (commit, exes, family) in `workspace/cache/local_intel.json`. **Remove** only removes it from ViceDeck, never your folder.
- **Crash-proof shader pre-build:** Settings → Workspace & Preflight → Shader Cache → **🔥 Pre-Warm**. For VIctory-family runtimes this pre-builds every pipeline once (10 to 20 minutes). If the graphics driver crashes on a pipeline, ViceDeck remembers it, skips it and carries on by itself; the skipped ones are also skipped when you play. **Clear skip list** after a driver update to re-test them.
- **Save backups:** before every PLAY ViceDeck copies your live saves to an `auto_before_play_…` checkpoint (only when they changed; the last 10 are kept). Restore one from the saves list. Turn it off in Settings → App.
- **Local repo vault & Easy Fork:** clone/init repos under `workspace/repos/`, branch, commit (with a local identity fallback), export ZIPs, push with a one-off PAT header (never written to `.git/config`). **⑂ Fork** walks you through naming, branching and pushing your own ViceDeck edition.

---

## 9. Updates and rollback

- **The topbar update button is stateful:** *Up to date ✓* (click to check again or change the channel), **Restart to Update vX** when a new version is ready, *Restarting… / Checking health…* while it runs, and *Rolled back ⚠* when the last update failed. A ready update also shows as a **Home banner** and in the Session panel. If no update source is linked yet, the button says so and lets you link your ViceDeck repo (default `KenJoto2/ViceDeck`) or a local feed.
- **Confirm dialog:** shows the version and changes, and lists what is kept. If a game session is running it offers **Stop & Restart to Update**.
- **Progress window:** Download → Verify → Backup → Apply → Restart → Health check, with the current step and elapsed time. The page reconnects to the restarted server on its own; if it cannot, it tells you to reload (F5).
- **Git installs** (a `git clone` with `.git/`): fast-forward-only pull. If your checkout has diverged (local commits not on the upstream branch), it refuses instead of merging; resolve with `git status`.
- **ZIP / release installs:** the new release ZIP is downloaded (or read from a local feed), verified, every Python file is compile-checked, the files it replaces are backed up in `.update_backup/`, and only then applied. Files that were in the previous release but not the new one are cleaned up using `release-manifest.json`.
- **Health check & automatic rollback:** after the restart the watchdog (`vicedeck_window.py --server-only`) waits for the new server to stay up (~15 s). If it fails to boot or crashes first, the previous version is restored automatically and the button shows *Rolled back ⚠* with details.
- **Manual roll back:** for **10 minutes** after an update a **Roll back** button restores the backed-up files and restarts; One-Click Rollback remains available in Settings → App.
- **Local / LAN update feed:** without GitHub access, set *Local / LAN update feed* to a folder or network share containing `ViceDeck-<version>.zip` release files (with their `.sha256`), or to one ZIP / `file://` path. ViceDeck picks the newest version there.
- **Never touched by updates:** `config.json` (and its last good copy `config.json.bak`), `workspace/`, `.vicedeck.local.json`, chat and approvals.
- **Your own sources are kept safe:** local runtimes and presets you added, MegaFork runtimes, custom presets, repos you added and extra scan folders are also mirrored to `workspace/user/user_sources.json` after every save. If `config.json` is ever lost or unreadable, ViceDeck keeps the broken file as `config.corrupt-<time>.json`, restores `config.json.bak`, re-adds your own items and tells you so. Updates, rollbacks, list refreshes and migrations add or correct shipped items only; they never remove yours. A local folder that goes missing (unplugged drive, moved checkout) stays listed as *folder not found* until you reconnect it or remove it yourself.
- **Repo lists are not pruned aggressively:** a repo is only dropped from the shipped lists when it no longer exists on GitHub. Repos that still exist but have problems are kept and marked (retired, pending review, or a ⚠ RISK note).
- **Channel:** follow a branch (default `main`) or stable releases (Settings → App). *Auto-Check Updates* is on by default; *Auto-Apply Safe Updates* is off.

---

## 10. Agents, Dev Dashboard and tooling

- **AI Workbench** (Developer Dashboard): describe a goal or use a quick action. ViceDeck builds an inspectable tool plan (repo search, clone, release download, build, preflight, warehouse install, preset switch, launch, diagnostics, custom agent dispatch, ...) and runs steps only after **Approve & Execute**; each plan runs at most once. Works offline with the built-in heuristic agent, or with any OpenAI-compatible endpoint (Ollama, LM Studio).
- **My Agents / Friend Agents:** transports `openai_compat`, `vicedeck_peer` or `heuristic`. API keys live in `.vicedeck.local.json`. **Share Peer** posts a secret-free agent card to the current channel; friends can import it.
- **External tools:** `GET /api/agent/tools` (with the session token) returns the tool manifest; *Copy Prompt Bundle* gives a key-free context bundle.
- **Approvals & Living Folders:** write/destructive actions can wait for multi-user confirmation.

### Make it yours with an AI agent

Guide → **Make it yours with an AI agent** helps you build your own edition with an AI coding agent (Claude Code, Codex, Cursor, Copilot and similar):

1. **Fork:** **⑂ Fork** → fork on GitHub → **Follow my fork**.
2. **Clone** the fork and build there; keep playing from your normal folder.
3. **Open the clone in your agent.** The repo's `AGENTS.md` (imported by `CLAUDE.md`) tells the agent the architecture, where to make changes and the rules it must keep.
4. **Paste a starter prompt.** Start with *Start here*, then pick rebrand, theme, runtime, preset, mod, news, catalog, feature, bug fix, upstream sync, review or release. **Copy** adds an *About my setup* block (edition, followed fork, version, runtime, preset, GPU) and never includes keys, tokens or local paths. **Copy my setup** copies just that block.
5. **Test** with `python -m pytest -q` and `ruff check app tools tests`, then run `python app/dev.py` and click through the change.
6. **Launch:** **▶ PLAY** in the dev copy, then commit, push, and **Restart to Update** in your play folder.

### Claude Console and Claude Desktop (MCP)

**Developer Dashboard → Claude Console** connects Claude to the running deck through a local MCP server (`app/vicedeck_mcp.py`). It talks to ViceDeck only over `127.0.0.1` with the session token and opens no ports.

1. Under **What Claude may do**, reading is always on. Tick **Game control** to let Claude switch presets, change launch settings, toggle mods, press PLAY / Stop, run benchmarks, set goals and build a MegaFork (dry run unless you agree). It can never change the update source, edition or secrets. Every one of those changes waits for your **Approve** click (console card or an app-wide banner); one click allows one action, and requests expire after 15 minutes. **Code edits** (console only) lets it edit files and run tests in a folder you pick.
2. **Claude Desktop → Connect** adds a `vicedeck` entry to `claude_desktop_config.json` (backup first, other servers kept); restart Claude Desktop. **Claude Code → Connect** runs `claude mcp add --scope user vicedeck ...` or gives you the command.
3. Type in the console: **Claude here** runs Claude Code in the background with only the ViceDeck tools and streams the answer; **To Claude Desktop** queues the message for Claude Desktop (`read_console_inbox`). Every tool call shows up as a ⚙ line.
4. Add **Goals** (e.g. *Steady 60 fps at 1080p*). Claude reads them, measures, and marks them done only with evidence.

Details and troubleshooting: [`docs/CLAUDE_CONSOLE.md`](docs/CLAUDE_CONSOLE.md).

Full walkthrough: [`docs/AGENT_GUIDE.md`](docs/AGENT_GUIDE.md). All prompts: [`docs/AGENT_PROMPTS.md`](docs/AGENT_PROMPTS.md), generated from `ui/agent-prompts.json` by `python tools/agent_prompts.py`.

---

## 11. Security model

- **Control API** (`127.0.0.1:18420`) is loopback-only. Every `/api` call except `/api/health` needs the per-boot **session token**: the launcher sets it as an HttpOnly `vd_session` cookie when it serves the UI; local scripts read it from `.vicedeck.session` and send `X-ViceDeck-Token`. Foreign `Host` headers (DNS rebinding), foreign `Origin` headers, and non-JSON POST bodies are rejected, so other websites in your browser cannot drive ViceDeck. After a restart the UI reloads once to pick up the new token.
- **P2P listener** can only receive chat (§6). It cannot change settings, launch anything or install updates.
- **Secrets** (GitHub token, agent API keys, mesh passphrase) are kept in gitignored `.vicedeck.local.json` (a legacy passphrase in `config.json` is migrated out automatically) and never included in release ZIPs, edition bundles or diagnostic ZIPs.
- **Downloads:** release ZIPs ship no `.exe`, `.dll` or `.ps1`; the `.bat` only finds Python and starts `app/`.

---

## 12. Settings reference

1. **Graphics & Launch:** preset, shader backend, upscaler, ray tracing, FPS cap, texture pool, resolution scale, display mode, process priority, Low-Overhead Game Mode, P-core pinning, power plan, custom CLI flags, Preview Launch Command.
2. **Multiplayer & P2P:** nickname, co-op role, **P2P Mesh Node Port** (18430), **P2P Mesh Shared Secret** (passphrase), co-op bind port (18435), relay URL, tickrate, UPnP, UDP LAN discovery (18429). The co-op fields are passed to runtimes/mods as `VD_MP_*`; the P2P chat uses only the P2P port, passphrase and discovery toggle.
3. **Workspace & Preflight:** game executable, runtime binary, mods overlay, workspace, saves, shader cache (all with Browse), shader cache Pre-Warm / Archive & Purge with driver-change guard, Export Diagnostic ZIP, the full preflight checklist with copyable fixes.
4. **App, Updates & Edition:** edition name, window mode, auto-open browser, auto-check / auto-apply updates, auto-backup before restore, dev watch logs, upstream repo/branch/channel, GitHub token (stored in `.vicedeck.local.json`), Shared Folder Mode, PortWatch URL, export/import edition bundle, factory reset.
5. **Environment & CLI:** `VD_*` / `VICTORY_*` override editor, Apply Preset Defaults, Preview Launch Command.
6. **Customize & Theme:** theme swatches, custom colors, density, font scale, hero branding, sidebar tab visibility, Home shortcuts.

The header of Settings also has **Guided Tour** and **⚙ Setup Wizard**.

---

## 13. Troubleshooting

| Problem | What to do |
|---|---|
| ViceDeck can't find my game's `.exe` | Pick the **folder** you extracted the game into (Setup Wizard → **Pick the folder instead...**, or **+ Add game files...**). ViceDeck looks inside it, subfolders too, and tells you what it found. If it says the game is still **zipped**, right-click the `.zip` → *Extract All...* first. If it says the game files are there but the `.exe` is **missing** or **0 bytes**, Windows Security most likely removed it: Windows Security → Virus & threat protection → Protection history → Actions → *Restore* (only if you trust where the files came from), then pick it again. Keep the `.exe` in the same folder as the rest of the game; copied out on its own it won't start. Can't see `.exe` at the end of names? Windows hides extensions: look for the file whose Type is *Application*. |
| *Python 3.10 or newer was not found* | Install Python from python.org with *Add python.exe to PATH* (or use the `py` launcher). Close the window and run `Launch-ViceDeck.bat` again. |
| ViceDeck opens in my browser instead of its own window | Settings → App → Window Host Mode should be *Auto*. Auto uses pywebview if installed, then an Edge/Chrome app window. If both are missing (very rare on Windows 10/11), it falls back to your browser. `python app/vicedeck_window.py --check` shows which host it found. |
| My presets / added folders are gone | They live in `config.json` and are copied to `workspace/user/user_sources.json` on every save. If `config.json` is missing or broken, ViceDeck brings them back from there on the next start. Updates never touch either file. Presets from an older, separate ViceDeck folder are not picked up automatically: use Settings → App → **Import Bundle JSON** with that folder's `config.json`. |
| *Windows protected your PC* (SmartScreen) or Defender warns about the `.bat` | Downloaded scripts are flagged by default. Click **More info → Run anyway**, or right-click the ZIP → Properties → **Unblock** before extracting. ViceDeck ships no executables; the `.bat` only starts Python. |
| *Missing app\server.py next to this launcher* | You ran it from inside the ZIP viewer or moved the `.bat`. Extract the whole ZIP and run the `.bat` in the extracted folder. |
| Firewall prompt for Python | That is the P2P listener (TCP 18430) and LAN discovery (UDP 18429). Allow **Private** networks to chat with friends; deny if you don't use P2P. The control panel stays on 127.0.0.1 either way. |
| *A ViceDeck server is already running on port 18420* / port in use | ViceDeck is already open: use that window or `http://127.0.0.1:18420/`. For a second copy use `Launch-ViceDeck.bat --port 18421`. |
| Messages rail says *Not listening* / log says *failed to bind P2P listener* | Another program (often a second ViceDeck copy) has port 18430. Set another P2P port in Settings → Multiplayer & P2P and restart; give friends the new address. |
| Preflight shows orange/red rows | Read the tag on each row. **Required** (red, FIX) stops a launch and says what to do. **Recommended** and **Optional** rows can be left as they are: Git and Rust are only for Clone & Build, Game Mode is a Windows preference, TdrDelay helps long shader compiles. |
| *… has no ready-made download* / *GitHub Releases API returned HTTP 404* | That runtime's repo publishes no Windows release (or no longer exists). ViceDeck offers to switch to a runtime from the same family that has one and download it; otherwise use **Clone & Build** in the setup wizard. Older builds: switch Active Runtime to *NVIDIA RTX Prebuilt* (NVIDIA) or *KLBF Lab* (AMD) in Settings, then Download Release on its card in Repositories. |
| *Runtime '…' is not built or downloaded yet* | Open the setup wizard step 3 (or Repositories → Runtimes): **Download release**, or **Clone & build** (needs Git; VIctory-family builds need Rust from rustup.rs). If the project has no releases, download fails with a message saying so: build instead. |
| Clone or build fails | The wizard log shows the git/cargo output. Check your network, that Git/Rust are installed, and free disk space; then retry. **Cancel** stops a running job without touching the game. |
| Crash `0x887A0005` (device removed) / `0x887A0006` (device hung) | Use a lighter preset, set TdrDelay to 8 s (preflight shows the copyable `reg add` fix), Archive & Purge the shader cache after driver updates, remove GPU overclocks. |
| Crash `0xC0000005` (access violation) | Usually a conflicting ASI/overlay mod. **Launch Safe Mode** (mods off), then re-enable mods one at a time; check the conflict list. |
| Crash `0xC0000135` (DLL not found) | Install the Microsoft Visual C++ 2015-2022 Redistributable (x64). |
| Crash `0xC00000FD` or crash within 10 s | Stack overflow / immediate exit: try Safe Mode, clear custom launch args, rebuild or re-download the runtime. |
| P2P message shows *failed* | Read the reason under the message or click **Test**: *secret mismatch* = different passphrases; *refused* = not running or wrong port (18430, not 18420); *timed out* = address, VPN or firewall; *rate-limited* = slow down. |
| Friend's messages never arrive | They have not added you (one hop), their passphrase differs, or your firewall blocks TCP 18430. |
| Page shows *session expired* / API returns 401 | The server restarted with a new token; the page reloads itself. If not, reload it. Scripts must re-read `.vicedeck.session`. |
| Update refused, failed, or button shows *Rolled back ⚠* | Click the button for details. Git: the checkout diverged; `git status`, then fast-forward or reset. ZIP: a failed health check rolls back automatically; you can also Roll back within 10 minutes or use One-Click Rollback. No GitHub access: set a Local / LAN update feed. |
| GitHub API rate limit | Add a GitHub token in Settings → App (stored in `.vicedeck.local.json`). |

Logs are in `logs/`; **Export Diagnostic ZIP** collects them with personal paths scrubbed.

---

## 14. FAQ

**Does ViceDeck include the game or a runtime?** No. You bring the game; runtimes are community projects ViceDeck downloads or builds for you.

**Does it modify my game files?** Mods are staged into an overlay folder and tracked by a manifest; disabling a mod removes its files at the next launch. Saves are only replaced by an explicit Restore, after a backup.

**Is the chat on the internet?** Only between peers you add. There is no central server. Use a LAN or a VPN.

**Do my friends and I need the same ViceDeck version?** Any version with the signed mesh (this one and later) works together as long as the passphrases match.

**Release ZIP or repo ZIP?** The release ZIP is smaller and has a SHA-256 manifest. The repo ZIP has the full source. Both run and update the same way; a `git clone` updates with fast-forward pulls.

**Where are my settings and data?** `config.json` (settings), `.vicedeck.local.json` (secrets), `chat_store.json` (chat), `approvals.json`, `workspace/` (runtimes, mods, saves, caches), `logs/`. Export an **Edition Bundle** in Settings to move settings to another PC; copy `workspace/saves` for saves.

**Can I fork ViceDeck?** Yes, it is GPL-3.0-or-later. Use **⑂ Fork** or fork on GitHub; set your fork as the update upstream in Settings → App.

**Does the GitHub Pages preview do anything real?** No. It runs in your browser with simulated data (including a simulated setup wizard and P2P chat) so you can look around. Download a ZIP to use it for real.

---

## 15. Glossary

- **Runtime:** the program that runs the game on PC (VIctory, Project Mandy, Xbox2Windows, ...). ViceDeck launches it with your game exe.
- **Family:** runtimes that share git history (`victory`, `leonida`, `independent`, `isolated`). Only same-family forks can be merged.
- **MegaFork:** a runtime built by merging several same-family forks onto one base, with license checks and a report of what was merged, skipped or conflicted.
- **Overlay:** the folder where enabled mods are staged at launch, tracked by a manifest so it can be cleaned up.
- **Preset:** a named bundle of graphics settings tuned for a GPU class.
- **Peer (trusted / discovered):** another ViceDeck node. Trusted peers receive your messages; discovered peers were only seen on the LAN.
- **Mesh Passphrase:** the shared secret that signs P2P messages; both sides need the same one.
- **Warehouse:** the built-in catalog of config templates and tool bridges you can stage as mods.
- **Checkpoint:** a named copy of your save folder.
- **Session token:** the random per-boot token every control API call must carry.
- **Preflight:** the launch readiness checks (needed vs optional).

---

## 16. For developers: testing

```bash
python3 -m py_compile app/*.py tools/*.py
node --check ui/app.js && node --check ui/guide.js && node --check ui/agent-kit.js
python3 tools/agent_prompts.py --check   # docs/AGENT_PROMPTS.md matches ui/agent-prompts.json
ruff check app tools tests
python3 -m pytest -q
python3 tools/p2p_smoke.py            # two scratch nodes, ~1 min, cleans up after itself
python3 tools/fresh_install_check.py dist/ViceDeck-<version>.zip
```

`tools/p2p_smoke.py [--repo PATH] [--keep]` copies a ViceDeck folder into two temporary nodes with their own control/P2P ports and the same passphrase, then checks: session-token enforcement, signed/unsigned/wrong-secret pings, manual peer add, message delivery and the *sent to 1/1* status, one-hop behavior (replies stay local until the other side adds you), LAN discovery + approve (skipped if broadcast does not loop back), connection test, fork push, agent card share, wrong-secret / unsigned / expired-signature rejection, unknown-channel fallback, control routes refused on the P2P port, rate limit (429), 64 KB cap (413), and a passphrase mismatch surfacing as a failed delivery with the reason.

The in-app Guide tab is generated from `GUIDE_SECTIONS` in `ui/guide.js`; keep it consistent with this file.
