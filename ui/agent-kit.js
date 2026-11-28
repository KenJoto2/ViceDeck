/* ViceDeck agent kit: Guide -> "Make it yours with an AI agent".
 *
 * Adds a Guide section with the fork -> agent -> test -> launch flow, a "Copy my setup" button and the starter
 * prompts from ui/agent-prompts.json (docs/AGENT_PROMPTS.md is generated from the same file). Copying a prompt
 * prepends a short "About my setup" block built from the current state. It never includes secrets or local paths.
 *
 * Loads after guide.js (which renders the Guide tab) and uses app.js globals when present: STATE, esc, showToast.
 * Works in the GitHub Pages preview too, where STATE holds demo data.
 */
(function () {
  "use strict";

  const SECTION_ID = "g-agents";
  const DEFAULT_UPSTREAM = "KenJoto2/ViceDeck";
  const CATEGORY_LABELS = {
    start: "Start here",
    "make-it-yours": "Make it yours",
    content: "Add content (no code)",
    code: "Change the code",
    maintain: "Keep your fork healthy",
  };
  const KIT = { prompts: [], loaded: false, error: "" };

  const byId = (id) => document.getElementById(id);
  const h = (s) => (typeof esc === "function" ? esc(s) : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const toast = (msg) => { if (typeof showToast === "function") showToast(msg); };
  const state = () => (typeof STATE !== "undefined" && STATE) ? STATE : null;

  function upstreamSlug() {
    const raw = String(state()?.config?.launcher_upstream || "").trim();
    return /^[A-Za-z0-9._-]+\/[A-Za-z0-9._-]+$/.test(raw) ? raw : DEFAULT_UPSTREAM;
  }

  function docUrl(path) {
    const branch = String(state()?.config?.launcher_branch || "").trim() || "main";
    return `https://github.com/${upstreamSlug()}/blob/${encodeURIComponent(branch)}/${path}`;
  }

  // ---------------------------------------------------------------------------
  // "About my setup" block: identifies the edition and hardware, nothing secret.
  // ---------------------------------------------------------------------------
  function setupContext() {
    const s = state() || {};
    const cfg = s.config || {};
    const rt = s.active_runtime_info || (cfg.runtimes || []).find((r) => r && r.id === cfg.active_runtime) || {};
    const presetId = cfg.active_preset || "";
    const preset = (cfg.presets || {})[presetId] || {};
    const hw = s.hw || {};
    const lines = [
      "## About my setup (from ViceDeck)",
      `- Edition: ${cfg.edition_name || "ViceDeck"} (launcher v${cfg.launcher_version || "?"})`,
      `- Updates follow: ${cfg.launcher_upstream || "(not set: git remote or default)"}${cfg.launcher_branch ? ` @ ${cfg.launcher_branch}` : ""}`,
      `- Active runtime: ${rt.name || cfg.active_runtime || "(none)"}${rt.id ? ` [${rt.id}]` : ""}${rt.family ? `, family ${rt.family}` : ""}`,
      `- Active preset: ${preset.label || presetId || "(none)"}${presetId ? ` [${presetId}]` : ""}`,
      `- GPU: ${hw.gpu_name || "unknown"}${hw.vram_total_mb ? `, ${hw.vram_total_mb} MB VRAM` : ""}${hw.ram_total_gb ? ` · RAM ${hw.ram_total_gb} GB` : ""}`,
      "- Read AGENTS.md in the repo root before editing.",
    ];
    if (typeof PAGES_MODE !== "undefined" && PAGES_MODE) lines.push("- (Copied from the web preview, so these values are demo data.)");
    return lines.join("\n");
  }

  async function copyText(text, okMsg) {
    try {
      await navigator.clipboard.writeText(text);
      toast(okMsg);
      return;
    } catch (_) { /* fall back below */ }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (_) { ok = false; }
    ta.remove();
    toast(ok ? okMsg : "Copy failed. Select the text and press Ctrl+C.");
  }

  // ---------------------------------------------------------------------------
  // Rendering
  // ---------------------------------------------------------------------------
  function promptListHtml() {
    if (KIT.error) return `<p class="muted">Couldn't load the starter prompts (${h(KIT.error)}). They're also in <code>docs/AGENT_PROMPTS.md</code>.</p>`;
    if (!KIT.loaded) return `<p class="muted">Loading starter prompts...</p>`;
    return Object.entries(CATEGORY_LABELS).map(([cat, label]) => {
      const items = KIT.prompts.filter((p) => p.category === cat);
      if (!items.length) return "";
      const rows = items.map((p) => `
        <details class="ak-prompt" data-ak-id="${h(p.id)}">
          <summary>
            <span class="ak-prompt-head"><strong>${h(p.title)}</strong><span class="muted">${h(p.summary)}</span></span>
            <button type="button" class="raised-btn raised-xs${p.id === "orient" ? " raised-play-sm" : ""}" data-ak-copy="${h(p.id)}">Copy</button>
          </summary>
          <pre class="ak-prompt-text">${h(p.prompt)}</pre>
        </details>`).join("");
      return `<div class="ak-cat"><div class="ak-cat-label">${h(label)}</div>${rows}</div>`;
    }).join("");
  }

  function sectionHtml() {
    return `
      <div class="card-head"><span>8B. MAKE IT YOURS WITH AN AI AGENT</span>
        <div class="pane-actions">
          <button type="button" class="raised-btn raised-xs raised-play-sm" data-ak-act="fork">&#9282; Fork</button>
          <button type="button" class="raised-btn raised-xs" data-ak-act="copy-setup">Copy my setup</button>
          <button type="button" class="raised-btn raised-xs" data-ak-act="console" title="Connect Claude Desktop / Claude Code and talk to Claude inside ViceDeck">Claude Console</button>
        </div>
      </div>
      <div class="guide-content">
        <p>Build your own ViceDeck edition with an AI coding agent such as <strong>Claude Code</strong>, <strong>Codex</strong>, <strong>Cursor</strong> or <strong>Copilot</strong>. Your fork ships an <code>AGENTS.md</code> that teaches the agent how ViceDeck works and which rules to keep: the API stays locked to this PC, secrets stay out of config, and your settings and saves are never touched by updates.</p>
        <ol class="guide-list gd-ol">
          <li><strong>Fork:</strong> click <em>&#9282; Fork</em>, fork on GitHub, then <em>Follow my fork</em> so Restart to Update pulls from it.</li>
          <li><strong>Clone</strong> your fork with GitHub Desktop or <code>git clone</code>. Build there, and keep playing from this folder.</li>
          <li><strong>Open the clone in your agent</strong> (<code>claude</code>, <code>codex</code>, or File &rarr; Open Folder in Cursor / VS Code).</li>
          <li><strong>Paste a prompt:</strong> start with <em>Start here</em>, then pick one below. <em>Copy</em> adds your edition, runtime, preset and GPU; never keys or paths.</li>
          <li><strong>Test:</strong> the agent runs <code>pytest</code> and <code>ruff</code>; you run <code>python app/dev.py</code> and click through the change.</li>
          <li><strong>Launch:</strong> press &#9654; PLAY in the dev copy, then commit, push, and Restart to Update here.</li>
        </ol>
        <p class="muted">Full walkthrough: <a href="${h(docUrl("docs/AGENT_GUIDE.md"))}" data-ak-doc="docs/AGENT_GUIDE.md" target="_blank" rel="noopener">AGENT_GUIDE.md</a> · rules for agents: <a href="${h(docUrl("AGENTS.md"))}" data-ak-doc="AGENTS.md" target="_blank" rel="noopener">AGENTS.md</a> · for bugs, also paste <em>Dev Dashboard &rarr; Copy Prompt Bundle</em>.</p>
        <div class="ak-list" id="akPromptList">${promptListHtml()}</div>
      </div>`;
  }

  function mount() {
    const body = byId("guideScrollBody");
    if (!body) return false;
    let card = byId(SECTION_ID);
    if (!card) {
      card = document.createElement("div");
      card.className = "grey-card guide-card ak-card";
      card.id = SECTION_ID;
      const anchor = byId("g-ai");
      if (anchor && anchor.parentNode === body) anchor.after(card);
      else body.insertBefore(card, byId("guideNoHits"));
      const links = document.querySelector("#guideLayout .guide-links");
      if (links && !links.querySelector(`[data-guide-target="${SECTION_ID}"]`)) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "guide-link-btn";
        btn.dataset.guideTarget = SECTION_ID;
        btn.textContent = "Make it yours (AI agent)";
        btn.addEventListener("click", () => {
          links.querySelectorAll(".guide-link-btn").forEach((x) => x.classList.toggle("active", x === btn));
          card.scrollIntoView({ behavior: "smooth", block: "start" });
        });
        const after = links.querySelector('[data-guide-target="g-ai"]');
        if (after) after.after(btn); else links.appendChild(btn);
      }
    }
    card.innerHTML = sectionHtml();
    card.dataset.gdText = ("make it yours with an ai agent claude code codex cursor copilot agents.md fork starter prompt " + card.textContent).toLowerCase().replace(/\s+/g, " ");
    return true;
  }

  async function loadPrompts() {
    try {
      const res = await fetch("agent-prompts.json", { cache: "no-cache" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      KIT.prompts = (Array.isArray(data.prompts) ? data.prompts : []).filter((p) => p && p.id && p.prompt);
      KIT.loaded = true;
    } catch (err) {
      KIT.error = String(err && err.message ? err.message : err);
    }
    mount();
  }

  // ---------------------------------------------------------------------------
  // Actions
  // ---------------------------------------------------------------------------
  document.addEventListener("click", (e) => {
    const copyBtn = e.target.closest?.("[data-ak-copy]");
    if (copyBtn) {
      e.preventDefault(); // don't toggle the <details>
      const p = KIT.prompts.find((x) => x.id === copyBtn.dataset.akCopy);
      if (p) copyText(`${setupContext()}\n\n## Task\n${p.prompt}\n`, `Copied "${p.title}". Paste it into your agent.`);
      return;
    }
    const docLink = e.target.closest?.("a[data-ak-doc]");
    if (docLink) { docLink.href = docUrl(docLink.dataset.akDoc); return; } // follow the fork chosen after mount
    const act = e.target.closest?.("[data-ak-act]")?.dataset.akAct;
    if (act === "copy-setup") copyText(setupContext() + "\n", "Setup copied (no keys or paths included).");
    if (act === "console") {
      if (window.VDClaudeConsole) window.VDClaudeConsole.open();
      else toast("The Claude Console isn't available in this build.");
      return;
    }
    if (act === "fork") {
      const forkBtn = byId("openEasyForkBtn") || byId("heroEasyForkBtn");
      if (forkBtn) forkBtn.click();
      else window.open(`https://github.com/${upstreamSlug()}/fork`, "_blank", "noopener");
    }
  });

  window.VDAgentKit = { setupContext, mount, prompts: () => KIT.prompts.slice() };

  mount();
  loadPrompts();
})();
