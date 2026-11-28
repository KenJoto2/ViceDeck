/* ViceDeck: "Add local repo / files" (folders, repo checkouts, builds, .zip, .exe, preset .json).
 * Server side: app/local_sources.py (detection) + /api/local/* in app/server.py.
 * Entry points: Repositories card, Mods "+ Local Folder", setup wizard "Use a folder I already have".
 * A local runtime becomes a normal runtime (Play, presets/profiles, Build, shader warm-up all work). */
(function () {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toast = (m) => (typeof showToast === "function" ? showToast(m) : console.log(m));
  const call = (p, m, b) => api(p, m || "GET", b);
  const KIND_LABEL = { runtime: "Runtime (plays the game)", mod: "Mod / overlay files", tool: "Loader / tool", preset: "Settings preset", unknown: "Not recognised" };
  let LAST = null;
  let onDone = null;

  function ensureModal() {
    if (byId("localSrcModal")) return;
    const m = document.createElement("div");
    m.className = "modal hidden";
    m.id = "localSrcModal";
    m.innerHTML = `
      <div class="modal-card grey-card local-src-card">
        <div class="card-head"><span>Add local repo / files</span><button class="win-ctl" id="localSrcClose">✕</button></div>
        <div class="modal-body">
          <div class="muted" style="font-size:11.5px;">Point ViceDeck at something you already have: a runtime repo checkout (VIctory, Leonida/Mandy, KLBF Lab, any fork), a build folder or .exe, a downloaded .zip, a mod folder, or a preset .json. Nothing is run while checking.</div>
          <div class="local-src-row">
            <input type="text" id="localSrcPath" class="grey-input" placeholder="C:\\Users\\you\\Downloads\\klbf-lab" />
            <button class="raised-btn raised-xs" id="localSrcBrowseDir">Folder…</button>
            <button class="raised-btn raised-xs" id="localSrcBrowseFile">File…</button>
          </div>
          <div class="local-src-row">
            <button class="raised-btn raised-sm" id="localSrcInspect">Check it</button>
            <button class="raised-btn raised-sm" id="localSrcDiscover" title="Looks in Downloads, Desktop, Documents, GitHub/source folders and next to ViceDeck">🔎 Find repos on this PC</button>
          </div>
          <div id="localSrcFound" class="local-src-found"></div>
          <div id="localSrcResult" class="local-src-result hidden"></div>
        </div>
        <div class="modal-foot">
          <label class="muted" style="font-size:11px;margin-right:auto;">Add as
            <select id="localSrcKind" class="grey-input rect-sm"><option value="">(detected)</option><option value="runtime">Runtime</option><option value="mod">Mod</option><option value="preset">Preset</option></select>
          </label>
          <input type="text" id="localSrcName" class="grey-input rect-sm" placeholder="Name (optional)" style="width:150px;" />
          <button class="raised-btn raised-play-sm" id="localSrcAdd" disabled>Add to ViceDeck</button>
        </div>
      </div>`;
    document.body.appendChild(m);
    byId("localSrcClose").onclick = close;
    m.addEventListener("click", (e) => { if (e.target === m) close(); });
    byId("localSrcBrowseDir").onclick = () => browse("folder");
    byId("localSrcBrowseFile").onclick = () => browse("file");
    byId("localSrcInspect").onclick = inspect;
    byId("localSrcDiscover").onclick = discover;
    byId("localSrcAdd").onclick = add;
    byId("localSrcPath").addEventListener("keydown", (e) => { if (e.key === "Enter") inspect(); });
    byId("localSrcFound").addEventListener("click", (e) => {
      const b = e.target.closest("[data-local-pick]");
      if (b) { byId("localSrcPath").value = b.dataset.localPick; inspect(); }
    });
  }

  function open(opts = {}) {
    ensureModal();
    onDone = typeof opts.onDone === "function" ? opts.onDone : null;
    byId("localSrcKind").value = opts.kind || "";
    byId("localSrcResult").classList.add("hidden");
    byId("localSrcFound").innerHTML = "";
    byId("localSrcAdd").disabled = true;
    byId("localSrcModal").classList.remove("hidden");
    setTimeout(() => byId("localSrcPath")?.focus(), 30);
    if (opts.discover) discover();
  }
  function close() { byId("localSrcModal")?.classList.add("hidden"); }

  async function browse(kind) {
    const r = await call(kind === "folder" ? "/api/dialog/pick-folder" : "/api/dialog/pick-file", "POST", { title: kind === "folder" ? "Pick a repo / runtime / mod folder" : "Pick a .zip, .exe or preset .json", filetypes: "local" });
    if (r.ok && r.path) { byId("localSrcPath").value = r.path; inspect(); } else if (r.error) toast(r.error);
  }

  function renderInfo(i) {
    const box = byId("localSrcResult");
    box.classList.remove("hidden");
    if (!i.ok) { box.innerHTML = `<div class="local-src-bad">${h(i.error || "Could not read that path.")}</div>`; byId("localSrcAdd").disabled = true; return; }
    const conf = Number(i.confidence || 0);
    const fam = i.kind === "runtime" ? `${h(i.family || "independent")}${i.flavor && i.flavor !== i.family ? ` / ${h(i.flavor)}` : ""}` : "";
    const exes = (i.exe_candidates || i.zip_exes || []).slice(0, 3);
    box.innerHTML = `
      <div class="local-src-kind"><strong>${h(KIND_LABEL[i.kind] || i.kind)}</strong>${fam ? ` · family <strong>${fam}</strong>` : ""}
        <span class="local-src-conf ${conf >= 70 ? "hi" : conf >= 40 ? "mid" : "lo"}">${conf}% sure</span></div>
      ${i.git?.slug ? `<div class="muted">Git: ${h(i.git.slug)}${i.git.branch ? ` @ ${h(i.git.branch)}` : ""}${i.git.head ? ` (${h(i.git.head)})` : ""}${i.tracked_match ? " · already on your watchlist" : ""}</div>` : ""}
      ${i.license ? `<div class="muted">License: ${h(i.license)}</div>` : ""}
      ${exes.length ? `<div class="muted">Runtime exe: ${exes.map(h).join(", ")}</div>` : ""}
      ${i.build_cmd ? `<div class="muted">Build: <code>${h(i.build_cmd.join(" "))}</code></div>` : i.build_note ? `<div class="muted">${h(i.build_note)}</div>` : ""}
      ${i.preset ? `<div class="muted">${Object.keys(i.preset.env || {}).length} setting(s): ${h(Object.keys(i.preset.env || {}).slice(0, 5).join(", "))}</div>` : ""}
      <ul class="local-src-ev">${(i.evidence || []).map((e) => `<li>${h(e)}</li>`).join("")}</ul>
      ${(i.warnings || []).map((w) => `<div class="local-src-warn">⚠ ${h(w)}</div>`).join("")}
      ${i.already_added ? `<div class="local-src-warn">Already added as <strong>${h(i.already_added)}</strong>. Use Rescan in the Local sources list.</div>` : ""}`;
    byId("localSrcAdd").disabled = !!i.already_added || i.kind === "unknown" && !byId("localSrcKind").value;
  }

  async function inspect() {
    const path = byId("localSrcPath").value.trim();
    if (!path) { toast("Enter or browse to a folder or file first."); return; }
    byId("localSrcInspect").disabled = true;
    try { LAST = await call("/api/local/inspect", "POST", { path }); renderInfo(LAST); }
    finally { byId("localSrcInspect").disabled = false; }
  }

  async function discover() {
    const box = byId("localSrcFound");
    box.innerHTML = `<div class="muted">Looking in Downloads, Desktop, Documents and GitHub folders…</div>`;
    const r = await call("/api/local/discover", "POST", {});
    if (!r.ok) { box.innerHTML = `<div class="local-src-bad">${h(r.error || "Search failed.")}</div>`; return; }
    if (!r.found?.length) { box.innerHTML = `<div class="muted">${h(r.message)}</div>`; return; }
    box.innerHTML = `<div class="muted" style="margin-bottom:4px;">${h(r.message)}</div>` + r.found.map((f) => `
      <div class="local-src-hit${f.already_added ? " added" : ""}">
        <div style="min-width:0;flex:1;"><strong>${h(f.name)}</strong> <span class="muted">${h(f.family || "")}${f.flavor && f.flavor !== f.family ? "/" + h(f.flavor) : ""} · ${Number(f.confidence || 0)}% · ${f.exe_found ? "built" : "not built"}</span>
          <div class="muted local-src-path">${h(f.path)}</div></div>
        ${f.already_added ? `<span class="gw-chip">added</span>` : `<button class="raised-btn raised-xs" data-local-pick="${h(f.path)}">Use</button>`}
      </div>`).join("");
  }

  async function add() {
    const path = byId("localSrcPath").value.trim();
    const kind = byId("localSrcKind").value;
    const name = byId("localSrcName").value.trim();
    byId("localSrcAdd").disabled = true;
    try {
      const r = await call("/api/local/add", "POST", { path, kind, name, activate: true });
      if (!r.ok) { toast(r.error || "Could not add it."); byId("localSrcAdd").disabled = false; return; }
      toast(r.message || "Added.");
      if (r.state && typeof STATE !== "undefined") { STATE = r.state; if (typeof renderAll === "function") renderAll(); }
      else if (typeof refreshState === "function") await refreshState();
      close();
      await renderList();
      if (onDone) onDone(r);
    } catch (err) { toast(err?.message || "Could not add it."); byId("localSrcAdd").disabled = false; }
  }

  // ---- Repositories card: list of local sources --------------------------------------------
  function ensureCard() {
    if (byId("localSourcesCard")) return;
    const pane = byId("tab-repositories");
    const slot = byId("localSourcesSlot");
    const head = pane?.querySelector(".pane-head");
    if (!slot && !head) return;
    const card = document.createElement("div");
    card.className = "grey-card local-src-panel";
    card.id = "localSourcesCard";
    card.innerHTML = `
      <div class="card-head"><span>On this PC</span>
        <span><button class="raised-btn raised-xs" id="localSrcFindBtn">Find on this PC</button>
        <button class="raised-btn raised-xs" id="localSrcOpenBtn">+ Add a folder or .zip</button></span></div>
      <div class="local-src-list" id="localSrcList"><div class="muted">Already have an engine, build, .zip or mod folder? Add it and it works like any other.</div></div>`;
    if (slot) slot.appendChild(card); else head.insertAdjacentElement("afterend", card);
    byId("localSrcOpenBtn").onclick = () => open();
    byId("localSrcFindBtn").onclick = () => open({ discover: true });
    card.addEventListener("click", onListClick);
    const actions = slot ? null : pane.querySelector(".pane-actions");
    if (actions && !byId("localSrcHeadBtn")) {
      const b = document.createElement("button");
      b.className = "raised-btn raised-sm"; b.id = "localSrcHeadBtn"; b.textContent = "+ Local Repo / Files";
      b.onclick = () => open();
      byId("toggleAddRepoBtn")?.insertAdjacentElement("afterend", b) || actions.appendChild(b);
    }
  }

  async function renderList() {
    const list = byId("localSrcList");
    if (!list) return;
    const r = await call("/api/local/sources");
    if (!r.ok || !r.sources?.length) return;
    const active = typeof STATE !== "undefined" ? STATE?.config?.active_runtime : "";
    list.innerHTML = r.sources.map((s) => {
      const hist = s.intel?.history || [];
      const last = s.intel?.last || {};
      const change = hist.length > 1 ? `seen ${hist.length} versions` : s.intel?.first_seen ? `added ${h(s.intel.first_seen)}` : "";
      return `<div class="local-src-hit" data-local-id="${h(s.id)}">
        <div style="min-width:0;flex:1;"><strong>${h(s.name)}</strong> <span class="muted">${h(s.kind)}${s.family ? " · " + h(s.family) : ""}${last.head ? " · " + h(last.head) : ""}${change ? " · " + change : ""}</span>
          ${s.kind === "runtime" ? (s.available === false ? `<span class="gw-chip gw-chip-warn" title="Kept in ViceDeck. Reconnect the drive or move the folder back, then Rescan.">folder not found</span>` : `<span class="gw-chip ${s.exe_found ? "gw-chip-ok" : "gw-chip-dim"}">${s.exe_found ? "ready to play" : "not built"}</span>`) : ""}
          ${s.id === active ? `<span class="gw-chip gw-chip-you">active</span>` : ""}
          <div class="muted local-src-path">${h(s.path || "")}</div></div>
        ${s.kind === "runtime" ? `
          ${s.id !== active ? `<button class="raised-btn raised-xs" data-local-act="activate">Use</button>` : ""}
          ${s.build ? `<button class="raised-btn raised-xs" data-local-act="build">Build</button>` : ""}
          <button class="raised-btn raised-xs" data-local-act="rescan" title="Re-check the folder: new builds, branch, commit">Rescan</button>
          <button class="raised-btn raised-xs" data-local-act="remove" title="Removes it from ViceDeck only; your folder is not touched">Remove</button>` : ""}
      </div>`;
    }).join("");
  }

  async function onListClick(e) {
    const b = e.target.closest("[data-local-act]");
    if (!b) return;
    const id = b.closest("[data-local-id]")?.dataset.localId;
    const act = b.dataset.localAct;
    let r;
    if (act === "activate") r = await call("/api/settings", "POST", { active_runtime: id });
    if (act === "build") {
      r = await call("/api/runtime/build", "POST", { runtime_id: id });
      toast(r.ok ? `Building ${id}… (log in Developer > Viewport)` : r.error);
    }
    if (act === "rescan") {
      r = await call("/api/local/rescan", "POST", { id });
      if (r.ok) toast(r.exe_found ? `Rescanned: runtime exe found (${r.exe_path.split(/[\\/]/).pop()}).` : "Rescanned: still not built.");
    }
    if (act === "remove") {
      if (!confirm("Remove this from ViceDeck? Your folder is not deleted.")) return;
      r = await call("/api/local/remove", "POST", { id });
    }
    if (r && !r.ok && act !== "build") toast(r.error || "Failed.");
    if (r?.state && typeof STATE !== "undefined") { STATE = r.state; if (typeof renderAll === "function") renderAll(); }
    await renderList();
  }

  // ---- Mods tab button -----------------------------------------------------------------------
  function ensureModsButton() {
    const anchor = byId("installModZipBtn");
    if (!anchor || byId("localModFolderBtn")) return;
    const b = document.createElement("button");
    b.className = "raised-btn raised-sm"; b.id = "localModFolderBtn"; b.textContent = "+ Local Mod Folder";
    b.title = "Add a mod folder you already have (asi, rpf, ini packs)";
    b.onclick = () => open({ kind: "mod" });
    anchor.insertAdjacentElement("afterend", b);
  }

  function init() {
    ensureCard();
    ensureModsButton();
    renderList();
    document.addEventListener("click", (e) => {
      if (e.target.closest('[data-tab="repositories"]')) setTimeout(renderList, 50);
    });
  }

  window.VDLocal = { open, renderList };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
