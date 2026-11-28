/* ViceDeck Home stage: animated background, Home tray, background settings (Phase 7).
 * Background sources (STATE.config.ui_customization.home_bg):
 *   "default" -> ui/assets/home-bg/default.jpg (the shipped image; delete or replace that one file to change it)
 *   "skyline" -> ui/assets/hero-simple.jpg (ViceDeck's own skyline, also the fallback when an image is missing)
 *   "custom"  -> your own image, stored by the server in workspace/user/home-bg.* (survives updates)
 * Motion is transform/opacity only, pauses while a game runs, when Home is hidden or the window is in the
 * background, and is off for prefers-reduced-motion. Server: /api/ui/background* in app/server.py. */
(function () {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const toast = (m) => (typeof showToast === "function" ? showToast(m) : console.log(m));
  const SRC = { default: "assets/home-bg/default.jpg", skyline: "assets/hero-simple.jpg" };
  const FALLBACK = SRC.skyline;
  const reduceMq = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false, addEventListener() {} };
  let shownUrl = "";
  let wantUrl = "";

  const uc = () => (typeof STATE !== "undefined" && STATE?.config?.ui_customization) || {};
  const pages = () => typeof PAGES_MODE !== "undefined" && PAGES_MODE;

  function urlFor(c) {
    const info = (typeof STATE !== "undefined" && STATE?.home_bg) || {};
    if (c.home_bg === "custom" && info.custom && !pages()) return `/api/ui/background?v=${Number(info.v) || 0}`;
    return SRC[c.home_bg] || SRC.default;
  }

  function setImage(url) {
    const img = byId("homeBgImg");
    if (!img || url === wantUrl) return;
    wantUrl = url;
    const probe = new Image();
    probe.onload = () => {
      if (wantUrl !== url) return;
      img.style.setProperty("--home-bg-url", `url("${url}")`); shownUrl = url;
      document.documentElement.style.setProperty("--shell-bg-url", `url("${url}")`); // frosted sidebar uses the same picture

      byId("homeBg")?.classList.toggle("scene-sky", url === SRC.default || url === SRC.skyline);
      layoutPalms();
    };
    probe.onerror = () => { if (wantUrl === url && url !== FALLBACK) { wantUrl = ""; setImage(FALLBACK); } };
    probe.src = url;
  }

  // Palm sway (default art only): each crown is the same picture, masked to that crown and rocked a fraction of a
  // degree around its trunk base. Crown positions are in source-image pixels and mapped through background "cover".
  const ART = { w: 1376, h: 768, posY: 0.62, palms: [
    { x: 745, y: 215, r: 120, bx: 770, by: 515, amp: 0.55, dur: 7.5 },
    { x: 848, y: 282, r: 92, bx: 812, by: 505, amp: 0.7, dur: 6.2 },
    { x: 395, y: 272, r: 88, bx: 405, by: 498, amp: 0.65, dur: 6.8 },
    { x: 178, y: 288, r: 78, bx: 168, by: 470, amp: 0.75, dur: 5.9 },
    { x: 1292, y: 322, r: 92, bx: 1305, by: 500, amp: 0.6, dur: 7.1 },
    { x: 712, y: 352, r: 62, bx: 720, by: 495, amp: 0.8, dur: 5.4 },
  ] };

  function layoutPalms() {
    const img = byId("homeBgImg"), box = byId("homeBgPalms");
    if (!img || !box) return;
    const on = shownUrl === SRC.default;
    box.classList.toggle("hidden", !on);
    if (!on) return;
    const W = img.clientWidth, H = img.clientHeight;
    if (!W || !H) return;
    const k = Math.max(W / ART.w, H / ART.h);           // background-size: cover
    const ox = (W - ART.w * k) / 2, oy = (H - ART.h * k) * ART.posY;  // background-position: center 62%
    if (box.childElementCount !== ART.palms.length) box.innerHTML = ART.palms.map(() => '<div class="palm"></div>').join("");
    [...box.children].forEach((el, i) => {
      const p = ART.palms[i];
      const cx = ox + p.x * k, cy = oy + p.y * k, r = p.r * k;
      el.style.cssText = `--cx:${cx.toFixed(0)}px;--cy:${cy.toFixed(0)}px;--r:${r.toFixed(0)}px;--amp:${p.amp}deg;--dur:${p.dur}s;--delay:${(-i * 1.7).toFixed(1)}s;`
        + `transform-origin:${(ox + p.bx * k).toFixed(0)}px ${(oy + p.by * k).toFixed(0)}px;`;
    });
  }

  function moving(c) {
    return (c.home_bg_motion || "drift") === "drift" && !reduceMq.matches;
  }

  function syncMotion() {
    const bg = byId("homeBg"), img = byId("homeBgImg");
    if (!bg || !img) return;
    const c = uc();
    const on = moving(c);
    img.classList.toggle("drift", on);
    bg.classList.toggle("moving", on);
    const homeVisible = byId("tab-home")?.classList.contains("active");
    const running = typeof STATE !== "undefined" && STATE?.status === "RUNNING";
    // Never compete with the game for the GPU.
    bg.classList.toggle("paused", !on || running || document.hidden || !homeVisible);
    if (!on) { img.style.removeProperty("--px"); img.style.removeProperty("--py"); }
  }

  function apply(c) {
    c = c || uc();
    setImage(urlFor(c));
    const dim = Math.max(0, Math.min(70, Number(c.home_bg_dim ?? 30))) / 100;
    byId("homeBgScrim")?.style.setProperty("--bg-dim", dim.toFixed(2));
    syncMotion();
  }

  // Gentle parallax: the image follows the pointer by a few pixels (one rAF per frame at most).
  let raf = 0, tx = 0, ty = 0;
  function onMove(e) {
    if (!moving(uc())) return;
    const pane = byId("tab-home");
    if (!pane) return;
    const r = pane.getBoundingClientRect();
    tx = ((e.clientX - r.left) / r.width - 0.5) * -14;
    ty = ((e.clientY - r.top) / r.height - 0.5) * -8;
    if (!raf) raf = requestAnimationFrame(() => {
      raf = 0;
      const img = byId("homeBgImg");
      if (img) { img.style.setProperty("--px", `${tx.toFixed(1)}px`); img.style.setProperty("--py", `${ty.toFixed(1)}px`); }
    });
  }

  // ----- Home tray: quick mods and community open on demand -----------------------------------------
  function counts() {
    const mods = (typeof STATE !== "undefined" && STATE?.config?.mods) || [];
    const on = mods.filter((m) => m.enabled).length;
    const mc = byId("homeModsCount");
    if (mc) mc.textContent = mods.length ? `${on} of ${mods.length} on` : "none";
    const chat = typeof CHAT !== "undefined" ? CHAT : null;
    const peers = Number(chat?.peers?.length || 0);
    const cc = byId("homeChatCount");
    if (cc) cc.textContent = peers ? `${peers} online` : "offline";
  }

  function toggleTray(which) {
    ["mods", "chat"].forEach((k) => {
      const tab = document.querySelector(`[data-home-tray="${k}"]`);
      const panel = byId(k === "mods" ? "homeTrayMods" : "homeTrayChat");
      const open = k === which && panel?.classList.contains("hidden");
      panel?.classList.toggle("hidden", !open);
      tab?.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  // ----- Settings → Customize → Home background -----------------------------------------------------
  function renderSettings() {
    const box = byId("homeBgCard");
    if (!box) return;
    const c = uc();
    const info = (typeof STATE !== "undefined" && STATE?.home_bg) || {};
    box.querySelectorAll("input[name=homeBgSrc]").forEach((r) => {
      r.checked = r.value === (c.home_bg || "default");
      if (r.value === "custom") r.disabled = !info.custom;
    });
    const prev = byId("homeBgPreview");
    if (prev) prev.style.backgroundImage = `url("${shownUrl || urlFor(c)}")`;
    const mot = byId("homeBgMotion");
    if (mot && document.activeElement !== mot) mot.value = c.home_bg_motion || "drift";
    const dim = byId("homeBgDim");
    if (dim && document.activeElement !== dim) dim.value = String(c.home_bg_dim ?? 30);
    const dv = byId("homeBgDimVal");
    if (dv) dv.textContent = `${dim ? dim.value : 30}%`;
    byId("homeBgClearBtn")?.classList.toggle("hidden", !info.custom);
    const note = byId("homeBgNote");
    if (note) note.textContent = reduceMq.matches ? "Your system asks for reduced motion, so the background stays still." : "Drift pauses while a game is running, so it never takes GPU time from the game.";
  }

  async function save(patch) {
    const r = await api("/api/customize", "POST", patch);
    if (!r?.ok) { toast(r?.error || "Could not save the background setting."); return; }
    if (typeof STATE !== "undefined" && STATE?.config) STATE.config.ui_customization = r.ui_customization || { ...uc(), ...patch };
    apply(); renderSettings();
  }

  function shrink(file) {
    // Keep stored images small: at most 2560 px wide, re-encoded as JPEG.
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onerror = () => reject(new Error("Could not read the file."));
      fr.onload = () => {
        const im = new Image();
        im.onerror = () => reject(new Error("That file is not an image this window can open."));
        im.onload = () => {
          const scale = Math.min(1, 2560 / im.naturalWidth);
          const cv = document.createElement("canvas");
          cv.width = Math.round(im.naturalWidth * scale); cv.height = Math.round(im.naturalHeight * scale);
          cv.getContext("2d").drawImage(im, 0, 0, cv.width, cv.height);
          resolve(cv.toDataURL("image/jpeg", 0.86));
        };
        im.src = fr.result;
      };
      fr.readAsDataURL(file);
    });
  }

  async function upload(file) {
    if (!file) return;
    if (pages()) { toast("In the download, you can use your own image here. The web preview can't store files."); return; }
    try {
      const dataUrl = await shrink(file);
      const r = await api("/api/ui/background/upload", "POST", { data_url: dataUrl });
      if (r?.state && typeof STATE !== "undefined") STATE = r.state;
      toast(r?.ok ? "Home background updated." : (r?.error || "Could not use that image."));
      wantUrl = ""; apply(); renderSettings();
    } catch (e) { toast(e.message); }
  }

  function init() {
    const pane = byId("tab-home");
    pane?.addEventListener("pointermove", onMove, { passive: true });
    document.addEventListener("visibilitychange", syncMotion);
    let rz = 0;
    window.addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(layoutPalms, 150); }, { passive: true });
    reduceMq.addEventListener?.("change", () => { apply(); renderSettings(); });
    document.addEventListener("click", (e) => {
      const t = e.target;
      const tray = t?.closest?.("[data-home-tray]");
      if (tray) { toggleTray(tray.dataset.homeTray); return; }
      const more = byId("homeMoreMenu");
      if (more?.open && !t.closest("#homeMoreMenu")) more.open = false;
      if (t?.closest?.("#homeMoreMenu .home-more-pop button") && more) more.open = false;
      if (t?.closest?.("#homeBgSettingsBtn")) {
        if (typeof switchTab === "function") switchTab("settings");
        if (typeof switchSettingsSubTab === "function") switchSettingsSubTab("customize");
        setTimeout(() => byId("homeBgCard")?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
      }
      if (t?.closest?.("#homeBgPickBtn")) byId("homeBgFile")?.click();
      if (t?.closest?.("#homeBgClearBtn")) {
        api("/api/ui/background/clear", "POST", {}).then((r) => {
          if (r?.state && typeof STATE !== "undefined") STATE = r.state;
          toast(r?.message || r?.error || "Done."); wantUrl = ""; apply(); renderSettings();
        });
      }
    });
    document.addEventListener("change", (e) => {
      const t = e.target;
      if (t?.name === "homeBgSrc") save({ home_bg: t.value });
      else if (t?.id === "homeBgMotion") save({ home_bg_motion: t.value });
      else if (t?.id === "homeBgDim") save({ home_bg_dim: Number(t.value) });
      else if (t?.id === "homeBgFile") { upload(t.files?.[0]); t.value = ""; }
    });
    byId("homeBgDim")?.addEventListener("input", (e) => {
      byId("homeBgScrim")?.style.setProperty("--bg-dim", (Number(e.target.value) / 100).toFixed(2));
      const dv = byId("homeBgDimVal"); if (dv) dv.textContent = `${e.target.value}%`;
    });

    // Re-apply after every full render and tab switch (both are globals in app.js).
    const wrap = (name, after) => {
      const orig = window[name];
      if (typeof orig !== "function" || orig._vdHomeBg) return;
      const w = function (...a) { const r = orig.apply(this, a); try { after(...a); } catch (_) {} return r; };
      w._vdHomeBg = true; w._vdWrapped = orig._vdWrapped;
      window[name] = w;
    };
    wrap("renderAll", () => { apply(); counts(); renderSettings(); });
    wrap("switchTab", (tab) => { syncMotion(); if (tab === "home") layoutPalms(); });
    apply(); counts(); renderSettings();
  }

  window.vdHomeBg = { apply, renderSettings };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
