/* ViceDeck Claude Console: Dev -> Claude Console.
 *
 * - Connect Claude Desktop or Claude Code to ViceDeck's MCP server (app/vicedeck_mcp.py) in one click, with consent.
 * - A prompt area that runs Claude Code headless with only the ViceDeck tools (or queues the message for Claude
 *   Desktop), and streams replies, tool calls and MCP activity back in.
 * - Goals (e.g. "steady 60 fps at 1080p") that both paths read and update.
 *
 * Server side: app/mcp_bridge.py behind /api/mcp/* and /api/console/* (session-token guarded, loopback only).
 * Uses app.js globals: api, esc, showToast, switchTab, switchDevSubTab, PAGES_MODE.
 */
(function () {
  "use strict";

  const SUB_ID = "claude";
  const POLL_FAST_MS = 900;
  const POLL_IDLE_MS = 4000;
  const QUICK = [
    ["Hit my FPS goal", "Look at my goals, current performance and preset. Suggest one change that should get me closer to my FPS goal, apply it if game control is on, and tell me how to verify it."],
    ["Why did it crash?", "Read the logs and the last crash. Explain the most likely cause in plain words and what I should try first."],
    ["Tune for my GPU", "Check my GPU, VRAM and the available presets, and recommend the best preset for steady frame times. Explain why in three bullets."],
    ["Plan my MegaFork", "List my repos and the Living MegaFork recipe, then propose my own MegaFork of compatible same-family forks. Run build_megafork as a dry run only and summarize what would merge, skip or conflict."],
    ["Preflight", "Run preflight and tell me what's blocking PLAY, if anything, in order of importance."],
  ];
  const CK = { seq: 0, timer: null, status: null, running: false, mounted: false, target: "harness", busy: false, pending: [], bannerTimer: null };
  const BANNER_POLL_MS = 4000;

  const byId = (id) => document.getElementById(id);
  const h = (s) => (typeof esc === "function" ? esc(s) : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const toast = (m) => { if (typeof showToast === "function") showToast(m); };
  const pages = () => typeof PAGES_MODE !== "undefined" && PAGES_MODE;
  const call = (path, method = "GET", body = null) => (typeof api === "function" ? api(path, method, body) : Promise.resolve({ ok: false, error: "app not loaded" }));

  // ---------------------------------------------------------------------------
  // Markup
  // ---------------------------------------------------------------------------
  function paneHtml() {
    return `
      <div class="cc-top">
        <div class="grey-card cc-conn" id="ccDesktopCard">
          <div class="card-head"><span>CLAUDE DESKTOP</span><span class="cc-pill" id="ccDesktopPill">checking...</span></div>
          <div class="cc-body">
            <p class="muted">Chat with Claude in the Claude Desktop app and let it read ViceDeck, tune presets, run benchmarks and plan your MegaFork through the <code>vicedeck</code> tools.</p>
            <div class="pane-actions"><button type="button" class="raised-btn raised-xs raised-play-sm" data-cc="connect-desktop">Connect</button><button type="button" class="raised-btn raised-xs hidden" data-cc="disconnect-desktop">Disconnect</button></div>
            <div class="cc-note muted" id="ccDesktopNote"></div>
          </div>
        </div>
        <div class="grey-card cc-conn" id="ccCodeCard">
          <div class="card-head"><span>CLAUDE CODE</span><span class="cc-pill" id="ccCodePill">checking...</span></div>
          <div class="cc-body">
            <p class="muted">Powers the console below, and adds the <code>vicedeck</code> tools to your own Claude Code sessions (terminal, VS Code, desktop) for changing code in your fork.</p>
            <div class="pane-actions"><button type="button" class="raised-btn raised-xs raised-play-sm" data-cc="connect-code">Connect</button><button type="button" class="raised-btn raised-xs hidden" data-cc="disconnect-code">Disconnect</button><button type="button" class="raised-btn raised-xs" data-cc="copy-code-cmd">Copy command</button></div>
            <div class="cc-note muted" id="ccCodeNote"></div>
          </div>
        </div>
      </div>

      <div class="grey-card cc-perm">
        <div class="card-head"><span>WHAT CLAUDE MAY DO</span><span class="muted cc-local">Runs on this PC only · loopback API · session token</span></div>
        <div class="cc-body">
          <label class="cc-check"><input type="checkbox" checked disabled /> <span><strong>Read</strong> status, settings, logs, FPS and benchmarks, preflight, repos and goals. Always on.</span></label>
          <label class="cc-check"><input type="checkbox" id="ccAllowControl" /> <span><strong>Game control:</strong> switch presets, change launch settings, toggle mods, press PLAY / Stop, run benchmarks, set goals and build a MegaFork. Each change waits for your <strong>Approve</strong> click here. Update source, edition and secrets are never reachable.</span></label>
          <label class="cc-check"><input type="checkbox" id="ccAllowCode" /> <span><strong>Code edits</strong> (console only): read and edit files and run tests in this folder. Use your fork's clone, not your play folder.</span></label>
          <div class="cc-row"><input type="text" class="grey-input" id="ccCodeDir" placeholder="Folder for code edits (default: this ViceDeck folder)" /><button type="button" class="raised-btn raised-xs" data-cc="pick-dir">Browse</button><button type="button" class="raised-btn raised-xs" data-cc="save-dir">Save</button></div>
          <div class="cc-note muted" id="ccPermNote">Every game-control action pops up an Approve / Deny request in ViceDeck (goal notes don't). Changing game control takes effect in Claude Desktop / Claude Code after you reconnect and restart them.</div>
        </div>
      </div>

      <div class="cc-main">
        <div class="grey-card cc-console">
          <div class="card-head"><span>CLAUDE CONSOLE</span>
            <div class="pane-actions">
              <div class="seg-group seg-sm" id="ccTargetSeg">
                <button type="button" class="seg-btn active" data-cc-target="harness" title="Runs Claude Code here with only the ViceDeck tools">Claude here</button>
                <button type="button" class="seg-btn" data-cc-target="desktop" title="Queues the message; ask Claude Desktop to check the ViceDeck console">To Claude Desktop</button>
              </div>
              <button type="button" class="raised-btn raised-xs" data-cc="new">New chat</button>
              <button type="button" class="raised-btn raised-xs" data-cc="clear">Clear</button>
            </div>
          </div>
          <div class="cc-log" id="ccLog" aria-live="polite"></div>
          <div class="cc-quick" id="ccQuick">${QUICK.map(([l], i) => `<button type="button" class="cc-chip" data-cc-quick="${i}">${h(l)}</button>`).join("")}</div>
          <div class="cc-input">
            <textarea id="ccPrompt" class="grey-input" rows="3" placeholder="Ask Claude about your setup, e.g. &quot;get me a steady 60 fps at 1080p&quot; (Ctrl+Enter to send)"></textarea>
            <div class="cc-input-actions">
              <button type="button" class="raised-btn raised-play-sm" id="ccSendBtn" data-cc="send">Send</button>
              <button type="button" class="raised-btn raised-xs hidden" id="ccStopBtn" data-cc="stop">Stop</button>
            </div>
          </div>
        </div>
        <div class="grey-card cc-goals">
          <div class="card-head"><span>GOALS</span></div>
          <div class="cc-body">
            <div id="ccGoalList" class="cc-goal-list"></div>
            <div class="cc-row"><input type="text" class="grey-input" id="ccGoalText" placeholder="e.g. Steady 60 fps at 1080p, no stutter" maxlength="300" /></div>
            <div class="cc-row"><input type="number" class="grey-input cc-fps" id="ccGoalFps" placeholder="Target fps" min="1" max="500" /><button type="button" class="raised-btn raised-xs" data-cc="add-goal">Add goal</button></div>
            <p class="muted cc-small">Claude reads these at the start of each chat and marks them done only with measurements.</p>
          </div>
        </div>
      </div>`;
  }

  function mount() {
    if (CK.mounted) return true;
    const tabs = byId("devSubTabs");
    const anchorPane = byId("devsub-ai");
    if (!tabs || !anchorPane) return false;
    if (!tabs.querySelector(`[data-devsub="${SUB_ID}"]`)) {
      const btn = document.createElement("button");
      btn.className = "seg-btn";
      btn.dataset.devsub = SUB_ID;
      btn.textContent = "Claude Console";
      btn.addEventListener("click", () => openConsole());
      const after = tabs.querySelector('[data-devsub="ai"]');
      if (after) after.after(btn); else tabs.appendChild(btn);
    }
    const pane = document.createElement("div");
    pane.className = "dev-subpane";
    pane.id = `devsub-${SUB_ID}`;
    pane.innerHTML = paneHtml();
    anchorPane.after(pane);
    CK.mounted = true;
    byId("ccPrompt")?.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); } });
    byId("ccAllowControl")?.addEventListener("change", (e) => saveSettings({ allow_control: e.target.checked }));
    byId("ccAllowCode")?.addEventListener("change", (e) => saveSettings({ allow_code_edits: e.target.checked }));
    renderLog([]);
    // Start polling whenever the pane is shown, however it was opened (tab button, shortcut, Guide link).
    new MutationObserver(() => { if (pane.classList.contains("active")) { refreshStatus(); schedulePoll(0); } }).observe(pane, { attributes: true, attributeFilter: ["class"] });
    return true;
  }

  function openConsole() {
    if (typeof switchTab === "function") switchTab("dev");
    if (typeof switchDevSubTab === "function") switchDevSubTab(SUB_ID);
    refreshStatus();
    schedulePoll(0);
  }

  // ---------------------------------------------------------------------------
  // Status + settings
  // ---------------------------------------------------------------------------
  function setPill(id, text, cls) {
    const el = byId(id);
    if (!el) return;
    el.textContent = text;
    el.className = `cc-pill ${cls || ""}`;
  }

  async function refreshStatus() {
    if (!CK.mounted) return;
    if (pages()) {
      setPill("ccDesktopPill", "desktop app only", "off");
      setPill("ccCodePill", "desktop app only", "off");
      byId("ccDesktopNote").textContent = "The web preview can't connect to Claude. Download ViceDeck and run it on your PC.";
      return;
    }
    const r = await call("/api/mcp/status");
    if (!r || !r.ok) { setPill("ccDesktopPill", "error", "warn"); byId("ccDesktopNote").textContent = r?.error || "Couldn't read status."; return; }
    CK.status = r;
    const d = r.desktop || {};
    const conn = (d.configs || []).find((c) => c.connected);
    setPill("ccDesktopPill", conn ? (conn.allow_control ? "connected · control" : "connected · read-only") : (d.installed ? "not connected" : "not installed"), conn ? "on" : (d.installed ? "" : "off"));
    document.querySelector('[data-cc="disconnect-desktop"]')?.classList.toggle("hidden", !conn);
    const dBtn = document.querySelector('[data-cc="connect-desktop"]');
    if (dBtn) dBtn.textContent = conn ? (conn.stale ? "Update connection" : "Reconnect") : "Connect";
    byId("ccDesktopNote").innerHTML = conn
      ? (conn.stale ? "ViceDeck moved or changed port since you connected. Click <em>Update connection</em>." : "In Claude Desktop, try: <em>\"Check my ViceDeck status and goals.\"</em>")
      : (d.installed ? "" : "Claude Desktop isn't installed for this user. You can still connect now and install it later.");
    const c = r.claude_code || {};
    setPill("ccCodePill", c.available ? "installed" : "not installed", c.available ? "on" : "off");
    byId("ccCodeNote").innerHTML = c.available
      ? "The console below runs Claude Code here. <em>Connect</em> also registers the tools for your own Claude Code sessions."
      : "Install Claude Code (see claude.com/claude-code) to use the console here, or use <em>To Claude Desktop</em>.";
    const s = r.settings || {};
    byId("ccAllowControl").checked = !!s.allow_control;
    byId("ccAllowCode").checked = !!s.allow_code_edits;
    const dir = byId("ccCodeDir");
    if (dir && document.activeElement !== dir) dir.value = s.code_dir || "";
    renderGoals(r.goals || []);
  }

  async function saveSettings(changes) {
    const r = await call("/api/mcp/settings", "POST", changes);
    if (r?.ok) { toast("Saved."); byId("ccPermNote").textContent = r.note || ""; } else toast(r?.error || "Couldn't save.");
    refreshStatus();
  }

  async function connect(target) {
    const allow = !!byId("ccAllowControl")?.checked;
    const what = allow ? "read ViceDeck and control the game (presets, settings, PLAY/Stop, benchmarks, MegaFork)" : "read ViceDeck (status, logs, FPS, repos, goals) without changing anything";
    const note = byId(target === "code" ? "ccCodeNote" : "ccDesktopNote");
    if (note && note.dataset.confirm !== "1") {
      note.dataset.confirm = "1";
      note.innerHTML = `This lets ${target === "code" ? "Claude Code" : "Claude Desktop"} ${h(what)}. Everything stays on this PC. <button type="button" class="raised-btn raised-xs raised-play-sm" data-cc="confirm-${target}">Yes, connect</button> <button type="button" class="raised-btn raised-xs" data-cc="cancel-${target}">Cancel</button>`;
      return;
    }
    if (note) note.dataset.confirm = "";
    const r = await call("/api/mcp/connect", "POST", { target, allow_control: allow });
    if (r?.ok) {
      toast(target === "code" ? "Claude Code connected." : "Claude Desktop connected. Restart it to load the tools.");
      await refreshStatus();
      if (note) note.innerHTML = h(r.next || "");
    } else {
      await refreshStatus();
      if (note) note.innerHTML = `${h(r?.error || "Couldn't connect.")}${r?.command ? `<pre class="cc-cmd">${h(r.command)}</pre>` : ""}`;
    }
  }

  async function disconnect(target) {
    const r = await call("/api/mcp/disconnect", "POST", { target });
    toast(r?.ok ? "Disconnected." : (r?.error || "Couldn't disconnect."));
    refreshStatus();
  }

  // ---------------------------------------------------------------------------
  // Goals
  // ---------------------------------------------------------------------------
  function renderGoals(goals) {
    const el = byId("ccGoalList");
    if (!el) return;
    if (!goals.length) { el.innerHTML = '<p class="muted cc-small">No goals yet.</p>'; return; }
    el.innerHTML = goals.map((g) => `
      <div class="cc-goal cc-goal-${h(g.status)}">
        <div class="cc-goal-text"><strong>${h(g.text)}</strong>${g.target_fps ? ` <span class="cc-tag">${h(g.target_fps)} fps</span>` : ""}<span class="cc-tag cc-st">${h(g.status)}</span>${g.note ? `<div class="muted cc-small">${h(g.note)}</div>` : ""}</div>
        <div class="cc-goal-acts">
          ${g.status !== "done" ? `<button type="button" class="cc-x" title="Mark done" data-cc-goal="done" data-id="${h(g.id)}">&#10003;</button>` : `<button type="button" class="cc-x" title="Reopen" data-cc-goal="active" data-id="${h(g.id)}">&#8634;</button>`}
          <button type="button" class="cc-x" title="Remove" data-cc-goal="remove" data-id="${h(g.id)}">&times;</button>
        </div>
      </div>`).join("");
  }

  async function goalAction(body) {
    const r = await call("/api/console/goals", "POST", body);
    if (!r?.ok) toast(r?.error || "Couldn't update goals.");
    else renderGoals(r.goals || []);
    schedulePoll(0);
  }

  // ---------------------------------------------------------------------------
  // Console log
  // ---------------------------------------------------------------------------
  function fmt(text) {
    // Minimal, safe formatting: escape first, then `code` and **bold**, keep line breaks.
    return h(text).replace(/`([^`\n]+)`/g, "<code>$1</code>").replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>").replace(/\n/g, "<br>");
  }

  function entryHtml(e) {
    const t = (e.ts || "").slice(11, 16);
    switch (e.role) {
      case "user":
        return `<div class="cc-msg cc-user"><div class="cc-meta">You${e.source === "desktop" ? " → Claude Desktop" : ""} · ${h(t)}${e.source === "desktop" ? (e.read ? " · read" : " · waiting") : ""}</div><div class="cc-bubble">${fmt(e.text)}</div></div>`;
      case "assistant":
        return `<div class="cc-msg cc-ai"><div class="cc-meta">Claude${e.source === "mcp" ? " (via tools)" : ""} · ${h(t)}</div><div class="cc-bubble">${fmt(e.text)}</div></div>`;
      case "tool":
        return `<div class="cc-line cc-tool">&#9881; ${h(e.text)} <span class="muted">${h(e.input || "")}</span></div>`;
      case "activity":
        return `<div class="cc-line cc-act ${e.ok ? "" : "cc-bad"}">${e.ok ? "&#9881;" : "&#9888;"} <strong>${h(e.text)}</strong> <span class="muted">${h(e.input && e.input !== "{}" ? e.input : "")}${e.ok ? "" : ` · ${h(e.summary || "failed")}`}</span></div>`;
      case "approval":
        if (e.status === "pending") {
          return `<div class="cc-approval" data-approval-id="${h(e.approval_id)}"><div class="cc-meta">Claude asks to · ${h(t)}</div>
            <div class="cc-approval-body"><strong>${h(e.text)}</strong>${e.input && e.input !== "{}" ? `<div class="muted cc-small">${h(e.input)}</div>` : ""}</div>
            <div class="cc-approval-acts"><button type="button" class="raised-btn raised-xs raised-play-sm" data-cc-approve="${h(e.approval_id)}">Approve</button><button type="button" class="raised-btn raised-xs" data-cc-deny="${h(e.approval_id)}">Deny</button><span class="cc-approval-state muted"></span></div></div>`;
        }
        return `<div class="cc-line cc-appr-${h(e.status)}">${e.status === "approved" ? "&#10003; Approved" : e.status === "denied" ? "&#10007; Denied" : "&#8987; Expired"}: ${h(e.text)}</div>`;
      case "error":
        return `<div class="cc-line cc-err">&#9888; ${fmt(e.text)}</div>`;
      case "done":
        return `<div class="cc-line cc-done">done · ${h(e.text)}</div>`;
      default:
        return `<div class="cc-line cc-sys">${fmt(e.text)}</div>`;
    }
  }

  function renderLog(entries, append = false) {
    const log = byId("ccLog");
    if (!log) return;
    const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    if (!append) log.innerHTML = entries.length ? "" : `<div class="cc-empty muted">Ask Claude anything about your setup. It can see status, logs, FPS and repos${byId("ccAllowControl")?.checked ? ", and change presets, settings and launch the game" : ". Tick <em>Game control</em> above to let it change things"}.</div>`;
    if (entries.length) {
      log.querySelector(".cc-empty")?.remove();
      log.insertAdjacentHTML("beforeend", entries.map(entryHtml).join(""));
    }
    if (atBottom || !append) log.scrollTop = log.scrollHeight;
  }

  async function poll() {
    CK.timer = null;
    if (!CK.mounted || pages()) return;
    const visible = byId(`devsub-${SUB_ID}`)?.classList.contains("active") && byId("tab-dev")?.classList.contains("active");
    const r = await call(`/api/console/poll?since=${CK.seq}`);
    if (r?.ok) {
      if (r.seq < CK.seq) { CK.seq = 0; renderLog([]); return schedulePoll(0); } // log was cleared
      if (r.entries?.length) {
        renderLog(r.entries, CK.seq > 0);
        CK.seq = r.seq;
        if (r.entries.some((e) => e.role === "system" && e.source === "goals")) refreshStatus();
      }
      setRunning(!!r.running);
      setPending(r.pending_approvals || []);
    }
    if (visible || CK.running) schedulePoll(CK.running ? POLL_FAST_MS : POLL_IDLE_MS);
  }

  // ---------------------------------------------------------------------------
  // Approvals: every game-control action waits for a click here or in the banner
  // ---------------------------------------------------------------------------
  function setPending(list) {
    CK.pending = Array.isArray(list) ? list : [];
    const ids = new Set(CK.pending.map((a) => a.id));
    document.querySelectorAll(".cc-approval[data-approval-id]").forEach((card) => {
      if (ids.has(card.dataset.approvalId)) return;
      card.classList.add("cc-approval-closed");
      card.querySelectorAll("button").forEach((b) => { b.disabled = true; });
      const st = card.querySelector(".cc-approval-state");
      if (st && !st.textContent) st.textContent = "decided";
    });
    renderBanner();
  }

  function renderBanner() {
    let el = byId("ccApprovalBanner");
    if (!CK.pending.length) { el?.remove(); return; }
    if (!el) {
      el = document.createElement("div");
      el.id = "ccApprovalBanner";
      el.className = "cc-banner";
      el.setAttribute("role", "alertdialog");
      el.setAttribute("aria-label", "Claude is waiting for your approval");
      document.body.appendChild(el);
    }
    const a = CK.pending[0];
    const more = CK.pending.length > 1 ? ` <span class="muted">(+${CK.pending.length - 1} more)</span>` : "";
    el.innerHTML = `<div class="cc-banner-title">Claude asks to${more}</div>
      <div class="cc-banner-body">${h(a.summary)}</div>
      <div class="cc-banner-acts"><button type="button" class="raised-btn raised-xs raised-play-sm" data-cc-approve="${h(a.id)}">Approve</button><button type="button" class="raised-btn raised-xs" data-cc-deny="${h(a.id)}">Deny</button><button type="button" class="raised-btn raised-xs" data-cc="open-console">Open console</button></div>`;
  }

  async function decide(id, approve) {
    document.querySelectorAll(`[data-cc-approve="${CSS.escape(id)}"], [data-cc-deny="${CSS.escape(id)}"]`).forEach((b) => { b.disabled = true; });
    const r = await call("/api/console/approval/decide", "POST", { id, approve });
    if (!r?.ok) toast(r?.error || "Couldn't record that.");
    else toast(approve ? "Approved. Claude will go ahead." : "Denied.");
    const card = document.querySelector(`.cc-approval[data-approval-id="${CSS.escape(id)}"] .cc-approval-state`);
    if (card) card.textContent = approve ? "approved" : "denied";
    await pollBanner();
    schedulePoll(100);
  }

  async function pollBanner() {
    if (CK.bannerTimer) { clearTimeout(CK.bannerTimer); CK.bannerTimer = null; }
    if (pages()) return;
    const r = await call("/api/console/approvals");
    if (r?.ok) setPending(r.pending || []);
    CK.bannerTimer = setTimeout(() => pollBanner(), BANNER_POLL_MS); // keep polling either way
  }

  function schedulePoll(ms) {
    if (CK.timer) clearTimeout(CK.timer);
    CK.timer = setTimeout(poll, ms);
  }

  function setRunning(on) {
    CK.running = on;
    byId("ccStopBtn")?.classList.toggle("hidden", !on);
    const send = byId("ccSendBtn");
    if (send) { send.disabled = on || CK.busy; send.textContent = on ? "Working..." : "Send"; }
  }

  async function send(textOverride) {
    const ta = byId("ccPrompt");
    const text = String(textOverride ?? ta?.value ?? "").trim();
    if (!text || CK.busy) return;
    if (pages()) { toast("The web preview can't run Claude. Download ViceDeck to use the console."); return; }
    CK.busy = true;
    setRunning(CK.running);
    const r = await call("/api/console/send", "POST", { text, target: CK.target });
    CK.busy = false;
    if (r?.ok) {
      if (ta && textOverride === undefined) ta.value = "";
      if (r.note) toast(r.note);
      setRunning(!r.queued);
    } else {
      toast(r?.error || "Couldn't send.");
      setRunning(false);
    }
    schedulePoll(150);
  }

  // ---------------------------------------------------------------------------
  // Events
  // ---------------------------------------------------------------------------
  document.addEventListener("click", async (e) => {
    const tgt = e.target.closest?.("[data-cc-target]");
    if (tgt) {
      CK.target = tgt.dataset.ccTarget;
      document.querySelectorAll("#ccTargetSeg [data-cc-target]").forEach((b) => b.classList.toggle("active", b === tgt));
      return;
    }
    const q = e.target.closest?.("[data-cc-quick]");
    if (q) { const p = QUICK[Number(q.dataset.ccQuick)]; if (p) { const ta = byId("ccPrompt"); if (ta) { ta.value = p[1]; ta.focus(); } } return; }
    const ap = e.target.closest?.("[data-cc-approve]");
    if (ap) return decide(ap.dataset.ccApprove, true);
    const dn = e.target.closest?.("[data-cc-deny]");
    if (dn) return decide(dn.dataset.ccDeny, false);
    const g = e.target.closest?.("[data-cc-goal]");
    if (g) return goalAction({ action: g.dataset.ccGoal, id: g.dataset.id });
    const act = e.target.closest?.("[data-cc]")?.dataset.cc;
    if (!act) return;
    switch (act) {
      case "connect-desktop": return connect("desktop");
      case "connect-code": return connect("code");
      case "confirm-desktop": return connect("desktop");
      case "confirm-code": return connect("code");
      case "cancel-desktop": case "cancel-code": {
        const note = byId(act.endsWith("code") ? "ccCodeNote" : "ccDesktopNote");
        if (note) { note.dataset.confirm = ""; note.textContent = ""; }
        return refreshStatus();
      }
      case "disconnect-desktop": return disconnect("desktop");
      case "disconnect-code": return disconnect("code");
      case "copy-code-cmd": {
        const cmd = CK.status?.claude_code?.add_command;
        if (!cmd) return toast("Open the console in the desktop app first.");
        try { await navigator.clipboard.writeText(cmd); toast("Command copied. Run it in a terminal."); } catch (_) { toast(cmd); }
        return;
      }
      case "pick-dir": {
        const r = await call("/api/dialog/pick-folder", "POST", { title: "Folder Claude may edit (your fork's clone)" });
        if (r?.ok && r.path) { byId("ccCodeDir").value = r.path; saveSettings({ code_dir: r.path }); } else if (r?.error && !r.cancelled) toast(r.error);
        return;
      }
      case "save-dir": return saveSettings({ code_dir: byId("ccCodeDir")?.value || "" });
      case "open-console": return openConsole();
      case "send": return send();
      case "stop": { await call("/api/console/stop", "POST", {}); return schedulePoll(100); }
      case "new": { await call("/api/console/new", "POST", {}); return schedulePoll(100); }
      case "clear": { await call("/api/console/clear", "POST", {}); CK.seq = 0; renderLog([]); return; }
      case "add-goal": {
        const text = byId("ccGoalText")?.value.trim();
        if (!text) return toast("Describe the goal first.");
        await goalAction({ action: "set", text, target_fps: byId("ccGoalFps")?.value || null });
        byId("ccGoalText").value = ""; byId("ccGoalFps").value = "";
        return;
      }
      default:
    }
  });

  window.VDClaudeConsole = { open: openConsole, refresh: refreshStatus, send };

  if (!mount()) document.addEventListener("DOMContentLoaded", mount, { once: true });
  // App-wide: show Claude's approval requests wherever the user is. Pages mode has no backend.
  setTimeout(() => { if (!pages()) pollBanner(); }, 1500);
})();
