# ViceDeck Complete Operator Guide

Welcome to **ViceDeck**, a zero-install, Edge-free, MIT-licensed desktop manager and runtime bridge for **Miami Simulator** across **AMD**, **NVIDIA**, and **Intel** GPUs.

---

## 1. Zero-Warning ZIP Quick Start

1. Download the repository ZIP from GitHub and extract it anywhere (no installer, no admin prompt, no bundled `.exe`/`.dll`/`.ps1` files).
2. Inside the extracted folder, keep these top-level files together alongside `app/` and `ui/`:
   - **`Launch-ViceDeck.bat`** — Double-click on Windows to launch ViceDeck (supports `--browser`, `--dev`, `--port <N>`, `--install-extras`, `--help`).
   - **`app/launch.sh`** — Cross-platform POSIX launcher for **Linux / macOS** (`bash app/launch.sh`, supporting `--port <N>`, `--browser`, `--dev`, `--install-extras`, `--check`, `--help`).
   - **`README.md`** — Overview, screenshots, architecture, and live GitHub Pages preview link.
   - **`GUIDE.md`** — This complete handbook.
3. On first launch, `config.json` is automatically initialized and deep-merged from `app/config.example.json` (so clean ZIP extractions and upstream pulls never conflict with your local paths or presets).

### Requirements
- **Windows 10 / 11 (x64)** or **Linux / macOS** with **Python 3.10+** (`Add Python to PATH` checked on Windows).
- **Git** installed on `PATH` for cloning/building community runtime repositories and applying Restart-to-Update pulls.
- Optional: `Launch-ViceDeck.bat --install-extras` installs `pywebview` if you want a frameless native OS webview window instead of the standard tkinter host + system browser.

---

## 2. First-Run Setup Wizard

When you open ViceDeck locally for the first time, the **4-Step Setup Wizard** launches automatically (or anytime via **Hero -> Setup Wizard** or **Settings -> Workspace & Preflight -> Re-run Setup Wizard**):

1. **Step 1 — Game & Workspace Folders**: Browse to your Miami Simulator executable and game root folder, or pick custom **Workspace**, **Saves**, **Shader Cache**, and **Mods** directories.
2. **Step 2 — GPU & Runtime Profile**: Inspect auto-detected GPU vendor/VRAM, pick an **AMD**, **NVIDIA**, or **Low-VRAM / Laptop** preset, and choose your preferred window & display mode.
3. **Step 3 — Runtime & Multiplayer Starter**: Optionally clone a starter runtime repository (`Marvisak/VIctory`, `Belobug/VIctory-Belobug-AMD`, `trustno1-coder/VIctory-NVIDIA`, `ToLIManl/VIctory-Hydra`, or `R0Y00/Xbox2Windows`) and install starter **Multiplayer / Co-Op** + **ASI Loader** warehouse packages.
4. **Step 4 — Preflight & Ready to Play**: Review live preflight checks (Python, Git, workspace, executable path, runtime binary, staged mods) and click **Complete Setup & Close**.

---

## 3. Proper Game Launch Pipeline & Playability Engine

When you click the pink-to-purple gradient **▶ PLAY** footer button (or **Launch Safe Mode** / **Preview Launch Command**):

1. **Runtime Launch Adapter & Environment Resolution (`VD_*` -> `VICTORY_*` / `XCL_*`)**:
   - Uses each runtime's native launch template (`VIctory`, `Leonida`, `xcl`, `Xbox2Windows`, etc.) and builds vendor-tuned environment variables (`VICTORY_ADAPTER_PREF`, `VICTORY_SHADER_BACKEND`, `VICTORY_ASYNC_COMPUTE`, `VICTORY_PRESENT_MODE`, `VICTORY_DLSS_FSR_MODE`, `VICTORY_RESOLUTION_SCALE`, `VICTORY_FPS_CAP`, `VICTORY_TEXTURE_STREAMING_MB`, `VICTORY_RAYTRACING_MODE`, `VICTORY_FAST_CORES`, `VICTORY_SMOOTH_MOTION`, `VICTORY_AUTO_ENTER_GAME`, `VICTORY_LOW_LATENCY`, `VICTORY_ONLINE_OFFLINE_BYPASS`, plus `DXVK_STATE_CACHE_PATH` / `__GL_SHADER_DISK_CACHE_PATH` / `XCL_CACHE_DIR` pointing into `./workspace/cache/`).
   - **Single Player vs. Multiplayer** footer toggle directly controls `VD_MP_ENABLED` and `vicedeck_mp.json`.
2. **Manifest-Tracked Hardlink Mod Overlay & Conflict Matrix**:
   - Stages enabled mods in load order (`↑` / `↓`) using instant zero-copy NTFS **hardlinks** (`os.link`, falling back cleanly to copy across volumes), prunes files from disabled/removed mods via `.vicedeck_manifest.json`, and surfaces overlapping path conflicts directly in **Mods**.
3. **Zero-Stutter OS & Shader Cache Safeguards**:
   - **Low-Overhead Game Mode** pauses heavy background telemetry/GitHub sensors while the game is running.
   - Optional **Pin Hybrid CPU P-Cores** (`GetLogicalProcessorInformationEx` + `SetProcessAffinityMask`) and **Session High-Performance Power Plan** (auto-restored on exit), plus **Shader Cache Driver-Change Guard**, **Pre-Warm**, **Archive & Purge**, and full **Process Tree Termination** on Stop.
   - Non-zero exits trigger **Crash Exit-Code Intelligence** (decoding `0x887A0005`, `0x887A0006` TDR/Device Hung, `0xC0000005`, `0xC0000135`, and rapid crash loops) with **Launch Safe Mode** and **Export PII-Scrubbed Diagnostic ZIP**.

---

## 4. Mods Warehouse (Multiplayer + Community)

Open **Mods -> Mods Warehouse (MP + Community)** to browse ready-to-stage packages filtered by category:

- **Multiplayer / Co-Op**:
  - `MiamiNet P2P Co-Op Bridge` — LAN/VPN UDP co-op discovery + session relay config (`vicedeck_mp.json`).
  - `ViceRP Dedicated Lobby Helper` — Custom host relay & tickrate (`30`/`60` Hz) starter config.
  - `FiveM-Style Vicinity Voice Config` — Spatial proximity voice range & push-to-talk overlay `.ini`.
  - `Split-Screen & Dual-Pad Enabler` — Dual XInput controller binding override.
- **Loaders & Tools**:
  - `Ultimate ASI Loader Bridge` — Stage `dinput8.dll` / `.asi` plugin folder layout (`ThirteenAG/Ultimate-ASI-Loader`).
  - `RPF9 Archive Explorer Bridge` — Workspace manifest & unpack paths (`breadbbbb/rpf9-explorer`).
  - `RageForge Asset & Texture Prep` — Asset workspace staging (`nullbrik/RageForge`).
- **Performance & Visuals**:
  - `8GB–10GB VRAM Card-Buffer Clamp`, `Shader Pipeline Warmup Boost`, `Low-Latency Input & Raw Mouse`, `4K Crisp Sharpness & Bloom Balance`, and `Free-Cam & HUD Toggle Hotkeys`.

All warehouse installs create real active overlay files inside `./workspace/mods/overlay/<mod-id>/` and optionally clone linked GitHub tool repositories into `./workspace/tools/<mod-id>/`.

---

## 5. PortWatch Live Discovery, MegaFork & Easy Forking

- **Discovery Tab (`PortWatch Tracker + GitHub Search`)**:
  - Fetches live efforts, tools, and candidate forks from the configurable **PortWatch** endpoint (`https://portwatch-vi.xyz/data/tracker.json` by default) and queries public GitHub repositories in real time.
  - Drag-and-drop URLs, paste newline/comma/space lists, or drop `.txt`/`.json` files into **Watchlist Dropzone** to track custom forks immediately.
- **MegaFork Integration Studio**:
  - Pick an upstream main (`Marvisak/VIctory`, `ItsNotRexed/Leonida`, `xcl-dev/xcl`, `ToLIManl/VIctory-Hydra`), cherry-pick or blend donor forks across AMD/NVIDIA/Xbox layers, run build scripts, and manage conflicts.
- **Easy Forking (`Fork -> Track -> Build -> Launch -> Push`)**:
  - Enter your fork's `owner/repo` (or full URL), update `origin` remote, export/import your portable **Edition Bundle** JSON, or use the **5-Stage Atomic Self-Updater** (stages & `py_compile`-validates updates before swapping, preserves `config.json`/`workspace/`/`.vicedeck.local.json`, backs up `.update_backup/` for **One-Click Rollback**, supports **Main Branch vs. Stable Releases** channels + live changelog preview, ETag-caches GitHub API quota, cleanly waits for port handoff via `--wait-pid`, and includes an automatic boot-failure watchdog rollback in `vicedeck_window.py`).

---

## 6. Off-Discord P2P Chat Mesh, Releases & Agentic Tooling

- **Isolated Direct P2P Mesh (`18430`)**:
  - Control APIs and settings stay strictly bound to `127.0.0.1` (localhost-only), while LAN/VPN peer discovery & chat messages listen on an isolated P2P HTTP port (**`18430`** by default, serving only `/api/chat/ping` and `/api/chat/p2p-receive` with a strict `64 KB` payload cap) plus the toggleable UDP beacon (`18429`).
  - Configure **P2P Port (`18430`)** and an optional **Mesh Passphrase** (`X-ViceDeck-Mesh-Key`) in **Settings -> Multiplayer & P2P** so only trusted peers with the matching secret can post messages to your node.
  - Share patch notes, join custom `#channels`, connect remote friend URLs, and **Push Active Fork** directly to connected peers.
- **Prebuilt Runtime Releases (`⬇ Download Release`)**:
  - In **Developer Dashboard -> Runtimes**, click **`⬇ Download Release`** next to any tracked runtime repository to fetch prebuilt Windows/archive binaries directly from GitHub Releases into `./workspace/runtimes/<id>/release-bin/` without requiring a full local C++/Rust toolchain.
- **Agentic Integration & Shared Approval Gates**:
  - Open **AI Assistant** anytime to run deterministic tool plans (`17` tools spanning repo search, cloning, prebuilt release downloads, building, preflight checks, warehouse installs, preset switching, game launching, and live diagnostic triage).
  - Write/destructive actions can optionally wait for multi-user confirmation in **Approvals & Living Folders** (Shared Folder Mode safely mirrors approved saves, mods, and runtime packages into your chosen shared folder).

---

## 7. Replete Settings Reference (5 Sub-Tabs)

Go to **Settings** for full control across five focused sub-tabs:
1. **Graphics & Launch**: Preset selector, Shader Backend, DLSS/FSR Upscaler, Raytracing Mode, FPS Cap, Texture Streaming Pool, Resolution Scale, Fullscreen/Windowed mode, Windows Process Priority, **Low-Overhead Game Mode**, **Pin Hybrid P-Cores**, **Session High-Performance Power Plan**, Custom CLI Flags, and **Preview Launch Command**.
2. **Multiplayer & P2P**: P2P Nickname, Co-Op Role (`auto`/`host`/`client`), Dedicated P2P Port (`18430`), Optional Mesh Passphrase, Bind Port (`18435`), Peer Relay URL, Lobby Tickrate, NAT UPnP toggle, and UDP LAN Discovery toggle (`18429`).
3. **Workspace & Preflight**: Game Executable, Runtime Binary / MegaFork selector, Mods Overlay, Workspace, Saves, Shader Cache (all with OS **Browse...** dialogs), **Shader Cache Hygiene & Driver-Change Guard** (**Pre-Warm** / **Archive & Purge**), **Export Diagnostic ZIP**, plus expanded **12-Point Launch Preflight Checklist** (`TdrDelay`, disk space, VRAM headroom, Game Mode/HAGS, VC++ Runtime, with copyable `Fix` hints).
4. **App, Updates & Edition**: Custom Edition Name, Window Mode (`Auto` / `System Browser` / `Tray`), Auto-Open Browser, **Auto-Backup Saves Before Restore**, Dev Watch Logs, Upstream Update Repo + Branch + Channel (`branch`/`release`), GitHub Token (masked locally in `.vicedeck.local.json`), Shared Folder Mode, PortWatch Tracker URL, **Export/Import Edition Bundle**, and **Factory Reset**.
5. **Environment & CLI**: Direct `VD_*` / `VICTORY_*` environment override editor (key/value pairs + one-click delete chips), **Apply Preset Defaults**, **Preview Launch Command**, and masked Local Network Endpoint IP display for streamers.
