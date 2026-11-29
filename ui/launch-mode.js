/* ViceDeck launch mode: start each runtime the way its author does (native, default) or with a ViceDeck preset (custom).
 * Server: app/runtime_adapters.py + /api/runtime/launch(/set) in app/server.py.
 * Also shows the GPU features card (VRAM tier, AMD FidelityFX SDK): app/gpu_features.py + /api/gpu/*. */
(function () {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toast = (m) => (typeof showToast === "function" ? showToast(m) : console.log(m));
  let info = null;
  let gpu = null;

  function overrideControl(key, spec, val) {
    const id = `launchOv_${key}`;
    if (spec.type === "bool") {
      return `<label class="launch-ov"><input type="checkbox" id="${id}" data-ov="${h(key)}" ${val ? "checked" : ""}/> ${h(spec.label || key)}</label>`;
    }
    if (spec.type === "int") {
      return `<label class="launch-ov">${h(spec.label || key)} <input type="number" class="grey-input" id="${id}" data-ov="${h(key)}" min="${Number(spec.min || 0)}" max="${Number(spec.max || 1000)}" value="${val ?? ""}" placeholder="author default"/></label>`;
    }
    const opts = [`<option value="">Author default</option>`, ...(spec.choices || []).map((c) => `<option value="${h(c)}" ${String(val) === String(c) ? "selected" : ""}>${h(c)}</option>`)];
    return `<label class="launch-ov">${h(spec.label || key)} <select class="grey-input" id="${id}" data-ov="${h(key)}">${opts.join("")}</select></label>`;
  }

  function overridesHtml() {
    const flags = Object.entries(info.flags || {});
    if (info.mode !== "native" || !flags.length) return "";
    const groups = info.groups || {};
    const order = [...Object.keys(groups), ""];
    const byGroup = {};
    flags.forEach(([k, s]) => { const g = groups[s.group] ? s.group : ""; (byGroup[g] = byGroup[g] || []).push([k, s]); });
    const parts = order.filter((g) => byGroup[g]).map((g) =>
      `<div class="launch-ov-group"><div class="launch-ov-head">${h(groups[g] || "Other")}</div>${byGroup[g].map(([k, s]) => overrideControl(k, s, info.overrides?.[k])).join("")}</div>`);
    return `<div class="muted" style="font-size:11px;">Optional overrides (empty = the author's setting):</div>${parts.join("")}`;
  }

  // Ready-made settings for this engine (app/runtime_adapters.json quick_presets): one click sets the overrides.
  function quickHtml() {
    const qps = info.quick_presets || [];
    if (info.mode !== "native" || !qps.length) return "";
    const chips = qps.map((q) => `<button type="button" class="lq-chip ${q.active ? "active" : ""}" data-qp="${h(q.id)}" title="${h(q.note)}">${h(q.label)}${q.recommended ? ' <span class="lq-rec">for your GPU</span>' : ""}</button>`).join("");
    const act = qps.find((q) => q.active);
    const tools = (info.tools || []).map((t) => `<button type="button" class="raised-btn raised-xs" data-rtool="${h(t.id)}" title="${h(t.note)}">${h(t.label)}</button>`).join("");
    return `<div class="launch-ov-head">Recommended settings${info.gpu_name ? ` <span class="muted">· ${h(info.gpu_name)}</span>` : ""}</div>
      <div class="lq-chips">${chips}</div>
      <div class="muted lq-note">${h(act ? act.note : "Your own mix of the settings below.")}</div>
      ${tools ? `<div class="lq-tools">${tools}</div>` : ""}`;
  }

  function renderSimpleQuick() {
    const row = byId("ssQuickRow"), sel = byId("ssQuickPreset");
    if (!row || !sel) return;
    const qps = info?.mode === "native" ? (info.quick_presets || []) : [];
    row.classList.toggle("hidden", !qps.length);
    document.querySelector('[data-ss-row="ssPreset"]')?.classList.toggle("hidden", qps.length > 0);
    if (!qps.length) return;
    const act = qps.find((q) => q.active);
    sel.innerHTML = (act ? "" : `<option value="">My own mix (Advanced)</option>`) +
      qps.map((q) => `<option value="${h(q.id)}" ${q.active ? "selected" : ""}>${h(q.label)}${q.recommended ? " (for your GPU)" : ""}</option>`).join("");
    const note = byId("ssQuickNote");
    if (note) note.textContent = act ? act.note : "Ready-made settings for this engine.";
  }

  function applyQuick(id) {
    const q = (info?.quick_presets || []).find((x) => x.id === id);
    if (!q) return;
    save({ overrides: { ...q.overrides } }).then(() => toast(`Engine settings: ${q.label}. Used from the next PLAY.`));
  }

  async function runTool(id) {
    const r = await api("/api/runtime/tool", "POST", { runtime_id: info?.runtime_id || "", tool: id });
    toast(r.ok ? "Started. Progress is in the Dev log; it is used from the next PLAY." : (r.error || "Could not start it."));
  }

  function gpuHtml() {
    if (!gpu || !gpu.ok) return "";
    const rows = [];
    const v = gpu.vram || {};
    if (v.tier) {
      const sug = gpu.suggest?.texture_budget_mb;
      const budget = v.texture_budget_mb ? `${v.texture_budget_mb} MB texture budget suggested` : "no texture limit needed";
      const auto = gpu.mode === "custom"
        ? `<label class="launch-ov" title="Only while the texture pool is left at its shipped 2048 MB."><input type="checkbox" id="gpuAutoTier" ${gpu.auto_tier_custom ? "checked" : ""}/> Size textures to my GPU</label>` : "";
      rows.push(`<div class="gpu-row"><span>Video memory: <b>${h(v.label)}</b>, ${h(budget)}.</span>${sug && gpu.mode === "native" ? `<button class="raised-btn raised-xs" data-gpu="apply-tier">Use ${Number(sug)} MB</button>` : ""}${auto}</div>`);
    }
    const f = gpu.ffx || {};
    if (gpu.handoff) {
      rows.push(`<div class="muted gpu-note">AMD FSR, frame generation and texture memory are set in this engine's own launcher, which also downloads the AMD files it needs.</div>`);
    } else if (f.need || f.ok) {
      const status = f.ok
        ? `AMD FidelityFX: found${f.framegen ? " (upscaling + frame generation)" : " (upscaling only)"}.`
        : f.need === "required" ? "AMD FidelityFX SDK needed: this start crashes without it." : "AMD FidelityFX SDK: not set (optional).";
      rows.push(`<div class="gpu-row ${!f.ok && f.need === "required" ? "gpu-warn" : ""}"><span title="${h(f.dir || "")}">${h(status)}</span>
        <button class="raised-btn raised-xs" data-gpu="ffx-pick">${f.ok ? "Change folder" : "Pick folder"}</button>
        ${f.ok ? `<button class="raised-btn raised-xs" data-gpu="ffx-clear">Clear</button>` : `<a class="raised-btn raised-xs" href="${h(f.sdk_url)}" target="_blank" rel="noopener">Get it from AMD (${h(f.version_hint)})</a>`}</div>`);
      if (!f.ok && f.note) rows.push(`<div class="muted gpu-note">${h(f.note)}</div>`);
    }
    return rows.length ? `<div class="gpu-features">${rows.join("")}</div>` : "";
  }

  function render() {
    const box = byId("launchModeBox");
    if (!box) return;
    if (!info || !info.ok) { box.classList.add("hidden"); return; }
    box.classList.remove("hidden");
    const sel = byId("launchModeSel");
    sel.value = info.mode;
    sel.querySelector('option[value="native"]').disabled = !info.has_native;
    const customOpt = sel.querySelector('option[value="custom"]');
    if (customOpt) customOpt.disabled = info.has_custom === false;  // starts only from its own launcher
    byId("launchModeNote").textContent = info.note || "";
    if (info.handoff && !info.handoff.found) byId("launchModeNote").textContent += ` ${info.handoff.exe} was not found with this runtime yet: download it again from Repositories.`;
    byId("launchOverrides").innerHTML = overridesHtml();
    const lq = byId("launchQuickPresets");
    if (lq) lq.innerHTML = quickHtml();
    renderSimpleQuick();
    if (typeof STATE !== "undefined" && STATE) STATE.active_launch_mode = info.mode;
    if (typeof renderNativeTruth === "function") renderNativeTruth();
    const g = byId("gpuFeaturesBox");
    if (g) g.innerHTML = gpuHtml();
  }

  async function loadGpu() {
    gpu = await api("/api/gpu/features", "POST", { runtime_id: info?.runtime_id || byId("settingRuntime")?.value || "" });
  }

  async function load() {
    const rid = byId("settingRuntime")?.value || "";
    info = await api("/api/runtime/launch", "POST", { runtime_id: rid });
    await loadGpu();
    render();
  }

  async function save(body) {
    const r = await api("/api/runtime/launch/set", "POST", { runtime_id: info?.runtime_id || "", ...body });
    if (!r.ok) { toast(r.error || "Could not save."); return; }
    info = r;
    if (r.state && typeof STATE !== "undefined") STATE = r.state;
    await loadGpu();
    render();
    if (typeof loadSettingsReach === "function") loadSettingsReach();
  }

  function collectOverrides() {
    const out = {};
    document.querySelectorAll("#launchOverrides [data-ov]").forEach((el) => {
      const k = el.dataset.ov;
      if (el.type === "checkbox") { if (el.checked) out[k] = true; } else if (el.value !== "") out[k] = el.value;
    });
    return out;
  }

  document.addEventListener("change", (e) => {
    if (e.target?.id === "ssQuickPreset") { if (e.target.value) applyQuick(e.target.value); return; }
    if (e.target?.id === "launchModeSel") save({ mode: e.target.value });
    else if (e.target?.closest?.("#launchOverrides")) save({ overrides: collectOverrides() });
    else if (e.target?.id === "settingRuntime") setTimeout(load, 500);
    else if (e.target?.id === "gpuAutoTier") {
      api("/api/settings", "POST", { app_prefs: { vram_auto_tier: e.target.checked } }).then(() => loadGpu().then(render));
    }
  });
  async function gpuAction(what) {
    if (what === "apply-tier") {
      const ov = { ...(info?.overrides || {}), texture_budget_mb: gpu?.suggest?.texture_budget_mb };
      return save({ overrides: ov });
    }
    const r = what === "ffx-pick" ? await api("/api/gpu/ffx/pick", "POST", {}) : await api("/api/gpu/ffx/set", "POST", { path: "" });
    if (!r.ok) { if (r.error && r.error !== "No folder picked.") toast(r.error); return; }
    gpu = r;
    if (r.message) toast(r.message);
    render();
  }

  document.addEventListener("click", (e) => {
    const b = e.target?.closest?.("[data-gpu]");
    if (b && b.tagName === "BUTTON") { gpuAction(b.dataset.gpu); return; }
    const qp = e.target?.closest?.("[data-qp]");
    if (qp) { applyQuick(qp.dataset.qp); return; }
    const tl = e.target?.closest?.("[data-rtool]");
    if (tl) { runTool(tl.dataset.rtool); return; }
    if (e.target?.closest?.('[data-tab="settings"], [data-setsub="graphics"]')) setTimeout(load, 250);
  });
  window.vdLaunchMode = { load, render: () => render() };
})();
