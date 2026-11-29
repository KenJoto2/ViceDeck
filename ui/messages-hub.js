/* ViceDeck Messages hub: Fluxer community is the main chat, P2P & servers is a side tab. */
(() => {
  "use strict";
  const KEY = "vd.messages.view";
  const $id = (id) => document.getElementById(id);
  let view = "fluxer";
  try { view = localStorage.getItem(KEY) || "fluxer"; } catch (_) { /* storage off */ }

  function apply() {
    document.querySelectorAll("#msgHubSwitch [data-msgview]").forEach((b) => b.classList.toggle("active", b.dataset.msgview === view));
    $id("msgFluxerPane")?.classList.toggle("active", view === "fluxer");
    $id("msgP2pPane")?.classList.toggle("active", view === "p2p");
    const onTab = $id("tab-messages")?.classList.contains("active");
    window.ViceDeckFluxer?.setVisible(!!onTab && view === "fluxer");
  }

  function init() {
    const tab = $id("tab-messages");
    if (!tab || !$id("msgHubSwitch")) return;
    $id("msgHubSwitch").addEventListener("click", (e) => {
      const b = e.target.closest("[data-msgview]");
      if (!b) return;
      view = b.dataset.msgview;
      try { localStorage.setItem(KEY, view); } catch (_) { /* storage off */ }
      apply();
    });
    $id("msgHubJoin")?.addEventListener("click", () => {
      const url = (window.VICEDECK_FLUXER_CONFIG || {}).inviteUrl;
      if (!url) return;
      if (typeof window.api === "function" && !(typeof PAGES_MODE !== "undefined" && PAGES_MODE)) window.api("/api/open-external", "POST", { url });
      else window.open(url, "_blank", "noopener,noreferrer");
    });
    new MutationObserver(apply).observe(tab, { attributes: true, attributeFilter: ["class"] });
    // P2P peer count badge, read from the existing peers list.
    const list = $id("chatPeerList");
    const badge = $id("msgP2pCount");
    if (list && badge) {
      const sync = () => { const n = list.querySelectorAll(".chat-peer-row .tray-dot.on").length; badge.textContent = String(n); badge.classList.toggle("hidden", !n); };
      new MutationObserver(sync).observe(list, { childList: true, subtree: true });
      sync();
    }
    apply();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else setTimeout(init, 0);
})();
