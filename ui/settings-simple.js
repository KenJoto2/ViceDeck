/* ViceDeck Settings: Simple / Advanced.
 * Simple shows a few controls that change the game. Each one mirrors a real control in the Advanced view
 * (same options, value and disabled state), so there is one source of truth and one save path. A Simple
 * change copies the value to the real control, fires its change event, then saves with the normal
 * Save & Apply. Controls the active engine ignores stay disabled here, exactly as they are in Advanced. */
(function () {
  const byId = (id) => document.getElementById(id);
  const KEY = "vd.settingsMode";
  let saveTimer = null;

  function getMode() { try { return localStorage.getItem(KEY) === "advanced" ? "advanced" : "simple"; } catch (_) { return "simple"; } }
  function setMode(mode, remember = true) {
    if (!byId("tab-settings")) return;
    document.body.dataset.settingsMode = mode; // on <body>: switchTab() rewrites the tab's own class list
    document.querySelectorAll("#settingsModeSeg [data-setmode]").forEach((b) => b.classList.toggle("active", b.dataset.setmode === mode));
    const sub = byId("settingsSubline");
    if (sub) sub.textContent = mode === "simple" ? "The settings that change your game. Switch to Advanced for everything else." : "Everything: graphics, launch options, multiplayer, folders, updates, environment and theme.";
    if (remember) { try { localStorage.setItem(KEY, mode); } catch (_) {} }
    if (mode === "simple") sync();
  }

  function realOf(el) { return byId(el.dataset.real); }
  function hiddenReal(real) { return !real || !!real.closest(".hidden"); }

  function sync() {
    document.querySelectorAll("#settingsSimple [data-real]").forEach((el) => {
      const real = realOf(el);
      const row = el.closest("[data-ss-row]") || el.closest(".ss-check");
      // launchModeBox is hidden when the engine has no native start: then there is nothing to choose.
      if (row && el.id !== "ssWindowSize") row.classList.toggle("hidden", hiddenReal(real));
      if (!real) return;
      if (el.tagName === "SELECT") {
        if (el.innerHTML !== real.innerHTML) el.innerHTML = real.innerHTML;
        el.value = real.value;
      } else if (el.type === "checkbox") el.checked = real.checked;
      el.disabled = real.disabled;
      el.title = real.disabled ? (real.closest("label")?.title || "The game engine sets this itself.") : "";
    });
    const lm = byId("launchModeSel");
    const native = lm && !hiddenReal(lm) && lm.value === "native";
    const ssLm = byId("ssLaunchMode");
    if (ssLm) {
      [...ssLm.options].forEach((o) => {
        if (o.value === "native") o.textContent = "The engine's own tuned settings (recommended)";
        if (o.value === "custom") o.textContent = "My graphics profile";
      });
    }
    const note = byId("ssPresetNote");
    if (note) note.textContent = native ? "Not used right now: the engine is using its own tuned settings." : "Matched to your graphics card.";
    byId("ssPreset")?.classList.toggle("ss-off", !!native);
    // The engine's ready-made settings (launch-mode.js) replace the profile picker while it would not apply.
    const quick = byId("ssQuickRow");
    if (quick && !quick.classList.contains("hidden")) document.querySelector('[data-ss-row="ssPreset"]')?.classList.add("hidden");
  }

  function onSimpleChange(e) {
    const el = e.target.closest?.("[data-real]"); if (!el) return;
    const real = realOf(el); if (!real || real.disabled) return;
    if (el.type === "checkbox") real.checked = el.checked; else real.value = el.value;
    real.dispatchEvent(new Event("change", { bubbles: true }));
    const status = byId("ssStatus");
    if (el.id === "ssLaunchMode") { if (status) status.textContent = "Saved."; setTimeout(sync, 900); return; } // launch-mode.js saves this itself
    if (status) status.textContent = "Saving...";
    clearTimeout(saveTimer);
    saveTimer = setTimeout(async () => {
      byId("saveSettingsBtn")?.click();
      setTimeout(() => { sync(); if (status) status.textContent = "Saved."; }, 900);
    }, 250);
  }

  function boot() {
    if (!byId("settingsSimple")) return;
    byId("settingsSimple").addEventListener("change", onSimpleChange);
    byId("settingsModeSeg")?.addEventListener("click", (e) => { const b = e.target.closest("[data-setmode]"); if (b) setMode(b.dataset.setmode); });
    // Anything that opens a specific Advanced section (tour, search, Guide links) switches to Advanced first.
    if (typeof window.switchSettingsSubTab === "function") {
      const orig = window.switchSettingsSubTab;
      window.switchSettingsSubTab = function (sub) { setMode("advanced", false); return orig.apply(this, arguments); };
    }
    if (typeof window.renderSettings === "function") {
      const origR = window.renderSettings;
      window.renderSettings = function () { const r = origR.apply(this, arguments); try { sync(); } catch (_) {} return r; };
    }
    // launch-mode.js and the reach check update the real controls asynchronously; follow them.
    const watch = ["launchModeBox", "settingPreset", "settingDisplayMode", "settingWindowSize", "settingFpsCap"].map(byId).filter(Boolean);
    const mo = new MutationObserver(() => { if (document.body.dataset.settingsMode !== "advanced") sync(); });
    watch.forEach((n) => mo.observe(n, { attributes: true, attributeFilter: ["class", "disabled"], childList: true }));
    document.addEventListener("change", (e) => { if (e.target?.closest?.("#tab-settings") && !e.target.closest("#settingsSimple")) setTimeout(sync, 50); });
    setMode(getMode(), false);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
  window.VDSettingsMode = { setMode, sync };
})();
