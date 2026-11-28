/* ViceDeck launch mode: start each runtime the way its author does (native, default) or with a ViceDeck preset (custom).
 * Server: app/runtime_adapters.py + /api/runtime/launch(/set) in app/server.py. */
(function () {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toast = (m) => (typeof showToast === "function" ? showToast(m) : console.log(m));
  let info = null;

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

  function render() {
    const box = byId("launchModeBox");
    if (!box) return;
    if (!info || !info.ok) { box.classList.add("hidden"); return; }
    box.classList.remove("hidden");
    const sel = byId("launchModeSel");
    sel.value = info.mode;
    sel.querySelector('option[value="native"]').disabled = !info.has_native;
    byId("launchModeNote").textContent = info.note || "";
    const ov = byId("launchOverrides");
    const flags = Object.entries(info.flags || {});
    ov.innerHTML = info.mode === "native" && flags.length
      ? `<div class="muted" style="font-size:11px;">Optional overrides (empty = the author's setting):</div>${flags.map(([k, s]) => overrideControl(k, s, info.overrides?.[k])).join("")}`
      : "";
  }

  async function load() {
    const rid = byId("settingRuntime")?.value || "";
    info = await api("/api/runtime/launch", "POST", { runtime_id: rid });
    render();
  }

  async function save(body) {
    const r = await api("/api/runtime/launch/set", "POST", { runtime_id: info?.runtime_id || "", ...body });
    if (!r.ok) { toast(r.error || "Could not save."); return; }
    info = r;
    if (r.state && typeof STATE !== "undefined") STATE = r.state;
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
    if (e.target?.id === "launchModeSel") save({ mode: e.target.value });
    else if (e.target?.closest?.("#launchOverrides")) save({ overrides: collectOverrides() });
    else if (e.target?.id === "settingRuntime") setTimeout(load, 500);
  });
  document.addEventListener("click", (e) => {
    if (e.target?.closest?.('[data-tab="settings"], [data-setsub="graphics"]')) setTimeout(load, 250);
  });
  window.vdLaunchMode = { load };
})();
