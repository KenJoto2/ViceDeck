// Living ViceDeck MegaFork card (Repositories -> MegaFork Studio).
// Live mode: GET /api/megafork/recipe, POST /api/megafork/living(+/settings).
// Pages preview: renders ./megafork/vicedeck-living.json read-only.
// Uses app.js globals when present: api, esc, showToast, PAGES_MODE, STATE.
(() => {
  "use strict";

  const LMF = { recipe: null, validation: null, last: {}, family: "victory", busy: false, loaded: false, settings: {}, upstream: "", intel: null };
  const el = (id) => document.getElementById(id);
  const h = (s) => (typeof esc === "function" ? esc(s) : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const toast = (m) => { if (typeof showToast === "function") showToast(m); };
  const isPages = () => {
    if (typeof PAGES_MODE !== "undefined") return !!PAGES_MODE;
    const meta = document.querySelector('meta[name="vicedeck-backend"]');
    return !meta || meta.content !== "live";
  };

  const STATUS = {
    candidate: { label: "planned", tone: "plan" },
    ready: { label: "ready", tone: "ok" },
    merged: { label: "merged", tone: "ok" },
    conflict: { label: "conflict", tone: "warn" },
    fetch_error: { label: "unreachable", tone: "warn" },
    not_run: { label: "not run", tone: "warn" },
    unrelated: { label: "unrelated", tone: "bad" },
    blocked: { label: "license blocked", tone: "bad" },
    family_mismatch: { label: "other family", tone: "bad" },
    excluded: { label: "excluded", tone: "mute" },
    skipped_vendor: { label: "vendor skipped", tone: "mute" },
  };

  function injectStyle() {
    if (el("lmfStyle")) return;
    const st = document.createElement("style");
    st.id = "lmfStyle";
    st.textContent = `
      .lmf-body { padding: 12px 13px; display: flex; flex-direction: column; gap: 10px; }
      .lmf-intro { font-size: 11.5px; line-height: 1.45; }
      .lmf-controls { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; }
      .lmf-vendor { display: flex; flex-direction: column; gap: 3px; font-size: 11px; color: var(--text-muted); font-weight: 600; }
      .lmf-vendor select { min-width: 150px; }
      .lmf-actions { margin-left: auto; }
      .lmf-toggle { font-size: 11px; display: inline-flex; align-items: center; gap: 6px; cursor: pointer; color: var(--text-main); }
      .lmf-pages-note { font-size: 11.5px; padding: 8px 10px; border-radius: 6px; border: 1px dashed var(--border-highlight); background: rgba(255,255,255,0.03); }
      .lmf-chain { display: flex; flex-direction: column; gap: 6px; }
      .lmf-node { display: grid; grid-template-columns: 22px minmax(150px, 1.1fr) auto 2fr; gap: 8px; align-items: center; padding: 7px 9px; border-radius: 6px; background: var(--bg-input); border: 1px solid var(--border-subtle); }
      .lmf-node.base { border-color: color-mix(in srgb, var(--vice-accent-1, #e85d99) 45%, transparent); }
      .lmf-step { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; font-size: 10.5px; font-weight: 800; background: var(--bg-elev); color: var(--text-muted); }
      .lmf-node.base .lmf-step { background: var(--vice-gradient); color: #fff; }
      .lmf-repo { font-weight: 700; font-size: 12px; overflow-wrap: anywhere; }
      .lmf-repo small { display: block; font-weight: 500; color: var(--text-subtle); font-size: 10.5px; }
      .lmf-reason { font-size: 11px; color: var(--text-muted); line-height: 1.35; }
      .lmf-reason .lmf-detail { display: block; color: var(--text-subtle); margin-top: 2px; }
      .lmf-chips { display: flex; gap: 4px; flex-wrap: wrap; justify-content: flex-end; }
      .lmf-chip { font-size: 10px; padding: 2px 7px; border-radius: 4px; font-weight: 800; letter-spacing: 0.3px; white-space: nowrap; background: rgba(255,255,255,0.08); color: #dce2ee; }
      .lmf-chip.ok { background: color-mix(in srgb, var(--accent-green) 22%, transparent); color: var(--accent-green); }
      .lmf-chip.warn { background: color-mix(in srgb, var(--accent-amber) 22%, transparent); color: var(--accent-amber); }
      .lmf-chip.bad { background: color-mix(in srgb, var(--accent-red) 26%, transparent); color: #ff8a8a; }
      .lmf-chip.mute { background: rgba(255,255,255,0.05); color: var(--text-subtle); }
      .lmf-chip.plan { background: color-mix(in srgb, var(--vice-accent-2, #7b5cf6) 22%, transparent); color: #c6b8ff; }
      .lmf-meta { display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 11px; color: var(--text-muted); }
      .lmf-meta code { font-family: Consolas, monospace; font-size: 10.5px; color: #bfd0e6; }
      .lmf-excl summary, .lmf-gists summary { cursor: pointer; font-size: 11.5px; color: var(--text-muted); font-weight: 700; }
      .lmf-excl ul { margin: 6px 0 0 18px; font-size: 11px; color: var(--text-subtle); line-height: 1.5; }
      .lmf-status { font-size: 11.5px; min-height: 16px; }
      .lmf-gists table { width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 11px; }
      .lmf-gists th, .lmf-gists td { text-align: left; padding: 5px 6px; border-bottom: 1px solid var(--border-subtle); vertical-align: top; }
      .lmf-gists td:last-child { color: var(--text-muted); line-height: 1.35; }
      @media (max-width: 760px) { .lmf-node { grid-template-columns: 22px 1fr; } .lmf-chips { justify-content: flex-start; } .lmf-actions { margin-left: 0; } }
    `;
    document.head.appendChild(st);
  }

  // Minimal client-side check for the read-only preview (the server is authoritative when live).
  function previewRows(stack) {
    const tracked = new Map(((typeof STATE !== "undefined" && STATE?.config?.tracked_repos) || []).map((t) => [String(t.repo || "").toLowerCase(), t]));
    const excluded = new Set((stack.exclude || []).map((e) => String(e.repo || e).toLowerCase()));
    return (stack.donors || []).map((d) => {
      const tr = tracked.get(String(d.repo).toLowerCase()) || {};
      const fam = String(d.family || tr.family || "").toLowerCase();
      let status = "candidate", detail = "";
      if (excluded.has(String(d.repo).toLowerCase())) { status = "excluded"; detail = "Listed in exclude."; }
      else if (fam && fam !== stack.family) { status = "family_mismatch"; detail = `${d.repo} is '${fam}', not '${stack.family}'.`; }
      return { repo: d.repo, vendor: d.vendor || "cross", reason: d.reason || "", optional: !!d.optional, license: d.license || tr.license || "", family: fam || stack.family, status, detail };
    });
  }

  function currentStack() {
    return (LMF.recipe?.stacks || []).find((s) => String(s.family).toLowerCase() === LMF.family) || (LMF.recipe?.stacks || [])[0] || null;
  }

  function rowsFor(stack) {
    const last = LMF.last[stack.family];
    const vRows = LMF.validation?.stacks?.[stack.family]?.donors;
    const base = (vRows && vRows.length ? vRows : previewRows(stack)).map((r) => ({ ...r }));
    if (last && Array.isArray(last.donors)) {
      const byRepo = new Map(last.donors.map((d) => [String(d.repo).toLowerCase(), d]));
      base.forEach((r) => {
        const hit = byRepo.get(String(r.repo).toLowerCase());
        if (hit) { r.status = hit.status; r.detail = hit.detail || r.detail; }
      });
    }
    return base;
  }

  function chip(status, extra = "") {
    const s = STATUS[status] || { label: status || "?", tone: "mute" };
    return `<span class="lmf-chip ${s.tone}" title="${h(status)}">${h(s.label)}</span>${extra}`;
  }

  function render() {
    injectStyle();
    const box = el("lmfStack");
    if (!box) return;
    const pages = isPages();
    el("lmfPagesNote")?.classList.toggle("hidden", !pages);
    const dry = el("lmfDryRunBtn"), build = el("lmfBuildBtn"), auto = el("lmfAutoRefreshChk");
    if (build) build.textContent = pages ? "Download the launcher to build" : "Build living MegaFork";
    if (auto) { auto.disabled = pages; auto.checked = !!LMF.settings.auto_refresh; }
    [dry, build].forEach((b) => { if (b) b.disabled = LMF.busy; });
    const docs = el("lmfDocsLink");
    if (docs) {
      if (pages) docs.href = "../docs/REPO_FAMILIES.md";
      else if (LMF.upstream) docs.href = `https://github.com/${LMF.upstream}/blob/main/docs/REPO_FAMILIES.md`;
      else docs.href = "#";
    }
    if (!LMF.recipe) { box.innerHTML = `<div class="muted">${h(LMF.error || "Loading recipe…")}</div>`; return; }
    const tag = el("lmfVersionTag");
    if (tag) tag.textContent = `v${LMF.recipe.version || "?"}`;

    const tabs = el("lmfFamilyTabs");
    if (tabs) {
      tabs.innerHTML = (LMF.recipe.stacks || []).map((s) => `<button class="seg-btn${String(s.family).toLowerCase() === LMF.family ? " active" : ""}" data-lmf-family="${h(String(s.family).toLowerCase())}" role="tab">${h(String(s.family).toUpperCase())} · ${(s.donors || []).length}</button>`).join("");
    }
    const stack = currentStack();
    if (!stack) { box.innerHTML = `<div class="muted">The recipe has no stacks.</div>`; return; }
    LMF.family = String(stack.family).toLowerCase();
    const rows = rowsFor(stack);
    const last = LMF.last[LMF.family];
    const baseChip = last ? (last.ok ? chip(last.dry_run ? "ready" : "merged") : chip("conflict")) : chip("candidate");
    const nodes = [`
      <div class="lmf-node base">
        <span class="lmf-step">B</span>
        <div class="lmf-repo">${h(stack.base?.repo)}<small>base · branch ${h(stack.base?.branch || "auto")} · ${h(stack.base?.license || "")}</small></div>
        <div class="lmf-chips"><span class="lmf-chip plan">BASE</span>${baseChip}</div>
        <div class="lmf-reason">${h(stack.base?.reason || "")}</div>
      </div>`];
    rows.forEach((r, i) => {
      nodes.push(`
      <div class="lmf-node" data-repo="${h(r.repo)}">
        <span class="lmf-step">${i + 1}</span>
        <div class="lmf-repo">${h(r.repo)}<small>${h(String(r.vendor || "cross").toUpperCase())} · ${h(r.license || "license?")}</small></div>
        <div class="lmf-chips">${r.optional ? '<span class="lmf-chip mute">optional</span>' : ""}${chip(r.status)}</div>
        <div class="lmf-reason">${h(r.reason)}${r.detail && r.status !== "candidate" ? `<span class="lmf-detail">${h(r.detail)}</span>` : ""}</div>
      </div>`);
    });
    const excl = stack.exclude || [];
    const build_ = stack.build || {};
    const val = LMF.validation;
    const valLine = val ? (val.ok ? '<span class="lmf-chip ok">recipe valid</span>' : `<span class="lmf-chip bad" title="${h((val.errors || []).join("\n"))}">${(val.errors || []).length} recipe issue(s)</span>`) : "";
    box.innerHTML = `
      <div class="lmf-meta">
        <span>${h(stack.name || "")}</span>
        <span>Target license <code>${h(stack.target_license || "GPL-3.0-or-later")}</code></span>
        <span>Build <code>${h([build_.tool || "cargo", "build", ...(build_.args || [])].join(" "))}</code>${build_.workdir && build_.workdir !== "." ? ` in <code>${h(build_.workdir)}/</code>` : ""}</span>
        <span>Env <code>${h(stack.env_prefix || "")}*</code></span>
        <span>Refresh <code>${h(stack.refresh?.mode || "off")}</code></span>
        ${valLine}
      </div>
      <div class="lmf-chain">${nodes.join("")}</div>
      ${excl.length ? `<details class="lmf-excl"><summary>Excluded on purpose (${excl.length})</summary><ul>${excl.map((e) => `<li><strong>${h(e.repo || e)}</strong> — ${h(e.reason || "")}</li>`).join("")}</ul></details>` : ""}`;
    const st = el("lmfStatus");
    if (st && !LMF.busy) {
      st.textContent = last
        ? `Last ${last.dry_run ? "dry run" : "build"} ${last.at || ""}: ${Object.entries(last.counts || {}).map(([k, v]) => `${v} ${(STATUS[k] || { label: k }).label}`).join(", ") || "no donors"}${last.error ? ` — ${last.error}` : ""}`
        : (pages ? "Read-only recipe from this repository." : "No run yet. Dry run first: it checks families and licenses without cloning anything.");
    }
  }

  async function loadRecipe(force = false) {
    if (LMF.loaded && !force) { render(); return; }
    LMF.error = "";
    try {
      if (isPages()) {
        const r = await fetch("./megafork/vicedeck-living.json", { cache: "no-store" });
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        LMF.recipe = await r.json();
        LMF.validation = null;
      } else {
        const res = await api("/api/megafork/recipe");
        if (!res?.ok) throw new Error(res?.error || "Recipe unavailable");
        LMF.recipe = res.recipe;
        LMF.validation = res.validation;
        LMF.last = res.last || {};
        LMF.settings = res.settings || {};
        LMF.upstream = res.launcher_upstream || "";
      }
      LMF.loaded = true;
    } catch (err) {
      LMF.error = `Could not load the living recipe: ${err?.message || err}`;
    }
    render();
  }

  async function run(dryRun) {
    if (isPages()) { toast("Preview mode: download the launcher to build the living MegaFork on your PC."); return; }
    const stack = currentStack();
    if (!stack || LMF.busy) return;
    if (!dryRun && !window.confirm(`Clone ${stack.base?.repo} and merge ${(stack.donors || []).length} donor fork(s) into ./workspace/runtimes/? This downloads source code only (no game files) and can take a while. The new runtime becomes active.`)) return;
    LMF.busy = true;
    render();
    const st = el("lmfStatus");
    if (st) st.textContent = dryRun ? "Dry run: checking families and the License Firewall…" : "Building: cloning the base and merging donors (full history, blobs on demand)…";
    const vendor = el("lmfVendorSelect")?.value || "";
    const res = await api("/api/megafork/living", "POST", { family: LMF.family, dry_run: !!dryRun, vendor });
    LMF.busy = false;
    if (res?.ok || Array.isArray(res?.donors)) {
      LMF.last[LMF.family] = { family: LMF.family, dry_run: !!dryRun, ok: !!res.ok, at: new Date().toLocaleString(), counts: res.counts || {}, donors: res.donors || [], error: res.error || "" };
      toast(res.ok ? (res.message || "Living MegaFork run finished.") : `Living MegaFork: ${res.error || "failed"}`);
    } else {
      toast(`Living MegaFork: ${res?.error || "request failed"}`);
      if (st) st.textContent = res?.error || "Request failed.";
    }
    render();
    if (!(res?.ok || Array.isArray(res?.donors)) && st) st.textContent = res?.error || "Request failed.";
  }

  async function setAutoRefresh(on) {
    if (isPages()) return;
    const res = await api("/api/megafork/living/settings", "POST", { auto_refresh: !!on });
    LMF.settings = res?.settings || LMF.settings;
    toast(on ? "Living MegaFork: dry run will start when a base or donor moves." : "Living MegaFork: auto dry run off.");
    render();
  }

  async function loadGists() {
    const body = el("lmfGistsBody");
    if (!body || LMF.intel) return;
    try {
      const r = await fetch("./repo_intel.json", { cache: "no-store" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      LMF.intel = await r.json();
    } catch (err) {
      body.textContent = `Could not load repo_intel.json: ${err?.message || err}`;
      return;
    }
    const rows = (LMF.intel.repos || []).map((r) => `<tr><td><strong>${h(r.repo)}</strong>${r.reachable ? "" : ' <span class="lmf-chip warn">unreachable</span>'}</td><td>${h(String(r.family?.value || "").toUpperCase())}</td><td>${h(r.license?.value || "?")}</td><td>${h(r.gist?.value || "")}</td></tr>`).join("");
    body.innerHTML = `<div>Fetched ${h(LMF.intel.fetched_at || "")} from raw.githubusercontent.com (README / Cargo.toml / LICENSE).</div><table><thead><tr><th>Repo</th><th>Family</th><th>License</th><th>Gist</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function wire() {
    const card = el("livingMegaforkCard");
    if (!card || card.dataset.lmfWired) return;
    card.dataset.lmfWired = "1";
    el("lmfFamilyTabs")?.addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-lmf-family]");
      if (!b) return;
      LMF.family = b.dataset.lmfFamily;
      render();
    });
    el("lmfDryRunBtn")?.addEventListener("click", () => run(true));
    el("lmfBuildBtn")?.addEventListener("click", () => run(false));
    el("lmfAutoRefreshChk")?.addEventListener("change", (ev) => setAutoRefresh(ev.target.checked));
    el("lmfGists")?.addEventListener("toggle", (ev) => { if (ev.target.open) loadGists(); });
    el("lmfDocsLink")?.addEventListener("click", (ev) => {
      if (!isPages() && !LMF.upstream) {
        ev.preventDefault();
        toast("Open docs/REPO_FAMILIES.md in your ViceDeck folder (or set launcher_upstream in Settings to link to your GitHub copy).");
      }
    });
    document.querySelectorAll('#repoSubTabs .seg-btn[data-reposub="megafork"]').forEach((b) => b.addEventListener("click", () => loadRecipe()));
    document.querySelectorAll('[data-tab="repositories"]').forEach((b) => b.addEventListener("click", () => { if (el("reposub-megafork")?.classList.contains("active")) loadRecipe(); }));
  }

  function boot() {
    wire();
    // app.js decides PAGES_MODE during its own init; load once that has had a moment to run.
    setTimeout(() => loadRecipe(), 900);
  }

  window.ViceDeckLivingMegafork = { reload: () => loadRecipe(true), render };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
