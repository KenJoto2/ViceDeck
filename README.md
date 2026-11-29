<p align="center">
  <img src="docs/hero/vicedeck-hero.png" alt="ViceDeck Runtime Hub" width="900" />
</p>

<p align="center">
  <strong>Unified AMD + NVIDIA Runtime Hub, Mods Warehouse, Repo Combinator, MegaFork Studio, Dev Window &amp; P2P Chat &mdash; Compatible with Miami Simulator</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-8b5cf6?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20%2B%20GitHub%20Pages-e85d99?style=flat-square" alt="Windows + GitHub Pages" />
  <img src="https://img.shields.io/badge/GPUs-AMD%20%2B%20NVIDIA%20%2B%20Intel-f59e0b?style=flat-square" alt="AMD + NVIDIA + Intel" />
  <img src="https://img.shields.io/badge/Compatible-Miami%20Simulator-38d96b?style=flat-square" alt="Miami Simulator Compatible" />
  <img src="https://img.shields.io/badge/License-GPL--3.0--or--later-262831?style=flat-square" alt="GPL-3.0" />
</p>

---

**ViceDeck** is a lightweight desktop runtime hub (no compile needed to run ViceDeck itself) built for **Miami Simulator** across **AMD**, **NVIDIA**, and **Intel** GPUs. Extract the ZIP — keeping only [`Launch-ViceDeck.bat`](Launch-ViceDeck.bat), [`README.md`](README.md), and [`GUIDE.md`](GUIDE.md) at the root with zero bundled `.exe`, `.dll`, or `.ps1` binaries — complete the **4-Step Setup Wizard**, install **Multiplayer Co-Op & Community Mods**, combine forks safely through the **License Firewall**, embed the game directly inside the **Dev Window**, or test everything live on **GitHub Pages**.

<p align="center">
  <img src="docs/launch/vicedeck-demo.gif" alt="ViceDeck in action: quick mods, Mods Warehouse install, dropping a repo link, Discover, MegaFork Studio, News and Restart to Update" width="100%" />
</p>
<p align="center"><em>About 35 seconds of ViceDeck: open the Quick mods tray on the new Home and toggle a mod, install from the Mods Warehouse, drop a GitHub link into the watchlist, rank forks in Discover, open MegaFork Studio and News, then hit Restart to Update. A full-quality MP4 is in <a href="docs/launch/vicedeck-demo.mp4"><code>docs/launch/</code></a>.</em></p>

<p align="center">
  <img src="docs/screenshots/01-home.png" alt="ViceDeck Home Deck" width="100%" />
</p>
<p align="center"><em>Home Deck &mdash; a full-bleed animated background with the "update ready" banner and <strong>Restart to Update</strong> (also in the top bar and the Session card), your game card with what is left before you can play, the pulse carousel, and Quick mods / Community tucked into a tray one click away.</em></p>

---

## What's new in this update

- **The game starts again, honestly.** The NVIDIA engine's hidden "Download DLSS? [Y/n]" question no longer hangs the launch. The play bar says Starting, Playing or Not responding from the real process, and Stop no longer shows a crash card.
- **Recommended settings per engine.** One click picks NVIDIA (RTX 20/30, RTX 40/50, laptop) or AMD settings built only from options each engine really reads, marked "for your GPU". Get DLSS / FSR 3 files buttons fetch NVIDIA's and AMD's own files when you ask.
- **Play inside ViceDeck.** "In Dev Window" puts the game inside the ViceDeck window, with a readable log (Important / Problems / Everything).
- **Claude, optional.** Connect Claude Desktop or Claude Code in Developer Dashboard > Claude Console. You approve every change it makes, and it can read and post in the P2P chat with an **AI** label.
- **Port Tracker.** See the stages to 1:1, your PC's fps, VRAM and RAM, and a leaderboard where every number says who measured it.
- **Messages.** Opens on the ViceDeck Fluxer community; the P2P chat is a side tab.
- **Web link runs on your PC.** Connect to my PC on the website runs the real app.
- Own taskbar icon, a 3-step setup, Simple / Advanced settings, and calmer Repositories and News pages.

Full list: [CHANGELOG.md](CHANGELOG.md).

---

## Feature Walkthrough

### 1. Zero-Warning First-Run Setup Wizard

Launch [`Launch-ViceDeck.bat`](Launch-ViceDeck.bat) and ViceDeck auto-initializes your local `config.json` and opens a guided 4-step wizard: **1. Game & folders** (browse to your `MiamiSimulator.exe`, create the portable `./workspace/` folders), **2. GPU & display** (accept the auto-detected **AMD** or **NVIDIA** preset), **3. Get a runtime** (download a prebuilt release or clone & build one per code family, optionally stage **MiamiNet P2P Co-Op** + **Ultimate ASI Loader** templates), and **4. Preflight & play** (every prerequisite checked live, then straight to **PLAY**).

<img src="docs/screenshots/11-setup-wizard.png" alt="First-Run Setup Wizard, step 3: Get a runtime" width="100%" />

Finish (or skip) the wizard and an **8-stop guided tour** spotlights each area of the launcher. Restart it anytime from **Guide** or **Settings**; the **Guide** tab itself holds 12 searchable sections, from quick start to troubleshooting.

<img src="docs/screenshots/13-guided-tour.png" alt="Guided tour over the Guide tab" width="100%" />

---

### 2. Mods & Multiplayer Warehouse (Zero-Touch Overlays)

Switch any hardware module on or off (`NVIDIA 8GB VRAM Guard`, `AMD RDNA Wave64`, `KBM + Mouse Camera`, `Async Pipeline`) or browse **Mods Warehouse** with 12 ready-to-install packages across **Multiplayer / Co-Op**, **Loaders & Tools**, **Performance**, and **Visuals**:

- **Multiplayer Ready:** Install `MiamiNet P2P Co-Op Bridge`, `ViceRP Dedicated Lobby Helper`, `Vicinity Voice Chat Config`, or `Dual-Pad & Co-Op Input Enabler` in one click.
- **ASI Loader & Archive Tools:** Stage `ThirteenAG/Ultimate-ASI-Loader` (`scripts/` + `asi_loader.ini`), `breadbbbb/rpf9-explorer`, and `nullbrik/RageForge` bridges directly, with optional one-click GitHub tool cloning.
- **Honest labels:** Warehouse packages are config templates (`.ini`/`.json` + `VD_*` hints) that only take effect if your runtime reads them; ViceDeck never patches game files or bypasses online checks.
- **Safe Overlay Staging:** Every warehouse install or dropped `.zip` / `.ini` writes strictly to `./workspace/mods/overlay/<mod-id>/` and stages `vicedeck_active_mods.json` + `vicedeck_mp.json` (`VICTORY_OVERLAY_DIR`) at launch so base game files stay clean.

<img src="docs/screenshots/02-mods.png" alt="Mods and Multiplayer Warehouse" width="100%" />

---

### 3. Repositories, Repo Combinator, License Firewall & Local Vault

Manage `25+` curated PortWatch repositories (checked live against GitHub, with dead repos retired) plus a community list of 45+ rising forks, including `ProjectLeonida/mandy`, `Marvisak/VIctory`, `trustno1-coder/VIctory-NVIDIA`, `PastiiJay/klbf-lab`, `R0Y00/Xbox2Windows`, `stellarr-studio/kelvaroq`, `ToLIManl/VIctory-Hydra`, and any custom repo you drop, paste, or clone locally:

- **1-Click Runtime Activation:** Save any listed repo locally into `./workspace/repos/`, inspect commits, or set it as the active game engine.
- **Local Repo Vault (`./workspace/repos/`):** Clone any repository locally, initialize fresh local git projects (`+ New Local Repo`), configure `origin`/custom remotes, pull updates, commit all changes, push upstream using ephemeral session PAT headers, or export a clean source `.zip`.
- **How the Repo Combinator works:** Choose a target runtime branch, select any `GPL-3.0` fork, load its recent commits, and either **Cherry-Pick** directly or submit commits to the **Approvals Queue** for teammates to review.
- **Automatic License Firewall:** Runtimes with `GPL-2.0-only` parts (such as `xcl-dev/xcl`, whose `runtime/xcl/` folder is GPL-2.0-only while the rest is GPL-3.0-or-later) are tagged **ISOLATED** and blocked from whole-repo mixes into `GPL-3.0` builds.
- **Watchlist Dropzone & `Ctrl+K`:** Drop `.txt`, `.json`, `.url` files or paste GitHub URLs anywhere over ViceDeck to watch, classify, and pin (`★`) custom forks immediately.
- **Community list:** **Share to Community** opens a prefilled GitHub submission (plus a ready JSON snippet / `tools/community.py add` line for a PR) so the repo can join the version-controlled `community/repos.json`. Accepted entries show up for everyone under the **Community** chip, discovery picks land under **Candidates**, and the live-list strip shows where the list was last loaded from (see [`CONTRIBUTING.md`](CONTRIBUTING.md)).

<img src="docs/screenshots/03-repositories.png" alt="Repo Combinator and Curated Watchlist" width="100%" />

---

### 4. Personal MegaFork Studio & PortWatch Discovery Algo

Stitch your own multi-fork runtime locally without manual command-line merges: pick a mainline base (`ProjectLeonida/mandy`, `Marvisak/VIctory`, `xcl-dev/xcl`, or `ToLIManl/VIctory-Hydra`), check off compatible **AMD** and **NVIDIA** donor forks, dry-run or build onto a clean `megafork/<slug>` branch with automatic conflict rollback, compile with `cargo build`, and activate it in one click. The **Living ViceDeck MegaFork** card below it is a curated, version-controlled stack (`megafork/vicedeck-living.json`): one recipe per code family, with forks that can't merge with the base reported instead of forced in, and every donor passing the License Firewall.

<img src="docs/screenshots/09-megafork-studio.png" alt="Personal MegaFork Studio" width="100%" />

Use **Discover Algo** (`/api/workshop/discover`) to score curated catalogs, live **PortWatch** efforts/candidates, GitHub search results, and fork trees (`0–100`) by commit velocity, stars, recency, and hardware relevance, then track or feed any fork directly into MegaFork Studio.

<img src="docs/screenshots/08-discovery-algo.png" alt="PortWatch Discovery Algorithm" width="100%" />

---

### 5. Dev Window (In-Launcher Game Viewport & Live Telemetry)

Run and inspect **Miami Simulator** directly inside ViceDeck without juggling separate console windows:

- **Inside the ViceDeck window:** Click **`▶ Open Inside ViceDeck`** (or choose *In Dev Window* in the footer) and the game window is placed inside ViceDeck over the **Live Dev Viewport**, following resizes. **`Pop Out`** gives it its own window again; **`Snap`** saves a frame.
- **Real-Time Telemetry KPIs:** Track **LIVE FPS**, **FRAME TIME / DRAWS**, **GAME WINDOW** dimensions, and **UPTIME** alongside live streaming shader/PSO stdout logs (`Process Log`).
- **One-Click Debug Bundles:** Filter process logs or export a structured Markdown telemetry summary via **Copy Prompt Bundle** for quick bug triage.

<img src="docs/screenshots/05-dev-window.png" alt="Dev Window In-Launcher Game Viewport" width="100%" />

---

### 6. My Agents, Friend Agents & Agentic AI Workbench (`19` Tools)

Pick a quick objective (`Auto-Tune My GPU`, `Discover Top Forks`, `Check & Integrate Updates`, `Build My MegaFork`, `Audit Approvals`), dispatch prompts to your **Custom Agents & Friend Agents**, or describe any task. ViceDeck supports:

- **My Agents & Friend Agents Roster:** Add personal agents or import teammates' portable JSON Agent Cards (`openai_compat`, `vicedeck_peer`, or built-in offline `heuristic`), test connectivity with **`Ping`**, share secret-free cards into P2P chat (**`Share Peer`**), and dispatch live context runs—while keeping every API key strictly isolated inside gitignored `.vicedeck.local.json`.
- **Approval-Gated `19`-Tool Planner:** Propose explicit tool calls across `19` inspectable deck tools (`/api/agent/tools`, including `save_repo_locally`, `run_custom_agent`, `download_runtime_release`, `install_warehouse_mod`, and `run_preflight`) with confirmation before execution.

<img src="docs/screenshots/05-agentic-workbench.png" alt="Approval-Gated Agentic AI Workbench" width="100%" />

---

### 7. Off-Discord P2P Chat Mesh & Direct Fork Pushes

Skip third-party chat servers: ViceDeck runs an HTTP + **UDP `18429`** beacon for automatic LAN peer discovery and connects over VPN/Tailscale/ZeroTier by URL. Messages show their delivery status, and **Test** checks that a peer is reachable before you rely on it. Broadcast active fork commits to `#fork-approvals` or click **`Push Fork ↑`** so teammates can review, approve, and sync builds from inside chat.

<img src="docs/screenshots/04-messages.png" alt="Off-Discord P2P Messages" width="100%" />

---

### 8. 6-Tab Settings Control Center, Customizer & Auto-Update

Full command over your installation across six focused tabs: **Graphics & Launch** (Shader Backend, DLSS/FSR, Raytracing, FPS Cap, Texture Streaming Pool, Low-Overhead Game Mode, P-Core Affinity, Power Plan, Custom `shlex` CLI Flags), **Multiplayer & P2P** (Nickname, Role, Isolated P2P Port `18430` + Mesh Passphrase, Bind Port `18435`, UDP `18429` toggle), **Workspace & Preflight** (`Browse...` pickers, Shader Cache Hygiene, Diagnostic ZIP export, live preflight checks split into *To play* and *For building*), **App, Updates & Edition** (**Restart-to-Update**: ZIP/release installs are staged, `py_compile`-checked, backed up and rolled back on a failed boot; git installs fast-forward only — branch/release channels, Auto-Check / Auto-Apply toggles), **Environment & CLI**, and **Customize & Theme** (live accent swatches, custom colors, compact density, font scale, personal edition branding, sidebar tab visibility, pinned Home shortcuts, and the **Home background**: the default art, ViceDeck's skyline or your own image, with slow drift or still and a darken slider).

<img src="docs/screenshots/07-settings.png" alt="6-Tab Settings Control Center" width="100%" />

---

### 9. X / Twitter News & Live Sentiment Pulse

Follow `@handles`, `#topics`, or public RSS/Nitter feeds right from **News**. The **Watched X accounts** grid shows each account you follow (seeded from `app/news_sources.json`) with a one-click **Open on X**. ViceDeck aggregates live community pulse items alongside PortWatch updates, scores posts (`Bullish` / `Neutral` / `Cautious`), renders a 3-segment **Community Sentiment Meter**, lets you filter by mood or keyword, and surfaces trending pulse summaries on the Home News dock.

<img src="docs/screenshots/12-news-sentiment.png" alt="X Twitter News and Community Sentiment Pulse" width="100%" />

---

## Quick Start

### 1. Fresh Install

| Download | What you get | Run |
|---|---|---|
| **Release ZIP** (`ViceDeck-<version>.zip` on the Releases page, or `ViceDeck-Standalone.zip` on Pages) | Light ~1 MB `ViceDeck/` folder: launcher, `app/`, `ui/`, docs, `release-manifest.json` (SHA-256 per file) + a `.sha256` for the archive | Extract, double-click `Launch-ViceDeck.bat` (or `bash app/launch.sh`) |
| **Repo ZIP** (**Code → Download ZIP**) | Full source in `ViceDeck-main/` incl. `desktop/`, `tools/`, `tests/`, screenshots | Same |

Neither ZIP contains user state: `config.json` is created from `app/config.example.json` on first run, and `./workspace/`, `logs/` and secrets stay local.

### 2. Clone & Launch

```powershell
git clone https://github.com/your-org/vicedeck.git
cd vicedeck

# Single-click Windows launcher (or pass --dev / --browser / --install-extras)
Launch-ViceDeck.bat
```

Or simply **Download ZIP** from GitHub, extract anywhere, and double-click **`Launch-ViceDeck.bat`** (complete step-by-step manual in [`GUIDE.md`](GUIDE.md)). Runs on **Python 3.10+ stdlib** and opens in **its own window**: the frameless pywebview window if you installed it, otherwise an Edge (or Chrome) app window, which every Windows 10/11 PC already has. Your normal browser is only used with `--browser` or when neither is available.

### 3. Optional Embedded Desktop Window

```powershell
# Optional: frameless pywebview window + PrintWindow viewport streaming (ViceDeck already opens in its own Edge app window without it)
Launch-ViceDeck.bat --install-extras

# Optional: build standalone Windows WebView2 executable (desktop/)
cd desktop
cargo build --release
```

Verify the Edge-free window host anytime with `python app/vicedeck_window.py --check`.

### 4. Build & Verify a Release (maintainers)

```bash
python -m pytest -q                                   # unit tests (stdlib-only code under test)
python tools/build_release.py                         # -> dist/ViceDeck-<version>.zip + .sha256
python tools/make_repo_zip.py                         # -> dist/ViceDeck-main.zip (GitHub "Download ZIP" layout)
python tools/fresh_install_check.py dist/*.zip        # extract, boot, exercise the API, shut down; PASS/FAIL per step
```

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs these on Windows + Ubuntu with Python 3.10 and 3.13; pushing a `v*` tag publishes the release ZIP via [`release.yml`](.github/workflows/release.yml).

---

## Security Model

- **Control API** (`127.0.0.1:18420`) is loopback-only and every `/api` request must carry the per-session token cookie the launcher sets when it opens the UI, so other websites in your browser cannot change settings, launch programs, or trigger updates.
- **P2P listener** (`18430`) only accepts chat (ping + message receive, 64 KB cap). With a **Mesh Passphrase** set, messages are HMAC-signed and unsigned peers are rejected; the passphrase is never transmitted.
- **Secrets** (GitHub token, agent keys, mesh passphrase) live in gitignored `.vicedeck.local.json` / `config.json` and are excluded from release ZIPs and diagnostic bundles.

---

## GitHub Pages Interactive Preview & Direct ZIP Download

**New in Phase 17:** if ViceDeck is on your PC, press **Connect to my PC** on the Pages site and allow it in the ViceDeck window. The web link then runs the real app on your PC (it can even start ViceDeck for you). See [GUIDE.md](GUIDE.md#1-quick-start-from-zip-to-play).

Without that, ViceDeck runs interactively right in your browser (`PAGES PREVIEW`) backed by `localStorage` and includes one-click **`⬇ Download This Launcher`** buttons in the topbar and Hero:

1. Enable **Settings → Pages** using **GitHub Actions** ([`.github/workflows/pages.yml`](.github/workflows/pages.yml)) or **Deploy from branch** (`main` / `/`, where [`index.html`](index.html) redirects cleanly to `./ui/`).
2. During deployment, GitHub Actions automatically bundles the standalone `ViceDeck-Standalone.zip` package into `./downloads/` so visitors can click **`⬇ Download This Launcher`** right on the Pages screen, follow the 3-step launch guide (`Extract ZIP` → `Launch-ViceDeck.bat` → `Setup Wizard & PLAY`), and explore **Mods Warehouse**, **Discovery Algo**, **MegaFork Studio**, **X / Twitter Sentiment**, and **6-Tab Settings** live beforehand.

---

## P2P Mesh, Shared Living Folders & AI Setup

- **LAN & VPN P2P:** Keep ViceDeck running on port `18420` (with **UDP `18429`** discovery enabled or disabled inside **Settings → Multiplayer & P2P**) or add any remote friend URL (`http://100.x.y.z:18420`) manually in **Messages**.
- **Restart-to-Update:** When an update is found, the top-bar button turns into **`⬆ Restart to Update`** and Home shows an "update ready" banner; click either. ZIP/release installs download the new version, stage and `py_compile`-check it, back up the files being replaced to `.update_backup/`, and roll back automatically if the new version fails to boot. Git installs update with a fast-forward-only pull (no merge commits; a diverged checkout is left alone). Neither touches your `config.json`, `./workspace/`, `.vicedeck.local.json`, chat, or approvals.
- **Portable `./workspace/` Layout:** All downloaded runtimes, shader caches, game targets, mod overlays, telemetry runs, and checkpoints live inside gitignored `./workspace/`.

```text
ViceDeck/
├── Launch-ViceDeck.bat     # Single-click Windows launcher (--dev / --browser / --install-extras)
├── GUIDE.md                # Complete ZIP setup, Multiplayer Warehouse, P2P & MegaFork handbook
├── README.md               # Visual feature tour and quick-start documentation
├── index.html              # GitHub Pages entry redirect -> ./ui/
├── LICENSE                 # GPL-3.0-or-later license
├── .github/workflows/      # CI (ci.yml), GitHub Pages deploy (pages.yml), tagged releases (release.yml)
├── tools/                  # build_release.py, make_repo_zip.py, fresh_install_check.py
├── tests/                  # pytest suite for the stdlib helpers and release tooling
├── app/                    # Engine internals (cleanly tucked out of root for zero-clutter ZIPs)
│   ├── server.py           # Python 3.10+ HTTP/SSE backend, Warehouse, Combinator, Preflight & AI
│   ├── vicedeck_window.py  # Window host: pywebview → Edge/Chrome app window → browser fallback
│   ├── dev.py              # Zero-compile dev runner with automatic hot-reload
│   ├── config.example.json # Default AMD + NVIDIA presets, 29 PortWatch repos, 12 Warehouse mods
│   ├── milestones.json     # Release stage checklist
│   ├── DESIGN.md           # UI & twilight design system specification
│   └── requirements.txt    # Optional dependencies (Pillow, pywebview)
├── docs/                   # README hero (docs/hero/), feature screenshots (docs/screenshots/), demo GIF/MP4 + launch posts (docs/launch/)
├── desktop/                # Optional Rust (Tao + Wry) WebView2 desktop shell
└── ui/                     # Single-page frontend (live backend + zero-404 GitHub Pages preview)
```

---

## Community Links & Forking

- **Drop a repo link:** paste it in **Repositories** and use **Share to Community** (prefilled GitHub submission), or add it with `tools/community.py`. Accepted links become a line in [`community/repos.json`](community/repos.json) so the list stays in version control. Details in [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Fork ViceDeck:** the topbar **⑂ Fork** button walks you through it. Point **Restart to Update** at your fork, rename your edition, and ship your own curated list and Pages site. Details in [`FORKING.md`](FORKING.md).

---

## Make It Yours with an AI Agent

Fork ViceDeck, open the fork in **Claude Code**, **Codex**, **Cursor**, **Copilot** or any coding agent, paste a starter prompt, test, and launch your own edition.

1. **Fork** with the topbar **⑂ Fork** button and click **Follow my fork**.
2. **Clone** your fork and open it in your agent (`claude`, `codex`, or File → Open Folder).
3. **Paste a prompt** from **Guide → Make it yours with an AI agent**. **Copy** adds your edition, runtime, preset and GPU, never keys or paths.
4. **Test** with `python -m pytest -q` and `python app/dev.py`, then **▶ PLAY**, push, and **Restart to Update**.

| File | For |
| --- | --- |
| [`AGENTS.md`](AGENTS.md) | The agent: architecture, safe extension points and the rules (API stays loopback + token, secrets stay out of config, user data survives updates). `CLAUDE.md` imports it. |
| [`docs/AGENT_GUIDE.md`](docs/AGENT_GUIDE.md) | You: the full fork → agent → test → launch walkthrough. |
| [`docs/CLAUDE_CONSOLE.md`](docs/CLAUDE_CONSOLE.md) | Connect **Claude Desktop** or **Claude Code** to your running deck in one click (local MCP server, loopback + token only), and use the **Claude Console** in the Developer Dashboard: a prompt area, goals like *steady 60 fps*, preset and benchmark tuning, and your own MegaFork. |
| [`docs/AGENT_PROMPTS.md`](docs/AGENT_PROMPTS.md) | 15 copy-paste prompts: rebrand, theme, add a runtime, GPU preset, mod, news sources, catalog, bug fix, upstream sync, review, release. |

---

## Contributing & License

Contributions across **AMD RDNA** and **NVIDIA** tuning, **Multiplayer/ASI Mods**, UI polish, and P2P tooling are welcome via fork + pull request. Released under **`GPL-3.0-or-later`** — see [`LICENSE`](LICENSE) for details.

**License isolation policy:** compatible GPL-3.0(-or-later) community forks may be reviewed, approved, and cherry-picked across runtime branches inside ViceDeck; GPL-2.0-only or standalone-only components stay isolated in their own runtimes and the built-in License Firewall blocks mixing them into GPL-3.0 builds.
