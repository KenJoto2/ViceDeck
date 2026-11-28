<p align="center">
  <img src="docs/vicedeck-logo.png" alt="ViceDeck" width="760" />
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

**ViceDeck** is a lightweight, zero-compile, zero-warning desktop runtime hub built for **Miami Simulator** across **AMD**, **NVIDIA**, and **Intel** GPUs. Extract the ZIP — keeping only [`Launch-ViceDeck.bat`](Launch-ViceDeck.bat), [`README.md`](README.md), and [`GUIDE.md`](GUIDE.md) at the root with zero bundled `.exe`, `.dll`, or `.ps1` binaries — complete the **4-Step Setup Wizard**, install **Multiplayer Co-Op & Community Mods**, combine forks safely through the **License Firewall**, embed the game directly inside the **Dev Window**, or test everything live on **GitHub Pages**.

<p align="center">
  <img src="docs/screenshots/01-home.png" alt="ViceDeck Home Deck" width="100%" />
</p>
<p align="center"><em>Main Home Deck &mdash; PortWatch news &amp; telemetry feed, quick GPU mod toggles, P2P community pulse, one-click Setup Wizard, Restart-to-Update, Fork controls, and the glossy PLAY bar.</em></p>

---

## Feature Walkthrough

### 1. Zero-Warning First-Run Setup Wizard

Launch [`Launch-ViceDeck.bat`](Launch-ViceDeck.bat) and ViceDeck auto-initializes your local `config.json` and opens a guided 4-step wizard. Browse to your `MiamiSimulator.exe`, initialize your portable `./workspace/` folders, accept the auto-detected **AMD** or **NVIDIA** GPU preset, optionally stage **MiamiNet P2P Co-Op** + **Ultimate ASI Loader**, and verify every prerequisite via the live 7-point **Launch Preflight Checklist**.

<img src="docs/screenshots/11-setup-wizard.png" alt="First-Run Setup Wizard" width="100%" />

---

### 2. Mods & Multiplayer Warehouse (Zero-Touch Overlays)

Switch any hardware module on or off (`NVIDIA 8GB VRAM Guard`, `AMD RDNA Wave64`, `KBM + Mouse Camera`, `Async Pipeline`) or browse **Mods Warehouse** with 12 ready-to-install packages across **Multiplayer / Co-Op**, **Loaders & Tools**, **Performance**, and **Visuals**:

- **Multiplayer Ready:** Install `MiamiNet P2P Co-Op Bridge`, `ViceRP Dedicated Lobby Helper`, `Vicinity Voice Chat Config`, or `Dual-Pad & Co-Op Input Enabler` in one click.
- **ASI Loader & Archive Tools:** Stage `ThirteenAG/Ultimate-ASI-Loader` (`scripts/` + `asi_loader.ini`), `breadbbbb/rpf9-explorer`, and `nullbrik/RageForge` bridges directly, with optional one-click GitHub tool cloning.
- **Safe Overlay Staging:** Every warehouse install or dropped `.zip` / `.ini` writes strictly to `./workspace/mods/overlay/<mod-id>/` and stages `vicedeck_active_mods.json` + `vicedeck_mp.json` (`VICTORY_OVERLAY_DIR`) at launch so base game files stay clean.

<img src="docs/screenshots/02-mods.png" alt="Mods and Multiplayer Warehouse" width="100%" />

---

### 3. Project Mandy Spotlight, Repo Combinator, License Firewall & Local Vault

Manage `29+` curated PortWatch repositories led prominently by **Project Mandy (`ProjectLeonida/mandy`)** (`FEATURED · LEONIDA CONTINUED`, GPL-3.0 static recompilation + Vulkan SPIR-V pipeline for **Miami Simulator**) alongside `ItsNotRexed/Leonida`, `Marvisak/VIctory`, `Belobug/VIctory-Belobug-AMD`, `R0Y00/Xbox2Windows`, `stellarr-studio/kelvaroq`, `ToLIManl/VIctory-Hydra`, and any custom repo you drop, paste, or clone locally:

- **Project Mandy Spotlight & 1-Click Runtime Activation:** Save `ProjectLeonida/mandy` locally into `./workspace/repos/`, inspect commits, or set `project_mandy` active directly from the featured Spotlight banner.
- **Local Repo Vault (`./workspace/repos/`):** Clone any repository locally, initialize fresh local git projects (`+ New Local Repo`), configure `origin`/custom remotes, pull updates, commit all changes, push upstream using ephemeral session PAT headers, or export a clean source `.zip`.
- **How the Repo Combinator works:** Choose a target runtime branch, select any `GPL-3.0` fork, load its recent commits, and either **Cherry-Pick** directly or submit commits to the **Approvals Queue** for teammates to review.
- **Automatic License Firewall:** Any `GPL-2.0-only` standalone runtime (such as `xcl-dev/xcl`) is automatically tagged **ISOLATED** and blocked from cross-branch mixes into `GPL-3.0` builds.
- **Watchlist Dropzone & `Ctrl+K`:** Drop `.txt`, `.json`, `.url` files or paste GitHub URLs anywhere over ViceDeck to watch, classify, and pin (`★`) custom forks immediately.

<img src="docs/screenshots/03-repositories.png" alt="Repo Combinator and Curated Watchlist" width="100%" />

---

### 4. Personal MegaFork Studio & PortWatch Discovery Algo

Stitch your own multi-fork runtime locally without manual command-line merges: pick a mainline base (`ItsNotRexed/Leonida`, `Marvisak/VIctory`, `xcl-dev/xcl`, or `ToLIManl/VIctory-Hydra`), check off compatible **AMD** and **NVIDIA** donor forks, dry-run or build onto a clean `megafork/<slug>` branch with automatic conflict rollback, compile with `cargo build`, and activate it in one click.

<img src="docs/screenshots/09-megafork-studio.png" alt="Personal MegaFork Studio" width="100%" />

Use **Discover Algo** (`/api/workshop/discover`) to score curated catalogs, live **PortWatch** efforts/candidates, GitHub search results, and fork trees (`0–100`) by commit velocity, stars, recency, and hardware relevance, then track or feed any fork directly into MegaFork Studio.

<img src="docs/screenshots/08-discovery-algo.png" alt="PortWatch Discovery Algorithm" width="100%" />

---

### 5. Dev Window (In-Launcher Game Viewport & Live Telemetry)

Run and inspect **Miami Simulator** directly inside ViceDeck without juggling separate console windows:

- **Docked or Native Embed:** Click **`▶ Open Inside ViceDeck`** (or choose *In Dev Window* in the footer) to dock the game canvas inside the **Live Dev Viewport**, or use **`Embed Native`** / **`Pop Out`** / **`Snap`** to reparent, detach, or capture high-res window frames (`PrintWindow`).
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

Skip third-party chat servers: ViceDeck runs an HTTP + **UDP `18429`** beacon for automatic LAN peer discovery and connects over VPN/Tailscale/ZeroTier by URL. Broadcast active fork commits to `#fork-approvals` or click **`Push Fork ↑`** so teammates can review, approve, and sync builds from inside chat.

<img src="docs/screenshots/04-messages.png" alt="Off-Discord P2P Messages" width="100%" />

---

### 8. 6-Tab Settings Control Center, Customizer & Auto-Update

Full command over your installation across six focused tabs: **Graphics & Launch** (Shader Backend, DLSS/FSR, Raytracing, FPS Cap, Texture Streaming Pool, Low-Overhead Game Mode, P-Core Affinity, Power Plan, Custom `shlex` CLI Flags), **Multiplayer & P2P** (Nickname, Role, Isolated P2P Port `18430` + Mesh Passphrase, Bind Port `18435`, UDP `18429` toggle), **Workspace & Preflight** (`Browse...` pickers, Shader Cache Hygiene, Diagnostic ZIP export, 12-point checks), **App, Updates & Edition** (5-stage **Atomic Restart-to-Update** with rollback, branch/release channels, Auto-Check / Auto-Apply toggles), **Environment & CLI**, and **Customize & Theme** (live accent swatches, custom colors, compact density, font scale, personal edition branding, sidebar tab visibility, and pinned Home shortcuts).

<img src="docs/screenshots/07-settings.png" alt="5-Tab Settings Control Center" width="100%" />

---

### 9. X / Twitter News & Live Sentiment Pulse

Follow `@handles`, `#topics`, or public RSS/Nitter feeds right from **News**. ViceDeck aggregates live community pulse items alongside PortWatch updates, scores posts (`Bullish` / `Neutral` / `Cautious`), renders a 3-segment **Community Sentiment Meter**, lets you filter by mood or keyword, and surfaces trending pulse summaries on the Home News dock.

<img src="docs/screenshots/12-news-sentiment.png" alt="X Twitter News and Community Sentiment Pulse" width="100%" />

---

## Quick Start

### 1. Download ZIP or Clone & Launch

```powershell
git clone https://github.com/your-org/vicedeck.git
cd vicedeck

# Single-click Windows launcher (or pass --dev / --browser / --install-extras)
Launch-ViceDeck.bat
```

Or simply **Download ZIP** from GitHub, extract anywhere, and double-click **`Launch-ViceDeck.bat`** (complete step-by-step manual in [`GUIDE.md`](GUIDE.md)). Runs cleanly with **Python 3.10+ stdlib** via the built-in Edge-free `tkinter` host + system browser.

### 2. Optional Embedded Desktop Window

```powershell
# Optional: enables frameless pywebview embedded window + PrintWindow viewport streaming
Launch-ViceDeck.bat --install-extras

# Optional: build standalone Windows WebView2 executable (desktop/)
cd desktop
cargo build --release
```

Verify the Edge-free window host anytime with `python app/vicedeck_window.py --check`.

---

## GitHub Pages Interactive Preview & Direct ZIP Download

ViceDeck runs interactively right in your browser (`PAGES PREVIEW`) backed by `localStorage` and includes one-click **`⬇ Download This Launcher`** buttons in the topbar and Hero:

1. Enable **Settings → Pages** using **GitHub Actions** ([`.github/workflows/pages.yml`](.github/workflows/pages.yml)) or **Deploy from branch** (`main` / `/`, where [`index.html`](index.html) redirects cleanly to `./ui/`).
2. During deployment, GitHub Actions automatically bundles the standalone `ViceDeck-Standalone.zip` package into `./downloads/` so visitors can click **`⬇ Download This Launcher`** right on the Pages screen, follow the 3-step launch guide (`Extract ZIP` → `Launch-ViceDeck.bat` → `Setup Wizard & PLAY`), and explore **Mods Warehouse**, **Discovery Algo**, **MegaFork Studio**, **X / Twitter Sentiment**, and **5-Tab Settings** live beforehand.

---

## P2P Mesh, Shared Living Folders & AI Setup

- **LAN & VPN P2P:** Keep ViceDeck running on port `18420` (with **UDP `18429`** discovery enabled or disabled inside **Settings → Multiplayer & P2P**) or add any remote friend URL (`http://100.x.y.z:18420`) manually in **Messages**.
- **Restart-to-Update:** Click **`↻ Update`** in the top bar to pull code updates from upstream via Git or ZIP without touching your `config.json`, `./workspace/`, `.vicedeck.local.json`, chat, or approvals.
- **Portable `./workspace/` Layout:** All downloaded runtimes, shader caches, game targets, mod overlays, telemetry runs, and checkpoints live inside gitignored `./workspace/`.

```text
ViceDeck/
├── Launch-ViceDeck.bat     # Single-click Windows launcher (--dev / --browser / --install-extras)
├── GUIDE.md                # Complete ZIP setup, Multiplayer Warehouse, P2P & MegaFork handbook
├── README.md               # Visual feature tour and quick-start documentation
├── index.html              # GitHub Pages entry redirect -> ./ui/
├── LICENSE                 # GPL-3.0-or-later license
├── .github/workflows/      # GitHub Pages static deployment workflow (pages.yml)
├── app/                    # Engine internals (cleanly tucked out of root for zero-clutter ZIPs)
│   ├── server.py           # Python 3.10+ HTTP/SSE backend, Warehouse, Combinator, Preflight & AI
│   ├── vicedeck_window.py  # Edge-free native window wrapper (pywebview + stdlib tkinter)
│   ├── dev.py              # Zero-compile dev runner with automatic hot-reload
│   ├── config.example.json # Default AMD + NVIDIA presets, 28 PortWatch repos, 12 Warehouse mods
│   ├── milestones.json     # Release stage checklist
│   ├── DESIGN.md           # UI & twilight design system specification
│   └── requirements.txt    # Optional dependencies (Pillow, pywebview)
├── docs/                   # Project wordmark & feature screenshots (docs/screenshots/)
├── desktop/                # Optional Rust (Tao + Wry) WebView2 desktop shell
└── ui/                     # Single-page frontend (live backend + zero-404 GitHub Pages preview)
```

---

## Contributing & License

Contributions across **AMD RDNA** and **NVIDIA** tuning, **Multiplayer/ASI Mods**, UI polish, and P2P tooling are welcome via fork + pull request. Released under **`GPL-3.0-or-later`** — see [`LICENSE`](LICENSE) for details.
