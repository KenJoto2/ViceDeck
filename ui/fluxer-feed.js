/* ViceDeck - World tab, Fluxer edition (read-only).
 * Shows recent messages from your Fluxer community's channels inside the deck.
 * Reads from the feed relay (fluxer/feed-relay), which holds the bot token. Nothing secret ships here.
 * Reuses the styles in world-chat.css.
 */
(() => {
  "use strict";
  const CFG = window.VICEDECK_FLUXER_CONFIG || {};
  const FEED = String(CFG.feedUrl || "").replace(/\/+$/, "");
  const INVITE = CFG.inviteUrl || "";
  const REFRESH_MS = 15000;
  const $id = (id) => document.getElementById(id);
  const h = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const hue = (s) => [...String(s)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);
  const S = { channels: [], active: "general", msgs: {}, error: "", visible: false, timer: null, loading: false };

  function openExternal(url) {
    if (!/^https?:\/\//i.test(url)) return;
    if (typeof window.api === "function" && !(typeof PAGES_MODE !== "undefined" && PAGES_MODE)) {
      Promise.resolve(window.api("/api/open-external", "POST", { url })).catch(() => window.open(url, "_blank", "noopener,noreferrer"));
    } else window.open(url, "_blank", "noopener,noreferrer");
  }

  function fmt(text) {
    let out = "";
    let last = 0;
    const md = (s) => h(s)
      .replace(/```([\s\S]*?)```/g, '<pre class="wc-code"><code>$1</code></pre>')
      .replace(/`([^`\n]+)`/g, '<code class="wc-icode">$1</code>')
      .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|\s)\*([^*\n]+)\*(?=\s|$)/g, "$1<em>$2</em>")
      .replace(/~~([^~\n]+)~~/g, "<s>$1</s>")
      .replace(/\|\|([^|\n]+)\|\|/g, '<span class="wc-spoiler" data-act="spoiler">$1</span>')
      .replace(/(^|\n)&gt; ([^\n]*)/g, '$1<span class="wc-quote">$2</span>');
    for (const m of String(text).matchAll(/\bhttps?:\/\/[^\s<>"'`]+/g)) {
      const u = m[0].replace(/[),.;:!?\]]+$/, "");
      out += md(text.slice(last, m.index)) + `<a class="wc-link" href="#" data-act="link" data-href="${h(u)}">${h(u)}</a>`;
      last = m.index + u.length;
    }
    return out + md(text.slice(last));
  }

  function build() {
    const pane = $id(CFG.mountId || "tab-world");
    if (!pane || $id("wcRoot")) return;
    pane.innerHTML = `<div class="wc-root fx-skin" id="wcRoot">
      <aside class="wc-rail"><div class="wc-rail-head"><span class="wc-globe">◍</span><span>WORLD</span><span class="wc-status-dot" id="wcStatusDot"></span></div>
        <div class="wc-rail-label">FLUXER CHANNELS</div><div class="wc-chan-list" id="wcChanList"></div>
        <div class="wc-me"><div class="wc-me-text"><strong>Live from Fluxer</strong><span class="wc-fp">Read-only in the deck</span></div>
        ${INVITE ? '<button class="wc-btn grad wc-me-cta" data-act="join">Chat on Fluxer ↗</button>' : ""}</div></aside>
      <div class="wc-main"><div class="wc-head" id="wcHead"></div><div class="wc-body"><div class="wc-center">
        <div class="wc-list" id="wcList"></div>
        <div class="wc-composer">${INVITE ? `<div class="wc-cta"><span>This is a live view of the ViceDeck Fluxer. Join to post, react and get roles.</span><button class="wc-btn grad" data-act="join">Open Fluxer</button></div>` : ""}</div>
      </div></div></div></div>`;
    $id("wcRoot").addEventListener("click", (e) => {
      const el = e.target.closest("[data-act]");
      if (!el) return;
      const act = el.dataset.act;
      if (act === "chan") { S.active = el.dataset.ch; render(true); load(); }
      if (act === "join") openExternal(INVITE);
      if (act === "link") { e.preventDefault(); openExternal(el.dataset.href); }
      if (act === "spoiler") el.classList.add("revealed");
      if (act === "retry") load();
    });
  }

  function render(stick) {
    const list = $id("wcList");
    if (!list) return;
    const atBottom = stick || list.scrollHeight - list.scrollTop - list.clientHeight < 60;
    $id("wcStatusDot").className = `wc-status-dot ${S.error ? "off" : S.channels.length ? "live" : "wait"}`;
    $id("wcChanList").innerHTML = (S.channels.length ? S.channels : [{ name: S.active }]).map((c) =>
      `<button class="wc-chan${c.name === S.active ? " active" : ""}" data-act="chan" data-ch="${h(c.name)}"><span class="wc-hash">#</span><span class="wc-chan-name">${h(c.name)}</span></button>`).join("");
    $id("wcHead").innerHTML = `<div class="wc-head-left"><span class="wc-hash big">#</span><strong>${h(S.active)}</strong><span class="wc-sep"></span><span class="wc-topic">Live from the ViceDeck Fluxer · updates every 15s</span></div>`;
    const msgs = S.msgs[S.active] || [];
    if (!FEED) {
      list.innerHTML = `<div class="wc-empty"><div class="wc-empty-ico">◍</div><h3>Join the ViceDeck community on Fluxer</h3><p>Releases, builds, mods and help, all in one place.</p>${INVITE ? '<button class="wc-btn grad" data-act="join">Join on Fluxer ↗</button>' : ""}</div>`;
      return;
    }
    if (S.error && !msgs.length) {
      list.innerHTML = `<div class="wc-empty"><div class="wc-empty-ico">◍</div><h3>Can't reach the Community feed</h3><p>${h(S.error)}</p><button class="wc-btn" data-act="retry">Retry</button></div>`;
      return;
    }
    if (!msgs.length) {
      list.innerHTML = `<div class="wc-empty"><div class="wc-spinner"></div><h3>Loading #${h(S.active)}…</h3></div>`;
      return;
    }
    let html = "";
    let prev = null;
    for (const m of msgs) {
      const compact = prev && prev.uid === m.uid && prev.name === m.name && !m.reply && m.ts - prev.ts < 420000;
      const time = new Date(m.ts).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
      const embeds = m.embeds.map((e) => `<div class="wc-card"><div class="wc-card-body">${e.title ? (e.url ? `<a href="#" class="wc-card-title" data-act="link" data-href="${h(e.url)}">${h(e.title)}</a>` : `<div class="wc-card-title">${h(e.title)}</div>`) : ""}${e.description ? `<div class="wc-card-desc">${fmt(e.description)}</div>` : ""}</div></div>`).join("");
      const reacts = m.reactions.length ? `<div class="wc-reacts">${m.reactions.map((r) => `<span class="wc-react">${h(r.emoji)} <span>${r.count}</span></span>`).join("")}</div>` : "";
      const files = m.files ? `<div class="wc-muted-sm" style="padding:0">📎 ${m.files} attachment${m.files > 1 ? "s" : ""} (open in Fluxer)</div>` : "";
      const body = `${m.text ? `<div class="wc-text">${fmt(m.text)}</div>` : ""}${embeds}${files}${reacts}`;
      if (compact) html += `<div class="wc-msg compact"><span class="wc-hover-time">${h(time)}</span><div class="wc-msg-body">${body}</div></div>`;
      else {
        const reply = m.reply ? `<div class="wc-reply-ref"><span class="wc-reply-curve"></span><strong>@${h(m.reply.name)}</strong> <span>${h(m.reply.text)}</span></div>` : "";
        const ini = h(m.name.replace(/[^A-Za-z0-9]/g, "").slice(0, 2).toUpperCase() || "?");
        html += `<div class="wc-msg">${reply}<div class="wc-msg-row"><div class="wc-avatar" style="--wc-h:${hue(m.name)}">${ini}</div><div class="wc-msg-body">
          <div class="wc-meta"><span class="wc-name" style="--wc-h:${hue(m.name)}">${h(m.name)}</span>${m.bot ? '<span class="wc-badge mod">BOT</span>' : ""}<span class="wc-time">${h(new Date(m.ts).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }))}</span></div>${body}</div></div></div>`;
      }
      prev = m;
    }
    list.innerHTML = html;
    if (atBottom) list.scrollTop = list.scrollHeight;
  }

  async function load() {
    if (!FEED || S.loading) return;
    S.loading = true;
    try {
      if (!S.channels.length) {
        const c = await (await fetch(`${FEED}/channels`, { cache: "no-store" })).json();
        S.channels = c.channels || [];
        if (S.channels.length && !S.channels.find((x) => x.name === S.active)) S.active = S.channels[0].name;
      }
      const r = await fetch(`${FEED}/feed/${encodeURIComponent(S.active)}`);
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
      S.msgs[S.active] = data.messages || [];
      S.error = "";
    } catch (err) {
      S.error = String(err.message || err);
    } finally {
      S.loading = false;
      render(false);
    }
  }

  function setVisible(v) {
    S.visible = v;
    clearInterval(S.timer);
    const stage = document.querySelector(".stage");
    if (v) {
      if (!CFG.mountId) stage?.classList.add("flush-stage");
      load();
      S.timer = setInterval(() => { if (document.visibilityState !== "hidden") load(); }, REFRESH_MS);
    }
  }

  function init() {
    const pane = $id(CFG.mountId || "tab-world");
    if (!pane) return;
    build();
    render(true);
    window.ViceDeckFluxer = { setVisible, reload: load };
    if (CFG.mountId) return; // the host page decides when the feed is visible
    new MutationObserver(() => setVisible(pane.classList.contains("active"))).observe(pane, { attributes: true, attributeFilter: ["class"] });
    if (pane.classList.contains("active")) setVisible(true);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
