# ViceDeck Complete Operator Guide

Welcome to **ViceDeck**, a zero-install, Edge-free, GPL-3.0-or-later desktop manager and runtime bridge for **Miami Simulator** across **AMD**, **NVIDIA**, and **Intel** GPUs.

---

## 1. Zero-Warning ZIP Quick Start

### Fresh install (pick one ZIP)
- **Release ZIP (recommended, ~1 MB):** download `ViceDeck-<version>.zip` from the GitHub **Releases** page (or **`⬇ Download This Launcher`** on the Pages preview, which serves the same build as `ViceDeck-Standalone.zip`). It contains a single `ViceDeck/` folder with only the launcher, `app/`, `ui/`, docs and a `release-manifest.json` listing the SHA-256 of every file; check the archive itself against the `.sha256` file published next to it.
- **Repo ZIP:** **Code → Download ZIP** on GitHub gives a `ViceDeck-main/` folder with the full source (also `desktop/`, `tools/`, `tests/`, screenshots). It runs the same way.

Either way: extract anywhere, open the extracted folder, and double-click `Launch-ViceDeck.bat` (Windows) or run `bash app/launch.sh` (Linux/macOS). No user state ships in either ZIP — `config.json`, `./workspace/`, `logs/` and secrets are created locally on first run.

1. Download a ZIP as above and extract it anywhere (no installer, no admin prompt, no bundled `.exe`/`.dll`/`.ps1` files).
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
   - Uses each runtime's native launch template (`VIctory`, `Leonida`, `xcl`, `Xbox2Windows`, etc.) and builds vendor-tuned environment variables (`VICTORY_ADAPTER_PREF`, `VICTORY_SHADER_BACKEND`, `VICTORY_ASYNC_COMPUTE`, `VICTORY_PRESENT_MODE`, `VICTORY_DLSS_FSR_MODE`, `VICTORY_RESOLUTION_SCALE`, `VICTORY_FPS_CAP`, `VICTORY_TEXTURE_STREAMING_MB`, `VICTORY_RAYTRACING_MODE`, `VICTORY_FAST_CORES`, `VICTORY_SMOOTH_MOTION`, `VICTORY_AUTO_ENTER_GAME`, `VICTORY_LOW_LATENCY`, plus `DXVK_STATE_CACHE_PATH` / `__GL_SHADER_DISK_CACHE_PATH` / `XCL_CACHE_DIR` pointing into `./workspace/cache/`).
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

Most warehouse packages are **config templates**: they write `.ini`/`.json` files into `./workspace/mods/overlay/<mod-id>/` (staged into the game's overlay folder at launch) and set `VD_*` environment hints. They only take effect if your runtime reads them — ViceDeck does not patch the game, and nothing here bypasses online checks. Tool bridges can optionally clone their linked GitHub repository into `./workspace/tools/<mod-id>/`.

---

## 5. PortWatch Live Discovery, MegaFork & Easy Forking

- **Discovery Tab (`PortWatch Tracker + GitHub Search`) & Project Mandy Spotlight**:
  - Features **Project Mandy (`ProjectLeonida/mandy`)** (`FEATURED · LEONIDA CONTINUED`, GPL-3.0 static recompilation & Vulkan SPIR-V runtime for **Miami Simulator**) prominently at the top of **Repositories**, with 1-click **Save Locally**, **Activate Runtime (`project_mandy`)**, and commit inspection.
  - Fetches live efforts, tools, and candidate forks from **PortWatch** (`https://portwatch-vi.xyz/data/tracker.json` by default) and queries public GitHub repositories in real time; drag-and-drop URLs, paste lists, or drop `.txt`/`.json` files into **Watchlist Dropzone** to track custom forks immediately.
- **MegaFork Integration Studio**:
  - Pick an upstream main (`ProjectLeonida/mandy`, `Marvisak/VIctory`, `ItsNotRexed/Leonida`, `xcl-dev/xcl`, `ToLIManl/VIctory-Hydra`), cherry-pick or blend donor forks across AMD/NVIDIA/Xbox layers, run build scripts, and manage conflicts.
- **Local Repo Vault (`./workspace/repos/`) & Full Git Push Workflow**:
  - Click **Save Local** on any tracked repository (or clone/initialize new repositories in **Developer Dashboard -> Git, Fork & Push**) to manage multiple local repos cleanly: create branches, add/update remotes, pull upstream, commit changes cleanly with automatic local git identity fallback, export working-tree ZIP archives, or push with ephemeral PAT authentication headers (never written to `.git/config`).
- **Easy Forking & Emboldened Atomic Auto-Update (`Fork -> Track -> Build -> Launch -> Push`)**:
  - When a new release or commit is sensed, ViceDeck surfaces a prominent **Auto-Update Banner** + pulsing topbar **`↻ Update Ready`** pill (with optional **Auto-Check** & **Auto-Apply Safe Updates** toggles). **ZIP/release installs** stage the new files, `py_compile`-check them, snapshot the files they replace into `.update_backup/` for **One-Click Rollback**, and roll back automatically if the new version fails to boot. **Git installs** (a `git clone` with a `.git` folder) update with a fast-forward-only pull and refuse to merge if your checkout has diverged. Both preserve `config.json`, `workspace/`, `.vicedeck.local.json`, chat and approvals.

---

## 6. Off-Discord P2P Chat Mesh, Releases & Agentic Tooling

- **Isolated Direct P2P Mesh (`18430`)**:
  - Control APIs and settings stay strictly bound to `127.0.0.1` (localhost-only), while LAN/VPN peer discovery & chat messages listen on an isolated P2P HTTP port (**`18430`** by default, serving only `/api/chat/ping` and `/api/chat/p2p-receive` with a strict `64 KB` payload cap) plus the toggleable UDP beacon (`18429`).
  - Configure **P2P Port (`18430`)** and an optional **Mesh Passphrase** in **Settings -> Multiplayer & P2P**; with a passphrase set, chat messages are signed (HMAC) and only peers with the same passphrase are accepted. The passphrase itself is never sent over the network.
  - Share patch notes, join custom `#channels`, connect remote friend URLs, and **Push Active Fork** directly to connected peers.
- **Prebuilt Runtime Releases (`⬇ Download Release`)**:
  - In **Developer Dashboard -> Runtimes**, click **`⬇ Download Release`** next to any tracked runtime repository to fetch prebuilt Windows/archive binaries directly from GitHub Releases into `./workspace/runtimes/<id>/release-bin/` without requiring a full local C++/Rust toolchain.
- **My Agents, Friend Agents & Agentic Tooling (`19` Tools)**:
  - Manage personal and friend agents inside **Developer Dashboard -> AI Workbench** (`openai_compat`, `vicedeck_peer`, or built-in offline `heuristic`). Ping endpoints, share secret-free Agent Cards into P2P chat (`Share Peer`), import friends' cards, and dispatch prompts directly—all agent API keys stay isolated inside `.vicedeck.local.json`.
  - Run deterministic approval-gated tool plans across `19` tools spanning repo search, cloning (`save_repo_locally`), custom agent dispatch (`run_custom_agent`), prebuilt release downloads, building, preflight checks, warehouse installs, preset switching, game launching, and live diagnostic triage.
  - Write/destructive actions can optionally wait for multi-user confirmation in **Approvals & Living Folders** (Shared Folder Mode safely mirrors approved saves, mods, and runtime packages into your chosen shared folder).

### Security model
- **Control API (`127.0.0.1:18420`)** is loopback-only and every `/api` call needs the per-session token the launcher sets as a cookie when it opens the UI (local tools can read it from `.vicedeck.session`). Other websites open in your browser cannot drive ViceDeck.
- **P2P listener (`18430`)** accepts chat only (ping + message receive, `64 KB` cap) — it cannot change settings, launch anything, or install updates. Set a Mesh Passphrase to require HMAC-signed messages.
- Secrets (GitHub token, agent API keys, mesh passphrase) stay in gitignored `.vicedeck.local.json` / `config.json` and are never included in release ZIPs or diagnostic bundles.

---

## 7. Replete Settings Reference (6 Sub-Tabs)

Go to **Settings** for full control across six focused sub-tabs:
1. **Graphics & Launch**: Preset selector, Shader Backend, DLSS/FSR Upscaler, Raytracing Mode, FPS Cap, Texture Streaming Pool, Resolution Scale, Fullscreen/Windowed mode, Windows Process Priority, **Low-Overhead Game Mode**, **Pin Hybrid P-Cores**, **Session High-Performance Power Plan**, Custom CLI Flags, and **Preview Launch Command**.
2. **Multiplayer & P2P**: P2P Nickname, Co-Op Role (`auto`/`host`/`client`), Dedicated P2P Port (`18430`), Optional Mesh Passphrase, Bind Port (`18435`), Peer Relay URL, Lobby Tickrate, NAT UPnP toggle, and UDP LAN Discovery toggle (`18429`).
3. **Workspace & Preflight**: Game Executable, Runtime Binary / MegaFork selector, Mods Overlay, Workspace, Saves, Shader Cache (all with OS **Browse...** dialogs), **Shader Cache Hygiene & Driver-Change Guard** (**Pre-Warm** / **Archive & Purge**), **Export Diagnostic ZIP**, plus expanded **12-Point Launch Preflight Checklist** (`TdrDelay`, disk space, VRAM headroom, Game Mode/HAGS, VC++ Runtime, with copyable `Fix` hints).
4. **App, Updates & Edition**: Custom Edition Name, Window Mode (`Auto` / `System Browser` / `Tray`), Auto-Open Browser, **Auto-Check Updates**, **Auto-Apply Safe Updates**, **Auto-Backup Saves Before Restore**, Dev Watch Logs, Upstream Update Repo + Branch + Channel (`branch`/`release`), GitHub Token (masked locally in `.vicedeck.local.json`), Shared Folder Mode, PortWatch Tracker URL, **Export/Import Edition Bundle**, and **Factory Reset**.
5. **Environment & CLI**: Direct `VD_*` / `VICTORY_*` environment override editor (key/value pairs + one-click delete chips), **Apply Preset Defaults**, **Preview Launch Command**, and masked Local Network Endpoint IP display for streamers.
6. **Customize & Theme**: Live theme swatches (`Vice Neon`, `Mandy Cyber`, `Emerald Matrix`, `Sunset Gold`, `Crimson Stealth`), custom primary/secondary hex colors, compact/comfortable UI density, font scaling (`85%–120%`), personal hero branding, sidebar tab visibility toggles, and pinned Home quick-shortcut buttons.
