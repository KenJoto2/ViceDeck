/* ViceDeck hosted bridge (Phase 17).
 *
 * On the web link (GitHub Pages) this lets the page drive the ViceDeck service running on this PC:
 *   1. "Connect to my PC" finds ViceDeck on http://127.0.0.1:18420 (or starts it with a vicedeck:// link).
 *   2. The page asks to pair; the ViceDeck window shows the same 4-letter code and an Allow button.
 *   3. Once allowed, the page keeps a pairing token and every /api/ call goes to the local service,
 *      so the full app (PLAY, settings, engines, mods) works from the link. No code changes elsewhere:
 *      fetch() and EventSource are routed here before app.js loads.
 * Served by the local service itself, this file only shows the approval prompt and the paired-sites card.
 * Server side: app/hosted_bridge.py. Must load before app.js.
 */
(function () {
  "use strict";
  const meta = document.querySelector('meta[name="vicedeck-backend"]');
  const servedLive = (meta?.content || "static") === "live";
  const KEY = "vd_bridge";
  const OFFLINE_KEY = "vd_bridge_offline";
  const DEFAULT_BASE = "http://127.0.0.1:18420";
  const HDR = "X-ViceDeck-Pair";
  const store = {
    get() { try { const v = JSON.parse(localStorage.getItem(KEY) || "null"); return v && v.token && v.base ? v : null; } catch (_) { return null; } },
    set(v) { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (_) {} },
    clear() { try { localStorage.removeItem(KEY); } catch (_) {} },
    offline(v) { try { if (v === undefined) return sessionStorage.getItem(OFFLINE_KEY) === "1"; if (v) sessionStorage.setItem(OFFLINE_KEY, "1"); else sessionStorage.removeItem(OFFLINE_KEY); } catch (_) {} return false; },
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const timeout = (ms) => (typeof AbortSignal !== "undefined" && AbortSignal.timeout ? AbortSignal.timeout(ms) : undefined);

  function css() {
    if (document.getElementById("vdbCss")) return;
    const s = document.createElement("style");
    s.id = "vdbCss";
    s.textContent = `
.vdb-bar{position:fixed;left:16px;right:16px;top:64px;margin:0 auto;width:max-content;z-index:9000;display:flex;gap:10px;align-items:center;flex-wrap:wrap;justify-content:center;
  max-width:calc(100vw - 32px);padding:10px 12px 10px 16px;border-radius:14px;background:#22242c;color:#f2f5fa;border:1px solid #3a3d48;box-shadow:0 10px 30px rgba(0,0,0,.45);font:14px/1.35 system-ui,sans-serif}
.vdb-bar b{color:#fff}.vdb-bar .vdb-x{background:none;border:0;color:#9aa0ad;font-size:18px;cursor:pointer;padding:0 4px}
.vdb-btn{white-space:nowrap;border:0;border-radius:10px;padding:8px 14px;font-weight:600;cursor:pointer;background:#353845;color:#f2f5fa;font:600 14px system-ui,sans-serif;text-decoration:none;display:inline-block}
.vdb-btn.go{background:#e85d99;color:#fff}.vdb-btn:hover{filter:brightness(1.12)}.vdb-btn[disabled]{opacity:.5;cursor:default}
.vdb-ok{display:inline-block;width:8px;height:8px;border-radius:50%;background:#38d96b;margin-right:2px}
.vdb-modal{position:fixed;inset:0;z-index:9500;background:rgba(8,9,12,.72);display:flex;align-items:center;justify-content:center;padding:16px}
.vdb-card{width:min(460px,100%);background:#1d1f26;color:#f2f5fa;border:1px solid #3a3d48;border-radius:16px;padding:22px;box-shadow:0 20px 60px rgba(0,0,0,.5);font:15px/1.45 system-ui,sans-serif}
.vdb-card h3{margin:0 0 8px;font-size:19px}.vdb-card p{margin:8px 0;color:#c9ced8}.vdb-card ol{margin:8px 0 0 18px;padding:0;color:#c9ced8}.vdb-card li{margin:4px 0}
.vdb-code{font:700 34px/1 ui-monospace,Consolas,monospace;letter-spacing:.25em;text-align:center;margin:14px 0;color:#fff}
.vdb-row{display:flex;gap:10px;justify-content:flex-end;flex-wrap:wrap;margin-top:16px}
.vdb-small{font-size:13px;color:#9aa0ad}
.vdb-spin{display:inline-block;width:14px;height:14px;border:2px solid #555a68;border-top-color:#e85d99;border-radius:50%;animation:vdbspin 1s linear infinite;vertical-align:-2px;margin-right:6px}
@keyframes vdbspin{to{transform:rotate(360deg)}}
.vdb-pairs{margin:6px 0 0;padding:0;list-style:none}.vdb-pairs li{display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid #2c2f39}`;
    document.head.appendChild(s);
  }

  function modal(html) {
    css();
    closeModal();
    const m = document.createElement("div");
    m.className = "vdb-modal";
    m.id = "vdbModal";
    m.innerHTML = `<div class="vdb-card" role="dialog" aria-modal="true">${html}</div>`;
    document.body.appendChild(m);
    return m;
  }
  function closeModal() { document.getElementById("vdbModal")?.remove(); }
  function toast(msg) { if (typeof window.showToast === "function") window.showToast(msg); }

  // ==================================================================================================
  // Local window: approve pairing requests, list / unpair sites.
  // ==================================================================================================
  if (servedLive) {
    const seen = new Set();
    let busy = false;
    const call = async (path, method = "GET", body = null) => {
      try {
        const opts = { method, credentials: "same-origin", cache: "no-store", headers: {} };
        if (body) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
        const r = await fetch(path, opts);
        return await r.json();
      } catch (_) { return { ok: false }; }
    };
    async function checkPending() {
      if (busy || document.getElementById("vdbModal")) return;
      const r = await call("/api/pair/pending");
      const req = (r.pending || []).find((p) => !seen.has(p.id));
      if (!req) return;
      seen.add(req.id);
      busy = true;
      const m = modal(`
        <h3>Allow this website to run ViceDeck?</h3>
        <p><b>${esc(req.origin)}</b> wants to control ViceDeck on this PC from your browser: start the game, change settings and download engines.</p>
        <p>Only allow it if you just clicked <b>Connect to my PC</b> on that page and it shows this code:</p>
        <div class="vdb-code">${esc(req.code)}</div>
        <p class="vdb-small">You can unpair it any time in Settings.</p>
        <div class="vdb-row"><button class="vdb-btn" data-a="deny">Deny</button><button class="vdb-btn go" data-a="allow">Allow</button></div>`);
      m.addEventListener("click", async (ev) => {
        const a = ev.target?.dataset?.a;
        if (!a) return;
        ev.target.disabled = true;
        const res = await call("/api/pair/decide", "POST", { id: req.id, allow: a === "allow" });
        closeModal();
        busy = false;
        toast(res.ok ? (a === "allow" ? `${req.origin} can now run ViceDeck. Go back to that page.` : "Pairing denied.") : (res.error || "That request expired."));
        renderPairsCard();
      });
    }
    async function renderPairsCard() {
      const host = document.getElementById("settingsSimple");
      if (!host) return;
      let card = document.getElementById("vdbPairsCard");
      if (!card) {
        card = document.createElement("div");
        card.id = "vdbPairsCard";
        card.className = "grey-card ss-card";
        host.appendChild(card);
      }
      const r = await call("/api/pair/list");
      const pairs = r.pairs || [];
      card.innerHTML = `<div class="card-head"><span>Web link</span></div>
        <div class="ss-body" style="padding:12px 16px">
          <p class="vdb-small" style="margin:0 0 6px">Websites you allowed to run ViceDeck from the browser (${esc((r.allowed_origins || []).join(", ") || "none allowed")}).</p>
          ${pairs.length ? `<ul class="vdb-pairs">${pairs.map((p) => `<li><span>${esc(p.origin)}</span><span class="vdb-small">since ${esc(new Date((p.created || 0) * 1000).toLocaleDateString())}</span></li>`).join("")}</ul>
          <div style="margin-top:10px"><button class="raised-btn raised-sm" id="vdbUnpairAll" type="button">Unpair all websites</button></div>` : `<p class="vdb-small" style="margin:0">No websites are paired.</p>`}
        </div>`;
      card.querySelector("#vdbUnpairAll")?.addEventListener("click", async () => {
        const res = await call("/api/pair/revoke", "POST", {});
        toast(res.ok ? "All websites unpaired." : (res.error || "Could not unpair."));
        renderPairsCard();
      });
    }
    window.addEventListener("DOMContentLoaded", () => {
      checkPending();
      renderPairsCard();
      setInterval(() => { if (!document.hidden) checkPending(); }, 4000);
      let tries = 0;
      const attach = setInterval(() => {
        if (window.VD_EVENTS) { clearInterval(attach); window.VD_EVENTS.addEventListener("pair_request", () => checkPending()); }
        else if (++tries > 40) clearInterval(attach);
      }, 500);
    });
    return;
  }

  // ==================================================================================================
  // Web link (GitHub Pages or any static host).
  // ==================================================================================================
  const api = { live: false, base: "", connect: () => openConnect(), disconnect };
  window.VDBridge = api;

  async function hello(base, token) {
    const headers = token ? { [HDR]: token } : {};
    const r = await fetch(base + "/api/hello", { headers, mode: "cors", credentials: "omit", cache: "no-store", signal: timeout(2500) });
    const d = await r.json();
    if (!d || d.vicedeck !== true) throw new Error("not ViceDeck");
    return d;
  }

  function installRouting(base, token) {
    const nativeFetch = window.fetch.bind(window);
    window.fetch = function (input, init) {
      if (typeof input === "string" && input.startsWith("/api/")) {
        const opts = Object.assign({}, init || {});
        const headers = new Headers(opts.headers || {});
        headers.set(HDR, token);
        opts.headers = headers;
        opts.mode = "cors";
        opts.credentials = "omit";
        return nativeFetch(base + input, opts).then((res) => {
          if (res.status === 401 || res.status === 403) { store.clear(); }
          return res;
        }, (err) => { showOfflineBar(); throw err; });
      }
      return nativeFetch(input, init);
    };
    const NativeES = window.EventSource;
    if (NativeES) {
      const Routed = function (url, cfg) {
        let u = String(url);
        if (u.startsWith("/api/")) u = `${base}${u}${u.includes("?") ? "&" : "?"}pair=${encodeURIComponent(token)}`;
        return new NativeES(u, cfg);
      };
      Routed.prototype = NativeES.prototype;
      Routed.CONNECTING = 0; Routed.OPEN = 1; Routed.CLOSED = 2;
      window.EventSource = Routed;
    }
  }

  // Saved pairing: switch the page to live mode right away (scripts below read the meta tag), then verify.
  const saved = store.get();
  if (saved && !store.offline()) {
    api.live = true;
    api.base = saved.base;
    if (meta) meta.content = "live";
    installRouting(saved.base, saved.token);
    hello(saved.base, saved.token).then((d) => {
      if (!d.paired) { store.clear(); location.reload(); return; }
      window.addEventListener("load", () => setTimeout(() => toast("Connected to ViceDeck on this PC"), 600));
      if (d.version) api.version = d.version;
    }).catch(() => { store.offline(true); location.reload(); });
  }

  async function disconnect() {
    try { await fetch("/api/pair/forget", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); } catch (_) {}
    store.clear();
    store.offline(false);
    location.reload();
  }

  // --- bars ---------------------------------------------------------------------------------------
  function bar(html, id = "vdbBar") {
    css();
    document.getElementById("vdbBar")?.remove();
    const b = document.createElement("div");
    b.className = "vdb-bar";
    b.id = id;
    b.innerHTML = html + `<button class="vdb-x" title="Hide" aria-label="Hide">×</button>`;
    b.querySelector(".vdb-x").addEventListener("click", () => b.remove());
    document.body.appendChild(b);
    return b;
  }
  function showPreviewBar() {
    const off = store.offline() && store.get();
    const b = bar(off
      ? `<span><b>ViceDeck isn't running on this PC.</b> You're looking at the preview.</span>
         <button class="vdb-btn go" data-a="connect">Start ViceDeck</button>`
      : `<span><b>Preview.</b> Have ViceDeck on this PC? Run it from this page.</span>
         <button class="vdb-btn go" data-a="connect">Connect to my PC</button>
         <button class="vdb-btn" data-a="get">Get ViceDeck</button>`);
    b.addEventListener("click", (ev) => {
      const a = ev.target?.dataset?.a;
      if (a === "connect") openConnect();
      if (a === "get") openGet();
    });
  }
  let offlineShown = false;
  function showOfflineBar() {
    if (offlineShown || !document.body) return;
    offlineShown = true;
    const b = bar(`<span><b>Lost the connection to ViceDeck on this PC.</b></span>
      <button class="vdb-btn go" data-a="retry">Reconnect</button><button class="vdb-btn" data-a="preview">Use preview</button>`);
    b.addEventListener("click", async (ev) => {
      const a = ev.target?.dataset?.a;
      if (a === "preview") { store.offline(true); location.reload(); }
      if (a === "retry") {
        const s = store.get();
        try { if (s && (await hello(s.base, s.token)).paired) { location.reload(); return; } } catch (_) {}
        store.offline(true);
        openConnect();
      }
    });
    setTimeout(() => { offlineShown = false; }, 15000);
  }

  // --- connect flow -------------------------------------------------------------------------------
  let flowId = 0;
  function nonce() {
    const a = new Uint8Array(24);
    crypto.getRandomValues(a);
    return btoa(String.fromCharCode(...a)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  async function find(base) {
    try { return await hello(base); } catch (_) { return null; }
  }
  function startViaProtocol() {
    const a = document.createElement("a");
    a.href = "vicedeck://start";
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  async function openConnect() {
    const my = ++flowId;
    const base = store.get()?.base || DEFAULT_BASE;
    const step = (html) => { if (my === flowId) { const m = modal(html); m.addEventListener("click", onClick); } };
    const cancelBtn = `<button class="vdb-btn" data-a="cancel">Cancel</button>`;
    function onClick(ev) {
      const a = ev.target?.dataset?.a;
      if (a === "cancel") { flowId++; closeModal(); }
      if (a === "retry") openConnect();
      if (a === "get") { flowId++; openGet(); }
      if (a === "start") startFlow();
    }
    step(`<h3>Connect to ViceDeck on this PC</h3><p><span class="vdb-spin"></span>Looking for ViceDeck…</p>
      <p class="vdb-small">Your browser may ask to let this site reach devices on your network. Choose <b>Allow</b>: it only talks to ViceDeck on this PC.</p>
      <div class="vdb-row">${cancelBtn}</div>`);
    let info = await find(base);
    if (my !== flowId) return;
    if (!info) return startFlow();
    return pairFlow(info);

    async function startFlow() {
      step(`<h3>Starting ViceDeck…</h3><p><span class="vdb-spin"></span>If your browser asks to open <b>ViceDeck</b>, choose <b>Open</b>.</p>
        <p class="vdb-small">Nothing happening? ViceDeck isn't installed yet, or it's an older copy: run <b>Launch-ViceDeck.bat</b> once and this button works from then on.</p>
        <div class="vdb-row">${cancelBtn}<button class="vdb-btn" data-a="get">Get ViceDeck</button></div>`);
      startViaProtocol();
      for (let i = 0; i < 30 && my === flowId; i++) {
        await sleep(1500);
        info = await find(base);
        if (info) return pairFlow(info);
      }
      if (my !== flowId) return;
      step(`<h3>ViceDeck didn't answer</h3>
        <ol><li>Run <b>Launch-ViceDeck.bat</b> in your ViceDeck folder (or get it below).</li>
        <li>Wait for its window, then press <b>Try again</b>.</li>
        <li>If it's running and this still fails, your browser may be blocking it: click the icon left of the address bar, open <b>Site settings</b> and allow <b>Local network access</b>.</li></ol>
        <div class="vdb-row">${cancelBtn}<button class="vdb-btn" data-a="get">Get ViceDeck</button><button class="vdb-btn go" data-a="retry">Try again</button></div>`);
    }

    async function pairFlow(found) {
      const savedPair = store.get();
      if (savedPair && savedPair.base === base) {
        try { if ((await hello(base, savedPair.token)).paired) { store.offline(false); location.reload(); return; } } catch (_) {}
        store.clear();
      }
      if (found.hosted_allowed === false) {
        return step(`<h3>This site isn't allowed</h3><p>ViceDeck on this PC only pairs with its own web link. Add <b>${esc(location.origin)}</b> to <code>hosted_origins</code> in config.json if this is your fork.</p><div class="vdb-row">${cancelBtn}</div>`);
      }
      if (!found.pairing) {
        return step(`<h3>Update ViceDeck first</h3><p>The ViceDeck on this PC (${esc(found.version || "older version")}) is older than this page and can't pair yet. Open it and press <b>Update</b>, then try again.</p>
          <div class="vdb-row">${cancelBtn}<button class="vdb-btn go" data-a="retry">Try again</button></div>`);
      }
      const n = nonce();
      const post = async (path, body) => {
        const r = await fetch(base + path, { method: "POST", mode: "cors", credentials: "omit", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: timeout(4000) });
        return r.json();
      };
      let req;
      try { req = await post("/api/pair/request", { nonce: n, label: navigator.userAgentData?.brands?.[0]?.brand || "Browser" }); } catch (_) { req = { ok: false, error: "ViceDeck stopped answering." }; }
      if (!req.ok) return step(`<h3>Couldn't pair</h3><p>${esc(req.error || "Unknown error")}</p><div class="vdb-row">${cancelBtn}<button class="vdb-btn go" data-a="retry">Try again</button></div>`);
      step(`<h3>Approve in the ViceDeck window</h3><p>The ViceDeck window on this PC is asking to allow this page. Check that it shows this code, then press <b>Allow</b>.</p>
        <div class="vdb-code">${esc(req.code)}</div><p class="vdb-small"><span class="vdb-spin"></span>Waiting for you to approve…</p><div class="vdb-row">${cancelBtn}</div>`);
      const until = Date.now() + (req.expires_in || 180) * 1000;
      while (my === flowId && Date.now() < until) {
        await sleep(1200);
        let c;
        try {
          const r = await fetch(`${base}/api/pair/claim?nonce=${encodeURIComponent(n)}`, { mode: "cors", credentials: "omit", cache: "no-store", signal: timeout(3000) });
          c = await r.json();
        } catch (_) { continue; }
        if (c.state === "granted" && c.token) {
          store.set({ base, token: c.token, paired_at: Date.now() });
          store.offline(false);
          step(`<h3>Connected</h3><p>This page now runs ViceDeck on your PC. Loading…</p>`);
          setTimeout(() => location.reload(), 500);
          return;
        }
        if (c.state === "denied") return step(`<h3>Pairing was denied</h3><p>Nothing changed on your PC.</p><div class="vdb-row">${cancelBtn}<button class="vdb-btn go" data-a="retry">Try again</button></div>`);
        if (c.state === "expired") break;
      }
      if (my === flowId) step(`<h3>Pairing timed out</h3><p>No answer came from the ViceDeck window.</p><div class="vdb-row">${cancelBtn}<button class="vdb-btn go" data-a="retry">Try again</button></div>`);
    }
  }

  async function openGet() {
    let url = "";
    try { if (typeof resolvePagesDownloadTargetV2 === "function") url = (await resolvePagesDownloadTargetV2())?.url || ""; } catch (_) {}
    if (!url) url = "https://github.com/KenJoto2/ViceDeck/archive/refs/heads/main.zip";
    const m = modal(`<h3>Get ViceDeck</h3>
      <ol><li><a class="vdb-btn go" href="${esc(url)}" download>Download ViceDeck (ZIP)</a></li>
      <li>Right-click the ZIP, choose <b>Extract All</b>, open the folder.</li>
      <li>Double-click <b>Launch-ViceDeck.bat</b>. It needs Python 3.10+ (it tells you if it's missing).</li>
      <li>Come back here and press <b>Connect to my PC</b>. From then on this page can start ViceDeck for you.</li></ol>
      <div class="vdb-row"><button class="vdb-btn" data-a="close">Close</button><button class="vdb-btn go" data-a="connect">Connect to my PC</button></div>`);
    m.addEventListener("click", (ev) => {
      const a = ev.target?.dataset?.a;
      if (a === "close") closeModal();
      if (a === "connect") openConnect();
    });
  }

  window.addEventListener("DOMContentLoaded", () => {
    if (!api.live) { setTimeout(showPreviewBar, 900); return; }
    const host = document.getElementById("settingsSimple");
    if (!host) return;
    const card = document.createElement("div");
    card.className = "grey-card ss-card";
    card.innerHTML = `<div class="card-head"><span>Web link</span></div>
      <div class="ss-body" style="padding:12px 16px"><p class="vdb-small" style="margin:0 0 8px"><span class="vdb-ok"></span> This page is running ViceDeck on your PC (${esc(api.base)}).</p>
      <button class="raised-btn raised-sm" type="button" id="vdbDisconnect">Disconnect this browser</button></div>`;
    host.appendChild(card);
    css();
    card.querySelector("#vdbDisconnect").addEventListener("click", disconnect);
  });
})();
