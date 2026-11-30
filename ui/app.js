let STATE = null;
// One default window size for server, UI and wizard (config.example.json "window_size", server DEFAULT_WINDOW_SIZE).
const DEFAULT_WINDOW_SIZE = "1280x720";
let CHAT = null;
let APPROVALS = [];
let AGENT_PLAN = [];
let AGENT_PLAN_ID = "";
let SELECTED_REPOS = new Set();
let ACTIVE_ROOM = "general-lobby";
let CHAT_UNREAD = 0;
let EDITING_MOD_ID = null;
let FEED_ITEMS = [];
let FEED_SOCIALS = [];
let FEED_IDX = 0;
let FEED_PAUSED = false;
let FEED_TIMER = null;
let LIVE_FRAME_TIMER = null;
let LIVE_FRAME_ACTIVE = false;
let LOG_RENDER_TIMER = null;
let REPO_VENDOR_FILTER = "all";
let PAGES_MODE = false;
let PAGES_TIMER = null;
let DISCOVER_RESULTS = [];
let DISCOVER_SORT = "score";
let UPDATES_STATE = null;
let MEGAFORK_LAST = null;
let LAST_FORK_BROWSER_URL = "https://github.com/Marvisak/VIctory/fork";
let WAREHOUSE_CAT = "all";
let WAREHOUSE_DATA = null;
let PREFLIGHT_DATA = null;
let WIZ_STEP = 1;
let TWITTER_STATE = null;
let TW_SENT_FILTER = "all";
let RESOLVED_DL_TARGET = null;
let AGENT_FILTER = "all";
let AGENT_PING_STATUS = {};
let AUTO_UPDATE_BANNER_DISMISSED = false;
let LAST_SEEN_UPDATE_SHA = "";
let CUST_SHORTCUTS_DRAFT = null;

const THEME_PRESETS = {
  vice_neon: { primary: "#e85d99", secondary: "#7b5cf6", label: "Vice Neon" },
  mandy_cyber: { primary: "#06b6d4", secondary: "#ec4899", label: "Mandy Cyber" },
  emerald_matrix: { primary: "#10b981", secondary: "#0ea5e9", label: "Emerald Matrix" },
  sunset_gold: { primary: "#f59e0b", secondary: "#ef4444", label: "Sunset Gold" },
  crimson_stealth: { primary: "#ef4444", secondary: "#64748b", label: "Crimson Stealth" },
};

const $ = (id) => document.getElementById(id);

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeUrl(u) {
  const raw = String(u ?? "").trim();
  if (!raw) return "";
  if (/^https?:\/\//i.test(raw)) return raw;
  if (/^\/(?!\/)/.test(raw)) return raw;
  if (/^(?:\.\/)?assets\/[A-Za-z0-9_.\-\/]+$/.test(raw) && !raw.includes("..")) return raw;
  return "";
}

// The launcher opens the Edge/Chrome app window with ?host=app. Those hosts have a native title bar,
// so the frameless min/max/close buttons (pywebview only) are hidden.
(function markWindowHost() {
  try {
    const host = new URLSearchParams(location.search).get("host");
    if (host) document.documentElement.classList.add("host-native-frame", `host-${host.replace(/[^a-z]/gi, "")}`);
  } catch (_) {}
})();

function ipc(msg) {
  try {
    if (window.pywebview && window.pywebview.api) {
      const m = window.pywebview.api;
      if (msg === "win:minimize" && m.minimize) { m.minimize(); return true; }
      if (msg === "win:maximize" && m.maximize) { m.maximize(); return true; }
      if (msg === "win:close" && m.close) { m.close(); return true; }
      if (msg === "win:drag" && m.drag) { m.drag(); return true; }
    }
    if (window.ipc && typeof window.ipc.postMessage === "function") {
      window.ipc.postMessage(msg);
      return true;
    }
  } catch (_) {}
  return false;
}

function showToast(msg) {
  const box = $("toastBox");
  box.textContent = msg;
  box.classList.remove("hidden");
  clearTimeout(box._t);
  box._t = setTimeout(() => box.classList.add("hidden"), 3500);
}

// Built-in GitHub Pages / Static Preview Backend Simulator
const PAGES_STORE_KEY = "vicedeck_pages_preview_v9";
let PAGES_DB = null;
let LAUNCHER_UPD_INFO = null;

function computePagesModConflicts(mods, masterEnabled = true) {
  if (!masterEnabled) return [];
  const providers = {};
  (mods || []).forEach((m) => {
    if (!m || !m.enabled) return;
    const files = Object.keys(m.overlay_files || {});
    files.forEach((rel) => {
      (providers[rel] = providers[rel] || []).push({ id: m.id, name: m.name || m.id });
    });
  });
  const out = [];
  Object.keys(providers).sort().forEach((rel) => {
    const chain = providers[rel];
    if (chain.length < 2) return;
    const winner = chain[chain.length - 1];
    out.push({
      rel_path: rel,
      winner_mod: winner.id,
      winner_name: winner.name,
      loser_mods: chain.slice(0, -1).map((x) => x.id),
    });
  });
  return out;
}

function defaultStaticConfig() {
  return {
    edition_name: "ViceDeck",
    setup_completed: true,
    launcher_upstream: "",
    launcher_branch: "main",
    workspace_dir: "./workspace",
    tracker_url: "https://portwatch-vi.xyz/data/tracker.json",
    game: { title: "Miami Simulator", exe: "./workspace/miami-simulator/MiamiSimulator.exe", mods_dir: "./workspace/mods", saves_dir: "./workspace/saves" },
    active_game: "miami_sim",
    games: [{ id: "miami_sim", name: "Miami Simulator" }, { id: "miami_sim_perf", name: "Miami Simulator (Low-VRAM)" }],
    active_runtime: "nvidia_combined_diag",
    active_preset: "nvidia_8gb_speed",
    master_mods_enabled: true,
    console: "profile-s",
    window_size: "1280x720",
    display_mode: "windowed",
    play_mode: "single_player",
    fps_cap: 0,
    shader_backend: "d3d12_native",
    dlss_fsr_mode: "balanced",
    raytracing_mode: "hybrid",
    texture_streaming_mb: 2048,
    async_compute: true,
    low_latency_mode: true,
    process_priority: "high",
    launch_args: "",
    close_launcher_on_play: false,
    multiplayer: { enabled: true, nickname: "PreviewPilot", role: "auto", bind_port: 18435, p2p_port: 18430, mesh_secret: "", relay_url: "", nat_upnp: true, udp_discovery: true, tickrate: 60 },
    app_prefs: {
      window_mode: "auto",
      auto_open_browser: true,
      dev_watch_logs: false,
      auto_check_updates: true,
      auto_apply_updates: false,
      shared_folder_mode: false,
      shared_folder_path: "",
      low_overhead_game_mode: true,
      pin_p_cores: true,
      high_perf_power_plan: false,
      auto_backup_before_restore: true,
      update_channel: "branch",
    },
    twitter_feed: { handles: ["@ProjectLeonida", "@PortWatchVI", "@MarvisakDev", "@ViceDeckHub"], topics: ["#ProjectMandy", "#PortWatch", "#MiamiSimulator", "#VIctory", "#Leonida", "#RDNA3", "#VRAM8GB"], rss_urls: [] },
    custom_env: {},
    runtimes: [
      { id: "project_mandy", name: "Project Mandy (Leonida Continued · Vulkan SPIR-V)", vendor: "cross", upstream: "ProjectLeonida/mandy", branch: "main", license: "GPL-3.0", combinable: true, featured: true, notes: "Official Leonida continuation: native x86-64 static recompilation and RDNA2-to-SPIR-V Vulkan translation for Miami Simulator." },
      { id: "nvidia_combined_diag", name: "NVIDIA 8GB Stack (Androtim/MiniVI Diag)", vendor: "nvidia", upstream: "Androtim/MiniVI", branch: "main", license: "GPL-3.0-or-later", notes: "8 GB VRAM reclamation & async pipeline stack." },
      { id: "leonida_main", retired: true, prebuilt: false, name: "Leonida (#1 PortWatch 32k+ Mainline)", vendor: "cross", upstream: "ItsNotRexed/Leonida", branch: "main", license: "GPL-3.0-or-later", notes: "#1 starred cross-vendor PortWatch mainline runtime." },
      { id: "victory_core", name: "VIctory Upstream Core (Marvisak Main)", vendor: "cross", upstream: "Marvisak/VIctory", branch: "main", license: "GPL-3.0-or-later", notes: "Upstream core mainline repository (13.7k+ stars)." },
      { id: "amd_rdna_diag", retired: true, prebuilt: false, name: "AMD RDNA3 / Wave64 (Belobug Diag)", vendor: "amd", upstream: "Belobug/VIctory-Belobug-AMD", branch: "main", license: "GPL-3.0-or-later", notes: "RDNA2/RDNA3 Wave64 compute & descriptor sync." },
      { id: "hydra_megafork", name: "VIctory-Hydra (Unified MegaFork)", vendor: "cross", upstream: "ToLIManl/VIctory-Hydra", branch: "main", license: "GPL-3.0-or-later", notes: "Multi-fork unified D3D12 MegaFork runtime." },
      { id: "xbox2windows_main", name: "Xbox2Windows (NVIDIA/AMD/Intel Mainline)", vendor: "cross", upstream: "R0Y00/Xbox2Windows", branch: "main", license: "GPL-3.0-or-later", notes: "Multi-vendor runtime supporting Intel, AMD, and NVIDIA." },
      { id: "cross_release", name: "Kelvaroq / Upstream Core (Release)", vendor: "cross", upstream: "stellarr-studio/kelvaroq", branch: "main", license: "GPL-3.0-or-later", notes: "Cross-vendor LTO runtime & shader warmup." },
      { id: "isolated_gpl2", name: "Isolated Standalone [GPL-2.0-only]", vendor: "standalone", upstream: "xcl-dev/xcl", branch: "main", license: "GPL-2.0-only", standalone_only: true, notes: "Firewall-isolated GPL-2.0 runtime." },
    ],
    presets: {
      nvidia_8gb_speed: { label: "NVIDIA 8GB Speed (540p -> 1080p)", env: { VD_RENDER_SCALE: "0.5", VD_LEVELS_MAX_DIM: "1024", VD_CARD_BUFFERS_MB: "1024" } },
      nvidia_12gb_quality: { label: "NVIDIA 12GB+ Quality (1080p High Mips)", env: { VD_RENDER_SCALE: "0.75", VD_LEVELS_MAX_DIM: "2048", VD_CARD_BUFFERS_MB: "1536" } },
      amd_rdna3_speed: { label: "AMD RDNA3 Speed (Wave64 + 720p)", env: { VD_RENDER_SCALE: "0.6666667", VD_AMD_WAVE64: "1", VD_LEVELS_MAX_DIM: "2048" } },
      amd_8gb_rdna2_balanced: { label: "AMD 8GB RDNA2 Balanced (540p -> 1080p)", env: { VD_RENDER_SCALE: "0.5", VD_AMD_WAVE64: "1", VD_LEVELS_MAX_DIM: "1024" } },
    },
    mods: [
      { id: "nvidia_vram_guard", name: "NVIDIA 8GB VRAM Guard", version: "v2.0", author: "ViceDeck Community", enabled: true, icon: "assets/mod-nvidia.png", description: "VRAM reclamation & 1024px mip guard.", env_overrides: { VD_LEVELS_MAX_DIM: "1024" }, config_fields: [] },
      { id: "visuals_ambient_fix", name: "Visuals & Ambient Stabilizer", version: "v1.8", author: "ViceDeck Community", enabled: true, icon: "assets/mod-visuals.png", description: "Clean temporal scaling & light balance.", env_overrides: { VD_NAN_SCRUB: "1" }, config_fields: [] },
      { id: "kbm_mouse_camera", builtin: "auto_controls", name: "Auto Controls: Keyboard, Mouse + Controller", version: "v2.0", author: "ViceDeck Input", enabled: true, icon: "assets/mod-controls.png", description: "Play with keyboard, mouse or a controller and switch any time: the game follows whichever you touch.", env_overrides: {}, config_fields: [] },
      { id: "async_pipeline_boost", name: "Async Pipeline & Frame Pacing", version: "v2.2", author: "ViceDeck Performance", enabled: true, icon: "assets/mod-fps.png", description: "Skips redundant readbacks & smooths frame pacing.", env_overrides: { VD_ASYNC_TEXBACK: "1" }, config_fields: [] },
      { id: "amd_rdna_wave64", name: "AMD RDNA Wave64 & Upscaler", version: "v1.5", author: "ViceDeck AMD Team", enabled: false, icon: "assets/mod-fps.png", description: "Wave64 compute dispatch tuning for Radeon GPUs.", env_overrides: { VD_AMD_WAVE64: "1" }, config_fields: [] },
    ],
    tracked_repos: [
      { repo: "ProjectLeonida/mandy", tag: "Project Mandy · Leonida Continued (Static Recomp + Vulkan SPIR-V)", category: "main", vendor: "cross", license: "GPL-3.0", combinable: true, featured: true, pinned: true, badge: "FEATURED · MANDY" },
      { repo: "Marvisak/VIctory", tag: "Upstream Core Mainline", category: "main", vendor: "cross", license: "GPL-3.0-or-later", combinable: true },
      { repo: "stellarr-studio/kelvaroq", tag: "Mainline Playable Runtime", category: "main", vendor: "nvidia", license: "GPL-3.0-or-later", combinable: true },
      { repo: "PastiiJay/klbf-lab", tag: "KLBF Lab · AMD (RX 9070 XT tested)", category: "main", vendor: "amd", license: "GPL-3.0-or-later", combinable: true },
      { repo: "DexNom/VIctory", tag: "AMD RDNA / FidelityFX Main", category: "main", vendor: "amd", license: "GPL-3.0-or-later", combinable: true },
      { repo: "fxceless/victory-fork", tag: "DXIL & WC-Skip Mainline", category: "main", vendor: "cross", license: "GPL-3.0-or-later", combinable: true },
      { repo: "rorodev6/victory-nvidia-megafork", tag: "NVIDIA 8GB MegaFork", category: "megafork", vendor: "nvidia", license: "GPL-3.0-or-later", combinable: true },
      { repo: "Fayberr/Victory-United", tag: "Cross-Vendor United MegaFork", category: "megafork", vendor: "cross", license: "GPL-3.0-or-later", combinable: true },
      { repo: "NitricAcidDev/VIctory-Omega-Fork", tag: "Omega Combined MegaFork", category: "megafork", vendor: "cross", license: "GPL-3.0-or-later", combinable: true },
      { repo: "Bebrik229/VIctory-NVIDIA-Hybrid", tag: "Hybrid NVIDIA MegaFork", category: "megafork", vendor: "nvidia", license: "GPL-3.0-or-later", combinable: true },
      { repo: "Androtim/MiniVI", tag: "8GB VRAM Guard Fork", category: "fork", vendor: "nvidia", license: "GPL-3.0-or-later", combinable: true },
      { repo: "trustno1-coder/VIctory-NVIDIA", tag: "NVIDIA Frame Pacing Fork", category: "fork", vendor: "nvidia", license: "GPL-3.0-or-later", combinable: true },
      { repo: "uiliannn/VItoriaBr", tag: "Descriptor Sync Fork", category: "fork", vendor: "nvidia", license: "GPL-3.0-or-later", combinable: true },
      { repo: "DoubleGhosty/cool_fox", tag: "Formats & Porting Fork", category: "fork", vendor: "cross", license: "GPL-3.0-or-later", combinable: true },
      { repo: "CuteBooty/victory-8gb", tag: "8GB Memory Trim Fork", category: "fork", vendor: "nvidia", license: "GPL-3.0-or-later", combinable: true },
      { repo: "Yaekai/victory-scarlett-3070", tag: "RTX 3070 8GB Fork", category: "fork", vendor: "nvidia", license: "GPL-3.0-or-later", combinable: true },
      { repo: "JMAN730/project-flamingo", tag: "Project Flamingo Fork", category: "fork", vendor: "cross", license: "GPL-3.0-or-later", combinable: true },
      { repo: "xcl-dev/xcl", tag: "Standalone Only (GPL-2.0 Firewall)", category: "standalone", vendor: "standalone", license: "GPL-2.0-only", combinable: false },
    ],
    agents: [
      { id: "vicedeck_builtin_tuner", name: "ViceDeck GPU & Build Agent", owner_type: "mine", owner_handle: "local", role: "tuner", transport: "heuristic", endpoint: "", model: "vicedeck-local", system_prompt: "Analyze GPU headroom, shader caches, runtime builds, and Miami Simulator launch flags concisely.", allowed_tools: ["get_hardware", "run_preflight", "preview_launch", "apply_preset"], enabled: true, shareable: true, created_at: "2026-11-27" },
      { id: "sample_friend_agent", name: "Friend Peer Co-Op Agent (Template)", owner_type: "friend", owner_handle: "teammate", role: "reviewer", transport: "vicedeck_peer", endpoint: "", model: "peer-relay", system_prompt: "Inspect shared fork commits, mod conflicts, and multiplayer session readiness.", allowed_tools: ["run_preflight", "get_state"], enabled: false, shareable: true, created_at: "2026-11-27" },
    ],
    ui_customization: {
      theme_preset: "vice_neon",
      accent_primary: "#e85d99",
      accent_secondary: "#7b5cf6",
      density: "comfortable",
      font_scale: 100,
      hero_kicker: "MIAMI SIMULATOR · AMD + NVIDIA",
      hero_tagline: "",
      home_bg: "default",
      home_bg_motion: "drift",
      home_bg_dim: 30,
      hidden_tabs: [],
      custom_shortcuts: [
        { id: "sc_vault", label: "Repo Vault", action: "devsub:git", icon: "⎇" },
      ],
    },
    news: [
      { title: "ViceDeck GitHub Pages Interactive Preview", body: "Full client-side preview running cleanly in your browser. Extract ZIP & run Launch-ViceDeck.bat for live local hardware & Git orchestration.", tag: "PAGES" },
      { title: "AMD + NVIDIA Presets & Stack Aggregator", body: "Switch hardware profiles, inspect GPL-2.0 firewall boundaries, install Mod ZIPs, and test Agentic AI plans directly.", tag: "FEATURES" },
    ],
  };
}

async function initPagesDB() {
  if (PAGES_DB) return;
  let cfg = null;
  try {
    const saved = localStorage.getItem(PAGES_STORE_KEY);
    if (saved) PAGES_DB = JSON.parse(saved);
  } catch (_) {}
  if (!PAGES_DB) {
    try {
      const r = await fetch("./config.example.json");
      if (r.ok) cfg = await r.json();
    } catch (_) {}
    cfg = cfg || defaultStaticConfig();
    cfg.multiplayer = { p2p_port: 18430, mesh_secret: "", ...(cfg.multiplayer || {}) };
    PAGES_DB = {
      config: cfg,
      status: "READY",
      uptime_s: 0,
      ws_init: false,
      saves: [{ name: "checkpoint_preview_01", files: 4, size_kb: 128 }],
      runtime_status: {},
      logs: [
        "[pages-preview] GitHub Pages static preview mode active.",
        "[pages-preview] Run `Launch-ViceDeck.bat` locally for live game window launch & Git operations.",
      ],
      git: {
        launcher: { label: "ViceDeck Preview", branch: "main", dirty_count: 0, remotes: ["origin"], status_lines: [], commits: ["main | Interactive GitHub Pages Preview"] },
        runtime: { label: "Active Runtime Preview", branch: "main", dirty_count: 0, remotes: ["origin"], status_lines: [], commits: ["main | Curated PortWatch Runtime Snapshot"] },
      },
      milestones: [
        { id: "m1", title: "M1: Portable Living Workspace", status: "ready", description: "Interactive GitHub Pages + Desktop wrapper.", checks: ["Runs cleanly offline", "AMD + NVIDIA presets"] },
        { id: "m2", title: "M2: Off-Discord P2P Mesh", status: "ready", description: "LAN UDP + direct peer relay with optional shared secret.", checks: ["Configurable P2P port", "Fork push embeds"] },
      ],
      approvals: [
        { id: "demo01", runtime_id: "nvidia_combined_diag", source_repo: "PastiiJay/klbf-lab", sha: "a41c92e0", subject: "Align Wave64 & NVIDIA descriptor flush timing", author: "Teammate-A", firewall_ok: true, status: "pending", created_at: "Today" },
      ],
      chat: {
        ok: true, handle: "PreviewPilot", local_addr: "http://127.0.0.1:18430",
        rooms: [
          { id: "general-lobby", name: "general-lobby", topic: "Off-Discord community lobby & Miami Simulator setups" },
          { id: "nvidia-tuning", name: "nvidia-tuning", topic: "NVIDIA 8GB/12GB VRAM presets & shaders" },
          { id: "amd-rdna-tuning", name: "amd-rdna-tuning", topic: "AMD RDNA2/RDNA3 Wave64 tuning" },
          { id: "fork-approvals", name: "fork-approvals", topic: "Commit approval requests & GPL-3.0 diffs" },
          { id: "multiplayer-coop", name: "multiplayer-coop", topic: "LAN / VPN P2P sessions" },
        ],
        peers: [{ id: "lan1", name: "LAN-RDNA3-Node", url: "http://127.0.0.1:18431", online: true, latency_ms: 2 }],
        messages_by_room: {
          "general-lobby": [{ id: "w1", author: "ViceDeck P2P", text: "Interactive GitHub Pages Preview active — test P2P chat, Approvals, Mod ZIPs, and Agentic Plans right here!", ts: Math.floor(Date.now() / 1000) }],
          "fork-approvals": [{ id: "w2", author: "ViceDeck Approvals", text: "Demo commit #demo01 queued for GPL-3.0 review in Repositories.", ts: Math.floor(Date.now() / 1000) }],
        },
      },
      ai_config: { endpoint: "http://127.0.0.1:11434/v1", model: "llama3.1", has_key: false, has_github_token: false },
      updates: [
        { id: "upd01", repo: "stellarr-studio/kelvaroq", source: "PortWatch Effort", vendor: "nvidia", category: "main", sha: "9b4e1120", subject: "Descriptor submission batching + 52 commits in 7d", pushed_at: "Today", commits7d: 52, firewall_ok: true, status: "new" },
        { id: "upd02", repo: "PastiiJay/klbf-lab", source: "GitHub Commit", vendor: "amd", category: "main", sha: "4a18f9c2", subject: "Wave64 compute dispatch barrier tune", pushed_at: "Today", commits7d: 31, firewall_ok: true, status: "new" },
      ],
      pw_changes: [
        { date: "Today", kind: "new", text: "PortWatch Scout synced live community efforts & MegaFork candidates." },
      ],
      pw_candidates: [
        { repo: "Linox-IDK/LNX-victory", name: "LNX-victory", description: "NVIDIA 8GB VRAM guard & upscaler fork", stars: 1, pushed_at: "Today" },
      ],
      shader_cache: {
        cache_dir: "./workspace/cache",
        file_count: 142,
        total_mb: 38.4,
        stamped_driver: "566.14",
        current_driver: "566.14",
        driver_changed: false,
      },
      rate_limit: { limit: 60, remaining: 58, reset: 0 },
      update_backups: [
        { backup_id: "20261127_preview", created_at: Math.floor(Date.now() / 1000) - 3600, file_count: 12 },
      ],
      local_repos: [
        {
          slug: "mandy-preview",
          repo_key: "local:mandy-preview",
          name: "mandy-preview",
          path: "./workspace/repos/mandy-preview",
          branch: "main",
          dirty_count: 0,
          last_commit: "a1b2c3d Project Mandy preview snapshot (Today)",
          remotes: [{ name: "origin", url: "https://github.com/ProjectLeonida/mandy.git" }],
          origin_url: "https://github.com/ProjectLeonida/mandy.git",
          size_mb: 4.2,
        },
      ],
      agent_keys: {},
      launcher_update: {
        ok: true,
        update_available: false,
        branch: cfg.launcher_branch || "main",
        tag: "v2.4.0",
        remote_sha: "c9f1a82e1b",
        remote_subject: "Project Mandy spotlight, Agent Roster & Local Repo Vault",
        upstream: cfg.launcher_upstream || "",
        channel: cfg.app_prefs?.update_channel || "branch",
      },
      last_crash: null,
    };
  }
  const defCfg = defaultStaticConfig();
  PAGES_DB.config = PAGES_DB.config || defCfg;
  if (!Array.isArray(PAGES_DB.config.tracked_repos)) PAGES_DB.config.tracked_repos = defCfg.tracked_repos;
  if (!PAGES_DB.config.tracked_repos.some((r) => String(r.repo || "").toLowerCase() === "projectleonida/mandy")) {
    PAGES_DB.config.tracked_repos.unshift(defCfg.tracked_repos[0]);
  }
  if (!Array.isArray(PAGES_DB.config.runtimes)) PAGES_DB.config.runtimes = defCfg.runtimes;
  if (!PAGES_DB.config.runtimes.some((r) => r.id === "project_mandy")) {
    PAGES_DB.config.runtimes.unshift(defCfg.runtimes[0]);
  }
  if (!Array.isArray(PAGES_DB.config.agents) || !PAGES_DB.config.agents.length) PAGES_DB.config.agents = defCfg.agents;
  PAGES_DB.config.ui_customization = { ...defCfg.ui_customization, ...(PAGES_DB.config.ui_customization || {}) };
  PAGES_DB.config.app_prefs = { ...defCfg.app_prefs, ...(PAGES_DB.config.app_prefs || {}) };
  PAGES_DB.saves = PAGES_DB.saves || [{ name: "checkpoint_preview_01", files: 4, size_kb: 128 }];
  PAGES_DB.runtime_status = PAGES_DB.runtime_status || {};
  PAGES_DB.logs = PAGES_DB.logs || ["[pages-preview] GitHub Pages static preview mode active."];
  PAGES_DB.milestones = PAGES_DB.milestones || [{ id: "m1", title: "M1: Portable Living Workspace", status: "ready", description: "Interactive GitHub Pages + Desktop wrapper.", checks: ["Runs cleanly offline", "AMD + NVIDIA presets"] }];
  PAGES_DB.git = PAGES_DB.git || {
    launcher: { label: "ViceDeck Preview", branch: "main", dirty_count: 0, remotes: ["origin"], status_lines: [], commits: ["main | Interactive GitHub Pages Preview"] },
    runtime: { label: "Active Runtime Preview", branch: "main", dirty_count: 0, remotes: ["origin"], status_lines: [], commits: ["main | Curated PortWatch Runtime Snapshot"] },
  };
  PAGES_DB.local_repos = PAGES_DB.local_repos || [
    {
      slug: "mandy-preview",
      repo_key: "local:mandy-preview",
      name: "mandy-preview",
      path: "./workspace/repos/mandy-preview",
      branch: "main",
      dirty_count: 0,
      last_commit: "a1b2c3d Project Mandy preview snapshot (Today)",
      remotes: [{ name: "origin", url: "https://github.com/ProjectLeonida/mandy.git" }],
      origin_url: "https://github.com/ProjectLeonida/mandy.git",
      size_mb: 4.2,
    },
  ];
  PAGES_DB.agent_keys = PAGES_DB.agent_keys || {};
  PAGES_DB.launcher_update = PAGES_DB.launcher_update || {
    ok: true,
    update_available: false,
    branch: PAGES_DB.config.launcher_branch || "main",
    tag: "v2.4.0",
    remote_sha: "c9f1a82e1b",
    remote_subject: "Project Mandy spotlight, Agent Roster & Local Repo Vault",
    upstream: PAGES_DB.config.launcher_upstream || "",
    channel: PAGES_DB.config.app_prefs?.update_channel || "branch",
  };
  PAGES_DB.shader_cache = PAGES_DB.shader_cache || {
    cache_dir: "./workspace/cache",
    file_count: 142,
    total_mb: 38.4,
    stamped_driver: "566.14",
    current_driver: "566.14",
    driver_changed: false,
  };
  PAGES_DB.rate_limit = PAGES_DB.rate_limit || { limit: 60, remaining: 58, reset: 0 };
  PAGES_DB.update_backups = PAGES_DB.update_backups || [];
  if (PAGES_DB.last_crash === undefined) PAGES_DB.last_crash = null;
}

function savePagesDB() {
  try { localStorage.setItem(PAGES_STORE_KEY, JSON.stringify(PAGES_DB)); } catch (_) {}
}

function sanitizePagesAgent(a, keysMap) {
  return {
    id: String(a.id || ""),
    name: String(a.name || ""),
    owner_type: a.owner_type === "friend" ? "friend" : "mine",
    owner_handle: String(a.owner_handle || ""),
    role: String(a.role || "custom"),
    transport: String(a.transport || "heuristic"),
    endpoint: String(a.endpoint || ""),
    model: String(a.model || ""),
    system_prompt: String(a.system_prompt || ""),
    allowed_tools: Array.isArray(a.allowed_tools) ? a.allowed_tools : [],
    enabled: a.enabled !== false,
    shareable: !!a.shareable,
    created_at: String(a.created_at || "2026-11-27"),
    has_key: !!(a.id && keysMap && keysMap[a.id]),
  };
}

function buildPagesSnapshot() {
  const c = PAGES_DB.config;
  const p = c.presets[c.active_preset] || Object.values(c.presets)[0] || { env: {} };
  const eff = { ...(p.env || {}), VD_WINDOW_SIZE: c.window_size || DEFAULT_WINDOW_SIZE, ...(c.custom_env || {}) };
  if (c.master_mods_enabled) (c.mods || []).forEach((m) => { if (m.enabled) Object.assign(eff, m.env_overrides || {}); });
  const rtStatus = PAGES_DB.runtime_status || {};
  const keysMap = PAGES_DB.agent_keys || {};
  return {
    config: c,
    status: PAGES_DB.status,
    job_kind: "",
    dev_mode: false,
    tray_active: false,
    hw: { gpu_name: "Preview GPU (8GB)", vram_used_mb: 2048, vram_total_mb: 8192, ram_used_gb: 6.4, ram_total_gb: 16.0 },
    telemetry: { fps: PAGES_DB.status === "RUNNING" ? 60.0 : 0.0, ms: PAGES_DB.status === "RUNNING" ? 16.6 : 0.0, draws: PAGES_DB.status === "RUNNING" ? 1420 : 0, uptime_s: PAGES_DB.uptime_s, window_rect: null },
    active_runtime_info: (c.runtimes || []).find((r) => r.id === c.active_runtime) || c.runtimes[0],
    runtimes_info: (c.runtimes || []).map((r) => ({ ...r, repo_exists: rtStatus[r.id]?.repo_exists ?? true, exe_exists: rtStatus[r.id]?.exe_exists ?? true, cache_size_mb: 42.0 })),
    // Preview verdicts so the Pages demo shows what the badges mean; the launcher builds these from your own runs.
    compat: Object.fromEntries((c.runtimes || []).slice(0, 3).map((r, i) => [r.id, [
      { verdict: "plays", label: "Plays", why: "Preview data: 2 session(s) of 10+ min at 41 fps or more." },
      { verdict: "in_game", label: "In game", why: "Preview data: reaches gameplay; best average so far 22 fps." },
      { verdict: "broken", label: "Crashes", why: "Preview data: the last 3 start(s) crashed before gameplay." }][i]])),
    saves: PAGES_DB.saves || [{ name: "checkpoint_preview_01", files: 4, size_kb: 128 }],
    effective_env: eff,
    log_tail: PAGES_DB.logs || ["[pages-preview] GitHub Pages static preview mode active."],
    git_info: { branch: PAGES_DB.git?.launcher?.branch || "main", head: "pages-preview", dirty: PAGES_DB.git?.launcher?.dirty_count || 0 },
    milestones: { milestones: PAGES_DB.milestones || [{ id: "m1", title: "M1: Portable Living Workspace", status: "ready", description: "Interactive GitHub Pages + Desktop wrapper.", checks: ["Runs cleanly offline", "AMD + NVIDIA presets"] }] },
    workspace_folders: [
      { key: "overlay", label: "Mods Overlay", path: "./workspace/mods/overlay", exists: PAGES_DB.ws_init, file_count: PAGES_DB.ws_init ? 1 : 0 },
      { key: "runtimes", label: "Shared Runtimes", path: "./workspace/runtimes", exists: PAGES_DB.ws_init, file_count: 0 },
      { key: "repos", label: "Local Repo Vault", path: "./workspace/repos", exists: true, file_count: (PAGES_DB.local_repos || []).length },
      { key: "saves", label: "Save Checkpoints", path: "./workspace/saves", exists: PAGES_DB.ws_init, file_count: (PAGES_DB.saves || []).length },
      { key: "runs", label: "Telemetry Runs", path: "./workspace/runs", exists: PAGES_DB.ws_init, file_count: 0 },
      { key: "game", label: "Game Target Dir", path: "./workspace/miami-simulator", exists: PAGES_DB.ws_init, file_count: 0 },
    ],
    approvals_count: (PAGES_DB.approvals || []).filter((a) => a.status === "pending").length,
    updates_count: (PAGES_DB.updates || []).filter((u) => u.status === "new").length,
    tracker_updated: "Pages Preview Sync",
    edition_name: c.edition_name || "ViceDeck",
    launcher_upstream: c.launcher_upstream || "",
    launcher_branch: c.launcher_branch || "main",
    ai_config: PAGES_DB.ai_config,
    agents: (c.agents || []).map((a) => sanitizePagesAgent(a, keysMap)),
    local_repos: PAGES_DB.local_repos || [],
    ui_customization: c.ui_customization || defaultStaticConfig().ui_customization,
    launcher_update: PAGES_DB.launcher_update || { update_available: false },
    shader_cache: PAGES_DB.shader_cache,
    mod_conflicts: computePagesModConflicts(c.mods || [], c.master_mods_enabled !== false),
    rate_limit: PAGES_DB.rate_limit,
    update_backups: PAGES_DB.update_backups || [],
    last_crash: PAGES_DB.last_crash ?? null,
  };
}

async function mockPagesApi(path, method, body) {
  await initPagesDB();
  const db = PAGES_DB;
  if (path.startsWith("/api/community/")) { const cRes = await communityPagesApi(path, method, body); if (cRes) return cRes; }
  if (path === "/api/state") return buildPagesSnapshot();
  if (path === "/api/chat/state") return db.chat;
  if (path === "/api/approvals") return { ok: true, approvals: db.approvals };
  if (path === "/api/feed24h") {
    return {
      ok: true,
      items: [
        { id: "p1", category: "PAGES PREVIEW", source: "GitHub Pages", age: "Demo", title: "ViceDeck Running Interactively on GitHub Pages", body: "Explore AMD + NVIDIA presets, Aggregator, P2P UI, Guide, and Agentic Plans live in-browser.", action_tab: "guide", cta: "Open Guide" },
        ...(db.config.news || []).map((n, i) => ({ id: `n${i}`, category: n.tag || "UPDATE", source: "ViceDeck", age: "Today", title: n.title, body: n.body, action_tab: "repositories", cta: "Inspect Repos" })),
      ],
      socials: [
        { title: "AMD + NVIDIA Unified Presets", handle: "Miami Simulator", platform: "PRESETS", body: "Toggle presets & mods cleanly in Settings.", url: "tab:settings" },
        { title: "Agentic AI Workbench", handle: "Local Plan Builder", platform: "AI AGENT", body: "Build & run approval-gated tuning plans.", url: "tab:dev" },
      ],
    };
  }
  if (path === "/api/news/twitter" || path === "/api/news/twitter/refresh" || path === "/api/news/twitter/follow") {
    return pagesNewsFeed(path, body);
  }
  if (path === "/api/agent/tools") {
    return {
      ok: true,
      tools: [
        { tool: "init_workspace" }, { tool: "select_preset" }, { tool: "toggle_mod" },
        { tool: "set_env" }, { tool: "scan_repos" }, { tool: "discover_repos" },
        { tool: "check_updates" }, { tool: "integrate_update" }, { tool: "build_megafork" },
        { tool: "import_repos" }, { tool: "install_runtime" }, { tool: "aggregate_forks" },
        { tool: "submit_approval" },
        { tool: "install_warehouse_mod" }, { tool: "run_preflight" },
      ],
    };
  }
  if (path === "/api/mods/warehouse") {
    const installed = new Set((db.config.mods || []).map((m) => m.id));
    const wh = (db.config.mods_warehouse || []).map((w) => ({ ...w, installed: installed.has(w.id) }));
    return { ok: true, warehouse: wh, categories: ["all", "multiplayer", "loaders", "performance", "visuals"], tools: [{ repo: "breadbbbb/rpf9-explorer", name: "rpf9-explorer", category: "archive", stars: 180, summary: "RPF9 archive extractor & browser" }, { repo: "nullbrik/RageForge", name: "RageForge", category: "assets", stars: 120, summary: "Texture & asset toolchain" }] };
  }
  if (path === "/api/mods/warehouse/install") {
    const entry = (db.config.mods_warehouse || []).find((w) => w.id === body?.id);
    if (!entry) return { ok: false, error: "Warehouse item not found." };
    db.config.mods = (db.config.mods || []).filter((m) => m.id !== entry.id);
    db.config.mods.push({ id: entry.id, name: entry.name, version: entry.version || "v1.0", author: entry.author || "Warehouse", category: entry.category || "community", enabled: true, icon: entry.icon || "assets/mod-controls.png", description: entry.description || "", env_overrides: entry.env_overrides || {}, config_fields: [] });
    savePagesDB();
    return { ok: true, mod: entry, staged_files: Object.keys(entry.overlay_files || { "config.ini": "" }), warehouse: (await mockPagesApi("/api/mods/warehouse", "GET", null)).warehouse, state: buildPagesSnapshot() };
  }
  if (path === "/api/mods/delete") {
    db.config.mods = (db.config.mods || []).filter((m) => m.id !== body?.id);
    savePagesDB();
    return { ok: true, removed_id: body?.id, state: buildPagesSnapshot() };
  }
  if (path === "/api/mods/reorder") {
    const order = Array.isArray(body?.order) ? body.order : [];
    const byId = new Map((db.config.mods || []).map((m) => [m.id, m]));
    const next = [];
    order.forEach((id) => {
      if (byId.has(id)) { next.push(byId.get(id)); byId.delete(id); }
    });
    byId.forEach((m) => next.push(m));
    db.config.mods = next;
    savePagesDB();
    return { ok: true, state: buildPagesSnapshot() };
  }
  if (path === "/api/shader-cache/status") {
    return { ok: true, status: db.shader_cache, state: buildPagesSnapshot() };
  }
  if (path === "/api/shader-cache/purge") {
    const prevCount = db.shader_cache?.file_count || 0;
    const prevMb = db.shader_cache?.total_mb || 0;
    db.shader_cache = {
      ...(db.shader_cache || {}),
      cache_dir: "./workspace/cache",
      file_count: 0,
      total_mb: 0,
      driver_changed: false,
      stamped_driver: db.shader_cache?.current_driver || "566.14",
    };
    db.logs.push(`[shader-cache] ${body?.archive ? "Archived & purged" : "Purged"} ${prevCount} shader cache file(s) (${prevMb} MB) in preview.`);
    savePagesDB();
    return {
      ok: true,
      removed_files: prevCount,
      freed_mb: prevMb,
      archive_path: body?.archive && prevCount > 0 ? "./workspace/cache_backup_preview.zip" : "",
      status: db.shader_cache,
      state: buildPagesSnapshot(),
    };
  }
  if (path === "/api/shader-cache/prewarm") {
    db.shader_cache = {
      ...(db.shader_cache || {}),
      cache_dir: "./workspace/cache",
      file_count: Number(db.shader_cache?.file_count || 0) + 48,
      total_mb: Number((Number(db.shader_cache?.total_mb || 0) + 12.4).toFixed(2)),
      driver_changed: false,
      stamped_driver: db.shader_cache?.current_driver || "566.14",
    };
    db.logs.push("[shader-cache] Pre-warmed 48 DXIL shader pipelines in preview.");
    savePagesDB();
    return { ok: true, message: "Preview: pre-warmed 48 DXIL shader pipelines.", status: db.shader_cache, state: buildPagesSnapshot() };
  }
  if (path === "/api/crash/dismiss") {
    db.last_crash = null;
    savePagesDB();
    return { ok: true, state: buildPagesSnapshot() };
  }
  if (path === "/api/diagnostics/bundle") {
    const snap = buildPagesSnapshot();
    return {
      ok: true,
      preview: true,
      bundle: {
        config_redacted: { ...db.config, tracker_url: db.config.tracker_url },
        hw: snap.hw,
        shader_cache: snap.shader_cache,
        last_crash: snap.last_crash,
        log_tail: snap.log_tail,
      },
    };
  }
  if (path === "/api/preflight") {
    return {
      ok: true,
      ready_to_launch: true,
      recommended_preset: db.config.active_preset || "nvidia_8gb_speed",
      gpu: { gpu_name: "Preview GPU (8GB)", vram_total_mb: 8192 },
      checks: [
        { id: "python", label: "Python 3.10+ Engine", ok: true, detail: "Static Browser Preview (run Launch-ViceDeck.bat locally)" },
        { id: "workspace", label: "Portable Workspace Initialized", ok: !!db.ws_init, detail: db.ws_init ? "./workspace ready" : "Click Auto-Init Workspace", action_tab: "settings" },
        { id: "game_exe", label: "Miami Simulator Executable", ok: true, detail: db.config.game?.exe || "./workspace/miami-simulator/MiamiSimulator.exe", action_tab: "settings" },
        { id: "mods_overlay", label: "Mods & Multiplayer Overlay", ok: true, detail: `${(db.config.mods || []).filter((m) => m.enabled).length} active module(s) · MP ${db.config.multiplayer?.enabled !== false ? "ON" : "OFF"}`, action_tab: "mods" },
        { id: "git", label: "Git CLI Available", ok: false, need: "optional", detail: "Install Git for repo cloning & self-updates", todo: "Leave it unless you want Clone/Build or git updates. Downloads and ZIP updates work without Git.", action_tab: "discover" },
        { id: "tdr_delay", label: "GPU Driver TDR Timeout", ok: false, need: "recommended", todo: "Recommended for long shader compiles: click Copy Fix, paste it into an admin Command Prompt, then reboot.", detail: "TdrDelay is default (2s); recommend >= 8s for heavy DXIL shader warmup", fix_hint: 'reg add "HKLM\\SYSTEM\\CurrentControlSet\\Control\\GraphicsDrivers" /v TdrDelay /t REG_DWORD /d 8 /f', action_tab: "settings" },
      ],
    };
  }
  if (path === "/api/sessions/history") return { ok: true, sessions: [] };
  if (path === "/api/sessions/replay") return { ok: false, error: "Run ViceDeck on your PC to launch the game." };
  if (path === "/api/runtime/builds" || path === "/api/runtime/builds/action") return { ok: true, builds: [], keep: 2, note: "Preview: run ViceDeck on your PC to manage downloaded builds." };
  if (path === "/api/gpu/features") {
    return { ok: true, runtime_id: db.config.active_runtime, mode: "native", vram: { tier: "", label: "unknown" }, suggest: {}, ffx: { ok: false, need: "" } };
  }
  if (path.startsWith("/api/gpu/ffx/")) {
    return { ok: false, error: "Run ViceDeck on your PC to pick the FidelityFX SDK folder." };
  }
  if (path === "/api/runtime/launch" || path === "/api/runtime/launch/set") {
    return { ok: true, runtime_id: db.config.active_runtime, mode: "native", has_native: true, verified: true, flags: {}, overrides: {}, groups: {}, note: "Runtime's own settings: the author's tuned settings apply. (Preview: run ViceDeck on your PC to change this.)" };
  }
  if (path === "/api/settings/reach") {
    return { ok: true, reach: { known: false, ignored: [], used: [], summary: "Run ViceDeck on your PC to see which settings your runtime reads." } };
  }
  if (path === "/api/launch/preview") {
    const snap = buildPagesSnapshot();
    const args = db.config.launch_args ? ` ${db.config.launch_args}` : "";
    const dm = db.config.display_mode === "fullscreen" ? "--fullscreen" : db.config.display_mode === "borderless" ? "--borderless" : "--windowed";
    return { ok: true, cmd: ["victory.exe", "run", "--console", db.config.console || "profile-s", dm, "--execute", db.config.game?.exe || "MiamiSimulator.exe"], cmd_str: `victory.exe run --console ${db.config.console || "profile-s"}${args} ${dm} --execute ${db.config.game?.exe || "MiamiSimulator.exe"}`, cwd: "./workspace/miami-simulator", staged_overlay: ["vicedeck_active_mods.json", "vicedeck_mp.json"], env: snap.effective_env, env_count: Object.keys(snap.effective_env).length };
  }
  if (path === "/api/settings") {
    Object.entries(body || {}).forEach(([k, v]) => {
      if (k === "multiplayer" && v && typeof v === "object") db.config.multiplayer = { ...(db.config.multiplayer || {}), ...v };
      else if (k === "app_prefs" && v && typeof v === "object") db.config.app_prefs = { ...(db.config.app_prefs || {}), ...v };
      else if (k === "custom_env" && v && typeof v === "object") db.config.custom_env = { ...v };
      else if (k === "delete_env_key") delete (db.config.custom_env || {})[v];
      else db.config[k] = v;
    });
    savePagesDB();
    return { ok: true, state: buildPagesSnapshot() };
  }
  if (path === "/api/settings/reset") {
    const prevGame = db.config.game;
    db.config = defaultStaticConfig();
    if (body?.keep_paths && prevGame) db.config.game = prevGame;
    savePagesDB();
    return { ok: true, state: buildPagesSnapshot() };
  }
  if (path === "/api/paths") {
    db.config.game = { ...(db.config.game || {}), ...(body?.game_exe ? { exe: body.game_exe } : {}), ...(body?.mods_dir ? { mods_dir: body.mods_dir } : {}), ...(body?.saves_dir ? { saves_dir: body.saves_dir } : {}), ...(body?.data_dir ? { data_dir: body.data_dir } : {}) };
    if (body?.workspace_dir) db.config.workspace_dir = body.workspace_dir;
    if (body?.tracker_url !== undefined) db.config.tracker_url = body.tracker_url;
    if (body?.edition_name) db.config.edition_name = body.edition_name;
    if (body?.launcher_upstream) db.config.launcher_upstream = body.launcher_upstream;
    if (body?.setup_completed !== undefined) db.config.setup_completed = !!body.setup_completed;
    savePagesDB();
    return { ok: true, state: buildPagesSnapshot() };
  }
  if (path === "/api/workshop/curated") {
    return { ok: true, curated: db.config.tracked_repos };
  }
  if (path === "/api/workshop/discover") {
    const q = String(body?.query || "").toLowerCase();
    const vf = body?.vendor || "all", cf = body?.category || "all";
    const rows = (db.config.tracked_repos || []).map((r, i) => ({
      ...r,
      category: r.category || "fork",
      firewall: r.combinable ? "PASS" : "ISOLATED",
      stars: repoStat(r.repo)?.stars || 0,
      commits7d: 0,
      pushed_at: repoStat(r.repo)?.pushed_at || "",
      source: r.community ? "Community link" : r.category === "main" ? "PortWatch Effort" : "Curated Catalog",
      score: Math.min(99, 50 + (r.featured ? 15 : 0) + (r.category === "main" ? 10 : r.category === "megafork" ? 8 : 0) + (r.pinned ? 5 : 0) + Math.round(Math.log10((repoStat(r.repo)?.stars || 0) + 1) * 6) - Math.min(10, i)),
      score_reasons: [r.category === "megafork" ? "MegaFork" : r.category === "main" ? "Curated Mainline" : r.community ? "Community" : "GPU Fork", repoStat(r.repo) ? `★ ${statsAsOfLabel()}` : "curated (no stats snapshot)"],
      already_tracked: true,
    })).filter((r) => (vf === "all" || r.vendor === vf) && (cf === "all" || r.category === cf) && (!q || `${r.repo} ${r.tag}`.toLowerCase().includes(q)));
    return { ok: true, count: rows.length, portwatch_updated: "Pages Preview", sort: body?.sort === "rising" ? "rising" : "score", history_days: 0, results: rows };
  }
  if (path === "/api/updates/status" || path === "/api/updates/check") {
    return { ok: true, last_checked: "Preview Live", tracker_updated: "Pages Preview", new_count: (db.updates || []).filter((u) => u.status === "new").length, updates: db.updates || [], portwatch_changes: db.pw_changes || [], portwatch_candidates: db.pw_candidates || [] };
  }
  if (path === "/api/updates/integrate") {
    const u = (db.updates || []).find((x) => x.id === body?.id);
    if (u) u.status = "integrated";
    db.approvals.unshift({ id: Math.random().toString(16).slice(2, 8), runtime_id: body?.target_runtime_id || db.config.active_runtime, source_repo: body?.repo || u?.repo || "Marvisak/VIctory", sha: body?.sha || "HEAD", subject: u?.subject || "Upstream update", firewall_ok: true, status: "pending" });
    savePagesDB(); return { ok: true, message: "Queued & integrated in preview", status: await mockPagesApi("/api/updates/status", "GET", null), approvals: db.approvals };
  }
  if (path === "/api/updates/dismiss") {
    const u = (db.updates || []).find((x) => x.id === body?.id);
    if (u) u.status = "dismissed";
    savePagesDB(); return await mockPagesApi("/api/updates/status", "GET", null);
  }
  if (path === "/api/megafork/build") {
    const nm = body?.name || "My Custom MegaFork";
    const id = "megafork_" + nm.toLowerCase().replace(/[^a-z0-9]+/g, "_");
    const sources = body?.source_repos || [];
    const report = sources.map((s) => {
      const tr = db.config.tracked_repos.find((x) => x.repo === s);
      const blocked = tr && !tr.combinable;
      return { repo: s, status: blocked ? "blocked" : (body?.dry_run ? "ready" : "merged"), detail: blocked ? "Blocked by GPL-2.0 Firewall" : "GPL-3.0 Firewall PASS" };
    });
    if (!body?.dry_run) {
      db.config.runtimes = [{ id, name: nm, vendor: body?.vendor || "cross", upstream: body?.base_repo || "Marvisak/VIctory", branch: "megafork/" + id, license: "GPL-3.0-or-later", notes: "Custom MegaFork created in Preview." }, ...db.config.runtimes.filter((r) => r.id !== id)];
      db.config.active_runtime = id;
      savePagesDB();
    }
    return { ok: true, dry_run: !!body?.dry_run, runtime_id: id, branch: "megafork/" + id, repo_path: `./workspace/runtimes/${id}`, report, message: `${body?.dry_run ? "Dry-run" : "Built & activated"} '${nm}'`, state: buildPagesSnapshot() };
  }
  if (path === "/api/dev/fork-self") {
    return { ok: true, remote_name: "my-fork", remote_url: `https://github.com/${body?.github_user || "you"}/${body?.fork_repo_name || "vicedeck"}.git`, branch: body?.branch || "custom/my-vicedeck", browser_fork_url: body?.target === "runtime" ? "https://github.com/Marvisak/VIctory/fork" : (COMMUNITY_PAGES_UPSTREAM ? `https://github.com/${COMMUNITY_PAGES_UPSTREAM}/fork` : "https://github.com/new?name=vicedeck"), message: `Preview configured fork remote -> https://github.com/${body?.github_user || "you"}/${body?.fork_repo_name || "vicedeck"}.git` };
  }
  if (path.startsWith("/api/dev/git-details")) {
    const qm = path.match(/[?&]repo=([^&]+)/);
    const repoKey = qm ? decodeURIComponent(qm[1]) : (path.includes("repo=runtime") ? "runtime" : "launcher");
    if (repoKey.startsWith("local:")) {
      const slug = repoKey.slice(6);
      const lr = (db.local_repos || []).find((x) => x.slug === slug);
      if (!lr) return { ok: false, error: `Local repository '${slug}' not found.` };
      const g = (db.git && db.git[repoKey]) || {
        label: lr.name || slug,
        branch: lr.branch || "main",
        dirty_count: lr.dirty_count || 0,
        remotes: (lr.remotes || []).map((r) => r.name || "origin"),
        origin_url: lr.origin_url || "",
        status_lines: [],
        commits: [lr.last_commit || `${lr.branch || "main"} | Local Repo Vault Snapshot`],
      };
      return { ok: true, ...g, remotes: g.remotes?.length ? g.remotes : ["origin"] };
    }
    const key = repoKey === "runtime" ? "runtime" : "launcher";
    const g = (db.git && db.git[key]) || { label: "ViceDeck Preview", branch: "main", dirty_count: 0, remotes: ["origin"], status_lines: [], commits: ["main | Interactive GitHub Pages Preview"] };
    return { ok: true, ...g };
  }
  if (path === "/api/dev/git-branch") {
    const repoKey = String(body?.repo || "launcher");
    const br = String(body?.branch || "").trim() || "feature/preview-fork";
    db.git[repoKey] = db.git[repoKey] || { label: repoKey.startsWith("local:") ? repoKey.slice(6) : (repoKey === "runtime" ? "Active Runtime Preview" : "ViceDeck Preview"), branch: "main", dirty_count: 0, remotes: ["origin"], status_lines: [], commits: [] };
    db.git[repoKey].branch = br;
    if (repoKey.startsWith("local:")) {
      const lr = (db.local_repos || []).find((x) => x.slug === repoKey.slice(6));
      if (lr) lr.branch = br;
    }
    db.logs.push(`[git] Switched ${repoKey} branch to ${br} (preview).`);
    savePagesDB();
    return { ok: true, branch: br, message: `Switched ${repoKey} to branch '${br}' in preview.` };
  }
  if (path === "/api/dev/git-commit") {
    const repoKey = String(body?.repo || "launcher");
    const msg = String(body?.message || "").trim() || "Preview checkpoint commit";
    db.git[repoKey] = db.git[repoKey] || { label: repoKey.startsWith("local:") ? repoKey.slice(6) : (repoKey === "runtime" ? "Active Runtime Preview" : "ViceDeck Preview"), branch: "main", dirty_count: 0, remotes: ["origin"], status_lines: [], commits: [] };
    db.git[repoKey].commits.unshift(`${db.git[repoKey].branch || "main"} | ${msg}`);
    db.git[repoKey].dirty_count = 0;
    if (repoKey.startsWith("local:")) {
      const lr = (db.local_repos || []).find((x) => x.slug === repoKey.slice(6));
      if (lr) { lr.dirty_count = 0; lr.last_commit = `${db.git[repoKey].branch || "main"} ${msg}`; }
    }
    db.logs.push(`[git] Committed on ${repoKey}: ${msg}`);
    savePagesDB();
    return { ok: true, message: `Committed '${msg}' in preview.` };
  }
  if (path === "/api/dev/git-push") {
    const repoKey = String(body?.repo || "launcher");
    const rem = body?.remote || "origin";
    db.logs.push(`[git] Simulated push (${repoKey} -> ${rem}).`);
    savePagesDB();
    return { ok: true, message: `Preview simulation: pushed ${repoKey} to '${rem}' (run locally for live Git push).` };
  }
  if (path === "/api/rsi-runs") return { ok: true, runs: [] };
  if (path === "/api/workshop/commits") {
    const repo = String(body?.repo || "Marvisak/VIctory").trim();
    const shortTag = repo.split("/").pop() || "fork";
    const h = Math.abs(repo.split("").reduce((a, ch) => ((a << 5) - a + ch.charCodeAt(0)) | 0, 0)).toString(16).padStart(4, "0").slice(0, 4);
    const commits = [
      { sha: `${h}a10f`, full_sha: `${h}a10f9c3e8b7d1a2400112233445566778899`, message: `[${shortTag}] Align DXIL async queue barrier & descriptor flush`, author: shortTag, date: "Today" },
      { sha: `${h}b24c`, full_sha: `${h}b24c71d2f5a90e88112233445566778899aa`, message: `[${shortTag}] Clamp 8GB staging pool readback stalls`, author: shortTag, date: "Yesterday" },
      { sha: `${h}c39e`, full_sha: `${h}c39e40a1b2c3d4e5f60718293a4b5c6d7e8f`, message: `[${shortTag}] Wave64 shader warmup pass & PSO cache guard`, author: shortTag, date: "2d ago" },
      { sha: `${h}d480`, full_sha: `${h}d48019f8e7d6c5b4a39281706f5e4d3c2b1a`, message: `[${shortTag}] Reduce swapchain present latency on windowed mode`, author: shortTag, date: "4d ago" },
    ];
    return { ok: true, repo, commits };
  }
  if (path === "/api/workshop/combine") {
    const repo = String(body?.repo || "");
    const rtId = body?.runtime_id || db.config.active_runtime;
    const tr = (db.config.tracked_repos || []).find((x) => x.repo === repo);
    if (tr && !tr.combinable) {
      return { ok: false, error: `Blocked by GPL-2.0 Firewall: ${repo} cannot be merged into cross-vendor branches.` };
    }
    const sha = String(body?.sha || "HEAD").slice(0, 8);
    db.logs.push(`[combiner] Simulated cherry-pick ${sha} from ${repo} -> ${rtId}.`);
    const rt = (db.config.runtimes || []).find((r) => r.id === rtId);
    if (rt && !String(rt.branch || "").includes("combined")) rt.branch = `${rt.branch || "main"}+combined`;
    savePagesDB();
    return { ok: true, runtime_id: rtId, repo, sha, message: `Preview: cherry-picked ${sha} from ${repo} onto ${rtId}.`, state: buildPagesSnapshot() };
  }
  if (path === "/api/workshop/install-repo") {
    const repo = String(body?.repo || "");
    db.ws_init = true;
    db.logs.push(`[workshop] Simulated clone/pull of ${repo} into ./workspace/runtimes/.`);
    savePagesDB();
    return { ok: true, repo, message: `Preview: cloned/pulled ${repo} into ./workspace/runtimes/.` };
  }
  if (path === "/api/workshop/scan") {
    db.pw_changes = [
      { date: "Today", kind: "sync", text: `PortWatch Scout scanned ${(db.config.tracked_repos || []).length} tracked repo(s) in preview.` },
      ...(db.pw_changes || []).slice(0, 5),
    ];
    savePagesDB();
    return { ok: true, repos: db.config.tracked_repos || [], candidates: db.pw_candidates || [], state: buildPagesSnapshot() };
  }
  if (path === "/api/workshop/import-repos") {
    const raw = String(body?.text || "");
    const found = new Set();
    for (const m of raw.matchAll(/github\.com[:/]([A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+)/gi)) found.add(m[1].replace(/\.git$/i, ""));
    for (const tok of raw.split(/[\r\n,;\s]+/)) {
      const clean = tok.trim().replace(/\.git$/i, "");
      if (/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(clean) && !clean.startsWith(".")) found.add(clean);
    }
    let added = 0;
    found.forEach((slug) => {
      if (!db.config.tracked_repos.some((r) => r.repo.toLowerCase() === slug.toLowerCase())) {
        db.config.tracked_repos.push({ repo: slug, tag: "Watched Repo", category: "fork", vendor: "cross", license: "GPL-3.0-or-later", combinable: true, pinned: body?.pin !== false });
        added++;
      }
    });
    savePagesDB(); return { ok: true, added, updated: found.size - added, count: found.size, state: buildPagesSnapshot() };
  }
  if (path === "/api/workshop/pin-repo") {
    const r = db.config.tracked_repos.find((x) => x.repo.toLowerCase() === String(body?.repo || "").toLowerCase());
    if (r) r.pinned = body?.pinned !== undefined ? !!body.pinned : !r.pinned;
    savePagesDB(); return { ok: true, repo: body?.repo, pinned: !!r?.pinned, state: buildPagesSnapshot() };
  }
  if (path.startsWith("/api/launcher/update-check")) {
    const qMatch = path.match(/[?&]channel=([^&]+)/);
    const ch = qMatch ? decodeURIComponent(qMatch[1]) : (db.config.app_prefs?.update_channel || "branch");
    const changelog = [
      { sha: "c9f1a82e1b", message: "Add crash triage exit-code intelligence & Safe Mode launch", author: "ViceDeck Team", date: "2026-11-27 14:20:00" },
      { sha: "b72e40d91a", message: "Add mod load order priority & conflict matrix detection", author: "ViceDeck Team", date: "2026-11-27 12:05:00" },
      { sha: "a18c341f09", message: "Add shader cache hygiene, driver stamp & archive purge", author: "ViceDeck Team", date: "2026-11-26 19:40:00" },
      { sha: "94d0e77c21", message: "Add P-core affinity, low-overhead mode & high-perf power plan", author: "ViceDeck Team", date: "2026-11-26 16:12:00" },
      { sha: "83b5219d04", message: "Add atomic ZIP staging, rollback snapshots & ETag rate-limit tracking", author: "ViceDeck Team", date: "2026-11-25 22:08:00" },
    ];
    // The preview always offers a simulated newer version so the Restart-to-Update button and staged
    // flow (ui/update-flow.js) are visible in the demo; nothing is downloaded in Pages mode.
    const curVer = String(db.config.launcher_version || "2.3.0");
    const vp = curVer.split(".").map((n) => parseInt(n, 10) || 0);
    while (vp.length < 3) vp.push(0);
    const nextVer = `${vp[0]}.${vp[1]}.${vp[2] + 1}`;
    db.launcher_update = { ...(db.launcher_update || {}), ok: true, update_available: true, remote_sha: "c9f1a82e1b", remote_version: nextVer, tag: `v${nextVer}`, remote_subject: changelog[0].message, channel: ch };
    return {
      ok: true,
      preview: true,
      upstream: db.config.launcher_upstream || "KenJoto2/ViceDeck",
      branch: db.config.launcher_branch || "main",
      channel: ch,
      mode: "zip",
      needs_upstream_config: false,
      local_sha: "pages-preview",
      local_version: curVer,
      remote_sha: "c9f1a82e1b",
      remote_version: nextVer,
      tag_name: `v${nextVer}`,
      remote_subject: changelog[0].message,
      update_available: true,
      files_changed: 12,
      release_notes: "Preview of the update flow — nothing is downloaded in the browser demo.",
      protected_paths: ["config.json", "workspace", ".vicedeck.local.json"],
      changelog,
      backups: db.update_backups || [],
      backup_count: (db.update_backups || []).length,
      rate_limit: db.rate_limit || { limit: 60, remaining: 58, reset: 0 },
    };
  }
  if (path === "/api/launcher/self-update") {
    const ch = body?.channel || db.config.app_prefs?.update_channel || "branch";
    if (body?.restart_only) return { ok: true, mode: "restart", restarting: false, channel: ch, message: "Preview simulation: Run locally (`Launch-ViceDeck.bat`) to restart ViceDeck." };
    return { ok: true, dry_run: !!body?.dry_run, mode: "zip", channel: ch, upstream: body?.upstream || db.config.launcher_upstream || "", branch: db.config.launcher_branch || "main", restarting: false, protected_paths: ["config.json", "workspace", ".vicedeck.local.json"], message: `Preview simulation (${ch}): Run locally (\`Launch-ViceDeck.bat\`) to pull updates from upstream and restart.` };
  }
  if (path === "/api/launcher/rollback") {
    const backups = db.update_backups || [];
    if (!backups.length) return { ok: false, error: "No update backup snapshots found." };
    const popped = backups.shift();
    db.update_backups = backups;
    savePagesDB();
    return { ok: true, backup_id: popped.backup_id, restarting: false, backups: db.update_backups, message: `Preview simulation: rolled back snapshot '${popped.backup_id}'.`, state: buildPagesSnapshot() };
  }
  if (path === "/api/launcher/self-update-zip") {
    return { ok: true, mode: "zip-upload", restarting: false, updated_files: ["ui/index.html", "app/server.py"], message: `Preview simulation: '${body?.filename || "update.zip"}' verified cleanly.` };
  }
  if (path === "/api/workspace/init") { db.ws_init = true; savePagesDB(); return { ok: true, state: buildPagesSnapshot() }; }
  if (path === "/api/workspace/open") {
    return pagesNeedsLauncher("Opening workspace folders");
  }
  if (path === "/api/open-external") {
    const safe = safeUrl(body?.url);
    if (safe && /^https?:\/\//i.test(safe)) {
      try { window.open(safe, "_blank", "noopener,noreferrer"); } catch (_) {}
      return { ok: true, url: safe };
    }
    return { ok: false, error: "Blocked unsafe external URL." };
  }
  if (path === "/api/play") {
    db.status = "RUNNING"; db.uptime_s = 1;
    if (body?.safe_mode) db.logs.push("[play] Launching in Safe Mode (overlay mods disabled).");
    clearInterval(PAGES_TIMER);
    PAGES_TIMER = setInterval(() => { db.uptime_s++; if (STATE) { STATE.status = "RUNNING"; renderStatusControls(db.status, buildPagesSnapshot().hw, buildPagesSnapshot().telemetry); } }, 1000);
    return { ok: true };
  }
  if (path === "/api/stop") { clearInterval(PAGES_TIMER); db.status = "READY"; db.uptime_s = 0; return { ok: true }; }
  if (path === "/api/mods/toggle") {
    if (body?.master !== undefined) db.config.master_mods_enabled = !!body.master;
    if (body?.id) { const m = db.config.mods.find((x) => x.id === body.id); if (m) m.enabled = !!body.enabled; }
    savePagesDB(); return { ok: true, state: buildPagesSnapshot() };
  }
  if (path === "/api/mods/config") {
    const mod = (db.config.mods || []).find((m) => m.id === body?.id);
    if (!mod) return { ok: false, error: "Mod not found." };
    if (body?.values && typeof body.values === "object") {
      mod.config_fields = (mod.config_fields || []).map((f) => (f.key in body.values ? { ...f, value: body.values[f.key] } : f));
      mod.env_overrides = { ...(mod.env_overrides || {}), ...body.values };
      savePagesDB();
    }
    return { ok: true, mod, state: buildPagesSnapshot() };
  }
  if (path === "/api/mods/open-folder") {
    return pagesNeedsLauncher("Opening the mods overlay folder", true);
  }
  if (path === "/api/mods/create" || path === "/api/mods/install-archive") {
    const nm = body?.name || (body?.filename || "Installed Mod").replace(/\.[^.]+$/, "");
    const id = nm.toLowerCase().replace(/[^a-z0-9]+/g, "_");
    db.config.mods.push({ id, name: nm, version: "v1.0", author: "Installed Pack", enabled: true, icon: "assets/mod-controls.png", description: body?.description || "Added in preview session.", env_overrides: body?.env_key ? { [body.env_key]: body?.env_val || "1" } : {}, config_fields: [] });
    savePagesDB(); return { ok: true, mod: { id, name: nm }, files: [body?.filename || "mod.ini"], state: buildPagesSnapshot() };
  }
  if (path === "/api/saves/snapshot") {
    const nm = String(body?.name || "").trim() || `checkpoint_${String((db.saves || []).length + 1).padStart(2, "0")}`;
    db.saves = (db.saves || []).filter((s) => s.name !== nm);
    db.saves.unshift({ name: nm, files: 4, size_kb: 132 });
    db.logs.push(`[saves] Created checkpoint snapshot '${nm}' in preview.`);
    savePagesDB();
    return { ok: true, message: `Saved snapshot '${nm}'`, state: buildPagesSnapshot() };
  }
  if (path === "/api/saves/restore") {
    const slot = String(body?.slot || "");
    db.config.save_slot = slot;
    db.logs.push(`[saves] Restored checkpoint '${slot}' in preview.`);
    savePagesDB();
    return { ok: true, message: `Restored checkpoint '${slot}'`, state: buildPagesSnapshot() };
  }
  if (path === "/api/runtime/install") {
    const rid = String(body?.runtime_id || db.config.active_runtime || "");
    db.runtime_status[rid] = { ...(db.runtime_status[rid] || {}), repo_exists: true };
    db.logs.push(`[runtime] Cloned/pulled '${rid}' in preview.`);
    savePagesDB();
    return { ok: true, runtime_id: rid, message: `Preview: cloned/pulled '${rid}' into ./workspace/runtimes/.`, state: buildPagesSnapshot() };
  }
  if (path === "/api/runtime/build") {
    const rid = String(body?.runtime_id || db.config.active_runtime || "");
    db.runtime_status[rid] = { ...(db.runtime_status[rid] || {}), repo_exists: true, exe_exists: true };
    db.logs.push(`[runtime] Built '${rid}' binary in preview.`);
    savePagesDB();
    return { ok: true, runtime_id: rid, message: `Preview: built '${rid}' target cleanly.`, state: buildPagesSnapshot() };
  }
  if (path === "/api/runtime/download-release") {
    const rid = String(body?.runtime_id || db.config.active_runtime || "");
    db.runtime_status[rid] = { ...(db.runtime_status[rid] || {}), repo_exists: true, exe_exists: true, release_tag: "v0.9.4-preview" };
    db.logs.push(`[runtime] Downloaded prebuilt release v0.9.4-preview for '${rid}'.`);
    savePagesDB();
    return { ok: true, runtime_id: rid, release_tag: "v0.9.4-preview", message: `Preview: downloaded release binary (v0.9.4-preview) for '${rid}'.`, state: buildPagesSnapshot() };
  }
  if (path === "/api/milestones/merge") {
    const ms = (db.milestones || []).find((m) => m.id === body?.id);
    if (ms) ms.status = "merged";
    savePagesDB();
    return { ok: true, id: body?.id, message: `Promoted milestone '${body?.id}' in preview.`, state: buildPagesSnapshot() };
  }
  if (path === "/api/milestones/package-exe") {
    db.logs.push("[release] Simulated ViceDeck.exe freeze verification passed.");
    savePagesDB();
    return { ok: true, message: "Preview simulation: ViceDeck.exe packaging verified (run locally with PyInstaller for native binary)." };
  }
  if (path === "/api/capture-game-window") {
    return { ok: true, message: "Preview mode: Viewport snapshot captured in simulation." };
  }
  if (path === "/api/dev/dock-game") {
    return { ok: true, message: "Preview mode: Focused simulated game window." };
  }
  if (path === "/api/dev/embed-game") {
    return { ok: true, message: "Preview mode: Embedded viewport simulation active (run Launch-ViceDeck.bat for native HWND docking)." };
  }
  if (path === "/api/dev/embed-visibility") {
    return { ok: true, visible: !!body?.visible };
  }
  if (path === "/api/workshop/add-repo") {
    db.config.tracked_repos.push({ repo: body.repo, tag: body.tag || "Fork", category: body.category || "fork", vendor: body.vendor || "cross", license: body.license || "GPL-3.0-or-later", combinable: !String(body.license).includes("GPL-2.0") && body.vendor !== "standalone" });
    savePagesDB(); return { ok: true, state: buildPagesSnapshot() };
  }
  if (path === "/api/workshop/remove-repo") {
    db.config.tracked_repos = db.config.tracked_repos.filter((r) => r.repo !== body.repo);
    savePagesDB(); return { ok: true, state: buildPagesSnapshot() };
  }
  if (path === "/api/workshop/aggregate") {
    const res = [];
    (body.repos || []).forEach((slug) => {
      const e = db.config.tracked_repos.find((r) => r.repo === slug);
      if (!e?.combinable) res.push({ repo: slug, status: "blocked", detail: "Blocked by GPL-2.0 Firewall" });
      else {
        const aid = Math.random().toString(16).slice(2, 8);
        db.approvals.unshift({ id: aid, runtime_id: body.target_runtime_id, source_repo: slug, sha: "HEAD", subject: `Aggregated sync from ${slug}`, firewall_ok: true, status: "pending" });
        res.push({ repo: slug, status: "queued", detail: `Queued #${aid}` });
      }
    });
    savePagesDB(); return { ok: true, results: res, approvals: db.approvals };
  }
  if (path === "/api/approvals/submit") {
    const e = db.config.tracked_repos.find((r) => r.repo === body.source_repo);
    const fw = !e || !!e.combinable;
    db.approvals.unshift({ id: Math.random().toString(16).slice(2, 8), runtime_id: body.runtime_id, source_repo: body.source_repo, sha: body.sha || "HEAD", subject: body.subject || "Commit proposal", firewall_ok: fw, status: "pending" });
    savePagesDB(); return { ok: true, approvals: db.approvals };
  }
  if (path === "/api/approvals/approve") {
    const it = db.approvals.find((a) => a.id === body.id); if (it) it.status = "approved"; savePagesDB(); return { ok: true, message: "Approved in preview", approvals: db.approvals };
  }
  if (path === "/api/approvals/reject") {
    const it = db.approvals.find((a) => a.id === body.id); if (it) it.status = "rejected"; savePagesDB(); return { ok: true, approvals: db.approvals };
  }
  if (path === "/api/chat/send") {
    const rid = body.room_id || "general-lobby";
    (db.chat.messages_by_room[rid] = db.chat.messages_by_room[rid] || []).push({ id: String(Date.now()), author: db.chat.handle, text: body.text, ts: Math.floor(Date.now() / 1000) });
    savePagesDB(); return { ok: true, chat: db.chat };
  }
  if (path === "/api/chat/handle") { db.chat.handle = body.handle; savePagesDB(); return db.chat; }
  if (path === "/api/chat/rooms") { const id = body.name.toLowerCase().replace(/[^a-z0-9-]+/g, "-"); db.chat.rooms.push({ id, name: id, topic: "Preview channel" }); savePagesDB(); return db.chat; }
  if (path === "/api/chat/peers") {
    db.chat.peers = db.chat.peers || [];
    if (body?.action === "approve" && body?.url) {
      const url = String(body.url).trim();
      if (!db.chat.peers.find((p) => p.url === url)) db.chat.peers.push({ id: `peer_${Date.now().toString(16)}`, name: String(body.name || url), url, online: true, latency_ms: 4 });
    } else if (body?.action === "remove" || body?.remove_id) {
      const rem = body.remove_id || body.id;
      db.chat.peers = db.chat.peers.filter((p) => p.id !== rem && p.url !== body.url);
    } else if (body?.url) {
      const url = String(body.url).trim();
      const name = String(body.name || "").trim() || url.replace(/^https?:\/\//i, "").split("/")[0];
      const existing = db.chat.peers.find((p) => p.url === url);
      if (existing) { existing.name = name; existing.online = true; }
      else db.chat.peers.push({ id: `peer_${Date.now().toString(16)}`, name, url, online: true, latency_ms: 4 });
    }
    db.chat.ok = true;
    savePagesDB();
    return db.chat;
  }
  if (path === "/api/chat/push-fork") {
    const rid = body?.room_id || "general-lobby";
    const rKey = body?.repo_key === "runtime" ? "runtime" : "launcher";
    const gitObj = db.git?.[rKey] || { branch: "main", commits: ["main | HEAD"] };
    const note = String(body?.note || "").trim();
    const forkPayload = {
      label: rKey === "runtime" ? "Active Runtime" : (db.config.edition_name || "ViceDeck"),
      repo_key: rKey,
      branch: gitObj.branch || "main",
      sha: "pages01",
      subject: note || (gitObj.commits?.[0] || "Shared fork state from GitHub Pages Preview"),
      remote_url: db.config.launcher_upstream ? `https://github.com/${db.config.launcher_upstream}.git` : "",
    };
    (db.chat.messages_by_room[rid] = db.chat.messages_by_room[rid] || []).push({
      id: String(Date.now()),
      author: db.chat.handle || "PreviewPilot",
      type: "fork_push",
      text: note || `Shared ${forkPayload.label} (${forkPayload.branch})`,
      fork: forkPayload,
      ts: Math.floor(Date.now() / 1000),
    });
    savePagesDB();
    return { ok: true, chat: db.chat };
  }
  if (path === "/api/ai/config") {
    db.ai_config = db.ai_config || { endpoint: "http://127.0.0.1:11434/v1", model: "llama3.1", has_key: false, has_github_token: false };
    if (body && typeof body === "object") {
      if (body.endpoint !== undefined) db.ai_config.endpoint = String(body.endpoint || "").trim();
      if (body.model !== undefined) db.ai_config.model = String(body.model || "").trim();
      if (body.api_key !== undefined && body.api_key !== "__KEEP__") db.ai_config.has_key = !!body.api_key;
      if (body.github_token !== undefined && body.github_token !== "__KEEP__") db.ai_config.has_github_token = !!body.github_token;
      savePagesDB();
    }
    return { ok: true, ai_config: db.ai_config, state: buildPagesSnapshot() };
  }
  if (path === "/api/ai/analyze") {
    const mode = body?.mode || "logs";
    const prompt = String(body?.prompt || "").trim();
    const pending = (db.approvals || []).filter((a) => a.status === "pending").length;
    let reply = `[Pages Preview Diagnostic · ${db.ai_config?.model || "local-agent"}]\n`;
    if (mode === "approvals") {
      reply += `• Pending commit approvals: ${pending}\n• GPL-2.0 Firewall: Active (isolated standalones blocked from cross-merges).\n• Recommendation: Review pending items in Repositories -> Combiner & Approvals.`;
    } else if (mode === "custom" && prompt) {
      reply += `• Query: "${prompt}"\n• Active Preset: ${db.config.active_preset} | Runtime: ${db.config.active_runtime}\n• Note: Connect local Ollama (${db.ai_config?.endpoint || "http://127.0.0.1:11434/v1"}) via Launch-ViceDeck.bat for live LLM inference.`;
    } else {
      reply += `• Log lines inspected: ${(db.logs || []).length}\n• Active Preset: ${db.config.active_preset} | Runtime: ${db.config.active_runtime}\n• Health: Clean — zero critical DXIL/VRAM faults in preview telemetry.`;
    }
    return { ok: true, reply };
  }
  if (path === "/api/ai/agent") {
    const g = String(body?.goal || "").toLowerCase();
    const isAmd = g.includes("amd");
    const steps = [];
    if (g.includes("discover") || g.includes("search")) {
      steps.push({ tool: "discover_repos", title: "Run Discovery Algo across curated mains, MegaForks & PortWatch", args: { query: "", vendor: isAmd ? "amd" : "all", category: "all" }, rationale: "Ranks top-scoring compatible repositories." });
    }
    if (g.includes("update") || g.includes("portwatch") || g.includes("aggregate")) {
      steps.push({ tool: "check_updates", title: "Poll PortWatch & tracked repos for updates", args: {}, rationale: "Detects fresh upstream commits and candidates." });
    }
    if (g.includes("megafork")) {
      const comb = (db.config.tracked_repos || []).filter((r) => r.combinable && r.category !== "main").slice(0, 3).map((r) => r.repo);
      steps.push({ tool: "build_megafork", title: "Preview custom MegaFork stack build", args: { name: "ViceDeck Community MegaFork", base_repo: "Marvisak/VIctory", source_repos: comb, dry_run: true }, rationale: "Audits license firewall compatibility before merging." });
    }
    if (!steps.length) {
      steps.push({ tool: "init_workspace", title: "Initialize portable ./workspace living folders", args: {}, rationale: "Creates overlay, runtimes, saves, and game directories." });
      steps.push({ tool: "select_preset", title: isAmd ? "Activate AMD RDNA3 Speed preset" : "Activate NVIDIA 8GB Speed preset", args: { preset_id: isAmd ? "amd_rdna3_speed" : "nvidia_8gb_speed" }, rationale: "Applies balanced hardware defaults." });
      if (isAmd) steps.push({ tool: "toggle_mod", title: "Enable AMD RDNA Wave64 module", args: { id: "amd_rdna_wave64", enabled: true }, rationale: "Turns on Radeon compute optimizations." });
    }
    return { ok: true, source: "pages-agent", summary: `Generated ${steps.length}-step plan in browser preview.`, steps };
  }
  if (path === "/api/ai/execute-plan") {
    for (const s of (body.steps || [])) {
      if (s.tool === "init_workspace") db.ws_init = true;
      if (s.tool === "select_preset" && s.args?.preset_id) db.config.active_preset = s.args.preset_id;
      if (s.tool === "toggle_mod" && s.args?.id) { const m = db.config.mods.find((x) => x.id === s.args.id); if (m) m.enabled = !!s.args.enabled; }
      if (s.tool === "discover_repos") await mockPagesApi("/api/workshop/discover", "POST", s.args || {});
      if (s.tool === "check_updates") await mockPagesApi("/api/updates/check", "POST", {});
      if (s.tool === "build_megafork") await mockPagesApi("/api/megafork/build", "POST", s.args || {});
      if (s.tool === "install_warehouse_mod") await mockPagesApi("/api/mods/warehouse/install", "POST", s.args || {});
      if (s.tool === "run_preflight") await mockPagesApi("/api/preflight", "GET", null);
    }
    savePagesDB(); return { ok: true, results: (body.steps || []).map((s) => ({ tool: s.tool, ok: true })), state: buildPagesSnapshot() };
  }
  if (path === "/api/dev/prompt-bundle") return { ok: true, markdown: "# ViceDeck Agentic & Telemetry Bundle\nMode: GitHub Pages Interactive Preview\nPreset: " + db.config.active_preset };
  if (path === "/api/config/export") return { ok: true, bundle: { format: "vicedeck-bundle-v1", presets: db.config.presets, mods: db.config.mods, tracked_repos: db.config.tracked_repos } };
  if (path === "/api/config/import") {
    const b = body.bundle || body;
    if (Array.isArray(b.tracked_repos)) db.config.tracked_repos = b.tracked_repos;
    if (Array.isArray(b.mods)) db.config.mods = b.mods;
    savePagesDB(); return { ok: true, state: buildPagesSnapshot() };
  }
  if (path === "/api/agents") {
    const snap = buildPagesSnapshot();
    return { ok: true, agents: snap.agents };
  }
  if (path === "/api/agents/save") {
    const nm = String(body?.name || "").trim();
    if (!nm) return { ok: false, error: "Agent name is required." };
    db.config.agents = db.config.agents || [];
    db.agent_keys = db.agent_keys || {};
    let aid = String(body?.id || "").trim();
    if (!aid) {
      aid = nm.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "") || "agent";
      let uniq = aid, n = 2;
      while (db.config.agents.some((x) => x.id === uniq)) uniq = `${aid}-${n++}`;
      aid = uniq;
    }
    const rec = {
      id: aid,
      name: nm,
      owner_type: body?.owner_type === "friend" ? "friend" : "mine",
      owner_handle: String(body?.owner_handle || "").trim(),
      role: String(body?.role || "custom").trim().toLowerCase(),
      transport: String(body?.transport || (body?.endpoint ? "openai_compat" : "heuristic")).trim().toLowerCase(),
      endpoint: String(body?.endpoint || "").trim(),
      model: String(body?.model || "").trim(),
      system_prompt: String(body?.system_prompt || ""),
      allowed_tools: Array.isArray(body?.allowed_tools) ? body.allowed_tools : [],
      enabled: body?.enabled !== false,
      shareable: !!body?.shareable,
      created_at: new Date().toISOString().slice(0, 10),
    };
    const idx = db.config.agents.findIndex((x) => x.id === aid);
    if (idx >= 0) db.config.agents[idx] = { ...db.config.agents[idx], ...rec };
    else db.config.agents.push(rec);
    if (body?.clear_key) delete db.agent_keys[aid];
    else if (body?.api_key && String(body.api_key).trim()) db.agent_keys[aid] = String(body.api_key).trim();
    savePagesDB();
    const snap = buildPagesSnapshot();
    return { ok: true, agent: sanitizePagesAgent(rec, db.agent_keys), agents: snap.agents, state: snap };
  }
  if (path === "/api/agents/delete") {
    const aid = String(body?.id || "").trim();
    db.config.agents = (db.config.agents || []).filter((x) => x.id !== aid);
    if (db.agent_keys) delete db.agent_keys[aid];
    savePagesDB();
    const snap = buildPagesSnapshot();
    return { ok: true, removed: true, agents: snap.agents, state: snap };
  }
  if (path === "/api/agents/ping") {
    const a = (db.config.agents || []).find((x) => x.id === body?.id);
    if (!a) return { ok: false, status: 404, latency_ms: 0, detail: "Agent not found" };
    if (a.transport === "heuristic") return { ok: true, status: 200, latency_ms: 0, detail: "Built-in offline heuristic ready" };
    if (!a.endpoint) return { ok: false, status: 0, latency_ms: 0, detail: "Agent endpoint is not configured" };
    return { ok: true, status: 200, latency_ms: 14, detail: `Preview reachable (${a.transport})` };
  }
  if (path === "/api/agents/run") {
    const a = (db.config.agents || []).find((x) => x.id === body?.id);
    if (!a) return { ok: false, error: "Selected agent not found." };
    const p = String(body?.prompt || "Run diagnostic check").trim();
    const reply = `[${a.name} | role=${a.role} | mode=${a.transport || "heuristic"} (Pages Preview)]\n• Goal: ${p}\n• Active Preset: ${db.config.active_preset} | Runtime: ${db.config.active_runtime}\n• Directive: ${a.system_prompt || "Standard diagnostic assistant."}\n• Guidance: Preview execution complete; launch locally via Launch-ViceDeck.bat for live LLM/peer network dispatch.`;
    return { ok: true, agent_id: a.id, agent_name: a.name, owner_type: a.owner_type, role: a.role, mode: a.transport || "heuristic", reply, latency_ms: 12 };
  }
  if (path === "/api/agents/import") {
    const card = body?.card && typeof body.card === "object" ? body.card : body;
    const nm = String(card?.name || "").trim();
    if (!nm) return { ok: false, error: "Agent card must include a non-empty 'name'." };
    db.config.agents = db.config.agents || [];
    let base = nm.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "") || "friend-agent";
    let aid = base, n = 2;
    while (db.config.agents.some((x) => x.id === aid)) aid = `${base}-${n++}`;
    const rec = {
      id: aid,
      name: nm,
      owner_type: "friend",
      owner_handle: String(card?.owner_handle || "friend").trim(),
      role: String(card?.role || "custom").trim().toLowerCase(),
      transport: String(card?.transport || (card?.endpoint ? "vicedeck_peer" : "heuristic")).trim().toLowerCase(),
      endpoint: String(card?.endpoint || "").trim(),
      model: String(card?.model || "").trim(),
      system_prompt: String(card?.system_prompt || ""),
      allowed_tools: Array.isArray(card?.allowed_tools) ? card.allowed_tools : [],
      enabled: true,
      shareable: false,
      created_at: new Date().toISOString().slice(0, 10),
    };
    db.config.agents.push(rec);
    savePagesDB();
    const snap = buildPagesSnapshot();
    return { ok: true, agent: sanitizePagesAgent(rec, db.agent_keys), agents: snap.agents, state: snap };
  }
  if (path === "/api/agents/share-peer") {
    const a = (db.config.agents || []).find((x) => x.id === body?.id);
    if (!a) return { ok: false, error: "Agent not found." };
    const rid = body?.room_id || "general-lobby";
    const card = {
      vicedeck_agent_card: 1,
      name: a.name,
      owner_handle: a.owner_handle || db.chat?.handle || "Pilot",
      role: a.role,
      transport: a.transport,
      endpoint: a.endpoint,
      model: a.model,
      system_prompt: a.system_prompt,
      allowed_tools: a.allowed_tools || [],
    };
    (db.chat.messages_by_room[rid] = db.chat.messages_by_room[rid] || []).push({
      id: String(Date.now()),
      author: db.chat?.handle || "PreviewPilot",
      text: `Shared Agent Card [${a.name}] (${a.role}): ${JSON.stringify(card)}`,
      ts: Math.floor(Date.now() / 1000),
    });
    savePagesDB();
    return { ok: true, message: `Shared '${a.name}' card (secret-free) to #${rid}!`, chat: db.chat };
  }
  if (path === "/api/repos/local") {
    return { ok: true, repos: db.local_repos || [] };
  }
  if (path === "/api/repos/save-local") {
    const raw = String(body?.repo || "").trim();
    if (!raw) return { ok: false, error: "Repository slug or URL is required." };
    const norm = raw.includes("://") || raw.startsWith("git@") ? raw : `https://github.com/${raw.replace(/\.git$/i, "")}.git`;
    const slug = (norm.split("/").pop() || "repo").replace(/\.git$/i, "").replace(/[^A-Za-z0-9._-]+/g, "-") || "repo";
    db.local_repos = db.local_repos || [];
    let existing = db.local_repos.find((x) => x.slug.toLowerCase() === slug.toLowerCase());
    const action = existing ? "updated" : "cloned";
    if (!existing) {
      existing = {
        slug,
        repo_key: `local:${slug}`,
        name: slug,
        path: `./workspace/repos/${slug}`,
        branch: body?.branch || "main",
        dirty_count: 0,
        last_commit: `a1b2c3d Synced ${raw} (Today)`,
        remotes: [{ name: "origin", url: norm }],
        origin_url: norm,
        size_mb: 3.6,
      };
      db.local_repos.unshift(existing);
    } else {
      existing.last_commit = `f4e5d6c Pulled latest ${raw} (Today)`;
    }
    db.git[`local:${slug}`] = db.git[`local:${slug}`] || {
      label: slug,
      branch: existing.branch,
      dirty_count: 0,
      remotes: ["origin"],
      origin_url: norm,
      status_lines: [],
      commits: [existing.last_commit],
    };
    db.logs.push(`[repos] ${action === "cloned" ? "Cloned" : "Updated"} '${slug}' into ./workspace/repos/${slug} (preview).`);
    savePagesDB();
    return { ok: true, action, slug, repo_key: `local:${slug}`, repo: existing, repos: db.local_repos, message: `Preview: ${action} '${slug}' in ./workspace/repos/.`, state: buildPagesSnapshot() };
  }
  if (path === "/api/repos/init-local") {
    const nm = String(body?.name || "").trim();
    if (!nm) return { ok: false, error: "Repository name is required." };
    const slug = nm.replace(/\s+/g, "-").replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "") || "new-repo";
    db.local_repos = db.local_repos || [];
    if (db.local_repos.some((x) => x.slug.toLowerCase() === slug.toLowerCase())) {
      return { ok: false, error: `Repository '${slug}' already exists.` };
    }
    const remUrl = String(body?.remote_url || "").trim();
    const normRem = remUrl ? (remUrl.includes("://") || remUrl.startsWith("git@") ? remUrl : `https://github.com/${remUrl.replace(/\.git$/i, "")}.git`) : "";
    const entry = {
      slug,
      repo_key: `local:${slug}`,
      name: slug,
      path: `./workspace/repos/${slug}`,
      branch: body?.default_branch || "main",
      dirty_count: 0,
      last_commit: "0001a2b Initial repository setup (Today)",
      remotes: normRem ? [{ name: "origin", url: normRem }] : [],
      origin_url: normRem,
      size_mb: 0.1,
    };
    db.local_repos.unshift(entry);
    db.git[`local:${slug}`] = {
      label: slug,
      branch: entry.branch,
      dirty_count: 0,
      remotes: normRem ? ["origin"] : [],
      origin_url: normRem,
      status_lines: [],
      commits: [entry.last_commit],
    };
    db.logs.push(`[repos] Initialized local repository '${slug}' (preview).`);
    savePagesDB();
    return { ok: true, slug, repo_key: `local:${slug}`, repo: entry, repos: db.local_repos, message: `Initialized local repository '${slug}'.`, state: buildPagesSnapshot() };
  }
  if (path === "/api/repos/git-remote") {
    const repoKey = String(body?.repo || "launcher");
    const rname = String(body?.remote_name || "origin").trim() || "origin";
    const rurl = String(body?.remote_url || "").trim();
    if (!rurl) return { ok: false, error: "Remote URL is required." };
    const norm = rurl.includes("://") || rurl.startsWith("git@") ? rurl : `https://github.com/${rurl.replace(/\.git$/i, "")}.git`;
    if (repoKey.startsWith("local:")) {
      const lr = (db.local_repos || []).find((x) => x.slug === repoKey.slice(6));
      if (lr) {
        lr.remotes = (lr.remotes || []).filter((x) => x.name !== rname).concat([{ name: rname, url: norm }]);
        if (rname === "origin") lr.origin_url = norm;
      }
    }
    if (db.git && db.git[repoKey]) {
      if (!db.git[repoKey].remotes.includes(rname)) db.git[repoKey].remotes.push(rname);
      if (rname === "origin") db.git[repoKey].origin_url = norm;
    }
    savePagesDB();
    return { ok: true, remote: rname, url: norm, message: `Remote '${rname}' set to ${norm} (preview).`, state: buildPagesSnapshot() };
  }
  if (path === "/api/repos/git-pull") {
    const repoKey = String(body?.repo || "launcher");
    const rem = String(body?.remote || "origin").trim() || "origin";
    db.logs.push(`[git] Simulated pull for ${repoKey} from ${rem}.`);
    savePagesDB();
    return { ok: true, remote: rem, branch: "main", message: `Preview simulation: pulled latest from '${rem}' into ${repoKey}.`, state: buildPagesSnapshot() };
  }
  if (path.startsWith("/api/repos/export-zip")) {
    const slug = String(body?.slug || "repo").trim();
    const lr = (db.local_repos || []).find((x) => x.slug === slug);
    return { ok: true, preview: true, slug, filename: `${slug}-preview.json`, repo: lr || { slug }, message: `Exported preview manifest for '${slug}' (run locally for full ZIP archive).` };
  }
  if (path === "/api/customize") {
    const cur = db.config.ui_customization || defaultStaticConfig().ui_customization;
    const next = { ...cur, ...(body || {}) };
    if (body?.edition_name) db.config.edition_name = String(body.edition_name).trim();
    db.config.ui_customization = next;
    savePagesDB();
    return { ok: true, ui_customization: next, state: buildPagesSnapshot() };
  }
  if (path === "/api/bench/overview") return { ok: true, method: "VD-Bench-1", durations: [60, 120, 180, 300], running: null, total: 2,
    learned: { runtime_id: db.config.active_runtime, best: { preset: db.config.active_preset || "nvidia_8gb_speed", why: "1 benchmark(s), 1 session(s) on this GPU: 41.3 fps avg, 28.9 1% low (preview data)" } },
    history: [{ kind: "bench", at: "preview", runtime_id: db.config.active_runtime, preset: db.config.active_preset, summary: { valid: true, avg_fps: 41.3, low1_fps: 28.9, freezes: 0, duration_s: 180 } },
      { kind: "session", at: "preview", runtime_id: db.config.active_runtime, preset: db.config.active_preset, summary: { valid: true, avg_fps: 39.8, low1_fps: 25.1, freezes: 1, duration_s: 642 } },
      { kind: "runtime_bench", at: "preview", runtime_id: db.config.active_runtime, preset: db.config.active_preset, summary: { valid: true, method: "KLBF BM-v1", stamp: "CERTIFIED", avg_fps: 44.0, low1_fps: 30.2, freezes: 0, duration_s: 300 } }],
    runtime_bench: { available: true, kind: "klbf_bm_v1", label: "KLBF Lab BM-v1 (fixed 5:00 scene, input locked)", note: "Preview: in the launcher this starts the runtime in its own benchmark mode and reads the result file it writes.", source: "docs/klbf/BENCH-BM-V1.md" } };
  if (path === "/api/bench/start" || path === "/api/bench/cancel" || path === "/api/bench/runtime-start") return pagesNeedsLauncher("Benchmarks");
  if (path.startsWith("/api/ui/background/")) return pagesNeedsLauncher("Using your own background image");
  if (path === "/api/prebuild/status") return { ok: true, supported: true, running: false, skipped: ["39f0e9aeb156a61c"], state: { status: "done", completed_at: "preview", attempts: [{}, {}], progress: [4800, 4800] } };
  if (path === "/api/prebuild/clear-skips") return pagesNeedsLauncher("Clearing the skip list");
  if (path.startsWith("/api/local/")) {
    // Browser preview: show what detection looks like; adding needs the local launcher.
    const sample = { ok: true, path: (body && body.path) || "C:\\Users\\you\\Downloads\\klbf-lab", name: "klbf-lab", kind: "runtime", family: "victory", flavor: "victory", confidence: 95,
      evidence: ["has apps/victory (VIctory crate layout)", "Cargo package named 'victory'", "Cargo workspace", "1 runtime exe(s) already built"], warnings: [],
      git: { slug: "PastiiJay/klbf-lab", branch: "stable-amd", head: "preview" }, license: "GPL-3.0-or-later", exe_candidates: ["target/release/victory.exe"], build_cmd: ["cargo", "build", "--locked", "--release"] };
    if (path === "/api/local/sources") return { ok: true, sources: [] };
    if (path === "/api/local/inspect") return sample;
    if (path === "/api/local/discover") return { ok: true, roots: [], found: [{ ...sample, exe_found: true, already_added: false, upstream: "PastiiJay/klbf-lab" }], message: "Preview: example of a repo ViceDeck would find on your PC." };
    return pagesNeedsLauncher("Adding local repos and files");
  }
  if (path === "/api/dialog/pick-file" || path === "/api/dialog/pick-folder") {
    return { ok: false, error: "Native OS file dialogs require running `Launch-ViceDeck.bat` locally; type a path directly or upload a file in browser preview." };
  }
  if (path === "/api/health") return { ok: true, preview: true };
  if (path === "/api/jobs/cancel") return { ok: false, error: "No background job is running in the preview." };
  return pagesNeedsLauncher("");
}

// The backend issues a per-boot HttpOnly session cookie when it serves index.html. After a backend
// restart the old cookie is rejected (401); reload once to pick up the new one (rate-limited to avoid loops).
function handleSessionExpired() {
  let last = 0;
  try { last = Number(sessionStorage.getItem("vd_session_reload_ts") || 0); } catch (_) {}
  if (Date.now() - last < 15000) return false;
  try { sessionStorage.setItem("vd_session_reload_ts", String(Date.now())); } catch (_) {}
  location.reload();
  return true;
}

async function api(path, method = "GET", body = null) {
  if (PAGES_MODE) return mockPagesApi(path, method, body);
  const opts = { method, credentials: "same-origin", headers: {} };
  if (method !== "GET") {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body ?? {});
  }
  try {
    const res = await fetch(path, opts);
    if (res.status === 401) handleSessionExpired();
    const ctype = res.headers.get("Content-Type") || "";
    if (!ctype.includes("application/json")) return { ok: false, error: `HTTP ${res.status}` };
    return await res.json();
  } catch (err) {
    return { ok: false, error: err?.message || "Connection interrupted" };
  }
}

function fmtTime(sec) {
  const s = Math.max(0, Number(sec || 0));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

function getViewportRectPayload() {
  const vp = $("devGameViewport");
  if (!vp) return null;
  const r = vp.getBoundingClientRect();
  if (r.width < 120 || r.height < 80) return null;
  const dpr = window.devicePixelRatio || 1;
  return {
    left: r.left, top: r.top, width: r.width, height: r.height, dpr,
    client_x: Math.round(r.left * dpr), client_y: Math.round(r.top * dpr),
    x: Math.round((window.screenX + r.left) * dpr), y: Math.round((window.screenY + r.top) * dpr),
    w: Math.round(r.width * dpr), h: Math.round(r.height * dpr),
  };
}

function switchTab(tabId) {
  document.querySelectorAll(".nav-item[data-tab]").forEach((el) => el.classList.toggle("active", el.dataset.tab === tabId));
  document.querySelectorAll(".tab-pane").forEach((el) => el.classList.toggle("active", el.id === `tab-${tabId}`));
  document.querySelector(".stage")?.classList.toggle("flush-stage", tabId === "messages");
  document.querySelector(".stage")?.classList.toggle("home-stage", tabId === "home");
  document.querySelector(".main-col")?.classList.toggle("topbar-min", tabId !== "home");
  if (!PAGES_MODE) {
    if (tabId === "dev") { loadRsiRuns(); loadGitDetails(); api("/api/dev/embed-visibility", "POST", { visible: true }); }
    else api("/api/dev/embed-visibility", "POST", { visible: false });
  } else if (tabId === "dev") { loadGitDetails(); }
  if (tabId === "repositories") { loadApprovals(); loadUpdatesStatus(); renderMegaForkStudio(); }
  if (tabId === "messages") { CHAT_UNREAD = 0; renderChatUnread(); renderChatAll(); }
  syncLiveFramePolling();
}

function switchRepoSubTab(subId) {
  document.querySelectorAll("#repoSubTabs .seg-btn[data-reposub]").forEach((el) => el.classList.toggle("active", el.dataset.reposub === subId));
  document.querySelectorAll(".repo-subpane").forEach((el) => el.classList.toggle("active", el.id === `reposub-${subId}`));
  if (subId === "updates") loadUpdatesStatus();
  if (subId === "megafork") renderMegaForkStudio();
  if (subId === "discover" && !DISCOVER_RESULTS.length) runDiscoverAlgo();
}

function switchDevSubTab(subId) {
  document.querySelectorAll("#devSubTabs .seg-btn[data-devsub]").forEach((el) => el.classList.toggle("active", el.dataset.devsub === subId));
  document.querySelectorAll(".dev-subpane").forEach((el) => el.classList.toggle("active", el.id === `devsub-${subId}`));
  if (subId === "rsi") loadRsiRuns();
  if (subId === "git") loadGitDetails();
  syncLiveFramePolling();
}

function renderDevViewportNote() {
  const t = $("devVpTitle"), n = $("devVpNote");
  if (!t || !n) return;
  const running = STATE?.status === "RUNNING";
  if (!running) { t.textContent = "Play inside ViceDeck"; n.innerHTML = "<strong>Open Inside ViceDeck</strong> starts the game in this box, next to its live log. Click the game to play; <strong>Pop Out</strong> gives it its own window."; return; }
  if (STATE?.embedded_in_launcher) { t.textContent = "The game is here"; n.textContent = "If this box stays empty, press Pop Out and tell us: some engines can't draw inside another window."; return; }
  t.textContent = "The game is in its own window";
  n.innerHTML = "<strong>Embed Native</strong> puts it in this box. Until then a preview shows here when Windows lets ViceDeck capture it.";
}

function syncLiveFramePolling() {
  renderDevViewportNote();
  const devOpen = $("tab-dev")?.classList.contains("active") && $("devsub-viewport")?.classList.contains("active");
  const running = STATE?.status === "RUNNING";
  if (!PAGES_MODE && devOpen && running && !STATE?.embedded_in_launcher) {
    if (!LIVE_FRAME_ACTIVE) {
      LIVE_FRAME_ACTIVE = true;
      const scheduleNext = (delay) => { if (LIVE_FRAME_ACTIVE) LIVE_FRAME_TIMER = setTimeout(tick, delay); };
      const tick = () => {
        if (!LIVE_FRAME_ACTIVE) return;
        const img = $("devLiveImg");
        if (!img) return scheduleNext(900);
        const probe = new Image();
        let settled = false;
        const done = (ok) => {
          if (settled) return; settled = true;
          if (ok && LIVE_FRAME_ACTIVE) { img.src = probe.src; img.classList.remove("hidden"); $("devVpPlaceholder")?.classList.add("hidden"); }
          scheduleNext(850);
        };
        probe.onload = () => done(true); probe.onerror = () => done(false);
        probe.src = `/api/dev/live-frame?t=${Date.now()}`;
      };
      scheduleNext(450);
    }
  } else {
    LIVE_FRAME_ACTIVE = false;
    if (LIVE_FRAME_TIMER) { clearTimeout(LIVE_FRAME_TIMER); LIVE_FRAME_TIMER = null; }
    if (!running) { $("devLiveImg")?.classList.add("hidden"); $("devVpPlaceholder")?.classList.remove("hidden"); }
  }
}

function renderStatusControls(status, hw, tel) {
  if (!hw || !tel) return;
  const vramUsed = (hw.vram_used_mb / 1024).toFixed(1);
  const vramTot = Math.max(1, Math.round(hw.vram_total_mb / 1024));
  // Show VRAM only when it was measured; a guessed "0.0/8 GB" reads like a real reading.
  const vramMeasured = Number(hw.vram_total_mb || 0) > 0 && hw.gpu_name && !/unknown|not detected/i.test(String(hw.gpu_name));
  $("hwStatLine").textContent = `${vramMeasured ? `VRAM ${vramUsed}/${vramTot} GB` : "VRAM not detected"} · RAM ${hw.ram_used_gb}/${hw.ram_total_gb} GB`;
  if ($("trayDot")) $("trayDot").className = `tray-dot ${STATE?.tray_active ? "on" : ""}`;

  const dm = STATE?.config?.display_mode || "windowed";
  const ws = STATE?.config?.window_size || DEFAULT_WINDOW_SIZE;
  const modeMap = { windowed: `${ws} Windowed`, borderless: "Borderless Window", fullscreen: "Fullscreen", dev_docked: "In Dev Window" };
  const winTxt = modeMap[dm] || `${ws} Windowed`;
  $("sideModeText").textContent = `${winTxt} · ${tel.fps > 0 ? `${tel.fps.toFixed(1)} FPS` : "-- FPS"}`;

  const rtInfo = STATE?.active_runtime_info;
  if (rtInfo) $("sideRuntimeText").textContent = rtInfo.name.split(" (")[0];

  const running = status === "RUNNING";
  const building = status === "BUILDING";
  $("footerPlayBtn").classList.toggle("hidden", running);
  $("footerRunWrap").classList.toggle("hidden", !running);
  $("devLaunchInsideBtn").classList.toggle("hidden", running);
  $("vhudStopBtn").classList.toggle("hidden", !running);
  $("sideCancelJobBtn")?.classList.toggle("hidden", !building);

  if (running) {
    $("sideStatusDot").className = "status-dot running";
    // Say only what the process watcher really sees: no "Playing" while the game shows nothing.
    const w = String(tel.watch || "");
    let liveTxt = `Playing... ${fmtTime(tel.uptime_s)}`;
    if (/^frozen/.test(w)) liveTxt = `Not responding (${w.replace(/^frozen:\s*/, "")})`;
    else if (/^(stuck|failed|black screen)/.test(w)) liveTxt = w.charAt(0).toUpperCase() + w.slice(1);
    else if (/^compiling/.test(w)) liveTxt = `Starting: ${w}`;
    else if (!tel.window_rect && !tel.has_window && !(tel.fps > 0) && (!w || w === "starting")) liveTxt = `Starting... ${fmtTime(tel.uptime_s)}`;
    const bad = /^(frozen|stuck|failed|black)/.test(w);
    $("sideStatusBadge").textContent = bad ? "STUCK" : "LIVE";
    $("sideStatusBadge").className = `status-badge ${bad ? "setup" : "running"}`;
    $("sideStatusText").textContent = liveTxt;
    $("footerPlayingText").textContent = liveTxt;
    $("footerPlayingBtn").title = liveTxt;
  } else if (building) {
    $("sideStatusBadge").textContent = "BUILD"; $("sideStatusBadge").className = "status-badge";
    $("sideStatusDot").className = "status-dot building";
    $("sideStatusText").textContent = STATE?.job_kind || "Working";
  } else {
    // Ready only when PLAY can actually work (game exe + runtime exe), not just because nothing is running.
    const pr = STATE?.play_ready;
    const left = pr && !pr.ready ? (pr.missing || []).length : 0;
    $("sideStatusBadge").textContent = left ? "SETUP" : "READY";
    $("sideStatusBadge").className = `status-badge ${left ? "setup" : "ready"}`;
    $("sideStatusDot").className = `status-dot ${left ? "building" : "ready"}`;
    $("sideStatusText").textContent = left ? `${pr.missing[0].label} first` : "Idle";
  }
  renderPlayReadiness();
  renderNativeTruth();
  window.vdSessions?.render();
  $("hudFps").textContent = tel.fps > 0 ? tel.fps.toFixed(1) : "--";
  $("hudMs").textContent = tel.ms > 0 ? `${tel.ms.toFixed(1)} ms · ${tel.draws || 0}d` : "-- ms";
  $("hudWin").textContent = tel.window_rect ? `${tel.window_rect.w}×${tel.window_rect.h}` : winTxt;
  $("hudUptime").textContent = fmtTime(tel.uptime_s);
  syncLiveFramePolling();
}

// Controls that only feed ViceDeck's preset launch (Custom mode). In native mode the runtime's own settings
// apply and these have no effect, so they are dimmed with a reason instead of pretending to work.
const CUSTOM_ONLY_FIELDS = ["settingPreset", "settingConsole", "settingShaderBackend", "settingDlssFsr", "settingRaytracing", "settingFpsCap",
  "settingTexPoolMb", "settingWindowSize", "settingDisplayMode", "settingProcessPriority", "settingAsyncCompute", "settingLowLatency",
  "settingSmoothMotion", "settingAutoEnter", "settingPinPCores"];
const NATIVE_TIP = "Native launch: the runtime's own settings apply, so this has no effect. Switch the launch mode to Custom in Settings > Graphics & Launch to use it.";
// A runtime that starts only from its own launcher (KLBF Lab): no Custom mode to switch to, so say where to set it.
function nativeTip() {
  const own = STATE?.active_handoff;
  return own ? `${own} starts only from its own launcher, so this has no effect. Set it in ${own}'s launcher.` : NATIVE_TIP;
}
function renderNativeTruth() {
  const native = STATE?.active_launch_mode === "native";
  CUSTOM_ONLY_FIELDS.forEach((id) => {
    const lab = $(id)?.closest("label");
    if (!lab) return;
    lab.classList.toggle("custom-only-off", native);
    if (native) lab.title = nativeTip(); else lab.removeAttribute("title");
  });
  // PROFILE stays usable in native mode (pick, save, or switch to ViceDeck settings so it applies); its label says it is not applied.
  const profField = $("footerProfileSelect")?.closest(".footer-stack-field");
  if (profField) {
    profField.classList.toggle("native-dim", native);
    profField.title = native ? (STATE?.active_handoff ? `${STATE.active_handoff} starts only from its own launcher, so your profile isn't applied. Pick settings in its launcher.` : "The game engine is using its own tuned settings, so your profile isn't applied. PROFILE > Use profiles at launch switches that.") : "";
    const lbl = profField.querySelector(".footer-lbl");
    if (lbl) lbl.textContent = native ? "PROFILE · ENGINE DEFAULTS" : "PROFILE";
    $("footerProfileSelect").disabled = false;
  }
  [["footerWindowSelect", "WINDOW MODE"]].forEach(([id, base]) => {
    const field = $(id)?.closest(".footer-stack-field");
    if (!field) return;
    field.classList.toggle("native-dim", native);
    field.title = native ? nativeTip() : "";
    // In native mode the runtime ignores this setting, so the control is disabled rather than left as a placebo.
    const sel = $(id); if (sel) sel.disabled = native;
    const lbl = field.querySelector(".footer-lbl");
    if (lbl) lbl.textContent = native ? `${base} · SET BY ENGINE` : base;
  });
  const chip = $("quickModsNativeChip");
  if (chip) chip.classList.toggle("hidden", !native);
}

// Compatibility verdict from your own sessions and benchmarks on this GPU (STATE.compat, app/runtime_bench.py).
function compatBadge(rid) {
  const v = (typeof STATE !== "undefined" && STATE?.compat?.[rid]) || null;
  if (!v || v.verdict === "untested") return `<span class="compat-pill compat-untested" title="No sessions with this runtime on this PC yet">Not tried</span>`;
  return `<span class="compat-pill compat-${esc(v.verdict)}" title="${esc(v.why || "")}">${esc(v.label)}</span>`;
}
window.vdCompatBadge = compatBadge;

function renderPlayReadiness() {
  const btn = $("footerPlayBtn");
  if (!btn) return;
  const pr = STATE?.play_ready;
  const left = pr && !pr.ready ? (pr.missing || []).length : 0;
  btn.classList.toggle("play-setup", !!left);
  const label = btn.querySelector("span");
  if (label) label.textContent = left ? `Finish setup · ${left} left` : "PLAY";
  btn.title = left ? (pr.missing || []).map((m) => m.label).join(", ") : "";
}

function renderUpdatesPill() {
  const pill = $("updatesPillBtn");
  if (!pill) return;
  const cnt = UPDATES_STATE ? (UPDATES_STATE.new_count ?? (UPDATES_STATE.updates || []).filter((u) => u.status === "new").length) : (STATE?.updates_count || 0);
  pill.textContent = cnt > 0 ? `🔔 ${cnt} Update${cnt === 1 ? "" : "s"}` : "🔔 0 Updates";
  pill.classList.toggle("hot", cnt > 0);
}

function renderAutoUpdateBanner(updOverride = null) {
  const upd = updOverride || STATE?.launcher_update || LAUNCHER_UPD_INFO;
  if (window.VDUpdate) return window.VDUpdate.renderCheck(upd); // ui/update-flow.js owns the update UI
  const avail = !!upd?.update_available;
  const btn = $("restartUpdateBtn");
  if (btn) {
    btn.classList.toggle("has-update", avail);
    btn.classList.toggle("hot", avail);
    btn.textContent = avail ? "↻ Update Ready" : "↻ Update";
  }
  const banner = $("autoUpdateBanner");
  if (!banner) return;
  if (!avail || AUTO_UPDATE_BANNER_DISMISSED) {
    banner.classList.add("hidden");
    return;
  }
  const ref = String(upd.branch || upd.tag || "main");
  const sha = String(upd.remote_sha || "").slice(0, 10);
  const subj = String(upd.remote_subject || "New upstream commit ready to pull");
  const textEl = $("autoUpdateBannerText");
  if (textEl) {
    textEl.innerHTML = `<strong>${esc(ref)}</strong>${sha ? ` <code class="commit-sha">${esc(sha)}</code>` : ""} — ${esc(subj)}`;
  }
  banner.classList.remove("hidden");
}

function safeHexColor(val, fallback) {
  const s = String(val || "").trim();
  return /^#[0-9a-f]{3,8}$/i.test(s) ? s : fallback;
}

function applyUserCustomization(cfg) {
  const uc = cfg?.ui_customization || (cfg && cfg.accent_primary ? cfg : {}) || {};
  const primary = safeHexColor(uc.accent_primary, "#e85d99");
  const secondary = safeHexColor(uc.accent_secondary, "#7b5cf6");
  const scalePct = Math.min(120, Math.max(85, Number(uc.font_scale || 100)));
  document.documentElement.style.setProperty("--vice-accent-1", primary);
  document.documentElement.style.setProperty("--vice-accent-2", secondary);
  document.documentElement.style.setProperty("--ui-font-scale", (scalePct / 100).toFixed(2));
  document.body.classList.toggle("density-compact", uc.density === "compact");

  const hiddenTabs = new Set(Array.isArray(uc.hidden_tabs) ? uc.hidden_tabs : []);
  ["mods", "repositories", "messages", "dev", "news", "guide"].forEach((tab) => {
    const navBtn = document.querySelector(`.nav-item[data-tab="${tab}"]`);
    if (navBtn) navBtn.classList.toggle("hidden", hiddenTabs.has(tab));
  });

  const kickerEl = $("heroKickerText");
  if (kickerEl) kickerEl.textContent = String(uc.hero_kicker || "MIAMI SIMULATOR · AMD + NVIDIA");

  const taglineEl = $("heroCustomTagline");
  if (taglineEl) {
    const tg = String(uc.hero_tagline || "").trim();
    taglineEl.textContent = tg;
    taglineEl.classList.toggle("hidden", !tg);
  }

  const ed = String(uc.edition_name || cfg?.edition_name || STATE?.config?.edition_name || "ViceDeck").trim();
  const edBadge = $("editionBadge");
  if (edBadge) {
    edBadge.textContent = ed;
    edBadge.classList.toggle("hidden", !ed || ed.toLowerCase() === "vicedeck");
  }

  const scBox = $("homeCustomShortcuts");
  if (scBox) {
    const shortcuts = Array.isArray(uc.custom_shortcuts) ? uc.custom_shortcuts : [];
    scBox.innerHTML = "";
    shortcuts.forEach((sc) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "home-shortcut-chip";
      const iconHtml = sc.icon && !String(sc.label || "").trim().startsWith(sc.icon) ? `<span>${esc(sc.icon)}</span>` : "";
      chip.innerHTML = `${iconHtml}<span>${esc(sc.label || sc.action || "Shortcut")}</span>`;
      chip.addEventListener("click", () => {
        $("homeMoreMenu")?.removeAttribute("open");
        const act = String(sc.action || "tab:home");
        if (act.startsWith("devsub:")) {
          switchTab("dev");
          switchDevSubTab(act.slice(7));
        } else if (act.startsWith("reposub:")) {
          switchTab("repositories");
          switchRepoSubTab(act.slice(8));
        } else if (act.startsWith("tab:")) {
          switchTab(act.slice(4));
        }
      });
      scBox.appendChild(chip);
    });
  }
}

function runHomeShortcut(act) {
  if (act.startsWith("devsub:")) { switchTab("dev"); switchDevSubTab(act.slice(7)); }
  else if (act.startsWith("reposub:")) { switchTab("repositories"); switchRepoSubTab(act.slice(8)); }
  else if (act.startsWith("tab:")) switchTab(act.slice(4));
}

function renderCustomizeSettings() {
  if (!STATE?.config) return;
  const cfg = STATE.config;
  const uc = cfg.ui_customization || {};
  const preset = uc.theme_preset || "vice_neon";
  document.querySelectorAll("#themeSwatchGrid .theme-swatch").forEach((b) => {
    b.classList.toggle("active", b.dataset.themePreset === preset);
  });
  if ($("custAccentPrimary")) $("custAccentPrimary").value = safeHexColor(uc.accent_primary, "#e85d99");
  if ($("custAccentSecondary")) $("custAccentSecondary").value = safeHexColor(uc.accent_secondary, "#7b5cf6");
  if ($("custDensitySelect")) $("custDensitySelect").value = uc.density || "comfortable";
  const scale = Math.min(120, Math.max(85, Number(uc.font_scale || 100)));
  if ($("custFontScaleRange")) $("custFontScaleRange").value = String(scale);
  if ($("custFontScaleVal")) $("custFontScaleVal").textContent = `${scale}%`;
  if ($("custEditionName") && document.activeElement !== $("custEditionName")) {
    $("custEditionName").value = uc.edition_name || cfg.edition_name || "ViceDeck";
  }
  if ($("custHeroKicker") && document.activeElement !== $("custHeroKicker")) {
    $("custHeroKicker").value = uc.hero_kicker || "MIAMI SIMULATOR · AMD + NVIDIA";
  }
  if ($("custHeroTagline") && document.activeElement !== $("custHeroTagline")) {
    $("custHeroTagline").value = uc.hero_tagline || "";
  }
  const hiddenSet = new Set(Array.isArray(uc.hidden_tabs) ? uc.hidden_tabs : []);
  document.querySelectorAll("#custTabVisGrid input[data-cust-tab]").forEach((chk) => {
    chk.checked = !hiddenSet.has(chk.dataset.custTab);
  });
  if (!Array.isArray(CUST_SHORTCUTS_DRAFT)) {
    CUST_SHORTCUTS_DRAFT = Array.isArray(uc.custom_shortcuts) ? uc.custom_shortcuts.map((x) => ({ ...x })) : [];
  }
  renderCustomizeShortcutsList();
}

function renderCustomizeShortcutsList() {
  const box = $("custShortcutsList");
  if (!box) return;
  const list = Array.isArray(CUST_SHORTCUTS_DRAFT) ? CUST_SHORTCUTS_DRAFT : [];
  box.innerHTML = "";
  if (!list.length) {
    box.innerHTML = `<span class="muted" style="font-size:11.5px;">No home shortcuts configured yet.</span>`;
    return;
  }
  list.forEach((sc, idx) => {
    const chip = document.createElement("span");
    chip.className = "env-chip";
    chip.innerHTML = `${esc(sc.label || "Shortcut")} <span class="muted">(${esc(sc.action || "")})</span> <button type="button" data-del-shortcut="${Number(idx)}" title="Remove shortcut">×</button>`;
    box.appendChild(chip);
  });
}

function previewLiveCustomization() {
  const hiddenTabs = [];
  document.querySelectorAll("#custTabVisGrid input[data-cust-tab]").forEach((chk) => {
    if (!chk.checked) hiddenTabs.push(chk.dataset.custTab);
  });
  const activeSwatch = document.querySelector("#themeSwatchGrid .theme-swatch.active");
  const draft = {
    theme_preset: activeSwatch?.dataset.themePreset || "vice_neon",
    accent_primary: $("custAccentPrimary")?.value || "#e85d99",
    accent_secondary: $("custAccentSecondary")?.value || "#7b5cf6",
    density: $("custDensitySelect")?.value || "comfortable",
    font_scale: Number($("custFontScaleRange")?.value || 100),
    edition_name: $("custEditionName")?.value || "ViceDeck",
    hero_kicker: $("custHeroKicker")?.value || "",
    hero_tagline: $("custHeroTagline")?.value || "",
    hidden_tabs: hiddenTabs,
    custom_shortcuts: Array.isArray(CUST_SHORTCUTS_DRAFT) ? CUST_SHORTCUTS_DRAFT : [],
  };
  applyUserCustomization(draft);
  return draft;
}

function renderTopHeroAndFooter() {
  const cfg = STATE.config;
  $("devModePill").classList.toggle("hidden", PAGES_MODE || !STATE.dev_mode);
  $("pagesModePill")?.classList.toggle("hidden", !PAGES_MODE);
  $("pagesDownloadTopBtn")?.classList.toggle("hidden", !PAGES_MODE);
  $("pagesDownloadHeroBtn")?.classList.toggle("hidden", !PAGES_MODE);
  const ed = String(cfg.edition_name || "ViceDeck").trim();
  const edBadge = $("editionBadge");
  if (edBadge) {
    edBadge.textContent = ed;
    edBadge.classList.toggle("hidden", !ed || ed.toLowerCase() === "vicedeck");
  }
  renderUpdatesPill();

  const dm = cfg.display_mode || (cfg.fullscreen ? "fullscreen" : "windowed");
  const ws = cfg.window_size || DEFAULT_WINDOW_SIZE;
  $("footerWindowSelect").value = dm === "fullscreen" ? "fullscreen:1920x1080" : dm === "borderless" ? "borderless:1280x720" : dm === "dev_docked" ? "dev_docked:800x450" : `windowed:${ws}`;

  const rtInfo = STATE.active_runtime_info;
  const presetInfo = cfg.presets[cfg.active_preset];
  const heroSetting = STATE?.active_launch_mode === "native" ? "Engine's own settings" : (presetInfo ? presetInfo.label : "NVIDIA 8GB Speed");
  $("heroStackSubtitle").textContent = `${rtInfo ? rtInfo.name : "NVIDIA 8GB Stack"} · ${heroSetting}`;

  // TITLE: the games PLAY can start, plus ways to add one. Picking a title switches the exe PLAY launches.
  const gSel = $("footerGameSelect"); gSel.innerHTML = "";
  // GAME FILES: no game yet -> one "Add game files" button. Otherwise the chosen .exe by file name.
  const gameReady = !!STATE?.play_ready && !(STATE.play_ready.missing || []).some((m) => m.id === "game_exe");
  const exeName = (p) => String(p || "").split(/[\\/]/).pop();
  const games = (cfg.games || []).filter((g) => g.exe && !/^\.?[\\/]?workspace[\\/]miami-simulator[\\/]/i.test(g.exe));
  const addBtn = $("footerAddGameBtn");
  gSel.classList.toggle("hidden", !gameReady || !games.length);
  addBtn?.classList.toggle("hidden", gameReady && games.length > 0);
  games.forEach((g) => {
    const o = document.createElement("option"); o.value = g.id;
    o.textContent = exeName(g.exe);
    o.title = g.exe;
    if (g.id === cfg.active_game) o.selected = true;
    gSel.appendChild(o);
  });
  addMenuActions(gSel, [["__add_game", "+ Add or change game files..."]]);

  // PROFILE: the presets, plus save-as and manage.
  const pSel = $("footerProfileSelect"); pSel.innerHTML = "";
  Object.entries(cfg.presets || {}).forEach(([pid, p]) => {
    const o = document.createElement("option"); o.value = pid; o.textContent = String(p.label || pid).split(" (")[0];
    o.title = p.description || p.label || pid;
    if (pid === cfg.active_preset) o.selected = true;
    pSel.appendChild(o);
  });
  const profActions = [["__save_profile", "+ Save as new profile..."], ["__manage_profiles", "Manage profiles in Settings..."]];
  if (STATE?.active_launch_mode === "native" && !STATE?.active_handoff) profActions.unshift(["__use_profiles", "Use my profile at launch instead of engine defaults"]);
  addMenuActions(pSel, profActions);

  // Multiplayer only does something when the runtime reads ViceDeck's multiplayer settings.
  const mpBtn = document.querySelector('#footerPlayModeSeg .seg-btn[data-playmode="multiplayer"]');
  if (mpBtn) {
    const reach = STATE?.mp_reach;
    mpBtn.disabled = reach === false && cfg.play_mode !== "multiplayer";
    mpBtn.title = reach === false
      ? "Your runtime does not read ViceDeck's multiplayer settings (or the launch mode is native), so Multiplayer would do nothing. No public runtime supports co-op yet."
      : reach === null ? "ViceDeck does not know whether this runtime reads its multiplayer settings. They are passed on and staged as files; test it." : "Passes ViceDeck's multiplayer settings to the runtime.";
  }

  const pm = cfg.play_mode || "single_player";
  document.querySelectorAll("#footerPlayModeSeg .seg-btn[data-playmode]").forEach((b) => b.classList.toggle("active", b.dataset.playmode === pm));
}

function renderFeedSlide() {
  if (!FEED_ITEMS.length) return;
  FEED_IDX = ((FEED_IDX % FEED_ITEMS.length) + FEED_ITEMS.length) % FEED_ITEMS.length;
  const item = FEED_ITEMS[FEED_IDX];
  $("feedCatBadge").textContent = item.category || "PULSE";
  $("feedSourceAge").textContent = [item.source, item.age].filter(Boolean).join(" · ");
  $("feedTitle").textContent = item.title || "";
  $("feedDesc").textContent = item.body || "";
  renderFeedThumb(item);
  const actBtn = $("feedActionBtn");
  actBtn.textContent = item.cta || "Inspect →";
  actBtn.dataset.actionTab = item.action_tab || "guide";
  const bars = $("feedBars"); bars.innerHTML = "";
  FEED_ITEMS.forEach((_, idx) => {
    const b = document.createElement("div");
    b.className = `feed24-bar ${idx === FEED_IDX ? "active" : ""}`;
    b.addEventListener("click", () => { FEED_IDX = idx; renderFeedSlide(); });
    bars.appendChild(b);
  });
}

// Feed thumbnails: the item's own image, a repo's GitHub preview card, a shipped asset, or a family glyph.
const FEED_GLYPHS = [[/UPDATE|PORTWATCH/, "⬆"], [/TELEMETRY|BENCH/, "📈"], [/APPROVAL/, "✓"], [/COMMUNITY|HUB/, "◎"], [/P2P|MESH/, "⇄"], [/AI/, "✦"], [/GUIDE|DOCS/, "📖"], [/PULSE|X /, "✱"], [/MANDY|FEATURED/, "★"]];
function feedThumbFor(item) {
  const cat = String(item.category || "").toUpperCase();
  if (item.thumb && /^(https:\/\/|assets\/)/.test(item.thumb)) return { src: item.thumb, fit: item.thumb_fit || "cover" };
  if (item.repo && /^[\w.-]+\/[\w.-]+$/.test(item.repo)) return { src: `https://opengraph.githubassets.com/1/${item.repo}`, fit: "cover" };
  if (/TELEMETRY|BENCH/.test(cat)) return { src: "assets/mod-fps.png", fit: "contain" };
  if (/COMMUNITY|PRESET|HUB/.test(cat)) return { src: "assets/mod-nvidia.png", fit: "contain" };
  if (/PORTWATCH|MANDY|FEATURED|UPDATE|RELEASE/.test(cat) || String(item.id || "").startsWith("news_")) return { src: "assets/hero-simple.jpg", fit: "cover" };
  return null;
}
function renderFeedThumb(item) {
  const box = $("feedThumb");
  if (!box) return;
  const cat = String(item.category || "").toUpperCase();
  const glyph = (FEED_GLYPHS.find(([re]) => re.test(cat)) || [null, "◆"])[1];
  const t = feedThumbFor(item);
  box.className = "feed24-thumb";
  box.innerHTML = `<span class="feed24-glyph">${esc(glyph)}</span>`;
  if (!t) return;
  const img = new Image();
  img.alt = "";
  img.decoding = "async";
  img.style.objectFit = t.fit;
  img.onload = () => { if ($("feedThumb") === box) { box.innerHTML = ""; box.classList.add(t.fit === "contain" ? "is-icon" : "is-photo"); box.appendChild(img); } };
  img.src = t.src;
}

function renderNewsSocials() {
  const box = $("newsSocialsBox"); if (!box) return;
  box.innerHTML = "";
  if (!FEED_SOCIALS.length) { box.innerHTML = `<div class="muted">No channels loaded yet.</div>`; return; }
  FEED_SOCIALS.forEach((s) => {
    const row = document.createElement("div"); row.className = "social-row";
    row.innerHTML = `<div class="news-title"><span><strong>${esc(s.title)}</strong> <span class="muted">· ${esc(s.handle || "")}</span></span><span class="news-tag">${esc(s.platform || "CHANNEL")}</span></div><div class="news-body">${esc(s.body || "")}</div>`;
    row.addEventListener("click", () => {
      if (s.url && s.url.startsWith("tab:")) { switchTab(s.url.slice(4)); if (s.url === "tab:dev") switchDevSubTab("ai"); }
      else if (s.url && s.url.startsWith("https://")) api("/api/open-external", "POST", { url: s.url });
    });
    box.appendChild(row);
  });
}

async function loadFeed24h() {
  try {
    const res = await api("/api/feed24h");
    if (res.ok) {
      if (Array.isArray(res.items) && res.items.length) { FEED_ITEMS = res.items; renderFeedSlide(); }
      if (Array.isArray(res.socials)) { FEED_SOCIALS = res.socials; renderNewsSocials(); }
    }
  } catch (_) {}
  if (!FEED_TIMER) FEED_TIMER = setInterval(() => { if (!FEED_PAUSED && FEED_ITEMS.length > 1) { FEED_IDX = (FEED_IDX + 1) % FEED_ITEMS.length; renderFeedSlide(); } }, 7000);
}

async function resolvePagesDownloadTarget() {
  return resolvePagesDownloadTargetV2();
}

async function openDownloadFlowModal(triggerNow = true) {
  const modal = $("downloadFlowModal");
  const statusEl = $("dlFlowStatusMsg");
  modal?.classList.remove("hidden");
  const tgt = await resolvePagesDownloadTarget();
  if (tgt.url) {
    if (statusEl) statusEl.textContent = `${triggerNow ? `Starting download from ${tgt.label} (${tgt.filename}) — follow steps 1–3 below to launch.` : `Ready to download ${tgt.filename} from ${tgt.label}.`}${tgt.note ? ` ${tgt.note}` : ""}${tgt.sha256 ? ` SHA-256: ${tgt.sha256.slice(0, 16)}…` : ""}`;
    if (triggerNow) {
      const a = document.createElement("a");
      a.href = tgt.url;
      a.download = tgt.filename;
      a.rel = "noopener";
      document.body.appendChild(a);
      a.click();
      a.remove();
      showToast(`Downloading ${tgt.filename}...`);
    }
  } else if (statusEl) {
    statusEl.textContent = tgt.note || "GitHub Pages Actions automatically bundles ./downloads/ViceDeck-Standalone.zip when deployed to *.github.io (or link a GitHub upstream repo in Settings).";
    if (triggerNow) showToast("No packaged ZIP on this host — see the download window for options.");
  }
}

async function loadTwitterSentiment(force = false) {
  try {
    const res = force ? await api("/api/news/twitter/refresh", "POST", {}) : await api("/api/news/twitter");
    if (res.ok) {
      TWITTER_STATE = res;
      renderTwitterSentiment();
    }
  } catch (_) {}
}

// News posts: minimal line icons (24px viewBox, currentColor) and a parsed view of each post.
const NEWS_ICONS = {
  portwatch: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4"/><path d="M12 12l5.5-5.5"/></svg>',
  github: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="5.5" r="2.2"/><circle cx="6" cy="18.5" r="2.2"/><circle cx="18" cy="8" r="2.2"/><path d="M6 7.7v8.6M18 10.2c0 4-6 3.3-11 6.6"/></svg>',
  chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 5.5h15v10h-8l-4 3.5v-3.5h-3z"/></svg>',
  release: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5l2.5 5 5.5.8-4 3.9.9 5.5-4.9-2.6-4.9 2.6.9-5.5-4-3.9 5.5-.8z"/></svg>',
  mods: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="7" height="7" rx="1.8"/><rect x="13" y="4" width="7" height="7" rx="1.8"/><rect x="4" y="13" width="7" height="7" rx="1.8"/><path d="M16.5 13.5v6M13.5 16.5h6"/></svg>',
  update: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V6M6.5 11.5L12 6l5.5 5.5"/></svg>',
  ext: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 5h5v5M19 5l-8 8M17 14v5H5V7h5"/></svg>',
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  copy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V5.5a1 1 0 0 0-1-1h-9a1 1 0 0 0-1 1v9a1 1 0 0 0 1 1h3"/></svg>',
  up: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 14l6-6 6 6"/></svg>',
  down: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 10l6 6 6-6"/></svg>',
};
let TW_SRC_FILTER = "all";
function newsPostInfo(t) {
  const src = `${t.source || ""} ${t.display_name || ""} ${t.handle || ""}`.toLowerCase();
  const kind = /portwatch/.test(src) ? "portwatch" : /github|repo activity|commit/.test(src) ? "github" : "social";
  let text = String(t.text || "");
  const tags = (t.tags || []).map(String);
  // Hashtags are already in the tag list: drop them from the end of the text so they are not shown twice.
  text = text.replace(/(\s*#[\w-]+)+\s*$/u, "").trim();
  const repoM = /(?:github\.com\/)?\b([A-Za-z0-9][\w.-]*\/[A-Za-z0-9][\w.-]*)\b/.exec(text);
  const repo = repoM && !/^(https?:|www\.)/i.test(repoM[1]) ? repoM[1].replace(/[.)]+$/, "") : "";
  const scoreM = /substance\s+(\d{1,3})/i.exec(text);
  let title = t.display_name || t.handle || "Community";
  let body = text;
  let kicker = kind === "portwatch" ? "PortWatch" : kind === "github" ? "GitHub" : (t.source || "Community");
  if (kind === "portwatch" && repo) {
    title = repo;
    kicker = /spotted/i.test(text) ? "PortWatch · new effort spotted" : "PortWatch";
    body = /possible effort/i.test(text) ? "Possible new effort, not reviewed yet." : text.replace(repo, "").replace(/\(.*?\)/g, "").replace(/^\W+/, "").trim();
  } else if (kind === "github" && repo) {
    title = repo;
    kicker = "GitHub · new commits";
    body = text.replace(/^New commit activity on [^:]+:\s*/i, "");
  } else if (kind === "social") {
    kicker = `${t.display_name || t.handle || "Post"}${t.handle && t.display_name ? ` · ${t.handle}` : ""}`;
    title = text.length > 110 ? `${text.slice(0, 107)}...` : text;
    body = text.length > 110 ? text : "";
  }
  return { t, kind, repo, score: scoreM ? Number(scoreM[1]) : null, title, body, kicker, tags, url: safeUrl(t.url) || "" };
}

function renderTwitterSentiment() {
  if (!TWITTER_STATE) return;
  const sent = TWITTER_STATE.sentiment || {};
  const badge = $("twOverallBadge");
  if (badge) {
    const ov = String(sent.overall || "Mixed");
    badge.textContent = ({ bullish: "Positive", cautious: "Negative", mixed: "Mixed" })[ov.toLowerCase()] || ov;
    badge.className = `sent-pill ${ov.toLowerCase() === "cautious" ? "cautious" : ov.toLowerCase() === "mixed" ? "neutral" : "bullish"}`;
  }
  const none = !Number(sent.total || 0);
  if (badge && none) { badge.textContent = "No live posts"; badge.className = "sent-pill neutral"; }
  const bull = none ? 0 : Number(sent.bullish_pct ?? 0), neut = none ? 0 : Number(sent.neutral_pct ?? 0), caut = none ? 0 : Number(sent.cautious_pct ?? 0);
  if ($("twSentimentStats")) $("twSentimentStats").textContent = none
    ? "No live posts yet. The posts below are examples."
    : `${bull}% positive · ${neut}% neutral · ${caut}% negative, from ${sent.total} posts`;
  $("twBarBull")?.parentElement?.classList.toggle("hidden", none);
  if ($("twBarBull")) $("twBarBull").style.width = `${bull}%`;
  if ($("twBarNeut")) $("twBarNeut").style.width = `${neut}%`;
  if ($("twBarCaut")) $("twBarCaut").style.width = `${caut}%`;
  if ($("twUpdatedLabel")) $("twUpdatedLabel").textContent = `Updated ${TWITTER_STATE.updated || "not yet"} · Trending: ${(sent.trending_tags || []).slice(0, 3).join(" ")}`;

  const chipsEl = $("twFollowedChips");
  if (chipsEl) {
    chipsEl.innerHTML = "";
    const allFollowed = [...(TWITTER_STATE.handles || []), ...(TWITTER_STATE.topics || []), ...(TWITTER_STATE.rss_urls || [])];
    allFollowed.forEach((v) => {
      const chip = document.createElement("span");
      chip.className = "env-chip";
      chip.innerHTML = `${esc(v)} <button data-unfollow-tw="${esc(v)}" title="Unfollow">×</button>`;
      chipsEl.appendChild(chip);
    });
  }

  const listEl = $("twTweetList");
  if (!listEl) return;
  const q = ($("twSearchInput")?.value || "").trim().toLowerCase();
  const all = (TWITTER_STATE.tweets || []).map(newsPostInfo);
  // Source chips with live counts.
  const counts = { all: all.length, portwatch: 0, github: 0, social: 0 };
  all.forEach((p) => { counts[p.kind] = (counts[p.kind] || 0) + 1; });
  document.querySelectorAll("#twSourceFilter [data-twsrc]").forEach((b) => {
    const c = b.querySelector(".nsf-count"); if (c) c.textContent = String(counts[b.dataset.twsrc] || 0);
    b.classList.toggle("active", b.dataset.twsrc === TW_SRC_FILTER);
  });
  const filtered = all.filter((p) => {
    if (TW_SRC_FILTER !== "all" && p.kind !== TW_SRC_FILTER) return false;
    if (q && !`${p.t.handle} ${p.t.display_name} ${p.t.text} ${(p.t.tags || []).join(" ")}`.toLowerCase().includes(q)) return false;
    return true;
  });
  listEl.innerHTML = filtered.length ? "" : `<div class="muted np-empty">Nothing matches. Try another source or clear the search.</div>`;
  const tracked = new Set((STATE?.config?.tracked_repos || []).map((r) => String(r.repo || "").toLowerCase()));
  filtered.forEach((p) => {
    const t = p.t;
    const card = document.createElement("article");
    card.className = `news-post np-${p.kind}`;
    const isTracked = p.repo && tracked.has(p.repo.toLowerCase());
    const sent = String(t.sentiment || "neutral").toLowerCase();
    const sentChip = sent === "bullish" ? `<span class="np-sent pos" title="Reads positive">${NEWS_ICONS.up} Positive</span>` : sent === "cautious" ? `<span class="np-sent neg" title="Reads negative">${NEWS_ICONS.down} Negative</span>` : "";
    const score = p.score != null ? `<span class="np-score" title="PortWatch substance score: how much real work the repo shows (0-100)">Substance <span class="np-score-bar"><span style="width:${Math.max(4, Math.min(100, p.score))}%"></span></span>${p.score}</span>` : "";
    const actions = [
      p.repo ? `<button type="button" class="np-act" data-np-open="https://github.com/${esc(p.repo)}" title="Open on GitHub">${NEWS_ICONS.ext}<span>Open</span></button>` : "",
      p.repo ? (isTracked ? `<span class="np-act done" title="Already in your Repositories list">${NEWS_ICONS.check}<span>Following</span></span>` : `<button type="button" class="np-act" data-np-follow="${esc(p.repo)}" title="Add to your Repositories list">${NEWS_ICONS.plus}<span>Follow</span></button>`) : "",
      p.url && (!p.repo || !p.url.includes(p.repo)) ? `<button type="button" class="np-act" data-np-open="${esc(p.url)}" title="Open the original post">${NEWS_ICONS.ext}<span>View post</span></button>` : "",
      (p.repo || p.url) ? `<button type="button" class="np-act icon-only" data-np-copy="${esc(p.repo ? `https://github.com/${p.repo}` : p.url)}" title="Copy link" aria-label="Copy link">${NEWS_ICONS.copy}</button>` : "",
    ].join("");
    card.innerHTML = `
      <div class="np-icon" aria-hidden="true">${NEWS_ICONS[p.kind === "social" ? "chat" : p.kind]}</div>
      <div class="np-main">
        <div class="np-head"><span class="np-kicker">${esc(p.kicker)}</span><span class="np-date">${esc(t.age || "")}</span></div>
        <div class="np-title">${esc(p.title)}${t.sample ? ` <span class="np-sample" title="Built-in offline example, not a live post">example</span>` : ""}</div>
        ${p.body ? `<div class="np-body">${esc(p.body)}</div>` : ""}
        <div class="np-foot">${score}${sentChip}<span class="np-spacer"></span>${actions}</div>
      </div>`;
    listEl.appendChild(card);
  });
  renderXHandleCards();
}

function renderHomeLower() {
  if (!STATE) return;
  const cfg = STATE.config;
  $("masterModSwitch").checked = !!cfg.master_mods_enabled;
  const grid = $("homeModCards"); grid.innerHTML = "";
  cfg.mods.slice(0, 4).forEach((m) => {
    const card = document.createElement("div"); card.className = "mod-mini-card";
    const modIcon = esc(safeUrl(m.icon) || "assets/mod-controls.png");
    card.innerHTML = `
      <div class="mod-mini-left"><img src="${modIcon}" class="mod-mini-thumb" alt="${esc(m.name)}" /><div style="min-width:0;"><div class="mod-mini-name">${esc(m.name)}</div><div class="mod-mini-reach">${modReachChip(m, "", true)}</div></div></div>
      <div style="display:flex;align-items:center;gap:6px;">
        <label class="grey-switch"><input type="checkbox" ${m.enabled ? "checked" : ""} data-toggle-id="${esc(m.id)}" /><span class="slider"></span></label>
        <button class="raised-btn raised-xs" data-config-id="${esc(m.id)}">Edit</button>
      </div>`;
    grid.appendChild(card);
  });

  const pulseEl = $("homeChatList");
  if (pulseEl) {
    pulseEl.innerHTML = "";
    const msgs = [];
    if (CHAT && CHAT.messages_by_room) Object.entries(CHAT.messages_by_room).forEach(([rid, arr]) => arr.forEach((m) => msgs.push({ ...m, room_id: rid })));
    msgs.sort((a, b) => (b.ts || 0) - (a.ts || 0));
    const hdr = document.createElement("div"); hdr.className = "news-item";
    hdr.innerHTML = `<div class="news-title"><span>${(CHAT?.peers?.length || 0) > 0 ? `${Number(CHAT?.rooms?.length || 0)} chat rooms active` : "Chat ready"}</span><span class="news-tag">${Number(CHAT?.peers?.length || 0)} friend(s) connected</span></div><div class="news-body">UDP 18429 LAN/VPN discovery ready (${esc(CHAT?.local_addr || "http://127.0.0.1:18420")}).</div>`;
    pulseEl.appendChild(hdr);
    msgs.slice(0, 3).forEach((m) => {
      const d = document.createElement("div"); d.className = "news-item";
      d.innerHTML = `<div class="news-title"><span>${esc(m.author)} in #${esc(m.room_id)}</span><span class="news-tag">${m.type === "fork_push" ? "FORK PUSH" : "CHAT"}</span></div><div class="news-body">${esc(m.text)}</div>`;
      pulseEl.appendChild(d);
    });
  }

  const fullNewsEl = $("newsFullList");
  if (fullNewsEl) {
    fullNewsEl.innerHTML = "";
    (cfg.news || []).forEach((n) => {
      const card = document.createElement("div");
      const tag = String(n.tag || "UPDATE").toUpperCase();
      const k = /RELEASE|VERSION/.test(tag) ? "release" : /MOD/.test(tag) ? "mods" : /PORTWATCH/.test(tag) ? "portwatch" : "update";
      card.className = `news-card-entry nu-${k}`;
      card.innerHTML = `<div class="nu-icon" aria-hidden="true">${NEWS_ICONS[k]}</div><div class="nu-main"><div class="nu-kicker">${esc(tag.charAt(0) + tag.slice(1).toLowerCase())}${n.date ? ` · ${esc(n.date)}` : ""}</div><div class="news-title"><span>${esc(n.title)}</span></div><div class="news-body">${esc(n.body)}</div></div>`;
      fullNewsEl.appendChild(card);
    });
  }
  renderNewsSocials();
}

function renderChatUnread() {
  const b = $("chatUnreadBadge");
  if (b) { b.textContent = String(CHAT_UNREAD); b.classList.toggle("hidden", CHAT_UNREAD <= 0); }
}

function avatarInitials(name) {
  const parts = String(name || "?").trim().split(/[\s\-_]+/).filter(Boolean);
  return parts.length >= 2 ? (parts[0][0] + parts[1][0]).toUpperCase() : String(name || "?").slice(0, 2).toUpperCase();
}

function renderChatAll() {
  if (!CHAT) return;
  const h = CHAT.handle || "Pilot";
  if ($("chatHandleInput") && document.activeElement !== $("chatHandleInput")) $("chatHandleInput").value = h;
  if ($("chatMeAvatar")) $("chatMeAvatar").textContent = avatarInitials(h);
  $("chatLocalEndpoint").textContent = CHAT.local_addr || "http://127.0.0.1:18420";

  const rList = $("chatRoomList"); rList.innerHTML = "";
  (CHAT.rooms || []).forEach((r) => {
    const b = document.createElement("button"); b.className = `chat-room-btn ${r.id === ACTIVE_ROOM ? "active" : ""}`;
    const count = (CHAT.messages_by_room?.[r.id] || []).length;
    b.innerHTML = `<span># ${esc(r.name)}</span>${count > 0 ? `<span class="chat-count-pill">${Number(count)}</span>` : ""}`;
    b.addEventListener("click", () => { ACTIVE_ROOM = r.id; renderChatAll(); });
    rList.appendChild(b);
  });

  const activeMeta = (CHAT.rooms || []).find((r) => r.id === ACTIVE_ROOM) || { name: ACTIVE_ROOM, topic: "" };
  $("chatActiveRoomTitle").textContent = `#${activeMeta.name}`;
  $("chatActiveRoomTopic").textContent = activeMeta.topic || "";
  if ($("chatMessageInput")) $("chatMessageInput").placeholder = `Message #${activeMeta.name}...`;

  const feed = $("chatMessageFeed"); feed.innerHTML = "";
  (CHAT.messages_by_room?.[ACTIVE_ROOM] || []).forEach((m) => {
    const row = document.createElement("div"); row.className = "chat-row";
    const tsStr = m.ts ? new Date(m.ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
    let extra = "";
    if (m.type === "fork_push" && m.fork) {
      extra = `<div class="chat-fork-embed"><div class="news-title"><span>${esc(m.fork.label || m.fork.repo_key)} · <code>${esc(m.fork.branch)}</code></span><span class="news-tag">${esc(m.fork.sha || "HEAD")}</span></div><div class="news-body">${esc(m.fork.subject || "")}</div><div class="pane-actions" style="margin-top:3px;"><button class="raised-btn raised-xs" data-copy-sha="${esc(m.fork.sha || "")}">Copy SHA</button>${m.fork.remote_url ? `<button class="raised-btn raised-xs" data-copy-remote="${esc(m.fork.remote_url)}">Copy Remote</button>` : ""}</div></div>`;
    }
    row.innerHTML = `<div class="chat-avatar">${esc(avatarInitials(m.author))}</div><div class="chat-row-body"><div class="chat-msg-head"><span class="chat-msg-author">${esc(m.author || "Peer")}</span>${m.agent ? `<span class="chat-agent-badge" title="Written by an AI agent (${esc(m.agent)}) for ${esc(m.author || "this person")}">AI · ${esc(m.agent)}</span>` : ""}<span class="chat-msg-time">${esc(tsStr)}</span></div><div class="chat-msg-text">${esc(m.text || "")}</div>${extra}</div>`;
    feed.appendChild(row);
  });
  feed.scrollTop = feed.scrollHeight;

  const pList = $("chatPeerList"); pList.innerHTML = "";
  const peers = CHAT.peers || [];
  if (!peers.length) pList.innerHTML = `<div class="muted" style="padding:10px;font-size:11.5px;line-height:1.45;">Listening on UDP 18429 for LAN/VPN peers. Click <strong>+</strong> above to add any friend or server URL.</div>`;
  else peers.forEach((p) => {
    const d = document.createElement("div"); d.className = "chat-peer-row";
    const pending = p.discovered && !p.trusted;
    d.innerHTML = `<div class="news-title"><span><span class="tray-dot ${p.online ? "on" : ""}" style="display:inline-block;margin-right:5px;"></span>${esc(p.name)}</span><span class="news-tag">${pending ? "discovered" : (p.online ? `${Number(p.latency_ms ?? 1)}ms` : "offline")}</span></div><div class="muted" style="font-size:10.5px;">${esc(p.url)}</div>${pending ? `<button type="button" class="raised-btn raised-xs chat-peer-approve" style="margin-top:4px;" title="Trust this LAN peer so your messages are relayed to it">Approve</button>` : ""}`;
    if (pending) d.querySelector(".chat-peer-approve")?.addEventListener("click", async () => {
      const r = await api("/api/chat/peers", "POST", { action: "approve", url: p.url, name: p.name });
      if (r.ok) { CHAT = r; renderChatAll(); showToast(`Approved ${p.name}`); } else showToast(r.error || "Approve failed");
    });
    pList.appendChild(d);
  });
}

async function loadChatState() {
  const res = await api("/api/chat/state");
  if (res.ok) { CHAT = res; renderChatAll(); renderHomeLower(); }
}

function renderApprovals() {
  const box = $("approvalsList"), badge = $("approvalsBadge");
  const pendingCount = APPROVALS.filter((a) => a.status === "pending").length;
  if (badge) { badge.textContent = String(pendingCount); badge.classList.toggle("hidden", pendingCount <= 0); }
  if ($("updApprovalPill")) $("updApprovalPill").textContent = `${pendingCount} Pending Approval${pendingCount === 1 ? "" : "s"}`;
  if (!box) return;
  box.innerHTML = "";
  if (!APPROVALS.length) { box.innerHTML = `<div class="muted">No commits waiting for review. Load commits on the left or click Aggregate Selected in Watchlist &amp; Drop.</div>`; return; }
  APPROVALS.forEach((a) => {
    const d = document.createElement("div"); d.className = "upd-item-row";
    const stCls = a.status === "approved" ? "lic-gpl3" : a.status === "rejected" ? "lic-gpl2" : "";
    const actions = a.status === "pending"
      ? `<button class="raised-btn raised-xs" data-approve-id="${esc(a.id)}" ${a.firewall_ok ? "" : "disabled"}>Approve &amp; Apply</button><button class="raised-btn raised-xs" data-reject-id="${esc(a.id)}">Reject</button>`
      : `<span class="lic-pill ${stCls}">${esc(String(a.status || "").toUpperCase())}</span>`;
    d.innerHTML = `<div class="upd-item-main"><div class="upd-item-title"><span class="commit-sha">${esc(a.sha)}</span> <strong>${esc(a.source_repo)}</strong> <span class="muted">→ <code>${esc(a.runtime_id)}</code></span></div><div class="upd-item-desc">${esc(a.subject)} · <span style="color:${a.firewall_ok ? "#6ef097" : "#ff8e8e"}">${a.firewall_ok ? "Firewall PASS" : "Firewall BLOCK"}</span></div></div><div class="upd-item-actions">${actions}</div>`;
    box.appendChild(d);
  });
}

async function loadApprovals() {
  const res = await api("/api/approvals");
  if (res.ok) { APPROVALS = res.approvals || []; renderApprovals(); }
}

function renderAgentPlan() {
  const box = $("agentPlanBox"), btn = $("execAgentPlanBtn");
  if (!box) return;
  box.innerHTML = "";
  if (!AGENT_PLAN.length) { btn?.classList.add("hidden"); return; }
  btn?.classList.remove("hidden");
  AGENT_PLAN.forEach((st, idx) => {
    const row = document.createElement("div"); row.className = "agent-step-row";
    row.innerHTML = `
      <input type="checkbox" data-agent-step-idx="${Number(idx)}" ${st._checked !== false ? "checked" : ""} style="margin-top:3px;" />
      <div style="flex:1;min-width:0;">
        <div><span class="news-tag" style="margin-right:6px;">${esc(st.tool)}</span><strong>${esc(st.title || st.tool)}</strong></div>
        <div class="muted" style="font-size:11px;margin-top:2px;">${esc(st.rationale || "")}</div>
      </div>`;
    row.querySelector("input").addEventListener("change", (e) => { st._checked = e.target.checked; });
    box.appendChild(row);
  });
}

function renderDevRuntimesAndMilestones() {
  const git = STATE.git_info || {};
  $("gitBranchLabel").textContent = `Branch: ${git.branch || "main"} · HEAD: ${git.head || "--"}`;
  $("gitDirtyLabel").textContent = `${git.dirty || 0} pending working tree change(s)`;

  const mGrid = $("milestonesGrid"); mGrid.innerHTML = "";
  ((STATE.milestones || {}).milestones || []).forEach((m) => {
    const card = document.createElement("div"); card.className = "ms-card";
    const checks = (m.checks || []).map((c) => `<li>• ${esc(c)}</li>`).join("");
    const canMerge = m.status !== "merged" && m.id !== "m4_release_exe_freeze";
    const msStatus = esc(String(m.status || "ready").replace(/[^a-z0-9_-]/gi, ""));
    card.innerHTML = `<div class="ms-top"><strong>${esc(m.title)}</strong><span class="ms-pill ${msStatus}">${esc(m.status)}</span></div><div class="rt-meta">${esc(m.description)}</div><ul class="ms-checks">${checks}</ul><div class="rt-btns">${canMerge ? `<button class="raised-btn raised-xs" data-merge-ms="${esc(m.id)}">Promote</button>` : ""}</div>`;
    mGrid.appendChild(card);
  });

  const rtGrid = $("runtimeCardsGrid"); rtGrid.innerHTML = "";
  STATE.runtimes_info.forEach((rt) => {
    const isActive = STATE.config.active_runtime === rt.id;
    const isGpl2 = (rt.license || "").includes("GPL-2.0") || rt.standalone_only;
    const card = document.createElement("div"); card.className = `rt-card ${isActive ? "active" : ""}`;
    card.innerHTML = `
      <div class="rt-top"><div><div class="rt-name">${esc(rt.name)}</div><div class="rt-meta">${esc(rt.upstream)} · <code>${esc(rt.git_branch || rt.branch)}</code></div></div><span>${compatBadge(rt.id)}<span class="lic-pill ${isGpl2 ? "lic-gpl2" : "lic-gpl3"}">${esc(rt.license)}</span></span></div>
      <div class="rt-meta">${esc(rt.notes)}</div>
      <div class="rt-meta">Repo: <strong>${rt.repo_exists ? "Cloned ✓" : "Not cloned"}</strong> · Binary: <strong>${rt.exe_exists ? "Built ✓" : "Optional"}</strong></div>
      <div class="rt-btns">
        <button class="raised-btn ${isActive ? "raised-play-sm" : "raised-sm"}" data-activate-rt="${esc(rt.id)}">${isActive ? "Active" : "Activate"}</button>
        <button class="raised-btn raised-sm" data-install-rt="${esc(rt.id)}">${rt.repo_exists ? "Pull Latest" : "Install / Clone"}</button>
        <button class="raised-btn raised-sm" data-build-rt="${esc(rt.id)}">Build</button>
        <button class="raised-btn raised-sm" data-download-rt="${esc(rt.id)}">⬇ Download Release</button>
        <button class="raised-btn raised-xs" data-builds-rt="${esc(rt.id)}" title="Downloaded builds: switch back to an earlier one">Versions</button>
      </div>`;
    rtGrid.appendChild(card);
  });

  $("activeSaveLabel").textContent = STATE.config.save_slot || "(live save)";
  const sList = $("savesList"); sList.innerHTML = "";
  STATE.saves.forEach((s) => {
    const row = document.createElement("div"); row.className = "save-row";
    const autoTag = String(s.name).startsWith("auto_before_play_") ? ` <span class="gw-chip">auto · before PLAY ${esc(String(s.name).slice(17, 30).replace(/^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2}).*/, "$1-$2-$3 $4:$5"))}</span>` : String(s.name).startsWith("pre_restore_") ? ` <span class="gw-chip">auto · before restore</span>` : "";
    row.innerHTML = `<span><strong>${esc(s.name)}</strong>${autoTag} <span class="muted">· ${Number(s.files || 0)} files · ${Number(s.size_kb || 0)} KB</span></span><button class="raised-btn raised-xs" data-restore-save="${esc(s.name)}">Restore</button>`;
    sList.appendChild(row);
  });

  if (STATE.ai_config) {
    if ($("aiEndpointInput") && !document.activeElement?.id?.startsWith("ai")) $("aiEndpointInput").value = STATE.ai_config.endpoint || "";
    if ($("aiModelInput") && !document.activeElement?.id?.startsWith("ai")) $("aiModelInput").value = STATE.ai_config.model || "";
  }
}

function switchModsSubTab(sub) {
  document.querySelectorAll("#modsSubTabs .seg-btn[data-modssub]").forEach((b) => b.classList.toggle("active", b.dataset.modssub === sub));
  document.querySelectorAll(".mods-subpane").forEach((p) => p.classList.toggle("active", p.id === `modsSub-${sub}`));
  if (sub === "warehouse") loadWarehouse();
}

function switchSettingsSubTab(sub) {
  document.querySelectorAll("#settingsSubTabs .seg-btn[data-setsub]").forEach((b) => b.classList.toggle("active", b.dataset.setsub === sub));
  document.querySelectorAll(".settings-subpane").forEach((p) => p.classList.toggle("active", p.id === `settingsSub-${sub}`));
  if (sub === "workspace") loadPreflight();
}

async function loadWarehouse() {
  const r = await api("/api/mods/warehouse");
  if (r.ok) {
    WAREHOUSE_DATA = r;
    renderWarehouse();
  }
}

function renderWarehouse() {
  const grid = $("modsWarehouseGrid");
  if (!grid || !WAREHOUSE_DATA) return;
  const q = ($("whSearchInput")?.value || "").trim().toLowerCase();
  const list = (WAREHOUSE_DATA.warehouse || []).filter((w) => {
    if (WAREHOUSE_CAT !== "all" && w.category !== WAREHOUSE_CAT) return false;
    if (q && !`${w.name} ${w.description} ${w.author} ${w.category}`.toLowerCase().includes(q)) return false;
    return true;
  });
  grid.innerHTML = "";
  const catNames = { multiplayer: "MULTIPLAYER / CO-OP", loaders: "LOADER / TOOL", performance: "PERFORMANCE", visuals: "VISUALS" };
  list.forEach((w) => {
    const card = document.createElement("div");
    card.className = "rt-card";
    const whIcon = esc(safeUrl(w.icon) || "assets/mod-controls.png");
    const whCatCls = esc(String(w.category || "fork").replace(/[^a-z0-9_-]/gi, ""));
    const whCatLabel = esc(catNames[w.category] || String(w.category || "MOD").toUpperCase());
    card.innerHTML = `
      <div class="rt-top">
        <div style="display:flex;gap:10px;align-items:center;">
          <img src="${whIcon}" style="width:40px;height:40px;border-radius:6px;" />
          <div>
            <div class="rt-name">${esc(w.name)}</div>
            <div class="rt-meta">${esc(w.version || "v1.0")} · ${esc(w.author || "Community")}${w.kind === "config_template" ? ` · <span class="news-tag" title="Only writes config files; needs runtime support">CONFIG TEMPLATE</span>` : ""}${w.runtime_support === "none_known" ? ` · <span class="news-tag risk-tag" title="No current runtime reads this mod's settings">NO RUNTIME READS IT</span>` : ""}</div>
          </div>
        </div>
        <span class="cat-pill ${whCatCls}">${whCatLabel}</span>
      </div>
      <div class="rt-meta">${esc(w.description || "")}</div>
      <div class="rt-btns">
        <button class="raised-btn ${w.installed ? "raised-xs" : "raised-play-sm"}" data-wh-install="${esc(w.id)}">${w.installed ? "✓ Re-Stage Overlay" : "+ Install Mod"}</button>
        ${w.repo ? `<span class="muted" style="font-size:11px;">Repo: ${esc(w.repo)}</span>` : ""}
      </div>`;
    grid.appendChild(card);
  });

  const toolsList = $("whPortWatchToolsList");
  if (toolsList) {
    const tools = WAREHOUSE_DATA.tools || [];
    toolsList.innerHTML = tools.length
      ? ""
      : `<div class="save-row"><span class="muted">Click "Sync PortWatch" to pull live archive &amp; asset tools.</span></div>`;
    tools.slice(0, 12).forEach((t) => {
      const r = document.createElement("div");
      r.className = "save-row";
      r.innerHTML = `<span><strong>${esc(t.repo)}</strong> <span class="muted">· ${esc(t.category || "tool")} · ★${Number(t.stars || 0)}</span><br/><span class="muted">${esc(t.summary || "")}</span></span><button class="raised-btn raised-xs" data-track-cand="${esc(t.repo)}" data-cand-tag="PortWatch Tool">Watch</button>`;
      toolsList.appendChild(r);
    });
  }
}

// A runtime with no download (404 / no releases / no Windows build): offer the closest runtime that
// has one (same family first), switch + download in one click, else point to Clone & Build.
const NO_DOWNLOAD_KINDS = ["no_release", "no_windows_asset", "no_exe", "no_repo"];
async function offerDownloadAlternative(rid, dl) {
  if (PAGES_MODE || !dl || !NO_DOWNLOAD_KINDS.includes(dl.kind)) return false;
  showToast(`${dl.error} Looking for a runtime with a ready-made download...`);
  const alt = await api("/api/runtime/find-downloadable", "POST", { exclude: rid });
  if (!alt.ok) {
    showToast(`${dl.error} ${alt.hint || "Pick another game engine in setup (step 2)."}`);
    return false;
  }
  if (!confirm(`${dl.error}\n\nSwitch to "${alt.name}" (${alt.tag}, ready-made download) and download it now?\nYou can switch back in Settings, or build ${rid} from source with Clone & Build.`)) {
    showToast("OK. To build this engine from source, open setup > Game engine > Pick a different engine.");
    return false;
  }
  const set = await api("/api/settings", "POST", { active_runtime: alt.runtime_id });
  if (!set.ok) { showToast(set.error || "Could not switch runtime."); return false; }
  const dl2 = await api("/api/runtime/download-release", "POST", { runtime_id: alt.runtime_id });
  if (dl2.state) { STATE = dl2.state; renderAll(); } else if (set.state) { STATE = set.state; renderAll(); }
  showToast(dl2.ok ? (dl2.message || `Downloaded ${alt.name}.`) : `${dl2.error || "Runtime download failed."}${dl2.hint ? " " + dl2.hint : ""}`);
  return !!dl2.ok;
}
window.vdOfferDownloadAlternative = offerDownloadAlternative;

async function loadPreflight() {
  const r = await api("/api/preflight");
  if (r.ok) {
    PREFLIGHT_DATA = r;
    renderPreflightChecklist("preflightChecklistBox");
  }
}

function preflightNeed(c) {
  const need = c.need || ({ git: "optional", cargo: "optional", mods_overlay: "optional", win_game_mode_hags: "optional", tdr_delay: "recommended", vram_headroom: "recommended" }[c.id] || "required");
  return need;
}

function renderPreflightChecklist(targetId) {
  const box = $(targetId);
  if (!box || !PREFLIGHT_DATA) return;
  box.innerHTML = "";
  const checks = PREFLIGHT_DATA.checks || [];
  const blocking = checks.filter((c) => !c.ok && preflightNeed(c) === "required");
  const summary = document.createElement("div");
  summary.className = `preflight-summary ${blocking.length ? "bad" : "good"}`;
  summary.textContent = PREFLIGHT_DATA.summary || (blocking.length
    ? `${blocking.length} required item(s) to fix: ${blocking.map((c) => c.label).join(", ")}.`
    : "Nothing required is missing. Orange rows marked Optional or Recommended can be left as they are.");
  box.appendChild(summary);
  // Two groups: what playing needs (open) and builder tools (collapsed, optional).
  const BUILD_IDS = ["python", "git", "cargo"];
  const buildBox = document.createElement("details");
  buildBox.className = "preflight-build-group";
  const buildChecks = checks.filter((c) => BUILD_IDS.includes(c.id));
  buildBox.innerHTML = `<summary>For building (optional): ${buildChecks.filter((c) => c.ok).length} of ${buildChecks.length} ready</summary>`;
  const playHead = document.createElement("div");
  playHead.className = "preflight-group-head";
  playHead.textContent = "To play";
  box.appendChild(playHead);
  checks.forEach((c) => {
    const need = preflightNeed(c);
    const row = document.createElement("div");
    row.className = `preflight-row need-${need}${c.ok ? " is-ok" : ""}`;
    const fixHtml = c.fix_hint
      ? `<div class="preflight-fix-row"><code class="preflight-fix-code">${esc(c.fix_hint)}</code><button class="raised-btn raised-xs" data-copy-fix="${esc(c.fix_hint)}">Copy Fix</button></div>`
      : "";
    const badge = c.ok ? "READY" : need === "required" ? "FIX" : need === "recommended" ? "SUGGESTED" : "OPTIONAL";
    const todo = !c.ok && c.todo ? `<div class="preflight-todo">${need === "required" ? "To do" : "If you want"}: ${esc(c.todo)}</div>` : "";
    row.innerHTML = `
      <div style="display:flex;align-items:center;gap:8px;min-width:0;flex:1;">
        <span class="preflight-dot ${c.ok ? "ok" : need === "required" ? "bad" : need === "optional" ? "off" : "warn"}"></span>
        <div style="min-width:0;">
          <div style="font-weight:700;color:#eef2fa;">${esc(c.label)} <span class="preflight-need">${esc(need)}</span></div>
          <div class="muted" style="font-size:11px;word-break:break-all;">${esc(c.detail || "")}</div>
          ${todo}
        </div>
      </div>
      <span class="status-badge preflight-badge ${c.ok ? "ok" : need}">${badge}</span>
      ${fixHtml}`;
    (BUILD_IDS.includes(c.id) ? buildBox : box).appendChild(row);
  });
  if (buildChecks.length) box.appendChild(buildBox);
}

function renderCrashTriageBanner() {
  const banner = $("crashTriageBanner");
  if (!banner) return;
  const crash = STATE?.last_crash;
  if (!crash) {
    banner.classList.add("hidden");
    return;
  }
  banner.classList.remove("hidden");
  if ($("crashTriageTitle")) $("crashTriageTitle").textContent = crash.title || "Unexpected Crash";
  if ($("crashTriageHex")) $("crashTriageHex").textContent = crash.hex_code || (crash.exit_code != null ? `0x${(Number(crash.exit_code) >>> 0).toString(16).toUpperCase().padStart(8, "0")}` : "");
  if ($("crashTriageCause")) $("crashTriageCause").textContent = crash.likely_cause || "";
  const said = String(crash.engine_said || "").trim();
  if ($("crashTriageSaid")) $("crashTriageSaid").classList.toggle("hidden", !said);
  if ($("crashTriageSaidText")) $("crashTriageSaidText").textContent = said;
  const recsEl = $("crashTriageRecs");
  if (recsEl) {
    recsEl.innerHTML = (Array.isArray(crash.recommendations) ? crash.recommendations : [])
      .map((rec) => `<li>${esc(rec)}</li>`)
      .join("");
  }
}

async function downloadDiagnosticsBundle() {
  if (PAGES_MODE) {
    const r = await api("/api/diagnostics/bundle");
    if (!r.ok) return showToast(r.error || "Failed to build preview diagnostic bundle.");
    const blob = new Blob([JSON.stringify(r.bundle || r, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "vicedeck-diagnostics-preview.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showToast("Exported preview diagnostics JSON (run locally for full ZIP).");
    return;
  }
  try {
    const res = await fetch("/api/diagnostics/bundle");
    if (!res.ok) return showToast(`Diagnostic export failed (HTTP ${res.status}).`);
    const blob = await res.blob();
    const disp = res.headers.get("Content-Disposition") || "";
    const m = disp.match(/filename="?([^";]+)"?/i);
    const filename = m ? m[1] : "vicedeck-diagnostics.zip";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showToast(`Exported ${filename}!`);
  } catch (err) {
    showToast(err?.message || "Failed to export diagnostic ZIP.");
  }
}

function renderShaderCacheCard() {
  const sc = STATE?.shader_cache;
  const stats = $("shaderCacheStats");
  const badge = $("shaderDriverChangedBadge");
  if (stats) {
    if (sc) {
      stats.textContent = `Files: ${Number(sc.file_count || 0)} · Size: ${Number(sc.total_mb || 0)} MB · Stamped Driver: ${sc.stamped_driver || "--"}${sc.current_driver ? ` (Current: ${sc.current_driver})` : ""}`;
    } else {
      stats.textContent = "Files: -- · Size: -- MB · Stamped Driver: --";
    }
  }
  if (badge) badge.classList.toggle("hidden", sc?.driver_changed !== true);
  loadPrebuildStatus();
}

// Crash-proof shader pre-build status (idea credited to KLBF Lab): attempts, progress, learned skip list.
let PREBUILD_LAST = 0;
async function loadPrebuildStatus(force = false) {
  const line = $("prebuildStatusLine");
  if (!line || (!force && Date.now() - PREBUILD_LAST < 4000)) return;
  PREBUILD_LAST = Date.now();
  const r = await api("/api/prebuild/status", "POST", {});
  if (!r.ok) return;
  renderPrebuild(r);
}
function renderPrebuild(r, live) {
  const line = $("prebuildStatusLine");
  if (!line) return;
  const st = r.state || {};
  const prog = (live && live.progress) || st.progress;
  const pct = prog ? Math.round((prog[0] / Math.max(1, prog[1])) * 100) : null;
  const atts = (st.attempts || []).length;
  if (!r.supported && !live) line.textContent = "Shader pre-build: this runtime has no resumable pre-build; 🔥 Pre-Warm runs its own warm command.";
  else if (r.running || live) line.textContent = `Shader pre-build running${pct != null ? `: ${pct}%` : ""}${live?.attempt ? ` (attempt ${live.attempt})` : ""}. If the driver crashes it resumes by itself.`;
  else if (st.status === "done") line.textContent = `Shader pre-build finished ${st.completed_at || ""} after ${atts} attempt(s).`;
  else if (st.status) line.textContent = `Shader pre-build: ${st.message || st.status}${pct != null ? ` (reached ${pct}%)` : ""}`;
  const skips = r.skipped || st.skipped || [];
  $("prebuildSkipRow")?.classList.toggle("hidden", !skips.length);
  if ($("prebuildSkipText")) $("prebuildSkipText").textContent = `${skips.length} pipeline(s) that crashed the driver are skipped when playing.`;
}

// Which preset / graphics settings the active runtime really reads (app/runtime_caps.json).
async function loadSettingsReach() {
  const el = $("settingsReachLine");
  if (!el) return;
  const r = await api("/api/settings/reach", "POST", {});
  markControlReach(r?.ok ? r.reach : null);
  if (!r?.ok || r.reach?.launch_mode === "native") { el.textContent = ""; return; }  // native: the launch mode note says it
  const ign = r.reach?.ignored || [];
  el.innerHTML = `${ign.length ? "⚠ " : r.reach?.known ? "✓ " : ""}${esc(r.reach?.summary || "")}`;
  el.title = ign.length ? `Not read by ${r.reach.runtime}: ${ign.map((i) => i.key).join(", ")}` : (r.reach?.known ? `Checked ${r.reach.checked}` : "");
}
// Each Settings control that only works through a runtime setting says so when the active runtime ignores it.
// Native mode: the runtime's own settings apply, so those controls are disabled instead of left as placebos.
const CONTROL_REACH_IDS = {
  VD_FPS_CAP: "settingFpsCap", VD_SHADER_BACKEND: "settingShaderBackend", VD_DLSS_FSR_MODE: "settingDlssFsr",
  VD_RAYTRACING_MODE: "settingRaytracing", VD_TEXTURE_STREAMING_MB: "settingTexPoolMb", VD_ASYNC_COMPUTE: "settingAsyncCompute",
  VD_LOW_LATENCY: "settingLowLatency", VD_SMOOTH_MOTION: "settingSmoothMotion", VD_AUTO_ENTER_GAME: "settingAutoEnter",
};
function markControlReach(reach) {
  const controls = reach?.controls || {};
  const native = reach?.launch_mode === "native";
  const rt = reach?.runtime || "this runtime";
  Object.entries(CONTROL_REACH_IDS).forEach(([key, id]) => {
    const input = $(id); if (!input) return;
    const holder = input.closest("label") || input.parentElement;
    let tag = holder.querySelector(".reach-tag");
    const state = controls[key];
    input.disabled = native;
    holder.classList.toggle("reach-off", state === false);
    if (state !== false) { tag?.remove(); holder.removeAttribute("title"); return; }
    if (!tag) { tag = document.createElement("span"); tag.className = "news-tag reach-tag"; holder.appendChild(tag); }
    tag.textContent = native ? (STATE?.active_handoff ? "set in its launcher" : "set by runtime") : "no effect here";
    holder.title = native ? nativeTip() : `${rt} does not read this setting, so it does nothing with this runtime. It still applies to runtimes that read it.`;
  });
  // ViceDeck applies these itself, except in native mode (the author's exact start: no priority or core pinning).
  ["settingProcessPriority", "settingPinPCores", "settingWindowSize", "settingDisplayMode"].forEach((id) => {
    const input = $(id); if (!input) return;
    const holder = input.closest("label") || input.parentElement;
    input.disabled = native;
    holder.classList.toggle("reach-off", native);
    let tag = holder.querySelector(".reach-tag");
    if (!native) { tag?.remove(); holder.removeAttribute("title"); return; }
    if (!tag) { tag = document.createElement("span"); tag.className = "news-tag reach-tag"; holder.appendChild(tag); }
    tag.textContent = STATE?.active_handoff ? "set in its launcher" : "off in native mode";
    holder.title = STATE?.active_handoff ? nativeTip() : "Native launch starts the runtime exactly as its author does, so ViceDeck does not change process priority, pin cores or move and resize the game window. Switch the launch mode to Custom to use this.";
  });
}
document.addEventListener("change", (e) => {
  if (e.target?.id === "settingPreset" || e.target?.id === "settingRuntime") setTimeout(loadSettingsReach, 500);
});
document.addEventListener("click", (e) => {
  if (e.target?.closest?.('[data-tab="settings"], [data-setsub="graphics"]')) setTimeout(loadSettingsReach, 200);
});

async function previewLaunchCommand() {
  const r = await api("/api/launch/preview", "POST", {});
  const box = $("launchPreviewBox");
  if (box && r.ok) {
    const warn = (r.warnings || []).length ? `⚠ ${r.warnings.join("\n⚠ ")}\n\n` : "";
    const reach = r.settings_reach?.summary ? `\nSETTINGS: ${r.settings_reach.summary}` : "";
    box.textContent = `${warn}CMD: ${r.cmd_str}\nCWD: ${r.cwd}\nPRIORITY: ${r.process_priority || "high"} | ENV VARS: ${r.env_count}${reach}\nOVERLAY FILES: ${(r.staged_overlay || []).join(", ") || "(staged at play)"}`;
  } else if (box) {
    box.textContent = r.error || "Unable to build preview.";
  }
}

function renderModsFull() {
  const grid = $("modsFullGrid"); grid.innerHTML = "";
  const mods = STATE.config.mods || [];
  const conflicts = Array.isArray(STATE.mod_conflicts) ? STATE.mod_conflicts : [];
  const nameById = new Map(mods.map((x) => [x.id, x.name || x.id]));

  const bar = $("modConflictsBar");
  if (bar) {
    if (conflicts.length > 0) {
      bar.classList.remove("hidden");
      const itemsHtml = conflicts.slice(0, 6).map((c) => {
        const losers = (c.loser_mods || []).map((lid) => esc(nameById.get(lid) || lid)).join(", ");
        return `<div>• <code>${esc(c.rel_path)}</code>: <strong>${esc(c.winner_name || c.winner_mod)}</strong> overrides ${losers || "earlier mod"}</div>`;
      }).join("");
      const more = conflicts.length > 6 ? `<div class="muted">+ ${Number(conflicts.length - 6)} more conflict(s)</div>` : "";
      bar.innerHTML = `<div><strong>⚠ ${Number(conflicts.length)} Mod Overlay Conflict${conflicts.length === 1 ? "" : "s"} Detected</strong> <span class="muted">(Lower mods in load order take priority)</span></div>${itemsHtml}${more}`;
    } else {
      bar.classList.add("hidden");
      bar.innerHTML = "";
    }
  }

  const catNames = { multiplayer: "MP", loaders: "LOADER", performance: "PERF", visuals: "VISUAL" };
  mods.forEach((m, idx) => {
    const card = document.createElement("div"); card.className = "rt-card";
    const catSlug = esc(String(m.category || "").replace(/[^a-z0-9_-]/gi, ""));
    const catPill = m.category ? `<span class="cat-pill ${catSlug}" style="margin-left:6px;">${esc(catNames[m.category] || m.category.toUpperCase())}</span>` : "";
    const modIcon = esc(safeUrl(m.icon) || "assets/mod-controls.png");

    const wins = conflicts.filter((c) => c.winner_mod === m.id);
    const losses = conflicts.filter((c) => Array.isArray(c.loser_mods) && c.loser_mods.includes(m.id));
    let conflictPills = "";
    if (wins.length) {
      const paths = wins.slice(0, 2).map((w) => w.rel_path).join(", ");
      conflictPills += `<span class="mod-conflict-pill" title="${esc(wins.map((w) => w.rel_path).join(", "))}">⚠ Overrides ${esc(paths)}${wins.length > 2 ? ` (+${Number(wins.length - 2)})` : ""}</span>`;
    }
    if (losses.length) {
      const winners = Array.from(new Set(losses.map((l) => l.winner_name || l.winner_mod))).join(", ");
      conflictPills += `<span class="mod-conflict-pill loser" title="${esc(losses.map((l) => l.rel_path).join(", "))}">⚠ Conflict: overridden by ${esc(winners)}</span>`;
    }

    card.innerHTML = `
      <div class="rt-top"><div style="display:flex;gap:10px;align-items:center;"><img src="${modIcon}" style="width:40px;height:40px;border-radius:6px;" /><div><div class="rt-name">${esc(m.name)}${catPill}</div><div class="rt-meta">Load order #${Number(idx + 1)}${modReachChip(m)}</div></div></div><label class="grey-switch"><input type="checkbox" ${m.enabled ? "checked" : ""} data-toggle-id="${esc(m.id)}" /><span class="slider"></span></label></div>
      <div class="rt-meta">${esc(m.description)}${m.runtime_support === "none_known" && !STATE?.mod_reach?.[m.id] ? ` <span class="news-tag risk-tag" title="No current runtime reads this mod's settings">NO RUNTIME READS IT</span>` : ""}</div>
      ${m.builtin === "auto_controls" && STATE?.input_controls?.text ? `<div class="rt-meta" data-input-controls>On your engine: ${esc(STATE.input_controls.text)}</div>` : ""}
      ${conflictPills ? `<div style="display:flex;flex-wrap:wrap;gap:5px;">${conflictPills}</div>` : ""}
      <div class="rt-btns">
        <button class="raised-btn raised-xs" data-move-mod-up="${esc(m.id)}" ${idx === 0 ? "disabled" : ""} title="Move Earlier in Load Order">↑</button>
        <button class="raised-btn raised-xs" data-move-mod-down="${esc(m.id)}" ${idx === mods.length - 1 ? "disabled" : ""} title="Move Later (Higher Priority)">↓</button>
        <button class="raised-btn raised-sm" data-config-id="${esc(m.id)}">Configure</button>
        <button class="raised-btn raised-xs" data-delete-mod="${esc(m.id)}">Remove</button>
      </div>`;
    grid.appendChild(card);
  });
  if (WAREHOUSE_DATA) renderWarehouse();
}

// "2 of 3 settings reach KLBF Lab · Custom mode only": what a mod's settings really do on the active runtime.
function modReachChip(m, lead = " · ", short = false) {
  if (m.builtin === "auto_controls") {
    // Auto Controls (app/input_controls.py): what it really does on the active engine, read from its source.
    const ic = STATE?.input_controls;
    if (!ic) return "";
    const cls = ic.status === "adds" || ic.status === "default" ? "" : " risk-tag";
    return `${lead}<span class="news-tag${cls}" title="${esc(ic.text)}">${esc(ic.chip)}</span>`;
  }
  const r = STATE?.mod_reach?.[m.id];
  const rtName = String(STATE?.active_runtime_info?.name || "this runtime").split(" (")[0];
  const native = STATE?.active_launch_mode === "native";
  if (!r) return "";
  if (!r.total) return `${lead}<span class="news-tag" title="This mod only stages files; it sets no runtime settings.">FILES ONLY</span>`;
  if (!r.known) return `${lead}<span class="news-tag" title="ViceDeck has no settings list for ${esc(rtName)} yet.">REACH UNKNOWN</span>`;
  const cls = r.used ? "" : " risk-tag";
  if (STATE?.active_handoff) {
    return `${lead}<span class="news-tag risk-tag" title="${esc(STATE.active_handoff)} starts only from its own launcher, so ViceDeck's mod settings and files do not reach it.">not used with ${esc(STATE.active_handoff)}</span>`;
  }
  const mode = native && r.used ? " · Custom mode only" : "";
  const tip = native ? "Native launch uses the runtime's own settings, so mod settings apply only in Custom launch mode." : `Settings ${esc(rtName)} reads, from its source code.`;
  const text = short ? `${Number(r.used)}/${Number(r.total)} settings reach${native && r.used ? " · Custom only" : ""}` : `${Number(r.used)} of ${Number(r.total)} settings reach ${esc(rtName)}${mode}`;
  return `${lead}<span class="news-tag${cls}" title="${short ? `${Number(r.used)} of ${Number(r.total)} settings reach ${esc(rtName)}. ` : ""}${tip}">${text}</span>`;
}

function renderSettings() {
  const cfg = STATE.config;
  const pSel = $("settingPreset"); pSel.innerHTML = "";
  Object.entries(cfg.presets).forEach(([pid, p]) => { const o = document.createElement("option"); o.value = pid; o.textContent = p.label; if (pid === cfg.active_preset) o.selected = true; pSel.appendChild(o); });
  const rSel = $("settingRuntime"); rSel.innerHTML = "";
  cfg.runtimes.forEach((rt) => {
    if (rt.retired && rt.id !== cfg.active_runtime) return; // upstream gone: hide unless it is still selected
    const o = document.createElement("option"); o.value = rt.id;
    o.textContent = rt.name + (rt.retired ? " (retired)" : rt.prebuilt === false && !rt.exe_exists ? " (build only)" : "");
    if (rt.id === cfg.active_runtime) o.selected = true; rSel.appendChild(o);
  });

  $("settingConsole").value = cfg.console || "profile-s";
  $("settingWindowSize").value = cfg.window_size || "1280x720";
  $("settingDisplayMode").value = cfg.display_mode || (cfg.fullscreen ? "fullscreen" : "windowed");
  if ($("settingShaderBackend")) $("settingShaderBackend").value = cfg.shader_backend || "d3d12_native";
  if ($("settingDlssFsr")) $("settingDlssFsr").value = cfg.dlss_fsr_mode || "balanced";
  if ($("settingRaytracing")) $("settingRaytracing").value = cfg.raytracing_mode || "hybrid";
  if ($("settingFpsCap")) $("settingFpsCap").value = String(cfg.fps_cap ?? 0);
  if ($("settingTexPoolMb")) $("settingTexPoolMb").value = String(cfg.texture_streaming_mb ?? 2048);
  if ($("settingProcessPriority")) $("settingProcessPriority").value = cfg.process_priority || "high";
  if ($("settingLaunchArgs")) $("settingLaunchArgs").value = cfg.launch_args || "";
  if ($("settingAsyncCompute")) $("settingAsyncCompute").checked = cfg.async_compute !== false;
  if ($("settingLowLatency")) $("settingLowLatency").checked = cfg.low_latency_mode !== false;
  $("settingSmoothMotion").checked = !!cfg.smooth_motion;
  $("settingAutoEnter").checked = cfg.auto_enter_game !== false;
  if ($("settingCloseOnPlay")) $("settingCloseOnPlay").checked = !!cfg.close_launcher_on_play;

  const mp = cfg.multiplayer || {};
  if ($("settingMpEnabled")) $("settingMpEnabled").checked = mp.enabled !== false;
  if ($("settingMpNickname")) $("settingMpNickname").value = mp.nickname || "Pilot";
  if ($("settingMpRole")) $("settingMpRole").value = mp.role || "auto";
  if ($("settingMpPort")) $("settingMpPort").value = mp.bind_port || 18435;
  if ($("settingMpP2pPort")) $("settingMpP2pPort").value = mp.p2p_port || 18430;
  if ($("settingMpSecret")) { $("settingMpSecret").value = ""; $("settingMpSecret").placeholder = "Stored in .vicedeck.local.json — leave blank to keep, type __CLEAR__ to remove"; }
  if ($("settingMpTickrate")) $("settingMpTickrate").value = String(mp.tickrate || 60);
  if ($("settingMpRelay")) $("settingMpRelay").value = mp.relay_url || "";
  if ($("settingMpUpnp")) $("settingMpUpnp").checked = mp.nat_upnp !== false;
  if ($("settingMpUdp")) $("settingMpUdp").checked = mp.udp_discovery !== false;

  $("settingGameExe").value = cfg.game?.exe || "./workspace/miami-simulator/MiamiSimulator.exe";
  $("settingWorkspaceDir").value = cfg.workspace_dir || "./workspace";
  $("settingModsDir").value = cfg.game?.mods_dir || "./workspace/mods";
  if ($("settingSavesDir")) $("settingSavesDir").value = cfg.game?.saves_dir || "./workspace/saves";
  if ($("settingDataDir")) $("settingDataDir").value = cfg.game?.data_dir || "./workspace/data";
  if ($("settingCacheDir")) $("settingCacheDir").value = STATE.active_runtime_info?.cache_dir || "./workspace/cache";

  const ap = cfg.app_prefs || {};
  $("settingTrackerUrl").value = cfg.tracker_url || "";
  if ($("settingEditionName")) $("settingEditionName").value = cfg.edition_name || "ViceDeck";
  if ($("settingLauncherUpstream")) $("settingLauncherUpstream").value = cfg.launcher_upstream || "";
  if ($("settingLauncherBranch")) $("settingLauncherBranch").value = cfg.launcher_branch || "main";
  if ($("settingWindowMode")) $("settingWindowMode").value = ap.window_mode || "auto";
  if ($("settingAutoOpenBrowser")) $("settingAutoOpenBrowser").checked = ap.auto_open_browser !== false;
  if ($("settingAutoCheckUpdates")) $("settingAutoCheckUpdates").checked = ap.auto_check_updates !== false;
  if ($("settingAutoApplyUpdates")) $("settingAutoApplyUpdates").checked = !!ap.auto_apply_updates;
  if ($("settingDevWatchLogs")) $("settingDevWatchLogs").checked = !!ap.dev_watch_logs;
  if ($("settingLowOverheadMode")) $("settingLowOverheadMode").checked = ap.low_overhead_game_mode !== false;
  if ($("settingPinPCores")) $("settingPinPCores").checked = ap.pin_p_cores !== false;
  if ($("settingHighPerfPower")) $("settingHighPerfPower").checked = !!ap.high_perf_power_plan;
  if ($("settingAutoBackupSave")) $("settingAutoBackupSave").checked = ap.auto_backup_before_restore !== false;
  if ($("settingBackupBeforePlay")) $("settingBackupBeforePlay").checked = ap.backup_saves_before_play !== false;
  if ($("settingSharedFolderMode")) $("settingSharedFolderMode").checked = !!ap.shared_folder_mode;
  if ($("settingSharedFolderPath")) $("settingSharedFolderPath").value = ap.shared_folder_path || "";
  renderShaderCacheCard();

  $("effectiveEnvBox").textContent = Object.entries(STATE.effective_env).map(([k, v]) => `${k}=${v}`).join("\n");
  const chips = $("envCustomChips");
  if (chips) {
    chips.innerHTML = "";
    Object.entries(cfg.custom_env || {}).forEach(([k, v]) => {
      const chip = document.createElement("span");
      chip.className = "env-chip";
      chip.innerHTML = `${esc(k)}=${esc(v)} <button data-del-env="${esc(k)}" title="Remove override">×</button>`;
      chips.appendChild(chip);
    });
  }

  const wfList = $("workspaceFoldersList");
  if (wfList && Array.isArray(STATE.workspace_folders)) {
    wfList.innerHTML = "";
    STATE.workspace_folders.forEach((f) => {
      const r = document.createElement("div"); r.className = "save-row";
      r.innerHTML = `<span><strong>${esc(f.label)}</strong> <span class="muted">· ${f.exists ? `${Number(f.file_count || 0)} files` : "not initialized"}</span></span><button class="raised-btn raised-xs" data-open-ws="${esc(f.key)}">Open</button>`;
      wfList.appendChild(r);
    });
  }
  renderCustomizeSettings();
}

function openSetupWizard() {
  // The setup wizard lives in ui/guide.js (guided 4-step flow + tour).
  return window.VDGuide?.openWizard?.(1);
}

function renderMandySpotlight() {
  const btn = $("mandySetRuntimeBtn");
  if (!btn || !STATE?.config) return;
  const isActive = STATE.config.active_runtime === "project_mandy";
  btn.textContent = isActive ? "✓ Project Mandy Active" : "⚡ Activate Runtime";
  btn.classList.toggle("raised-play-sm", !isActive);
  btn.classList.toggle("raised-sm", isActive);
}

function renderRepositories() {
  const cfg = STATE.config;
  renderMandySpotlight();
  const tgt = $("combinerTarget"); tgt.innerHTML = "";
  STATE.runtimes_info.filter((r) => !r.standalone_only && !(r.license || "").includes("GPL-2.0")).forEach((r) => {
    const o = document.createElement("option"); o.value = r.id; o.textContent = r.name;
    if (r.id === cfg.active_runtime) o.selected = true; tgt.appendChild(o);
  });

  const src = $("combinerSource"), curSrc = src.value; src.innerHTML = "";
  cfg.tracked_repos.filter((r) => r.combinable).forEach((r) => {
    const o = document.createElement("option"); o.value = r.repo; o.textContent = `${r.repo} (${r.tag})`;
    if (r.repo === curSrc) o.selected = true; src.appendChild(o);
  });

  const tbody = $("workshopRepoTbody"); tbody.innerHTML = "";
  const rawList = communityTableRows(STATE.workshop_repos && STATE.workshop_repos.length ? STATE.workshop_repos : cfg.tracked_repos);
  const pinnedMap = new Set(cfg.tracked_repos.filter((x) => x.pinned).map((x) => x.repo.toLowerCase()));
  const featuredMap = new Set(cfg.tracked_repos.filter((x) => x.featured).map((x) => x.repo.toLowerCase()));
  const filtered = REPO_VENDOR_FILTER === "all"
    ? rawList
    : REPO_VENDOR_FILTER === "community"
      ? rawList.filter((r) => !!r.community)
    : REPO_VENDOR_FILTER === "candidates"
      ? communityCandidateRows(rawList)
    : REPO_VENDOR_FILTER === "pinned"
      ? rawList.filter((r) => !!r.pinned || pinnedMap.has((r.repo || "").toLowerCase()))
      : REPO_VENDOR_FILTER.startsWith("cat:")
        ? rawList.filter((r) => (r.category || "fork") === REPO_VENDOR_FILTER.slice(4))
        : rawList.filter((r) => (r.vendor || "cross") === REPO_VENDOR_FILTER);
  const list = [...filtered].sort((a, b) => {
    const aFeat = Number(!!a.featured || featuredMap.has((a.repo || "").toLowerCase()));
    const bFeat = Number(!!b.featured || featuredMap.has((b.repo || "").toLowerCase()));
    if (bFeat !== aFeat) return bFeat - aFeat;
    return Number(!!b.pinned || pinnedMap.has((b.repo || "").toLowerCase())) - Number(!!a.pinned || pinnedMap.has((a.repo || "").toLowerCase()));
  });
  const vendorLabels = { nvidia: "NVIDIA", amd: "AMD", cross: "CROSS", standalone: "STANDALONE" };
  const catLabels = { main: "MAIN", megafork: "MEGAFORK", fork: "FORK", standalone: "ISOLATED" };
  const newUpdRepos = new Set((UPDATES_STATE?.updates || []).filter((u) => u.status === "new").map((u) => u.repo));
  list.forEach((r) => {
    const isGpl2 = !r.combinable || (r.license && r.license.includes("GPL-2.0"));
    const isPinned = !!r.pinned || pinnedMap.has((r.repo || "").toLowerCase());
    const isFeatured = !!r.featured || featuredMap.has((r.repo || "").toLowerCase());
    const v = r.vendor || (isGpl2 ? "standalone" : "cross");
    const cat = r.category || (isGpl2 ? "standalone" : "fork");
    const hasUpd = newUpdRepos.has(r.repo);
    const snap = repoStat(r.repo);
    const starsTxt = r.stars ? `${r.stars}${r.commits7d ? ` / ${r.commits7d}c` : ""}` : (r.commits7d ? `${r.commits7d}c/7d` : (snap ? `★${snap.stars ?? 0}${snap.pushed_at ? ` · ${shortDate(snap.pushed_at)}` : ""}` : "-"));
    const catSlug = esc(String(cat).replace(/[^a-z0-9_-]/gi, ""));
    const vSlug = esc(String(v).replace(/[^a-z0-9_-]/gi, ""));
    const tr = document.createElement("tr");
    if (isFeatured) tr.className = "repo-row featured-repo";
    tr.innerHTML = `
      <td><input type="checkbox" class="repo-chk" data-repo-chk="${esc(r.repo)}" ${SELECTED_REPOS.has(r.repo) ? "checked" : ""} /></td>
      <td><button class="pin-star-btn ${isPinned ? "pinned" : ""}" data-pin-repo="${esc(r.repo)}" title="${isPinned ? "Unpin" : "Pin to Top"}">${isPinned ? "★" : "☆"}</button></td>
      <td><button class="repo-expand-btn" data-repo-expand="${esc(r.repo)}" title="Details & README">${EXPANDED_REPOS.has(r.repo) ? "▾" : "▸"}</button><strong>${esc(r.repo)}</strong>${r.family ? ` <span class="news-tag" title="Runtime family" style="margin-left:4px;">${esc(String(r.family).toUpperCase())}</span>` : ""}${isFeatured ? ` <span class="featured-badge">${esc(r.badge || "FEATURED")}</span>` : ""}${r.community || r.candidate ? communityBadgeHtml(r) : ""}${hasUpd ? ` <span class="news-tag" style="margin-left:4px;">NEW</span>` : ""}${r.risk_note ? ` <span class="news-tag risk-tag" title="${esc(r.risk_note)}">⚠ RISK</span>` : ""}${r.tag ? `<div class="repo-role">${esc(r.tag)}</div>` : ""}</td>
      <td><span class="cat-pill ${catSlug}">${esc(catLabels[cat] || cat.toUpperCase())}</span></td>
      <td><span class="vendor-pill ${vSlug}">${esc(vendorLabels[v] || v.toUpperCase())}</span></td>
      <td><span class="lic-pill ${isGpl2 ? "lic-gpl2" : "lic-gpl3"}"${r.community && r.firewall_reason ? ` title="${esc(r.firewall_reason)}"` : ""}>${esc(r.license || (r.community || r.candidate ? "UNKNOWN" : "GPL-3.0"))}</span></td>
      <td>${esc(starsTxt)}</td>
      <td>${r.community || r.candidate ? communityRowActionsHtml(r) : `<div class="pane-actions"><button class="raised-btn raised-xs" data-save-local-repo="${esc(r.repo)}" title="Keep a copy of this repo on this PC">Save</button><button class="raised-btn raised-xs" data-install-repo="${esc(r.repo)}">Install</button><button class="raised-btn raised-xs" data-fork-repo="${esc(r.repo)}">Fork</button><button class="raised-btn raised-xs" data-remove-repo="${esc(r.repo)}" title="Remove">×</button></div>`}</td>`;
    tbody.appendChild(tr);
    if (EXPANDED_REPOS.has(r.repo)) tbody.appendChild(buildRepoDetailRow(r));
  });
  renderCuratedSourceMeta();
  renderApprovals();
  renderMegaForkStudio();
}

function renderDiscoverResults() {
  const tbody = $("discoverResultsTbody");
  if (!tbody) return;
  if (!DISCOVER_RESULTS.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="muted">No matching repositories found. Try clearing filters or running again.</td></tr>`;
    return;
  }
  tbody.innerHTML = "";
  const vendorLabels = { nvidia: "NVIDIA", amd: "AMD", cross: "CROSS", standalone: "STANDALONE" };
  const catLabels = { main: "MAIN", megafork: "MEGAFORK", fork: "FORK", standalone: "ISOLATED" };
  DISCOVER_RESULTS.forEach((r) => {
    const tr = document.createElement("tr");
    const isFw = r.firewall_ok !== undefined ? !!r.firewall_ok : (r.combinable !== false && !/GPL-2\.0(-only)?$/i.test(String(r.license || "")));
    const reasons = (r.score_reasons || [r.source || "Ranked"]).slice(0, 3).join(" · ");
    const spd = Number(r.stars_per_day_7d || 0);
    const starsTxt = `${r.stars || 0}${r.commits7d ? ` / ${r.commits7d}c` : ""}${spd > 0 ? ` · +${spd}/day` : ""}`;
    const scoreVal = DISCOVER_SORT === "rising" ? Number(r.rising_score || 0) : Number(r.score || 50);
    const catSlug = esc(String(r.category || "fork").replace(/[^a-z0-9_-]/gi, ""));
    const vSlug = esc(String(r.vendor || "cross").replace(/[^a-z0-9_-]/gi, ""));
    tr.innerHTML = `
      <td><span class="score-badge" title="${DISCOVER_SORT === "rising" ? "Rising score" : "Score"}">${esc(String(scoreVal))}</span></td>
      <td><strong>${esc(r.repo)}</strong><div class="muted" style="font-size:10.5px;">${esc(r.tag || r.description || "")}</div></td>
      <td><span class="cat-pill ${catSlug}">${esc(catLabels[r.category || "fork"] || "FORK")}</span></td>
      <td><span class="vendor-pill ${vSlug}">${esc(vendorLabels[r.vendor || "cross"] || "CROSS")}</span></td>
      <td><span class="lic-pill ${isFw ? "lic-gpl3" : "lic-gpl2"}">${isFw ? "PASS" : "BLOCKED"}</span></td>
      <td>${esc(starsTxt)}</td>
      <td style="font-size:11px;color:var(--text-muted);">${esc(reasons)}</td>
      <td><div class="pane-actions">
        ${r.already_tracked ? `<span class="muted" style="font-size:11px;">Tracked ✓</span>` : `<button class="raised-btn raised-xs" data-track-disc="${esc(encodeURIComponent(JSON.stringify(r)))}">+ Track</button>`}
        <button class="raised-btn raised-xs" data-install-repo="${esc(r.repo)}">Clone</button>
        ${isFw ? `<button class="raised-btn raised-xs" data-mf-add="${esc(r.repo)}">+ MegaFork</button>` : ""}
      </div></td>`;
    tbody.appendChild(tr);
  });
}

async function runDiscoverAlgo() {
  const btn = $("runDiscoverBtn");
  if (btn) btn.textContent = "Searching...";
  const res = await api("/api/workshop/discover", "POST", {
    query: $("discoverQueryInput")?.value || "",
    vendor: $("discoverVendorSel")?.value || "all",
    category: $("discoverCatSel")?.value || "all",
    include_forks: $("discoverForksChk")?.checked !== false,
    include_portwatch: $("discoverPwChk")?.checked !== false,
    sort: $("discoverSortSel")?.value || "score",
  });
  if (btn) btn.textContent = "Run Discovery Algo";
  if (res.ok) {
    DISCOVER_RESULTS = res.results || [];
    DISCOVER_SORT = res.sort === "rising" ? "rising" : "score";
    const risingNote = DISCOVER_SORT === "rising" ? ` · Rising by ★/day over 7d (${Number(res.history_days || 0)} day(s) of history)` : "";
    $("discoverStatusMeta").textContent = `${res.count || DISCOVER_RESULTS.length} ranked repo(s)${res.portwatch_updated ? ` · PortWatch synced` : ""}${res.rate_limited ? " · GitHub rate-limit fallback active" : ""}${risingNote}`;
    renderDiscoverResults();
  } else showToast(res.error || "Discovery failed.");
}

function switchUpdInnerTab(sub) {
  document.querySelectorAll("#updInnerTabs .seg-btn[data-updtab]").forEach((b) => b.classList.toggle("active", b.dataset.updtab === sub));
  document.querySelectorAll(".upd-pane").forEach((p) => p.classList.toggle("active", p.id === `updPane-${sub}`));
}

function renderUpdatesSensor() {
  renderUpdatesPill();
  if (!UPDATES_STATE) return;
  const allItems = UPDATES_STATE.updates || [];
  const newCount = allItems.filter((u) => u.status === "new").length;
  if ($("updCountPill")) $("updCountPill").textContent = `${newCount} New Update${newCount === 1 ? "" : "s"}`;
  const pendingApp = (APPROVALS || []).filter((a) => a.status === "pending").length;
  if ($("updApprovalPill")) $("updApprovalPill").textContent = `${pendingApp} Pending Approval${pendingApp === 1 ? "" : "s"}`;

  const meta = $("updatesMetaLabel");
  if (meta) meta.textContent = `Checked ${UPDATES_STATE.last_checked || "now"} · Snapshot ${(UPDATES_STATE.tracker_updated || "Live").slice(0, 10)}`;
  const pwLbl = $("pwUpdatedLabel");
  if (pwLbl) pwLbl.textContent = UPDATES_STATE.tracker_updated ? `Snapshot ${(UPDATES_STATE.tracker_updated || "").slice(0, 10)}` : "Live Tracker";

  const showAll = $("updShowAllChk")?.checked !== false;
  const listEl = $("updatesSensorList");
  if (listEl) {
    listEl.innerHTML = "";
    const items = showAll ? allItems : allItems.filter((u) => u.status === "new");
    if (!items.length) {
      listEl.innerHTML = `<div class="muted">No upstream updates matching this filter. Click <strong>↻ Check Updates</strong> to poll PortWatch &amp; tracked GitHub commits.</div>`;
    } else {
      items.forEach((u) => {
        const row = document.createElement("div"); row.className = "upd-item-row";
        const isDone = u.status !== "new";
        let actions = "";
        if (isDone) {
          actions = `<span class="lic-pill ${u.status === "integrated" ? "lic-gpl3" : ""}">${esc(String(u.status || "").toUpperCase())}</span>`;
        } else if (u.firewall_ok === false) {
          actions = `<span class="lic-pill lic-gpl2">GPL-2.0 Isolated</span>
                     <button class="raised-btn raised-xs" data-upd-act="pull_runtime" data-upd-id="${esc(u.id)}" data-upd-repo="${esc(u.repo)}" data-upd-sha="${esc(u.sha || "HEAD")}">Pull Standalone</button>
                     <button class="raised-btn raised-xs" data-upd-dismiss="${esc(u.id)}" title="Dismiss">×</button>`;
        } else {
          actions = `<button class="raised-btn raised-xs" data-upd-act="queue_approval" data-upd-id="${esc(u.id)}" data-upd-repo="${esc(u.repo)}" data-upd-sha="${esc(u.sha || "HEAD")}">Queue Approval</button>
                     <button class="raised-btn raised-xs" data-upd-act="pull_runtime" data-upd-id="${esc(u.id)}" data-upd-repo="${esc(u.repo)}" data-upd-sha="${esc(u.sha || "HEAD")}">Pull</button>
                     <button class="raised-btn raised-xs" data-upd-dismiss="${esc(u.id)}" title="Dismiss">×</button>`;
        }
        const catSlug = esc(String(u.category || "fork").replace(/[^a-z0-9_-]/gi, ""));
        row.innerHTML = `
          <div class="upd-item-main">
            <div class="upd-item-title">
              <span class="cat-pill ${catSlug}">${esc(u.source || "Update")}</span>
              <strong>${esc(u.repo)}</strong>
              <code>${esc(u.sha || "HEAD")}</code>
              ${u.commits7d ? `<span class="muted" style="font-size:11px;">· ${Number(u.commits7d)} commits/7d</span>` : ""}
            </div>
            <div class="upd-item-desc" title="${esc(u.subject || "")}">${esc(u.subject || "Upstream push detected")}</div>
          </div>
          <div class="upd-item-actions">${actions}</div>`;
        listEl.appendChild(row);
      });
    }
  }

  const pwBox = $("portwatchChangesBox");
  if (pwBox) {
    pwBox.innerHTML = "";
    const ch = UPDATES_STATE.portwatch_changes || [];
    const cands = UPDATES_STATE.portwatch_candidates || [];
    const trackedSet = new Set(((STATE?.config?.tracked_repos) || []).map((r) => String(r.repo || "").toLowerCase()));
    if (!ch.length && !cands.length) {
      pwBox.innerHTML = `<div class="muted">Click <strong>↻ Check Updates</strong> to fetch PortWatch Scout changes &amp; candidates.</div>`;
    } else {
      if (cands.length) {
        const hdr = document.createElement("div"); hdr.className = "upd-section-lbl"; hdr.textContent = "RISING SCOUT CANDIDATES";
        pwBox.appendChild(hdr);
        cands.slice(0, 8).forEach((c) => {
          const isWatched = trackedSet.has(String(c.repo || "").toLowerCase());
          const d = document.createElement("div"); d.className = "upd-item-row";
          const btnHtml = isWatched
            ? `<span class="status-badge">✓ Watching</span>`
            : `<button class="raised-btn raised-xs" data-track-cand="${esc(c.repo)}" data-cand-tag="${esc(c.name || c.repo)}">+ Track</button>`;
          d.innerHTML = `<div class="upd-item-main"><div class="upd-item-title"><span class="cat-pill megafork">CANDIDATE</span> <strong>${esc(c.repo)}</strong> <span class="muted">(${Number(c.stars || 0)}★)</span></div><div class="upd-item-desc" title="${esc(c.description || "")}">${esc(c.description || "Community PortWatch candidate")}</div></div><div class="upd-item-actions">${btnHtml}</div>`;
          pwBox.appendChild(d);
        });
      }
      if (ch.length) {
        const hdr2 = document.createElement("div"); hdr2.className = "upd-section-lbl"; hdr2.style.marginTop = "10px"; hdr2.textContent = "TRACKER CHANGELOG";
        pwBox.appendChild(hdr2);
        ch.slice(0, 8).forEach((x) => {
          const d = document.createElement("div"); d.className = "upd-item-row";
          d.innerHTML = `<div class="upd-item-main"><div class="upd-item-title"><span class="news-tag">${esc((x.kind || "CHANGE").toUpperCase())}</span> <span>${esc(x.text || "")}</span> <span class="muted">(${esc(x.date || "")})</span></div></div>`;
          pwBox.appendChild(d);
        });
      }
    }
  }
}

async function loadUpdatesStatus() {
  const res = await api("/api/updates/status");
  if (res.ok) { UPDATES_STATE = res; renderUpdatesSensor(); }
}

function renderMegaForkStudio() {
  if (!STATE?.config) return;
  const baseSel = $("mfBaseSelect"), srcList = $("mfSourcesList");
  if (!baseSel || !srcList) return;
  const tracked = STATE.config.tracked_repos || [];
  const curBase = baseSel.value || "";
  baseSel.innerHTML = "";
  const mains = tracked.filter((r) => (r.category === "main" || r.category === "megafork") && r.combinable !== false);
  const baseCandidates = [...(mains.length ? mains : tracked.filter((r) => r.combinable !== false))];
  baseCandidates.forEach((r) => {
    const o = document.createElement("option");
    o.value = r.repo;
    o.textContent = `${r.repo} (${r.tag || r.vendor})`;
    if (r.repo === curBase) o.selected = true;
    baseSel.appendChild(o);
  });

  const recommendedForks = new Set(["PastiiJay/klbf-lab", "Androtim/MiniVI", "fxceless/victory-fork", "trustno1-coder/VIctory-NVIDIA"]);
  const checkedBefore = new Set(Array.from(srcList.querySelectorAll("input:checked")).map((i) => i.value));
  srcList.innerHTML = "";
  const order = { fork: 0, megafork: 1, main: 2, standalone: 3 };
  [...tracked].sort((a, b) => (order[a.category || "fork"] ?? 9) - (order[b.category || "fork"] ?? 9)).forEach((r) => {
    const isFw = r.combinable !== false && !(r.license || "").includes("GPL-2.0");
    const row = document.createElement("label"); row.className = "mf-source-row";
    const defChk = checkedBefore.size ? checkedBefore.has(r.repo) : (isFw && recommendedForks.has(r.repo));
    row.innerHTML = `
      <span style="display:flex;align-items:center;gap:7px;min-width:0;">
        <input type="checkbox" class="mf-src-chk" value="${esc(r.repo)}" ${defChk ? "checked" : ""} ${isFw ? "" : "disabled"} />
        <strong style="font-size:11.5px;">${esc(r.repo)}</strong>
        <span class="muted" style="font-size:10.5px;">${esc(r.tag || "")}</span>
      </span>
      <span class="lic-pill ${isFw ? "lic-gpl3" : "lic-gpl2"}">${isFw ? "PASS" : "GPL-2.0 BLOCK"}</span>`;
    srcList.appendChild(row);
  });
}

// Engine lines look like "2026-11-28T22:36:03.107Z  INFO target: message". Important view keeps ViceDeck's own
// lines ([launcher], [watch], ...), warnings, errors and plain lines (panics, prompts); Everything shows all output.
const LOG_TRACE_RE = /^(\d{4}-\d\d-\d\dT[\d:.]+Z)\s+(TRACE|DEBUG|INFO|WARN|ERROR)\s+([\w:]+):?\s?(.*)$/;
function logLineInfo(line) {
  const m = LOG_TRACE_RE.exec(line);
  if (m) return { level: m[2].toLowerCase(), time: m[1].slice(11, 19), src: m[3].replace(/^victory_gpu::/, ""), msg: m[4] };
  const tag = /^\[(\w[\w:-]*)\]/.exec(line);
  const lvl = /\b(error|panic|failed|fatal)\b/i.test(line) ? "error" : tag ? "vd" : line.startsWith(" ") ? "info" : "plain";
  return { level: lvl, time: "", src: tag ? tag[1] : "", msg: line };
}
function renderLogs() {
  const pre = $("drawerLog"); if (!pre || !STATE) return;
  const f = ($("logFilterInput")?.value || "").trim().toLowerCase();
  const mode = $("logLevelSel")?.value || "important";
  const atBottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 40;
  const esc = (t) => String(t).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const rows = [];
  for (const l of STATE.log_tail || []) {
    if (f && !l.toLowerCase().includes(f)) continue;
    const i = logLineInfo(l);
    if (mode === "important" && (i.level === "info" || i.level === "debug" || i.level === "trace")) continue;
    if (mode === "problems" && !(i.level === "warn" || i.level === "error")) continue;
    rows.push(`<span class="lg lg-${i.level}">${i.time ? `<span class="lg-t">${i.time}</span> ` : ""}${i.src && i.time ? `<span class="lg-s">${esc(i.src)}</span> ` : ""}${esc(i.time ? i.msg : l)}</span>`);
  }
  const hidden = (STATE.log_tail || []).length - rows.length;
  pre.innerHTML = rows.slice(-200).join("\n") + (mode !== "all" && hidden > 0 && !f ? `\n<span class="lg lg-note">${hidden} engine detail line(s) hidden. Pick "Everything" to see them.</span>` : "");
  if (atBottom) pre.scrollTop = pre.scrollHeight;
}

function scheduleRenderLogs() {
  if (LOG_RENDER_TIMER) return;
  LOG_RENDER_TIMER = setTimeout(() => { LOG_RENDER_TIMER = null; if ($("tab-dev")?.classList.contains("active")) renderLogs(); }, 220);
}

async function loadRsiRuns() {
  const tbody = $("rsiRunsTbody"); if (!tbody) return;
  const res = await api("/api/rsi-runs"); if (!res.ok) return;
  tbody.innerHTML = res.runs.length ? "" : `<tr><td colspan="7" class="muted">No telemetry runs recorded under ./workspace/runs yet.</td></tr>`;
  res.runs.forEach((r) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td><strong>${esc(r.run_name)}</strong><div class="muted" style="font-size:10.5px;">${esc(r.mtime)}</div></td><td>${esc(r.console)}</td><td>${esc(r.elapsed_s)}s</td><td>${esc(r.peak_vram_mb)} MB</td><td>${esc(r.peak_ws_mb)} MB / ${esc(r.peak_priv_mb)} MB</td><td>${esc(r.pso_before_kb)} → ${esc(r.pso_after_kb)} KB</td><td><strong>${esc(r.non_black_count)}</strong> / ${esc(r.captured_count)}</td>`;
    tbody.appendChild(tr);
  });
}

function renderAgentsRoster() {
  const grid = $("agentRosterGrid");
  const sel = $("targetAgentSelect");
  const agents = Array.isArray(STATE?.agents) ? STATE.agents : (Array.isArray(STATE?.config?.agents) ? STATE.config.agents : []);

  if (sel) {
    const prev = sel.value;
    sel.innerHTML = "";
    if (!agents.length) {
      const o = document.createElement("option");
      o.value = "";
      o.textContent = "No agents configured — add one above";
      sel.appendChild(o);
    } else {
      agents.forEach((a) => {
        const o = document.createElement("option");
        o.value = a.id;
        o.textContent = `${a.owner_type === "friend" ? "[FRIEND]" : "[MINE]"} ${a.name} (${a.role || "custom"} · ${a.transport || "heuristic"})`;
        if (a.id === prev) o.selected = true;
        sel.appendChild(o);
      });
    }
  }

  if (!grid) return;
  const filtered = agents.filter((a) => AGENT_FILTER === "all" || (a.owner_type || "mine") === AGENT_FILTER);
  grid.innerHTML = "";
  if (!filtered.length) {
    grid.innerHTML = `<div class="muted" style="font-size:12px;">No agents match this filter. Click <strong>+ Add My Agent</strong>, <strong>+ Add Friend Agent</strong>, or <strong>Import Agent Card</strong> above.</div>`;
    return;
  }

  filtered.forEach((a) => {
    const card = document.createElement("div");
    card.className = "agent-card";
    const ownerType = a.owner_type === "friend" ? "friend" : "mine";
    const ownerLabel = ownerType === "friend" ? "FRIEND" : "MINE";
    const ping = AGENT_PING_STATUS[a.id];
    let pingBadge = "";
    if (ping) {
      const pCls = ping.ok ? (a.transport === "heuristic" ? "heuristic" : "online") : "offline";
      const pTxt = ping.ok ? `${a.transport === "heuristic" ? "HEURISTIC" : "ONLINE"} (${Number(ping.latency_ms ?? 0)}ms)` : "OFFLINE";
      pingBadge = `<span class="agent-ping-pill ${pCls}" title="${esc(ping.detail || "")}">${esc(pTxt)}</span>`;
    }
    const ep = a.endpoint ? `<div class="muted" style="font-size:11px;word-break:break-all;">Endpoint: <code>${esc(a.endpoint)}</code></div>` : "";
    const handleTxt = a.owner_handle ? ` · ${esc(a.owner_handle)}` : "";
    const keyBadge = `<span class="muted" style="font-size:11px;">${a.has_key ? "Key Saved ✓" : "No Key"}</span>`;
    card.innerHTML = `
      <div class="agent-card-head">
        <div style="min-width:0;">
          <div style="font-weight:800;color:#f4f6fa;font-size:13px;">${esc(a.name)}</div>
          <div class="muted" style="font-size:11px;margin-top:2px;">${esc(a.transport || "heuristic")} · ${esc(a.model || "default")}${handleTxt}</div>
        </div>
        <div style="display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end;">
          <span class="agent-owner-pill ${ownerType}">${ownerLabel}</span>
          <span class="agent-role-badge">${esc(a.role || "custom")}</span>
          ${pingBadge}
        </div>
      </div>
      ${ep}
      <div class="muted" style="font-size:11.5px;line-height:1.35;">${esc(a.system_prompt || "General ViceDeck assistant.")}</div>
      <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">${keyBadge}</div>
      <div class="agent-card-actions">
        <button class="raised-btn raised-xs" data-ping-agent="${esc(a.id)}">Ping</button>
        <button class="raised-btn raised-play-sm" style="height:27px;padding:0 10px;font-size:11.5px;" data-use-agent="${esc(a.id)}">Use</button>
        <button class="raised-btn raised-xs" data-share-agent="${esc(a.id)}">Share Peer</button>
        <button class="raised-btn raised-xs" data-copy-agent="${esc(a.id)}">Copy Card</button>
        <button class="raised-btn raised-xs" data-edit-agent="${esc(a.id)}">Edit</button>
        <button class="raised-btn raised-xs" data-delete-agent="${esc(a.id)}">Delete</button>
      </div>`;
    grid.appendChild(card);
  });
}

function renderLocalRepoVault() {
  const repos = Array.isArray(STATE?.local_repos) ? STATE.local_repos : [];
  const gitSel = $("devGitRepoSelect");
  if (gitSel) {
    const prev = gitSel.value || "launcher";
    gitSel.innerHTML = "";
    [
      { value: "launcher", label: "ViceDeck (UI & Backend)" },
      { value: "runtime", label: "Active Runtime Fork" },
    ].forEach((opt) => {
      const o = document.createElement("option");
      o.value = opt.value;
      o.textContent = opt.label;
      gitSel.appendChild(o);
    });
    repos.forEach((lr) => {
      const key = lr.repo_key || `local:${lr.slug}`;
      const o = document.createElement("option");
      o.value = key;
      o.textContent = `Local: ${lr.name || lr.slug} (${lr.branch || "main"})`;
      gitSel.appendChild(o);
    });
    if (Array.from(gitSel.options).some((o) => o.value === prev)) gitSel.value = prev;
  }

  const grid = $("localRepoVaultGrid");
  if (!grid) return;
  grid.innerHTML = "";
  if (!repos.length) {
    grid.innerHTML = `<div class="muted" style="font-size:12px;">No local repositories in <code>./workspace/repos/</code> yet. Create one or clone/pull any GitHub repo above!</div>`;
    return;
  }
  repos.forEach((lr) => {
    const key = lr.repo_key || `local:${lr.slug}`;
    const slug = lr.slug || lr.name || "";
    const card = document.createElement("div");
    card.className = "local-repo-card";
    const originTxt = lr.origin_url ? `<div class="muted" style="font-size:11px;word-break:break-all;">Origin: <code>${esc(lr.origin_url)}</code></div>` : `<div class="muted" style="font-size:11px;">Local-only repo (no remote set)</div>`;
    const commitTxt = lr.last_commit ? `<div class="muted" style="font-size:11px;">${esc(lr.last_commit)}</div>` : "";
    card.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
        <strong style="font-size:13px;color:#f4f6fa;">${esc(lr.name || slug)}</strong>
        <span class="news-tag">${esc(lr.branch || "main")}</span>
      </div>
      <div class="local-repo-meta">
        <span>Dirty: <strong>${Number(lr.dirty_count || 0)}</strong></span>
        <span>· Size: <strong>${Number(lr.size_mb || 0)} MB</strong></span>
      </div>
      ${originTxt}
      ${commitTxt}
      <div class="pane-actions" style="margin-top:auto;">
        <button class="raised-btn raised-play-sm" style="height:27px;padding:0 10px;font-size:11.5px;" data-use-local-repo="${esc(key)}">Use in Git</button>
        <button class="raised-btn raised-xs" data-pull-local-repo="${esc(key)}">Pull ↓</button>
        <button class="raised-btn raised-xs" data-export-local-repo="${esc(slug)}">Export ZIP</button>
      </div>`;
    grid.appendChild(card);
  });
}

async function loadGitDetails() {
  const repoKey = $("devGitRepoSelect")?.value || "launcher";
  const res = await api(`/api/dev/git-details?repo=${encodeURIComponent(repoKey)}`);
  if (!res.ok) { $("devGitSummary").textContent = res.error; $("devGitLogBox").textContent = ""; return; }
  $("devGitSummary").textContent = `${res.label || repoKey} · Branch: ${res.branch || "--"} · Dirty: ${res.dirty_count ?? 0}`;
  const rSel = $("devRemoteSelect"); rSel.innerHTML = "";
  const remotes = Array.isArray(res.remotes) && res.remotes.length ? res.remotes : ["origin"];
  remotes.forEach((rem) => {
    const rName = typeof rem === "string" ? rem : (rem?.name || "origin");
    const o = document.createElement("option");
    o.value = rName;
    o.textContent = typeof rem === "object" && rem?.url ? `${rName} (${rem.url})` : rName;
    rSel.appendChild(o);
  });
  const originObj = remotes.find((rem) => typeof rem === "object" && rem?.name === "origin");
  if ($("devRemoteUrlInput") && document.activeElement !== $("devRemoteUrlInput")) {
    $("devRemoteUrlInput").value = res.origin_url || originObj?.url || "";
  }
  const statusBlock = (res.status_lines || []).length ? `Pending:\n${res.status_lines.join("\n")}\n\n` : "Working tree clean.\n\n";
  $("devGitLogBox").textContent = `${statusBlock}Recent commits:\n${(res.commits || []).join("\n")}`;
}

function renderAll() {
  if (!STATE) return;
  applyUserCustomization(STATE.config);
  renderAutoUpdateBanner();
  renderCrashTriageBanner();
  renderStatusControls(STATE.status, STATE.hw, STATE.telemetry);
  renderTopHeroAndFooter();
  renderHomeLower();
  renderDevRuntimesAndMilestones();
  renderLocalRepoVault();
  renderAgentsRoster();
  renderModsFull();
  renderSettings();
  renderRepositories();
  renderLogs();
  renderCommunityBits();
}

function openConfigModal(modId) {
  const mod = STATE.config.mods.find((m) => m.id === modId); if (!mod) return;
  EDITING_MOD_ID = modId; $("modalTitle").textContent = `${mod.name} — Configure`;
  const body = $("modalBody"); body.innerHTML = `<p class="sub">${esc(mod.description)}</p>`;
  (mod.config_fields || []).forEach((f) => {
    const wrap = document.createElement("label"); wrap.style.display = "flex"; wrap.style.flexDirection = "column"; wrap.style.gap = "4px";
    wrap.textContent = `${f.label} (${f.key})`;
    if (f.type === "select" && Array.isArray(f.options)) {
      const sel = document.createElement("select"); sel.className = "grey-input"; sel.dataset.cfgKey = f.key;
      f.options.forEach((opt) => { const o = document.createElement("option"); o.value = opt; o.textContent = opt; if (String(opt) === String(f.value)) o.selected = true; sel.appendChild(o); });
      wrap.appendChild(sel);
    } else {
      const inp = document.createElement("input"); inp.className = "grey-input"; inp.value = f.value; inp.dataset.cfgKey = f.key;
      wrap.appendChild(inp);
    }
    body.appendChild(wrap);
  });
  $("configModal").classList.remove("hidden");
}

let SEARCH_HITS = [];
function handleSearch(query) {
  const box = $("searchResults"), raw = query.trim(), q = raw.toLowerCase();
  if (!q || !STATE) { box.classList.add("hidden"); return; }
  const hits = [];
  if (raw.includes("github.com/") || /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(raw)) {
    hits.push({ label: `+ Watch '${raw}' in Your Edition`, kind: "Watch Repo", fn: async () => { await submitWatchedRepos(raw, true); } });
  }
  // Command palette (Ctrl+K): actions first, then mods / runtimes / repos. ">" lists every action.
  const goSettings = (sub) => { switchTab("settings"); if (typeof switchSettingsSubTab === "function") switchSettingsSubTab(sub); };
  const running = STATE.status === "RUNNING";
  const cmds = [
    running
      ? { match: "stop quit close game", label: "Stop the game", kind: "Action", fn: () => $("footerStopBtn")?.click() }
      : { match: "play launch start game run", label: "Play (start the game)", kind: "Action", fn: () => $("footerPlayBtn")?.click() },
    { match: "focus center game window pop out", label: "Focus the game window", kind: "Action", fn: () => $("focusGameBtn")?.click() },
    { match: "logs log output console process", label: "Open the process log", kind: "Action", fn: () => { switchTab("dev"); if (typeof switchDevSubTab === "function") switchDevSubTab("viewport"); setTimeout(() => $("logFilterInput")?.focus(), 60); } },
    { match: "preflight check verify problems", label: "Run preflight checks", kind: "Action", fn: () => { goSettings("workspace"); setTimeout(() => $("runPreflightBtn")?.click(), 60); } },
    { match: "benchmark bench fps test performance", label: "Open benchmark", kind: "Action", fn: () => { goSettings("workspace"); setTimeout(() => $("benchCard")?.scrollIntoView({ behavior: "smooth", block: "start" }), 80); } },
    { match: "graphics preset upscaler fsr launch mode settings", label: "Graphics & launch settings", kind: "Tab", fn: () => goSettings("graphics") },
    { match: "history sessions last played", label: "Session history (Home)", kind: "Tab", fn: () => { switchTab("home"); setTimeout(() => document.querySelector("[data-hgc-history]")?.click(), 80); } },
    { match: "setup wizard guide game folder", label: "Open the setup wizard", kind: "Action", fn: () => (window.VDGuide?.openWizard ? window.VDGuide.openWizard(1) : switchTab("guide")) },
    { match: "update upgrade new version", label: "Check for ViceDeck updates", kind: "Action", fn: () => ($("restartUpdateBtn") ? $("restartUpdateBtn").click() : openRestartUpdateModal()) },
    { match: "paths files folders game folder workspace", label: "Paths & files", kind: "Tab", fn: () => goSettings("workspace") },
    { match: "background wallpaper image home", label: "Change Home background", kind: "Tab", fn: () => { goSettings("customize"); setTimeout(() => $("homeBgCard")?.scrollIntoView({ behavior: "smooth", block: "start" }), 80); } },
    { match: "fork", label: "Fork ViceDeck / Customize Edition (⑂)", kind: "Action", fn: () => openEasyForkModal("launcher") },
    { match: "megafork", label: "Open MegaFork Studio", kind: "Tab", fn: () => { switchTab("repositories"); switchRepoSubTab("megafork"); } },
    { match: "discover", label: "Run Repo Discovery Algo", kind: "Tab", fn: () => { switchTab("repositories"); switchRepoSubTab("discover"); } },
  ];
  // The user's quick shortcuts (Settings → Customize) are palette commands now that Home has no button row.
  const ucs = (STATE.config.ui_customization || {}).custom_shortcuts;
  (Array.isArray(ucs) ? ucs : []).forEach((sc) => {
    const label = String(sc.label || "").replace(/^[^\w]+\s*/, "").trim() || String(sc.action || "Shortcut");
    if (cmds.some((c) => c.label.toLowerCase().startsWith(label.toLowerCase()))) return;
    cmds.push({ match: label.toLowerCase(), label, kind: "Shortcut", fn: () => runHomeShortcut(String(sc.action || "tab:home")) });
  });
  const cq = q.replace(/^>\s*/, "");
  cmds.forEach((c) => { if (q.startsWith(">") || c.match.split(" ").some((w) => w.startsWith(cq) || cq.startsWith(w)) || c.label.toLowerCase().includes(cq)) hits.push(c); });
  STATE.runtimes_info.forEach((r) => {
    if (r.id === STATE.config.active_runtime) return;
    if (r.name.toLowerCase().includes(cq) || (cq.length >= 3 && "switch runtime".includes(cq))) {
      hits.push({ label: `Switch runtime to ${r.name.split(" (")[0]}`, kind: STATE.compat?.[r.id]?.label || "Runtime", fn: async () => {
        const res = await api("/api/settings", "POST", { active_runtime: r.id });
        if (res.ok) { STATE = res.state; renderAll(); showToast(`Active runtime: ${r.name.split(" (")[0]}`); } else showToast(res.error || "Could not switch runtime.");
      } });
    }
  });
  STATE.config.mods.forEach((m) => { if (m.name.toLowerCase().includes(q)) hits.push({ label: m.name, kind: "Mod", tab: "mods" }); });
  STATE.config.tracked_repos.forEach((f) => { if (f.repo.toLowerCase().includes(q)) hits.push({ label: f.repo, kind: "Repo", tab: "repositories" }); });
  (CHAT?.rooms || []).forEach((r) => { if (r.name.toLowerCase().includes(q)) hits.push({ label: `#${r.name}`, kind: "Chat", tab: "messages" }); });
  SEARCH_HITS = hits;
  box.innerHTML = hits.length ? "" : `<div class="search-row"><span class="muted">No matches</span></div>`;
  hits.slice(0, q.startsWith(">") ? 14 : 9).forEach((h) => {
    const row = document.createElement("div"); row.className = "search-row";
    row.innerHTML = `<span>${esc(h.label)}</span><span class="search-kind">${esc(h.kind)}</span>`;
    row.addEventListener("click", async () => {
      box.classList.add("hidden"); $("globalSearchInput").value = "";
      if (h.fn) await h.fn();
      else switchTab(h.tab);
    });
    box.appendChild(row);
  });
  box.classList.remove("hidden");
}

async function submitWatchedRepos(rawText, pin = true) {
  const clean = String(rawText || "").trim();
  if (!clean) return showToast("Paste a GitHub URL or owner/repo first.");
  COMMUNITY_LAST_DROP = clean;
  const r = await api("/api/workshop/import-repos", "POST", { text: clean, pin });
  if (r.ok) {
    STATE = r.state;
    if ($("pasteRepoInput")) $("pasteRepoInput").value = "";
    renderAll();
    switchTab("repositories");
    switchRepoSubTab("tracked");
    showToast(`Watched ${r.added || 0} new / ${r.updated || 0} updated repo(s)!`);
  } else showToast(r.error || "Failed to import repos.");
}

async function checkLauncherUpdate(silent = false) {
  const ch = $("updateChannelSel")?.value || STATE?.config?.app_prefs?.update_channel || "branch";
  window.VDUpdate?.setChecking();
  const res = await api(`/api/launcher/update-check?channel=${encodeURIComponent(ch)}`);
  if (!res.ok) { window.VDUpdate?.checkFailed(res); return res; }
  LAUNCHER_UPD_INFO = res;
  if (STATE) STATE.launcher_update = res;
  if (res.remote_sha && res.remote_sha !== LAST_SEEN_UPDATE_SHA) {
    AUTO_UPDATE_BANNER_DISMISSED = false;
    LAST_SEEN_UPDATE_SHA = res.remote_sha;
  }
  renderAutoUpdateBanner(res);
  const chSel = $("updateChannelSel");
  if (chSel && res.channel) chSel.value = res.channel;
  const rlBadge = $("ruRateLimitBadge");
  const rl = res.rate_limit || STATE?.rate_limit;
  if (rlBadge) {
    if (rl && rl.limit != null) {
      rlBadge.textContent = `API Quota: ${Number(rl.remaining ?? 0)}/${Number(rl.limit ?? 60)}`;
    } else {
      rlBadge.textContent = "API Quota: --/--";
    }
  }
  const box = $("ruStatusBox");
  if (box) {
    if (res.needs_upstream_config) {
      box.textContent = `${res.check_error || "Configure your published GitHub owner/repo (or full URL) above to pull updates, or install a local update ZIP."}\nChannel: ${(res.channel || ch).toUpperCase()} | Mode: ${res.mode.toUpperCase()} | Local: ${res.local_sha || "--"}`;
    } else {
      box.textContent = `Upstream: ${res.upstream} (${res.branch} · ${(res.channel || ch).toUpperCase()} · ${res.mode.toUpperCase()}) | Local: ${res.local_sha || "--"} | Remote: ${res.remote_sha || (res.check_error || "offline")}${res.remote_subject ? ` — ${res.remote_subject}` : ""}`;
    }
  }
  const clBox = $("ruChangelogList");
  if (clBox) {
    const commits = Array.isArray(res.changelog) ? res.changelog.slice(0, 8) : [];
    clBox.innerHTML = commits.length
      ? commits.map((c) => `<div class="commit-row"><div><span class="commit-sha">${esc(c.sha || "")}</span> ${esc(c.message || "")}</div><span class="muted" style="font-size:11px;white-space:nowrap;">${esc(c.author || "")}${c.date ? ` · ${esc(c.date)}` : ""}</span></div>`).join("")
      : `<div class="muted" style="font-size:11.5px;">No recent changelog commits loaded yet.</div>`;
  }
  const rbBtn = $("rollbackUpdateBtn");
  const hasBackups = (Array.isArray(res.backups) ? res.backups.length : Number(res.backup_count || 0)) > 0 || (STATE?.update_backups?.length || 0) > 0;
  if (rbBtn) rbBtn.classList.toggle("hidden", !hasBackups);
  if ($("ruUpstreamInput") && document.activeElement !== $("ruUpstreamInput")) $("ruUpstreamInput").value = res.upstream || "";
  if (!silent) showToast(res.update_available ? `Update available (${res.remote_sha})!` : (res.needs_upstream_config ? "Set your published GitHub upstream repo or use a local update ZIP." : "Checked main ViceDeck repo."));
  return res;
}

function openEasyForkModal(target = "launcher", presetSlug = "") {
  if ($("easyForkTargetSel")) $("easyForkTargetSel").value = target;
  if ($("easyForkEditionInput")) $("easyForkEditionInput").value = STATE?.config?.edition_name || "ViceDeck";
  if (presetSlug && $("easyForkRepoInput")) $("easyForkRepoInput").value = presetSlug.split("/").pop() || "vicedeck";
  else if ($("easyForkRepoInput") && !$("easyForkRepoInput").value) $("easyForkRepoInput").value = target === "launcher" ? "vicedeck" : "my-megafork";
  if (presetSlug && $("easyForkStatusMsg")) LAST_FORK_BROWSER_URL = `https://github.com/${presetSlug}/fork`;
  if (target === "launcher") communityForkModalRefresh();
  $("easyForkModal")?.classList.remove("hidden");
}

function openRestartUpdateModal() {
  if ($("updateChannelSel")) $("updateChannelSel").value = STATE?.config?.app_prefs?.update_channel || "branch";
  $("restartUpdateModal")?.classList.remove("hidden");
  checkLauncherUpdate(true);
}

function pollReconnectAfterRestart(kind = "restart") {
  if (window.VDUpdate) return window.VDUpdate.followRestart(kind); // staged progress modal + health check
  let tries = 0;
  const t = setInterval(async () => {
    tries++;
    try {
      const r = await fetch("/api/health", { cache: "no-store" });
      if (r.ok) { clearInterval(t); location.reload(); }
    } catch (_) {}
    if (tries > 45) clearInterval(t);
  }, 600);
}

async function applyWindowCompound(compound) {
  const [dm, ws] = compound.split(":");
  const res = await api("/api/settings", "POST", { display_mode: dm, window_size: ws || DEFAULT_WINDOW_SIZE, fullscreen: dm === "fullscreen" });
  if (res.ok) { STATE = res.state; renderAll(); showToast(`Window mode: ${dm} (${ws || DEFAULT_WINDOW_SIZE})`); }
}

async function copyPromptBundleModal() {
  const res = await api("/api/dev/prompt-bundle", "POST", {});
  if (!res.ok) return showToast("Failed to build prompt bundle.");
  $("promptBundleText").value = res.markdown;
  try { await navigator.clipboard.writeText(res.markdown); showToast("Prompt bundle copied to clipboard!"); } catch (_) { showToast("Prompt bundle ready."); }
  $("promptModal").classList.remove("hidden");
}

// ---- Footer TITLE / PROFILE menus -----------------------------------------------------------
function addMenuActions(sel, items) {
  const sep = document.createElement("option"); sep.disabled = true; sep.textContent = "──────────"; sel.appendChild(sep);
  items.forEach(([v, t]) => { const o = document.createElement("option"); o.value = v; o.textContent = t; sel.appendChild(o); });
}

async function onFooterGameChange(sel) {
  const v = sel.value;
  const back = () => { sel.value = STATE?.config?.active_game || ""; };
  if (v === "__setup") { back(); openSetupWizard(); return; }
  if (v === "__add_game") {
    back();
    const pick = await api("/api/dialog/pick-file", "POST", { title: "Select the game's .exe file", filetypes: "exe" });
    if (!pick?.ok || !pick.path) { if (pick?.error && !pick.cancelled) showToast(pick.error); return; }
    const r = await api("/api/games/add", "POST", { exe: pick.path });
    if (r?.ok) { STATE = r.state; renderAll(); showToast(`Game files set: ${String(r.game?.exe || pick.path).split(/[\\/]/).pop()}. PLAY will start it.`); }
    else if (window.VDGuide?.openWizardWithPath) window.VDGuide.openWizardWithPath(pick.path); // shows why, and what to do
    else showToast(r?.error || "Could not use that file.");
    return;
  }
  const r = await api("/api/games/select", "POST", { id: v });
  if (r?.ok) { STATE = r.state; renderAll(); showToast(r.warning || "Title switched."); } else { back(); showToast(r?.error || "Could not switch title."); }
}

async function onFooterProfileChange(sel) {
  const v = sel.value;
  const back = () => { sel.value = STATE?.config?.active_preset || ""; };
  if (v === "__manage_profiles") { back(); switchTab("settings"); return; }
  if (v === "__use_profiles") {
    back();
    const r = await api("/api/runtime/launch/set", "POST", { runtime_id: STATE?.config?.active_runtime || "", mode: "custom" });
    if (r?.ok) { if (r.state) STATE = r.state; renderAll(); showToast("Launch mode is now ViceDeck settings: your profile is applied at PLAY. Switch back in Settings > Launch mode."); }
    else showToast(r?.error || "Could not switch the launch mode.");
    return;
  }
  if (v === "__save_profile") {
    back();
    const cur = STATE?.config?.presets?.[STATE?.config?.active_preset];
    const name = await askText("Save as new profile", `Copies the settings of "${cur?.label || "the current profile"}" into a profile of your own. Updates never touch it.`, "My profile");
    if (!name) return;
    const r = await api("/api/presets/save-current", "POST", { name });
    if (r?.ok) { STATE = r.state; renderAll(); showToast(`Saved profile "${name}".`); } else showToast(r?.error || "Could not save the profile.");
    return;
  }
  const r = await api("/api/settings", "POST", { active_preset: v });
  if (r?.ok) { STATE = r.state; renderAll(); showToast(STATE?.active_launch_mode === "native" ? "Profile chosen. Native mode ignores it until you pick PROFILE > Use profiles at launch." : "Profile updated."); } else { back(); showToast(r?.error || "Could not change profile."); }
}

// Small in-app text prompt (window.prompt is not available in every window host).
function askText(title, help, placeholder) {
  return new Promise((resolve) => {
    const wrap = document.createElement("div");
    wrap.className = "modal ask-modal";
    wrap.innerHTML = `<div class="modal-card grey-card" role="dialog" aria-modal="true"><div class="card-head"><span>${esc(title)}</span></div>
      <div class="modal-body"><p class="muted">${esc(help || "")}</p><input type="text" class="grey-input rect-sm ask-input" maxlength="80" placeholder="${esc(placeholder || "")}" /></div>
      <div class="modal-foot"><button type="button" class="raised-btn raised-sm ask-cancel">Cancel</button><button type="button" class="raised-btn raised-play-sm ask-ok">Save</button></div></div>`;
    document.body.appendChild(wrap);
    const input = wrap.querySelector(".ask-input");
    const done = (val) => { wrap.remove(); resolve(val); };
    wrap.querySelector(".ask-cancel").addEventListener("click", () => done(null));
    wrap.querySelector(".ask-ok").addEventListener("click", () => done(input.value.trim() || null));
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") done(input.value.trim() || null); if (e.key === "Escape") done(null); });
    setTimeout(() => input.focus(), 20);
  });
}

async function refreshState() {
  const next = await api("/api/state");
  if (!next || (next.ok === false && !next.config)) {
    // Backend not answering: keep the last good state on screen instead of rendering an empty one.
    if (!window.__vdBackendDownShown) { window.__vdBackendDownShown = true; showToast("ViceDeck's background service is not answering. Start Launch-ViceDeck.bat again."); }
    return;
  }
  window.__vdBackendDownShown = false;
  STATE = next; renderAll();
  if (STATE?.config_recovery && !window.__vdCfgRecoveryShown) { window.__vdCfgRecoveryShown = true; showToast(STATE.config_recovery); }
}

function bindEvents() {
  const triggerWindowDrag = (e) => {
    if (e.button !== 0 || e.target.closest("input,button,select,a,.search-results")) return;
    if (window.pywebview?.api?.drag) window.pywebview.api.drag();
    else ipc("win:drag");
  };
  $("titlebarDrag")?.addEventListener("mousedown", triggerWindowDrag);
  $("sidebarBrandDrag")?.addEventListener("mousedown", triggerWindowDrag);
  $("winMinBtn").addEventListener("click", () => ipc("win:minimize"));
  $("winMaxBtn").addEventListener("click", () => ipc("win:maximize"));
  $("winCloseBtn").addEventListener("click", () => ipc("win:close"));

  document.querySelectorAll(".nav-item[data-tab]").forEach((b) => b.addEventListener("click", () => {
    switchTab(b.dataset.tab);
    if (b.dataset.tab === "mods" && !WAREHOUSE_DATA) loadWarehouse();
    if (b.dataset.tab === "settings" && !PREFLIGHT_DATA) loadPreflight();
    if (b.dataset.tab === "news" && !TWITTER_STATE) loadTwitterSentiment(false);
  }));
  document.querySelectorAll("#devSubTabs .seg-btn[data-devsub]").forEach((b) => b.addEventListener("click", () => switchDevSubTab(b.dataset.devsub)));
  document.querySelectorAll("#repoSubTabs .seg-btn[data-reposub]").forEach((b) => b.addEventListener("click", () => switchRepoSubTab(b.dataset.reposub)));
  document.querySelectorAll("#updInnerTabs .seg-btn[data-updtab]").forEach((b) => b.addEventListener("click", () => switchUpdInnerTab(b.dataset.updtab)));
  $("updShowAllChk")?.addEventListener("change", renderUpdatesSensor);
  document.querySelectorAll("#modsSubTabs .seg-btn[data-modssub]").forEach((b) => b.addEventListener("click", () => switchModsSubTab(b.dataset.modssub)));
  document.querySelectorAll("#settingsSubTabs .seg-btn[data-setsub]").forEach((b) => b.addEventListener("click", () => switchSettingsSubTab(b.dataset.setsub)));
  document.querySelectorAll("#whCategoryPills .seg-btn[data-whcat]").forEach((b) => {
    b.addEventListener("click", () => {
      WAREHOUSE_CAT = b.dataset.whcat || "all";
      document.querySelectorAll("#whCategoryPills .seg-btn[data-whcat]").forEach((x) => x.classList.toggle("active", x === b));
      renderWarehouse();
    });
  });
  $("whSearchInput")?.addEventListener("input", renderWarehouse);
  $("refreshWarehouseBtn")?.addEventListener("click", async () => {
    await api("/api/updates/check", "POST", {});
    await loadWarehouse();
    showToast("Synced PortWatch warehouse tools!");
  });
  $("updatesPillBtn")?.addEventListener("click", () => { switchTab("repositories"); switchRepoSubTab("updates"); });
  document.querySelectorAll("#repoVendorFilter .seg-btn[data-vendor]").forEach((b) => {
    b.addEventListener("click", () => {
      REPO_VENDOR_FILTER = b.dataset.vendor || "all";
      document.querySelectorAll("#repoVendorFilter .seg-btn[data-vendor]").forEach((btn) => btn.classList.toggle("active", btn === b));
      if (STATE) renderRepositories();
    });
  });

  document.querySelectorAll(".guide-link-btn[data-guide-target]").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".guide-link-btn").forEach((x) => x.classList.toggle("active", x === b));
      $(b.dataset.guideTarget)?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  const initWs = async () => { const r = await api("/api/workspace/init", "POST", {}); if (r.ok) { STATE = r.state; renderAll(); showToast("Living workspace folders initialized!"); } };
  $("guideInitWsBtn")?.addEventListener("click", initWs); $("initWorkspaceBtn").addEventListener("click", initWs);
  $("guideOpenSettingsBtn")?.addEventListener("click", () => switchTab("settings"));
  $("guideOpenMessagesBtn")?.addEventListener("click", () => switchTab("messages"));
  $("guideOpenModsBtn")?.addEventListener("click", () => switchTab("mods"));
  $("guideOpenReposBtn")?.addEventListener("click", () => switchTab("repositories"));
  $("guideOpenApprovalsBtn")?.addEventListener("click", () => switchTab("repositories"));
  $("guideOpenAiBtn")?.addEventListener("click", () => { switchTab("dev"); switchDevSubTab("ai"); });
  $("guideCopyPromptBtn")?.addEventListener("click", copyPromptBundleModal);
  $("guideCopyP2pBtn")?.addEventListener("click", async () => { try { await navigator.clipboard.writeText(CHAT?.local_addr || "http://127.0.0.1:18420"); showToast("Copied P2P URL!"); } catch (_) {} });

  const doPlay = async (insideDev = false) => {
    const res = await api("/api/play", "POST", insideDev ? { display_mode: "dev_docked", dev_dock: getViewportRectPayload() } : {});
    if (!res.ok && res.needs_runtime && res.runtime_id && !PAGES_MODE && !doPlay._fetching) {
      // No runtime binary yet: fetch the prebuilt release automatically, then retry Play once.
      doPlay._fetching = true;
      try {
        // Never download from PLAY without asking: show name, version, size and source first.
        showToast("No runtime yet. Checking its latest release...");
        const info = await api("/api/runtime/download-release", "POST", { runtime_id: res.runtime_id, info_only: true });
        if (info.ok && info.info_only) {
          const mb = info.size_bytes ? ` (${Math.max(1, Math.round(info.size_bytes / 1048576))} MB)` : "";
          if (!confirm(`The runtime isn't downloaded yet.\n\nDownload ${info.name} ${info.tag}${mb} from ${info.source}?\nFile: ${info.asset}`)) {
            showToast("Not downloaded. Get the game engine in setup (step 2) when you're ready.");
            return;
          }
          showToast(`Downloading ${info.name} ${info.tag}...`);
        }
        const dl = info.ok ? await api("/api/runtime/download-release", "POST", { runtime_id: res.runtime_id }) : info;
        if (dl.ok) {
          if (dl.state) { STATE = dl.state; renderAll(); }
          showToast(dl.message || "Runtime downloaded. Launching...");
          return await doPlay(insideDev);
        }
        if (NO_DOWNLOAD_KINDS.includes(dl.kind)) {
          // Build-only runtime (e.g. a Diag fork): offer one that publishes a download, in one click.
          if (await offerDownloadAlternative(res.runtime_id, dl)) return await doPlay(insideDev);
          if (window.VDGuide?.openWizard) window.VDGuide.openWizard(3);
          return;
        }
        showToast(`${dl.error || "Runtime download failed."}${dl.hint ? " " + dl.hint : ""}`);
        if (window.VDGuide?.openWizard) window.VDGuide.openWizard(3); else switchTab("repositories");
        return;
      } finally { doPlay._fetching = false; }
    }
    if (!res.ok) {
      showToast(res.error);
      if (res.needs_game) { if (window.VDGuide?.openWizard) window.VDGuide.openWizard(1); else switchTab("settings"); }
      else if (res.needs_runtime) { switchTab("repositories"); }
    }
    else if (res.handoff) { showToast(res.message || "Opened the engine's own launcher."); await refreshState(); }
    else { showToast(insideDev ? "Opening inside Developer Dashboard..." : "Launching Miami Simulator..."); if (insideDev) { switchTab("dev"); switchDevSubTab("viewport"); } await refreshState(); }
  };
  const doStop = async () => { await api("/api/stop", "POST", {}); await refreshState(); showToast("Stopped session cleanly."); };
  $("sideCancelJobBtn")?.addEventListener("click", async () => {
    const r = await api("/api/jobs/cancel", "POST", {});
    showToast(r.ok ? `Cancelled ${r.cancelled || "job"}.` : (r.error || "No job to cancel."));
    await refreshState();
  });

  $("footerPlayBtn").addEventListener("click", () => {
    const pr = STATE?.play_ready;
    if (pr && !pr.ready && pr.missing?.length) {
      // Open the first thing PLAY still needs instead of failing.
      const step = Number(pr.missing[0].wizard_step || 1);
      if (window.VDGuide?.openWizard) window.VDGuide.openWizard(step); else switchTab("settings");
      return;
    }
    doPlay(STATE?.config?.display_mode === "dev_docked");
  });
  $("devLaunchInsideBtn")?.addEventListener("click", () => doPlay(true));
  $("heroSetupFilesBtn")?.addEventListener("click", () => switchTab("settings"));
  $("heroSetupWizardBtn")?.addEventListener("click", openSetupWizard);
  $("openWizardFromSettingsBtn")?.addEventListener("click", openSetupWizard);
  $("heroEasyForkBtn")?.addEventListener("click", () => openEasyForkModal("launcher"));
  $("openEasyForkBtn")?.addEventListener("click", () => openEasyForkModal("launcher"));
  $("restartUpdateBtn")?.addEventListener("click", () => (window.VDUpdate ? window.VDUpdate.topbarClick() : openRestartUpdateModal()));
  $("footerStopBtn").addEventListener("click", doStop);
  $("vhudStopBtn").addEventListener("click", doStop);
  $("footerPlayingBtn").addEventListener("click", () => switchTab("dev"));
  $("homeOpenMessagesBtn").addEventListener("click", () => switchTab("messages"));

  const doFocus = async () => { const r = await api("/api/dev/dock-game", "POST", { mode: "center" }); showToast(r.ok ? "Focused game window." : r.error); };
  // The top-bar Focus button was removed (28 Nov); focusing stays in Developer → viewport (Pop Out) and Ctrl+K.
  $("focusGameBtn")?.addEventListener("click", doFocus);
  $("devEmbedNativeBtn").addEventListener("click", async () => {
    const vp = getViewportRectPayload(); if (!vp) return showToast("Open Live Dev Viewport first.");
    const r = await api("/api/dev/embed-game", "POST", vp);
    if (STATE) STATE.embedded_in_launcher = !!r.ok;
    showToast(r.message || (r.ok ? "The game is shown inside ViceDeck." : "Could not show the game inside ViceDeck."));
    syncLiveFramePolling();
  });
  // Keep an embedded game exactly over the viewport box when the window is resized or the layout moves.
  let embedFollowT = null;
  const followEmbed = () => {
    if (!STATE?.embedded_in_launcher || STATE?.status !== "RUNNING" || !$("tab-dev")?.classList.contains("active")) return;
    clearTimeout(embedFollowT);
    embedFollowT = setTimeout(() => { const vp = getViewportRectPayload(); if (vp) api("/api/dev/embed-game", "POST", vp); }, 120);
  };
  window.addEventListener("resize", followEmbed);
  if (window.ResizeObserver && $("devGameViewport")) new ResizeObserver(followEmbed).observe($("devGameViewport"));
  $("devSnapBtn").addEventListener("click", async () => { const r = await api("/api/capture-game-window", "POST", {}); showToast(r.ok ? "Snapshot saved" : r.error); });

  $("footerWindowSelect").addEventListener("change", (e) => applyWindowCompound(e.target.value));
  $("footerGameSelect").addEventListener("change", (e) => onFooterGameChange(e.target));
  $("footerAddGameBtn")?.addEventListener("click", () => { const s = $("footerGameSelect"); s.value = "__add_game"; onFooterGameChange(s); });
  $("footerProfileSelect").addEventListener("change", (e) => onFooterProfileChange(e.target));
  document.querySelectorAll("#footerPlayModeSeg .seg-btn[data-playmode]").forEach((b) => b.addEventListener("click", async () => { const r = await api("/api/settings", "POST", { play_mode: b.dataset.playmode }); if (r.ok) { STATE = r.state; renderAll(); } }));

  $("feedPrevBtn").addEventListener("click", () => { FEED_IDX--; renderFeedSlide(); });
  $("feedNextBtn").addEventListener("click", () => { FEED_IDX++; renderFeedSlide(); });
  $("feedPauseBtn").addEventListener("click", () => { FEED_PAUSED = !FEED_PAUSED; $("feedPauseBtn").textContent = FEED_PAUSED ? "Resume" : "Pause"; });
  $("feedActionBtn").addEventListener("click", (e) => switchTab(e.target.dataset.actionTab || "guide"));

  // Browse Pickers & Mod ZIP Install
  $("browseGameExeBtn").addEventListener("click", async () => {
    const r = await api("/api/dialog/pick-file", "POST", { title: "Select Miami Simulator Executable", filetypes: "exe" });
    if (r.ok && r.path) { $("settingGameExe").value = r.path; showToast("Selected executable — click Save Paths & Tracker."); }
    else if (r.error && !r.cancelled) showToast(r.error);
  });
  $("browseWorkspaceBtn").addEventListener("click", async () => {
    const r = await api("/api/dialog/pick-folder", "POST", { title: "Select Living Workspace Root" });
    if (r.ok && r.path) $("settingWorkspaceDir").value = r.path; else if (r.error && !r.cancelled) showToast(r.error);
  });
  $("browseModsDirBtn").addEventListener("click", async () => {
    const r = await api("/api/dialog/pick-folder", "POST", { title: "Select Mods Directory" });
    if (r.ok && r.path) $("settingModsDir").value = r.path; else if (r.error && !r.cancelled) showToast(r.error);
  });
  $("browseSavesDirBtn")?.addEventListener("click", async () => {
    const r = await api("/api/dialog/pick-folder", "POST", { title: "Select Saves Checkpoints Directory" });
    if (r.ok && r.path) $("settingSavesDir").value = r.path; else if (r.error && !r.cancelled) showToast(r.error);
  });
  $("browseCacheDirBtn")?.addEventListener("click", async () => {
    const r = await api("/api/dialog/pick-folder", "POST", { title: "Select Shader / PSO Cache Directory" });
    if (r.ok && r.path) $("settingCacheDir").value = r.path; else if (r.error && !r.cancelled) showToast(r.error);
  });
  $("installModZipBtn").addEventListener("click", () => $("installModFileInput").click());
  $("installModFileInput").addEventListener("change", async (e) => {
    const f = e.target.files?.[0]; if (!f) return;
    const buf = await f.arrayBuffer();
    let bin = ""; const bytes = new Uint8Array(buf);
    for (let i = 0; i < bytes.length; i += 8192) bin += String.fromCharCode(...bytes.subarray(i, i + 8192));
    const r = await api("/api/mods/install-archive", "POST", { filename: f.name, content_b64: btoa(bin) });
    e.target.value = "";
    if (r.ok) { STATE = r.state; renderAll(); showToast(`Installed '${r.mod?.name}' (${r.files?.length || 1} file(s))!`); }
    else showToast(r.error || "Install failed.");
  });

  // Repositories + Stack Aggregator + Approvals
  $("toggleAddRepoBtn").addEventListener("click", () => { $("addRepoForm").classList.toggle("hidden"); if (!$("addRepoForm").classList.contains("hidden")) $("pasteRepoInput")?.focus(); });
  $("repoAddCloseBtn")?.addEventListener("click", () => $("addRepoForm").classList.add("hidden"));
  $("repoAddLocalBtn")?.addEventListener("click", () => window.VDLocal?.open?.());
  $("toggleManualApprovalBtn").addEventListener("click", () => $("manualApprovalForm").classList.toggle("hidden"));
  $("repoSelectAllChk").addEventListener("change", (e) => {
    document.querySelectorAll(".repo-chk").forEach((c) => { c.checked = e.target.checked; if (e.target.checked) SELECTED_REPOS.add(c.dataset.repoChk); else SELECTED_REPOS.delete(c.dataset.repoChk); });
  });
  $("aggregateSelectedBtn").addEventListener("click", async () => {
    const repos = Array.from(SELECTED_REPOS);
    if (!repos.length) return showToast("Check one or more repos below first.");
    const r = await api("/api/workshop/aggregate", "POST", { target_runtime_id: $("combinerTarget").value, repos, mode: $("aggregateModeSelect").value });
    if (r.ok) { APPROVALS = r.approvals || APPROVALS; renderApprovals(); await loadChatState(); showToast(`Aggregated ${r.results?.length || 0} repo(s).`); }
    else showToast(r.error);
  });
  $("addRepoSubmitBtn").addEventListener("click", async () => {
    const r = await api("/api/workshop/add-repo", "POST", {
      repo: $("addRepoSlugInput").value,
      category: $("addRepoCatSelect")?.value || "fork",
      vendor: $("addRepoVendorSelect").value,
      tag: $("addRepoTagInput").value,
      license: $("addRepoLicSelect").value,
    });
    if (r.ok) { STATE = r.state; $("addRepoSlugInput").value = ""; $("addRepoTagInput").value = ""; $("addRepoForm").classList.add("hidden"); renderRepositories(); showToast("Shared repository added."); }
    else showToast(r.error);
  });
  document.querySelectorAll("[data-discover-preset]").forEach((b) => b.addEventListener("click", () => {
    const p = b.dataset.discoverPreset;
    $("discoverQueryInput").value = "";
    $("discoverVendorSel").value = (p === "nvidia" || p === "amd") ? p : "all";
    $("discoverCatSel").value = p === "megafork" ? "megafork" : "all";
    if (p === "dxil") $("discoverQueryInput").value = "dxil";
    runDiscoverAlgo();
  }));
  $("runDiscoverBtn")?.addEventListener("click", runDiscoverAlgo);
  $("discoverQueryInput")?.addEventListener("keydown", (e) => { if (e.key === "Enter") runDiscoverAlgo(); });
  $("discoverSortSel")?.addEventListener("change", () => runDiscoverAlgo());
  $("checkUpdatesBtn")?.addEventListener("click", async () => {
    $("checkUpdatesBtn").textContent = "Checking...";
    const r = await api("/api/updates/check", "POST", {});
    $("checkUpdatesBtn").textContent = "↻ Check Updates";
    if (r.ok) { UPDATES_STATE = r; renderUpdatesSensor(); renderRepositories(); await loadFeed24h(); showToast(`Checked updates (${r.new_count || 0} active).`); }
  });
  $("buildMegaforkBtn")?.addEventListener("click", async () => {
    const srcs = Array.from(document.querySelectorAll(".mf-src-chk:checked")).map((i) => i.value);
    const btn = $("buildMegaforkBtn");
    btn.textContent = "Building MegaFork...";
    const r = await api("/api/megafork/build", "POST", {
      name: $("mfNameInput").value,
      base_repo: $("mfBaseSelect").value,
      source_repos: srcs,
      vendor: $("mfVendorSelect").value,
      dry_run: $("mfDryRunChk")?.checked,
      auto_build: $("mfAutoBuildChk")?.checked,
    });
    btn.textContent = "⚡ Build & Activate MegaFork";
    if (r.ok) {
      MEGAFORK_LAST = r;
      if (r.state) { STATE = r.state; renderAll(); }
      $("mfResultBox").textContent = JSON.stringify({ runtime_id: r.runtime_id, branch: r.branch, repo_path: r.repo_path, dry_run: r.dry_run, report: r.report }, null, 2);
      showToast(r.message || "MegaFork step completed!");
    } else {
      $("mfResultBox").textContent = `Error: ${r.error}`;
      showToast(r.error || "MegaFork build failed.");
    }
  });
  $("mfBuildRuntimeBtn")?.addEventListener("click", async () => {
    const rid = MEGAFORK_LAST?.runtime_id || STATE?.config?.active_runtime;
    if (!rid) return;
    switchTab("dev"); switchDevSubTab("viewport");
    const r = await api("/api/runtime/build", "POST", { runtime_id: rid });
    showToast(r.ok ? `Building ${rid}...` : r.error);
  });
  $("mfLaunchGameBtn")?.addEventListener("click", () => doPlay(STATE?.config?.display_mode === "dev_docked"));

  // Project Mandy Spotlight & Auto-Update Banner
  const saveRepoToLocalVault = async (repoSlug) => {
    const clean = String(repoSlug || "").trim();
    if (!clean) return showToast("Enter a GitHub owner/repo or URL first.");
    const r = await api("/api/repos/save-local", "POST", { repo: clean });
    if (r.ok) {
      if (r.state) { STATE = r.state; renderAll(); }
      else await refreshState();
      showToast(r.message || `Saved '${clean}' locally into ./workspace/repos/!`);
    } else showToast(r.error || r.message || "Failed to save repository locally.");
  };
  $("mandySaveLocalBtn")?.addEventListener("click", () => saveRepoToLocalVault("ProjectLeonida/mandy"));
  $("mandySetRuntimeBtn")?.addEventListener("click", async () => {
    const r = await api("/api/settings", "POST", { active_runtime: "project_mandy" });
    if (r.ok) { STATE = r.state; renderAll(); showToast("Project Mandy runtime activated!"); }
    else showToast(r.error || "Failed to activate Project Mandy.");
  });
  $("mandyCommitsBtn")?.addEventListener("click", async () => {
    switchTab("repositories");
    switchRepoSubTab("updates");
    switchUpdInnerTab("combiner");
    const src = $("combinerSource");
    if (src) {
      if (!Array.from(src.options).some((o) => o.value === "ProjectLeonida/mandy")) {
        const opt = document.createElement("option");
        opt.value = "ProjectLeonida/mandy";
        opt.textContent = "ProjectLeonida/mandy (Project Mandy)";
        src.prepend(opt);
      }
      src.value = "ProjectLeonida/mandy";
    }
    await fetchCommitsForRepo("ProjectLeonida/mandy");
  });
  $("mandyOpenGithubBtn")?.addEventListener("click", () => api("/api/open-external", "POST", { url: "https://github.com/ProjectLeonida/mandy" }));

  $("autoBannerPullBtn")?.addEventListener("click", async () => {
    if (window.VDUpdate) return window.VDUpdate.confirm();
    const upd = STATE?.launcher_update || LAUNCHER_UPD_INFO || {};
    const ch = upd.channel || STATE?.config?.app_prefs?.update_channel || "branch";
    const r = await api("/api/launcher/self-update", "POST", { upstream: upd.upstream || STATE?.config?.launcher_upstream || "", channel: ch, dry_run: false, restart: true });
    showToast(r.ok ? (r.message || "Pulling update & restarting...") : (r.error || "Update failed."));
    if (r.ok && r.restarting && !PAGES_MODE) pollReconnectAfterRestart();
  });
  $("autoBannerModalBtn")?.addEventListener("click", openRestartUpdateModal);
  $("autoBannerDismissBtn")?.addEventListener("click", () => {
    AUTO_UPDATE_BANNER_DISMISSED = true;
    $("autoUpdateBanner")?.classList.add("hidden");
  });

  $("saveGhTokenBtn")?.addEventListener("click", async () => {
    const tok = $("ghTokenInput").value;
    const r = await api("/api/ai/config", "POST", { github_token: tok === "" ? "__KEEP__" : tok });
    if (r.ok) showToast("Saved GitHub token strictly to .vicedeck.local.json");
  });
  const doSelfFork = async (autoPush) => {
    const r = await api("/api/dev/fork-self", "POST", {
      target: $("selfForkTargetSel").value,
      github_user: $("selfForkUserInput").value,
      fork_repo_name: $("selfForkRepoInput").value,
      branch: $("selfForkBranchInput").value,
      create_via_api: true,
      auto_push: autoPush,
    });
    if (r.ok) {
      LAST_FORK_BROWSER_URL = r.browser_fork_url || LAST_FORK_BROWSER_URL;
      $("selfForkStatusLine").textContent = r.message;
      await loadGitDetails(); await refreshState();
      showToast(autoPush ? "Forked & pushed!" : "Fork remote & branch ready!");
    } else {
      $("selfForkStatusLine").textContent = r.error || "Fork setup failed.";
      if (r.browser_fork_url) LAST_FORK_BROWSER_URL = r.browser_fork_url;
      showToast(r.error || "Fork setup failed.");
    }
  };
  $("runSelfForkBtn")?.addEventListener("click", () => doSelfFork(false));
  $("pushSelfForkBtn")?.addEventListener("click", () => doSelfFork(true));
  $("openGhForkUrlBtn")?.addEventListener("click", () => api("/api/open-external", "POST", { url: LAST_FORK_BROWSER_URL }));
  $("submitManualApprovalBtn").addEventListener("click", async () => {
    const r = await api("/api/approvals/submit", "POST", { runtime_id: $("combinerTarget").value, source_repo: $("appRepoInput").value, sha: $("appShaInput").value, subject: $("appSubjInput").value, share_to_chat: $("approvalShareChatChk").checked });
    if (r.ok) { APPROVALS = r.approvals; $("appShaInput").value = ""; $("appSubjInput").value = ""; $("manualApprovalForm").classList.add("hidden"); renderApprovals(); await loadChatState(); showToast("Submitted for approval."); }
    else showToast(r.error);
  });

  // Messages
  $("toggleNewRoomBtn").addEventListener("click", () => $("newRoomForm").classList.toggle("hidden"));
  $("toggleNewPeerBtn").addEventListener("click", () => $("newPeerForm").classList.toggle("hidden"));
  $("togglePeersRailBtn")?.addEventListener("click", () => $("chatPeersRail")?.classList.toggle("collapsed"));
  $("toggleForkBarBtn").addEventListener("click", () => $("chatForkBar").classList.toggle("hidden"));

  // Crash Triage Banner
  const dismissCrash = async () => {
    const r = await api("/api/crash/dismiss", "POST", {});
    if (r.ok) {
      if (r.state) STATE = r.state;
      else if (STATE) STATE.last_crash = null;
      renderCrashTriageBanner();
    } else showToast(r.error || "Failed to dismiss crash banner.");
  };
  $("crashDismissBtn")?.addEventListener("click", dismissCrash);
  $("crashDismissTextBtn")?.addEventListener("click", dismissCrash);
  $("crashSafeModeBtn")?.addEventListener("click", async () => {
    const r = await api("/api/play", "POST", { safe_mode: true });
    if (r.ok) { showToast("Launching Miami Simulator in Safe Mode (mods bypassed)..."); await refreshState(); }
    else showToast(r.error || "Safe Mode launch failed.");
  });
  $("crashExportDiagBtn")?.addEventListener("click", downloadDiagnosticsBundle);
  $("exportDiagZipBtn")?.addEventListener("click", downloadDiagnosticsBundle);
  $("prebuildClearSkipsBtn")?.addEventListener("click", async () => {
    const r = await api("/api/prebuild/clear-skips", "POST", {});
    showToast(r.message || r.error);
    loadPrebuildStatus(true);
  });
  $("prewarmShaderCacheBtn")?.addEventListener("click", async () => {
    const btn = $("prewarmShaderCacheBtn");
    if (btn) btn.disabled = true;
    try {
      const r = await api("/api/shader-cache/prewarm", "POST", {});
      if (r.ok) {
        if (r.state) { STATE = r.state; renderAll(); }
        else await refreshState();
        showToast(r.message || "Pre-warmed shader cache!");
      } else showToast(r.error || "Shader pre-warm failed.");
    } finally {
      if (btn) btn.disabled = false;
    }
  });
  $("purgeShaderCacheBtn")?.addEventListener("click", async () => {
    const r = await api("/api/shader-cache/purge", "POST", { archive: true });
    if (r.ok) {
      if (r.state) { STATE = r.state; renderAll(); }
      else await refreshState();
      showToast(`Purged ${r.removed_files || 0} shader cache file(s) (${r.freed_mb || 0} MB freed).`);
    } else showToast(r.error || "Shader cache purge failed.");
  });
  $("composerForkBtn").addEventListener("click", () => { $("chatForkBar").classList.remove("hidden"); $("chatForkNoteInput").focus(); });

  const saveHandle = async () => { const val = $("chatHandleInput").value.trim(); if (!val || val === CHAT?.handle) return; const r = await api("/api/chat/handle", "POST", { handle: val }); if (r.ok) { CHAT = r; renderChatAll(); showToast(`Handle saved: ${r.handle}`); } else showToast(r.error); };
  $("chatHandleInput").addEventListener("blur", saveHandle);
  $("chatHandleInput").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); });
  $("addRoomBtn").addEventListener("click", async () => { const r = await api("/api/chat/rooms", "POST", { name: $("newRoomNameInput").value, topic: "Community P2P channel" }); if (r.ok) { CHAT = r; $("newRoomNameInput").value = ""; $("newRoomForm").classList.add("hidden"); renderChatAll(); } else showToast(r.error); });
  $("copyP2pEndpointBtn").addEventListener("click", async () => { try { await navigator.clipboard.writeText($("chatLocalEndpoint").textContent); showToast("P2P URL copied!"); } catch (_) {} });
  $("addPeerBtn").addEventListener("click", async () => { const r = await api("/api/chat/peers", "POST", { name: $("newPeerNameInput").value, url: $("newPeerUrlInput").value }); if (r.ok) { CHAT = r; $("newPeerNameInput").value = ""; $("newPeerUrlInput").value = ""; $("newPeerForm").classList.add("hidden"); renderChatAll(); showToast("Peer checked & added!"); } else showToast(r.error); });
  const sendChat = async () => { const txt = $("chatMessageInput").value.trim(); if (!txt) return; const r = await api("/api/chat/send", "POST", { room_id: ACTIVE_ROOM, text: txt }); if (r.ok) { $("chatMessageInput").value = ""; CHAT = r.chat; renderChatAll(); renderHomeLower(); } else showToast(r.error); };
  $("chatSendBtn").addEventListener("click", sendChat);
  $("chatMessageInput").addEventListener("keydown", (e) => { if (e.key === "Enter") sendChat(); });
  $("chatPushForkBtn").addEventListener("click", async () => { const r = await api("/api/chat/push-fork", "POST", { room_id: ACTIVE_ROOM, repo_key: $("chatForkRepoSelect").value, note: $("chatForkNoteInput")?.value.trim() || "" }); if (r.ok) { CHAT = r.chat; $("chatForkNoteInput").value = ""; $("chatForkBar").classList.add("hidden"); renderChatAll(); renderHomeLower(); showToast("Fork shared cleanly!"); } else showToast(r.error); });

  // Dev, Agentic AI Workbench, Settings
  $("logFilterInput").addEventListener("input", renderLogs);
  $("logLevelSel")?.addEventListener("change", renderLogs);
  $("refreshRsiBtn").addEventListener("click", loadRsiRuns);
  $("copyPromptBtn").addEventListener("click", copyPromptBundleModal);
  $("copyPromptAiBtn").addEventListener("click", copyPromptBundleModal);
  $("closePromptModalBtn").addEventListener("click", () => $("promptModal").classList.add("hidden"));
  $("closePromptBtn2").addEventListener("click", () => $("promptModal").classList.add("hidden"));
  $("copyPromptModalBtn").addEventListener("click", async () => { try { await navigator.clipboard.writeText($("promptBundleText").value); showToast("Copied!"); } catch (_) {} });

  document.querySelectorAll("[data-agent-goal]").forEach((b) => b.addEventListener("click", () => { $("agentGoalInput").value = b.dataset.agentGoal; }));
  $("runAgentPlanBtn").addEventListener("click", async () => {
    const r = await api("/api/ai/agent", "POST", { goal: $("agentGoalInput").value, use_llm: $("agentUseLlmChk").checked });
    if (r.ok) { AGENT_PLAN_ID = r.plan_id || ""; AGENT_PLAN = (r.steps || []).map((s) => ({ ...s, _checked: true })); $("agentPlanSummary").textContent = `[${r.source}] ${r.summary}`; renderAgentPlan(); }
    else showToast(r.error || "Failed to generate plan.");
  });
  $("execAgentPlanBtn").addEventListener("click", async () => {
    const selected = AGENT_PLAN.filter((s) => s._checked !== false);
    if (!selected.length) return showToast("Check at least one action step.");
    const stepIndexes = AGENT_PLAN.map((s, i) => (s._checked !== false ? i : -1)).filter((i) => i >= 0);
    // The backend only runs steps from the plan it generated (by plan_id), once; steps are sent only for the Pages preview mock.
    const r = await api("/api/ai/execute-plan", "POST", { plan_id: AGENT_PLAN_ID, step_indexes: stepIndexes, steps: PAGES_MODE ? selected : undefined });
    if (!PAGES_MODE) { AGENT_PLAN_ID = ""; AGENT_PLAN = []; renderAgentPlan(); }
    if (r.ok) { STATE = r.state; renderAll(); await loadApprovals(); showToast(`Executed ${r.results?.length || 0} approved step(s)!`); $("agentPlanSummary").textContent = "Executed: " + (r.results || []).map((x) => `${x.tool}(${x.ok ? "ok" : "err"})`).join(", "); }
    else showToast(r.error);
  });
  $("copyAgentToolsBtn").addEventListener("click", async () => {
    const r = await api("/api/agent/tools");
    if (r.ok) { try { await navigator.clipboard.writeText(JSON.stringify(r.tools, null, 2)); } catch (_) {} showToast("Copied Agent Tool Manifest JSON!"); }
  });

  $("aiPresetOllamaBtn").addEventListener("click", () => { $("aiEndpointInput").value = "http://127.0.0.1:11434/v1"; $("aiModelInput").value = "llama3.1"; });
  $("aiPresetLmBtn").addEventListener("click", () => { $("aiEndpointInput").value = "http://127.0.0.1:1234/v1"; $("aiModelInput").value = "local-model"; });
  $("saveAiConfigBtn").addEventListener("click", async () => {
    const kv = $("aiKeyInput").value;
    const r = await api("/api/ai/config", "POST", { endpoint: $("aiEndpointInput").value, model: $("aiModelInput").value, api_key: kv === "" ? "__KEEP__" : kv });
    if (r.ok) showToast("Saved AI settings locally to .vicedeck.local.json");
  });
  $("runAiAnalyzeBtn").addEventListener("click", async () => {
    $("aiOutputBox").textContent = "Querying configured AI endpoint...";
    const r = await api("/api/ai/analyze", "POST", { mode: $("aiModeSelect").value, prompt: $("aiPromptInput").value });
    $("aiOutputBox").textContent = r.ok ? r.reply : (r.error || "Analysis failed.");
  });

  // My Agents & Friend Agents Roster
  document.querySelectorAll("#agentFilterSeg .seg-btn[data-agentfilter]").forEach((b) => {
    b.addEventListener("click", () => {
      AGENT_FILTER = b.dataset.agentfilter || "all";
      document.querySelectorAll("#agentFilterSeg .seg-btn[data-agentfilter]").forEach((x) => x.classList.toggle("active", x === b));
      renderAgentsRoster();
    });
  });
  const openAgentEditor = (ownerType = "mine", existing = null) => {
    $("importAgentCardBox")?.classList.add("hidden");
    $("agentEditorForm")?.classList.remove("hidden");
    $("agentEditId").value = existing?.id || "";
    $("agentEditName").value = existing?.name || "";
    $("agentEditOwnerType").value = existing?.owner_type || ownerType;
    $("agentEditOwnerHandle").value = existing?.owner_handle || (ownerType === "friend" ? "@teammate" : "local");
    $("agentEditRole").value = existing?.role || "tuner";
    $("agentEditTransport").value = existing?.transport || (ownerType === "friend" ? "vicedeck_peer" : "openai_compat");
    $("agentEditEndpoint").value = existing?.endpoint || "";
    $("agentEditModel").value = existing?.model || "";
    $("agentEditKey").value = "";
    $("agentEditKey").placeholder = existing?.has_key ? "Key saved in .vicedeck.local.json (leave blank to keep)" : "Optional API key or mesh secret";
    $("agentEditSystemPrompt").value = existing?.system_prompt || "";
    $("agentEditName")?.focus();
  };
  $("addMyAgentBtn")?.addEventListener("click", () => openAgentEditor("mine"));
  $("addFriendAgentBtn")?.addEventListener("click", () => openAgentEditor("friend"));
  $("agentCancelBtn")?.addEventListener("click", () => $("agentEditorForm")?.classList.add("hidden"));
  $("agentSaveBtn")?.addEventListener("click", async () => {
    const payload = {
      id: $("agentEditId")?.value.trim() || undefined,
      name: $("agentEditName")?.value.trim() || "",
      owner_type: $("agentEditOwnerType")?.value || "mine",
      owner_handle: $("agentEditOwnerHandle")?.value.trim() || "",
      role: $("agentEditRole")?.value || "custom",
      transport: $("agentEditTransport")?.value || "heuristic",
      endpoint: $("agentEditEndpoint")?.value.trim() || "",
      model: $("agentEditModel")?.value.trim() || "",
      api_key: $("agentEditKey")?.value.trim() || undefined,
      system_prompt: $("agentEditSystemPrompt")?.value || "",
    };
    const r = await api("/api/agents/save", "POST", payload);
    if (r.ok) {
      $("agentEditorForm")?.classList.add("hidden");
      if (r.state) STATE = r.state;
      else if (STATE && Array.isArray(r.agents)) STATE.agents = r.agents;
      else await refreshState();
      renderAgentsRoster();
      showToast(`Saved agent '${r.agent?.name || payload.name}'!`);
    } else showToast(r.error || "Failed to save agent.");
  });
  $("importAgentCardBtn")?.addEventListener("click", () => {
    $("agentEditorForm")?.classList.add("hidden");
    $("importAgentCardBox")?.classList.toggle("hidden");
    $("importAgentCardInput")?.focus();
  });
  $("importAgentCardCancelBtn")?.addEventListener("click", () => $("importAgentCardBox")?.classList.add("hidden"));
  $("importAgentCardSubmitBtn")?.addEventListener("click", async () => {
    const raw = ($("importAgentCardInput")?.value || "").trim();
    if (!raw) return showToast("Paste an Agent Card JSON first.");
    let parsed;
    try { parsed = JSON.parse(raw); } catch (_) { return showToast("Invalid JSON in Agent Card."); }
    const r = await api("/api/agents/import", "POST", { card: parsed });
    if (r.ok) {
      $("importAgentCardInput").value = "";
      $("importAgentCardBox")?.classList.add("hidden");
      if (r.state) STATE = r.state;
      else if (STATE && Array.isArray(r.agents)) STATE.agents = r.agents;
      else await refreshState();
      renderAgentsRoster();
      showToast(`Imported friend agent '${r.agent?.name || parsed.name}'!`);
    } else showToast(r.error || "Failed to import agent card.");
  });
  $("runCustomAgentBtn")?.addEventListener("click", async () => {
    const aid = $("targetAgentSelect")?.value;
    if (!aid) return showToast("Select or create an agent first.");
    const prompt = ($("agentGoalInput")?.value || $("aiPromptInput")?.value || "").trim() || "Run diagnostic & optimization check for Miami Simulator";
    $("aiOutputBox").textContent = "Dispatching selected agent...";
    const r = await api("/api/agents/run", "POST", { id: aid, prompt });
    if (r.ok) {
      $("aiOutputBox").textContent = r.reply || "Done.";
      showToast(`${r.agent_name || "Agent"} finished (${r.mode || "ok"})`);
    } else {
      $("aiOutputBox").textContent = r.error || "Agent dispatch failed.";
      showToast(r.error || "Agent dispatch failed.");
    }
  });

  $("devGitRepoSelect").addEventListener("change", loadGitDetails);
  $("devForkBtn").addEventListener("click", async () => { const r = await api("/api/dev/git-branch", "POST", { repo: $("devGitRepoSelect").value, branch: $("devForkBranchInput").value }); showToast(r.ok ? r.message : r.error); await loadGitDetails(); await refreshState(); });
  $("devCommitBtn").addEventListener("click", async () => { const r = await api("/api/dev/git-commit", "POST", { repo: $("devGitRepoSelect").value, message: $("devCommitMsgInput").value }); if (r.ok) $("devCommitMsgInput").value = ""; showToast(r.ok ? r.message : r.error); await loadGitDetails(); await refreshState(); });
  $("devPullBtn")?.addEventListener("click", async () => {
    const r = await api("/api/repos/git-pull", "POST", { repo: $("devGitRepoSelect").value, remote: $("devRemoteSelect").value || "origin" });
    showToast(r.ok ? (r.message || "Pulled latest changes!") : (r.error || r.message || "Pull failed."));
    await loadGitDetails();
    await refreshState();
  });
  $("devPushBtn").addEventListener("click", async () => { const r = await api("/api/dev/git-push", "POST", { repo: $("devGitRepoSelect").value, remote: $("devRemoteSelect").value, branch: "" }); showToast(r.ok ? r.message : r.error); await loadGitDetails(); });
  $("devSetRemoteBtn")?.addEventListener("click", async () => {
    const r = await api("/api/repos/git-remote", "POST", {
      repo: $("devGitRepoSelect").value,
      remote_name: $("devRemoteNameInput")?.value.trim() || "origin",
      remote_url: $("devRemoteUrlInput")?.value.trim() || "",
    });
    showToast(r.ok ? (r.message || "Remote updated!") : (r.error || r.message || "Failed to update remote."));
    await loadGitDetails();
    await refreshState();
  });

  // Local Repo Vault
  $("createLocalRepoBtn")?.addEventListener("click", async () => {
    const nm = ($("newLocalRepoName")?.value || "").trim();
    if (!nm) return showToast("Enter a local repository name first.");
    const r = await api("/api/repos/init-local", "POST", { name: nm, remote_url: $("newLocalRepoRemote")?.value.trim() || "" });
    if (r.ok) {
      $("newLocalRepoName").value = "";
      $("newLocalRepoRemote").value = "";
      if (r.state) { STATE = r.state; renderAll(); }
      else await refreshState();
      if (r.repo_key && $("devGitRepoSelect")) { $("devGitRepoSelect").value = r.repo_key; await loadGitDetails(); }
      showToast(r.message || `Created local repository '${nm}'!`);
    } else showToast(r.error || "Failed to initialize local repo.");
  });
  $("saveAnyRepoBtn")?.addEventListener("click", async () => {
    const val = ($("saveAnyRepoInput")?.value || "").trim();
    await saveRepoToLocalVault(val);
    if ($("saveAnyRepoInput")) $("saveAnyRepoInput").value = "";
  });

  $("masterModSwitch").addEventListener("change", async (e) => { const r = await api("/api/mods/toggle", "POST", { master: e.target.checked }); if (r.ok) { STATE = r.state; renderAll(); } });
  $("globalSearchInput").addEventListener("input", (e) => handleSearch(e.target.value));
  $("globalSearchInput").addEventListener("blur", () => setTimeout(() => document.querySelector(".main-col")?.classList.remove("search-open"), 200));
  $("globalSearchInput").addEventListener("keydown", async (e) => {
    if (e.key === "Enter") {
      const val = e.target.value.trim();
      if (val.includes("github.com/") || /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(val)) {
        $("searchResults").classList.add("hidden"); e.target.value = "";
        await submitWatchedRepos(val, true);
      } else if (val && SEARCH_HITS[0]) {
        const h0 = SEARCH_HITS[0];
        $("searchResults").classList.add("hidden"); e.target.value = ""; SEARCH_HITS = [];
        if (h0.fn) await h0.fn(); else switchTab(h0.tab);
      }
    } else if (e.key === "Escape") { $("searchResults").classList.add("hidden"); }
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault(); document.querySelector(".main-col")?.classList.add("search-open"); $("globalSearchInput")?.focus(); $("globalSearchInput")?.select();
    }
  });
  document.addEventListener("click", (e) => { if (!e.target.closest("#searchWrap")) $("searchResults").classList.add("hidden"); });

  // Drag & Drop + Paste Repo Watchlist
  $("importReposBtn")?.addEventListener("click", () => submitWatchedRepos($("pasteRepoInput")?.value, $("pasteRepoPinChk")?.checked !== false));
  const readDroppedPayload = async (dt) => {
    if (!dt) return "";
    if (dt.files && dt.files.length) {
      let out = "";
      for (const f of dt.files) {
        if (f.size <= 512 * 1024 && /\.(txt|json|url|md|csv|list)$/i.test(f.name)) {
          try { out += "\n" + await f.text(); } catch (_) {}
        }
      }
      if (out.trim()) return out;
    }
    return dt.getData("text/uri-list") || dt.getData("text/plain") || "";
  };
  const dropZone = $("repoDropZone");
  if (dropZone) {
    ["dragenter", "dragover"].forEach((ev) => dropZone.addEventListener(ev, (e) => { e.preventDefault(); dropZone.classList.add("drag-over"); }));
    dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));
    dropZone.addEventListener("drop", async (e) => {
      e.preventDefault(); e.stopPropagation(); dropZone.classList.remove("drag-over");
      $("globalDropOverlay")?.classList.add("hidden");
      const txt = await readDroppedPayload(e.dataTransfer);
      if (txt) await submitWatchedRepos(txt, $("pasteRepoPinChk")?.checked !== false);
    });
  }
  let dragDepth = 0;
  window.addEventListener("dragenter", (e) => { if (e.dataTransfer) { dragDepth++; $("globalDropOverlay")?.classList.remove("hidden"); } });
  window.addEventListener("dragover", (e) => { e.preventDefault(); });
  window.addEventListener("dragleave", () => { dragDepth = Math.max(0, dragDepth - 1); if (dragDepth === 0) $("globalDropOverlay")?.classList.add("hidden"); });
  window.addEventListener("drop", async (e) => {
    e.preventDefault(); dragDepth = 0; $("globalDropOverlay")?.classList.add("hidden");
    const txt = await readDroppedPayload(e.dataTransfer);
    if (txt && (txt.includes("github.com/") || /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+/m.test(txt))) {
      await submitWatchedRepos(txt, true);
    }
  });

  // Easy Fork & Custom Edition Modal + Restart to Update Modal
  $("closeEasyForkBtn")?.addEventListener("click", () => $("easyForkModal")?.classList.add("hidden"));
  $("easyForkOpenWebBtn")?.addEventListener("click", () => api("/api/open-external", "POST", { url: LAST_FORK_BROWSER_URL }));
  const runEasyForkAction = async (autoPush) => {
    const ed = ($("easyForkEditionInput")?.value || "").trim();
    if (ed) await api("/api/paths", "POST", { edition_name: ed });
    const tok = ($("easyForkTokenInput")?.value || "").trim();
    if (tok) await api("/api/ai/config", "POST", { github_token: tok });
    const r = await api("/api/dev/fork-self", "POST", {
      target: $("easyForkTargetSel")?.value || "launcher",
      github_user: $("easyForkUserInput")?.value || "",
      fork_repo_name: $("easyForkRepoInput")?.value || "",
      branch: $("easyForkBranchInput")?.value || "custom/my-edition",
      create_via_api: true,
      auto_push: autoPush,
    });
    if (r.ok) {
      LAST_FORK_BROWSER_URL = r.browser_fork_url || LAST_FORK_BROWSER_URL;
      if ($("easyForkStatusMsg")) $("easyForkStatusMsg").textContent = r.message;
      await refreshState();
      showToast(autoPush ? "Pushed your edition fork!" : "Edition fork remote & branch ready!");
    } else {
      if ($("easyForkStatusMsg")) $("easyForkStatusMsg").textContent = r.error || "Check your GitHub handle.";
      if (r.browser_fork_url) LAST_FORK_BROWSER_URL = r.browser_fork_url;
      showToast(r.error || "Fork setup incomplete.");
    }
  };
  $("easyForkSaveBtn")?.addEventListener("click", () => runEasyForkAction(false));
  $("easyForkPushBtn")?.addEventListener("click", () => runEasyForkAction(true));

  $("closeRestartUpdateBtn")?.addEventListener("click", () => $("restartUpdateModal")?.classList.add("hidden"));
  $("cancelRestartUpdateBtn")?.addEventListener("click", () => $("restartUpdateModal")?.classList.add("hidden"));
  $("updateChannelSel")?.addEventListener("change", async (e) => {
    const ch = e.target.value || "branch";
    const r = await api("/api/settings", "POST", { app_prefs: { ...(STATE?.config?.app_prefs || {}), update_channel: ch } });
    if (r.ok && r.state) STATE = r.state;
    await checkLauncherUpdate(true);
  });
  $("ruCheckBtn")?.addEventListener("click", async () => {
    const up = ($("ruUpstreamInput")?.value || "").trim();
    if (up) await api("/api/paths", "POST", { launcher_upstream: up });
    await checkLauncherUpdate(false);
  });
  $("ruDryRunBtn")?.addEventListener("click", async () => {
    const ch = $("updateChannelSel")?.value || STATE?.config?.app_prefs?.update_channel || "branch";
    const r = await api("/api/launcher/self-update", "POST", { upstream: $("ruUpstreamInput")?.value || "", channel: ch, dry_run: true, restart: false });
    if ($("ruStatusBox")) $("ruStatusBox").textContent = r.message || r.error;
    showToast(r.ok ? "Dry-run verified protected paths!" : r.error);
  });
  $("ruUploadZipBtn")?.addEventListener("click", () => $("ruUploadZipInput")?.click());
  $("ruUploadZipInput")?.addEventListener("change", async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    if ($("ruStatusBox")) $("ruStatusBox").textContent = `Applying local update package '${f.name}'...`;
    const buf = await f.arrayBuffer();
    let bin = "";
    const bytes = new Uint8Array(buf);
    for (let i = 0; i < bytes.length; i += 8192) bin += String.fromCharCode(...bytes.subarray(i, i + 8192));
    const r = await api("/api/launcher/self-update-zip", "POST", { filename: f.name, content_b64: btoa(bin), restart: true });
    e.target.value = "";
    if ($("ruStatusBox")) $("ruStatusBox").textContent = r.message || r.error;
    showToast(r.ok ? r.message : (r.error || "ZIP update failed."));
    if (r.ok && r.restarting && !PAGES_MODE) { $("restartUpdateModal")?.classList.add("hidden"); pollReconnectAfterRestart("zip"); }
  });
  $("ruRestartOnlyBtn")?.addEventListener("click", async () => {
    if ($("ruStatusBox")) $("ruStatusBox").textContent = "Restarting ViceDeck cleanly...";
    const r = await api("/api/launcher/self-update", "POST", { restart_only: true, restart: true });
    if ($("ruStatusBox")) $("ruStatusBox").textContent = r.message || r.error;
    showToast(r.message || "Restarting...");
    if (r.ok && r.restarting && !PAGES_MODE) pollReconnectAfterRestart();
  });
  $("rollbackUpdateBtn")?.addEventListener("click", async () => {
    if ($("ruStatusBox")) $("ruStatusBox").textContent = "Rolling back to previous update backup...";
    const r = await api("/api/launcher/rollback", "POST", { restart: true });
    if (r.ok) {
      if (r.state) { STATE = r.state; renderAll(); }
      if ($("ruStatusBox")) $("ruStatusBox").textContent = r.message || "Rolled back update.";
      showToast(r.message || "Rolled back previous update!");
      if (r.restarting && !PAGES_MODE) { $("restartUpdateModal")?.classList.add("hidden"); return pollReconnectAfterRestart("rollback"); }
      await checkLauncherUpdate(true);
    } else {
      if ($("ruStatusBox")) $("ruStatusBox").textContent = r.error || "Rollback failed.";
      showToast(r.error || "Rollback failed.");
    }
  });
  $("applyRestartUpdateBtn")?.addEventListener("click", async () => {
    const ch = $("updateChannelSel")?.value || STATE?.config?.app_prefs?.update_channel || "branch";
    if (window.VDUpdate) {
      $("restartUpdateModal")?.classList.add("hidden");
      return window.VDUpdate.confirm({ upstream: $("ruUpstreamInput")?.value || "", channel: ch });
    }
    if ($("ruStatusBox")) $("ruStatusBox").textContent = "Pulling update from main ViceDeck repo & preparing clean restart...";
    const r = await api("/api/launcher/self-update", "POST", { upstream: $("ruUpstreamInput")?.value || "", channel: ch, dry_run: false, restart: true });
    if (r.ok) {
      if ($("ruStatusBox")) $("ruStatusBox").textContent = r.message;
      showToast(r.message);
      if (r.restarting && !PAGES_MODE) pollReconnectAfterRestart();
    } else {
      if ($("ruStatusBox")) $("ruStatusBox").textContent = r.error || "Update failed.";
      showToast(r.error || "Update failed.");
    }
  });

  document.body.addEventListener("change", async (e) => {
    const tid = e.target.dataset?.toggleId;
    if (tid) { const r = await api("/api/mods/toggle", "POST", { id: tid, enabled: e.target.checked }); if (r.ok) { STATE = r.state; renderAll(); } }
    const rc = e.target.dataset?.repoChk;
    if (rc) { if (e.target.checked) SELECTED_REPOS.add(rc); else SELECTED_REPOS.delete(rc); }
  });

  document.body.addEventListener("click", async (e) => {
    const d = e.target.dataset || {};
    if (d.copySha) { try { await navigator.clipboard.writeText(d.copySha); showToast(`Copied SHA ${d.copySha}`); } catch (_) {} return; }
    if (d.copyRemote) { try { await navigator.clipboard.writeText(d.copyRemote); showToast("Copied remote URL"); } catch (_) {} return; }
    if (d.copyFix) { try { await navigator.clipboard.writeText(d.copyFix); showToast("Copied fix command!"); } catch (_) {} return; }
    if (d.moveModUp || d.moveModDown) {
      const modId = d.moveModUp || d.moveModDown;
      const order = (STATE?.config?.mods || []).map((m) => m.id);
      const idx = order.indexOf(modId);
      const targetIdx = d.moveModUp ? idx - 1 : idx + 1;
      if (idx >= 0 && targetIdx >= 0 && targetIdx < order.length) {
        [order[idx], order[targetIdx]] = [order[targetIdx], order[idx]];
        const r = await api("/api/mods/reorder", "POST", { order });
        if (r.ok) {
          if (r.state) STATE = r.state;
          else await refreshState();
          renderAll();
          showToast("Updated mod load order.");
        } else showToast(r.error || "Failed to reorder mod.");
      }
      return;
    }
    if (d.configId) return openConfigModal(d.configId);
    if (d.deleteMod) {
      const r = await api("/api/mods/delete", "POST", { id: d.deleteMod });
      if (r.ok) { STATE = r.state; renderAll(); await loadWarehouse(); showToast("Removed module cleanly."); } else showToast(r.error);
      return;
    }
    if (d.whInstall) {
      const cloneRepo = !!$("whCloneRepoChk")?.checked;
      const r = await api("/api/mods/warehouse/install", "POST", { id: d.whInstall, clone_repo: cloneRepo });
      if (r.ok) {
        STATE = r.state;
        WAREHOUSE_DATA = { ...(WAREHOUSE_DATA || {}), warehouse: r.warehouse || WAREHOUSE_DATA?.warehouse || [] };
        renderAll();
        showToast(`Installed '${r.mod?.name}' (${(r.staged_files || []).length} overlay file(s))!`);
      } else showToast(r.error || "Install failed.");
      return;
    }
    if (d.delEnv) {
      const r = await api("/api/settings", "POST", { delete_env_key: d.delEnv });
      if (r.ok) { STATE = r.state; renderSettings(); showToast(`Removed override ${d.delEnv}`); }
      return;
    }
    if (d.unfollowTw) {
      const r = await api("/api/news/twitter/follow", "POST", { action: "remove", value: d.unfollowTw });
      if (r.ok) { TWITTER_STATE = r; renderTwitterSentiment(); showToast(`Unfollowed ${d.unfollowTw}`); }
      return;
    }
    if (d.openWs) { const r = await api("/api/workspace/open", "POST", { key: d.openWs }); if (!r.ok) showToast(r.error); return; }
    if (d.saveLocalRepo) { await saveRepoToLocalVault(d.saveLocalRepo); return; }
    if (d.useLocalRepo) {
      if ($("devGitRepoSelect")) { $("devGitRepoSelect").value = d.useLocalRepo; await loadGitDetails(); }
      showToast(`Selected ${d.useLocalRepo} in Git controls.`);
      return;
    }
    if (d.pullLocalRepo) {
      const r = await api("/api/repos/git-pull", "POST", { repo: d.pullLocalRepo, remote: "origin" });
      showToast(r.ok ? (r.message || "Pulled latest changes!") : (r.error || r.message || "Pull failed."));
      await refreshState();
      return;
    }
    if (d.exportLocalRepo) {
      const slug = d.exportLocalRepo;
      if (PAGES_MODE) {
        const r = await api("/api/repos/export-zip", "POST", { slug });
        if (r.ok) {
          const blob = new Blob([JSON.stringify(r.repo || r, null, 2)], { type: "application/json" });
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a"); a.href = url; a.download = r.filename || `${slug}-preview.json`; document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
          showToast(r.message || `Exported ${slug} preview!`);
        } else showToast(r.error || "Export failed.");
      } else {
        try {
          const res = await fetch(`/api/repos/export-zip?slug=${encodeURIComponent(slug)}`);
          if (!res.ok) return showToast(`Export failed (HTTP ${res.status}).`);
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a"); a.href = url; a.download = `${slug}.zip`; document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
          showToast(`Exported ${slug}.zip!`);
        } catch (err) { showToast(err?.message || "ZIP export failed."); }
      }
      return;
    }
    if (d.pingAgent) {
      const r = await api("/api/agents/ping", "POST", { id: d.pingAgent });
      AGENT_PING_STATUS[d.pingAgent] = r;
      renderAgentsRoster();
      showToast(r.ok ? `Agent online (${r.latency_ms ?? 0}ms): ${r.detail || "OK"}` : `Agent ping failed: ${r.detail || r.error || "offline"}`);
      return;
    }
    if (d.useAgent) {
      if ($("targetAgentSelect")) $("targetAgentSelect").value = d.useAgent;
      $("agentGoalInput")?.focus();
      showToast("Selected agent for dispatch.");
      return;
    }
    if (d.shareAgent) {
      const r = await api("/api/agents/share-peer", "POST", { id: d.shareAgent, room_id: ACTIVE_ROOM || "general-lobby" });
      if (r.ok) { if (r.chat) { CHAT = r.chat; renderChatAll(); } else await loadChatState(); showToast(r.message || "Shared secret-free agent card to P2P chat!"); }
      else showToast(r.error || "Failed to share agent.");
      return;
    }
    if (d.copyAgent) {
      const ag = (STATE?.agents || STATE?.config?.agents || []).find((x) => x.id === d.copyAgent);
      if (ag) {
        const card = {
          vicedeck_agent_card: 1,
          name: ag.name,
          owner_handle: ag.owner_handle || "",
          role: ag.role || "custom",
          transport: ag.transport || "heuristic",
          endpoint: ag.endpoint || "",
          model: ag.model || "",
          system_prompt: ag.system_prompt || "",
          allowed_tools: Array.isArray(ag.allowed_tools) ? ag.allowed_tools : [],
        };
        try { await navigator.clipboard.writeText(JSON.stringify(card, null, 2)); showToast("Copied secret-free Agent Card JSON!"); } catch (_) { showToast("Agent card prepared."); }
      }
      return;
    }
    if (d.editAgent) {
      const ag = (STATE?.agents || STATE?.config?.agents || []).find((x) => x.id === d.editAgent);
      if (ag) openAgentEditor(ag.owner_type || "mine", ag);
      return;
    }
    if (d.deleteAgent) {
      const r = await api("/api/agents/delete", "POST", { id: d.deleteAgent });
      if (r.ok) {
        if (r.state) STATE = r.state;
        else if (STATE && Array.isArray(r.agents)) STATE.agents = r.agents;
        else await refreshState();
        renderAgentsRoster();
        showToast("Deleted agent cleanly.");
      } else showToast(r.error || "Failed to delete agent.");
      return;
    }
    if (d.delShortcut !== undefined) {
      const idx = Number(d.delShortcut);
      if (Array.isArray(CUST_SHORTCUTS_DRAFT) && idx >= 0 && idx < CUST_SHORTCUTS_DRAFT.length) {
        CUST_SHORTCUTS_DRAFT.splice(idx, 1);
        renderCustomizeShortcutsList();
        previewLiveCustomization();
      }
      return;
    }
    if (d.installRepo) { switchTab("dev"); switchDevSubTab("viewport"); const r = await api("/api/workshop/install-repo", "POST", { repo: d.installRepo }); showToast(r.ok ? `Cloning/pulling ${d.installRepo}...` : r.error); return; }
    if (d.installRt) { switchTab("dev"); switchDevSubTab("viewport"); const r = await api("/api/runtime/install", "POST", { runtime_id: d.installRt }); showToast(r.ok ? `Cloning/pulling ${d.installRt}...` : r.error); return; }
    if (d.removeRepo) { SELECTED_REPOS.delete(d.removeRepo); const r = await api("/api/workshop/remove-repo", "POST", { repo: d.removeRepo }); if (r.ok) { STATE = r.state; renderRepositories(); showToast(`Removed ${d.removeRepo}`); } return; }
    if (d.pinRepo) { const r = await api("/api/workshop/pin-repo", "POST", { repo: d.pinRepo }); if (r.ok) { STATE = r.state; renderRepositories(); showToast(`${r.pinned ? "Pinned ★" : "Unpinned"} ${r.repo}`); } return; }
    if (d.forkRepo) { openEasyForkModal("runtime", d.forkRepo); return; }
    if (d.approveId) { const r = await api("/api/approvals/approve", "POST", { id: d.approveId }); if (r.ok) { APPROVALS = r.approvals; renderApprovals(); await loadChatState(); showToast(r.message || "Approved!"); } else showToast(r.error); return; }
    if (d.rejectId) { const r = await api("/api/approvals/reject", "POST", { id: d.rejectId }); if (r.ok) { APPROVALS = r.approvals; renderApprovals(); showToast("Rejected commit."); } return; }
    if (d.trackDisc) {
      try {
        const it = JSON.parse(decodeURIComponent(d.trackDisc));
        const r = await api("/api/workshop/add-repo", "POST", { repo: it.repo, category: it.category || "fork", vendor: it.vendor || "cross", tag: it.tag || "Discovered", license: it.license || "GPL-3.0-or-later" });
        if (r.ok) { STATE = r.state; it.already_tracked = true; renderRepositories(); renderDiscoverResults(); showToast(`Added ${it.repo} to tracked repos!`); }
      } catch (_) {}
      return;
    }
    if (d.mfAdd) {
      switchRepoSubTab("megafork");
      const chk = Array.from(document.querySelectorAll(".mf-src-chk")).find((c) => c.value === d.mfAdd);
      if (chk && !chk.disabled) { chk.checked = true; showToast(`Selected ${d.mfAdd} in MegaFork Studio!`); }
      else showToast("Track or verify license compatibility first.");
      return;
    }
    if (d.updAct) {
      const r = await api("/api/updates/integrate", "POST", { id: d.updId, repo: d.updRepo, sha: d.updSha, target_runtime_id: $("combinerTarget")?.value || STATE?.config?.active_runtime, strategy: d.updAct });
      if (r.ok) { UPDATES_STATE = r.status; APPROVALS = r.approvals || APPROVALS; renderUpdatesSensor(); renderApprovals(); renderRepositories(); showToast(r.message || "Integrated!"); }
      else showToast(r.error);
      return;
    }
    if (d.updDismiss) { const r = await api("/api/updates/dismiss", "POST", { id: d.updDismiss }); if (r.ok) { UPDATES_STATE = r; renderUpdatesSensor(); } return; }
    if (d.trackCand) {
      const r = await api("/api/workshop/add-repo", "POST", { repo: d.trackCand, category: "fork", vendor: "cross", tag: d.candTag || "PortWatch Scout", license: "GPL-3.0-or-later" });
      if (r.ok) { STATE = r.state; renderRepositories(); showToast(`Tracked ${d.trackCand}!`); }
      return;
    }
    if (d.activateRt) { const r = await api("/api/settings", "POST", { active_runtime: d.activateRt }); if (r.ok) { STATE = r.state; renderAll(); } }
    if (d.buildRt) { switchTab("dev"); switchDevSubTab("viewport"); const r = await api("/api/runtime/build", "POST", { runtime_id: d.buildRt }); showToast(r.ok ? `Building ${d.buildRt}...` : r.error); }
    if (d.downloadRt) {
      const btn = e.target.closest("button");
      const origText = btn ? btn.textContent : "⬇ Download Release";
      if (btn) { btn.disabled = true; btn.textContent = "Downloading..."; }
      try {
        const r = await api("/api/runtime/download-release", "POST", { runtime_id: d.downloadRt });
        if (r.ok) {
          showToast(r.message || `Downloaded release for ${d.downloadRt}!`);
          if (r.state) { STATE = r.state; renderAll(); }
          else await refreshState();
        } else if (!(await offerDownloadAlternative(d.downloadRt, r)) && !NO_DOWNLOAD_KINDS.includes(r.kind)) {
          showToast(`${r.error || `Release download failed for ${d.downloadRt}.`}${r.hint ? " " + r.hint : ""}`);
        }
      } finally {
        if (btn && btn.isConnected) { btn.disabled = false; btn.textContent = origText; }
      }
      return;
    }
    if (d.restoreSave) { const r = await api("/api/saves/restore", "POST", { slot: d.restoreSave }); showToast(r.ok ? r.message : r.error); await refreshState(); }
    if (d.mergeMs) { const r = await api("/api/milestones/merge", "POST", { id: d.mergeMs }); showToast(r.ok ? `Promoted ${d.mergeMs}` : r.error); await refreshState(); }
  });

  $("packageExeBtn").addEventListener("click", async () => { switchTab("dev"); switchDevSubTab("viewport"); const r = await api("/api/milestones/package-exe", "POST", {}); showToast(r.ok ? "Compiling ViceDeck.exe..." : r.error); });
  $("closeModalBtn").addEventListener("click", () => $("configModal").classList.add("hidden"));
  $("cancelModalBtn").addEventListener("click", () => $("configModal").classList.add("hidden"));
  $("saveModalBtn").addEventListener("click", async () => {
    const vals = {}; $("modalBody").querySelectorAll("[data-cfg-key]").forEach((el) => { vals[el.dataset.cfgKey] = el.value; });
    const res = await api("/api/mods/config", "POST", { id: EDITING_MOD_ID, values: vals });
    $("configModal").classList.add("hidden"); if (res.ok) { STATE = res.state; renderAll(); showToast("Mod config saved."); }
  });

  $("openOverlayBtn").addEventListener("click", () => api("/api/mods/open-folder", "POST", {}));
  $("openNewModBtn").addEventListener("click", () => $("createModModal").classList.remove("hidden"));
  $("closeCreateModalBtn").addEventListener("click", () => $("createModModal").classList.add("hidden"));
  $("cancelCreateModalBtn").addEventListener("click", () => $("createModModal").classList.add("hidden"));
  $("submitCreateModBtn").addEventListener("click", async () => {
    const res = await api("/api/mods/create", "POST", { name: $("newModName").value, description: $("newModDesc").value, env_key: $("newModKey").value, env_val: $("newModVal").value });
    if (res.ok) { STATE = res.state; $("createModModal").classList.add("hidden"); renderAll(); showToast("Custom mod added!"); }
  });

  $("snapshotSaveBtn").addEventListener("click", async () => { const r = await api("/api/saves/snapshot", "POST", { name: $("snapshotNameInput").value }); if (r.ok) { STATE = r.state; renderAll(); showToast(r.message); } else showToast(r.error); });
  $("scanWorkshopBtn").addEventListener("click", async () => { showToast("Scanning shared repos..."); const r = await api("/api/workshop/scan", "POST", {}); if (r.ok) { await refreshState(); await loadFeed24h(); showToast(`Scanned ${r.repos.length} repos.`); } });
  $("pagesDownloadTopBtn")?.addEventListener("click", () => openDownloadFlowModal(true));
  $("pagesDownloadHeroBtn")?.addEventListener("click", () => openDownloadFlowModal(true));
  $("closeDownloadFlowBtn")?.addEventListener("click", () => $("downloadFlowModal")?.classList.add("hidden"));
  $("cancelDownloadFlowBtn")?.addEventListener("click", () => $("downloadFlowModal")?.classList.add("hidden"));
  $("dlZipAgainBtn")?.addEventListener("click", () => openDownloadFlowModal(true));
  $("dlFlowOpenGuideBtn")?.addEventListener("click", () => { $("downloadFlowModal")?.classList.add("hidden"); switchTab("guide"); });
  document.querySelectorAll("#twSourceFilter [data-twsrc]").forEach((b) => b.addEventListener("click", () => { TW_SRC_FILTER = b.dataset.twsrc || "all"; renderTwitterSentiment(); }));
  $("twTweetList")?.addEventListener("click", async (e) => {
    const open = e.target.closest("[data-np-open]"), fol = e.target.closest("[data-np-follow]"), cp = e.target.closest("[data-np-copy]");
    if (open) { const r = await api("/api/open-external", "POST", { url: open.dataset.npOpen }); if (r && r.ok === false) window.open(open.dataset.npOpen, "_blank", "noopener"); }
    if (cp) { try { await navigator.clipboard.writeText(cp.dataset.npCopy); showToast("Link copied."); } catch (_) { showToast(cp.dataset.npCopy); } }
    if (fol) {
      fol.disabled = true;
      const r = await api("/api/workshop/import-repos", "POST", { text: fol.dataset.npFollow, pin: false });
      if (r?.ok) { STATE = r.state; renderTwitterSentiment(); showToast(`Following ${fol.dataset.npFollow}. It's in Repositories > My list.`); }
      else { fol.disabled = false; showToast(r?.error || "Could not follow that repo."); }
    }
  });
  document.querySelectorAll("#twSentimentFilter .seg-btn[data-twsent]").forEach((b) => {
    b.addEventListener("click", () => {
      TW_SENT_FILTER = b.dataset.twsent || "all";
      document.querySelectorAll("#twSentimentFilter .seg-btn[data-twsent]").forEach((x) => x.classList.toggle("active", x === b));
      renderTwitterSentiment();
    });
  });
  $("twSearchInput")?.addEventListener("input", renderTwitterSentiment);
  const submitTwFollow = async () => {
    const v = ($("twFollowInput")?.value || "").trim();
    if (!v) return showToast("Enter a @handle, #topic, or public RSS URL.");
    if (!/^https?:\/\//i.test(v) && !v.startsWith("#") && !/^@?[A-Za-z0-9_]{1,15}$/.test(v)) return showToast("X handles are 1-15 letters, digits or underscores (e.g. @ProjectLeonida).");
    const r = await api("/api/news/twitter/follow", "POST", { action: "add", value: v });
    if (r.ok) {
      if ($("twFollowInput")) $("twFollowInput").value = "";
      TWITTER_STATE = r;
      renderTwitterSentiment();
      showToast(`Following ${v}!`);
    } else showToast(r.error || "Unable to follow item.");
  };
  $("twFollowBtn")?.addEventListener("click", submitTwFollow);
  $("twFollowInput")?.addEventListener("keydown", (e) => { if (e.key === "Enter") submitTwFollow(); });
  $("refreshNewsBtn").addEventListener("click", async () => { await Promise.all([loadFeed24h(), loadTwitterSentiment(true), refreshState()]); showToast("News & X Sentiment refreshed."); });

  const fetchCommitsForRepo = async (repoOverride = "") => {
    const repo = repoOverride || $("combinerSource").value;
    $("combinerCommitsList").innerHTML = `<div class="muted">Fetching commits from ${esc(repo)}...</div>`;
    const res = await api("/api/workshop/commits", "POST", { repo });
    const box = $("combinerCommitsList");
    if (!res.ok) { box.innerHTML = `<div style="color:#ff8e8e">${esc(res.error)}</div>`; return; }
    box.innerHTML = "";
    res.commits.forEach((c) => {
      const row = document.createElement("div"); row.className = "commit-row";
      row.innerHTML = `<div><span class="commit-sha">${esc(c.sha)}</span> ${esc(c.message)}</div><div class="pane-actions"><button class="raised-btn raised-xs" data-act="approve">Submit Approval</button><button class="raised-btn raised-xs" data-act="pick">Cherry-Pick</button></div>`;
      row.querySelector('[data-act="approve"]').addEventListener("click", async () => {
        const ar = await api("/api/approvals/submit", "POST", { runtime_id: $("combinerTarget").value, source_repo: repo, sha: c.full_sha, subject: c.message, share_to_chat: $("approvalShareChatChk").checked });
        if (ar.ok) { APPROVALS = ar.approvals; renderApprovals(); await loadChatState(); showToast("Submitted to Approvals Queue!"); } else showToast(ar.error);
      });
      row.querySelector('[data-act="pick"]').addEventListener("click", async () => {
        const cr = await api("/api/workshop/combine", "POST", { runtime_id: $("combinerTarget").value, repo, sha: c.full_sha, commit: true });
        showToast(cr.ok ? cr.message : cr.error); await refreshState();
      });
      box.appendChild(row);
    });
  };
  $("fetchCommitsBtn").addEventListener("click", () => fetchCommitsForRepo());

  const collectAndSaveAllSettings = async () => {
    const dm = $("settingDisplayMode").value;
    const res = await api("/api/settings", "POST", {
      active_preset: $("settingPreset").value,
      active_runtime: $("settingRuntime").value,
      console: $("settingConsole").value,
      window_size: $("settingWindowSize").value,
      display_mode: dm,
      fullscreen: dm === "fullscreen",
      shader_backend: $("settingShaderBackend")?.value || "d3d12_native",
      dlss_fsr_mode: $("settingDlssFsr")?.value || "balanced",
      raytracing_mode: $("settingRaytracing")?.value || "hybrid",
      fps_cap: Number($("settingFpsCap")?.value || 0),
      texture_streaming_mb: Number($("settingTexPoolMb")?.value || 2048),
      process_priority: $("settingProcessPriority")?.value || "high",
      launch_args: $("settingLaunchArgs")?.value || "",
      async_compute: $("settingAsyncCompute")?.checked !== false,
      low_latency_mode: $("settingLowLatency")?.checked !== false,
      smooth_motion: $("settingSmoothMotion").checked,
      auto_enter_game: $("settingAutoEnter").checked,
      close_launcher_on_play: !!$("settingCloseOnPlay")?.checked,
      edition_name: $("settingEditionName")?.value || "ViceDeck",
      launcher_upstream: $("settingLauncherUpstream")?.value || "",
      launcher_branch: $("settingLauncherBranch")?.value || "main",
      tracker_url: $("settingTrackerUrl")?.value || "",
      multiplayer: {
        enabled: $("settingMpEnabled")?.checked !== false,
        nickname: $("settingMpNickname")?.value || "Pilot",
        role: $("settingMpRole")?.value || "auto",
        bind_port: Number($("settingMpPort")?.value || 18435),
        p2p_port: Number($("settingMpP2pPort")?.value || 18430),
        mesh_secret: $("settingMpSecret")?.value || "__KEEP__",
        tickrate: Number($("settingMpTickrate")?.value || 60),
        relay_url: $("settingMpRelay")?.value || "",
        nat_upnp: $("settingMpUpnp")?.checked !== false,
        udp_discovery: $("settingMpUdp")?.checked !== false,
      },
      app_prefs: {
        window_mode: $("settingWindowMode")?.value || "auto",
        auto_open_browser: $("settingAutoOpenBrowser")?.checked !== false,
        auto_check_updates: $("settingAutoCheckUpdates")?.checked !== false,
        auto_apply_updates: !!$("settingAutoApplyUpdates")?.checked,
        dev_watch_logs: !!$("settingDevWatchLogs")?.checked,
        low_overhead_game_mode: $("settingLowOverheadMode")?.checked !== false,
        pin_p_cores: $("settingPinPCores")?.checked !== false,
        high_perf_power_plan: !!$("settingHighPerfPower")?.checked,
        auto_backup_before_restore: $("settingAutoBackupSave")?.checked !== false,
        backup_saves_before_play: $("settingBackupBeforePlay")?.checked !== false,
        update_channel: $("updateChannelSel")?.value || STATE?.config?.app_prefs?.update_channel || "branch",
        shared_folder_mode: !!$("settingSharedFolderMode")?.checked,
        shared_folder_path: $("settingSharedFolderPath")?.value || "",
      },
    });
    if (res.ok) { STATE = res.state; renderAll(); showToast("All settings saved & applied!"); }
  };
  $("saveSettingsBtn").addEventListener("click", collectAndSaveAllSettings);

  $("savePathsBtn").addEventListener("click", async () => {
    const r = await api("/api/paths", "POST", {
      game_exe: $("settingGameExe").value,
      workspace_dir: $("settingWorkspaceDir").value,
      mods_dir: $("settingModsDir").value,
      saves_dir: $("settingSavesDir")?.value || "./workspace/saves",
      data_dir: $("settingDataDir")?.value || "",
      cache_dir: $("settingCacheDir")?.value || "./workspace/cache",
      tracker_url: $("settingTrackerUrl").value,
      edition_name: $("settingEditionName")?.value || "ViceDeck",
      launcher_upstream: $("settingLauncherUpstream")?.value || "",
    });
    if (r.ok) { STATE = r.state; renderAll(); loadPreflight(); showToast("Paths & edition settings saved!"); }
  });
  $("runPreflightBtn")?.addEventListener("click", async () => { await loadPreflight(); showToast("Preflight verification updated!"); });
  $("previewLaunchBtn")?.addEventListener("click", previewLaunchCommand);
  $("envPreviewCmdBtn")?.addEventListener("click", async () => { switchSettingsSubTab("graphics"); await previewLaunchCommand(); });
  $("applyPresetEnvBtn")?.addEventListener("click", async () => {
    const r = await api("/api/settings", "POST", { custom_env: {} });
    if (r.ok) { STATE = r.state; renderSettings(); showToast("Cleared custom env overrides — active preset defaults restored."); }
  });
  $("settingsGoMessagesBtn")?.addEventListener("click", () => switchTab("messages"));
  $("settingsGoMpWarehouseBtn")?.addEventListener("click", () => {
    switchTab("mods");
    switchModsSubTab("warehouse");
    WAREHOUSE_CAT = "multiplayer";
    document.querySelectorAll("#whCategoryPills .seg-btn[data-whcat]").forEach((x) => x.classList.toggle("active", x.dataset.whcat === "multiplayer"));
    renderWarehouse();
  });
  $("settingsOpenUpdateModalBtn")?.addEventListener("click", openRestartUpdateModal);
  $("settingsOpenForkModalBtn")?.addEventListener("click", () => openEasyForkModal("launcher"));
  $("resetSettingsKeepPathsBtn")?.addEventListener("click", async () => {
    const r = await api("/api/settings/reset", "POST", { keep_paths: true });
    if (r.ok) { STATE = r.state; renderAll(); showToast("Presets & launch flags reset (paths kept)."); }
  });
  $("resetSettingsFullBtn")?.addEventListener("click", async () => {
    const r = await api("/api/settings/reset", "POST", { keep_paths: false });
    if (r.ok) { STATE = r.state; renderAll(); showToast("Full factory reset complete."); openSetupWizard(); }
  });

  $("exportBundleBtn").addEventListener("click", async () => {
    const r = await api("/api/config/export"); if (!r.ok) return;
    const blob = new Blob([JSON.stringify(r.bundle, null, 2)], { type: "application/json" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "vicedeck-bundle.json"; a.click();
    showToast("Exported shareable ViceDeck bundle!");
  });
  $("importBundleBtn").addEventListener("click", () => $("importBundleFile").click());
  $("importBundleFile").addEventListener("change", async (e) => {
    const f = e.target.files?.[0]; if (!f) return;
    try {
      const parsed = JSON.parse(await f.text());
      const r = await api("/api/config/import", "POST", { bundle: parsed, merge: $("importMergeChk")?.checked !== false });
      if (r.ok) { STATE = r.state; renderAll(); showToast("Imported bundle cleanly!"); }
    } catch (_) { showToast("Invalid bundle JSON file."); }
  });

  $("addCustomEnvBtn").addEventListener("click", async () => {
    const k = $("customEnvKey").value.trim(), v = $("customEnvVal").value.trim(); if (!k) return;
    const r = await api("/api/settings", "POST", { custom_env: { ...(STATE.config.custom_env || {}), [k]: v } });
    if (r.ok) { STATE = r.state; renderSettings(); showToast(`Set ${k}=${v}`); }
  });

  // Customize & Theme Sub-Tab
  document.querySelectorAll("#themeSwatchGrid .theme-swatch[data-theme-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.themePreset;
      const preset = THEME_PRESETS[key];
      document.querySelectorAll("#themeSwatchGrid .theme-swatch").forEach((x) => x.classList.toggle("active", x === btn));
      if (preset) {
        if ($("custAccentPrimary")) $("custAccentPrimary").value = preset.primary;
        if ($("custAccentSecondary")) $("custAccentSecondary").value = preset.secondary;
      }
      previewLiveCustomization();
    });
  });
  ["custAccentPrimary", "custAccentSecondary", "custDensitySelect", "custEditionName", "custHeroKicker", "custHeroTagline"].forEach((id) => {
    $(id)?.addEventListener("input", previewLiveCustomization);
    $(id)?.addEventListener("change", previewLiveCustomization);
  });
  $("custFontScaleRange")?.addEventListener("input", (e) => {
    if ($("custFontScaleVal")) $("custFontScaleVal").textContent = `${e.target.value}%`;
    previewLiveCustomization();
  });
  document.querySelectorAll("#custTabVisGrid input[data-cust-tab]").forEach((chk) => {
    chk.addEventListener("change", previewLiveCustomization);
  });
  $("addCustShortcutBtn")?.addEventListener("click", () => {
    const lbl = ($("custShortcutLabel")?.value || "").trim();
    const act = $("custShortcutTarget")?.value || "tab:repositories";
    if (!lbl) return showToast("Enter a shortcut label first.");
    CUST_SHORTCUTS_DRAFT = Array.isArray(CUST_SHORTCUTS_DRAFT) ? CUST_SHORTCUTS_DRAFT : [];
    CUST_SHORTCUTS_DRAFT.push({ id: `sc_${Date.now().toString(36)}`, label: lbl, action: act, icon: "" });
    $("custShortcutLabel").value = "";
    renderCustomizeShortcutsList();
    previewLiveCustomization();
  });
  $("saveCustomizeBtn")?.addEventListener("click", async () => {
    const payload = previewLiveCustomization();
    const r = await api("/api/customize", "POST", payload);
    if (r.ok) {
      if (r.state) STATE = r.state;
      else if (STATE?.config) STATE.config.ui_customization = r.ui_customization || payload;
      CUST_SHORTCUTS_DRAFT = null;
      renderAll();
      showToast("Theme & layout customization saved!");
    } else showToast(r.error || "Failed to save theme customization.");
  });
  $("resetCustomizeBtn")?.addEventListener("click", async () => {
    const def = defaultStaticConfig().ui_customization;
    CUST_SHORTCUTS_DRAFT = def.custom_shortcuts.map((x) => ({ ...x }));
    const r = await api("/api/customize", "POST", { ...def, edition_name: "ViceDeck" });
    if (r.ok) {
      if (r.state) STATE = r.state;
      else if (STATE?.config) STATE.config.ui_customization = def;
      CUST_SHORTCUTS_DRAFT = null;
      renderAll();
      showToast("Reset theme & layout to defaults.");
    } else showToast(r.error || "Reset failed.");
  });
}

function connectSSE() {
  if (PAGES_MODE) return;
  const es = new EventSource("/api/events");
  window.VD_EVENTS = es; // additive scripts (sessions.js) subscribe to their own events
  let sseOpenedOnce = false;
  es.onopen = async () => {
    // EventSource auto-reconnects; anything broadcast while disconnected was missed, so resync.
    if (!sseOpenedOnce) { sseOpenedOnce = true; return; }
    try {
      await refreshState();
      await Promise.all([loadChatState(), loadUpdatesStatus()]);
    } catch (_) {}
  };
  es.onerror = () => {
    // A 401 (backend restarted with a new session token) closes the stream for good; let api() reload.
    if (es.readyState === EventSource.CLOSED) setTimeout(() => { api("/api/health").then(() => api("/api/state")).then((st) => { if (st && st.config) { STATE = st; renderAll(); connectSSE(); } }); }, 2000);
  };
  window.VDGuide?.attachSSE?.(es);
  es.addEventListener("telemetry", (ev) => { const d = JSON.parse(ev.data); renderStatusControls(d.status, d.hw, d.telemetry); });
  es.addEventListener("status", (ev) => { const d = JSON.parse(ev.data); if (STATE) { STATE.status = d.status; renderStatusControls(d.status, STATE.hw, STATE.telemetry); } });
  es.addEventListener("log", (ev) => { const d = JSON.parse(ev.data); if (STATE) STATE.log_tail = (STATE.log_tail || []).concat([d.line]).slice(-200); scheduleRenderLogs(); });
  es.addEventListener("chat_msg", async (ev) => {
    const msg = JSON.parse(ev.data);
    if (!$("tab-messages")?.classList.contains("active")) { CHAT_UNREAD++; renderChatUnread(); }
    await loadChatState(); showToast(`${msg.author}: ${msg.text.slice(0, 48)}`);
  });
  es.addEventListener("hot_reload", (ev) => {
    const d = JSON.parse(ev.data);
    if (d.file === "styles.css") { const link = $("mainCss"); if (link) link.href = `styles.css?v=${d.ts}`; showToast("Hot-reloaded styles.css"); }
    else location.reload();
  });
  es.addEventListener("job_done", async (ev) => {
    const d = JSON.parse(ev.data);
    if (d.prebuild) { showToast(d.prebuild.message || `Shader pre-build ${d.prebuild.status}.`); loadPrebuildStatus(true); }
    else showToast(`Job ${d.kind} finished (exit ${d.exit_code}).`);
    await refreshState();
  });
  es.addEventListener("updates_found", (ev) => { try { UPDATES_STATE = JSON.parse(ev.data); renderUpdatesSensor(); renderRepositories(); } catch (_) {} });
  es.addEventListener("launcher_update", (ev) => {
    try {
      const d = JSON.parse(ev.data);
      if (STATE) STATE.launcher_update = d;
      LAUNCHER_UPD_INFO = d;
      if (d?.remote_sha && d.remote_sha !== LAST_SEEN_UPDATE_SHA) {
        AUTO_UPDATE_BANNER_DISMISSED = false;
        LAST_SEEN_UPDATE_SHA = d.remote_sha;
      }
      renderAutoUpdateBanner(d);
      if (d?.update_available) showToast(`ViceDeck update ready (${String(d.remote_sha || "").slice(0, 8)})!`);
    } catch (_) {}
  });
  es.addEventListener("prebuild", (ev) => { try { renderPrebuild({ supported: true, running: true }, JSON.parse(ev.data)); } catch (_) {} });
  es.addEventListener("crash_triage", (ev) => {
    try {
      const d = JSON.parse(ev.data);
      if (STATE) STATE.last_crash = d;
      renderCrashTriageBanner();
      showToast(d?.title ? `Game crashed: ${d.title}` : "Game crash detected — triage ready.");
    } catch (_) {}
  });
}

// ===== Demo fidelity: curated list from versioned repo data, stats snapshot, README peek, News sources =====
// Single source of truth for the curated list is ui/config.example.json (byte-identical to app/), plus the
// community list (rendered by the community block). Stars/last-push only come from the committed snapshot
// ui/data/repo-stats.json (tools/refresh_repo_stats.py) and are always labelled "snapshot as of <date>".
let REPO_STATS = null;
let CURATED_SOURCE = null;
let NEWS_SOURCES_FILE = null;
let X_TAG_FILTER = "all";
const README_CACHE = new Map();
const EXPANDED_REPOS = new Set();
const PAGES_LAUNCHER_MSG = "Download the launcher to use this — it needs the local ViceDeck backend (⬇ Download This Launcher, then run Launch-ViceDeck.bat).";

function pagesNeedsLauncher(what, toastNow = false) {
  const msg = what ? `${what}: ${PAGES_LAUNCHER_MSG}` : PAGES_LAUNCHER_MSG;
  if (toastNow) showToast(msg);
  return { ok: false, needs_launcher: true, preview: true, error: msg };
}

async function fetchJsonOptional(url, opts = {}) {
  try {
    const r = await fetch(url, { cache: "no-cache", ...opts });
    if (!r.ok) return null;
    return await r.json();
  } catch (_) {
    return null;
  }
}

async function loadRepoStatsSnapshot() {
  if (REPO_STATS) return REPO_STATS;
  const data = await fetchJsonOptional("data/repo-stats.json");
  const repos = {};
  Object.entries((data && data.repos) || {}).forEach(([k, v]) => { repos[k.toLowerCase()] = v; });
  REPO_STATS = { generated_at: data?.generated_at || null, repos, count: Object.keys(repos).length };
  return REPO_STATS;
}

function repoStat(slug) {
  return REPO_STATS?.repos?.[String(slug || "").toLowerCase()] || null;
}

function statsAsOfLabel() {
  if (!REPO_STATS?.generated_at || !REPO_STATS.count) return "no stats snapshot yet";
  return `snapshot as of ${String(REPO_STATS.generated_at).slice(0, 10)}`;
}

function shortDate(iso) {
  const s = String(iso || "");
  return /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(0, 10) : s;
}

// Re-sync the Pages preview's localStorage copy with the versioned curated list on every load, keeping the
// visitor's own preview edits (added / removed / pinned repos, preview-built runtimes).
async function syncPagesCurated() {
  if (!PAGES_MODE || !PAGES_DB) return;
  const db = PAGES_DB;
  // Community drops (community/repos.json) are merged at render time by the community block
  // (communityTableRows), so only the curated config is synced into the preview DB here.
  const cfg = await fetchJsonOptional("config.example.json");
  if (!cfg || !Array.isArray(cfg.tracked_repos)) {
    CURATED_SOURCE = { file: "built-in fallback", repos: (db.config.tracked_repos || []).length, runtimes: (db.config.runtimes || []).length, community: 0 };
    return;
  }
  const key = (r) => String(r?.repo || "").toLowerCase();
  const hadBase = Array.isArray(db.curated_base);
  const base = new Set(db.curated_base || []);
  const cur = Array.isArray(db.config.tracked_repos) ? db.config.tracked_repos : [];
  const curMap = new Map(cur.map((r) => [key(r), r]));
  const freshSlugs = new Set(cfg.tracked_repos.map(key));
  const removed = hadBase ? new Set([...base].filter((k) => !curMap.has(k))) : new Set();
  const next = [];
  const seen = new Set();
  cfg.tracked_repos.forEach((f) => {
    const k = key(f);
    if (!k || removed.has(k) || seen.has(k)) return;
    seen.add(k);
    const prev = curMap.get(k);
    next.push({ ...f, pinned: prev ? !!prev.pinned : !!f.pinned });
  });
  cur.forEach((r) => {
    const k = key(r);
    if (!k || seen.has(k) || base.has(k) || freshSlugs.has(k)) return;
    seen.add(k);
    next.push(r);
  });
  db.config.tracked_repos = next;
  db.curated_base = [...freshSlugs];

  if (Array.isArray(cfg.runtimes)) {
    const rbase = new Set(db.curated_runtime_base || []);
    const hadR = Array.isArray(db.curated_runtime_base);
    const curR = Array.isArray(db.config.runtimes) ? db.config.runtimes : [];
    const curRIds = new Set(curR.map((r) => r.id));
    const freshIds = new Set(cfg.runtimes.map((r) => r.id));
    const rRemoved = hadR ? new Set([...rbase].filter((id) => !curRIds.has(id))) : new Set();
    const prevR = new Map(curR.map((r) => [r.id, r]));
    const nextR = cfg.runtimes.filter((r) => !rRemoved.has(r.id)).map((r) => ({ ...r, branch: prevR.get(r.id)?.branch || r.branch }));
    curR.forEach((r) => { if (!freshIds.has(r.id) && !rbase.has(r.id)) nextR.push(r); });
    db.config.runtimes = nextR;
    db.curated_runtime_base = [...freshIds];
    if (!nextR.some((r) => r.id === db.config.active_runtime) && nextR[0]) db.config.active_runtime = cfg.active_runtime || nextR[0].id;
  }
  ["news", "featured_slides", "mods_warehouse", "launcher_version"].forEach((k) => { if (cfg[k] !== undefined) db.config[k] = cfg[k]; });
  CURATED_SOURCE = { file: "ui/config.example.json", repos: cfg.tracked_repos.length, runtimes: (cfg.runtimes || []).length, community: 0 };
  savePagesDB();
}

function renderCuratedSourceMeta() {
  const el = $("curatedSourceMeta");
  if (!el || !STATE?.config) return;
  const tracked = (STATE.config.tracked_repos || []).length;
  const stats = statsAsOfLabel();
  const communityShown = (typeof communityTableRows === "function" ? communityTableRows(STATE.config.tracked_repos || []) : []).filter((r) => r.community).length;
  if (PAGES_MODE) {
    const src = CURATED_SOURCE || { file: "ui/config.example.json", repos: tracked, runtimes: (STATE.config.runtimes || []).length, community: 0 };
    el.innerHTML = `<span class="news-tag">LIVE FROM REPO</span> ${esc(String(src.repos))} curated repo(s) &amp; ${esc(String(src.runtimes))} runtime(s) from <code>${esc(src.file)}</code>${communityShown ? ` + ${esc(String(communityShown))} accepted community link(s) from <code>community/repos.json</code>` : ""} · showing ${esc(String(tracked + communityShown))} · stars/last push: ${esc(stats)} · click ▸ for README`;
  } else {
    el.innerHTML = `${esc(String(tracked))} watched repo(s) in your config.json (seeded from the versioned <code>app/config.example.json</code>${communityShown ? `, + ${esc(String(communityShown))} accepted community` : ""}) · stars/last push: ${esc(stats)} · click ▸ for README`;
  }
}

function readmeFirstParagraph(md) {
  const lines = String(md || "").replace(/\r/g, "").split("\n");
  const paras = [];
  let buf = [];
  let inCode = false;
  const flush = () => { if (buf.length) { paras.push(buf.join(" ")); buf = []; } };
  for (const raw of lines) {
    const line = raw.trim();
    if (line.startsWith("```")) { inCode = !inCode; flush(); continue; }
    if (inCode) continue;
    if (!line) { flush(); continue; }
    if (/^(#|!\[|\[!\[|<|>|\||-{3,}|={3,}|\*{3,})/.test(line)) { flush(); continue; }
    buf.push(line);
  }
  flush();
  const clean = (s) => s
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/<[^>]+>/g, "")
    .replace(/[*_`]{1,3}([^*_`]+)[*_`]{1,3}/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
  const p = paras.map(clean).find((s) => s.length >= 25) || paras.map(clean).find(Boolean) || "";
  return p.length > 420 ? `${p.slice(0, 417)}…` : p;
}

async function loadRepoReadme(slug) {
  const k = slug.toLowerCase();
  if (README_CACHE.has(k)) return README_CACHE.get(k);
  README_CACHE.set(k, { loading: true });
  let res = { text: "", error: "" };
  try {
    const r = await fetch(`https://raw.githubusercontent.com/${slug.split("/").map(encodeURIComponent).join("/")}/HEAD/README.md`, { cache: "force-cache" });
    if (r.ok) res.text = readmeFirstParagraph(await r.text()) || "(README has no plain-text intro paragraph)";
    else res.error = r.status === 404 ? "No README.md found on the default branch." : `README unavailable (HTTP ${r.status}).`;
  } catch (_) {
    res.error = "README could not be fetched (offline or blocked).";
  }
  README_CACHE.set(k, res);
  return res;
}

function buildRepoDetailRow(r) {
  const tr = document.createElement("tr");
  tr.className = "repo-detail-row";
  const st = repoStat(r.repo);
  const rm = README_CACHE.get(String(r.repo).toLowerCase());
  const gh = `https://github.com/${r.repo}`;
  const statBits = st
    ? [`★ ${st.stars ?? 0}`, `⑂ ${st.forks ?? 0}`, st.pushed_at ? `last push ${shortDate(st.pushed_at)}` : "", st.license ? `SPDX ${st.license}` : "", st.archived ? "ARCHIVED" : "", st.missing ? "repo not found" : ""].filter(Boolean).join(" · ")
    : "";
  const readmeHtml = !rm || rm.loading ? `<span class="muted">Loading README intro from raw.githubusercontent.com…</span>` : rm.text ? esc(rm.text) : `<span class="muted">${esc(rm.error)}</span>`;
  tr.innerHTML = `<td></td><td colspan="8">
    <div class="repo-detail">
      <div class="repo-detail-desc">${esc(st?.description || r.notes || r.tag || "")}${r.submitted_by ? ` <span class="muted">· dropped by ${esc(r.submitted_by)}</span>` : ""}</div>
      <div class="repo-detail-readme"><span class="news-tag">README</span> ${readmeHtml}</div>
      <div class="repo-detail-foot">
        <span class="muted">${st ? `${esc(statBits)} <em>(${esc(statsAsOfLabel())})</em>` : `Stars / last push: ${esc(statsAsOfLabel())} — run <code>tools/refresh_repo_stats.py</code>`}</span>
        <span class="pane-actions"><a class="raised-btn raised-xs" href="${esc(gh)}" target="_blank" rel="noopener noreferrer">GitHub ↗</a><a class="raised-btn raised-xs" href="${esc(gh)}#readme" target="_blank" rel="noopener noreferrer">Full README ↗</a></span>
      </div>
    </div></td>`;
  if (!rm) loadRepoReadme(r.repo).then(() => { if (EXPANDED_REPOS.has(r.repo) && STATE) renderRepositories(); });
  return tr;
}

document.addEventListener("click", (e) => {
  const b = e.target?.closest?.("[data-repo-expand]");
  if (b) {
    const slug = b.dataset.repoExpand;
    if (EXPANDED_REPOS.has(slug)) EXPANDED_REPOS.delete(slug); else EXPANDED_REPOS.add(slug);
    if (STATE) renderRepositories();
    return;
  }
  const xt = e.target?.closest?.("[data-xtag]");
  if (xt) { X_TAG_FILTER = xt.dataset.xtag || "all"; renderXHandleCards(); return; }
  const um = e.target?.closest?.("[data-unmute-all]");
  if (um) {
    (async () => {
      let last = null;
      for (const m of (TWITTER_STATE?.muted || [])) last = await api("/api/news/twitter/follow", "POST", { action: "unmute", value: m });
      if (last?.ok) { TWITTER_STATE = last; renderTwitterSentiment(); showToast("Restored hidden shared accounts."); }
    })();
  }
});

// --- News: shared X handle list (app/news_sources.json, ui/news_sources.json in Pages) ---
async function loadNewsSourcesFile() {
  if (NEWS_SOURCES_FILE) return NEWS_SOURCES_FILE;
  const raw = await fetchJsonOptional("news_sources.json");
  const handles = [];
  const seen = new Set();
  (raw?.x_handles || []).forEach((h) => {
    const v = String((typeof h === "string" ? h : h?.handle) || "").replace(/^@/, "").trim();
    if (!/^[A-Za-z0-9_]{1,15}$/.test(v) || seen.has(v.toLowerCase())) return;
    seen.add(v.toLowerCase());
    handles.push({ handle: v, label: String(h?.label || v), tags: Array.isArray(h?.tags) ? h.tags.map(String) : [], ...(h?.example ? { example: true } : {}) });
  });
  NEWS_SOURCES_FILE = {
    x_handles: handles,
    topics: (raw?.topics || []).map(String),
    rss_feeds: (raw?.rss_feeds || []).filter((f) => String(f?.url || "").startsWith("https://")),
    loaded: !!raw,
  };
  return NEWS_SOURCES_FILE;
}

async function pagesNewsFeed(path, body) {
  const db = PAGES_DB;
  const src = await loadNewsSourcesFile();
  if (!db.tw_user) {
    const legacy = new Set(["@projectleonida", "@portwatchvi", "@itsnotrexed", "@marvisakdev", "@belobugamd", "@vicedeckhub"]);
    const old = db.config.twitter_feed || {};
    db.tw_user = {
      handles: (old.handles || []).filter((h) => !legacy.has(String(h).toLowerCase())),
      topics: [],
      rss_urls: (old.rss_urls || []).filter((u) => /^https?:\/\//i.test(String(u))),
      muted: [],
    };
    delete db.config.twitter_feed;
  }
  const tu = db.tw_user;
  const sharedSet = new Set(src.x_handles.map((h) => h.handle.toLowerCase()));
  if (path === "/api/news/twitter/follow") {
    const v = String(body?.value || "").trim();
    if (!v) return { ok: false, error: "Enter a @handle, #topic, or public RSS URL." };
    const h = v.replace(/^https?:\/\/(www\.)?(x|twitter)\.com\//i, "").replace(/^@/, "").replace(/\/+$/, "");
    if (body?.action === "unmute") {
      tu.muted = tu.muted.filter((m) => m.toLowerCase() !== h.toLowerCase() && m.toLowerCase() !== v.toLowerCase());
    } else if (body?.action === "remove") {
      tu.handles = tu.handles.filter((x) => x.replace(/^@/, "").toLowerCase() !== h.toLowerCase());
      tu.topics = tu.topics.filter((x) => x.toLowerCase() !== v.toLowerCase());
      tu.rss_urls = tu.rss_urls.filter((x) => x !== v);
      const isSharedTopic = src.topics.some((t) => t.toLowerCase() === v.toLowerCase());
      const muteKey = sharedSet.has(h.toLowerCase()) && !v.startsWith("#") ? h : (isSharedTopic ? v : "");
      if (muteKey && !tu.muted.some((m) => m.toLowerCase() === muteKey.toLowerCase())) tu.muted.push(muteKey);
    } else if (/^https?:\/\//i.test(v) && !/^https?:\/\/(www\.)?(x|twitter)\.com\//i.test(v)) {
      if (!tu.rss_urls.includes(v)) tu.rss_urls.push(v);
    } else if (v.startsWith("#")) {
      if (!/^#[A-Za-z0-9_]{1,50}$/.test(v)) return { ok: false, error: "Topics look like #Name (letters, digits, underscore)." };
      if (!tu.topics.some((x) => x.toLowerCase() === v.toLowerCase())) tu.topics.push(v);
      tu.muted = tu.muted.filter((m) => m.toLowerCase() !== v.toLowerCase());
    } else {
      if (!/^[A-Za-z0-9_]{1,15}$/.test(h)) return { ok: false, error: "X handles are 1-15 letters, digits or underscores (e.g. @ProjectLeonida)." };
      tu.muted = tu.muted.filter((m) => m.toLowerCase() !== h.toLowerCase());
      if (!sharedSet.has(h.toLowerCase()) && !tu.handles.some((x) => x.replace(/^@/, "").toLowerCase() === h.toLowerCase())) tu.handles.push(`@${h}`);
    }
    savePagesDB();
  }
  const muted = new Set(tu.muted.map((m) => m.toLowerCase()));
  const rows = src.x_handles.filter((h) => !muted.has(h.handle.toLowerCase())).map((h) => ({ ...h, origin: "repo" }));
  tu.handles.forEach((x) => {
    const h = x.replace(/^@/, "");
    if (!rows.some((r) => r.handle.toLowerCase() === h.toLowerCase())) rows.push({ handle: h, label: h, tags: ["followed"], origin: "user" });
  });
  const topics = [];
  [...src.topics, ...tu.topics].forEach((t) => { if (!muted.has(t.toLowerCase()) && !topics.some((x) => x.toLowerCase() === t.toLowerCase())) topics.push(t); });
  const feeds = [...src.rss_feeds.map((f) => ({ ...f, origin: "repo" })), ...tu.rss_urls.map((u) => ({ url: u, label: u, origin: "user" }))];
  const samples = [
    { id: "s1", text: "Async DXIL shader pipeline warmup + 1024px mip reclamation are the usual first fixes for frame pacing on 8GB NVIDIA & AMD RDNA2 laptops. #PortWatch #VRAM8GB", tags: ["#PortWatch", "#VRAM8GB"], sentiment: "bullish", sentiment_score: 0.5 },
    { id: "s2", text: "RDNA3 Wave64 compute barrier tuning is worth testing on Radeon 6000/7000 when dense areas stutter. #RDNA3 #VIctory", tags: ["#RDNA3", "#VIctory"], sentiment: "neutral", sentiment_score: 0.1 },
    { id: "s3", text: "Watch memory residency during high-speed traversal on 8GB cards; enable the card-buffer clamp mod if textures swap late. #Leonida", tags: ["#Leonida", "#VRAM8GB"], sentiment: "cautious", sentiment_score: -0.3 },
  ].map((s) => ({ ...s, handle: "", display_name: "ViceDeck tip", source: "Offline sample · not a live post", sample: true, age: "Built-in", url: `https://x.com/search?q=${encodeURIComponent(s.tags[0])}` }));
  const releaseNotes = (db.config.news || []).slice(0, 3).map((n, i) => ({ id: `rel${i}`, handle: "", display_name: "ViceDeck release notes", source: "Repo news (config.example.json)", text: `${n.title} — ${n.body}`, tags: [], sentiment: "bullish", sentiment_score: 0.4, age: n.date || "Today", url: "" }));
  const tweets = [...releaseNotes, ...samples];
  const bull = tweets.filter((t) => t.sentiment === "bullish").length;
  const caut = tweets.filter((t) => t.sentiment === "cautious").length;
  const tot = Math.max(1, tweets.length);
  const bullPct = Math.round((bull / tot) * 100), cautPct = Math.round((caut / tot) * 100);
  return {
    ok: true,
    tweets,
    sentiment: { overall: bull >= caut ? "Bullish" : "Cautious", score: 0.3, bullish_pct: bullPct, neutral_pct: Math.max(0, 100 - bullPct - cautPct), cautious_pct: cautPct, total: tweets.length, trending_tags: topics.slice(0, 5) },
    handles: rows.map((r) => `@${r.handle}`),
    topics,
    rss_urls: feeds.map((f) => f.url),
    rss_feeds: feeds,
    sources: rows.map((r) => ({ ...r, url: `https://x.com/${r.handle}`, feed_status: "none", latest: [] })),
    muted: [...tu.muted],
    live_posts: 0,
    feed_mode: "preview",
    sources_file: src.loaded ? "ui/news_sources.json" : "ui/news_sources.json (missing)",
    updated: "Pages preview",
  };
}

function renderXHandleCards() {
  const grid = $("xHandleGrid");
  if (!grid || !TWITTER_STATE) return;
  const sources = Array.isArray(TWITTER_STATE.sources) ? TWITTER_STATE.sources
    : (TWITTER_STATE.handles || []).map((h) => ({ handle: String(h).replace(/^@/, ""), label: String(h).replace(/^@/, ""), tags: [], origin: "user", url: `https://x.com/${String(h).replace(/^@/, "")}`, feed_status: "none", latest: [] }));
  const tags = [...new Set(sources.flatMap((s) => s.tags || []))].sort();
  const tagBar = $("xHandleTagBar");
  if (tagBar) {
    if (X_TAG_FILTER !== "all" && !tags.includes(X_TAG_FILTER)) X_TAG_FILTER = "all";
    tagBar.innerHTML = tags.length > 1 ? ["all", ...tags].map((t) => `<button class="seg-btn ${t === X_TAG_FILTER ? "active" : ""}" data-xtag="${esc(t)}">${esc(t === "all" ? "All" : t)}</button>`).join("") : "";
  }
  const shown = sources.filter((s) => X_TAG_FILTER === "all" || (s.tags || []).includes(X_TAG_FILTER));
  const repoCount = sources.filter((s) => s.origin === "repo").length;
  const userCount = sources.length - repoCount;
  const live = sources.filter((s) => s.feed_status === "live").length;
  const meta = $("xHandlesMeta");
  if (meta) {
    const mutedN = (TWITTER_STATE.muted || []).length;
    meta.innerHTML = `${esc(String(repoCount))} from <code>${esc(TWITTER_STATE.sources_file || "news_sources.json")}</code>${userCount ? ` + ${esc(String(userCount))} you follow` : ""} · ${live ? `${esc(String(live))} live feed(s)` : "no live X feed — use Open on X"}${mutedN ? ` · <button class="link-btn" data-unmute-all="1">restore ${esc(String(mutedN))} hidden</button>` : ""}`;
  }
  if (!shown.length) {
    grid.innerHTML = `<div class="muted">No X accounts yet. Add handles to <code>app/news_sources.json</code> (<code>python tools/news_sources.py add &lt;handle&gt;</code>) or follow one above.</div>`;
    return;
  }
  grid.innerHTML = "";
  shown.forEach((s) => {
    const card = document.createElement("div");
    card.className = "x-handle-card";
    const url = safeUrl(s.url) || `https://x.com/${encodeURIComponent(s.handle)}`;
    const latest = (s.latest || []).slice(0, 2);
    const latestHtml = latest.length
      ? latest.map((t) => `<div class="x-handle-post">${esc(String(t.text || "").slice(0, 180))}${t.url ? ` <a href="${esc(safeUrl(t.url))}" target="_blank" rel="noopener noreferrer">↗</a>` : ""}<div class="muted" style="font-size:10px;">${esc(t.source || "feed")} · ${esc(t.age || "")}</div></div>`).join("")
      : `<div class="x-handle-post muted">No live feed — open on X to see the latest posts.</div>`;
    card.innerHTML = `
      <div class="tweet-avatar">${esc((s.label || s.handle || "?").replace(/^@/, "").slice(0, 1).toUpperCase())}</div>
      <div class="x-handle-main">
        <div class="x-handle-name"><strong>${esc(s.label || s.handle)}</strong><span class="muted x-handle-at">@${esc(s.handle)}</span></div>
        <div class="x-handle-tags">
          <span class="news-tag ${s.origin === "repo" ? "x-origin-repo" : "x-origin-user"}">${s.origin === "repo" ? "SHARED LIST" : "YOU FOLLOW"}</span>
          ${s.example ? `<span class="news-tag x-example" title="Placeholder entry in news_sources.json">EXAMPLE</span>` : ""}
          ${s.feed_status === "live" ? `<span class="news-tag x-live">LIVE FEED</span>` : ""}
          ${(s.tags || []).map((t) => `<span class="news-tag">#${esc(t)}</span>`).join("")}
        </div>
        ${latestHtml}
      </div>
      <div class="x-handle-actions">
        <a class="raised-btn raised-play-sm" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Open on X ↗</a>
        <button class="raised-btn raised-xs" data-unfollow-tw="@${esc(s.handle)}" title="${s.origin === "repo" ? "Hide this shared account on this device" : "Unfollow"}">${s.origin === "repo" ? "Hide" : "Unfollow"}</button>
      </div>`;
    grid.appendChild(card);
  });
}

// --- Pages download target: packaged ZIP from the Pages workflow, else the GitHub repo ZIP, else say so ---
async function resolvePagesDownloadTargetV2() {
  if (RESOLVED_DL_TARGET) return RESOLVED_DL_TARGET;
  const host0 = (location.hostname || "").toLowerCase();
  const localHost = !host0 || host0 === "localhost" || host0 === "127.0.0.1" || host0 === "[::1]" || location.protocol === "file:";
  // pages-meta.json only exists on a Pages deploy; skip the request on a local static preview (no 404 noise).
  const meta = localHost ? null : await fetchJsonOptional("pages-meta.json", { cache: "no-store" });
  const zipUrl = meta?.zip_url || "downloads/ViceDeck-Standalone.zip";
  if (meta) {
    try {
      const z = await fetch(zipUrl, { method: "HEAD", cache: "no-store" });
      if (z.ok) {
        RESOLVED_DL_TARGET = { url: zipUrl, filename: "ViceDeck-Standalone.zip", kind: "pages-artifact", label: `${meta.repo || "ViceDeck"}${meta.version ? ` v${meta.version}` : ""}`, sha256: meta.zip_sha256 || "" };
        return RESOLVED_DL_TARGET;
      }
    } catch (_) {}
    if (meta.github_zip_url) {
      RESOLVED_DL_TARGET = { url: meta.github_zip_url, filename: `${(meta.repo || "ViceDeck").split("/").pop()}-${meta.ref || "main"}.zip`, kind: "github-archive", label: meta.repo || "ViceDeck", note: "Packaged ZIP not found on this site — downloading the GitHub repo ZIP instead (same launcher, includes dev files)." };
      return RESOLVED_DL_TARGET;
    }
  }
  if (host0.endsWith(".github.io")) {
    const owner = host0.split(".")[0];
    const seg = location.pathname.split("/").filter(Boolean)[0];
    if (owner && seg) {
      RESOLVED_DL_TARGET = { url: `https://github.com/${owner}/${seg}/archive/refs/heads/main.zip`, filename: `${seg}-main.zip`, kind: "github-derived", label: `${owner}/${seg}`, note: "No pages-meta.json on this site — downloading the GitHub repo ZIP for the main branch." };
      return RESOLVED_DL_TARGET;
    }
  }
  const cfgUp = String(STATE?.config?.launcher_upstream || "").trim().replace(/^https?:\/\/github\.com\//i, "").replace(/\.git$/i, "");
  if (/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(cfgUp) && cfgUp.toLowerCase() !== "vicedeck-community/vicedeck") {
    RESOLVED_DL_TARGET = { url: `https://github.com/${cfgUp}/archive/refs/heads/${STATE?.config?.launcher_branch || "main"}.zip`, filename: "ViceDeck-main.zip", kind: "config-upstream", label: cfgUp, note: `Downloading the repo ZIP of the configured upstream (${cfgUp}).` };
    return RESOLVED_DL_TARGET;
  }
  RESOLVED_DL_TARGET = { url: "", filename: "ViceDeck-Standalone.zip", kind: "local-preview", label: "local preview", note: "This preview has no packaged ZIP (the GitHub Pages workflow builds downloads/ViceDeck-Standalone.zip on deploy). Use GitHub → Code → Download ZIP on the repo page, or run python tools/build_release.py locally." };
  return RESOLVED_DL_TARGET;
}

window.addEventListener("DOMContentLoaded", async () => {
  const metaMode = document.querySelector('meta[name="vicedeck-backend"]')?.content;
  PAGES_MODE = metaMode !== "live";
  bindEvents();
  if (PAGES_MODE) {
    await initPagesDB();
  }
  await Promise.all([loadRepoStatsSnapshot(), PAGES_MODE ? syncPagesCurated() : null]);
  await refreshState();
  await Promise.all([loadFeed24h(), loadTwitterSentiment(false), loadChatState(), loadApprovals(), loadUpdatesStatus(), checkLauncherUpdate(true)]);
  renderHomeLower();
  connectSSE();
  if (PAGES_MODE) showToast("GitHub Pages Interactive Preview active");
  else if (STATE?.config && STATE.config.setup_completed === false) openSetupWizard();
});

// ============================================================================
// Community repo list + forking ViceDeck itself (server: app/community_repos.py)
// - community/repos.json (ui/community/repos.json in Pages) is merged into the
//   Repositories table, tagged COMMUNITY; curated entries always win.
// - "Share to Community" builds a prefilled GitHub issue (repo-submission form)
//   plus a JSON snippet / `python tools/community.py add ...` line for PRs.
// - The Fork modal walks through fork -> follow fork -> rename -> Pages -> release.
// ============================================================================
let COMMUNITY_STATE = { entries: [], rows: [], upstream: "", loaded: false, error: "" };
let COMMUNITY_LAST_DROP = "";
let COMMUNITY_PAGES_UPSTREAM = null;
// Public home of ViceDeck (mirrors community_repos.DEFAULT_UPSTREAM); only used when nothing else names a repo.
const COMMUNITY_DEFAULT_UPSTREAM = "KenJoto2/ViceDeck";

const COMMUNITY_VENDORS = ["nvidia", "amd", "cross", "standalone"];
const COMMUNITY_CATEGORIES = ["main", "megafork", "fork", "standalone"];
const COMMUNITY_RESERVED = new Set(["about", "apps", "collections", "enterprise", "explore", "features", "issues", "login", "marketplace", "new", "notifications", "orgs", "pricing", "pulls", "search", "settings", "sponsors", "topics", "trending", "users"]);
const COMMUNITY_COMPAT = new Set(["GPL-3.0", "GPL-3.0-ONLY", "GPL-3.0-OR-LATER", "GPL-3.0+", "GPL-2.0-OR-LATER", "GPL-2.0+", "LGPL-2.1-OR-LATER", "LGPL-3.0", "LGPL-3.0-ONLY", "LGPL-3.0-OR-LATER", "MIT", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "APACHE-2.0", "ISC", "ZLIB", "MPL-2.0", "UNLICENSE", "0BSD"]);

// JS port of community_repos.normalize_repo (GitHub only; "" when invalid).
function communityNormalizeRepo(raw) {
  let txt = String(raw || "").trim().replace(/^[<"']+|[>"']+$/g, "").trim();
  if (!txt || /\s/.test(txt)) return "";
  let path = "";
  const ssh = txt.match(/^git@([^:/]+):(.+)$/);
  if (ssh) {
    if (!/^(www\.)?github\.com$/i.test(ssh[1])) return "";
    path = ssh[2];
  } else {
    if (/^(www\.)?github\.com\//i.test(txt)) txt = "https://" + txt;
    if (/^[a-z][a-z0-9+.-]*:\/\//i.test(txt)) {
      let u;
      try { u = new URL(txt); } catch (_) { return ""; }
      if (!/^(https?|ssh|git):$/i.test(u.protocol) || !/^(www\.)?github\.com$/i.test(u.hostname)) return "";
      path = u.pathname;
    } else {
      if (/[:\\]/.test(txt) || /^[./~]/.test(txt) || (txt.match(/\//g) || []).length !== 1) return "";
      path = txt;
    }
  }
  const segs = path.replace(/^\/+|\/+$/g, "").split("/").filter(Boolean);
  if (segs.length < 2) return "";
  const owner = segs[0];
  let name = segs[1].replace(/\.git$/i, "");
  if (!/^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/.test(owner) || COMMUNITY_RESERVED.has(owner.toLowerCase())) return "";
  if (!/^[A-Za-z0-9._-]{1,100}$/.test(name) || name === "." || name === "..") return "";
  return `${owner}/${name}`;
}

function communityMergeRows(entries, curated) {
  const cur = new Set((curated || []).map((c) => String(c.repo || "").toLowerCase()));
  const seen = new Set();
  const rows = [];
  (entries || []).forEach((e) => {
    if (!e || e.status !== "accepted" || !communityNormalizeRepo(e.repo)) return;
    const k = e.repo.toLowerCase();
    if (cur.has(k) || seen.has(k)) return;
    seen.add(k);
    const lic = String(e.license || "");
    let ok = !!lic && COMMUNITY_COMPAT.has(lic.toUpperCase());
    let reason = lic ? (ok ? `${lic} is compatible with GPL-3.0-or-later.` : `License '${lic}' needs manual review before merges.`) : "No license recorded; blocked from merges until a maintainer reviews it.";
    if (e.vendor === "standalone" || e.category === "standalone") { ok = false; reason = "Marked standalone; isolated from combines."; }
    rows.push({
      repo: e.repo, tag: String(e.note || "Community submission").slice(0, 64), category: e.category || "fork", vendor: e.vendor || "cross",
      license: lic, combinable: ok, firewall: ok ? "PASS" : "REVIEW", firewall_reason: reason, community: true, community_status: e.status,
      source: "Community List", submitted_by: e.submitted_by || "", note: e.note || "", added: e.added || "", url: `https://github.com/${e.repo}`,
      ...(e.family ? { family: e.family } : {}),
      ...(Number.isInteger(e.stars) ? { stars: e.stars } : {}),
      ...(e.pushed_at ? { pushed_at: e.pushed_at } : {}),
    });
  });
  return rows;
}

// The repo this Pages site was built from: pages-meta.json (pages.yml writes repo/ref), else <owner>.github.io/<repo>.
let COMMUNITY_PAGES_OWN = null;
async function communityPagesOwnRepo() {
  if (COMMUNITY_PAGES_OWN !== null) return COMMUNITY_PAGES_OWN;
  let own = { repo: "", ref: "main", from: "" };
  const host = (location.hostname || "").toLowerCase();
  // pages-meta.json is absent on local static serves; skip the 404 there.
  if (!/^(localhost|127\.0\.0\.1|\[::1\])$/.test(host)) {
    try {
      const r = await fetch("./pages-meta.json", { cache: "no-store" });
      if (r.ok) {
        const m = await r.json();
        const repo = communityNormalizeRepo(m.repo || "");
        const ref = /^[A-Za-z0-9._/-]{1,80}$/.test(String(m.ref || "")) && !String(m.ref).includes("..") ? String(m.ref) : "main";
        if (repo) own = { repo, ref, from: "pages-meta.json" };
      }
    } catch (_) {}
  }
  if (!own.repo && host.endsWith(".github.io")) {
    const seg = location.pathname.split("/").filter(Boolean)[0];
    const repo = seg ? communityNormalizeRepo(`${host.split(".")[0]}/${seg}`) : "";
    if (repo) own = { repo, ref: "main", from: "github.io address" };
  }
  COMMUNITY_PAGES_OWN = own;
  return own;
}

async function communityPagesUpstream() {
  if (COMMUNITY_PAGES_UPSTREAM !== null) return COMMUNITY_PAGES_UPSTREAM;
  const own = await communityPagesOwnRepo();
  const up = own.repo || communityNormalizeRepo(PAGES_DB?.config?.launcher_upstream || "") || COMMUNITY_DEFAULT_UPSTREAM;
  COMMUNITY_PAGES_UPSTREAM = up;
  return up;
}

function communityIssueUrl(upstream, entry) {
  const up = communityNormalizeRepo(upstream);
  const slug = communityNormalizeRepo(entry.repo);
  if (!up || !slug) return "";
  const params = { template: "repo-submission.yml", labels: "repo-submission", title: `[repo] ${slug}`, repo_url: `https://github.com/${slug}`, family: entry.family || "", vendor: entry.vendor || "", category: entry.category || "", description: entry.note || "", license: entry.license || "", submitter: entry.submitted_by || "" };
  const q = Object.entries(params).filter(([, v]) => v).map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join("&");
  return `https://github.com/${up}/issues/new?${q}`;
}

function communityCliLine(entry) {
  const qq = (v) => `"${String(v || "").replace(/["`$!\\]/g, "")}"`;
  let line = `python tools/community.py add ${entry.repo} --by ${qq(entry.submitted_by || "you")} --note ${qq(entry.note || "")}`;
  ["family", "vendor", "category", "license"].forEach((k) => { if (entry[k]) line += ` --${k} ${qq(entry[k])}`; });
  return line;
}

function communityEntryFromForm(slug, form, local) {
  const lc = local || {};
  const clean = (v, n) => String(v || "").replace(/[\u0000-\u001f\u007f]/g, " ").replace(/\s{2,}/g, " ").trim().slice(0, n);
  const vendor = String(form.vendor || lc.vendor || "").toLowerCase();
  const category = String(form.category || lc.category || "").toLowerCase();
  const lic = String(form.license || "").trim(); // never inherit an inferred local license
  const e = { repo: slug, url: `https://github.com/${slug}`, submitted_by: clean(form.submitted_by, 64) || "anonymous", note: clean(form.note || lc.notes || lc.tag, 280) || "Community submission" };
  const fam = clean(form.family || lc.family, 32).toLowerCase();
  if (fam && /^[a-z0-9][a-z0-9_-]{0,31}$/.test(fam)) e.family = fam;
  if (COMMUNITY_VENDORS.includes(vendor)) e.vendor = vendor;
  if (COMMUNITY_CATEGORIES.includes(category)) e.category = category;
  if (/^[A-Za-z0-9.+-]{1,64}$/.test(lic)) e.license = lic;
  e.added = new Date().toISOString().slice(0, 10);
  e.status = "pending";
  return e;
}

// Pages-mode mock endpoints (called from mockPagesApi before its own routes).
async function communityPagesApi(path, method, body) {
  if (path === "/api/community/repos") {
    await loadCommunityListPages();
    const up = await communityPagesUpstream();
    const skip = new Set([...((PAGES_DB?.config?.tracked_repos) || []).map((r) => String(r.repo || "").toLowerCase()), ...COMMUNITY_STATE.entries.map((e) => e.repo.toLowerCase())]);
    return { ok: true, candidates: (COMMUNITY_STATE.candidates || []).filter((c) => !skip.has(c.repo.toLowerCase())), candidates_generated_at: COMMUNITY_STATE.candidates_generated_at || "", live: COMMUNITY_STATE.live, entries: COMMUNITY_STATE.entries, rows: COMMUNITY_STATE.rows, upstream: up, error: COMMUNITY_STATE.error, accepted: COMMUNITY_STATE.entries.filter((e) => e.status === "accepted").length, pending: COMMUNITY_STATE.entries.filter((e) => e.status === "pending").length, new_issue_url: up ? `https://github.com/${up}/issues/new?template=repo-submission.yml` : "", edition_name: PAGES_DB?.config?.edition_name || "ViceDeck" };
  }
  if (path === "/api/community/share") {
    const up = await communityPagesUpstream();
    const raw = [...(body?.repos || [])];
    String(body?.text || "").split(/[\r\n,;\s]+/).forEach((t) => { if (t) raw.push(t); });
    const tracked = new Map(((PAGES_DB?.config?.tracked_repos) || []).map((r) => [String(r.repo || "").toLowerCase(), r]));
    const seen = new Set(); const items = []; const errors = [];
    raw.slice(0, 25).forEach((t) => {
      const slug = communityNormalizeRepo(t);
      if (!slug) { errors.push(`Skipped '${String(t).slice(0, 80)}': not a GitHub owner/repo.`); return; }
      if (seen.has(slug.toLowerCase())) return;
      seen.add(slug.toLowerCase());
      const e = communityEntryFromForm(slug, body || {}, tracked.get(slug.toLowerCase()));
      items.push({ repo: slug, issue_url: communityIssueUrl(up, e), snippet: JSON.stringify(e, null, 2), cli: communityCliLine(e), upstream: up, already_listed: COMMUNITY_STATE.entries.some((x) => String(x.repo).toLowerCase() === slug.toLowerCase()) });
    });
    if (!items.length) return { ok: false, error: errors.join("; ") || "Select or drop at least one GitHub repo to share." };
    return { ok: true, upstream: up, items, errors, needs_upstream: !up, help: up ? "" : "This preview is not served from a GitHub Pages site and no upstream is set, so there is no repo to open an issue on. Copy the JSON snippet or CLI line into a PR instead." };
  }
  if (path === "/api/community/refresh" || path === "/api/community/live") {
    COMMUNITY_STATE.loaded = false;
    const st = await communityPagesApi("/api/community/repos", "GET", {});
    return { ok: true, state: st };
  }
  if (path === "/api/community/fork-upstream") {
    const slug = communityNormalizeRepo(body?.upstream || "");
    if (!slug) return { ok: false, error: `'${String(body?.upstream || "").slice(0, 120)}' is not a GitHub repository. Paste https://github.com/<you>/<repo> or <you>/<repo>.` };
    PAGES_DB.config.launcher_upstream = slug;
    if (body?.branch) PAGES_DB.config.launcher_branch = String(body.branch);
    if (String(body?.edition_name || "").trim()) PAGES_DB.config.edition_name = String(body.edition_name).trim().slice(0, 64);
    savePagesDB();
    const ed = PAGES_DB.config.edition_name || "ViceDeck"; const br = PAGES_DB.config.launcher_branch || "main";
    return { ok: true, upstream: slug, branch: br, edition_name: ed, fork_url: `https://github.com/${slug}/fork`, message: `Edition: ${ed} · following ${slug} (${br}). Restart to Update would pull from your fork in the desktop app.`, state: buildPagesSnapshot() };
  }
  return null;
}

// Validate entries fetched from anywhere (bundled or raw.githubusercontent.com) before rendering them.
function communitySanitizeEntries(doc) {
  const list = Array.isArray(doc) ? doc : (Array.isArray(doc?.repos) ? doc.repos : null);
  if (!list) return null;
  const out = []; const seen = new Set();
  const str = (v, n) => (typeof v === "string" ? v.replace(/[\u0000-\u001f\u007f]/g, " ").trim().slice(0, n) : "");
  list.forEach((e) => {
    if (!e || typeof e !== "object") return;
    const slug = communityNormalizeRepo(e.repo);
    if (!slug || slug !== e.repo || seen.has(slug.toLowerCase())) return;
    if (!["pending", "accepted"].includes(e.status)) return;
    seen.add(slug.toLowerCase());
    const row = { repo: slug, url: `https://github.com/${slug}`, submitted_by: str(e.submitted_by, 64), note: str(e.note, 280), added: /^\d{4}-\d{2}-\d{2}$/.test(e.added || "") ? e.added : "", status: e.status };
    if (/^[a-z0-9][a-z0-9_-]{0,31}$/.test(e.family || "")) row.family = e.family;
    if (COMMUNITY_VENDORS.includes(e.vendor)) row.vendor = e.vendor;
    if (COMMUNITY_CATEGORIES.includes(e.category)) row.category = e.category;
    if (/^[A-Za-z0-9.+-]{1,64}$/.test(e.license || "")) row.license = e.license;
    if (Number.isInteger(e.stars) && e.stars >= 0) row.stars = e.stars;
    if (/^\d{4}-\d{2}-\d{2}$/.test(e.pushed_at || "")) row.pushed_at = e.pushed_at;
    out.push(row);
  });
  return out;
}

function communitySanitizeCandidates(doc) {
  const list = Array.isArray(doc?.candidates) ? doc.candidates : null;
  if (!list) return null;
  const out = []; const seen = new Set();
  list.forEach((c) => {
    const slug = communityNormalizeRepo(c?.repo);
    if (!slug || seen.has(slug.toLowerCase())) return;
    seen.add(slug.toLowerCase());
    const int = (v) => (Number.isInteger(v) ? v : 0);
    out.push({ repo: slug, url: `https://github.com/${slug}`, description: String(c.description || "").replace(/[\u0000-\u001f\u007f]/g, " ").slice(0, 200), stars: Math.max(0, int(c.stars)), growth_7d: int(c.growth_7d), pushed_at: /^\d{4}-\d{2}-\d{2}$/.test(c.pushed_at || "") ? c.pushed_at : "", license: /^[A-Za-z0-9.+-]{1,64}$/.test(c.license || "") ? c.license : "", matched: Array.isArray(c.matched) ? c.matched.filter((m) => typeof m === "string").map((m) => m.slice(0, 60)).slice(0, 6) : [], first_seen: /^\d{4}-\d{2}-\d{2}$/.test(c.first_seen || "") ? c.first_seen : "" });
  });
  return out;
}

async function communityFetchJson(url) {
  try {
    const r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) return { ok: false, error: `HTTP ${r.status}` };
    const txt = await r.text();
    if (txt.length > 1024 * 1024) return { ok: false, error: "too large" };
    return { ok: true, doc: JSON.parse(txt) };
  } catch (err) { return { ok: false, error: String(err?.message || err) }; }
}

async function loadCommunityListPages() {
  if (COMMUNITY_STATE.loaded) return;
  const own = await communityPagesOwnRepo();
  let entries = null; let cands = null; let source = "bundled"; let candGen = "";
  const live = { enabled: true, source: "bundled", upstream: own.repo, branch: own.ref, urls: {}, fetched_at: "", error: "" };
  if (own.repo) {
    const base = `https://raw.githubusercontent.com/${own.repo}/${own.ref.split("/").map(encodeURIComponent).join("/")}/community`;
    live.urls = { repos: `${base}/repos.json`, candidates: `${base}/candidates.json` };
    const [rr, cr] = await Promise.all([communityFetchJson(live.urls.repos), communityFetchJson(live.urls.candidates)]);
    entries = rr.ok ? communitySanitizeEntries(rr.doc) : null;
    if (entries) { source = "live"; live.fetched_at = new Date().toISOString().slice(0, 16).replace("T", " "); } else live.error = rr.error || "remote list invalid";
    if (cr.ok) { cands = communitySanitizeCandidates(cr.doc); candGen = String(cr.doc?.generated_at || ""); }
  }
  if (!entries) {
    const br = await communityFetchJson("./community/repos.json");
    entries = br.ok ? (communitySanitizeEntries(br.doc) || []) : [];
    if (!br.ok) COMMUNITY_STATE.error = `community/repos.json: ${br.error}`;
  }
  if (!cands) {
    const bc = await communityFetchJson("./community/candidates.json");
    cands = bc.ok ? (communitySanitizeCandidates(bc.doc) || []) : [];
    candGen = bc.ok ? String(bc.doc?.generated_at || "") : "";
  }
  live.source = source;
  COMMUNITY_STATE.entries = entries;
  COMMUNITY_STATE.rows = communityMergeRows(entries, PAGES_DB?.config?.tracked_repos || []);
  COMMUNITY_STATE.candidates = cands;
  COMMUNITY_STATE.candidates_generated_at = candGen;
  COMMUNITY_STATE.live = live;
  COMMUNITY_STATE.loaded = true;
}

async function loadCommunityList() {
  const r = await api("/api/community/repos");
  if (r && r.ok) {
    COMMUNITY_STATE = { ...COMMUNITY_STATE, entries: r.entries || [], rows: r.rows || [], upstream: r.upstream || "", error: r.error || "", loaded: true, pending: r.pending || 0, accepted: r.accepted || 0, candidates: r.candidates || [], candidates_generated_at: r.candidates_generated_at || "", live: r.live || null };
    // A background live-list fetch may still be running server-side: look again shortly.
    if (r.live?.fetching && !PAGES_MODE) setTimeout(() => { loadCommunityList().catch(() => {}); }, 4000);
  }
  renderCommunityBits();
  if (STATE) renderRepositories();
  return r;
}

// Rows for the Repositories table: community rows not already in the base list.
function communityTableRows(baseList) {
  const rows = (!PAGES_MODE && Array.isArray(STATE?.community_repos)) ? STATE.community_repos : (PAGES_MODE ? communityMergeRows(COMMUNITY_STATE.entries, STATE?.config?.tracked_repos || []) : COMMUNITY_STATE.rows);
  const have = new Set((baseList || []).map((r) => String(r.repo || "").toLowerCase()));
  return [...(baseList || []), ...(rows || []).filter((r) => !have.has(String(r.repo || "").toLowerCase()))];
}

// Review-only discovery candidates (community/candidates.json) not already curated / listed / in the table.
function communityCandidateRows(baseList) {
  const have = new Set((baseList || []).map((r) => String(r.repo || "").toLowerCase()));
  return (COMMUNITY_STATE.candidates || []).filter((c) => !have.has(c.repo.toLowerCase())).map((c) => ({
    repo: c.repo, tag: c.description || (c.matched || []).join(", ") || "Discovery candidate", category: "fork", vendor: "cross",
    license: c.license || "", combinable: false, stars: c.stars, growth_7d: c.growth_7d, pushed_at: c.pushed_at, matched: c.matched || [],
    first_seen: c.first_seen || "", candidate: true,
  }));
}

function communityBadgeHtml(r) {
  if (r.candidate) {
    const t = `Found by daily discovery${r.matched?.length ? ` (${r.matched.join(", ")})` : ""}${r.first_seen ? ` · first seen ${r.first_seen}` : ""}${r.pushed_at ? ` · last push ${r.pushed_at}` : ""}. Review-only: not on the community list.`;
    return ` <span class="community-badge candidate" title="${esc(t)}">CANDIDATE</span>${r.growth_7d ? ` <span class="news-tag" title="Stars gained in the last 7 days">${r.growth_7d > 0 ? "+" : ""}${Number(r.growth_7d)}★ 7d</span>` : ""}`;
  }
  const title = `Community submission${r.submitted_by ? ` by ${r.submitted_by}` : ""}${r.added ? ` · ${r.added}` : ""}${r.firewall === "REVIEW" ? ` · ${r.firewall_reason || "license under review"}` : ""}`;
  return ` <span class="community-badge" title="${esc(title)}">COMMUNITY</span>${r.firewall === "REVIEW" ? ` <span class="community-badge review" title="${esc(r.firewall_reason || "")}">LICENSE REVIEW</span>` : ""}`;
}

function communityRowActionsHtml(r) {
  if (r.candidate) return `<div class="pane-actions"><button class="raised-btn raised-xs" data-community-watch="${esc(r.repo)}" title="Add to your own watchlist">+ Watch</button><button class="raised-btn raised-xs" data-community-suggest="${esc(r.repo)}" title="Suggest it for the community list (prefilled issue)">Suggest</button><button class="raised-btn raised-xs" data-community-open="${esc(r.repo)}" title="Open on GitHub">↗</button></div>`;
  return `<div class="pane-actions"><button class="raised-btn raised-xs" data-community-watch="${esc(r.repo)}" title="Add to your own watchlist">+ Watch</button><button class="raised-btn raised-xs" data-community-open="${esc(r.repo)}" title="Open on GitHub">↗</button></div>`;
}

function communityFollowLine() {
  const cfg = STATE?.config || {};
  const ed = String(cfg.edition_name || "ViceDeck").trim() || "ViceDeck";
  const up = communityNormalizeRepo(cfg.launcher_upstream || "") || communityNormalizeRepo(LAUNCHER_UPD_INFO?.upstream || "") || (PAGES_MODE ? (COMMUNITY_PAGES_UPSTREAM || "") : COMMUNITY_STATE.upstream);
  return { ed, up, text: up ? `Edition: ${ed} · following ${up} (${cfg.launcher_branch || "main"})` : `Edition: ${ed} · not following any GitHub repo yet (Restart to Update needs an upstream)` };
}

function renderCommunityBits() {
  const fl = communityFollowLine();
  ["settingEditionFollowLine", "forkFollowLine"].forEach((id) => { if ($(id)) { $(id).textContent = fl.text; $(id).classList.toggle("warn", !fl.up); } });
  const cnt = $("communityCountTag");
  if (cnt) {
    const acc = COMMUNITY_STATE.entries.filter((e) => e.status === "accepted").length;
    const pen = COMMUNITY_STATE.entries.filter((e) => e.status === "pending").length;
    cnt.textContent = `${acc} accepted · ${pen} pending`;
  }
  const lv = COMMUNITY_STATE.live;
  const ls = $("communityLiveStatus");
  if (ls) {
    if (!lv) ls.textContent = "";
    else if (lv.source === "live") ls.textContent = `Live list: ${lv.upstream}@${lv.branch}${lv.fetched_at ? ` · fetched ${lv.fetched_at}` : ""}`;
    else ls.textContent = `Bundled copy${lv.enabled === false ? " (live list off)" : lv.fetching ? " · fetching live list…" : lv.error ? ` · live fetch failed: ${String(lv.error).slice(0, 80)}` : lv.upstream ? "" : (PAGES_MODE ? " (this site's repo is unknown, so no live fetch)" : " (no repo to follow)")}`;
    ls.title = lv?.urls?.repos ? `Live source: ${lv.urls.repos} (refreshed about every ${lv.ttl_hours || 6} h)` : "";
  }
  if ($("communityLiveChk")) { $("communityLiveChk").checked = lv ? lv.enabled !== false : true; $("communityLiveChk").disabled = PAGES_MODE; }
  const cc = $("communityCandCount");
  if (cc) cc.textContent = String(communityCandidateRows(STATE?.config?.tracked_repos || []).length);
  communityRenderForkLinks();
}

function communitySelectedOrDropped() {
  const sel = Array.from(SELECTED_REPOS || []);
  if (sel.length) return { repos: sel, text: "", from: "selected rows" };
  const typed = String($("pasteRepoInput")?.value || "").trim();
  if (typed) return { repos: [], text: typed, from: "the paste box" };
  if (COMMUNITY_LAST_DROP) return { repos: [], text: COMMUNITY_LAST_DROP, from: "your last drop" };
  return { repos: [], text: "", from: "" };
}

function openCommunityShareModal(preset) {
  const src = preset ? { repos: [preset], text: "", from: preset } : communitySelectedOrDropped();
  const modal = $("communityShareModal");
  if (!modal) return;
  modal.dataset.repos = JSON.stringify(src.repos);
  modal.dataset.text = src.text;
  const count = src.repos.length || (src.text ? src.text.split(/[\r\n,;\s]+/).filter((t) => communityNormalizeRepo(t)).length : 0);
  if ($("csSourceLine")) $("csSourceLine").textContent = count ? `Sharing ${count} repo(s) from ${src.from}.` : "Nothing selected: tick rows in the table, paste URLs in the box, or drop links first.";
  if ($("csByInput") && !$("csByInput").value) $("csByInput").value = (CHAT && CHAT.handle) || "";
  if ($("csResults")) $("csResults").innerHTML = "";
  modal.classList.remove("hidden");
}

async function runCommunityShare() {
  const modal = $("communityShareModal");
  let repos = [];
  try { repos = JSON.parse(modal?.dataset.repos || "[]"); } catch (_) {}
  const body = {
    repos, text: modal?.dataset.text || "",
    submitted_by: $("csByInput")?.value || "", note: $("csNoteInput")?.value || "",
    family: $("csFamilyInput")?.value || "", vendor: $("csVendorSel")?.value || "", category: $("csCategorySel")?.value || "", license: $("csLicenseInput")?.value || "",
  };
  const r = await api("/api/community/share", "POST", body);
  const box = $("csResults");
  if (!box) return;
  if (!r.ok) { box.innerHTML = `<div class="cs-help warn">${esc(r.error || "Share failed.")}</div>`; return; }
  const help = r.needs_upstream ? `<div class="cs-help warn">${esc(r.help || "")} <button class="raised-btn raised-xs" id="csSetUpstreamBtn">⑂ Set upstream / fork…</button></div>` : `<div class="cs-help">Issues open on <code>${esc(r.upstream)}</code> with the <strong>Suggest a repo</strong> form prefilled. A bot turns labeled submissions into a pending PR.</div>`;
  const errs = (r.errors || []).length ? `<div class="cs-help warn">${(r.errors || []).map(esc).join("<br>")}</div>` : "";
  box.innerHTML = help + errs + (r.items || []).map((it, i) => `
    <div class="cs-item">
      <div class="cs-item-head"><strong>${esc(it.repo)}</strong>${it.already_listed ? ` <span class="community-badge" title="Already on community/repos.json">ALREADY LISTED</span>` : ""}
        <span class="pane-actions">${it.issue_url ? `<button class="raised-btn raised-play-sm" data-cs-issue="${i}">Open prefilled issue ↗</button>` : ""}<button class="raised-btn raised-xs" data-cs-copy="snippet" data-cs-idx="${i}">Copy JSON</button><button class="raised-btn raised-xs" data-cs-copy="cli" data-cs-idx="${i}">Copy CLI</button></span></div>
      <code class="cs-cli">${esc(it.cli)}</code>
    </div>`).join("");
  box._items = r.items || [];
  showToast(r.needs_upstream ? "Share snippets ready (set an upstream to open issues)." : `Ready to share ${(r.items || []).length} repo(s).`);
}

function communityForkSlug() {
  const v = communityNormalizeRepo($("forkUrlInput")?.value || "");
  return v || communityNormalizeRepo(STATE?.config?.launcher_upstream || "");
}

function communityRenderForkLinks() {
  const fl = communityFollowLine();
  const up = fl.up;
  const mine = communityForkSlug();
  const setLink = (id, url) => { const a = $(id); if (!a) return; a.dataset.url = url || ""; a.disabled = !url; a.title = url || "Set an upstream / fork first"; };
  setLink("forkStepOpenFork", up ? `https://github.com/${up}/fork` : "");
  setLink("forkStepPages", mine ? `https://github.com/${mine}/settings/pages` : "");
  setLink("forkStepActions", mine ? `https://github.com/${mine}/actions` : "");
  setLink("forkStepReleases", mine ? `https://github.com/${mine}/releases` : "");
  if ((($("easyForkTargetSel")?.value) || "launcher") === "launcher") LAST_FORK_BROWSER_URL = up ? `https://github.com/${up}/fork` : "https://github.com/new?name=vicedeck";
  const ver = STATE?.config?.launcher_version || "";
  if ($("forkStepTagCmd")) $("forkStepTagCmd").textContent = `git tag v${ver || "X.Y.Z"} && git push origin v${ver || "X.Y.Z"}`;
}

function communityForkModalRefresh() {
  if ($("forkUrlInput") && !$("forkUrlInput").value) {
    const cur = communityNormalizeRepo(STATE?.config?.launcher_upstream || "");
    if (cur) $("forkUrlInput").value = `https://github.com/${cur}`;
  }
  renderCommunityBits();
}

async function communityFollowFork() {
  const raw = ($("forkUrlInput")?.value || "").trim();
  const r = await api("/api/community/fork-upstream", "POST", { upstream: raw, edition_name: ($("easyForkEditionInput")?.value || "").trim(), branch: ($("forkBranchFollowInput")?.value || "").trim() });
  if ($("forkFollowStatus")) { $("forkFollowStatus").textContent = r.ok ? r.message : (r.error || "Could not set upstream."); $("forkFollowStatus").classList.toggle("warn", !r.ok); }
  if (r.ok) {
    if (r.state) STATE = r.state;
    if ($("forkUrlInput")) $("forkUrlInput").value = `https://github.com/${r.upstream}`;
    renderAll();
    renderCommunityBits();
    showToast(`Restart to Update now follows ${r.upstream}`);
  } else showToast(r.error || "Not a GitHub repo URL.");
}

function bindCommunityEvents() {
  $("communityShareBtn")?.addEventListener("click", () => openCommunityShareModal());
  $("communityShareSelectedBtn")?.addEventListener("click", () => openCommunityShareModal());
  $("closeCommunityShareBtn")?.addEventListener("click", () => $("communityShareModal")?.classList.add("hidden"));
  $("csGenerateBtn")?.addEventListener("click", runCommunityShare);
  $("communitySuggestBtn")?.addEventListener("click", async () => {
    const up = PAGES_MODE ? await communityPagesUpstream() : (COMMUNITY_STATE.upstream || communityNormalizeRepo(STATE?.config?.launcher_upstream || ""));
    if (up) api("/api/open-external", "POST", { url: `https://github.com/${up}/issues/new?template=repo-submission.yml` });
    else openCommunityShareModal();
  });
  $("communityReloadBtn")?.addEventListener("click", async () => {
    const btn = $("communityReloadBtn"); if (btn) btn.disabled = true;
    try {
      const r = await api("/api/community/refresh", "POST", { force: true });
      COMMUNITY_STATE.loaded = false;
      await loadCommunityList();
      showToast(r.ok === false ? `Live list: ${r.error || "fetch failed"}; showing ${COMMUNITY_STATE.live?.source || "bundled"} copy.` : `Community list refreshed (${COMMUNITY_STATE.live?.source || "bundled"}).`);
    } finally { if (btn) btn.disabled = false; }
  });
  $("communityLiveChk")?.addEventListener("change", async (e) => {
    await api("/api/community/live", "POST", { enabled: !!e.target.checked });
    if (e.target.checked) await api("/api/community/refresh", "POST", { force: true });
    COMMUNITY_STATE.loaded = false;
    await loadCommunityList();
  });
  $("forkFollowBtn")?.addEventListener("click", communityFollowFork);
  $("forkUrlInput")?.addEventListener("input", communityRenderForkLinks);
  $("settingsForkSetupBtn")?.addEventListener("click", () => openEasyForkModal("launcher"));
  document.addEventListener("click", async (e) => {
    const t = e.target.closest("[data-community-watch],[data-community-suggest],[data-community-open],[data-cs-issue],[data-cs-copy],#csSetUpstreamBtn,[data-fork-link]");
    if (!t) return;
    if (t.dataset.communityWatch) return submitWatchedRepos(t.dataset.communityWatch, false);
    if (t.dataset.communitySuggest) {
      openCommunityShareModal(t.dataset.communitySuggest);
      const c = (COMMUNITY_STATE.candidates || []).find((x) => x.repo === t.dataset.communitySuggest);
      if (c) { if ($("csNoteInput") && !$("csNoteInput").value) $("csNoteInput").value = c.description || ""; if ($("csLicenseInput") && !$("csLicenseInput").value) $("csLicenseInput").value = c.license || ""; }
      return;
    }
    if (t.dataset.communityOpen) return api("/api/open-external", "POST", { url: `https://github.com/${communityNormalizeRepo(t.dataset.communityOpen)}` });
    if (t.id === "csSetUpstreamBtn") { $("communityShareModal")?.classList.add("hidden"); return openEasyForkModal("launcher"); }
    if (t.dataset.forkLink !== undefined) { if (t.dataset.url) api("/api/open-external", "POST", { url: t.dataset.url }); return; }
    const items = $("csResults")?._items || [];
    if (t.dataset.csIssue !== undefined) {
      const it = items[Number(t.dataset.csIssue)];
      if (it?.issue_url) api("/api/open-external", "POST", { url: it.issue_url });
      return;
    }
    if (t.dataset.csCopy) {
      const it = items[Number(t.dataset.csIdx)];
      const txt = it ? (t.dataset.csCopy === "cli" ? it.cli : it.snippet) : "";
      try { await navigator.clipboard.writeText(txt); showToast(t.dataset.csCopy === "cli" ? "CLI line copied" : "JSON snippet copied"); } catch (_) { showToast("Copy failed; select the text manually."); }
    }
  });
}

window.addEventListener("DOMContentLoaded", () => {
  bindCommunityEvents();
  // Runs after the main boot handler's first awaits; harmless if STATE is not ready yet.
  setTimeout(() => { loadCommunityList().catch(() => {}); }, 0);
});
