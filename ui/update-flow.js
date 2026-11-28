/* ViceDeck Restart-to-Update flow.
 *
 * Owns the update UI: the stateful topbar button, the Session-card line, the Home banner,
 * the confirm dialog and the staged progress modal (Download → Verify → Backup → Apply →
 * Restart → Health check). Loaded after app.js and uses its globals ($, esc, api, showToast,
 * STATE, PAGES_MODE, openRestartUpdateModal, checkLauncherUpdate, handleSessionExpired).
 *
 * Server contract (app/server.py): POST /api/launcher/self-update {async:true, restart:true},
 * GET /api/launcher/update-status, POST /api/launcher/update-status/ack, POST /api/launcher/rollback,
 * GET /api/health → {boot_id, version, update_phase}. The flow survives page reloads: the stage
 * lives in .update_status.json on the server and in sessionStorage here.
 */
(function () {
  "use strict";

  const STAGES = [
    { id: "download", label: "Download" },
    { id: "verify", label: "Verify" },
    { id: "backup", label: "Backup" },
    { id: "apply", label: "Apply" },
    { id: "restart", label: "Restart" },
    { id: "health", label: "Health check" },
  ];
  const PHASE_STAGE = { downloading: 0, verifying: 1, backup: 2, applying: 3, restarting: 4, health_check: 5 };
  const RESTART_TIMEOUT_MS = 75000;
  const HEALTH_TIMEOUT_MS = 60000;
  const PRE_RESTART_TIMEOUT_MS = 6 * 60000;
  const FLOW_KEY = "vd_update_flow";
  const LATER_KEY = "vd_update_later";
  const PRESERVED_DEFAULT = [
    "config.json (all settings)",
    "workspace/ (game files, mods, saves, clones, caches)",
    ".vicedeck.local.json (API keys, mesh secret)",
    "chat_store.json + approvals.json (chat & approvals history)",
    "logs/ and update_state.json",
  ];

  const S = {
    check: null,
    checking: false,
    checkError: "",
    payload: null,
    status: null,
    version: "",
    bootId: "",
    flow: null,
    lastState: "",
    timer: null,
    opener: null,
    confirmMode: "update",
  };

  // ---------- small helpers ----------
  const el = (id) => document.getElementById(id);
  const escH = (s) => (typeof esc === "function" ? esc(s) : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const toast = (m) => { try { showToast(m); } catch (_) {} };
  // Read the meta tag directly: this script's DOMContentLoaded handler can run before app.js sets PAGES_MODE.
  const isPages = () => (document.querySelector('meta[name="vicedeck-backend"]')?.content || "static") !== "live";
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const vlabel = (v) => (v ? (/^\d/.test(String(v)) ? `v${v}` : String(v)) : "");

  function store(kind, key, val) {
    try {
      const st = kind === "local" ? window.localStorage : window.sessionStorage;
      if (val === undefined) return st.getItem(key);
      if (val === null) st.removeItem(key); else st.setItem(key, val);
    } catch (_) {}
    return null;
  }
  function saveFlow() { store("session", FLOW_KEY, S.flow ? JSON.stringify(S.flow) : null); }
  function loadFlow() {
    try {
      const f = JSON.parse(store("session", FLOW_KEY) || "null");
      if (f && Date.now() - Number(f.startedAt || 0) < 15 * 60000) return f;
    } catch (_) {}
    store("session", FLOW_KEY, null);
    return null;
  }

  // Fetch without app.js's automatic reload-on-401: the flow decides when to reload.
  async function raw(path, method = "GET", body = null) {
    const opts = { method, credentials: "same-origin", cache: "no-store", headers: {} };
    if (method !== "GET") { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body ?? {}); }
    try {
      const res = await fetch(path, opts);
      let data = null;
      if ((res.headers.get("Content-Type") || "").includes("application/json")) {
        try { data = await res.json(); } catch (_) { data = null; }
      }
      return { status: res.status, data: data || {} };
    } catch (err) {
      return { status: 0, data: {}, error: err?.message || "offline" };
    }
  }

  function remoteVersion(c) {
    if (!c) return "";
    return String(c.remote_version || c.tag_name || c.remote_sha || "").replace(/^v(?=\d)/, "");
  }
  function channelLabel(c) {
    const ch = String(c?.channel || "branch");
    if (ch === "feed") return "Local feed";
    if (ch === "release") return "Stable releases";
    return `Branch ${c?.branch || "main"}`;
  }
  function changeLines(c) {
    if (!c) return [];
    const commits = Array.isArray(c.changelog) ? c.changelog.filter((x) => x && x.message) : [];
    if (commits.length && c.channel !== "feed") return commits.slice(0, 6).map((x) => ({ sha: x.sha || "", text: x.message }));
    const notes = String(c.release_notes || "").split(/\r?\n/).map((l) => l.replace(/^\s*(?:[-*+]|\d+\.)\s+/, "").replace(/^#+\s*/, "").trim()).filter(Boolean);
    if (notes.length) return notes.slice(0, 6).map((t) => ({ sha: "", text: t }));
    const files = Array.isArray(c.changed_files) ? c.changed_files : [];
    if (files.length) return files.slice(0, 6).map((f) => ({ sha: "", text: f, file: true }));
    return commits.slice(0, 6).map((x) => ({ sha: x.sha || "", text: x.message }));
  }
  function fileCount(c) {
    if (!c) return null;
    if (Number.isFinite(Number(c.files_changed)) && c.files_changed !== null) return Number(c.files_changed);
    return null;
  }

  // The offered version is the one that just failed to boot and was rolled back automatically.
  function knownBad() {
    const st = S.status || {};
    return st.phase === "rolled_back" && !!st.to_version && remoteVersion(S.check) === String(st.to_version).replace(/^v(?=\d)/, "");
  }

  // ---------- state ----------
  function computeState() {
    if (S.flow) return S.flow.stage >= 5 ? "health" : S.flow.stage >= 4 ? "restarting" : "updating";
    const st = S.status || {};
    if (S.payload?.in_progress) return st.phase === "restarting" || st.phase === "health_check" ? "restarting" : "updating";
    if (st.phase === "rolled_back" && !st.acknowledged) return "rolled_back";
    if (S.checking) return "checking";
    const c = S.check;
    if (c?.update_available) return "ready";
    if (!c) return S.checkError ? "error" : "idle";
    if (c.needs_upstream_config) return "unlinked";
    if (c.check_error) return "error";
    return "uptodate";
  }

  const TOP = {
    idle: { ico: "↻", label: "Updates", title: "Check for ViceDeck updates" },
    checking: { ico: "⟳", label: "Checking…", title: "Checking for ViceDeck updates…" },
    uptodate: { ico: "✓", label: "Up to date", title: "ViceDeck is up to date. Click to check again or change the update channel." },
    ready: { ico: "⬆", label: "Restart to Update", title: "A ViceDeck update is ready. Click to review and restart." },
    updating: { ico: "⟳", label: "Updating…", title: "Applying the ViceDeck update…" },
    restarting: { ico: "⟳", label: "Restarting…", title: "ViceDeck is restarting into the new version…" },
    health: { ico: "⟳", label: "Checking health…", title: "Confirming the new version is healthy…" },
    rolled_back: { ico: "⚠", label: "Rolled back", title: "The last update failed and was rolled back. Click for details." },
    unlinked: { ico: "↻", label: "Updates", title: "No update source linked yet. Click to link your ViceDeck repo or a local update feed." },
    error: { ico: "↻", label: "Check updates", title: "The last update check failed. Click for details." },
  };

  function announce(text) {
    const live = el("vduLive");
    if (live) live.textContent = text;
  }

  function renderTopbar(state) {
    const btn = el("restartUpdateBtn");
    if (!btn) return;
    const t = TOP[state] || TOP.idle;
    const ver = state === "ready" ? vlabel(remoteVersion(S.check)) : "";
    btn.classList.add("vdu-top");
    btn.classList.remove("has-update", "hot");
    btn.dataset.state = state;
    if (state === "ready" && knownBad()) btn.dataset.bad = "1"; else delete btn.dataset.bad;
    btn.innerHTML = `<span class="vdu-ico" aria-hidden="true">${t.ico}</span><span class="vdu-lbl">${escH(t.label)}</span>${ver ? `<span class="vdu-ver">${escH(ver)}</span>` : ""}`;
    let title = t.title;
    if (state === "error") title += ` (${S.check?.check_error || S.checkError || "offline"})`;
    if (btn.dataset.bad) title = `${vlabel(remoteVersion(S.check))} failed to start last time and was rolled back automatically. Click to try again.`;
    if (state === "uptodate" && S.version) title = `ViceDeck ${vlabel(S.version)} is up to date. Click to check again or change the update channel.`;
    btn.title = title;
    btn.setAttribute("aria-label", ver ? `${t.label}, ${ver} available` : t.label);
    btn.setAttribute("aria-haspopup", "dialog");
  }

  function renderSide(state) {
    const card = document.querySelector(".session-card");
    if (!card) return;
    let row = el("vduSide");
    if (!row) {
      row = document.createElement("div");
      row.id = "vduSide";
      row.className = "vdu-side";
      card.appendChild(row);
    }
    const st = S.status || {};
    const ver = vlabel(S.version);
    let html = "";
    if (state === "ready") {
      // Restart to Update lives only in the top bar (Campton, 28 Nov): just say it here.
      html = `<span class="vdu-side-txt"><span aria-hidden="true">⬆</span> ${escH(vlabel(remoteVersion(S.check)) || "Update")} ready · top bar</span>`;
    } else if (state === "updating" || state === "restarting" || state === "health") {
      html = `<span class="vdu-side-txt"><span class="vdu-spin" aria-hidden="true"></span> ${escH(TOP[state].label)}</span><button type="button" class="vdu-mini" data-vdu-act="progress">View</button>`;
    } else if (state === "rolled_back") {
      html = `<span class="vdu-side-txt vdu-warn"><span aria-hidden="true">⚠</span> Update rolled back</span><button type="button" class="vdu-mini" data-vdu-act="result">Details</button>`;
    } else if (S.payload?.rollback_available) {
      const mins = Math.max(1, Math.ceil((Number(st.rollback_until || 0) * 1000 - Date.now()) / 60000));
      html = `<span class="vdu-side-txt vdu-ok"><span aria-hidden="true">✓</span> Updated to ${escH(vlabel(st.to_version) || ver)}</span><button type="button" class="vdu-mini" data-vdu-act="rollback" title="Roll back available for ${mins} more min">Roll back</button>`;
    } else if (state === "uptodate") {
      html = `<span class="vdu-side-txt vdu-ok"><span aria-hidden="true">✓</span> Up to date${ver ? ` · ${escH(ver)}` : ""}</span>`;
    } else if (state === "checking") {
      html = `<span class="vdu-side-txt"><span class="vdu-spin" aria-hidden="true"></span> Checking for updates…</span>`;
    } else {
      html = `<span class="vdu-side-txt">${ver ? escH(ver) + " · " : ""}${state === "error" ? "update check failed" : "updates not linked"}</span><button type="button" class="vdu-mini" data-vdu-act="modal">${state === "error" ? "Retry" : "Set up"}</button>`;
    }
    row.innerHTML = html;
  }

  function renderBanner(state) {
    const home = el("tab-home");
    if (!home) return;
    let b = el("vduBanner");
    if (!b) {
      b = document.createElement("div");
      b.id = "vduBanner";
      b.className = "vdu-banner hidden";
      b.setAttribute("role", "region");
      b.setAttribute("aria-label", "ViceDeck update");
      home.insertBefore(b, home.firstChild);
    }
    const st = S.status || {};
    const c = S.check;
    let html = "";
    let kind = "";
    // No "update ready" banner on Home: the top-bar button is the one place to restart.
    if (state === "rolled_back") {
      kind = "warn";
      html = `
        <div class="vdu-banner-main">
          <div class="vdu-banner-title"><span class="vdu-badge vdu-badge-warn">ROLLED BACK</span><strong>The update to ${escH(vlabel(st.to_version) || "the new version")} failed — you're back on ${escH(vlabel(st.running_version || S.version) || "the previous version")}</strong></div>
          <div class="vdu-banner-sub">${escH(st.message || "The new version failed its startup health check and was restored automatically.")}</div>
          ${st.error ? `<div class="vdu-banner-sub muted">${escH(st.error)}</div>` : ""}
        </div>
        <div class="vdu-banner-actions">
          <button type="button" class="raised-btn raised-sm" data-vdu-act="result">Details</button>
          <button type="button" class="raised-btn raised-sm" data-vdu-act="ack">Dismiss</button>
        </div>`;
    } else if (st.phase === "done" && !st.acknowledged && ["success", "reverted"].includes(st.result) && !S.flow) {
      kind = "ok";
      const rb = S.payload?.rollback_available && st.result === "success";
      html = `
        <div class="vdu-banner-main">
          <div class="vdu-banner-title"><span class="vdu-badge vdu-badge-ok">${st.result === "success" ? "UPDATED" : "ROLLED BACK"}</span><strong>${escH(st.message || (st.result === "success" ? `Updated to ${vlabel(st.to_version)}` : "Rolled back"))}</strong></div>
          ${st.files_count ? `<div class="vdu-banner-sub">${Number(st.files_count)} file(s) replaced · your config, workspace, secrets and chat were kept.</div>` : ""}
        </div>
        <div class="vdu-banner-actions">
          ${rb ? `<button type="button" class="raised-btn raised-stop-sm" data-vdu-act="rollback">↺ Roll back</button>` : ""}
          <button type="button" class="raised-btn raised-sm" data-vdu-act="ack">Dismiss</button>
        </div>`;
    } else if (st.phase === "failed" && !st.acknowledged && !S.flow) {
      kind = "warn";
      html = `
        <div class="vdu-banner-main">
          <div class="vdu-banner-title"><span class="vdu-badge vdu-badge-warn">UPDATE FAILED</span><strong>The last update did not complete</strong></div>
          <div class="vdu-banner-sub">${escH(st.error || "Unknown error.")}</div>
        </div>
        <div class="vdu-banner-actions">
          <button type="button" class="raised-btn raised-sm" data-vdu-act="modal">Update settings</button>
          <button type="button" class="raised-btn raised-sm" data-vdu-act="ack">Dismiss</button>
        </div>`;
    }
    b.className = `vdu-banner${kind ? ` vdu-banner-${kind}` : " hidden"}`;
    b.innerHTML = html;
  }

  function renderAll() {
    const state = computeState();
    renderTopbar(state);
    renderSide(state);
    renderBanner(state);
    const old = el("autoUpdateBanner");
    if (old) old.classList.add("hidden");
    if (state !== S.lastState) {
      if (S.lastState) {
        const msg = { ready: `ViceDeck update ${vlabel(remoteVersion(S.check))} is ready. Use Restart to Update.`, uptodate: "ViceDeck is up to date.", rolled_back: "The last update failed and was rolled back.", updating: "Updating ViceDeck.", restarting: "ViceDeck is restarting.", health: "Checking the new version's health." }[state];
        if (msg) announce(msg);
      }
      S.lastState = state;
    }
  }

  // ---------- server status ----------
  async function refreshStatus() {
    if (isPages()) return null;
    const r = await raw("/api/launcher/update-status");
    if (r.status === 200 && r.data?.ok) {
      S.payload = r.data;
      S.status = r.data.status || {};
      S.version = r.data.version || S.version;
      S.bootId = r.data.boot_id || S.bootId;
      return r.data;
    }
    if (r.status === 401 && !S.flow) {
      try { handleSessionExpired(); } catch (_) {}
    }
    return null;
  }

  async function ack() {
    if (!isPages()) await raw("/api/launcher/update-status/ack", "POST", {});
    if (S.status) S.status.acknowledged = true;
    renderAll();
  }

  // ---------- modals ----------
  function ensureModals() {
    if (el("vduConfirm")) return;
    const wrap = document.createElement("div");
    wrap.innerHTML = `
      <div class="modal hidden vdu-modal" id="vduConfirm" role="dialog" aria-modal="true" aria-labelledby="vduConfirmTitle">
        <div class="modal-card grey-card vdu-card">
          <div class="card-head"><span id="vduConfirmTitle">RESTART TO UPDATE</span><button type="button" class="win-ctl" data-vdu-act="close-confirm" aria-label="Close">✕</button></div>
          <div class="modal-body">
            <div class="vdu-vline" id="vduConfirmVersion"></div>
            <div class="vdu-blocked hidden" id="vduConfirmBlocked" role="alert"></div>
            <div class="vdu-keep-head" id="vduConfirmKeepHead">Kept exactly as they are:</div>
            <ul class="vdu-keep" id="vduConfirmKeep"></ul>
            <div class="muted vdu-note" id="vduConfirmNote"></div>
          </div>
          <div class="modal-foot">
            <button type="button" class="raised-btn raised-sm" data-vdu-act="close-confirm">Cancel</button>
            <button type="button" class="raised-btn raised-play-sm vdu-go" id="vduConfirmGo">Restart to Update</button>
          </div>
        </div>
      </div>
      <div class="modal hidden vdu-modal" id="vduProgress" role="dialog" aria-modal="true" aria-labelledby="vduProgTitle">
        <div class="modal-card grey-card vdu-card">
          <div class="card-head"><span id="vduProgTitle">UPDATING VICEDECK</span><button type="button" class="win-ctl" data-vdu-act="close-progress" aria-label="Hide">✕</button></div>
          <div class="modal-body">
            <ol class="vdu-stages" id="vduStages">${STAGES.map((s, i) => `<li data-stage="${i}" data-state="pending"><span class="vdu-st-ico" aria-hidden="true"></span><span class="vdu-st-lbl">${s.label}</span><span class="vdu-st-detail"></span></li>`).join("")}</ol>
            <div class="vdu-prog-msg" id="vduProgMsg" role="status" aria-live="polite"></div>
            <div class="vdu-result hidden" id="vduResult"></div>
            <div class="muted vdu-elapsed" id="vduElapsed"></div>
          </div>
          <div class="modal-foot">
            <button type="button" class="raised-btn raised-stop-sm hidden" id="vduRollbackBtn" data-vdu-act="rollback">↺ Roll back</button>
            <button type="button" class="raised-btn raised-sm hidden" id="vduWaitBtn" data-vdu-act="keep-waiting">Keep waiting</button>
            <button type="button" class="raised-btn raised-sm hidden" id="vduRetryBtn" data-vdu-act="retry">Retry</button>
            <button type="button" class="raised-btn raised-play-sm" id="vduProgClose" data-vdu-act="close-progress">Hide</button>
          </div>
        </div>
      </div>
      <div id="vduLive" class="vdu-sr" role="status" aria-live="polite"></div>`;
    while (wrap.firstChild) document.body.appendChild(wrap.firstChild);
    el("vduConfirmGo").addEventListener("click", onConfirmGo);
  }

  function openModal(id, focusId) {
    const m = el(id);
    if (!m) return;
    if (m.classList.contains("hidden")) S.opener = document.activeElement;
    m.classList.remove("hidden");
    setTimeout(() => { const f = el(focusId) || m.querySelector("button:not(.hidden)"); f?.focus(); }, 0);
  }
  function closeModal(id) {
    const m = el(id);
    if (!m || m.classList.contains("hidden")) return;
    m.classList.add("hidden");
    const back = S.opener && document.contains(S.opener) ? S.opener : el("restartUpdateBtn");
    try { back?.focus(); } catch (_) {}
  }

  function openConfirm(mode = "update", opts = {}) {
    ensureModals();
    S.confirmMode = mode;
    S.confirmOpts = opts;
    const c = S.check;
    const blockers = S.payload?.blockers || {};
    const status = String(STATE?.status || "");
    const busy = blockers.any || status === "RUNNING" || status === "BUILDING" || !!opts.blocked;
    const preserved = (S.payload?.preserved && S.payload.preserved.length ? S.payload.preserved : PRESERVED_DEFAULT);
    el("vduConfirmKeep").innerHTML = preserved.map((p) => `<li><span aria-hidden="true">✓</span> ${escH(p)}</li>`).join("");
    const bl = el("vduConfirmBlocked");
    if (busy) {
      const what = blockers.game || status === "RUNNING" ? "A game session is running" : `A ${blockers.job_kind || "build"} job is running`;
      bl.innerHTML = `<strong>${escH(what)}.</strong> ${escH(opts.blockedMsg || "ViceDeck won't update underneath it. Continue to stop it first, or cancel and finish your session.")}`;
      bl.classList.remove("hidden");
    } else bl.classList.add("hidden");
    const go = el("vduConfirmGo");
    if (mode === "rollback") {
      const st = S.status || {};
      el("vduConfirmTitle").textContent = "ROLL BACK UPDATE";
      el("vduConfirmVersion").innerHTML = `${escH(vlabel(S.version) || "Current version")} <span aria-hidden="true">→</span> <strong>${escH(vlabel(st.from_version) || "previous version")}</strong>`;
      el("vduConfirmNote").textContent = "ViceDeck restores the files it backed up before the last update and restarts.";
      go.textContent = busy ? "Stop & Roll back" : "Roll back & Restart";
      go.classList.remove("vdu-go");
    } else {
      const rv = remoteVersion(c);
      const n = fileCount(c);
      el("vduConfirmTitle").textContent = "RESTART TO UPDATE";
      el("vduConfirmVersion").innerHTML = `${escH(vlabel(S.version) || "Installed")} <span aria-hidden="true">→</span> <strong>${escH(vlabel(rv) || "latest")}</strong> <span class="muted">· ${escH(channelLabel(c))}${n !== null ? ` · ${n} file${n === 1 ? "" : "s"}` : ""}</span>`;
      el("vduConfirmNote").textContent = "Replaced files are backed up first. If the new version fails to start, the previous one is restored automatically, and you can roll back yourself for 10 minutes after updating.";
      go.textContent = busy ? "Stop & Restart to Update" : "Restart to Update";
      go.classList.add("vdu-go");
    }
    S.confirmStopFirst = busy;
    openModal("vduConfirm", "vduConfirmGo");
  }

  function onConfirmGo() {
    closeModal("vduConfirm");
    const opts = { ...(S.confirmOpts || {}), stopFirst: !!S.confirmStopFirst };
    if (S.confirmMode === "rollback") startRollback(opts);
    else startUpdate(opts);
  }

  function openProgress(title) {
    ensureModals();
    el("vduProgTitle").textContent = title;
    el("vduResult").classList.add("hidden");
    el("vduResult").innerHTML = "";
    ["vduRollbackBtn", "vduWaitBtn", "vduRetryBtn"].forEach((id) => el(id).classList.add("hidden"));
    el("vduProgClose").textContent = "Hide";
    openModal("vduProgress", "vduProgClose");
  }

  function setStages(activeIdx, opts = {}) {
    const list = el("vduStages");
    if (!list) return;
    const skipped = new Set(opts.skipped || []);
    list.querySelectorAll("li").forEach((li) => {
      const i = Number(li.dataset.stage);
      let state = "pending";
      if (skipped.has(i)) state = "skipped";
      else if (i < activeIdx) state = "done";
      else if (i === activeIdx) state = opts.failed ? "failed" : opts.allDone ? "done" : "active";
      li.dataset.state = state;
      li.setAttribute("aria-current", state === "active" ? "step" : "false");
    });
  }
  function setStageDetail(idx, text) {
    const li = el("vduStages")?.querySelector(`li[data-stage="${idx}"] .vdu-st-detail`);
    if (li) li.textContent = text || "";
  }
  function progMsg(text) { const m = el("vduProgMsg"); if (m) m.textContent = text || ""; }
  function showResult(html, tone) {
    const r = el("vduResult");
    if (!r) return;
    r.className = `vdu-result vdu-result-${tone || "ok"}`;
    r.innerHTML = html;
  }
  function tickElapsed() {
    const e = el("vduElapsed");
    if (!e) return;
    if (!S.flow) { e.textContent = ""; return; }
    e.textContent = `Elapsed ${Math.round((Date.now() - S.flow.startedAt) / 1000)} s`;
  }

  // ---------- the flow ----------
  function stopTimer() { if (S.timer) { clearTimeout(S.timer); S.timer = null; } }
  function later(fn, ms) { stopTimer(); S.timer = setTimeout(fn, ms); }

  function skippedFor(kind) {
    if (kind === "rollback") return [0, 1];
    if (kind === "restart") return [0, 1, 2, 3];
    return [];
  }

  async function startUpdate(opts = {}) {
    if (S.flow) { openProgress("UPDATING VICEDECK"); return; }
    if (isPages()) return simulatePages();
    const h = await raw("/api/health");
    S.flow = { kind: "update", startedAt: Date.now(), bootBefore: h.data?.boot_id || S.bootId, from: h.data?.version || S.version, stage: 0 };
    saveFlow();
    openProgress("UPDATING VICEDECK");
    setStages(0);
    progMsg("Starting the update…");
    renderAll();
    const body = { async: true, restart: true, stop_first: !!opts.stopFirst, channel: opts.channel ?? (S.check?.channel === "feed" ? "" : S.check?.channel || ""), upstream: opts.upstream ?? "", local_changes: opts.localChanges || "" };
    const r = await raw("/api/launcher/self-update", "POST", body);
    await afterStart(r, opts, "update");
  }

  async function startRollback(opts = {}) {
    if (S.flow) { openProgress("ROLLING BACK"); return; }
    if (isPages()) { toast("Preview: rollback is simulated — run ViceDeck locally to roll back real updates."); return; }
    const h = await raw("/api/health");
    S.flow = { kind: "rollback", startedAt: Date.now(), bootBefore: h.data?.boot_id || S.bootId, from: h.data?.version || S.version, stage: 3 };
    saveFlow();
    openProgress("ROLLING BACK");
    setStages(2, { skipped: skippedFor("rollback") });
    progMsg("Restoring the previous version from its backup…");
    renderAll();
    const r = await raw("/api/launcher/rollback", "POST", { async: true, restart: true, stop_first: !!opts.stopFirst });
    await afterStart(r, opts, "rollback");
  }

  async function afterStart(r, opts, kind) {
    const d = r.data || {};
    if (r.status === 401) { progMsg("Session expired — reloading…"); return reloadSoon(); }
    if (!d.ok) {
      if (d.blocked) {
        S.flow = null; saveFlow(); closeModal("vduProgress"); renderAll();
        S.payload = { ...(S.payload || {}), blockers: d.blockers || { any: true } };
        return openConfirm(kind, { ...opts, blocked: true, blockedMsg: d.error });
      }
      if (d.busy || d.already_updating) {
        progMsg("An update is already running — following it…");
        return later(pollPreRestart, 600);
      }
      if (d.needs_choice) return choiceFlow(d.local_changes, d.error);
      return failFlow(d.error || (r.status ? `HTTP ${r.status}` : "ViceDeck did not respond."));
    }
    if (d.restarting && !d.async) return enterRestart();
    later(pollPreRestart, 500);
  }

  async function pollPreRestart() {
    if (!S.flow) return;
    tickElapsed();
    const r = await raw("/api/launcher/update-status");
    if (r.status === 0 || r.status === 401 || r.status >= 500) return enterRestart();
    const p = r.data || {};
    const st = p.status || {};
    S.payload = p; S.status = st;
    const idx = PHASE_STAGE[st.phase];
    if (st.phase === "failed" && st.needs_choice) return choiceFlow(st.local_changes, st.error);
    if (st.phase === "failed") return failFlow(st.error || "The update failed.");
    if (st.phase === "done") return finishFlow(st, p);
    if (idx !== undefined) {
      S.flow.stage = Math.max(S.flow.stage, idx);
      setStages(S.flow.stage, { skipped: skippedFor(S.flow.kind) });
      if (st.message) progMsg(st.message);
      const v = st.verification;
      if (v && (v.sha256_verified || v.manifest_checked)) setStageDetail(1, `${v.sha256_verified ? "SHA-256 ✓" : ""}${v.sha256_verified && v.manifest_checked ? " · " : ""}${v.manifest_checked ? `${v.manifest_checked} files ✓` : ""}`);
      if (st.backup_id) setStageDetail(2, String(st.backup_id).slice(0, 18));
      if (st.files_count) setStageDetail(3, `${st.files_count} files`);
      saveFlow();
      renderAll();
      if (idx >= 4) return enterRestart();
    }
    if (Date.now() - S.flow.startedAt > PRE_RESTART_TIMEOUT_MS) {
      return failFlow("The update is taking unusually long. It may still be downloading — check the Developer Dashboard log, or restart ViceDeck to cancel it.");
    }
    later(pollPreRestart, 600);
  }

  function enterRestart() {
    if (!S.flow) return;
    S.flow.stage = Math.max(S.flow.stage, 4);
    S.flow.restartAt = S.flow.restartAt || Date.now();
    saveFlow();
    setStages(4, { skipped: skippedFor(S.flow.kind) });
    progMsg(S.flow.kind === "rollback" ? "Restarting into the previous version…" : `Restarting into ${vlabel(S.status?.to_version) || "the new version"}…`);
    renderAll();
    later(pollRestart, 700);
  }

  async function pollRestart() {
    if (!S.flow) return;
    tickElapsed();
    const h = await raw("/api/health");
    const bid = h.data?.boot_id;
    if (h.status === 200 && bid && bid !== S.flow.bootBefore) {
      S.flow.stage = 5;
      S.flow.newBoot = bid;
      S.flow.healthAt = Date.now();
      saveFlow();
      setStages(5, { skipped: skippedFor(S.flow.kind) });
      progMsg(`ViceDeck ${vlabel(h.data.version)} is back — reconnecting…`);
      return reloadSoon();
    }
    if (Date.now() - S.flow.restartAt > RESTART_TIMEOUT_MS) return restartTimeout();
    later(pollRestart, 800);
  }

  function reloadSoon() {
    // The restarted backend issues a new session cookie with index.html, so reload to pick it up.
    S.flow.reloads = Number(S.flow.reloads || 0) + 1;
    saveFlow();
    if (S.flow.reloads > 4) return failFlow("ViceDeck restarted but this page could not reconnect. Reload the page (F5).");
    setTimeout(() => location.reload(), 400);
  }

  function restartTimeout() {
    stopTimer();
    setStages(4, { failed: true, skipped: skippedFor(S.flow?.kind) });
    progMsg("");
    showResult(`<strong>ViceDeck didn't come back within ${Math.round(RESTART_TIMEOUT_MS / 1000)} s.</strong><br>Run <code>Launch-ViceDeck.bat</code> again (or <code>python app/server.py</code>). If the update failed to start, your previous version was restored automatically — nothing in config.json, workspace/ or your secrets was touched.`, "warn");
    el("vduWaitBtn").classList.remove("hidden");
    el("vduProgClose").textContent = "Close";
  }

  async function resumeAfterReload() {
    // Called on page load when a flow was in its Restart/Health stage before the reload.
    openProgress(S.flow.kind === "rollback" ? "ROLLING BACK" : "UPDATING VICEDECK");
    setStages(5, { skipped: skippedFor(S.flow.kind) });
    S.flow.healthAt = S.flow.healthAt || Date.now();
    progMsg(S.flow.kind === "rollback" ? "Confirming ViceDeck is healthy…" : "Confirming the new version is healthy…");
    pollHealth();
  }

  async function pollHealth() {
    if (!S.flow) return;
    tickElapsed();
    const r = await raw("/api/launcher/update-status");
    if (r.status === 401) return reloadSoon();
    if (r.status !== 200) {
      if (Date.now() - S.flow.healthAt > RESTART_TIMEOUT_MS) return restartTimeout();
      return later(pollHealth, 1000);
    }
    const p = r.data || {};
    const st = p.status || {};
    S.payload = p; S.status = st; S.version = p.version || S.version; S.bootId = p.boot_id || S.bootId;
    if (S.flow.newBoot && p.boot_id && p.boot_id !== S.flow.newBoot && st.phase !== "rolled_back" && st.phase !== "done") {
      S.flow.newBoot = p.boot_id; saveFlow();
    }
    if (st.phase === "done") return finishFlow(st, p);
    if (st.phase === "rolled_back") return rolledBackFlow(st, p);
    if (st.phase === "failed") return failFlow(st.error || "The update failed.");
    if (st.phase === "restarting" && p.boot_id === S.flow.bootBefore) {
      // Still talking to the old server (it hasn't exited yet): go back to waiting for the restart.
      S.flow.stage = 4; S.flow.restartAt = Date.now(); saveFlow();
      return enterRestart();
    }
    const secs = Math.round((Date.now() - S.flow.healthAt) / 1000);
    progMsg(`${vlabel(p.version) || "ViceDeck"} is running — confirming it stays healthy (${secs} s)…`);
    renderAll();
    if (Date.now() - S.flow.healthAt > HEALTH_TIMEOUT_MS) {
      stopTimer();
      showResult(`<strong>${escH(vlabel(p.version) || "ViceDeck")} is running</strong> but hasn't confirmed its startup health yet. You can keep using it — if it crashes in the next minute the watchdog restores the previous version automatically.`, "warn");
      el("vduWaitBtn").classList.remove("hidden");
      el("vduProgClose").textContent = "Close";
      return;
    }
    later(pollHealth, 1000);
  }

  function clearFlow() {
    stopTimer();
    S.flow = null;
    saveFlow();
    tickElapsed();
  }

  function finishFlow(st, p) {
    const kind = S.flow?.kind || st.kind;
    clearFlow();
    setStages(5, { allDone: true, skipped: skippedFor(kind) });
    progMsg("");
    const result = st.result;
    if (result === "up_to_date") {
      setStages(0, { allDone: true, skipped: [1, 2, 3, 4, 5] });
      showResult(`<strong>Already up to date.</strong> ${escH(st.message || "")}`, "ok");
    } else if (result === "staged") {
      showResult(`<strong>Files are in place.</strong> Restart ViceDeck to finish the update.`, "warn");
    } else if (result === "reverted") {
      el("vduProgTitle").textContent = "ROLLED BACK";
      showResult(`<strong>${escH(st.message || `Rolled back to ${vlabel(st.to_version)}`)}</strong><br>Your config, workspace, secrets and chat were kept.`, "ok");
    } else if (result === "restarted") {
      el("vduProgTitle").textContent = "RESTARTED";
      showResult(`<strong>ViceDeck restarted</strong> (${escH(vlabel(st.to_version || p?.version))}).`, "ok");
    } else {
      el("vduProgTitle").textContent = "VICEDECK UPDATED";
      showResult(`<strong>Updated from ${escH(vlabel(st.from_version) || "?")} to ${escH(vlabel(st.to_version || p?.version) || "?")}</strong>${st.files_count ? ` · ${Number(st.files_count)} files` : ""}<br>Your config, workspace, secrets and chat were kept. Something off? You can roll back for 10 minutes.${localNote(st.local_changes)}`, "ok");
      if (p?.rollback_available) el("vduRollbackBtn").classList.remove("hidden");
    }
    el("vduProgClose").textContent = "Done";
    announce(el("vduResult")?.textContent || "Update finished.");
    renderAll();
    if (typeof checkLauncherUpdate === "function") checkLauncherUpdate(true);
  }

  function localNote(lc) {
    if (!lc || !lc.backup) return "";
    const kept = (lc.kept || []).length, rep = (lc.replaced || []).length;
    const bits = [kept ? `kept your edits to ${kept} file${kept === 1 ? "" : "s"}` : "", rep ? `${rep} file${rep === 1 ? "" : "s"} took the update's version` : ""].filter(Boolean).join(", ");
    return `<br>${bits ? escH(bits[0].toUpperCase() + bits.slice(1)) + ". " : ""}Your earlier copies are in <code>${escH(lc.backup)}</code>.`;
  }

  function rolledBackFlow(st) {
    clearFlow();
    setStages(5, { failed: true });
    progMsg("");
    el("vduProgTitle").textContent = "UPDATE ROLLED BACK";
    showResult(`<strong>⚠ ${escH(st.message || "The new version failed its startup health check, so ViceDeck restored the previous version automatically.")}</strong><br>You're on ${escH(vlabel(st.running_version || S.version) || "the previous version")}. ${escH(st.error || "")}`, "warn");
    el("vduProgClose").textContent = "Close";
    announce("The update failed and was rolled back automatically.");
    renderAll();
  }

  // Local edits in a git install: ask once, never dead-end. Both choices back the files up first.
  function fileList(paths, max = 8) {
    const list = Array.isArray(paths) ? paths : [];
    if (!list.length) return "";
    const more = list.length > max ? `<li class="muted">…and ${list.length - max} more</li>` : "";
    return `<ul class="vdu-files">${list.slice(0, max).map((f) => `<li><code>${escH(f)}</code></li>`).join("")}${more}</ul>`;
  }
  function choiceFlow(lc, msg) {
    lc = lc || {};
    clearFlow();
    ensureModals();
    if (el("vduProgress").classList.contains("hidden")) openProgress("YOUR CHANGES");
    el("vduProgTitle").textContent = "YOU CHANGED SOME VICEDECK FILES";
    setStages(1, { skipped: [] });
    progMsg("");
    const mine = lc.mine || [], both = lc.both || [];
    showResult(`
      <strong>${escH(msg || "Some ViceDeck files in this folder were changed. Nothing was changed yet.")}</strong>
      ${mine.length ? `<div class="vdu-files-h">Only you changed (kept if you choose Keep):</div>${fileList(mine)}` : ""}
      ${both.length ? `<div class="vdu-files-h">You and the update both changed (the update's version is used, yours stays in the backup):</div>${fileList(both)}` : ""}
      <div class="muted vdu-files-note">Every changed file is copied to <code>workspace/backups/local-changes/</code> first. Your settings, workspace, added folders and secrets are never touched.</div>
      <div class="vdu-choice">
        <button type="button" class="raised-btn raised-play-sm" data-vdu-act="local-keep">Keep my changes and update</button>
        <button type="button" class="raised-btn raised-sm" data-vdu-act="local-discard">Use the update's files</button>
        <button type="button" class="raised-btn raised-sm" data-vdu-act="close-progress">Cancel</button>
      </div>`, "warn");
    el("vduProgClose").textContent = "Cancel";
    announce("Some ViceDeck files were changed locally. Choose how to update.");
    setTimeout(() => el("vduResult")?.querySelector('[data-vdu-act="local-keep"]')?.focus(), 0);
  }

  function failFlow(msg) {
    const stage = S.flow ? S.flow.stage : 0;
    const kind = S.flow?.kind;
    clearFlow();
    ensureModals();
    if (el("vduProgress").classList.contains("hidden")) openProgress("UPDATE FAILED");
    el("vduProgTitle").textContent = "UPDATE FAILED";
    setStages(stage, { failed: true, skipped: skippedFor(kind) });
    progMsg("");
    const safe = stage <= 2 ? " Nothing was changed." : "";
    showResult(`<strong>${escH(msg)}</strong>${msg.includes("othing was changed") ? "" : escH(safe)}`, "warn");
    if (kind === "update") el("vduRetryBtn").classList.remove("hidden");
    el("vduProgClose").textContent = "Close";
    announce(`Update failed: ${msg}`);
    refreshStatus().then(renderAll);
  }

  function followRestart(kind = "restart") {
    // Used when another control (Restart Only, Local ZIP, modal rollback) already scheduled a restart.
    if (isPages()) return;
    if (S.flow && S.flow.stage >= 4) return;
    const begin = (bid) => {
      S.flow = { kind, startedAt: Date.now(), bootBefore: bid, from: S.version, stage: 4 };
      saveFlow();
      openProgress(kind === "rollback" ? "ROLLING BACK" : "RESTARTING VICEDECK");
      enterRestart();
    };
    if (S.bootId) begin(S.bootId);
    else raw("/api/health").then((h) => begin(h.data?.boot_id || ""));
  }

  async function simulatePages() {
    openProgress("UPDATE PREVIEW");
    for (let i = 0; i < STAGES.length; i++) {
      setStages(i);
      progMsg(`${STAGES[i].label}… (simulated)`);
      await sleep(550);
    }
    setStages(5, { allDone: true });
    progMsg("");
    showResult("<strong>Preview only.</strong> In the real app this downloads, verifies (SHA-256), backs up, applies and restarts ViceDeck, then confirms the new version is healthy. Download ViceDeck and run <code>Launch-ViceDeck.bat</code> to get live updates.", "ok");
    el("vduProgClose").textContent = "Done";
  }

  // ---------- events ----------
  function onAction(act, target) {
    switch (act) {
      case "confirm": return openConfirm("update");
      case "later": {
        store("local", LATER_KEY, remoteVersion(S.check) || "1");
        renderAll();
        return toast("OK — the update stays ready in the topbar whenever you want it.");
      }
      case "modal": return typeof openRestartUpdateModal === "function" && openRestartUpdateModal();
      case "ack": return ack();
      case "rollback": closeModal("vduProgress"); return openConfirm("rollback");
      case "progress": return openProgress(S.flow?.kind === "rollback" ? "ROLLING BACK" : "UPDATING VICEDECK");
      case "result": return showStatusDetails();
      case "close-confirm": return closeModal("vduConfirm");
      case "close-progress": {
        closeModal("vduProgress");
        const st = S.status || {};
        if (!S.flow && st.phase && ["done", "rolled_back", "failed"].includes(st.phase) && !st.acknowledged) ack();
        return;
      }
      case "retry": closeModal("vduProgress"); return startUpdate({});
      case "local-keep": closeModal("vduProgress"); return startUpdate({ localChanges: "keep" });
      case "local-discard": closeModal("vduProgress"); return startUpdate({ localChanges: "discard" });
      case "keep-waiting": {
        el("vduWaitBtn").classList.add("hidden");
        el("vduResult").classList.add("hidden");
        if (!S.flow) S.flow = { kind: "update", startedAt: Date.now(), bootBefore: S.bootId, stage: 4 };
        S.flow.restartAt = Date.now(); S.flow.healthAt = Date.now();
        saveFlow();
        return S.flow.stage >= 5 ? pollHealth() : enterRestart();
      }
      default: return undefined;
    }
  }

  function showStatusDetails() {
    const st = S.status || {};
    openProgress(st.phase === "rolled_back" ? "UPDATE ROLLED BACK" : "LAST UPDATE");
    if (st.phase === "rolled_back") rolledBackFlow(st);
    else if (st.phase === "failed") { setStages(PHASE_STAGE[(st.history || []).slice(-2, -1)[0]?.phase] ?? 0, { failed: true }); showResult(`<strong>${escH(st.error || "The update failed.")}</strong>`, "warn"); el("vduProgClose").textContent = "Close"; }
    else if (st.phase === "done") finishFlow(st, S.payload);
  }

  function topbarClick() {
    const state = computeState();
    if (state === "ready") return openConfirm("update");
    if (state === "rolled_back") return showStatusDetails();
    if (state === "updating" || state === "restarting" || state === "health") return openProgress(S.flow?.kind === "rollback" ? "ROLLING BACK" : "UPDATING VICEDECK");
    if (typeof openRestartUpdateModal === "function") openRestartUpdateModal();
  }

  function trapFocus(e) {
    const m = [el("vduConfirm"), el("vduProgress")].find((x) => x && !x.classList.contains("hidden"));
    if (!m) return;
    if (e.key === "Escape") {
      e.preventDefault();
      onAction(m.id === "vduConfirm" ? "close-confirm" : "close-progress");
      return;
    }
    if (e.key !== "Tab") return;
    const items = [...m.querySelectorAll("button, [href], input, select, textarea")].filter((x) => !x.classList.contains("hidden") && x.offsetParent !== null);
    if (!items.length) return;
    const first = items[0], last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    else if (!m.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
  }

  function injectFeedRow() {
    const body = el("restartUpdateModal")?.querySelector(".modal-body");
    if (!body || el("vduFeedRow")) return;
    const row = document.createElement("div");
    row.id = "vduFeedRow";
    row.className = "vdu-feed-row";
    row.innerHTML = `
      <label for="vduFeedInput">Local / LAN update feed <span class="muted">(optional · a folder with ViceDeck-&lt;version&gt;.zip + .sha256, one ZIP path, or an https ZIP URL — overrides GitHub on ZIP installs)</span></label>
      <div class="vdu-feed-inputs">
        <input type="text" id="vduFeedInput" class="grey-input" placeholder="D:\\ViceDeck-updates or https://example.com/ViceDeck-2.4.0.zip" />
        <button type="button" class="raised-btn raised-xs" id="vduFeedSave">Save feed</button>
      </div>`;
    const anchor = el("ruStatusBox");
    body.insertBefore(row, anchor || body.firstChild);
    el("vduFeedSave").addEventListener("click", async () => {
      const feed = el("vduFeedInput").value.trim();
      const r = await api("/api/launcher/update-feed", "POST", { feed });
      if (!r.ok) return toast(r.error || "Could not save the update feed.");
      if (STATE?.config) { if (feed) STATE.config.launcher_update_feed = feed; else delete STATE.config.launcher_update_feed; }
      toast(feed ? "Update feed saved — checking it now." : "Update feed cleared.");
      if (typeof checkLauncherUpdate === "function") checkLauncherUpdate(false);
    });
  }

  function syncFeedInput() {
    const inp = el("vduFeedInput");
    if (inp && document.activeElement !== inp) inp.value = STATE?.config?.launcher_update_feed || "";
  }

  // ---------- public API (called from app.js) ----------
  const VDUpdate = {
    renderCheck(upd) {
      S.check = upd || S.check;
      S.checking = false;
      S.checkError = "";
      if (upd?.local_version) S.version = upd.local_version;
      syncFeedInput();
      renderAll();
    },
    setChecking() { S.checking = true; renderAll(); },
    checkFailed(res) { S.checking = false; S.checkError = res?.error || "offline"; renderAll(); },
    topbarClick,
    confirm(opts = {}) { openConfirm("update", opts); },
    followRestart,
    rollback() { openConfirm("rollback"); },
    state: () => computeState(),
    _s: S,
  };
  window.VDUpdate = VDUpdate;

  async function init() {
    ensureModals();
    injectFeedRow();
    document.addEventListener("click", (e) => {
      const t = e.target.closest("[data-vdu-act]");
      if (t) { e.preventDefault(); onAction(t.dataset.vduAct, t); }
    });
    document.addEventListener("keydown", trapFocus);
    renderAll();
    if (isPages()) return;
    S.flow = loadFlow();
    await refreshStatus();
    if (S.flow) {
      const st = S.status || {};
      if (S.flow.stage >= 5 || (S.flow.stage >= 4 && S.bootId && S.bootId !== S.flow.bootBefore)) resumeAfterReload();
      else if (S.flow.stage >= 4) { openProgress("UPDATING VICEDECK"); enterRestart(); }
      else if (st.phase && PHASE_STAGE[st.phase] !== undefined) { openProgress("UPDATING VICEDECK"); pollPreRestart(); }
      else clearFlow();
    } else if (S.payload?.in_progress && S.status?.phase) {
      // The page was reloaded mid-update (or opened in a second window): follow along.
      const st = S.status;
      S.flow = { kind: st.kind || "update", startedAt: Number(st.started_at || 0) * 1000 || Date.now(), bootBefore: st.boot_id || S.bootId, stage: PHASE_STAGE[st.phase] ?? 0 };
      if (st.phase === "health_check") { S.flow.stage = 5; S.flow.newBoot = S.bootId; saveFlow(); resumeAfterReload(); }
      else { saveFlow(); openProgress("UPDATING VICEDECK"); pollPreRestart(); }
    } else {
      const st = S.status || {};
      if (!st.acknowledged && st.phase === "rolled_back") announce("The last update failed and was rolled back.");
      else if (!st.acknowledged && st.phase === "done" && st.result === "success") toast(st.message || "ViceDeck updated.");
    }
    renderAll();
    setInterval(async () => { if (!S.flow) { await refreshStatus(); renderAll(); } }, 60000);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
