/* ViceDeck - Messages > Community: a read-only view of the ViceDeck Fluxer.
 * Server header, every public channel by category, real avatars and role colours.
 * Reads from the feed relay (the bot token lives only on Cloudflare). Nothing secret ships here.
 */
(() => {
  "use strict";
  const CFG = window.VICEDECK_FLUXER_CONFIG || {};
  const FEED = String(CFG.feedUrl || "").replace(/\/+$/, "");
  const INVITE = CFG.inviteUrl || "";
  const REFRESH_MS = 15000;
  const KEY = "vd.fluxer.channel";
  const $id = (id) => document.getElementById(id);
  const h = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const hue = (s) => [...String(s)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);
  const safeColor = (c) => (/^#[0-9a-f]{6}$/i.test(c || "") ? c : "");
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "");
  let saved = "";
  try { saved = localStorage.getItem(KEY) || ""; } catch (_) { /* storage off */ }
  const S = { guild: null, groups: [], v1: false, active: saved, msgs: {}, hidden: {}, error: "", timer: null, loading: false, metaAt: 0 };

  function openExternal(url) {
    if (!safeUrl(url)) return;
    if (typeof window.api === "function" && !(typeof PAGES_MODE !== "undefined" && PAGES_MODE)) {
      Promise.resolve(window.api("/api/open-external", "POST", { url })).catch(() => window.open(url, "_blank", "noopener,noreferrer"));
    } else window.open(url, "_blank", "noopener,noreferrer");
  }

  // "💬┃general" -> { icon: "💬", label: "general" }
  function splitName(name) {
    const m = String(name).match(/^\s*([^\p{L}\p{N}\s]{1,8}?)\s*[┃|│❘丨]\s*(.+)$/u);
    return m ? { icon: m[1], label: m[2] } : { icon: "", label: String(name) };
  }
  const channels = () => S.groups.flatMap((g) => g.channels);
  const activeChan = () => channels().find((c) => c.id === S.active) || null;

  function fmt(text) {
    const md = (s) => h(s)
      .replace(/```([\s\S]*?)```/g, '<pre class="fx-code"><code>$1</code></pre>')
      .replace(/`([^`\n]+)`/g, '<code class="fx-icode">$1</code>')
      .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|\s)\*([^*\n]+)\*(?=\s|$)/g, "$1<em>$2</em>")
      .replace(/~~([^~\n]+)~~/g, "<s>$1</s>")
      .replace(/\|\|([^|\n]+)\|\|/g, '<span class="fx-spoiler" data-act="spoiler">$1</span>')
      .replace(/(^|\n)&gt; ([^\n]*)/g, '$1<span class="fx-quote">$2</span>')
      .replace(/\uE000([^\uE001]{1,60})\uE001/g, (_, t) => `<span class="fx-mention">${t[0] === "#" ? `#${splitName(t.slice(1)).label}` : t}</span>`);
    let out = "";
    let last = 0;
    const src = String(text);
    for (const m of src.matchAll(/\bhttps?:\/\/[^\s<>"'`\uE000\uE001]+/g)) {
      const u = m[0].replace(/[),.;:!?\]]+$/, "");
      out += md(src.slice(last, m.index)) + `<a class="fx-link" href="#" data-act="link" data-href="${h(u)}">${h(u.replace(/^https?:\/\/(www\.)?/, ""))}</a>`;
      last = m.index + u.length;
    }
    return out + md(src.slice(last));
  }

  function avatar(m) {
    const ini = h(String(m.name).replace(/[^\p{L}\p{N}]/gu, "").slice(0, 2).toUpperCase() || "?");
    const bg = safeColor(m.tint) ? `background:${m.tint}` : `--fx-h:${hue(m.name)}`;
    const img = safeUrl(m.avatar) ? `<img src="${h(m.avatar)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : "";
    return `<div class="fx-av" style="${bg}"><span>${ini}</span>${img}</div>`;
  }

  function build() {
    const pane = $id(CFG.mountId || "tab-world");
    if (!pane || $id("fxRoot")) return;
    pane.innerHTML = `<div class="fx-root" id="fxRoot">
      <aside class="fx-rail">
        <div class="fx-server" id="fxServer"></div>
        <nav class="fx-chans" id="fxChans"></nav>
        ${INVITE ? '<button class="fx-join" data-act="join">Join the server <span>↗</span></button>' : ""}
      </aside>
      <section class="fx-main">
        <header class="fx-head" id="fxHead"></header>
        <div class="fx-list" id="fxList"></div>
        <button class="fx-composer" data-act="join" ${INVITE ? "" : "disabled"}><span class="fx-lock">🔒</span><span id="fxComposerText">Read-only here</span><strong>${INVITE ? "Join on Fluxer to chat" : ""}</strong></button>
      </section>
    </div>`;
    $id("fxRoot").addEventListener("click", (e) => {
      const el = e.target.closest("[data-act]");
      if (!el) return;
      const act = el.dataset.act;
      if (act === "chan") {
        S.active = el.dataset.ch;
        try { localStorage.setItem(KEY, S.active); } catch (_) { /* storage off */ }
        render(true); load();
      }
      if (act === "join") openExternal(INVITE);
      if (act === "link") { e.preventDefault(); openExternal(el.dataset.href); }
      if (act === "spoiler") el.classList.add("revealed");
      if (act === "retry") { S.metaAt = 0; load(); }
    });
  }

  function renderRail() {
    const g = S.guild;
    const ico = g && safeUrl(g.icon) ? `<img src="${h(g.icon)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : "";
    const stats = g && g.members ? `<span class="fx-stats">${g.online ? `<i class="fx-on"></i>${g.online.toLocaleString()} online · ` : ""}${g.members.toLocaleString()} members</span>` : `<span class="fx-stats">Fluxer community</span>`;
    $id("fxServer").innerHTML = `<div class="fx-gicon">${ico || "V"}</div><div class="fx-gtext"><strong>${h(g ? g.name : "ViceDeck")}</strong>${stats}</div>`;
    const groups = S.groups.length ? S.groups : [{ name: "", channels: [{ id: S.active || "general", name: "general" }] }];
    $id("fxChans").innerHTML = groups.map((grp) => `${grp.name ? `<div class="fx-cat">${h(splitName(grp.name).label)}</div>` : ""}${grp.channels.map((c) => {
      const n = splitName(c.name);
      return `<button class="fx-chan${c.id === S.active ? " active" : ""}" data-act="chan" data-ch="${h(c.id)}" title="${h(c.topic || "")}"><span class="fx-ci">${n.icon ? h(n.icon) : c.announce ? "📣" : "#"}</span><span class="fx-cn">${h(n.label)}</span></button>`;
    }).join("")}`).join("");
  }

  function render(stick) {
    const list = $id("fxList");
    if (!list) return;
    const atBottom = stick || list.scrollHeight - list.scrollTop - list.clientHeight < 80;
    renderRail();
    const ch = activeChan();
    const n = splitName(ch ? ch.name : S.active || "general");
    $id("fxHead").innerHTML = `<span class="fx-ci big">${n.icon ? h(n.icon) : "#"}</span><strong>${h(n.label)}</strong>${ch && ch.topic ? `<span class="fx-topic">${h(ch.topic)}</span>` : ""}<span class="fx-live ${S.error ? "off" : ""}" title="${S.error ? h(S.error) : "Updates every 15 seconds"}"><i></i>${S.error ? "Offline" : "Live"}</span>`;
    $id("fxComposerText").textContent = `Message #${n.label}`;
    const msgs = S.msgs[S.active] || [];
    if (!FEED) {
      list.innerHTML = `<div class="fx-empty"><div class="fx-empty-ico">◍</div><h3>Join the ViceDeck community on Fluxer</h3><p>Releases, builds, mods and help, all in one place.</p>${INVITE ? '<button class="fx-btn" data-act="join">Join on Fluxer ↗</button>' : ""}</div>`;
      return;
    }
    if (S.error && !msgs.length) {
      list.innerHTML = `<div class="fx-empty"><div class="fx-empty-ico">◍</div><h3>Can't reach the community feed</h3><p>${h(S.error)}</p><button class="fx-btn ghost" data-act="retry">Try again</button></div>`;
      return;
    }
    if (!msgs.length) {
      list.innerHTML = S.msgs[S.active] ? `<div class="fx-empty"><h3>No messages yet</h3><p>Be the first to say hi on Fluxer.</p></div>` : `<div class="fx-empty"><div class="fx-spinner"></div></div>`;
      return;
    }
    let html = "";
    let prev = null;
    let day = "";
    for (const m of msgs) {
      const d = new Date(m.ts);
      const dk = d.toDateString();
      if (dk !== day) { html += `<div class="fx-day"><span>${h(d.toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" }))}</span></div>`; day = dk; prev = null; }
      const compact = prev && prev.uid === m.uid && prev.name === m.name && !m.reply && m.ts - prev.ts < 420000;
      const color = safeColor(m.color);
      const embeds = (m.embeds || []).map((e) => `<div class="fx-embed" style="${safeColor(e.color) ? `--fx-ec:${e.color}` : ""}">${e.site ? `<div class="fx-esite">${h(e.site)}</div>` : ""}${e.title ? (safeUrl(e.url) ? `<a href="#" class="fx-etitle" data-act="link" data-href="${h(e.url)}">${h(e.title)}</a>` : `<div class="fx-etitle">${h(e.title)}</div>`) : ""}${e.description ? `<div class="fx-edesc">${fmt(e.description)}</div>` : ""}</div>`).join("");
      const media = (m.media || []).filter((x) => safeUrl(x.url)).map((x) => `<a href="#" class="fx-img" data-act="link" data-href="${h(x.url)}"><img src="${h(x.url)}" alt="" loading="lazy" referrerpolicy="no-referrer" ${x.w && x.h ? `style="aspect-ratio:${x.w}/${x.h}"` : ""}></a>`).join("");
      const files = m.files ? `<div class="fx-file">📎 ${m.files} file${m.files > 1 ? "s" : ""} · open in Fluxer</div>` : "";
      const reacts = (m.reactions || []).length ? `<div class="fx-reacts">${m.reactions.map((r) => `<span>${h(r.emoji)} <b>${Number(r.count) || 0}</b></span>`).join("")}</div>` : "";
      const body = `${m.text ? `<div class="fx-text">${fmt(m.text)}${m.edited ? '<span class="fx-edited">(edited)</span>' : ""}</div>` : ""}${media ? `<div class="fx-media">${media}</div>` : ""}${embeds}${files}${reacts}`;
      const time = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
      if (compact) html += `<div class="fx-msg compact"><span class="fx-htime">${h(time)}</span><div class="fx-body">${body}</div></div>`;
      else {
        const reply = m.reply ? `<div class="fx-reply"><i></i><strong style="${safeColor(m.reply.color) ? `color:${m.reply.color}` : ""}">${h(m.reply.name)}</strong><span>${h(m.reply.text)}</span></div>` : "";
        html += `<div class="fx-msg">${reply}<div class="fx-row">${avatar(m)}<div class="fx-body"><div class="fx-meta"><span class="fx-name" style="${color ? `color:${color}` : `--fx-h:${hue(m.name)}`}" title="${h(m.role || "")}">${h(m.name)}</span>${m.bot ? '<span class="fx-bot">BOT</span>' : ""}<span class="fx-time">${h(time)}</span></div>${body}</div></div></div>`;
      }
      prev = m;
    }
    const hid = S.hidden[S.active] || 0;
    if (hid) html = `<div class="fx-filtered" title="Links to leaked builds or pirated files are never shown in ViceDeck.">🛡 ${hid} message${hid > 1 ? "s" : ""} hidden by the leak filter</div>` + html;
    list.innerHTML = html;
    if (atBottom) list.scrollTop = list.scrollHeight;
    list.querySelectorAll(".fx-img img").forEach((img) => img.addEventListener("load", () => { if (atBottom) list.scrollTop = list.scrollHeight; }, { once: true }));
  }

  async function getJson(path) {
    const r = await fetch(`${FEED}${path}`, { cache: "no-store" });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
    return data;
  }

  async function loadMeta() {
    if (S.metaAt && Date.now() - S.metaAt < 300000) return;
    try {
      const meta = await getJson("/meta");
      S.guild = meta.guild || null;
      S.groups = Array.isArray(meta.groups) ? meta.groups : [];
      S.v1 = false;
    } catch (_) {
      // Older relay: names only.
      const c = await getJson("/channels");
      S.groups = [{ name: "", channels: (c.channels || []).map((x) => ({ id: x.name, name: x.name })) }];
      S.v1 = true;
    }
    S.metaAt = Date.now();
    const all = channels();
    if (all.length && !all.find((x) => x.id === S.active)) S.active = (all.find((x) => /general/i.test(x.name)) || all[0]).id;
  }

  async function load() {
    if (!FEED || S.loading) return;
    S.loading = true;
    try {
      await loadMeta();
      const data = await getJson(`/feed/${encodeURIComponent(S.active)}`);
      S.msgs[S.active] = data.messages || [];
      S.hidden[S.active] = Number(data.hidden || 0);
      S.error = "";
    } catch (err) {
      S.error = String(err.message || err);
    } finally {
      S.loading = false;
      render(false);
    }
  }

  function setVisible(v) {
    clearInterval(S.timer);
    if (v) {
      document.querySelector(".stage")?.classList.add("flush-stage");
      load();
      S.timer = setInterval(() => { if (document.visibilityState !== "hidden") load(); }, REFRESH_MS);
    }
  }

  function init() {
    const pane = $id(CFG.mountId || "tab-world");
    if (!pane) return;
    build();
    render(true);
    if (!CFG.mountId) {
      new MutationObserver(() => setVisible(pane.classList.contains("active"))).observe(pane, { attributes: true, attributeFilter: ["class"] });
      if (pane.classList.contains("active")) setVisible(true);
    }
  }
  window.ViceDeckFluxer = { setVisible, reload: () => { S.metaAt = 0; return load(); } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
