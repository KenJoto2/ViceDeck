<p align="center">
  <img src="docs/vicedeck-logo.png" alt="ViceDeck" width="760" />
</p>

<p align="center">
  <strong>Unified AMD + NVIDIA Runtime Hub, Off-Discord P2P Chat &amp; Developer Workbench — Compatible with Miami Simulator</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-8b5cf6?style=flat-square" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-e85d99?style=flat-square" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/GPUs-AMD%20%2B%20NVIDIA-f59e0b?style=flat-square" alt="AMD + NVIDIA" />
  <img src="https://img.shields.io/badge/Compatible-Miami%20Simulator-38d96b?style=flat-square" alt="Miami Simulator Compatible" />
  <img src="https://img.shields.io/badge/License-GPL--3.0--or--later-262831?style=flat-square" alt="GPL-3.0" />
</p>

---

**ViceDeck** is a lightweight, zero-compile desktop runtime hub and community collaboration workspace built for **Miami Simulator** across **AMD** and **NVIDIA** GPUs. Run it straight from source using Python's standard library, tune hardware presets in one click, collaborate off-Discord over direct peer-to-peer chat, isolate upstream licenses cleanly, review fork commits via the Commit Approvals Queue, and triage logs with zero-key or local AI tooling.

## Features at a Glance

- **Unified AMD + NVIDIA Profiles & Modules**
  - Pre-configured profiles for NVIDIA 8 GB / 12 GB+ GPUs and AMD RDNA2 / RDNA3 GPUs (`Wave64` compute, descriptor sync, mip caps, async pipeline tuning).
  - Toggleable modules with per-field sliders/selectors, custom environment switches, and live effective environment preview.
- **Miami Simulator Launch & Display Control**
  - Persistent bottom bar with **Title**, **Hardware Profile**, **Play Mode** (`Single Player` / `Multiplayer`), **Window Mode** (`800×450`, `1280×720`, `Borderless`, `Fullscreen`, or docked **In Dev Window**), and the signature Vice-gradient **▶ PLAY** control.
- **Shared Repos, Rolling Combiner & Commit Approvals Queue**
  - Add or remove community AMD, NVIDIA, Cross-Vendor, and Standalone GitHub repositories cleanly.
  - Enforces a strict **GPL-2.0 License Firewall** (blocks GPL-2.0-only / standalone repos from cross-branch cherry-picking).
  - Submit fork commits into an auditable **Commit Approvals Queue**, share requests straight into `#fork-approvals`, and auto-rollback cleanly if a cherry-pick hits a conflict.
- **Living Workspace Folders & Portable Team Bundles**
  - One-click initialization creates portable `./workspace/{mods/overlay, runtimes, saves, runs, miami-simulator}` folders so updates never clobber user mods, saves, or local clones.
  - Export and import shareable JSON bundles (`vicedeck-bundle.json`) containing presets, mod configs, and tracked repo lists with zero secrets included.
- **Off-Discord P2P Chat Mesh**
  - Built-in edge-to-edge chat workspace (`#general-lobby`, `#nvidia-tuning`, `#amd-rdna-tuning`, `#fork-approvals`, `#multiplayer-coop`).
  - Automatic LAN peer discovery on **UDP port `18429`** plus manual peer URLs over **Tailscale / ZeroTier** and one-click **Push Fork ↑** cards.
- **Developer Dashboard & AI Workbench**
  - In-launcher viewport embedding (`SetParent` child window or live capture stream when `Pillow` is installed), searchable logs, telemetry history, and Git fork/commit/push.
  - **Zero-Key Prompt Bundles** (copy structured Markdown bundles of GPU stats, effective switches, pending approvals, and logs) plus optional **Local LLM (Ollama / LM Studio)** log & approval analysis stored in gitignored `.vicedeck.local.json`.
- **Built-In Launcher Guide & Zero-Compile Hot-Reload**
  - Full interactive **Guide** tab inside the UI with one-click setup triggers.
  - `dev.py` watches UI and backend changes for instant reload without compiling executables.

---

## Quick Start

### 1. Clone & Launch (Zero Dependencies Required)

```powershell
git clone https://github.com/your-org/vicedeck.git
cd vicedeck

# Start live dev server & open ViceDeck window (Python 3.11+ stdlib)
python dev.py --port 18420
```

Or double-click **`ViceDeck-Dev.cmd`** (hot-reload) / **`ViceDeck.cmd`** on Windows.

### 2. Optional Add-Ons

```powershell
# Optional: enable PrintWindow live frame streaming inside Developer Dashboard
pip install -r requirements.txt

# Optional: build standalone Windows WebView2 executable (desktop/)
cd desktop
cargo build --release
```

### 3. Initialize Your Living Workspace

1. Open **Guide** (or **Settings → Living Folders & Shareable Bundles**) inside ViceDeck.
2. Click **Initialize Living Workspace** (or **Auto-Init Workspace**).
3. Point **Game Executable Path** to your `MiamiSimulator.exe` and select your **NVIDIA** or **AMD RDNA** hardware preset.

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

## AI Integration (Zero-Key & Local LLMs)

ViceDeck supports AI-assisted debugging without requiring anyone to share API keys:

1. **Zero-Key Prompt Bundle (Always Available):** Click **Copy Prompt Bundle** in **Developer Dashboard** or **Guide** to copy Markdown containing GPU specs, active switches, pending commit approvals, and the latest logs — ready to paste into any AI chat.
2. **Local Ollama / LM Studio (Private On-Device):** Under **Developer Dashboard → AI Workbench**, click **Ollama** (`http://127.0.0.1:11434/v1`) or **LM Studio** (`http://127.0.0.1:1234/v1`), click **Save AI Config**, and run **Triage Recent Logs** or **Review Pending Approvals**. Endpoint settings and optional keys save strictly to gitignored `.vicedeck.local.json`.

---

## Repository Structure

```text
ViceDeck/
├── config.example.json   # Clean default AMD + NVIDIA + Miami Simulator config template
├── config.json           # Active runtime config (auto-initialized from config.example.json)
├── server.py             # Python 3.11+ HTTP/SSE backend, P2P hub, approvals, AI & tray service
├── dev.py                # Zero-compile dev runner with automatic hot-reload
├── launch.ps1            # Portable PowerShell launcher
├── ViceDeck.cmd          # Windows quick launcher
├── ViceDeck-Dev.cmd      # Windows dev hot-reload launcher
├── milestones.json       # Release stage checklist
├── DESIGN.md             # UI & Vice twilight design system specification
├── requirements.txt      # Optional dependencies (Pillow)
├── docs/                 # Project logo & documentation assets
├── desktop/              # Optional Rust (Tao + Wry) WebView2 desktop shell
└── ui/                   # Single-page frontend (HTML/CSS/JS + lightweight optimized icons)
```

---

## Contributing & License

Contributions across **AMD RDNA** and **NVIDIA** runtime tuning, UI polish, and P2P tooling are welcome via fork + pull request. Released under **`GPL-3.0-or-later`** — see [`LICENSE`](LICENSE) for details.
