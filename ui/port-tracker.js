/* ViceDeck Port Tracker: how close each runtime is to 1:1 with the console, with every number tagged by who measured it.
 * Server: app/port_tracker.py + /api/port-tracker in app/server.py. Design: /mnt/project-files/port-tracker-design. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let DATA = null;
  let FILTER = "all";
  let pollTimer = null;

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
  const icon = (k, g) => `<div class="pt-ico" style="background:${G[g]}"><svg viewBox="0 0 26 26" width="24" height="24" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[k]}</svg></div>`;


  /* ------------------------------------------------------------------ offline (web preview / server unreachable)
   * Same rules as app/port_tracker.py, community side only: claims never fill a stage, removed repos never count. */
  const STAGES = [["boots", "Boots", "The runtime starts the game without crashing at once."], ["menu", "Menus", "The game reaches its menus."],
    ["world", "In world", "The open world is on screen."], ["fps20", "20+ fps", "20 fps or more on average in a fair run."],
    ["fps30", "30 fps, 10 min", "30 fps for 10+ minutes."], ["parity", "1:1", "Console frame rate held, picture matches, story finishable, no crashes."]];
  const n = (x) => (typeof x === "number" ? x : Number(x) || 0);
  function feedPass(id, e) {
    const fps = n(e.fps), stab = e.stability;
    return { boots: n(e.boots) >= 1, menu: n(e.menu) >= 1, world: n(e.world) >= 1, fps20: fps >= 20 && n(e.playable) >= 1,
      fps30: fps >= 30 && stab !== null && stab >= 0.9, parity: fps >= 30 && Math.min(n(e.story), n(e.render), n(stab)) >= 0.95 }[id];
  }
  function offlineData(snap, why) {
    const eff = (snap.efforts || []).filter((e) => !e.removed);
    const stages = STAGES.map(([id, label, need], i) => {
      for (const tier of ["community", "claim"]) {
        const hits = eff.filter((e) => (e.verified ? "community" : "claim") === tier && feedPass(id, e));
        if (hits.length) { const top = hits.sort((a, b) => n(b.fps) - n(a.fps))[0]; return { id, n: i + 1, label, need, tier, proof: `${top.name || top.repo}${top.fps ? ` · ${top.fps} fps` : ""}` }; }
      }
      return { id, n: i + 1, label, need, tier: "none", proof: "" };
    });
    let current = 0;
    for (const s of stages) { if (s.tier === "community") current = s.n; else break; }
    const stageOf = (e) => { let k = 0; for (const [id] of STAGES) { if (e.verified && feedPass(id, e)) k += 1; else break; } return k; };
    const board = eff.filter((e) => e.fps || e.boots).map((e) => ({ kind: "community", runtime_id: "", name: e.name || e.repo, family: "", vendor: (e.gpu || []).join("/"),
      upstream: e.repo || "", verdict: "untested", verdict_label: "Run ViceDeck to test", verdict_why: "Your own results appear when ViceDeck runs on your PC.",
      you: null, community: e, stage: stageOf(e), reads_settings: null }))
      .sort((a, b) => b.stage - a.stage || (b.community.verified - a.community.verified) || n(b.community.fps) - n(a.community.fps));
    return { ok: true, offline: true, offline_why: why, ladder: { stages, current, total: 6, current_label: current ? stages[current - 1].label : "Not started" },
      pc: { offline: true, notes: [] }, board, community: { updated: snap.updated, fetched_at: snap.saved_at, source: "snapshot", count: (snap.efforts || []).length } };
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
    root.innerHTML = `${ladderCard()}${pcCard()}${boardCard()}`;
  }

  function ladderCard() {
    const L = DATA.ladder;
    const seg = (s) => `<div class="pt-step" title="${h(s.need)}"><div class="pt-bar pt-b-${s.tier}"></div>
      <div class="pt-lb">${s.n} · ${h(s.label)}</div><div class="pt-st">${s.tier === "none" ? "not proven yet" : `${s.tier === "you" ? "✓ you" : s.tier === "community" ? "PortWatch" : "claimed"}: ${h(s.proof)}`}</div></div>`;
    return `<div class="pt-card pt-ladder">
      <div class="pt-ch"><h3>Overall port progress</h3><button class="pt-link" data-pt-calc="stages">What do these stages mean? ›</button></div>
      <div class="pt-stage-row"><div class="pt-big"><span class="pt-sunset">Stage ${L.current}</span> <small>of ${L.total} · "${h(L.current_label)}"</small></div>
        ${chip("claim", "No % score: stages are pass/fail checkpoints")}</div>
      <div class="pt-steps">${L.stages.map(seg).join("")}</div>
      <p class="pt-foot">Solid green = proven on this PC · striped blue = verified by PortWatch · dashed amber = only a README or forum claim</p></div>`;
  }

  function pcCard() {
    const P = DATA.pc;
    if (P.offline) {
      return `<div class="pt-card pt-pc"><div class="pt-ch"><h3>Your PC</h3>${chip("none", "Needs ViceDeck on your PC")}</div>
        <p class="pt-note">${h(DATA.offline_why || "")}</p>
        <p class="pt-note">When ViceDeck runs on your PC, this card shows your last session's fps, VRAM and RAM peaks, and each runtime gets your own status badge and measured fps next to PortWatch's.</p>
        <p class="pt-foot">Everything else on this page comes from the PortWatch snapshot shipped with ViceDeck.</p></div>`;
    }
    const last = P.last || {};
    const vt = P.vram_total_mb;
    const rt = P.ram_total_gb;
    const vp = last.vram_peak_mb;
    const rp = last.ram_peak_gb;
    const bar = (v, t) => {
      if (!v || !t) return '<div class="pt-mini"><span style="width:0"></span></div>';
      const pct = Math.min(100, (v / t) * 100);
      return `<div class="pt-mini"><span style="width:${pct}%;background:${pct > 92 ? "var(--accent-red)" : pct > 70 ? "var(--accent-amber)" : "var(--accent-green)"}"></span></div>`;
    };
    return `<div class="pt-card pt-pc">
      <div class="pt-ch"><h3>Your PC, last session</h3>${chip("you", "Measured")}</div>
      <div class="pt-meta">${h(P.gpu || "GPU not detected yet")}${last.runtime_name ? ` · ${h(last.runtime_name)} · ${Math.round((last.duration_s || 0) / 60)} min · ${h(last.when)}` : " · no sessions yet"}</div>
      <div class="pt-gauges">
        <div class="pt-gauge"><div class="pt-k">Avg fps</div><div class="pt-v">${fmt(last.avg_fps)}</div><div class="pt-s">1% low ${fmt(last.low1_fps)}</div></div>
        <div class="pt-gauge"><div class="pt-k">VRAM peak</div><div class="pt-v">${vp ? gb(vp) : "–"}<small>${vt ? ` / ${gb(vt)} GB` : ""}</small></div>${bar(vp, vt)}</div>
        <div class="pt-gauge"><div class="pt-k">RAM peak</div><div class="pt-v">${rp ? fmt(rp) : "–"}<small>${rt ? ` / ${fmt(rt, 0)} GB` : ""}</small></div>${bar(rp, rt)}</div>
      </div>
      ${(P.notes || []).map((n) => `<div class="pt-note">⚠ ${h(n)}</div>`).join("")}
      ${last.ended === "crash" ? `<div class="pt-note">Ended with a crash${last.crash ? `: ${h(last.crash)}` : ""}.</div>` : ""}
      <button class="pt-link" data-pt-learn="memory">Why does VRAM matter? ›</button></div>`;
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
      <div class="pt-ch"><h3>Runtime leaderboard</h3><div class="pt-filters">${f("all", "All")}${f("tested", "Tested here")}${f("nvidia", "NVIDIA")}${f("amd", "AMD")}</div></div>
      <table class="pt-table"><thead><tr><th>Runtime</th><th>Status here</th><th>Average fps (line = 30)</th><th>VRAM peak</th><th>Stage</th><th>Source</th><th></th></tr></thead>
      <tbody>${rows.map((r, i) => `<tr data-pt-row="${DATA.board.indexOf(r)}">
        <td class="pt-rn">${h(r.name)}<small>${h([r.upstream, r.family].filter(Boolean).join(" · ") || (r.kind === "community" ? (r.community?.private ? "Private build · PortWatch only" : "PortWatch only") : ""))}</small></td>
        <td><span class="pt-pill ${VERDICT[r.verdict] || "untested"}" title="${h(r.verdict_why)}">${h(r.verdict_label)}</span></td>
        <td>${fpsCell(r)}</td>
        <td>${r.you && r.you.vram_peak_mb ? `${gb(r.you.vram_peak_mb)} GB` : '<span class="pt-dim">–</span>'}</td>
        <td><span class="pt-stagen">${r.stage}<span class="pt-dim">/6</span></span></td>
        <td class="pt-src">${sourceCell(r)}</td>
        <td><button class="pt-link">Details ›</button></td></tr>`).join("") || `<tr><td colspan="7" class="pt-dim">Nothing matches this filter.</td></tr>`}</tbody></table>
      <div class="pt-foot">${C.count ? `${C.source === "snapshot" ? "PortWatch snapshot shipped with ViceDeck" : "PortWatch live feed"}: ${C.count} efforts, data from ${h((C.updated || "").replace("T", " ").slice(0, 16))} UTC.` : "PortWatch feed not loaded yet."}
        ${C.refreshing ? " Refreshing…" : ""}${C.error ? ` Live refresh failed (${h(C.error.slice(0, 80))}), so the newest copy we have is shown.` : ""}
        Your numbers come from your own sessions and benchmarks on this GPU.</div></div>`;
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
        `1 Boots · 2 Menus · 3 In world · 4 ≥ 20 fps · 5 ≥ ${K.console_fps} fps for 10 min · 6 <b>1:1</b> = the console's ${K.console_fps} fps target held, picture, story and stability ≥ 95% on PortWatch. Colour = best evidence: green &gt; blue &gt; dashed.`, "stages"),
    ];
    return `<div class="pt-dh"><div><span class="pt-kicker">Port Tracker</span><h2>How is it <span class="pt-va">calculated?</span></h2>
        <div class="pt-dsub">Big line = the simple version. Small line = exactly what the code does (app/benchmark.py, app/runtime_bench.py, app/port_tracker.py).</div></div><button class="pt-x" data-pt-close>✕</button></div>
      <div class="pt-mg">${cards.join("")}</div>
      <div class="pt-honest">${icon("eye", "red")}<div><div class="pt-ct">What we can't measure yet</div><div class="pt-eli">AMD VRAM · runtimes that print no fps (shown as "Starts", never guessed) · input lag · whether missions finish. These stay blank until there's proof.</div></div></div>`;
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
    const f = t.closest("[data-pt-filter]");
    if (f) { FILTER = f.dataset.ptFilter; return render(); }
    const row = t.closest("[data-pt-row]");
    if (row) return openDrawer(Number(row.dataset.ptRow));
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") closeLayer(); });
  window.addEventListener("hashchange", () => { if (location.hash === "#tracker") load(false); });
  if (location.hash === "#tracker") setTimeout(() => load(false), 600);
  window.ViceDeckPortTracker = { load, openCalc: () => showLayer(calcBody(""), "pt-modal") };
})();
