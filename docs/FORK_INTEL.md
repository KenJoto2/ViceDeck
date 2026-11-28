# VIctory fork intel (README sweep, 28 Nov 2026)

What the strongest VIctory-family forks, mods and multiplayer projects say about themselves, read from their READMEs on 2026-11-28. README text is the authors' own claims, measured on their own PCs. Treat it as a lead, not proof.

## Lineage warning: removed code is everywhere

GitHub removed **avatarmanz/VIctory-7900XTX** and **Belobug/VIctory-Belobug-AMD** for Terms of Service violations on 27 Nov. Their code still lives on in many forks:

- **cool_fox** says it continues codec-d/cool_fox, "which is avatarmanz/VIctory-7900XTX with work for NVIDIA". That puts the same risk on everything built on cool_fox, **including VIctory-Hydra** (it credits AvatarManz and Belobug directly).
- These also credit or port code from one or both: victory-sley-fork, VIctory_sm86, eikkapine/victory-amd, SlaktarnVI, VInAMD.
- **VIctory-LITE** says it is built on **crossducking/RAZDA4A-XEN** (leaked files). VIctory-LITE stays record-only. RAZDA4A-XEN itself is now on the watched list by the maintainer's choice (28 Nov 2026), after a tester reported a steady 30 fps at 1080p on a lower-end rig; ViceDeck never copies its code.

Forks with a clean lineage, going by their READMEs: Marvisak/VIctory → trustno1 VIctory-NVIDIA → fxceless/victory-fork → soldsawn 8 GB, Kemerd RT, pepezin. myokex/victory-amd follows upstream main and only *used* XCL as a reference. DexNom RayTime forks Marvisak directly. KLBF Lab builds on fxceless and Op-lite's victory-scarlett, and credits avatarmanz only as a tester.

**Rule used:** a fork built on leaked files is excluded. A fork that carries code from a repo GitHub removed stays listed with a `risk_note`, but is never a MegaFork donor.

## Forks worth tracking (and what each teaches)

| Fork | GPU | Download | Best ideas |
|---|---|---|---|
| trustno1-coder/VIctory-NVIDIA | NVIDIA | victory.exe, several builds a day | Frame-gen matrix by card (RTX 40/50: DLSS FG, 50 up to 6x; RTX 20/30 and others: FSR 3 FG 2x). Asks once before downloading NVIDIA's DLSS (~70 MB) from NVIDIA's own GitHub. `VICTORY_HOME` moves settings, saves, caches and logs off C:. The first start of a new exe restarts once and runs at ~14 fps (shader warm-up). F1 menu, F3 stats. |
| Kemerd/VIctory-NVIDIA-RT | NVIDIA | victory.exe + victory-win10.exe + PLAY.cmd | 32:9 / 21:9 widths 2560-7680 (`VICTORY_DISPLAY_WIDE`, `VICTORY_ASPECT`), HDR10, Reflex on+boost, ultrawide UI kept 16:9. A "fast / plain / fast+RT" speed choice. Launcher choices override the F1 menu. Explains TDR crashes (`DXGI_ERROR_*`) and the TdrDelay fix. |
| fxceless/victory-fork | NVIDIA | source | Rebased onto VIctory-NVIDIA on 27 Nov. RT on by default (`VICTORY_BVH_BUILDER=1`). Fixed slow first minutes with `VICTORY_SAMPLER_ORDER`. Water light on 32-lane cards (`VICTORY_WATER_TILE_SLOTS`). Memory gate (`VICTORY_MEMORY_NEAR`, `VICTORY_MEMORY_TARGETS_MB`). Writes nothing to the game folder. |
| soldsawn/victory-nvidia-8gb | NVIDIA 8 GB | source | `VICTORY_TEXTURE_DROP_MIPS=2` stops 8 GB VRAM exhaustion. `VICTORY_RESOLUTION=1920x1080`, `VICTORY_COPY_PLAIN=1`, thin LTO: 8-10 fps on an RTX 4060 laptop. F10 overlay (from Neptune_VI). |
| readmet3xt-lab/foxhound | NVIDIA | foxhound-windows-x64.zip (launcher + victory.exe) | Launcher options as a model: resolution class, DLSS mode, FG, **VRAM limit (auto or 6-24 GB)**, texture loading (all detail vs on demand), fps cap 30/40/60, release vs diag build (F2 saves a frame). |
| TaynanGT/Vice-Tay | NVIDIA high-end | source | **Per-machine presets** (`-Machine 4090/4070/4070tisuper/3060/laptop/7900xtx`). Publishes measured medians (rendered, generated and presented fps, 1% low) per test route. Paused until 30 Nov. |
| DexNom/VIctory (RayTime) | AMD | source + Setup.cmd | Clean CLI flags: `--rt/--no-rt/--rt-static-bvh`, `--fsr-quality/balanced/performance`, `--sparse-textures`, `--local-gpu-memory`, `--no-upload-ahead`. Ships `victory-warm.exe` to pre-warm shaders. Updates keep the saved game path and save folder. FSR 4.1.2 provider via `VICTORY_FIDELITYFX_DIR`. |
| PastiiJay/klbf-lab | AMD | KLBF-Lab-win64.zip | Auto-update that keeps saves. Save manager that backs up before every launch. Built-in 5-minute benchmark with shareable certified results. Shaders prepared once with a real progress bar. Privacy: hides paths and PC names. |
| myokex/victory-amd | AMD | source | Upstream-tracking AMD fixes (missing walls). Its README is a measured log: `VICTORY_LEVELS_ON_DEMAND=1` saves ~3.1 GB, `VICTORY_RELAY=2` / `VICTORY_LATE_WAIT=3` cut frame time. Rich CLI (`--warm --jobs`, `--imports/--exports/--missing`, `--validate --pipelines`). |
| DoubleGhosty/cool_fox | cross | source | ⚠ lineage. Launcher defaults worth copying: `VICTORY_PIPELINE_WAIT_MS=0` + `VICTORY_LIBRARY_STORE_LATER=1` (removes 500 ms stalls), `VICTORY_FRAME_INTERVAL_MS=16.667/8.333` for 60/120 fps, `VICTORY_PORT_GUARD=1`, `VICTORY_PORT_JOURNAL=1`, `VICTORY_LEVELS_ON_DEMAND=1` (up to 3 GB VRAM). Ships per-VRAM launchers (for example Play-VIctory-4GB.cmd). |
| ToLIManl/VIctory-Hydra | cross | source | ⚠ lineage. DLSS 4 preset K + FSR 3 FG, GPU compute detiler (`VICTORY_GPU_DETILE=1`), byte-verified RAGE 9 switches (`VICTORY_LOW_SHADOWS`, low volumetrics), integrates ScriptHook VI. ~18-20 base fps at 1080p. |
| skornuta/victory-memory-stack | any | patch series | **Opt-in patch series for any fork** (`git am --3way`), every change behind an off-by-default `VICTORY_*` switch. VRAM 12.6 → 8.55 GB with the same picture. No license file yet. |

## Mods (single-player, offline)

| Project | What it is | License | Notes |
|---|---|---|---|
| modpapi/scripthook-vi | Script hook + C ABI + typed NativeDB + D3D12 overlay + `shvi test` offline simulator | none yet | **Fail-closed online guard**: plugins only run in story mode and switch off for the session if online or anti-cheat appears. Runs today under a VIctory-based layer. |
| larpingvibecoder/gta-vi-scripthook | Classic DLL script hook + loader + C/C++/Rust plugin SDK | Apache-2.0 | Single-player / offline only. |
| liam-mcelhaney122/gta6-modding-sdk | C ABI, C/C++/Python/Luau bindings, ImGui overlay, mock runtime | none yet | 6,829 native handlers. Tested read-only in game under DexNom. |
| tsuremen2/MandyMenu | In-game mod menu built into a VIctory fork (`--features menu`, `VICTORY_SPAWN=1`) | GPL-3.0 | God mode, wanted level, ped swap, spawns. |

All of these target the Xbox 1.0.2.1 executable: offsets change per build, and none touch online play. That suits a ViceDeck "Mods" tab that only enables story-mode plugins.

## Multiplayer (all pre-alpha, no in-game client yet)

| Project | Stack | License | State |
|---|---|---|---|
| SixM-labs/SixM | Rust, sandboxed Lua 5.4, QUIC, state bags | GPL-3.0 | Server/scripting/network work; no game client. |
| CodingRule/SixM | Dedicated server + Lua resources + headless client | MIT | v0.2.0, FiveM-style `server.cfg`, `/info.json`, `/players.json`. |
| sawgrass-mp/sawgrass | Rust roleplay server for 4,096 players | AGPL-3.0 | Client module tested on a fake game; plans to run through VIctory or XCL. |
| Tronkster/ProjectVI | Launcher, server browser, mod registry, C# resources | MIT | Friends by code, checksum-verified server content. |
| G6Core/g6core | PC port first, then servers and mod APIs | GPL-3.0 | Mostly runtime perf work today. |

Takedown risk: multiplayer on a console build that never shipped on PC is exactly what publishers act on (FiveM-style projects have historically drawn legal action). List these as **watch only**, never bundle or auto-install them.

## Launchers (overlap with the launcher study)

- **SonnyTaylor/VickiHub** (GPL-3.0, Tauri 2): lists every build on the PC, **keeps the last 4 exes for rollback** before each rebuild, auto-update every 15 minutes (opt-in), shared saves, mirrors, mod recipes. Forked from Mandyhub by Zettrox (that account is gone).
- **Z-rox/mandyhub** (no license): reads the PortWatch list with fps, GPU and verified flags. Uninstall removes build and shader cache but keeps saves. Installs missing tools.
- **DesignWithTommy/i95** (GPL-3.0): pins each runtime to a commit, reads a remote `catalog.txt` to stay current without updating itself, rebuilds only when the source changed, **keeps the shader cache across rebuilds**, warms shaders with real progress, checks the PC first (D3D12, SM 6.6, mesh shaders, RAM, disk), and offers 8gb / series_s presets.
- **isaac-btw/AmericasLauncher** (GPL-2.0): installs dependencies via winget, streams build logs into the UI, shows the installed commit vs upstream.

## Excluded on purpose (this sweep)

vix0e0e/VIctory-LITE (built on RAZDA4A-XEN), cGalli38771 "trainer/mod menu" (keyword-stuffed lure), psviethoa/gta6-text-en (dumped game text), ProjectLeonidaL/leonida and emanuele-giuseppe/main-leonida (Leonida DMCA lineage), aashiqkhan9568/project-leonida-gta-vi-port (lure pattern), FiveM-Che-ats (cheats), PS5 jailbreak tools (out of scope).
