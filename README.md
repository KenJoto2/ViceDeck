<p align="center">
  <img src="docs/vicedeck-logo.png" alt="ViceDeck" width="760" />
</p>

<p align="center">
  <strong>Unified AMD + NVIDIA Runtime Hub, Repo Discovery Algo, PortWatch Update Sensor, MegaFork Studio &amp; P2P Chat &mdash; Compatible with Miami Simulator</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-8b5cf6?style=flat-square" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20%2B%20GitHub%20Pages-e85d99?style=flat-square" alt="Windows + GitHub Pages" />
  <img src="https://img.shields.io/badge/GPUs-AMD%20%2B%20NVIDIA-f59e0b?style=flat-square" alt="AMD + NVIDIA" />
  <img src="https://img.shields.io/badge/Compatible-Miami%20Simulator-38d96b?style=flat-square" alt="Miami Simulator Compatible" />
  <img src="https://img.shields.io/badge/License-GPL--3.0--or--later-262831?style=flat-square" alt="GPL-3.0" />
</p>

---

**ViceDeck** is a lightweight, zero-compile desktop runtime hub and community collaboration workspace built for **Miami Simulator** across **AMD** and **NVIDIA** GPUs. Grab the ZIP or clone to run in its **Edge-free native window** (`pywebview` + stdlib `tkinter` host), browse your own game files, rank community repositories via the **Discovery Algorithm**, pull live **PortWatch & GitHub updates**, stitch multiple GPL-3.0 forks into your own **MegaFork**, fork the deck for yourself, collaborate off-Discord over direct P2P chat, or test interactively right on **GitHub Pages**.

## GitHub Pages Interactive Preview

ViceDeck includes a zero-404 static preview mode (`PAGES PREVIEW`) that runs interactively on GitHub Pages backed by browser `localStorage`:

1. Enable **Settings → Pages** using either:
   - **GitHub Actions** (already configured in [`.github/workflows/pages.yml`](.github/workflows/pages.yml)), or
   - **Deploy from branch:** `main` / `/ (root)` (root [`index.html`](index.html) redirects cleanly to `./ui/`).
2. Try out the **Curated Mains/Forks/MegaForks Catalog**, **Repo Discovery Algo**, **Update Sensor**, **MegaFork Studio**, **Self-Fork**, **Agentic Planner**, **P2P Chat**, and the **Guide** right in your browser before downloading the ZIP.

---

## Screenshots Tour

| Home Deck & Upscaled Animated Footer | Mods & ZIP Archive Installer |
| :---: | :---: |
| ![ViceDeck Home Deck](docs/screenshots/01-home.png) | ![Mods and ZIP Installer](docs/screenshots/02-mods.png) |
| *Custom wordmark, streamlined hero, `↻ Update` & `⑂ Fork` controls, and glossy `PLAY` bar.* | *Toggle hardware optimizations, stage mod ZIPs into `./workspace/mods/overlay/`, or add custom switches.* |

| Watchlist Drop/Paste & Curated Repos | Repo Discovery & Ranking Algo (0–100) |
| :---: | :---: |
| ![Watchlist Drop and Curated Repos](docs/screenshots/03-repositories.png) | ![Repo Discovery and Ranking Algo](docs/screenshots/08-discovery-algo.png) |
| *Drag/drop or paste GitHub URLs to watch & pin, filter by type/vendor, and fork any row.* | *Ranks Curated, PortWatch efforts/candidates, live GitHub search, and fork trees 0–100.* |

| Personal MegaFork Studio | 1-Click Easy Fork & Custom Edition |
| :---: | :---: |
| ![Personal MegaFork Studio](docs/screenshots/09-megafork-studio.png) | ![Easy Fork and Custom Edition Modal](docs/screenshots/10-easy-fork-modal.png) |
| *Combine a mainline base with firewall-approved GPL-3.0 forks into your own custom runtime.* | *Fork ViceDeck or any runtime, rename your own edition, preserve upstream updates, and push.* |

| Off-Discord P2P Chat & Fork Sharing | Developer Dashboard & Agentic AI Workbench |
| :---: | :---: |
| ![P2P Messages](docs/screenshots/04-messages.png) | ![Agentic AI Workbench](docs/screenshots/05-agentic-workbench.png) |
| *Automatic LAN UDP `18429` discovery, VPN peer links, and one-click `Push Active Fork` cards.* | *14 inspectable deck tools, approval-gated plan execution, Ollama/LM Studio & Zero-Key Prompt Bundles.* |

| Built-In Interactive Guide | Settings, Pickers & Edition Updater |
| :---: | :---: |
| ![Built-In Guide](docs/screenshots/06-guide.png) | ![ViceDeck Settings](docs/screenshots/07-settings.png) |
| *Seven-section in-app setup manual covering drop watchlist, updates, MegaForks, P2P, and AI.* | *Browse game files, set edition name & main upstream repo, and export/merge team bundles.* |

---

## Features at a Glance

- **Drag/Drop & Paste Repo Watchlist + `Ctrl+K` Command Bar (`/api/workshop/import-repos`)**
  - Drag `.txt` / `.json` / `.url` files or GitHub URLs anywhere over ViceDeck — or paste `https://github.com/owner/repo`, SSH URLs, or `owner/repo` lines in **Watchlist & Drop** or the top **`Ctrl+K`** bar — to watch, auto-classify (License Firewall), and pin (`★`) repos in your own edition.
- **Restart-to-Update From Main ViceDeck Repo (`/api/launcher/self-update`)**
  - Click **`↻ Update`** in the topbar to check the main ViceDeck repository and pull updates via **Git fast-forward** or **ZIP archive sync** (if downloaded as a ZIP) with automatic restart and auto-reconnect — preserving `config.json`, `./workspace/`, `.vicedeck.local.json`, chat, and approvals.
- **1-Click Easy Fork & Custom Editions (`⑂ Fork` / `/api/dev/fork-self`)**
  - Click **`⑂ Fork`** in the topbar, Home Hero, or any repository row to name your own edition, preserve `upstream`, set up a personal `my-fork` remote & branch, open GitHub fork creation, or push directly with an optional local PAT.
- **Curated Mainlines, Forks & MegaForks Catalog**
  - Ships 19 pre-vetted upstream repositories grouped by **Mains** (`Marvisak/VIctory`, `stellarr-studio/kelvaroq`, `Belobug/VIctory-Belobug-AMD`, `DexNom/VIctory`, `fxceless/victory-fork`), **MegaForks** (`rorodev6/victory-nvidia-megafork`, `Fayberr/Victory-United`, `NitricAcidDev/VIctory-Omega-Fork`, `Bebrik229/VIctory-NVIDIA-Hybrid`), popular GPU **Forks** (`Androtim/MiniVI`, `trustno1-coder/VIctory-NVIDIA`, `avatarmanz/VIctory-7900XTX`, etc.), and **Standalone** (`xcl-dev/xcl`).
- **Repo Discovery & Ranking Algorithm (`/api/workshop/discover`)**
  - Combines **PortWatch efforts & Scout candidates** (`portwatch-vi.xyz/data/tracker.json`), **GitHub Repository Search API**, **upstream fork-tree crawls**, and the **Curated Catalog**, scoring every repo `0–100` by recency, stars, forks, 7-day commit velocity, and technical match while gracefully handling GitHub rate limits.
- **Automatic PortWatch & Repo Update Sensor (`/api/updates/*`)**
  - Periodically polls PortWatch snapshots, tracked GitHub commit SHAs, and local clones in `./workspace/runtimes/`, lighting up the topbar **`🔔 Updates`** indicator so you can **Queue Approval**, **Cherry-Pick**, **Pull Runtime**, or **Merge** updates in one click.
- **Personal MegaFork Studio (`/api/megafork/build`) & Fork It Yourself (`/api/dev/fork-self`)**
  - Clone a GPL-3.0 base mainline into `./workspace/runtimes/<your-megafork>`, merge multiple selected community forks onto a clean `megafork/<slug>` branch with automatic conflict rollback and GPL-2.0 Firewall protection, activate it, `cargo build`, and launch **Miami Simulator** directly.
  - Configure your own GitHub fork remote (`my-fork`), custom branch, and optional PAT in **Developer Dashboard → Git, Fork & Push** to fork, branch, and push your own deck or runtime build.
- **ZIP-Ready Onboarding & Non-Edge Native Window (`vicedeck_window.py`)**
  - Launches inside an isolated **`pywebview` frameless window** or built-in **`tkinter` matte-charcoal host** (no Edge browser dependency or kiosk profile needed).
  - Native **Browse...** pickers in **Settings → Living Folders**, safe Mod ZIP unpacking into `./workspace/mods/overlay/`, and `VD_*` → upstream `VICTORY_*` environment bridge at game launch.
- **Off-Discord P2P Chat Mesh & Approval-Gated Agentic AI (`14` Tools)**
  - LAN auto-discovery on **UDP `18429`**, VPN peer links, and `#fork-approvals` notifications paired with **14 inspectable Agentic tools** (`/api/agent/tools`) and offline + Ollama/LM Studio plan execution.

---

## Quick Start

### 1. Download ZIP or Clone & Launch

```powershell
git clone https://github.com/your-org/vicedeck.git
cd vicedeck

# Start live dev server & open ViceDeck in its non-Edge native window
python dev.py --port 18420
```

Or double-click **`ViceDeck-Dev.cmd`** (hot-reload) / **`ViceDeck.cmd`** on Windows. Both run cleanly with **Python 3.11+ stdlib** via the built-in `tkinter` host!

### 2. Optional Native Framing & Viewport Capture

```powershell
# Optional: enables frameless pywebview window + in-launcher PrintWindow streaming
pip install -r requirements.txt

# Optional: build standalone Windows WebView2 executable (desktop/)
cd desktop
cargo build --release
```

Verify the Edge-free window host anytime with `python vicedeck_window.py --check`.

### 3. Configure From the Deck (No Manual Config Editing Needed)

1. Open **Settings → Living Folders & Shareable Bundles** (or the **Home → Setup Files** shortcut).
2. Click **Auto-Init Workspace** and **Browse...** to select your `MiamiSimulator.exe`.
3. Install mod archives with **Mods → + Install Mod ZIP / File**, clone or aggregate stacks under **Repositories**, and pick your **NVIDIA** or **AMD RDNA** preset in the bottom bar.

---

## P2P Chat Mesh Setup (Off-Discord Collaboration)

- **Same Network (LAN):** Leave ViceDeck running on port `18420`. Each node broadcasts a lightweight `vicedeck_peer` discovery packet on **UDP `18429`** every 10 seconds and appears automatically under *Peers & Servers*.
- **Over the Internet (Tailscale / ZeroTier / VPN):** Copy your local node URL shown in **Messages** (for example `http://100.x.y.z:18420`), share it with your group, and click **+** in *Peers & Servers* to link nodes directly.
- **Channel History & Fork Pushes:** Click **Push Fork ↑** (or **+** in the message box) to broadcast your active branch, commit SHA, and remote URL cleanly.

---

## Shared Repos, Living Folders & Commit Approvals

### Living Folder Layout

All user data stays portable and gitignored inside `./workspace/`:

```text
workspace/
├── miami-simulator/     # Target executable folder
├── mods/overlay/        # Living overlay drop-in folder (custom INIs, packs)
├── runtimes/            # Local git clones of approved AMD / NVIDIA forks
├── cache/               # Shader & PSO cache directories per runtime
├── saves/               # Snapshot save checkpoints
└── runs/                # Telemetry & benchmark run summaries
```

### Commit Approvals & License Firewall

1. Open **Repositories**, click **+ Add Shared Repo** to add a friend's fork, and choose `NVIDIA`, `AMD`, `Cross-Vendor`, or `Standalone` (`GPL-2.0-only`).
2. Select a runtime target and source fork in **Rolling Combiner**, click **Load Commits**, and click **Submit Approval**.
3. Peers see the commit in both the **Commit Approvals Queue** and `#fork-approvals`, including an automatic **Firewall PASS / BLOCK** badge.
4. Clicking **Approve & Apply** validates the license firewall, runs `git cherry-pick --no-commit`, commits cleanly if conflict-free, and rolls back automatically on conflicts.

---

## AI & Agentic Integration (Offline Local Agent, Zero-Key & Ollama/LM Studio)

ViceDeck supports agentic automation and AI-assisted debugging without requiring anyone to share API keys:

1. **Approval-Gated Agentic Planner (Always Available Offline):** Under **Developer Dashboard → AI Workbench**, click any quick goal chip (`Auto-Tune My GPU`, `Discover Top Forks`, `Check & Integrate Updates`, `Build My MegaFork`, `Audit Approvals`) or write a custom objective. ViceDeck inspects your live deck state, proposes explicit tool calls (`GET /api/agent/tools` exposes 14 inspectable actions), and waits for you to click **Approve & Execute Plan**.
2. **Local Ollama / LM Studio (Private On-Device):** Click **Ollama** (`http://127.0.0.1:11434/v1`) or **LM Studio** (`http://127.0.0.1:1234/v1`), click **Save AI Config**, check *Use Configured LLM Endpoint* (or run **Triage Recent Logs** / **Review Pending Approvals**). Endpoint settings and optional keys save strictly to gitignored `.vicedeck.local.json`.
3. **Zero-Key Prompt & Tool Bundles:** Click **Copy Zero-Key Prompt Bundle** or **Copy Tool Manifest** to copy structured Markdown or JSON schemas for external coding agents and AI chats.

---

## Repository Structure

```text
ViceDeck/
├── index.html            # GitHub Pages entry redirect -> ./ui/
├── .github/workflows/    # GitHub Pages static deployment workflow (pages.yml)
├── config.example.json   # Clean default AMD + NVIDIA + Miami Simulator config template
├── config.json           # Active runtime config (auto-initialized from config.example.json)
├── server.py             # Python 3.11+ HTTP/SSE backend, P2P hub, installers, aggregator, AI & tray service
├── vicedeck_window.py    # Edge-free native window wrapper (pywebview frameless + stdlib tkinter fallback)
├── dev.py                # Zero-compile dev runner with automatic hot-reload
├── launch.ps1            # Portable PowerShell launcher
├── ViceDeck.cmd          # Windows quick launcher
├── ViceDeck-Dev.cmd      # Windows dev hot-reload launcher
├── milestones.json       # Release stage checklist
├── DESIGN.md             # UI & Vice twilight design system specification
├── requirements.txt      # Optional dependencies (Pillow, pywebview)
├── docs/                 # Project logo & feature screenshots (docs/screenshots/)
├── desktop/              # Optional Rust (Tao + Wry) WebView2 desktop shell
└── ui/                   # Single-page frontend (live backend + zero-404 GitHub Pages preview mode)
```

---

## Contributing & License

Contributions across **AMD RDNA** and **NVIDIA** runtime tuning, UI polish, and P2P tooling are welcome via fork + pull request. Released under **`GPL-3.0-or-later`** — see [`LICENSE`](LICENSE) for details.
