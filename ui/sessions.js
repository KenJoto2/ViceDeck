/* ViceDeck Home game card, launch timeline, session history and runtime builds (Phase 5).
 * Server: app/session_flow.py, app/runtime_versions.py, /api/sessions/*, /api/runtime/builds* in app/server.py.
 * Reads STATE.play_ready, STATE.launch_timeline, STATE.last_session (snapshot). Additive: app.js calls render(). */
(function () {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toast = (m) => (typeof showToast === "function" ? showToast(m) : console.log(m));
  const ICON = { done: "✓", active: "…", pending: "·", skipped: "–", failed: "✕" };
  const dur = (s) => { s = Number(s || 0); const m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : m ? `${m} min` : `${s} s`; };

  function timelineHtml(tl) {
    if (!tl || !Array.isArray(tl.steps)) return "";
    return `<ol class="launch-timeline">${tl.steps.map((s) => `<li class="lt-step lt-${h(s.state)}" title="${h(s.detail || "")}">
      <span class="lt-ico" aria-hidden="true">${ICON[s.state] || "·"}</span><span class="lt-label">${h(s.label)}</span>
      ${s.detail ? `<span class="lt-detail">${h(s.detail)}</span>` : ""}</li>`).join("")}</ol>`;
  }

  function lastSessionHtml(ls) {
    if (!ls) return `<div class="hgc-last muted">No sessions yet. Your last play shows here with its fps and how it ended.</div>`;
    const fps = ls.avg_fps ? `${Math.round(ls.avg_fps)} fps avg` : "no fps reported";
    const end = ls.ended === "crash" ? `<span class="news-tag risk-tag">crashed${ls.crash ? `: ${h(ls.crash)}` : ""}</span>` : `<span class="news-tag">ended normally</span>`;
    const mode = ls.launch?.mode === "native" ? "runtime's own settings" : (ls.launch?.preset || "custom preset");
    return `<div class="hgc-last">Last played ${h(ls.when)} · ${h(dur(ls.duration_s))} · ${h(ls.runtime_name)} (${h(mode)}) · ${h(fps)}${ls.cold_cache ? " (first run, shaders compiling)" : ""} ${end}</div>`;
  }

  function render() {
    const box = byId("homeGameCard");
    if (!box || typeof STATE === "undefined" || !STATE) return;
    const pr = STATE.play_ready;
    const running = STATE.status === "RUNNING";
    const tl = STATE.launch_timeline;
    const rt = STATE.active_runtime_info || {};
    const mode = STATE.active_launch_mode === "native" ? "Runtime's own settings" : "Custom preset";
    let body = "";
    if (pr && !pr.ready) {
      body = `<div class="hgc-steps"><div class="hgc-steps-title">Before you can play:</div>${(pr.missing || []).map((m, i) =>
        `<button type="button" class="raised-btn raised-sm" data-hgc-step="${h(m.wizard_step || 1)}">${i + 1}. ${h(m.label)}</button>`).join("")}</div>`;
    } else if (running || (tl && !tl.done)) {
      body = timelineHtml(tl);
    } else {
      const ls = STATE.last_session;
      body = `${lastSessionHtml(ls)}${tl && tl.done && tl.exit_code ? timelineHtml(tl) : ""}
        <div class="hgc-actions">${ls ? `<button type="button" class="raised-btn raised-sm" data-hgc-replay="0" title="Same runtime, launch mode, preset and overrides as last time">↻ Launch same again</button>` : ""}
        <button type="button" class="raised-btn raised-xs" data-hgc-history>History</button></div>
        <div class="hgc-history hidden" id="hgcHistory"></div>`;
    }
    box.innerHTML = `<div class="hgc-head"><span class="hgc-rt">${h(String(rt.name || "No runtime").split(" (")[0])}</span>
      ${rt.id && window.vdCompatBadge ? window.vdCompatBadge(rt.id) : ""}<span class="gw-chip">${h(mode)}</span>${rt.release_tag ? `<span class="gw-chip">${h(rt.release_tag)}</span>` : ""}</div>${body}`;
  }

  async function showHistory() {
    const el = byId("hgcHistory");
    if (!el) return;
    if (!el.classList.contains("hidden")) { el.classList.add("hidden"); return; }
    const r = await api("/api/sessions/history", "POST", {});
    const rows = r?.sessions || [];
    el.innerHTML = rows.length ? rows.slice(0, 10).map((s, i) => `<div class="hgc-hrow">
        <span>${h(s.when)} · ${h(dur(s.duration_s))} · ${h(s.runtime_name)} · ${s.avg_fps ? `${Math.round(s.avg_fps)} fps` : "-- fps"} · ${s.ended === "crash" ? `crashed${s.crash ? `: ${h(s.crash)}` : ""}` : "ok"}</span>
        ${s.can_replay ? `<button type="button" class="raised-btn raised-xs" data-hgc-replay="${i}">Again</button>` : ""}</div>`).join("")
      : `<div class="muted">No sessions recorded yet.</div>`;
    el.classList.remove("hidden");
  }

  async function replay(i) {
    toast("Starting the same setup again...");
    const r = await api("/api/sessions/replay", "POST", { index: Number(i) });
    if (r?.state) { STATE = r.state; if (typeof renderAll === "function") renderAll(); }
    toast(r?.ok ? (r.message || "Launching...") : (r?.error || "Could not start it again."));
  }

  // ----- Runtime builds (Repositories card) ---------------------------------------------------
  async function toggleBuilds(rid, card) {
    let panel = card.querySelector(".rt-builds");
    if (panel) { panel.remove(); return; }
    panel = document.createElement("div");
    panel.className = "rt-builds";
    panel.innerHTML = `<div class="muted">Loading builds...</div>`;
    card.appendChild(panel);
    await fillBuilds(rid, panel);
  }

  async function fillBuilds(rid, panel, res) {
    const r = res || await api("/api/runtime/builds", "POST", { runtime_id: rid });
    if (!r?.ok) { panel.innerHTML = `<div class="muted">${h(r?.error || "Could not list builds.")}</div>`; return; }
    const rows = r.builds || [];
    panel.innerHTML = rows.length
      ? `<div class="rt-builds-head">Downloaded builds (the last ${Number(r.keep)} previous ones are kept)</div>${rows.map((b) => `<div class="rt-build-row">
          <span><strong>${h(b.tag || b.id)}</strong> · ${h(b.installed || "date unknown")} · ${Number(b.size_mb)} MB ${b.in_use ? `<span class="news-tag">IN USE</span>` : ""}</span>
          ${b.in_use ? "" : `<span><button class="raised-btn raised-xs" data-build-act="rollback" data-build-id="${h(b.id)}" data-build-rt="${h(rid)}">Use this build</button>
          <button class="raised-btn raised-xs" data-build-act="remove" data-build-id="${h(b.id)}" data-build-rt="${h(rid)}">Remove</button></span>`}</div>`).join("")}
          ${r.uses_release ? "" : `<div class="muted">This runtime currently plays from another folder (a local build or clone), so switching builds does not change what PLAY starts.</div>`}`
      : `<div class="muted">${h(r.note || "No downloaded builds yet.")}</div>`;
  }

  async function buildAction(btn) {
    const act = btn.dataset.buildAct, id = btn.dataset.buildId, rid = btn.dataset.buildRt;
    if (act === "remove" && !confirm(`Remove the kept build "${id}"? It is deleted from workspace/runtimes. The build in use is not touched.`)) return;
    btn.disabled = true;
    const r = await api("/api/runtime/builds/action", "POST", { runtime_id: rid, action: act, build_id: id });
    toast(r?.message || r?.error || "Done.");
    const panel = btn.closest(".rt-builds");
    if (panel && r?.builds) fillBuilds(rid, panel, r);
    if (r?.ok && act === "rollback" && typeof refreshState === "function") refreshState();
  }

  document.addEventListener("click", (e) => {
    const t = e.target;
    const step = t?.closest?.("[data-hgc-step]");
    if (step) { const n = Number(step.dataset.hgcStep || 1); if (window.VDGuide?.openWizard) window.VDGuide.openWizard(n); return; }
    const rep = t?.closest?.("[data-hgc-replay]");
    if (rep) { replay(rep.dataset.hgcReplay); return; }
    if (t?.closest?.("[data-hgc-history]")) { showHistory(); return; }
    const bb = t?.closest?.("[data-builds-rt]");
    if (bb) { toggleBuilds(bb.dataset.buildsRt, bb.closest(".rt-card")); return; }
    const ba = t?.closest?.("[data-build-act]");
    if (ba) buildAction(ba);
  });

  // Live updates: the timeline advances on its own event; a finished session refreshes the card.
  function hookEvents() {
    const es = window.VD_EVENTS;
    if (!es) { setTimeout(hookEvents, 1000); return; }
    es.addEventListener("launch_timeline", (ev) => { try { if (STATE) { STATE.launch_timeline = JSON.parse(ev.data); render(); } } catch (_) {} });
    es.addEventListener("session_history", () => { if (typeof refreshState === "function") refreshState(); });
  }
  hookEvents();

  // ----- Deep links: #settings/graphics, #dev/runtimes ... so Back works and the Guide can link to a page ------------
  const SUBS = { settings: "switchSettingsSubTab", dev: "switchDevSubTab", repositories: "switchRepoSubTab" };
  let applying = false;
  let curTab = "home";
  function setHash(tab, sub) {
    if (applying) return;
    const want = `#${tab}${sub ? `/${sub}` : ""}`;
    if (location.hash !== want) history.pushState(null, "", want);
  }
  function wrap(name, fn) {
    const orig = window[name];
    if (typeof orig !== "function" || orig._vdWrapped) return;
    const w = function (...a) { const r = orig.apply(this, a); try { fn(...a); } catch (_) {} return r; };
    w._vdWrapped = true;
    window[name] = w;
  }
  wrap("switchTab", (tab) => { curTab = tab; setHash(tab); });
  Object.entries(SUBS).forEach(([tab, fn]) => wrap(fn, (sub) => { if (curTab === tab) setHash(tab, sub); }));
  function applyHash() {
    const m = /^#([a-z]+)(?:\/([a-z0-9_-]+))?$/i.exec(location.hash || "");
    if (!m || !document.getElementById(`tab-${m[1]}`) || typeof window.switchTab !== "function") return;
    applying = true;
    try {
      window.switchTab(m[1]);
      if (m[2] && SUBS[m[1]] && typeof window[SUBS[m[1]]] === "function") window[SUBS[m[1]]](m[2]);
    } finally { applying = false; }
  }
  window.addEventListener("popstate", applyHash);
  window.addEventListener("hashchange", applyHash);
  setTimeout(applyHash, 1200); // after the first state load

  window.vdSessions = { render };
})();
