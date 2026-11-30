/* ViceDeck Port Tracker: how close each runtime is to 1:1 with the console, with every number tagged by who measured it.
 * Server: app/port_tracker.py + /api/port-tracker in app/server.py. Design: /mnt/project-files/port-tracker-design. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let DATA = null;
  let FILTER = "all";
  let pollTimer = null;
  let OPEN_STAGE = null;

  const TIER = {
    you: { cls: "pt-t-you", label: "Measured on your PC" },
    community: { cls: "pt-t-comm", label: "Verified by PortWatch" },
    claim: { cls: "pt-t-claim", label: "Claim (not verified)" },
    none: { cls: "pt-t-none", label: "Not proven yet" },
  };
  const VERDICT = { plays: "plays", in_game: "ingame", starts: "starts", broken: "crash", untested: "untested" };
  const chip = (tier, text) => `<span class="pt-chip ${TIER[tier].cls}"><i></i>${h(text || TIER[tier].label)}</span>`;
  const fmt = (v, d = 1) => (v === null || v === undefined || v === "" ? "–" : Number(v).toFixed(d).replace(/\.0$/, ""));
  const gb = (mb) => (mb ? (mb / 1024).toFixed(1) : null);

  const ICONS = {
    pc: '<rect x="3" y="5" width="20" height="13" rx="2"/><path d="M9 22h8M13 18v4"/>',
    speed: '<path d="M4 18a9 9 0 1 1 18 0"/><path d="M13 18l5-6"/><circle cx="13" cy="18" r="1.4"/>',
    ice: '<path d="M13 3v20M4.5 8l17 10M21.5 8l-17 10"/><path d="M10.5 5l2.5 2 2.5-2M10.5 21l2.5-2 2.5 2"/>',
    scale: '<path d="M13 4v17M6 21h14M5 8h16"/><path d="M5 8l-3 6h6zM21 8l-3 6h6z"/>',
    flag: '<path d="M5 22V4"/><path d="M5 4h13l-3 4 3 4H5"/>',
    trophy: '<path d="M8 4h10v5a5 5 0 0 1-10 0z"/><path d="M8 6H4a4 4 0 0 0 4 4M18 6h4a4 4 0 0 1-4 4M13 14v4M9 22h8M10 18h6"/>',
    medal: '<circle cx="13" cy="15" r="6"/><path d="M9 3l2.5 6M17 3l-2.5 6"/><path d="M13 12.5v5"/>',
    chip: '<rect x="6" y="6" width="14" height="14" rx="2"/><rect x="10" y="10" width="6" height="6"/><path d="M10 2v4M16 2v4M10 20v4M16 20v4M2 10h4M2 16h4M20 10h4M20 16h4"/>',
    stairs: '<path d="M3 21h5v-5h5v-5h5V6h5"/>',
    eye: '<path d="M2 13s4-7 11-7 11 7 11 7-4 7-11 7S2 13 2 13z"/><circle cx="13" cy="13" r="3"/><path d="M4 22L22 4"/>',
    brain: '<path d="M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 3 3h1V4z"/><path d="M17 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-3 3h-1V4z"/>',
    plug: '<path d="M9 3v5M17 3v5M6 8h14v3a7 7 0 0 1-14 0zM13 18v5"/>',
    paint: '<path d="M13 3a10 10 0 1 0 0 20c1.5 0 2-1 2-2s-1-1.5-1-2.5 1-1.5 2-1.5h2a5 5 0 0 0 5-5c0-5-4.5-9-10-9z"/><circle cx="8" cy="11" r="1.3"/><circle cx="12" cy="7" r="1.3"/><circle cx="17" cy="9" r="1.3"/>',
    spark: '<path d="M13 3l2.2 6.8L22 12l-6.8 2.2L13 21l-2.2-6.8L4 12l6.8-2.2z"/>',
    disk: '<rect x="4" y="4" width="18" height="18" rx="2"/><path d="M8 4v6h10V4M8 22v-7h10v7"/>',
  };
  const G = { pink: "linear-gradient(135deg,#e85d99,#7b5cf6)", green: "linear-gradient(135deg,#2fcf63,#16a37a)", blue: "linear-gradient(135deg,#4aa8ff,#5b5cf6)",
    amber: "linear-gradient(135deg,#ffb36b,#e8673d)", red: "linear-gradient(135deg,#ff7a7a,#b8325a)" };
  const icon = (k, g) => `<div class="pt-ico" style="background:${G[g]}"><svg viewBox="0 0 26 26" width="24" height="24" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[k] || I2[k] || ""}</svg></div>`;


  /* ------------------------------------------------------------------ offline (web preview / server unreachable)
   * Same rules as app/port_tracker.py, community side only: claims never fill a stage, removed repos never count. */
  const STAGES = [["boots", "Boots", "The runtime starts the game without crashing at once."], ["menu", "Menus", "The game reaches its menus."],
    ["world", "In world", "The open world is on screen."], ["fps20", "20+ fps", "20 fps or more on average in a fair run, counting only frames the game draws (no frame generation)."],
    ["fps30", "30 fps, 10 min", "30 fps for 10+ minutes, no frame generation."],
    ["parity", "1:1", "Console frame rate held without frame generation, also on a first run with an empty shader cache; picture matches, story finishable, no crashes."]];
  /* Same rules as app/port_tracker.py: frame-generated fps never fills an fps stage; evidence older than 30 days is flagged stale. */
  const STALE_DAYS = 30;
  const frameGen = (e) => { const t = [e.summary, ...(e.highlights || []), ...(e.blockers || [])].join(" . "); return /frame[ -]?gen/i.test(t) && !/(without|no|off|disabled)\s+(any\s+)?frame[ -]?gen|frame[ -]?gen(eration)?\s+(off|disabled)/i.test(t); };
  const ageDays = (d) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d || ""); return m ? Math.max(0, Math.floor((Date.now() - Date.UTC(+m[1], m[2] - 1, +m[3])) / 864e5)) : null; };
  const dated = (date) => { const age = ageDays(date); return { date: (date || "").slice(0, 10), age_days: age, stale: age !== null && age > STALE_DAYS }; };
  const dayLabel = (d) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d || ""); return m ? `${+m[3]} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m[2] - 1]}` : ""; };
  const when = (s) => (s && s.date ? ` · ${dayLabel(s.date)}${s.stale ? ` <span class="pt-stale">${s.age_days} days old</span>` : ""}` : "");
  const n = (x) => (typeof x === "number" ? x : Number(x) || 0);
  function feedPass(id, e) {
    const fps = frameGen(e) ? 0 : n(e.fps), stab = e.stability;
    return { boots: n(e.boots) >= 1, menu: n(e.menu) >= 1, world: n(e.world) >= 1, fps20: fps >= 20 && n(e.playable) >= 1,
      fps30: fps >= 30 && stab !== null && stab >= 0.9, parity: !!e.cold_cache && fps >= 30 && Math.min(n(e.story), n(e.render), n(stab)) >= 0.95 }[id];
  }
  function offlineData(snap, why) {
    const eff = (snap.efforts || []).filter((e) => !e.removed);
    const stages = STAGES.map(([id, label, need], i) => {
      for (const tier of ["community", "claim"]) {
        const hits = eff.filter((e) => (e.verified ? "community" : "claim") === tier && feedPass(id, e));
        if (hits.length) { const top = hits.sort((a, b) => n(b.fps) - n(a.fps))[0]; return { id, n: i + 1, label, need, tier, proof: `${top.name || top.repo}${top.fps ? ` · ${top.fps} fps` : ""}`, ...dated(top.assessed_at) }; }
      }
      return { id, n: i + 1, label, need, tier: "none", proof: "" };
    });
    let current = 0;
    for (const s of stages) { if (s.tier === "community") current = s.n; else break; }
    const stageOf = (e) => { let k = 0; for (const [id] of STAGES) { if (e.verified && feedPass(id, e)) k += 1; else break; } return k; };
    const board = eff.filter((e) => e.fps || e.boots).map((e) => ({ kind: "community", runtime_id: "", name: e.name || e.repo, family: "", vendor: (e.gpu || []).join("/"),
      upstream: e.repo || "", verdict: "untested", verdict_label: "Not tested here", verdict_why: "Your own results appear when ViceDeck runs on your PC.",
      you: null, community: e, stage: stageOf(e), reads_settings: null }))
      .sort((a, b) => b.stage - a.stage || (b.community.verified - a.community.verified) || n(b.community.fps) - n(a.community.fps));
    const commStage = Math.max(0, ...eff.map(stageOf));
    return { ok: true, offline: true, offline_why: why, ladder: { stages, current, total: 6, current_label: current ? stages[current - 1].label : "Not started", you_stage: 0, community_stage: commStage },
      pc: { offline: true, notes: [] }, board, community: { updated: snap.updated, fetched_at: snap.saved_at, source: "snapshot", count: (snap.efforts || []).length, efforts: snap.efforts || [] } };
  }
  async function loadSnapshot() {
    try { const r = await fetch("data/portwatch_snapshot.json", { cache: "no-cache" }); return r.ok ? await r.json() : null; } catch { return null; }
  }

  /* ------------------------------------------------------------------ overview */

  function render() {
    const root = $("ptRoot");
    if (!root) return;
    if (!DATA || !DATA.ok) {
      root.innerHTML = `<div class="pt-card pt-empty">${h(DATA?.error || "Loading the tracker…")}</div>`;
      return;
    }
    root.innerHTML = `${statusStrip()}${stageCard()}${bubbles()}${boardCard()}`;
  }

  /* Where this page's numbers come from, said once at the top (it used to sit under the leaderboard). */
  function statusStrip() {
    const C = DATA.community || {};
    const d = new Date(C.updated || "");
    const when = isNaN(d) ? h((C.updated || "").slice(0, 16)) : `${d.getUTCDate()} ${d.toLocaleString("en", { month: "short", timeZone: "UTC" })} ${d.getUTCFullYear()}, ${d.toISOString().slice(11, 16)} UTC`;
    const gone = (C.efforts || []).filter((e) => e.removed).length;
    const feed = C.count ? `${C.source === "snapshot" ? "PortWatch snapshot" : "PortWatch live"} · ${efforts().length} builds${gone ? ` (${gone} removed, not counted)` : ""} · as of ${when}`
      : "PortWatch feed not loaded yet";
    const pc = DATA.offline ? h(DATA.offline_why || "Your own runs can't be read here.") : `Your PC: ${h(DATA.pc?.gpu || "GPU not detected")}, numbers read live by ViceDeck.`;
    return `<div class="pt-status"><div class="pt-stl"><span class="pt-sdot${DATA.offline ? "" : " on"}"></span><div><b>${feed}</b>${C.refreshing ? " · refreshing…" : ""}${C.error ? " · live refresh failed, so the newest copy we have is shown" : ""}<div>${pc}</div></div></div>
      <div class="pt-legend">${chip("you")}${chip("community")}${chip("claim")}<button type="button" class="raised-btn raised-sm" id="ptRefreshBtn">Refresh</button></div></div>`;
  }

  /* facts every view shares, read only from DATA (never invented) */
  const efforts = () => (DATA.community?.efforts || []).filter((e) => !e.removed);
  const verifiedFx = () => efforts().filter((e) => e.verified);
  const bestVerified = () => verifiedFx().filter((e) => n(e.fps) > 0 && !frameGen(e)).sort((a, b) => n(b.fps) - n(a.fps))[0] || null;
  const pct = (v) => (v === null || v === undefined ? null : Math.round(n(v) * 100));
  const vendorOf = (gpu) => (/nvidia|geforce|rtx|gtx/i.test(gpu || "") ? "NVIDIA" : /amd|radeon|rx\s?\d/i.test(gpu || "") ? "AMD" : /intel|arc/i.test(gpu || "") ? "Intel" : "");
  function myBest() {
    let fair = null, rough = null;
    for (const r of DATA.board || []) {
      const y = r.you || {};
      if (y.avg_fps && (!fair || y.avg_fps > fair.fps)) fair = { fps: y.avg_fps, name: r.name };
      if (y.rough_fps && (!rough || y.rough_fps > rough.fps)) rough = { fps: y.rough_fps, name: r.name };
    }
    return { fair, rough };
  }
  const textOf = (e) => [e.summary, ...(e.highlights || [])].join(" . ");
  /* Some PortWatch-verified builds only carry the OWNER's own story/picture/stability scores ("Owner ratings: 80% story..."). Those are claims. */
  const OWN = { story: /story/i, render: /render|picture/i, stability: /stabil/i };
  const ownerRated = (e, f) => !!e && [e.summary, ...(e.highlights || [])].join(". ").split(/[;.]\s+/).some((c) => /owner rat/i.test(c) && OWN[f].test(c));
  const bestRated = (fields) => verifiedFx().filter((e) => fields.every((f) => e[f] !== null && e[f] !== undefined && !ownerRated(e, f)))
    .sort((a, b) => Math.min(...fields.map((f) => n(b[f]))) - Math.min(...fields.map((f) => n(a[f]))) || n(b.fps) - n(a.fps))[0] || null;
  function memBlockers() {
    const all = efforts().flatMap((e) => e.blockers || []);
    return { hit: all.filter((b) => /\bmemory\b|\bvram\b|\bram\b/i.test(b)).length, total: all.length };
  }
  function memNeeds() {
    const vram = [], ram = [];
    for (const e of verifiedFx()) {
      if (n(e.fps) < 20) continue;
      const t = [textOf(e), ...(e.blockers || [])].join(" . ");
      for (const m of t.matchAll(/(\d{1,3})\s*GB\s*(VRAM|system RAM|RAM)\b/gi)) (/vram/i.test(m[2]) ? vram : ram).push({ gb: +m[1], who: e.name });
      for (const m of t.matchAll(/\b(?:RTX|RX|Arc)\s?[A-Z]?\d{3,4}[A-Z ]{0,4}?\s(\d{1,2})\s*GB\b/g)) vram.push({ gb: +m[1], who: e.name });
    }
    const span = (a) => (a.length ? { lo: Math.min(...a.map((x) => x.gb)), hi: Math.max(...a.map((x) => x.gb)), from: [...new Set(a.map((x) => x.who))] } : null);
    return { vram: span(vram), ram: span(ram) };
  }
  const TRICKS = [
    { id: "shaders", label: "Shader pre-build", why: "No stutter the first time a new effect appears.", re: /shader (?:cache|pre-?build|pre-?compil)|pipeline cache|pre-?compil/i },
    { id: "mips", label: "Lower texture detail (mip drop)", why: "Fits big textures into less graphics memory.", re: /\bmip/i },
    { id: "upscale", label: "Upscaling (DLSS / FSR)", why: "Draws fewer pixels, then sharpens them.", re: /dlss|fsr|upscal/i },
    { id: "framegen", label: "Frame generation", why: "Adds in-between frames. Feels smoother, adds a little lag.", re: /frame gen/i },
    { id: "submission", label: "Faster CPU submission", why: "Feeds the graphics card from more than one CPU core.", re: /submission|multi-?thread/i },
  ];
  function tricks() {
    return TRICKS.map((t) => {
      const done = verifiedFx().filter((e) => t.re.test(textOf(e))).map((e) => e.name);
      const block = verifiedFx().filter((e) => (e.blockers || []).some((b) => t.re.test(b))).map((e) => e.name);
      return { ...t, state: done.length ? "done" : block.length ? "blocker" : "unknown", done, block };
    });
  }
  /* GPU lanes: every tracked build placed on its brand's lane by fps. Verified builds are solid, claims hollow; removed builds never show. */
  const BRANDS = [["NVIDIA", "#76b900"], ["AMD", "#ff5a4f"], ["Intel", "#3fa0ff"]];
  const FPS_MAX = 40;
  const stageOfFx = (e) => { let k = 0; for (const [id] of STAGES) { if (feedPass(id, e)) k += 1; else break; } return k; };
  function lane(vendor, color, list) {
    const byFps = (a, b) => n(b.fps) - n(a.fps);
    const ver = list.filter((e) => e.verified).sort(byFps), cl = list.filter((e) => !e.verified).sort(byFps);
    return { vendor, color, ver, cl, best: ver.find((e) => n(e.fps) > 0) || null, bestClaim: cl.find((e) => n(e.fps) > 0) || null,
      stage: Math.max(0, ...ver.map(stageOfFx)), claimStage: Math.max(0, ...cl.map(stageOfFx)),
      playable: ver.some((e) => n(e.fps) >= 20 && n(e.playable) >= 1) };
  }
  function rigRows() {
    const all = efforts();
    const out = BRANDS.map(([v, c]) => lane(v, c, all.filter((e) => (e.gpu || []).includes(v))));
    const unknown = all.filter((e) => !(e.gpu || []).length && (n(e.fps) > 0 || n(e.boots) > 0));
    if (unknown.length) out.push(lane("GPU not stated", "#9aa0b4", unknown));
    return out;
  }
  const lanePos = (fps) => Math.min(100, (n(fps) / FPS_MAX) * 100);
  function laneTrack(r, F, big) {
    const dot = (e) => `<i class="pt-ldot${e.verified ? "" : " claim"}" style="left:${lanePos(e.fps)}%;--c:${r.color}" title="${h(`${e.name}: ${fmt(e.fps)} fps, ${e.verified ? "verified by PortWatch" : "claim, not verified"}`)}"></i>`;
    const pts = [...r.cl, ...r.ver].filter((e) => n(e.fps) > 0 || n(e.boots) > 0);
    const me = r.vendor === F.myVendor && F.me.fair ? `<b class="pt-lme" style="left:${lanePos(F.me.fair.fps)}%" title="Your PC: ${fmt(F.me.fair.fps)} fps fair run (${h(F.me.fair.name)})"></b>` : "";
    const ticks = big ? `<div class="pt-lticks">${[0, 10, 20, 30, 40].map((t) => `<span style="left:${lanePos(t)}%">${t}${t === FPS_MAX ? "+" : ""}</span>`).join("")}</div>` : "";
    return `<div class="pt-ltrack${big ? " big" : ""}"><span class="pt-lzone" style="left:${lanePos(20)}%"></span><em class="pt-l20" style="left:${lanePos(20)}%"></em><em class="pt-l30" style="left:${lanePos(30)}%"></em>${pts.map(dot).join("")}${me}</div>${ticks}`;
  }
  const lanePill = (r) => (r.playable ? '<span class="pt-pill plays">Playable</span>' : r.stage >= 3 ? '<span class="pt-pill ingame">In world</span>' : r.stage ? '<span class="pt-pill starts">Starts</span>' : r.cl.length ? '<span class="pt-pill untested">Claims only</span>' : '<span class="pt-pill untested">Untested</span>');
  const laneLadder = (r) => `<div class="pt-lsteps" title="Furthest stage: ${r.stage} verified${r.claimStage > r.stage ? `, ${r.claimStage} claimed` : ""}">${STAGES.map((_, i) => `<i class="${i < r.stage ? "v" : i < r.claimStage ? "c" : ""}" style="--c:${r.color}"></i>`).join("")}</div>`;

  const I2 = {
    power: '<path d="M13 4v8"/><path d="M8 7.5a7 7 0 1 0 10 0"/>', menu: '<rect x="5" y="6" width="16" height="14" rx="2"/><path d="M9 11h8M9 15h5"/>',
    world: '<path d="M4 20l6-9 4 5 3-3 5 7z"/><circle cx="18" cy="7" r="2"/>', clock: '<circle cx="13" cy="14" r="8"/><path d="M13 9v5l3 2"/>',
    star: '<path d="M13 4l2.6 5.6 6 .7-4.5 4.1 1.2 6L13 17.4 7.7 20.4l1.2-6L4.4 10.3l6-.7z"/>', rig: '<rect x="4" y="5" width="18" height="12" rx="2"/><path d="M9 21h8M13 17v4"/><path d="M9.5 11l2.5 2.5 4.5-4.5"/>',
    sliders: '<path d="M5 8h16M5 18h16"/><circle cx="10" cy="8" r="2.4"/><circle cx="16" cy="18" r="2.4"/>', shield: '<path d="M13 3l8 3v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z"/><path d="M9.5 12.5l2.5 2.5 4.5-4.5"/>',
    monitor: '<rect x="3" y="5" width="20" height="13" rx="2"/><path d="M9 22h8"/>', photo: '<path d="M4 20l6-8 4 5 3-3 5 6z"/><circle cx="18" cy="7" r="2"/>',
  };
  const svg = (k, sz = 16) => `<svg viewBox="0 0 26 26" width="${sz}" height="${sz}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${I2[k] || ICONS[k] || ""}</svg>`;
  const STAGE_ICON = ["power", "menu", "world", "speed", "clock", "star"];
  /* Which layer of the port each stage tests (research: /mnt/project-files/port-tracker-research). The game's x86-64 code already runs on PC;
   * what's left is the console OS, graphics + memory, feeding the GPU + shaders, then accuracy. */
  const STAGE_GATE = [
    { tag: "Console system", why: "The runtime must answer the game's requests to the console's operating system: files, threads, memory, timers. Missing answers crash at start-up." },
    { tag: "Saves & profiles", why: "Menus need the save and user-account layer. A hang at the save or profile prompt usually means that layer isn't answered yet." },
    { tag: "Graphics & memory", why: "The Xbox's own Direct3D 12 commands have to be translated for your card, and one shared console memory pool has to fit into separate VRAM and RAM." },
    { tag: "Feeding the GPU", why: "Speed now depends on how fast the runtime can hand work to the graphics card. Most of that runs on one CPU core today." },
    { tag: "Shaders & pacing", why: "Holding 30 needs no shader-compile hitches and no VRAM spills. Averages hide stutter, so 10 minutes steady is the bar." },
    { tag: "Accuracy", why: "Same picture, same story, same stability as the console. The console never stutters on new shaders, so 1:1 should hold on a first run too." },
  ];


  const STAGE_EXPLAIN = [
    { eli: "Double-click and the game actually starts instead of crashing straight away.", hard: "The runtime has to answer the game's very first questions to the console's system (files, memory, threads) exactly right.", diff: 2, learn: "stability" },
    { eli: "You see the title screen and can move around the menus.", hard: "Menus need saves, settings and fonts working, plus the first graphics drawn correctly.", diff: 2, learn: "stability" },
    { eli: "You're out in the city. Streets, cars and people are on screen.", hard: "The open world streams in huge amounts of data, so memory and graphics translation both have to hold up.", diff: 3, learn: "memory" },
    { eli: "It's playable: about 20 pictures a second or more, measured over a fair run.", hard: "Every frame passes through translation layers, and today most of that work runs on one CPU core.", diff: 4, learn: "fps" },
    { eli: "Smooth like the console (30 fps) and it stays that way for 10 minutes or more.", hard: "Holding 30 needs faster CPU submission and no memory spills. Short bursts don't count.", diff: 5, learn: "fps" },
    { eli: "Indistinguishable from the console: frame rate, picture, story and stability all match.", hard: "Every effect, mission and system has to work, not just the parts people test most.", diff: 5, learn: "picture" },
  ];
  function stageFly(s, i, you) {
    const X = STAGE_EXPLAIN[i];
    const status = s.tier === "you" ? chip("you", "Proven on your PC") : s.tier === "community" ? chip("community", "Verified by PortWatch") : s.tier === "claim" ? chip("claim", "Only claimed") : chip("none", "Not proven yet");
    const mine = DATA.offline ? "Open ViceDeck on your PC to check." : you >= i + 1 ? "✓ Your PC has reached this." : "Not reached on your PC yet.";
    const left = `clamp(0px, calc(${(i * 100) / 6}% - 20px), calc(100% - 400px))`;
    return `<div class="pt-fly" style="left:${left}" role="dialog">
      <div class="pt-fh"><span class="pt-fi">${svg(STAGE_ICON[i], 18)}</span><div style="flex:1"><div class="pt-fk">Stage ${i + 1} of 6</div><b>${h(s.label)}</b></div>${status}<button type="button" class="pt-x pt-fx" data-pt-stage-close>✕</button></div>
      <p class="pt-feli">${h(X.eli)}</p>
      <div class="pt-frow"><span>To pass</span><div>${h(s.need)}</div></div>
      <div class="pt-frow"><span>What it tests</span><div><b>${h(STAGE_GATE[i].tag)}.</b> ${h(STAGE_GATE[i].why)}</div></div>
      <div class="pt-frow"><span>Proved by</span><div>${s.proof ? h(s.proof) + when(s) : '<span class="pt-dim">Nobody yet</span>'}</div></div>
      <div class="pt-frow"><span>Your PC</span><div>${mine}</div></div>
      <div class="pt-frow"><span>Why it's hard</span><div>${h(X.hard)}</div></div>
      <div class="pt-ff"><span class="pt-dd">Difficulty ${diffDots(X.diff)}</span><button type="button" class="pt-link" data-pt-bubble="${X.learn}">Learn more ›</button></div></div>`;
  }

  function stageCard() {
    const L = DATA.ladder;
    const you = L.you_stage || 0;
    const top = L.current || 0;
    const next = L.stages[top] || null;
    const bv = bestVerified();
    const target = next ? (next.id === "fps20" ? 20 : next.id === "fps30" || next.id === "parity" ? (DATA.constants?.console_fps || 30) : null) : null;
    const have = target && bv ? n(bv.fps) : null;
    const seg = (s, i) => {
      const cls = s.tier === "you" ? "done" : s.tier === "community" ? "comm" : next && s.id === next.id ? "next" : s.tier === "claim" ? "claim" : "";
      const part = cls === "next" && have ? `<span class="pt-part" style="width:${Math.min(100, (have / target) * 100)}%"></span><b class="pt-pv">${fmt(have)} / ${target}</b>` : "";
      const pins = `${i + 1 === you ? '<span class="pt-pin pt-pin-you">You</span>' : ""}${i + 1 === top && top !== you ? '<span class="pt-pin pt-pin-comm">Community</span>' : ""}`;
      const tip = `${s.label}: ${s.need}${s.proof ? ` Proved by ${s.proof}${s.tier === "you" ? " on your PC" : s.tier === "community" ? " (PortWatch)" : " (claim only)"}.` : " Not proven yet."}`;
      return `<button type="button" class="pt-seg ${cls}${OPEN_STAGE === i ? " open" : ""}" data-pt-stage="${i}" aria-expanded="${OPEN_STAGE === i}" aria-label="${h(tip)}"><div class="pt-sbar">${part}${pins}</div><div class="pt-slab">${svg(STAGE_ICON[i])}${h(s.label)}<span class="pt-more">ⓘ</span></div><div class="pt-gate">${h(STAGE_GATE[i].tag)}</div></button>`;
    };
    const cur = top ? L.stages[top - 1] : null;
    const reached = cur ? `<b>Reached:</b> ${h(cur.label)}${cur.proof ? `, proved by ${h(cur.proof)} (${cur.tier === "you" ? "your PC" : "PortWatch"}${when(cur)})` : ""}.` : "<b>Reached:</b> nothing proven yet.";
    const nextLine = !next ? "Every stage is proven. That's 1:1."
      : have ? `<b>Next:</b> ${h(next.need)} Best verified is <b>${fmt(have)} fps</b> (${h(bv.name)}${bv.private ? ", private build" : ""}), so <b class="pt-pk">${fmt(Math.max(0, target - have))} fps to go</b>.`
        : `<b>Next:</b> ${h(next.need)}`;
    return `<div class="pt-card pt-stage">
      <div class="pt-shead">
        <div class="pt-bigrow"><span class="pt-bigst">Stage ${top}</span><span class="pt-of">of ${L.total}</span></div>
        <div class="pt-rbox"><button type="button" class="pt-rigbtn" data-pt-rig>${svg("rig", 24)}Can my rig handle it?</button>
          <div class="pt-who"><span><i style="background:var(--accent-green)"></i>Your PC: ${DATA.offline ? "not read here" : `stage ${you}`}</span><span><i style="background:#4aa8ff"></i>Best verified: stage ${L.community_stage ?? top}</span></div></div>
      </div>
      <div class="pt-segs">${L.stages.map(seg).join("")}${OPEN_STAGE !== null && L.stages[OPEN_STAGE] ? stageFly(L.stages[OPEN_STAGE], OPEN_STAGE, you) : ""}</div>
      <div class="pt-sfoot"><span class="pt-flow"><span>${reached}</span><span>${nextLine}</span></span><button class="pt-link" data-pt-calc="stages">What do the stages mean? ›</button></div></div>`;
  }

  /* ------------------------------------------------------------------ six subsection bubbles */

  function bubbleFacts() {
    const bv = bestVerified();
    const me = myBest();
    const P = DATA.pc || {};
    const last = P.last || {};
    const mem = memNeeds();
    const tr = tricks();
    const rigs = rigRows();
    const myVendor = vendorOf(P.gpu);
    const rec = P.recent || { sessions: 0, crashes: 0 };
    const pub = verifiedFx().filter((e) => !e.private && n(e.fps) > 0).sort((a, b) => n(b.fps) - n(a.fps))[0];
    const cfps = DATA.constants?.console_fps || 30;
    const vt = P.vram_total_mb ? P.vram_total_mb / 1024 : null;
    const look = bestRated(["render", "story"]);
    const steady = bestRated(["stability"]);
    const mb = memBlockers();
    return { bv, me, P, last, mem, tr, rigs, myVendor, rec, pub, cfps, vt, look, steady, mb };
  }
  const meter = (w, style, mark) => `<div class="pt-meter"><span style="width:${Math.max(0, Math.min(100, w))}%;${style}"></span>${mark !== undefined ? `<i style="left:${mark}%"></i>` : ""}</div>`;
  const STRIPE_B = "background:repeating-linear-gradient(45deg,#4aa8ff 0 6px,#3b8fdb 6px 12px)";
  const yourLine = (txt, go) => `<div class="pt-yours"><i></i><span>${txt}</span>${go ? ` <span class="pt-go">${go} ›</span>` : ""}</div>`;

  const BUBBLES = [
    { id: "fps", title: "Frame rate", icon: "speed", g: "pink",
      card: (F) => ({ chip: chip("community", "PortWatch"), head: F.bv ? `${fmt(F.bv.fps)} of ${F.cfps} fps` : "No verified fps yet",
        meter: meter(F.bv ? (n(F.bv.fps) / F.cfps) * 100 : 0, STRIPE_B, 100),
        line: `${F.bv && F.bv !== F.pub ? `Fastest verified: <b>${h(F.bv.name)}</b>${F.bv.private ? " (private build)" : ""}. ` : ""}${F.pub ? `Best public build: <b>${fmt(F.pub.fps)} fps</b> (${h(F.pub.name)}${F.pub.gpu?.length ? `, ${h(F.pub.gpu.join("/"))}` : ""})` : "No public build has a verified fps yet."}`,
        you: DATA.offline ? "Your PC: open ViceDeck on your PC to compare" : F.me.fair ? `Your PC: <b>${fmt(F.me.fair.fps)} fps</b> fair run (${h(F.me.fair.name)})` : F.me.rough ? `Your PC: ~${fmt(F.me.rough.fps)} rough, no fair run yet` : "Your PC: no runs yet",
        go: DATA.offline || F.me.fair ? "" : "Run a benchmark" }) },
    { id: "memory", title: "Memory", icon: "disk", g: "red",
      card: (F) => ({ chip: chip("claim", "Build notes"), head: F.mem.vram ? `Playable PCs had ${F.mem.vram.lo === F.mem.vram.hi ? F.mem.vram.lo : `${F.mem.vram.lo}–${F.mem.vram.hi}`} GB VRAM` : "VRAM needs not reported",
        meter: F.vt && F.mem.vram ? meter((F.vt / F.mem.vram.hi) * 100, `background:${F.vt >= F.mem.vram.lo ? "var(--accent-green)" : "linear-gradient(90deg,#ff7a7a,#f5a642)"}`, (F.mem.vram.lo / F.mem.vram.hi) * 100) : meter(0, ""),
        line: `${F.mem.ram ? `System RAM on those PCs: <b>${F.mem.ram.lo === F.mem.ram.hi ? F.mem.ram.lo : `${F.mem.ram.lo}–${F.mem.ram.hi}`} GB</b> (what they had, not what the game used). ` : ""}${F.mb.total ? `Memory comes up in ${F.mb.hit} of ${F.mb.total} blocker notes.` : ""}`,
        you: DATA.offline ? "Your PC: open ViceDeck on your PC to read your memory" : `Your PC: VRAM ${F.last.vram_peak_mb ? gb(F.last.vram_peak_mb) + " of " : ""}${F.vt ? fmt(F.vt) + " GB" : "unknown"} · RAM ${F.last.ram_peak_gb ? fmt(F.last.ram_peak_gb) + " of " : ""}${F.P.ram_total_gb ? fmt(F.P.ram_total_gb, 0) + " GB" : "unknown"}`,
        go: "Why" }) },
    { id: "rigs", title: "Rig coverage", icon: "monitor", g: "blue",
      card: (F) => { const brands = F.rigs.filter((r) => r.vendor !== "GPU not stated"); const ok = brands.filter((r) => r.playable).map((r) => r.vendor);
        return { chip: chip("community", "PortWatch"),
        head: ok.length ? `Playable on ${ok.join(" and ")}` : "No GPU brand playable yet",
        meter: `<div class="pt-lanes">${brands.map((r) => `<div class="pt-lane${r.vendor === F.myVendor ? " me" : ""}"><span class="pt-lname" style="color:${r.color}">${h(r.vendor)}</span>${laneTrack(r, F)}<span class="pt-lbest">${r.best ? `${fmt(r.best.fps)}` : "–"}</span></div>`).join("")}</div>`,
        line: `Each dot is a build: <b>solid</b> verified, <b>hollow</b> claim. Green zone = 20+ fps.`,
        you: DATA.offline ? "Your rig: use “Can my rig handle it?”" : `Your rig: <b>${h(F.P.gpu || "GPU not detected")}</b>`, go: "Check my rig" }; } },
    { id: "optim", title: "Optimization", icon: "sliders", g: "green",
      card: (F) => { const d = F.tr.filter((t) => t.state === "done").length; return { chip: chip("claim", "Text match · PortWatch notes"),
        head: `${d} of ${F.tr.length} known tricks in verified builds`, meter: meter((d / F.tr.length) * 100, "background:linear-gradient(90deg,#2fcf63,#5df08e)"),
        line: F.tr.map((t) => `${t.state === "done" ? "✓" : t.state === "blocker" ? "✕" : "·"} ${h(t.label)}`).join(" · "), you: "", go: "" }; } },
    { id: "picture", title: "Picture & story", icon: "photo", g: "amber",
      card: (F) => ({ chip: F.look ? chip("community", "PortWatch rating") : chip("none"), head: F.look ? `Picture ${pct(F.look.render) ?? "–"}% · Story ${pct(F.look.story) ?? "–"}%` : "Not rated by PortWatch yet",
        meter: meter(F.look ? Math.min(pct(F.look.render) || 0, pct(F.look.story) || 0) : 0, "background:repeating-linear-gradient(45deg,#ffb36b 0 6px,#e8673d 6px 12px)", 95),
        line: `${F.look ? `Best rated: ${h(F.look.name)}. ` : ""}${F.bv && F.bv !== F.look && (ownerRated(F.bv, "render") || ownerRated(F.bv, "story")) ? `${h(F.bv.name)}'s owner says ${pct(F.bv.render) ?? "–"}% / ${pct(F.bv.story) ?? "–"}% (claim). ` : ""}ViceDeck's 1:1 rule: 95% on both.`,
        you: "Your PC: can't be measured automatically yet", go: "" }) },
    { id: "stability", title: "Stability", icon: "shield", g: "pink",
      card: (F) => ({ chip: chip("community", "PortWatch + you"), head: F.steady ? `${pct(F.steady.stability)}% stable (${h(F.steady.name)})` : "Stability not rated by PortWatch",
        meter: meter(F.steady ? pct(F.steady.stability) || 0 : 0, STRIPE_B, 95),
        line: `${F.steady ? `Best result in PortWatch's test. ` : ""}${F.bv && F.bv !== F.steady && ownerRated(F.bv, "stability") ? `${h(F.bv.name)}'s owner says ${pct(F.bv.stability)}% (claim).` : ""}`,
        you: DATA.offline ? "Your PC: open ViceDeck on your PC to count crashes" : F.rec.sessions ? `Your PC: <b>${F.rec.crashes} of ${F.rec.sessions}</b> recent sessions crashed${F.rec.last_crash ? ` (last: ${h(F.rec.last_crash.slice(0, 40))})` : ""}` : "Your PC: no sessions yet", go: F.rec.crashes ? "Why" : "" }) },
  ];

  /* The cards answer "what's left?": the ones that decide the next stage come first, the rest follow. */
  const NEXT_CARDS = { boots: ["stability", "memory"], menu: ["stability", "memory"], world: ["memory", "stability"], fps20: ["fps", "optim", "memory"],
    fps30: ["fps", "stability", "optim"], parity: ["picture", "stability", "fps"] };
  function bubbles() {
    const F = bubbleFacts();
    const L = DATA.ladder;
    const next = L.stages[L.current || 0] || null;
    const card = (b, key) => { const c = b.card(F); return `<button type="button" class="pt-card pt-bub${key ? " pt-key" : ""}" data-pt-bubble="${b.id}">${icon(b.icon, b.g)}<div class="pt-subb">
      <div class="pt-subt"><b>${h(b.title)}</b>${c.chip}</div><div class="pt-subh">${c.head}</div>${c.meter}<div class="pt-subl">${c.line}</div>${c.you ? yourLine(c.you, c.go) : ""}</div></button>`; };
    const first = (next ? NEXT_CARDS[next.id] || [] : []).map((id) => BUBBLES.find((b) => b.id === id)).filter(Boolean);
    const rest = BUBBLES.filter((b) => !first.includes(b));
    const head = (t, s) => `<div class="pt-gh"><h3>${t}</h3><span>${s}</span></div>`;
    return `${first.length ? `${head(`What decides stage ${next.n}`, h(next.need))}<div class="pt-subs">${first.map((b) => card(b, true)).join("")}</div>` : ""}
      ${head(first.length ? "The rest of the picture" : "Where things stand", "Tap any card for the plain-language version.")}<div class="pt-subs">${rest.map((b) => card(b)).join("")}</div>`;
  }

  /* ------------------------------------------------------------------ bubble pop-outs (lay-person first) */

  const step = (i, b, t, tier, label) => `<div class="pt-stp"><span class="pt-n">${i}</span><div><b>${b}</b> ${t}</div>${chip(tier, label)}</div>`;
  const bars = (rows, max, unit) => rows.map((r) => `<div class="pt-vb"><span>${h(r.name)}</span><div class="pt-vtr"><span style="width:${Math.min(100, (n(r.v) / max) * 100)}%;${r.style || STRIPE_B}"></span>${r.mark !== undefined ? `<i style="left:${(r.mark / max) * 100}%"></i>` : ""}</div><em>${r.label ?? `${fmt(r.v)}${unit}`}</em></div>`).join("");

  const EXPLAIN = {
    fps: (F) => ({ title: "How smooth the game runs", diff: 4,
      lead: "A video game is a flip-book. <b>Frames per second (fps)</b> is how many pages flip each second. The console aims for <b>30</b>. Below about 20 it feels choppy; above 30 it feels like the real thing.",
      visual: `<div class="pt-vh">Verified builds vs. the console's 30</div>${bars([...verifiedFx().filter((e) => n(e.fps) > 0).sort((a, b) => n(b.fps) - n(a.fps)).slice(0, 5).map((e) => ({ name: e.name, v: e.fps, mark: F.cfps })),
        ...(F.me.fair ? [{ name: "Your PC", v: F.me.fair.fps, mark: F.cfps, style: "background:var(--accent-green)" }] : [])], 40, " fps")}<div class="pt-lg"><i class="a"></i>PortWatch verified <i class="b"></i>your PC <i class="c"></i>30 fps line</div>`,
      how: [step(1, "The game counts its own frames.", "ViceDeck reads the fps lines the runtime prints while you play.", "you", "measured"),
        step(2, "Fair runs only.", "Short or patchy runs are thrown out, and the first run of a new build never counts.", "you", "rule"),
        step(3, "Community runs.", "PortWatch testers verify fps on their own PCs, with the GPU named.", "community", "PortWatch")],
      hard: "Every frame, the console's graphics commands have to be translated for your graphics card, and the game's work has to be fed to it fast enough. Today that feeding mostly runs on one CPU core, which caps fps.",
      helps: ["Run a built-in benchmark so your number is fair and comparable.", "Turn on upscaling (DLSS / FSR) where the runtime supports it.", "Close other apps and plug laptops in."] }),
    memory: (F) => ({ title: "Does the game fit in your PC's memory?", diff: 4,
      lead: "Think of memory as the game's <b>desk space</b>. Everything it's using right now (the city, cars, textures) has to sit on the desk. When the desk is too small, the game keeps fetching things from the drawer (your disk), and that's when it stutters or crashes.",
      visual: `<div class="pt-memvis"><div><div class="pt-vh">Console</div><div class="pt-box pt-uni"><b>16 GB</b><span>one shared desk</span></div><div class="pt-cap">Graphics and game logic share one pool.</div></div><div class="pt-arrow">→</div>
        <div><div class="pt-vh">Your PC</div><div class="pt-split"><div class="pt-box pt-vram"><b>${F.vt ? fmt(F.vt) + " GB" : "?"}</b><span>graphics (VRAM)</span></div><div class="pt-box pt-ram"><b>${F.P.ram_total_gb ? fmt(F.P.ram_total_gb, 0) + " GB" : "?"}</b><span>system (RAM)</span></div></div><div class="pt-cap">Two separate desks${DATA.offline ? " (read when ViceDeck runs on your PC)" : ""}.</div></div>
        <div><div class="pt-vh">PCs that reached playable</div>${bars([F.mem.vram && { name: "VRAM", v: F.mem.vram.hi, label: `${F.mem.vram.lo}–${F.mem.vram.hi} GB` }, F.mem.ram && { name: "RAM", v: F.mem.ram.hi, label: `${F.mem.ram.lo}–${F.mem.ram.hi} GB` }].filter(Boolean), 64, " GB") || '<p class="pt-dim">Not reported yet.</p>'}
        ${F.mem.vram ? `<div class="pt-cap">From build notes on ${h(F.mem.vram.from.join(", "))}: the PCs they ran on, not a measured need.</div>` : ""}</div></div>`,
      how: [step(1, "Your PC, while you play.", "ViceDeck records the highest graphics and system memory use in each session.", "you", "measured"),
        step(2, "Other people's PCs.", "README and owner notes on PortWatch say how much memory the PCs that reached playable had.", "claim", "build notes"),
        step(3, "Compare.", "If your desk is smaller than theirs, the meter shows how far short you are.", "claim", "simple math")],
      hard: "Console games assume one shared pool, so on PC a lot of data ends up stored twice. Fixing that means changing how the game loads and frees memory, which is deep engine work.",
      helps: ["Mip drop (lower texture detail) saves graphics memory, slightly blurrier textures.", "Close browsers and launchers before playing.", "Let Windows manage the page file."], notes: F.P.notes }),
    rigs: (F) => { const all = efforts(); const tested = (v) => all.filter((e) => (e.gpu || []).includes(v)).length;
      const brandsTxt = BRANDS.map(([v]) => `${tested(v)} on ${v}`).join(", ");
      return { title: "Which PCs can play it today?", diff: 3,
      lead: "Not every PC gets the same result. The graphics card brand matters most right now, because each runtime is tuned for the drivers its author owns. Every tracked build sits on its brand's lane below, placed by its frame rate.",
      visual: `<div class="pt-vh">Builds by graphics card brand · frame rate (fps)</div><div class="pt-lanes big">${F.rigs.map((r) => `<div class="pt-lane big${r.vendor === F.myVendor ? " me" : ""}" style="--c:${r.color}">
        <div class="pt-lhead"><b style="color:${r.color}">${h(r.vendor)}</b>${r.vendor === F.myVendor ? '<span class="pt-youtag">YOU</span>' : ""}${lanePill(r)}</div>
        <div class="pt-lmid">${laneTrack(r, F, true)}</div>
        <div class="pt-lside"><div class="pt-lnum">${r.best ? `${fmt(r.best.fps)}<small> fps</small>` : "–"}</div><div class="pt-dim">${r.best ? `best verified: ${h(r.best.name)}` : r.bestClaim ? `claimed ${fmt(r.bestClaim.fps)} fps (${h(r.bestClaim.name)})` : "nobody has tested"}</div>
          <div class="pt-lmeta">${laneLadder(r)}<span>Stage ${r.stage}/6 · ${r.ver.length} verified · ${r.cl.length} claim${r.cl.length === 1 ? "" : "s"}</span></div></div></div>`).join("")}</div>
        <div class="pt-lg"><i class="pt-lgd"></i>verified build <i class="pt-lgd claim"></i>claim (not verified) ${F.me.fair ? '<i class="pt-lgme"></i>your fair run ' : ""}<i class="pt-lg20"></i>20 fps (playable) <i class="pt-lg30"></i>30 fps (console)</div>`,
      how: [step(1, "Group every build by GPU brand.", "Each PortWatch result names the graphics card it ran on. A build tested on two brands shows on both lanes.", "community", "PortWatch"),
        step(2, "Verified and claimed look different.", "Solid dots are verified by PortWatch. Hollow dots are the author's own claim and never make a brand playable.", "claim", "rule"),
        step(3, "Empty lanes say \"untested\".", "We never guess a result for a PC nobody tried. Removed builds don't appear.", "none", "honest")],
      hard: `NVIDIA and AMD drivers behave differently with the same translated graphics commands, so a fix for one can break the other. Of the builds tracked now: ${brandsTxt}.`,
      helps: ["Use “Can my rig handle it?” for a check against your exact PC.", "Pick a runtime built for your GPU brand on the leaderboard.", "Own an untested card? A PortWatch report fills that lane for everyone."] }; },
    optim: (F) => ({ title: "Tricks that make it run faster", diff: 3,
      lead: "Port makers have a toolbox of tricks to squeeze out speed. Each one helps a different problem. This list shows which ones verified builds already use.",
      visual: `<div class="pt-tricks">${F.tr.map((t) => `<div class="pt-trick"><span class="pt-ck ${t.state}">${t.state === "done" ? "✓" : t.state === "blocker" ? "✕" : ""}</span><div><b>${h(t.label)}</b><div class="pt-dim">${h(t.why)}</div></div><span class="pt-dim">${t.state === "done" ? `in ${h(t.done.slice(0, 2).join(", "))}` : t.state === "blocker" ? "listed as a blocker" : "not mentioned yet"}</span></div>`).join("")}</div>`,
      how: [step(1, "Read PortWatch notes.", "Highlights and blockers for every verified build.", "community", "PortWatch"),
        step(2, "Look for each trick by name.", "Mentioned in highlights = in use. Mentioned in blockers = still missing.", "claim", "text match"),
        step(3, "No speed numbers are made up.", "We show which tricks exist, not a guessed fps gain.", "none", "honest")],
      hard: "The biggest remaining gain, feeding the graphics card from many CPU cores, means re-plumbing how the runtime talks to the GPU. The easier tricks are mostly done.",
      helps: ["Turn on shader pre-build so first-time stutters happen before you play.", "Use mip drop on 8 GB graphics cards."] }),
    picture: (F) => ({ title: "Does it look and play like the console?", diff: 4,
      lead: "Running fast isn't enough. <b>Picture</b> is how close the image looks to the console (lighting, water, shadows). <b>Story</b> is how far you can actually play through the campaign.",
      visual: `<div class="pt-vh">PortWatch ratings, verified builds</div>${bars(verifiedFx().filter((e) => e.render !== null || e.story !== null).slice(0, 5).flatMap((e) => [{ name: `${e.name}${ownerRated(e, "render") ? " (owner)" : ""} · picture`, v: pct(e.render) || 0, mark: 95, label: `${pct(e.render) ?? "–"}%`, style: "background:#ffb36b" }, { name: `${e.name}${ownerRated(e, "story") ? " (owner)" : ""} · story`, v: pct(e.story) || 0, mark: 95, label: `${pct(e.story) ?? "–"}%`, style: "background:#e8673d" }]), 100, "%")}`,
      how: [step(1, "PortWatch rates each build.", "Testers score picture and story progress from 0 to 100%.", "community", "PortWatch"),
        step(2, "Owner ratings are claims.", "When a build's score comes from its owner, not PortWatch, it's marked (owner).", "claim", "claim"),
        step(3, "Your PC can't be scored yet.", "There's no reliable way to measure this automatically.", "none", "honest")],
      hard: "Effects like reflections and volumetric light use console-only graphics features that need custom translation, and story progress breaks wherever one game system isn't emulated yet.",
      helps: ["Check a build's blockers in its Details before a long play session."] }),
    stability: (F) => ({ title: "Does it keep running?", diff: 3,
      lead: "A port that crashes every ten minutes isn't really playable. <b>Stability</b> is how reliably a build keeps going without crashing.",
      visual: `<div class="pt-vh">Stability, verified builds</div>${bars(verifiedFx().filter((e) => e.stability !== null).sort((a, b) => n(b.stability) - n(a.stability)).slice(0, 5).map((e) => ({ name: `${e.name}${ownerRated(e, "stability") ? " (owner)" : ""}`, v: pct(e.stability), mark: 95, label: `${pct(e.stability)}%` })), 100, "%")}
        ${!DATA.offline && F.rec.sessions ? `<div class="pt-vh" style="margin-top:12px">Your last ${F.rec.sessions} sessions</div><div class="pt-dots">${Array.from({ length: F.rec.sessions }, (_, i) => `<i class="${i < F.rec.crashes ? "bad" : ""}"></i>`).join("")}<span>${F.rec.crashes} crashed</span></div>` : ""}`,
      how: [step(1, "Your sessions.", "ViceDeck notes how each session ended and the crash name if it crashed.", "you", "measured"),
        step(2, "PortWatch's test.", "Testers rate how stable each build was in their run. Owner ratings are marked (owner).", "community", "PortWatch"),
        step(3, "Three crashes in a row.", "Marks a runtime as Crashes on your PC until it starts again.", "you", "rule")],
      hard: "Crashes come from game requests the runtime doesn't answer correctly yet. Each one has to be found, understood and handled separately.",
      helps: ["Open Diagnose after a crash to see what failed.", "Roll back to the previous build of a runtime if a new one crashes more."] }),
  };

  function bubbleBody(id) {
    const F = bubbleFacts();
    const B = BUBBLES.find((b) => b.id === id) || BUBBLES[0];
    const X = EXPLAIN[B.id](F);
    return `<div class="pt-ph">${icon(B.icon, B.g)}<div style="flex:1"><div class="pt-pk2">${h(B.title)}</div><div class="pt-pt">${h(X.title)}</div></div><button class="pt-x" data-pt-close>✕</button></div>
      <p class="pt-lead">${X.lead}</p>
      <div class="pt-vis">${X.visual}</div>
      <div class="pt-two"><div><div class="pt-sh">How we work it out</div>${X.how.join("")}</div>
        <div><div class="pt-sh">Why it's hard to fix</div><p class="pt-p">${h(X.hard)}</p>
          <div class="pt-sh" style="margin-top:12px">What helps</div><ul class="pt-tips">${X.helps.map((x) => `<li>${h(x)}</li>`).join("")}</ul>
          ${(X.notes || []).map((x) => `<div class="pt-note">⚠ ${h(x)}</div>`).join("")}</div></div>
      <div class="pt-pf"><span class="pt-dd">Difficulty ${diffDots(X.diff)}</span><div class="pt-jump">${BUBBLES.map((b) => `<button type="button" class="${b.id === B.id ? "on" : ""}" data-pt-bubble="${b.id}">${h(b.title)}</button>`).join("")}</div></div>`;
  }

  /* ------------------------------------------------------------------ "Can my rig handle it?" */

  /* In the web preview the browser can name the graphics card (WebGL) and hint at RAM; VRAM comes from a model table. All labelled as estimates. */
  const VRAM_TABLE = [
    [/RTX\s?5090/i, 32], [/RTX\s?5080/i, 16], [/RTX\s?5070\s?Ti/i, 16], [/RTX\s?5070.*Laptop/i, 8], [/RTX\s?5070/i, 12], [/RTX\s?5060/i, 8],
    [/RTX\s?4090.*Laptop/i, 16], [/RTX\s?4090/i, 24], [/RTX\s?4080.*Laptop/i, 12], [/RTX\s?4080/i, 16], [/RTX\s?4070\s?Ti\s?Super/i, 16], [/RTX\s?4070.*Laptop/i, 8], [/RTX\s?4070/i, 12],
    [/RTX\s?4060/i, 8], [/RTX\s?4050/i, 6], [/RTX\s?3090/i, 24], [/RTX\s?3080\s?Ti.*Laptop/i, 16], [/RTX\s?3080\s?Ti/i, 12], [/RTX\s?3080.*Laptop/i, 8], [/RTX\s?3080/i, 10],
    [/RTX\s?3070/i, 8], [/RTX\s?3060\s?Ti/i, 8], [/RTX\s?3060.*Laptop/i, 6], [/RTX\s?3060/i, 12], [/RTX\s?3050/i, 4], [/RTX\s?2080\s?Ti/i, 11], [/RTX\s?20[78]0/i, 8], [/RTX\s?2060/i, 6],
    [/GTX\s?1080\s?Ti/i, 11], [/GTX\s?10[78]0/i, 8], [/GTX\s?16[56]0/i, 4], [/GTX\s?1660/i, 6],
    [/RX\s?7900\s?XTX/i, 24], [/RX\s?7900\s?XT/i, 20], [/RX\s?7900\s?GRE/i, 16], [/RX\s?7800/i, 16], [/RX\s?7700/i, 12], [/RX\s?7600\s?XT/i, 16], [/RX\s?7600/i, 8],
    [/RX\s?90[67]0/i, 16], [/RX\s?6[89][05]0/i, 16], [/RX\s?6800/i, 16], [/RX\s?67[05]0/i, 12], [/RX\s?66[05]0/i, 8], [/Arc.*A770/i, 16], [/Arc.*A750/i, 8], [/Arc.*B580/i, 12],
  ];
  let RIG_SET = {};
  function browserRig() {
    let gpu = "";
    try {
      const gl = document.createElement("canvas").getContext("webgl");
      const ext = gl && gl.getExtension("WEBGL_debug_renderer_info");
      gpu = String((gl && ext && gl.getParameter(ext.UNMASKED_RENDERER_WEBGL)) || "");
    } catch { gpu = ""; }
    const m = gpu.match(/ANGLE \([^,]*,\s*([^,(]+?)(?:\s*\(0x[0-9a-f]+\))?\s*(?:Direct3D|,|\))/i);
    const name = (m ? m[1] : gpu).replace(/\s+/g, " ").trim();
    const row = VRAM_TABLE.find(([re]) => re.test(name));
    const dm = Number(navigator.deviceMemory || 0);
    return { gpu: /swiftshader|llvmpipe|basic render/i.test(name) ? "" : name, vtGuess: row ? row[1] : null,
      ramHint: dm ? (dm >= 8 ? "8 GB or more" : `about ${dm} GB`) : "", threads: navigator.hardwareConcurrency || null };
  }
  function rigFacts(F) {
    if (!DATA.offline) return { src: "you", gpu: F.P.gpu, vt: F.vt, ram: F.P.ram_total_gb ? n(F.P.ram_total_gb) : null, vtSrc: "measured", ramSrc: "measured" };
    const B = browserRig();
    const vt = RIG_SET.vt || B.vtGuess || null;
    const ram = RIG_SET.ram || null;
    return { src: "browser", gpu: B.gpu || (RIG_SET.brand ? `${RIG_SET.brand} graphics card` : ""), vt, ram, ramHint: B.ramHint, threads: B.threads,
      vtSrc: RIG_SET.vt ? "you set" : B.vtGuess ? "from GPU model" : "", ramSrc: RIG_SET.ram ? "you set" : "" };
  }
  const opts = (vals, cur, unit) => `<option value="">?</option>${vals.map((v) => `<option value="${v}"${Number(cur) === v ? " selected" : ""}>${v} ${unit}</option>`).join("")}`;

  function rigBody() {
    const F = bubbleFacts();
    const L = DATA.ladder;
    const R = rigFacts(F);
    const vendor = vendorOf(R.gpu);
    const rig = F.rigs.find((r) => r.vendor === vendor);
    const est = R.src !== "you";
    const tierOf = (srcLabel) => (srcLabel === "measured" ? ["you", "measured"] : ["claim", srcLabel || "estimate"]);
    const checks = [];
    if (R.vt && F.mem.vram) checks.push({ ok: R.vt >= F.mem.vram.lo, t: "Graphics memory", d: `${est ? "About" : "You have"} ${fmt(R.vt)} GB. PCs that reached playable had ${F.mem.vram.lo}–${F.mem.vram.hi} GB.`, tl: tierOf(R.vtSrc) });
    else checks.push({ ok: null, t: "Graphics memory", d: R.vt ? `${fmt(R.vt)} GB. PortWatch hasn't reported what playable PCs had.` : est ? "Your browser can't read this. Pick your card's memory below." : "Couldn't read your graphics memory.", tl: ["none", "unknown"] });
    if (R.ram && F.mem.ram) checks.push({ ok: R.ram >= F.mem.ram.lo, t: "System memory", d: `${fmt(R.ram, 0)} GB. PCs that reached playable had ${F.mem.ram.lo}–${F.mem.ram.hi} GB.${!est && F.last.ram_peak_gb && F.last.ram_peak_gb > 0.92 * R.ram ? " Your last session nearly filled it." : ""}`, tl: tierOf(R.ramSrc) });
    else if (est) checks.push({ ok: null, t: "System memory", d: `Browsers only report ${R.ramHint || "nothing"} here. Pick your RAM below for a real check.`, tl: ["none", "unknown"] });
    checks.push({ ok: rig && rig.ver.length ? rig.playable : null, t: "Graphics card brand", d: vendor ? (rig?.playable ? `${vendor}. A verified build is playable on ${vendor}.` : `${vendor}. No verified playable build on ${vendor} yet.`) : "Couldn't tell your graphics card brand.", tl: ["community", "PortWatch"] });
    if (!est) checks.push({ ok: F.me.fair ? F.me.fair.fps >= 20 : null, t: "Your own runs", d: F.me.fair ? `Best fair run: ${fmt(F.me.fair.fps)} fps on ${F.me.fair.name}.` : F.me.rough ? `~${fmt(F.me.rough.fps)} fps rough, no fair run yet.` : "No runs on this PC yet.", tl: F.me.fair ? ["you", "measured"] : ["none", "none yet"] });
    const measured = !est && (L.you_stage || 0) > 0;
    let guess = rig && rig.best ? (rig.playable ? 4 : 3) : vendor ? 2 : 0;
    if (checks.some((c) => c.ok === false && /memory/.test(c.t))) guess = Math.min(guess, 3);
    const stage = measured ? L.you_stage : guess;
    const word = ["We can't tell yet", "It should start", "It should reach the menus", "It runs and reaches the world, but isn't playable yet", "Playable at 20+ fps", "30 fps for 10 minutes", "1:1 with the console"][stage] || "";
    const blocker = checks.find((c) => c.ok === false);
    const fits = (DATA.board || []).filter((r) => !vendor || `${r.vendor} ${(r.community?.gpu || []).join(" ")}`.includes(vendor));
    const order = (a, b) => n(b.you?.avg_fps) - n(a.you?.avg_fps) || b.stage - a.stage || n(b.community?.fps) - n(a.community?.fps);
    const bestRow = fits.filter((r) => r.kind === "runtime").sort(order)[0] || fits.sort(order)[0];
    const rigName = [R.gpu || (est ? "Graphics card not shown by this browser" : "GPU not detected"), R.vt ? `${fmt(R.vt)} GB graphics` : "", R.ram ? `${fmt(R.ram, 0)} GB RAM` : ""].filter(Boolean).join(" · ");
    const why = measured ? "Measured on <b>your own sessions</b>." : est ? `<b>Estimate</b> from what your browser can see${R.gpu ? ` (${h(R.gpu)})` : ""} compared with verified PortWatch results.` : `<b>Estimate</b> from PortWatch results on ${h(vendor || "similar")} PCs; you haven't proven a stage here yet.`;
    return `<div class="pt-ph">${icon("rig", "pink")}<div style="flex:1"><div class="pt-pk2">Can my rig handle it?</div><div class="pt-pt">${h(rigName)}</div></div><button class="pt-x" data-pt-close>✕</button></div>
      <div class="pt-verd"><div class="pt-vbig"><span class="pt-vs3">${stage}</span><span class="pt-vof">of 6</span></div><div><div class="pt-vt">${h(word)}.</div>
        <div class="pt-vsub">${why}${blocker ? ` What holds it back: <b>${h(blocker.t.toLowerCase())}</b>.` : ""} ${measured ? chip("you", "measured") : chip("claim", "estimate")}</div></div></div>
      ${est ? `<div class="pt-rigset"><span class="pt-sh" style="margin:0">Fine-tune</span>
        ${browserRig().gpu ? "" : `<label>Brand <select data-pt-rigset="brand"><option value="">?</option>${["NVIDIA", "AMD", "Intel"].map((v) => `<option${RIG_SET.brand === v ? " selected" : ""}>${v}</option>`).join("")}</select></label>`}
        <label>Graphics memory <select data-pt-rigset="vt">${opts([4, 6, 8, 10, 11, 12, 16, 20, 24, 32], R.vt, "GB")}</select></label>
        <label>System RAM <select data-pt-rigset="ram">${opts([8, 16, 32, 48, 64, 96, 128], R.ram, "GB")}</select></label>
        <span class="pt-dim">Find both in Windows: Task Manager › Performance.</span></div>` : ""}
      <div class="pt-checks">${checks.map((c) => `<div class="pt-ck2 ${c.ok === true ? "ok" : c.ok === false ? "bad" : "unk"}"><span class="pt-ci">${c.ok === true ? "✓" : c.ok === false ? "✕" : "?"}</span><div><b>${h(c.t)}</b><div class="pt-cs">${h(c.d)}</div></div>${chip(c.tl[0], c.tl[1])}</div>`).join("")}</div>
      <div class="pt-two">
        <div class="pt-tip2"><div class="pt-sh">Best runtime for you</div><p class="pt-p">${bestRow ? `<b>${h(bestRow.name)}</b>${bestRow.kind === "runtime" ? "" : " (not in ViceDeck yet)"}, stage ${bestRow.stage} of 6${bestRow.community?.fps ? ` (${bestRow.community.verified ? "verified" : "claimed"} ${fmt(bestRow.community.fps)} fps)` : ""}.` : "No runtime has a result for your GPU brand yet."}${R.vt && R.vt < 12 ? " On 8 GB graphics cards, turn on mip drop." : ""}</p></div>
        <div class="pt-tip2"><div class="pt-sh">What would get you further</div><p class="pt-p">${blocker && /Graphics memory/.test(blocker.t) && F.mem.vram ? `A graphics card with <b>${F.mem.vram.lo} GB</b> or more, or a build that uses less memory.` : blocker && /System memory/.test(blocker.t) && F.mem.ram ? `<b>${F.mem.ram.lo} GB</b> or more system RAM, or a build that uses less.` : blocker && /brand/.test(blocker.t) ? "A runtime tuned for your graphics card brand. Watch the leaderboard." : "A fair benchmark run, so the estimate becomes a measured result."}</p></div>
      </div>
      <div class="pt-pf">${est ? `<span class="pt-dim">For a measured answer, run ViceDeck on your PC: it reads your real memory use and fps while you play.</span><button type="button" class="pt-rigbtn pt-rigbtn-sm" data-pt-getvd>Download ViceDeck</button>`
        : `<span class="pt-dim">Want a sure answer? A benchmark replaces the estimates with real numbers.</span><button type="button" class="pt-rigbtn pt-rigbtn-sm" data-pt-bench>Run a benchmark</button>`}</div>`;
  }

  function fpsCell(r) {
    const you = r.you || {};
    const e = r.community;
    const mine = you.avg_fps;
    const feed = e && e.fps ? e.fps : null;
    const pos = (v) => Math.min(100, (v / 60) * 100);
    const ghostCls = e && e.verified ? "pt-ghost" : "pt-ghost-claim";
    return `<div class="pt-fps"><div class="pt-track">${feed ? `<span class="${ghostCls}" style="width:${pos(feed)}%"></span>` : ""}${mine ? `<span class="pt-mine" style="width:${pos(mine)}%"></span>` : ""}<i class="pt-30"></i></div>
      <div class="pt-fpsn">${mine ? `<b>${fmt(mine)}</b>` : ""}${mine && feed ? '<span class="pt-dim"> / </span>' : ""}${feed ? `<span class="${e.verified ? "pt-dim" : "pt-claimtxt"}">${e.verified ? "" : "“"}${fmt(feed)}${e.verified ? "" : "” claimed"}</span>` : ""}${!mine && !feed ? (you.rough_fps ? `<span class="pt-rough" title="Your sessions printed fps, but none was long or steady enough to count as a fair run">~${fmt(you.rough_fps)} rough</span>` : '<span class="pt-dim">no fps yet</span>') : ""}${you.stamp ? ` <span class="pt-stamp">${h(you.stamp)}</span>` : ""}</div></div>`;
  }

  function sourceCell(r) {
    const you = r.you || {};
    const e = r.community;
    const out = [];
    if (you.avg_fps) out.push(chip("you", `You · ${you.fair_runs} fair run${you.fair_runs === 1 ? "" : "s"}`));
    else if (you.runs) out.push(chip("you", `You · ${you.runs} start${you.runs === 1 ? "" : "s"}`));
    if (e && e.fps) out.push(chip(e.verified ? "community" : "claim", e.verified ? `PortWatch · ${fmt(e.fps)} fps` : "Author's claim"));
    return out.join(" ") || '<span class="pt-dim">–</span>';
  }

  function vendorOk(r) {
    if (FILTER === "all") return true;
    if (FILTER === "tested") return !!(r.you && r.you.runs);
    const v = `${r.vendor || ""} ${(r.community?.gpu || []).join(" ")}`.toLowerCase();
    return v.includes(FILTER) || v.includes("cross");
  }

  function boardCard() {
    const rows = (DATA.board || []).filter(vendorOk);
    const C = DATA.community || {};
    const f = (id, label) => `<button class="pt-filter${FILTER === id ? " on" : ""}" data-pt-filter="${id}">${label}</button>`;
    return `<div class="pt-card pt-board">
      <div class="pt-ch"><div><h3>Runtime leaderboard</h3><p class="pt-bsub">Every build we know of. Your measured runs first, then stage, then PortWatch-verified fps. Tap a row for details.</p></div><div class="pt-filters">${f("all", "All")}${f("tested", "Tested here")}${f("nvidia", "NVIDIA")}${f("amd", "AMD")}</div></div>
      <table class="pt-table"><thead><tr><th>Runtime</th><th>Status here</th><th>Average fps (line = 30)</th><th>VRAM peak</th><th>Stage</th><th>Source</th><th></th></tr></thead>
      <tbody>${rows.map((r, i) => `<tr data-pt-row="${DATA.board.indexOf(r)}">
        <td class="pt-rn">${h(r.name)}<small>${h([r.upstream, r.family].filter(Boolean).join(" · ") || (r.kind === "community" ? (r.community?.private ? "Private build · PortWatch only" : "PortWatch only") : ""))}</small></td>
        <td><span class="pt-pill ${VERDICT[r.verdict] || "untested"}" title="${h(r.verdict_why)}">${h(r.verdict_label)}</span></td>
        <td>${fpsCell(r)}</td>
        <td>${r.you && r.you.vram_peak_mb ? `${gb(r.you.vram_peak_mb)} GB` : '<span class="pt-dim">–</span>'}</td>
        <td><span class="pt-stagen">${r.stage}<span class="pt-dim">/6</span></span></td>
        <td class="pt-src">${sourceCell(r)}</td>
        <td><button class="pt-link">Details ›</button></td></tr>`).join("") || `<tr><td colspan="7" class="pt-dim">Nothing matches this filter.</td></tr>`}</tbody></table>
      <div class="pt-foot">${C.error ? `Live refresh failed (${h(C.error.slice(0, 80))}). ` : ""}Your numbers come from your own sessions and benchmarks on this GPU. Data source and date are at the top of the page.</div></div>`;
  }

  /* ------------------------------------------------------------------ drill-down */

  const LEARN = {
    cpu: { icon: "brain", g: "green", diff: 2, title: "Game code (CPU)", short: "Runs the console's x86-64 code in-process",
      body: "The console and your PC speak the same CPU language (x86-64), so most of the game's own code can run directly. The hard part is everything around it: the console's operating system, its threads and its timing.",
      ana: "Like a chef who can read your recipe but needs your kitchen rearranged first.", deep: "Static recompilation translates the whole program ahead of time; live (dynamic) translation does it while playing. Same-ISA layers like the VIctory family mostly avoid both and patch calls instead." },
    sys: { icon: "plug", g: "blue", diff: 3, title: "Console system calls", short: "Fake the console's OS: files, saves, threads, online",
      body: "The game constantly asks the console's operating system for things: open a file, save, start a thread, check the network. A port has to answer every one of those questions the way the console would.",
      ana: "Like a stand-in actor who must know every line the real actor knows.", deep: "Missing or wrong answers show up as crashes at boot, broken saves, or the infamous 'stuck on loading'. This is why 'Boots' and 'Menus' are separate stages." },
    gpu: { icon: "paint", g: "pink", diff: 4, title: "GPU translation", short: "Console graphics commands → Direct3D 12",
      body: "The console's graphics chip gets its own command language. Every frame, thousands of those commands have to be rewritten into something your GPU's driver understands (Direct3D 12).",
      ana: "Like dubbing a film live, frame by frame.", deep: "Different memory layouts, formats and synchronisation rules mean wrong colours, missing objects or slow frames until each case is handled." },
    shaders: { icon: "spark", g: "amber", diff: 5, title: "Shaders", short: "Console shader code → DXIL, compiled the first time it appears",
      body: "Shaders are tiny programs that draw light, water and skin. The console ships them pre-made for its own GPU, so your PC must translate each one the first time it shows up. That pause is a stutter.",
      ana: "Like a live interpreter: the first time a new phrase comes up, everyone waits.", deep: "Pre-building shaders before play moves that work out of the game. ViceDeck never compares the first run of a new build for this reason (cold shader cache)." },
    memory: { icon: "disk", g: "red", diff: 4, title: "Memory & VRAM", short: "Console: 16 GB shared. Your GPU: its own, often 8 GB",
      body: "The console shares one big pool of fast memory between CPU and GPU. On PC the graphics card has its own memory (VRAM). When it fills up, textures spill into slower system RAM and the frame rate drops.",
      ana: "Like a backpack: once it's full, you keep running back to the car.", deep: "That's why 8 GB cards need lower texture detail (dropping top mip levels) and why the tracker shows VRAM and RAM peaks next to fps." },
  };
  const diffDots = (n) => `<span class="pt-diff">${[1, 2, 3, 4, 5].map((i) => `<i class="${i <= n ? "on" : ""}"></i>`).join("")}</span>`;

  function learnCards(openKey) {
    return Object.entries(LEARN).map(([k, L]) => `<details class="pt-learn" ${k === openKey ? "open" : ""}><summary>${icon(L.icon, L.g)}<div><b>${h(L.title)}</b><span>${h(L.short)}</span></div>${diffDots(L.diff)}</summary>
      <div class="pt-learn-body"><p>${h(L.body)}</p><div class="pt-ana">${h(L.ana)}</div><p class="pt-deep"><b>Go deeper:</b> ${h(L.deep)}</p></div></details>`).join("");
  }

  function openDrawer(idx) {
    const r = DATA.board[idx];
    if (!r) return;
    const you = r.you || {};
    const e = r.community;
    const hist = you.history || [];
    const why = you.vram_peak_mb && DATA.pc.vram_total_mb && you.vram_peak_mb > 0.92 * DATA.pc.vram_total_mb ? "memory" : (you.freezes > 3 ? "shaders" : "");
    const body = `<div class="pt-dh"><div><span class="pt-kicker">Port Tracker › Runtime</span><h2>${h(r.name)}</h2>
        <div class="pt-dsub"><span class="pt-pill ${VERDICT[r.verdict] || "untested"}">${h(r.verdict_label)}</span> ${h(r.verdict_why || "")}</div></div><button class="pt-x" data-pt-close>✕</button></div>
      <div class="pt-dgrid"><div>
        <div class="pt-card pt-flat"><div class="pt-ch"><h3>Best fair run on this PC</h3>${chip("you", "Measured")}</div>
          ${you.avg_fps ? `<div class="pt-kpis"><div><b>${fmt(you.avg_fps)}</b><span>avg fps</span></div><div><b>${fmt(you.low1_fps)}</b><span>1% low${you.low1_from_p99 ? " (≈ from p99)" : ""}</span></div>
            <div><b>${you.freezes ?? "–"}</b><span>freezes</span></div><div><b>${you.vram_peak_mb ? gb(you.vram_peak_mb) + " GB" : "–"}</b><span>VRAM peak</span></div></div>
            <div class="pt-dim">${h(you.method || "")}${you.stamp ? ` · ${h(you.stamp)}` : ""} · ${you.duration_s ? Math.round(you.duration_s) + " s" : ""} · ${you.benchmarks} benchmark(s), ${you.runs} session(s)</div>`
            : `<p class="pt-dim">${you.runs ? `${you.runs} start(s) but no fair fps run yet. Run a benchmark from the Developer Dashboard.` : "Not tried on this PC yet."}</p>`}
          ${hist.length ? `<table class="pt-mini-table"><tr><th>When</th><th>Type</th><th>Avg</th><th>1% low</th><th>Freezes</th></tr>${hist.map((x) => { const s = x.summary || {}; return `<tr class="${s.valid ? "" : "pt-inv"}"><td>${h(x.at)}</td><td>${h(x.kind)}</td><td>${s.valid ? h(s.avg_fps) : "–"}</td><td>${s.valid ? h(s.low1_fps) : "–"}</td><td>${s.valid ? h(s.freezes) : h(s.reason || "")}</td></tr>`; }).join("")}</table>` : ""}
        </div>
        <div class="pt-card pt-flat"><div class="pt-ch"><h3>Community</h3>${e ? chip(e.verified ? "community" : "claim") : ""}</div>
          ${e ? `<p>${h(e.summary || "")}</p>${e.fps ? `<div class="pt-dim">${e.verified ? "Verified" : "Claimed"}: ${fmt(e.fps)} fps${e.gpu?.length ? ` · ${h(e.gpu.join("/"))}` : ""}${e.assessed_at ? ` · assessed ${h(e.assessed_at)}` : ""}</div>` : ""}
            ${e.highlights?.length ? `<ul class="pt-ul">${e.highlights.map((x) => `<li>${h(x)}</li>`).join("")}</ul>` : ""}
            ${e.blockers?.length ? `<div class="pt-k2">Blockers</div><ul class="pt-ul pt-block">${e.blockers.map((x) => `<li>${h(x)}</li>`).join("")}</ul>` : ""}`
            : '<p class="pt-dim">PortWatch has no entry matched to this runtime.</p>'}
        </div>
        ${r.reads_settings !== null && r.reads_settings !== undefined ? `<div class="pt-card pt-flat"><div class="pt-ch"><h3>Settings it really reads</h3>${chip("you", "From its source code")}</div>
          <p>This runtime's source reads <b>${r.reads_settings}</b> setting name(s). ViceDeck only offers toggles it actually reads, so nothing on the Engine settings row is placebo. <span class="pt-dim">(app/runtime_caps.json)</span></p></div>` : ""}
      </div><div>
        <div class="pt-card pt-flat"><div class="pt-ch"><h3>Why is porting hard? Where the work goes</h3></div>
          <p class="pt-dim">A console game can't just "run" on Windows. Every frame passes through these steps. Pink squares = how hard each step is for port makers today (our editorial rating).</p>
          ${learnCards(why)}</div>
      </div></div>`;
    showLayer(body, "pt-drawer");
  }

  /* ------------------------------------------------------------------ "How is it calculated?" */

  function calcBody(focus) {
    const K = DATA?.constants || { console_fps: 30, plays_fps: 25, freeze_gap_s: 2.5, freeze_fps: 1, min_samples: 20 };
    const card = (ic, g, t, eli, extra, eng, id) => `<div class="pt-mc${focus === id ? " pt-focus" : ""}" ${id ? `id="ptCalc-${id}"` : ""}>${icon(ic, g)}<div><div class="pt-ct">${t}</div><div class="pt-eli">${eli}</div>${extra || ""}${eng ? `<div class="pt-eng"><span>Under the hood</span>${eng}</div>` : ""}</div></div>`;
    const cards = [
      card("pc", "green", "1 · Where numbers come from", "Every number wears a badge saying who measured it.",
        `<div class="pt-src-row">${chip("you", "Your PC")}<span>read live by ViceDeck</span></div><div class="pt-src-row">${chip("community", "Community")}<span>PortWatch-verified runs, with GPU and date</span></div><div class="pt-src-row">${chip("claim", "Claim")}<span>README or forum claims</span></div>`,
        "Rule: a claim can never fill a stage or win a ranking. Only green and blue count."),
      card("speed", "pink", "2 · Frames per second", "The game counts its own frames. We just listen.", "",
        "Runtime fps lines → <code>FPS_RE</code> → samples <code>(t, fps, frame_ms)</code>. Warm-up dropped. <b>avg</b> = mean · <b>1% low</b> = mean of the slowest 1% of reports · <b>p99</b> frame time."),
      card("ice", "blue", "3 · Freezes", "A freeze is when the picture stops for a moment.", "",
        `Counted when the gap between fps reports is &gt; <code>${K.freeze_gap_s} s</code>, or a report is under <code>${K.freeze_fps} fps</code>. KLBF counts its own <code>freezes_over_200ms</code>.`),
      card("scale", "amber", "4 · Is the run fair?", "Short or patchy runs get thrown out, not shown.", "",
        `Valid if ≥ <code>${K.min_samples}</code> fps reports and ≥ <code>60%</code> time coverage. First run of a new build is never compared (cold shaders). KLBF: only <code>CERTIFIED</code>. Hydra: ≥ <code>300</code> frames; its 1% low ≈ <code>1000 / p99_ms</code> (labelled).`),
      card("flag", "pink", "5 · Built-in benchmarks", "Same road, same weather, every time, so runs compare fairly.", "",
        "<b>KLBF BM-v1</b>: <code>KLBF_BENCH=bm-v1</code>, fixed 5:00 scene from save slot 1, input locked → JSON. <b>Hydra</b>: <code>VICTORY_BENCH_WORLD_S</code> → <code>BENCH_RESULT</code>, or <code>BENCH_TIMEOUT</code> if the world never loads."),
      card("trophy", "amber", "6 · Leaderboard order", "Smooth beats fast-but-stuttery.",
        '<div class="pt-formula">score = 0.7 × avg + 0.3 × 1% low − 2 × freezes/min</div><div class="pt-ex">14.2 avg, 6.8 low, 6 freezes in 5 min → 9.9 + 2.0 − 2.4 = <b>9.6</b></div>',
        "Your measured runs come first, ordered by score (benchmarks beat play sessions); then by stage, then by PortWatch-verified fps."),
      card("medal", "green", "7 · Status badges", "Like a report card for each runtime on your PC.",
        `<div class="pt-bd"><span class="pt-pill plays">Plays</span>bench ≥ ${K.plays_fps} fps, or a 10+ min session at ≥ ${K.plays_fps}</div><div class="pt-bd"><span class="pt-pill ingame">In game</span>reached gameplay (fps seen)</div><div class="pt-bd"><span class="pt-pill starts">Starts</span>launched, but no fps lines</div><div class="pt-bd"><span class="pt-pill crash">Crashes</span>last 3 starts crashed</div>`, ""),
      card("chip", "blue", "8 · VRAM & RAM", "How full the GPU's and the PC's memory \"backpacks\" got.", "",
        "Sampled every 2 s while the game runs; the session keeps its peak. VRAM via <code>nvidia-smi</code> (NVIDIA only; skipped while Low-overhead game mode is on). RAM via Windows <code>GlobalMemoryStatusEx</code>."),
      card("stairs", "pink", "9 · Stages & \"1:1\"", "Six checkpoints. A stage fills only when someone proves it.",
        '<div class="pt-mini-lad"><i class="pt-b-you"></i><i class="pt-b-you"></i><i class="pt-b-you"></i><i class="pt-b-community"></i><i class="pt-b-claim"></i><i></i></div>',
        `1 Boots · 2 Menus · 3 In world · 4 ≥ 20 fps · 5 ≥ ${K.console_fps} fps for 10 min · 6 <b>1:1</b> = the console's ${K.console_fps} fps target held, also on a first run with an empty shader cache, picture, story and stability ≥ 95% on PortWatch (ViceDeck's rule). Frame-generated fps never fills an fps stage. Every proof shows its date; older than ${STALE_DAYS} days is flagged. Colour = best evidence: green &gt; blue &gt; dashed.`, "stages"),
    ];
    return `<div class="pt-dh"><div><span class="pt-kicker">Port Tracker</span><h2>How is it <span class="pt-va">calculated?</span></h2>
        <div class="pt-dsub">Big line = the simple version. Small line = exactly what the code does (app/benchmark.py, app/runtime_bench.py, app/port_tracker.py).</div></div><button class="pt-x" data-pt-close>✕</button></div>
      <div class="pt-mg">${cards.join("")}</div>
      <div class="pt-honest">${icon("eye", "red")}<div><div class="pt-ct">What we can't measure yet</div><div class="pt-eli">AMD VRAM · whether frame generation was on in your own runs · first-run (empty shader cache) results · runtimes that print no fps (shown as "Starts", never guessed) · input lag · whether missions finish. These stay blank until there's proof.</div></div></div>`;
  }

  /* ------------------------------------------------------------------ layers + wiring */

  function showLayer(html, cls) {
    closeLayer();
    const wrap = document.createElement("div");
    wrap.className = "pt-layer";
    wrap.id = "ptLayer";
    wrap.innerHTML = `<div class="pt-scrim" data-pt-close></div><div class="pt-panel ${cls}" role="dialog" aria-modal="true">${html}</div>`;
    document.body.appendChild(wrap);
    wrap.querySelector(".pt-focus")?.scrollIntoView({ block: "center" });
  }
  function closeLayer() { $("ptLayer")?.remove(); }

  async function load(refresh = false) {
    if (typeof api !== "function") return;
    const pages = typeof PAGES_MODE !== "undefined" && PAGES_MODE;
    const r = pages ? null : await api("/api/port-tracker", "POST", { refresh });
    if (r && r.ok) {
      DATA = r;
    } else {
      const stale = r && /HTTP 404|Unknown|not found/i.test(String(r.error || ""));
      const why = pages ? "This is the web preview, so it can't read your own runs."
        : stale ? "Restart ViceDeck to see your own runs here: the ViceDeck that is running is older than this tab."
          : `ViceDeck's local service didn't answer (${r?.error || "no reply"}), so your own runs can't be shown.`;
      const snap = await loadSnapshot();
      DATA = snap && snap.efforts ? offlineData(snap, why) : { ok: false, error: `${why} The PortWatch snapshot could not be loaded either.` };
    }
    render();
    clearTimeout(pollTimer);
    if (DATA.community?.refreshing) pollTimer = setTimeout(() => load(false), 4000);
  }

  document.addEventListener("click", (ev) => {
    const t = ev.target;
    if (t.closest?.('.nav-item[data-tab="tracker"]')) return load(false);
    if (!t.closest) return;
    if (t.closest("#ptRefreshBtn")) return load(true);
    if (t.closest("[data-pt-close]")) return closeLayer();
    const calc = t.closest("[data-pt-calc]");
    if (calc) return showLayer(calcBody(calc.dataset.ptCalc), "pt-modal");
    const learn = t.closest("[data-pt-learn]");
    if (learn) return showLayer(`<div class="pt-dh"><div><span class="pt-kicker">Port Tracker › Learn</span><h2>Why is porting <span class="pt-va">hard?</span></h2></div><button class="pt-x" data-pt-close>✕</button></div>${learnCards(learn.dataset.ptLearn)}`, "pt-drawer");
    const sg = t.closest("[data-pt-stage]");
    if (sg) { const i = Number(sg.dataset.ptStage); OPEN_STAGE = OPEN_STAGE === i ? null : i; return render(); }
    if (t.closest("[data-pt-stage-close]") || (OPEN_STAGE !== null && t.closest("#ptRoot") && !t.closest(".pt-fly"))) { OPEN_STAGE = null; render(); if (!t.closest("[data-pt-bubble],[data-pt-rig],[data-pt-row],[data-pt-filter],[data-pt-calc]")) return; }
    const bub = t.closest("[data-pt-bubble]");
    if (bub) return showLayer(bubbleBody(bub.dataset.ptBubble), "pt-pop");
    if (t.closest("[data-pt-rig]")) return showLayer(rigBody(), "pt-pop");
    if (t.closest("[data-pt-getvd]")) {
      const top = $("pagesDownloadTopBtn");
      if (top) top.click(); else window.open("https://github.com/KenJoto2/ViceDeck/releases/latest", "_blank", "noopener");
      return;
    }
    if (t.closest("[data-pt-bench]")) {
      closeLayer();
      if (typeof switchTab === "function") switchTab("settings");
      if (typeof switchSettingsSubTab === "function") switchSettingsSubTab("workspace");
      setTimeout(() => $("benchCard")?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
      return;
    }
    const f = t.closest("[data-pt-filter]");
    if (f) { FILTER = f.dataset.ptFilter; return render(); }
    const row = t.closest("[data-pt-row]");
    if (row) return openDrawer(Number(row.dataset.ptRow));
  });
  document.addEventListener("change", (ev) => {
    const sel = ev.target.closest?.("[data-pt-rigset]");
    if (!sel) return;
    const k = sel.dataset.ptRigset;
    RIG_SET = { ...RIG_SET, [k]: k === "brand" ? sel.value || undefined : Number(sel.value) || undefined };
    const panel = document.querySelector("#ptLayer .pt-panel");
    if (panel) panel.innerHTML = rigBody();
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { closeLayer(); if (OPEN_STAGE !== null) { OPEN_STAGE = null; render(); } } });
  window.addEventListener("hashchange", () => { if (location.hash === "#tracker") load(false); });
  if (location.hash === "#tracker") setTimeout(() => load(false), 600);
  window.ViceDeckPortTracker = { load, openCalc: () => showLayer(calcBody(""), "pt-modal"), openRig: () => showLayer(rigBody(), "pt-pop") };
})();
