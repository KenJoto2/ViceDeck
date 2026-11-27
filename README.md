<p align="center">
  <img src="docs/vicedeck-logo.png" alt="ViceDeck" width="760" />
</p>

<p align="center">
  <strong>Unified AMD + NVIDIA Runtime Hub, Off-Discord P2P Chat, Agentic Workbench &amp; Non-Edge Native Deck &mdash; Compatible with Miami Simulator</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-8b5cf6?style=flat-square" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20%2B%20GitHub%20Pages-e85d99?style=flat-square" alt="Windows + GitHub Pages" />
  <img src="https://img.shields.io/badge/GPUs-AMD%20%2B%20NVIDIA-f59e0b?style=flat-square" alt="AMD + NVIDIA" />
  <img src="https://img.shields.io/badge/Compatible-Miami%20Simulator-38d96b?style=flat-square" alt="Miami Simulator Compatible" />
  <img src="https://img.shields.io/badge/License-GPL--3.0--or--later-262831?style=flat-square" alt="GPL-3.0" />
</p>

---

**ViceDeck** is a lightweight, zero-compile desktop runtime hub and community collaboration workspace built for **Miami Simulator** across **AMD** and **NVIDIA** GPUs. Run it straight from a ZIP or clone in its own **Edge-free native window** (`pywebview` + stdlib `tkinter` host), pick your own game files, install mod ZIPs and community forks in-app, aggregate compatible GPL-3.0 stacks behind a strict **GPL-2.0 Firewall**, collaborate off-Discord over direct P2P chat, and run **approval-gated agentic automation** or preview the interactive deck directly on **GitHub Pages**.

## GitHub Pages Interactive Preview

ViceDeck includes a zero-404 static preview mode (`PAGES PREVIEW`) that runs interactively on GitHub Pages backed by browser `localStorage`:

1. Enable **Settings → Pages** using either:
   - **GitHub Actions** (already configured in [`.github/workflows/pages.yml`](.github/workflows/pages.yml)), or
   - **Deploy from branch:** `main` / `/ (root)` (root [`index.html`](index.html) redirects cleanly to `./ui/`).
2. Try out **Hardware Presets**, **Mod toggles**, **Stack Aggregation**, **Agentic Planner**, **P2P Message mockups**, and the **Guide** right in the browser before downloading the ZIP.

---

## Screenshots Tour

| Home Deck & Preset Bar | Mods & ZIP Archive Installer |
| :---: | :---: |
| ![ViceDeck Home Deck](docs/screenshots/01-home.png) | ![Mods and ZIP Installer](docs/screenshots/02-mods.png) |
| *Unified AMD + NVIDIA hero panel, rotating ticker, quick mods, and bottom Play bar.* | *Toggle hardware optimizations, stage mod ZIPs into `./workspace/mods/overlay/`, or add custom switches.* |

| Shared Repositories & Stack Aggregator | Off-Discord P2P Chat & Fork Sharing |
| :---: | :---: |
| ![Repositories and Aggregator](docs/screenshots/03-repositories.png) | ![P2P Messages](docs/screenshots/04-messages.png) |
| *Install upstream forks, aggregate compatible GPL-3.0 branches, and enforce the GPL-2.0 Firewall.* | *Automatic LAN UDP `18429` discovery, VPN peer links, and one-click `Push Active Fork` cards.* |

| Developer Dashboard & Agentic AI Workbench | Built-In Interactive Guide |
| :---: | :---: |
| ![Agentic AI Workbench](docs/screenshots/05-agentic-workbench.png) | ![Built-In Guide](docs/screenshots/06-guide.png) |
| *9 inspectable deck tools, approval-gated plan execution, Ollama/LM Studio & Zero-Key Prompt Bundles.* | *Six-section in-app setup manual covering files, P2P mesh, forks, aggregator, and agentic AI.* |

<p align="center">
  <img src="docs/screenshots/07-settings.png" alt="ViceDeck Settings, Browse Pickers and Living Workspace" width="760" /><br />
  <em>Native Browse file/folder pickers for game files, Living Workspace controls, and mergeable bundle import/export.</em>
</p>

---

## Features at a Glance

- **ZIP-Ready Onboarding & Non-Edge Native Window (`vicedeck_window.py`)**
  - Launches inside an isolated **`pywebview` frameless window** or built-in **`tkinter` matte-charcoal host** (no Edge browser dependency or kiosk profile needed).
  - Native **Browse...** pickers in **Settings → Living Folders** let ZIP users select `MiamiSimulator.exe`, `./workspace/`, or any custom mods folder in one click.
- **Unified AMD + NVIDIA Profiles, Mod ZIP Installer & Runtimes**
  - Pre-configured profiles for NVIDIA 8 GB / 12 GB+ GPUs and AMD RDNA2 / RDNA3 GPUs (`Wave64` compute, descriptor sync, mip caps, async pipeline tuning).
  - Drag or pick any `.zip` / `.ini` / `.cfg` via **Mods → + Install Mod ZIP / File** to unpack safely into `./workspace/mods/overlay/<pack>/` and register a toggleable card.
  - One-click **Install / Pull** on any community repository or Runtime card clones upstream repos cleanly into `./workspace/runtimes/`.
- **Stack Aggregator, Rolling Combiner & License Firewall**
  - Select multiple tracked community forks and click **⚡ Aggregate Selected** to generate a unified stack plan and queue commits for review.
  - Enforces a strict **GPL-2.0 License Firewall** (blocks GPL-2.0-only / standalone repos from cross-branch aggregation or cherry-picking).
  - Audit commits inside the **Commit Approvals Queue**, mirror updates to `#fork-approvals`, and auto-rollback cleanly on merge conflicts.
- **Miami Simulator Launch & Display Control**
  - Persistent bottom bar with **Title**, **Hardware Profile**, **Play Mode** (`Single Player` / `Multiplayer`), **Window Mode** (`800×450`, `1280×720`, `Borderless`, `Fullscreen`, or docked **In Dev Window**), and the signature Vice-gradient **▶ PLAY** control.
- **Off-Discord P2P Chat Mesh**
  - Built-in direct chat workspace (`#general-lobby`, `#nvidia-tuning`, `#amd-rdna-tuning`, `#fork-approvals`, `#multiplayer-coop`).
  - Automatic LAN peer discovery on **UDP port `18429`** plus manual peer URLs over **Tailscale / ZeroTier** and one-click **Push Active Fork ↑** cards.
- **Developer Dashboard & Agentic AI Integration**
  - In-launcher viewport embedding (`SetParent` child window or live capture stream when `Pillow` is installed), searchable logs, telemetry history, and Git fork/commit/push.
  - **Approval-Gated Agentic Planner (`/api/agent/tools`, `/api/ai/agent`, `/api/ai/execute-plan`):** Pick a quick goal chip or enter an objective; ViceDeck generates a structured multi-step tool plan using an offline Local Agent or your Ollama/LM Studio endpoint, previewing every action until you click **Approve & Execute Plan**.
  - **Zero-Key Prompt Bundles:** Copy Markdown bundles containing GPU specs, active switches, pending approvals, and recent logs for any external chat or IDE assistant.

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

1. **Approval-Gated Agentic Planner (Always Available Offline):** Under **Developer Dashboard → AI Workbench**, click any quick goal chip (`Auto-Tune My GPU`, `Setup Living Workspace`, `Aggregate Forks`, `Audit Approvals`) or write a custom objective. ViceDeck inspects your live deck state, proposes explicit tool calls (`GET /api/agent/tools` exposes 9 inspectable actions), and waits for you to click **Approve & Execute Plan**.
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
