let STATE = null;
let CHAT = null;
let APPROVALS = [];
let ACTIVE_ROOM = "general-lobby";
let CHAT_UNREAD = 0;
let EDITING_MOD_ID = null;
let FEED_ITEMS = [];
let FEED_SOCIALS = [];
let FEED_IDX = 0;
let FEED_PAUSED = false;
let FEED_TIMER = null;
let LIVE_FRAME_TIMER = null;
let LIVE_FRAME_ACTIVE = false;
let LOG_RENDER_TIMER = null;
let REPO_VENDOR_FILTER = "all";

const $ = (id) => document.getElementById(id);

function ipc(msg) {
  try {
    if (window.ipc && typeof window.ipc.postMessage === "function") {
      window.ipc.postMessage(msg);
      return true;
    }
  } catch (_) {}
  return false;
}

function showToast(msg) {
  const box = $("toastBox");
  box.textContent = msg;
  box.classList.remove("hidden");
  clearTimeout(box._t);
  box._t = setTimeout(() => box.classList.add("hidden"), 3500);
}

async function api(path, method = "GET", body = null) {
  const opts = { method, headers: { "Content-Type": "application/json" } };
  if (body !== null) opts.body = JSON.stringify(body);
  try {
    const res = await fetch(path, opts);
    return await res.json();
  } catch (err) {
    return { ok: false, error: err?.message || "Connection interrupted" };
  }
}

function fmtTime(sec) {
  const s = Math.max(0, Number(sec || 0));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

function getViewportRectPayload() {
  const vp = $("devGameViewport");
  if (!vp) return null;
  const r = vp.getBoundingClientRect();
  if (r.width < 120 || r.height < 80) return null;
  const dpr = window.devicePixelRatio || 1;
  return {
    client_x: Math.round(r.left * dpr), client_y: Math.round(r.top * dpr),
    x: Math.round((window.screenX + r.left) * dpr), y: Math.round((window.screenY + r.top) * dpr),
    w: Math.round(r.width * dpr), h: Math.round(r.height * dpr),
  };
}

function switchTab(tabId) {
  document.querySelectorAll(".nav-item[data-tab]").forEach((el) => el.classList.toggle("active", el.dataset.tab === tabId));
  document.querySelectorAll(".tab-pane").forEach((el) => el.classList.toggle("active", el.id === `tab-${tabId}`));
  document.querySelector(".stage")?.classList.toggle("flush-stage", tabId === "messages");
  if (tabId === "dev") {
    loadRsiRuns();
    loadGitDetails();
    api("/api/dev/embed-visibility", "POST", { visible: true });
  } else {
    api("/api/dev/embed-visibility", "POST", { visible: false });
  }
  if (tabId === "repositories") loadApprovals();
  if (tabId === "messages") {
    CHAT_UNREAD = 0;
    renderChatUnread();
    renderChatAll();
  }
  syncLiveFramePolling();
}

function switchDevSubTab(subId) {
  document.querySelectorAll("#devSubTabs .seg-btn[data-devsub]").forEach((el) => el.classList.toggle("active", el.dataset.devsub === subId));
  document.querySelectorAll(".dev-subpane").forEach((el) => el.classList.toggle("active", el.id === `devsub-${subId}`));
  if (subId === "rsi") loadRsiRuns();
  if (subId === "git") loadGitDetails();
  syncLiveFramePolling();
}

function syncLiveFramePolling() {
  const devOpen = $("tab-dev")?.classList.contains("active") && $("devsub-viewport")?.classList.contains("active");
  const running = STATE?.status === "RUNNING";
  if (devOpen && running && !STATE?.embedded_in_launcher) {
    if (!LIVE_FRAME_ACTIVE) {
      LIVE_FRAME_ACTIVE = true;
      const scheduleNext = (delay) => { if (LIVE_FRAME_ACTIVE) LIVE_FRAME_TIMER = setTimeout(tick, delay); };
      const tick = () => {
        if (!LIVE_FRAME_ACTIVE) return;
        const img = $("devLiveImg");
        if (!img) return scheduleNext(900);
        const probe = new Image();
        let settled = false;
        const done = (ok) => {
          if (settled) return;
          settled = true;
          if (ok && LIVE_FRAME_ACTIVE) {
            img.src = probe.src;
            img.classList.remove("hidden");
            $("devVpPlaceholder")?.classList.add("hidden");
          }
          scheduleNext(850);
        };
        probe.onload = () => done(true);
        probe.onerror = () => done(false);
        probe.src = `/api/dev/live-frame?t=${Date.now()}`;
      };
      scheduleNext(450);
    }
  } else {
    LIVE_FRAME_ACTIVE = false;
    if (LIVE_FRAME_TIMER) { clearTimeout(LIVE_FRAME_TIMER); LIVE_FRAME_TIMER = null; }
    if (!running) {
      $("devLiveImg")?.classList.add("hidden");
      $("devVpPlaceholder")?.classList.remove("hidden");
    }
  }
}

function renderStatusControls(status, hw, tel) {
  if (!hw || !tel) return;
  const vramUsed = (hw.vram_used_mb / 1024).toFixed(1);
  const vramTot = Math.max(1, Math.round(hw.vram_total_mb / 1024));
  $("hwStatLine").textContent = `VRAM ${vramUsed}/${vramTot} GB · RAM ${hw.ram_used_gb}/${hw.ram_total_gb} GB`;
  $("trayDot").className = `tray-dot ${STATE?.tray_active ? "on" : ""}`;

  const dm = STATE?.config?.display_mode || "windowed";
  const ws = STATE?.config?.window_size || "800x450";
  const modeMap = { windowed: `${ws} Windowed`, borderless: "Borderless Window", fullscreen: "Fullscreen", dev_docked: "In Dev Window" };
  const winTxt = modeMap[dm] || `${ws} Windowed`;
  $("sideModeText").textContent = `${winTxt} · ${tel.fps > 0 ? `${tel.fps.toFixed(1)} FPS` : "-- FPS"}`;

  const rtInfo = STATE?.active_runtime_info;
  if (rtInfo) $("sideRuntimeText").textContent = rtInfo.name.split(" (")[0];

  const running = status === "RUNNING";
  const building = status === "BUILDING";
  $("footerPlayBtn").classList.toggle("hidden", running);
  $("footerRunWrap").classList.toggle("hidden", !running);
  $("devLaunchInsideBtn").classList.toggle("hidden", running);
  $("vhudStopBtn").classList.toggle("hidden", !running);

  if (running) {
    $("sideStatusBadge").textContent = "LIVE";
    $("sideStatusBadge").className = "status-badge running";
    $("sideStatusDot").className = "status-dot running";
    $("sideStatusText").textContent = `Playing... ${fmtTime(tel.uptime_s)}`;
    $("footerPlayingText").textContent = `Playing... ${fmtTime(tel.uptime_s)}`;
  } else if (building) {
    $("sideStatusBadge").textContent = "BUILD";
    $("sideStatusBadge").className = "status-badge";
    $("sideStatusDot").className = "status-dot building";
    $("sideStatusText").textContent = STATE?.job_kind || "Working";
  } else {
    $("sideStatusBadge").textContent = "READY";
    $("sideStatusBadge").className = "status-badge ready";
    $("sideStatusDot").className = "status-dot ready";
    $("sideStatusText").textContent = "Standby";
  }

  $("hudFps").textContent = tel.fps > 0 ? tel.fps.toFixed(1) : "--";
  $("hudMs").textContent = tel.ms > 0 ? `${tel.ms.toFixed(1)} ms · ${tel.draws || 0}d` : "-- ms";
  $("hudWin").textContent = tel.window_rect ? `${tel.window_rect.w}×${tel.window_rect.h} (${tel.window_rect.x},${tel.window_rect.y})` : winTxt;
  $("hudUptime").textContent = fmtTime(tel.uptime_s);
  syncLiveFramePolling();
}

function renderTopHeroAndFooter() {
  const cfg = STATE.config;
  $("devModePill").classList.toggle("hidden", !STATE.dev_mode);
  const dm = cfg.display_mode || (cfg.fullscreen ? "fullscreen" : "windowed");
  const ws = cfg.window_size || "800x450";
  $("footerWindowSelect").value = dm === "fullscreen" ? "fullscreen:1920x1080" : dm === "borderless" ? "borderless:1280x720" : dm === "dev_docked" ? "dev_docked:800x450" : `windowed:${ws}`;

  const rtInfo = STATE.active_runtime_info;
  const presetInfo = cfg.presets[cfg.active_preset];
  $("heroStackSubtitle").textContent = `${rtInfo ? rtInfo.name : "NVIDIA 8GB Stack"} · ${presetInfo ? presetInfo.label : "NVIDIA 8GB Speed"}`;

  const gSel = $("footerGameSelect");
  gSel.innerHTML = "";
  (cfg.games || [{ id: "miami_sim", name: "Miami Simulator" }]).forEach((g) => {
    const o = document.createElement("option");
    o.value = g.id; o.textContent = g.name;
    if (g.id === cfg.active_game) o.selected = true;
    gSel.appendChild(o);
  });

  const pSel = $("footerProfileSelect");
  pSel.innerHTML = "";
  Object.entries(cfg.presets || {}).forEach(([pid, p]) => {
    const o = document.createElement("option");
    o.value = pid; o.textContent = p.label.split(" (")[0];
    if (pid === cfg.active_preset) o.selected = true;
    pSel.appendChild(o);
  });

  const pm = cfg.play_mode || "single_player";
  document.querySelectorAll("#footerPlayModeSeg .seg-btn[data-playmode]").forEach((b) => b.classList.toggle("active", b.dataset.playmode === pm));
}

function renderFeedSlide() {
  if (!FEED_ITEMS.length) return;
  FEED_IDX = ((FEED_IDX % FEED_ITEMS.length) + FEED_ITEMS.length) % FEED_ITEMS.length;
  const item = FEED_ITEMS[FEED_IDX];
  $("feedCatBadge").textContent = item.category || "PULSE";
  $("feedSourceAge").textContent = `${item.source || ""} · ${item.age || "Live"}`;
  $("feedTitle").textContent = item.title || "";
  $("feedDesc").textContent = item.body || "";
  const actBtn = $("feedActionBtn");
  actBtn.textContent = item.cta || "Inspect →";
  actBtn.dataset.actionTab = item.action_tab || "guide";
  const bars = $("feedBars");
  bars.innerHTML = "";
  FEED_ITEMS.forEach((_, idx) => {
    const b = document.createElement("div");
    b.className = `feed24-bar ${idx === FEED_IDX ? "active" : ""}`;
    b.addEventListener("click", () => { FEED_IDX = idx; renderFeedSlide(); });
    bars.appendChild(b);
  });
}

function renderNewsSocials() {
  const box = $("newsSocialsBox");
  if (!box) return;
  box.innerHTML = "";
  if (!FEED_SOCIALS.length) { box.innerHTML = `<div class="muted">No channels loaded yet.</div>`; return; }
  FEED_SOCIALS.forEach((s) => {
    const row = document.createElement("div");
    row.className = "social-row";
    row.innerHTML = `
      <div class="news-title"><span><strong>${s.title}</strong> <span class="muted">· ${s.handle || ""}</span></span><span class="news-tag">${s.platform || "CHANNEL"}</span></div>
      <div class="news-body">${s.body || ""}</div>
    `;
    row.addEventListener("click", () => {
      if (s.url && s.url.startsWith("tab:")) {
        switchTab(s.url.slice(4));
        if (s.url === "tab:dev") switchDevSubTab("ai");
      } else if (s.url && s.url.startsWith("https://")) {
        api("/api/open-external", "POST", { url: s.url });
      }
    });
    box.appendChild(row);
  });
}

async function loadFeed24h() {
  try {
    const res = await api("/api/feed24h");
    if (res.ok) {
      if (Array.isArray(res.items) && res.items.length) { FEED_ITEMS = res.items; renderFeedSlide(); }
      if (Array.isArray(res.socials)) { FEED_SOCIALS = res.socials; renderNewsSocials(); }
    }
  } catch (_) {}
  if (!FEED_TIMER) {
    FEED_TIMER = setInterval(() => {
      if (!FEED_PAUSED && FEED_ITEMS.length > 1) { FEED_IDX = (FEED_IDX + 1) % FEED_ITEMS.length; renderFeedSlide(); }
    }, 7000);
  }
}

function renderHomeLower() {
  if (!STATE) return;
  const cfg = STATE.config;
  $("masterModSwitch").checked = !!cfg.master_mods_enabled;
  const grid = $("homeModCards");
  grid.innerHTML = "";
  cfg.mods.slice(0, 4).forEach((m) => {
    const card = document.createElement("div");
    card.className = "mod-mini-card";
    card.innerHTML = `
      <div class="mod-mini-left"><img src="${m.icon}" class="mod-mini-thumb" alt="${m.name}" /><div class="mod-mini-name">${m.name}</div></div>
      <div style="display:flex;align-items:center;gap:6px;">
        <label class="grey-switch"><input type="checkbox" ${m.enabled ? "checked" : ""} data-toggle-id="${m.id}" /><span class="slider"></span></label>
        <button class="raised-btn raised-xs" data-config-id="${m.id}">Edit</button>
      </div>
    `;
    grid.appendChild(card);
  });

  const pulseEl = $("homeChatList");
  if (pulseEl) {
    pulseEl.innerHTML = "";
    const msgs = [];
    if (CHAT && CHAT.messages_by_room) {
      Object.entries(CHAT.messages_by_room).forEach(([rid, arr]) => arr.forEach((m) => msgs.push({ ...m, room_id: rid })));
    }
    msgs.sort((a, b) => (b.ts || 0) - (a.ts || 0));
    const peerCount = CHAT?.peers?.length || 0;
    const hdr = document.createElement("div");
    hdr.className = "news-item";
    hdr.innerHTML = `<div class="news-title"><span>${CHAT?.rooms?.length || 5} P2P Channels Active</span><span class="news-tag">${peerCount} peer(s)</span></div><div class="news-body">UDP 18429 LAN/VPN discovery ready (${CHAT?.local_addr || "http://127.0.0.1:18420"}).</div>`;
    pulseEl.appendChild(hdr);
    msgs.slice(0, 3).forEach((m) => {
      const d = document.createElement("div");
      d.className = "news-item";
      d.innerHTML = `<div class="news-title"><span>${m.author} in #${m.room_id}</span><span class="news-tag">${m.type === "fork_push" ? "FORK PUSH" : "CHAT"}</span></div><div class="news-body">${m.text}</div>`;
      pulseEl.appendChild(d);
    });
  }

  const fullNewsEl = $("newsFullList");
  if (fullNewsEl) {
    fullNewsEl.innerHTML = "";
    const combined = (cfg.news || []).map((n) => ({ title: n.title, body: n.body, category: n.tag || "UPDATE" }));
    combined.forEach((n) => {
      const card = document.createElement("div");
      card.className = "news-card-entry";
      card.innerHTML = `<div class="news-title"><span>${n.title}</span><span class="news-tag">${n.category}</span></div><div class="news-body">${n.body}</div>`;
      fullNewsEl.appendChild(card);
    });
  }
  renderNewsSocials();
}

function renderChatUnread() {
  const b = $("chatUnreadBadge");
  if (b) { b.textContent = String(CHAT_UNREAD); b.classList.toggle("hidden", CHAT_UNREAD <= 0); }
}

function avatarInitials(name) {
  const parts = String(name || "?").trim().split(/[\s\-_]+/).filter(Boolean);
  return parts.length >= 2 ? (parts[0][0] + parts[1][0]).toUpperCase() : String(name || "?").slice(0, 2).toUpperCase();
}

function renderChatAll() {
  if (!CHAT) return;
  const h = CHAT.handle || "Pilot";
  if ($("chatHandleInput") && document.activeElement !== $("chatHandleInput")) $("chatHandleInput").value = h;
  if ($("chatMeAvatar")) $("chatMeAvatar").textContent = avatarInitials(h);
  $("chatLocalEndpoint").textContent = CHAT.local_addr || "http://127.0.0.1:18420";

  const rList = $("chatRoomList");
  rList.innerHTML = "";
  (CHAT.rooms || []).forEach((r) => {
    const b = document.createElement("button");
    b.className = `chat-room-btn ${r.id === ACTIVE_ROOM ? "active" : ""}`;
    const count = (CHAT.messages_by_room?.[r.id] || []).length;
    b.innerHTML = `<span># ${r.name}</span>${count > 0 ? `<span class="chat-count-pill">${count}</span>` : ""}`;
    b.addEventListener("click", () => { ACTIVE_ROOM = r.id; renderChatAll(); });
    rList.appendChild(b);
  });

  const activeMeta = (CHAT.rooms || []).find((r) => r.id === ACTIVE_ROOM) || { name: ACTIVE_ROOM, topic: "" };
  $("chatActiveRoomTitle").textContent = `#${activeMeta.name}`;
  $("chatActiveRoomTopic").textContent = activeMeta.topic || "";
  if ($("chatMessageInput")) $("chatMessageInput").placeholder = `Message #${activeMeta.name}...`;

  const feed = $("chatMessageFeed");
  feed.innerHTML = "";
  (CHAT.messages_by_room?.[ACTIVE_ROOM] || []).forEach((m) => {
    const row = document.createElement("div");
    row.className = "chat-row";
    const tsStr = m.ts ? new Date(m.ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
    let extra = "";
    if (m.type === "fork_push" && m.fork) {
      extra = `
        <div class="chat-fork-embed">
          <div class="news-title"><span>${m.fork.label || m.fork.repo_key} · <code>${m.fork.branch}</code></span><span class="news-tag">${m.fork.sha || "HEAD"}</span></div>
          <div class="news-body">${m.fork.subject || ""}</div>
          <div class="pane-actions" style="margin-top:3px;">
            <button class="raised-btn raised-xs" data-copy-sha="${m.fork.sha || ""}">Copy SHA</button>
            ${m.fork.remote_url ? `<button class="raised-btn raised-xs" data-copy-remote="${m.fork.remote_url}">Copy Remote</button>` : ""}
          </div>
        </div>`;
    }
    row.innerHTML = `
      <div class="chat-avatar">${avatarInitials(m.author)}</div>
      <div class="chat-row-body">
        <div class="chat-msg-head"><span class="chat-msg-author">${m.author || "Peer"}</span><span class="chat-msg-time">${tsStr}</span></div>
        <div class="chat-msg-text">${m.text || ""}</div>
        ${extra}
      </div>`;
    feed.appendChild(row);
  });
  feed.scrollTop = feed.scrollHeight;

  const pList = $("chatPeerList");
  pList.innerHTML = "";
  const peers = CHAT.peers || [];
  if (!peers.length) {
    pList.innerHTML = `<div class="muted" style="padding:10px;font-size:11.5px;line-height:1.45;">Listening on UDP 18429 for LAN/VPN peers. Click <strong>+</strong> above to add any friend or server URL.</div>`;
  } else {
    peers.forEach((p) => {
      const d = document.createElement("div");
      d.className = "chat-peer-row";
      d.innerHTML = `
        <div class="news-title"><span><span class="tray-dot ${p.online ? "on" : ""}" style="display:inline-block;margin-right:5px;"></span>${p.name}</span><span class="news-tag">${p.online ? `${p.latency_ms ?? 1}ms` : "offline"}</span></div>
        <div class="muted" style="font-size:10.5px;">${p.url}</div>`;
      pList.appendChild(d);
    });
  }
}

async function loadChatState() {
  const res = await api("/api/chat/state");
  if (res.ok) { CHAT = res; renderChatAll(); renderHomeLower(); }
}

function renderApprovals() {
  const box = $("approvalsList");
  const badge = $("approvalsBadge");
  const pendingCount = APPROVALS.filter((a) => a.status === "pending").length;
  if (badge) { badge.textContent = String(pendingCount); badge.classList.toggle("hidden", pendingCount <= 0); }
  if (!box) return;
  box.innerHTML = "";
  if (!APPROVALS.length) { box.innerHTML = `<div class="muted">No commit approval requests yet. Submit from a fork or click + Submit Commit.</div>`; return; }
  APPROVALS.forEach((a) => {
    const d = document.createElement("div");
    d.className = "commit-row";
    const stCls = a.status === "approved" ? "lic-gpl3" : a.status === "rejected" ? "lic-gpl2" : "";
    const actions = a.status === "pending"
      ? `<button class="raised-btn raised-xs" data-approve-id="${a.id}" ${a.firewall_ok ? "" : "disabled"}>Approve &amp; Apply</button><button class="raised-btn raised-xs" data-reject-id="${a.id}">Reject</button>`
      : `<span class="lic-pill ${stCls}">${a.status.toUpperCase()}</span>`;
    d.innerHTML = `
      <div style="min-width:0;">
        <div><span class="commit-sha">${a.sha}</span> <strong>${a.source_repo}</strong> → <code>${a.runtime_id}</code></div>
        <div class="muted" style="font-size:11px;">${a.subject} · <span style="color:${a.firewall_ok ? "#6ef097" : "#ff8e8e"}">${a.firewall_ok ? "Firewall PASS" : "Firewall BLOCK"}</span></div>
      </div>
      <div class="pane-actions">${actions}</div>
    `;
    box.appendChild(d);
  });
}

async function loadApprovals() {
  const res = await api("/api/approvals");
  if (res.ok) { APPROVALS = res.approvals || []; renderApprovals(); }
}

function renderDevRuntimesAndMilestones() {
  const git = STATE.git_info || {};
  $("gitBranchLabel").textContent = `Branch: ${git.branch || "main"} · HEAD: ${git.head || "--"}`;
  $("gitDirtyLabel").textContent = `${git.dirty || 0} pending working tree change(s)`;

  const mGrid = $("milestonesGrid");
  mGrid.innerHTML = "";
  ((STATE.milestones || {}).milestones || []).forEach((m) => {
    const card = document.createElement("div");
    card.className = "ms-card";
    const checks = (m.checks || []).map((c) => `<li>• ${c}</li>`).join("");
    const canMerge = m.status !== "merged" && m.id !== "m4_release_exe_freeze";
    card.innerHTML = `
      <div class="ms-top"><strong>${m.title}</strong><span class="ms-pill ${m.status}">${m.status}</span></div>
      <div class="rt-meta">${m.description}</div>
      <ul class="ms-checks">${checks}</ul>
      <div class="rt-btns">
        ${canMerge ? `<button class="raised-btn raised-xs" data-merge-ms="${m.id}">Promote</button>` : ""}
        ${m.status === "in_progress" ? `<button class="raised-btn raised-xs" data-mark-ready="${m.id}">Mark Ready</button>` : ""}
      </div>`;
    mGrid.appendChild(card);
  });

  const rtGrid = $("runtimeCardsGrid");
  rtGrid.innerHTML = "";
  STATE.runtimes_info.forEach((rt) => {
    const isActive = STATE.config.active_runtime === rt.id;
    const isGpl2 = rt.license.includes("GPL-2.0") || rt.standalone_only;
    const card = document.createElement("div");
    card.className = `rt-card ${isActive ? "active" : ""}`;
    card.innerHTML = `
      <div class="rt-top">
        <div><div class="rt-name">${rt.name}</div><div class="rt-meta">${rt.upstream} · <code>${rt.git_branch || rt.branch}</code></div></div>
        <span class="lic-pill ${isGpl2 ? "lic-gpl2" : "lic-gpl3"}">${rt.license}</span>
      </div>
      <div class="rt-meta">${rt.notes}</div>
      <div class="rt-meta">Repo: <strong>${rt.repo_exists ? "Cloned ✓" : "Not cloned"}</strong> · Binary: <strong>${rt.exe_exists ? "Built ✓" : "Optional"}</strong> · Cache: <strong>${rt.cache_size_mb} MB</strong></div>
      <div class="rt-btns">
        <button class="raised-btn ${isActive ? "raised-play-sm" : "raised-sm"}" data-activate-rt="${rt.id}">${isActive ? "Active" : "Activate"}</button>
        <button class="raised-btn raised-sm" data-build-rt="${rt.id}">Build</button>
      </div>`;
    rtGrid.appendChild(card);
  });

  $("activeSaveLabel").textContent = STATE.config.save_slot || "(live save)";
  const sList = $("savesList");
  sList.innerHTML = "";
  STATE.saves.forEach((s) => {
    const row = document.createElement("div");
    row.className = "save-row";
    row.innerHTML = `<span><strong>${s.name}</strong> <span class="muted">· ${s.files} files · ${s.size_kb} KB</span></span><button class="raised-btn raised-xs" data-restore-save="${s.name}">Restore</button>`;
    sList.appendChild(row);
  });

  if (STATE.ai_config) {
    if ($("aiEndpointInput") && !document.activeElement?.id?.startsWith("ai")) $("aiEndpointInput").value = STATE.ai_config.endpoint || "";
    if ($("aiModelInput") && !document.activeElement?.id?.startsWith("ai")) $("aiModelInput").value = STATE.ai_config.model || "";
  }
}

function renderModsFull() {
  const grid = $("modsFullGrid");
  grid.innerHTML = "";
  STATE.config.mods.forEach((m) => {
    const card = document.createElement("div");
    card.className = "rt-card";
    card.innerHTML = `
      <div class="rt-top">
        <div style="display:flex;gap:10px;align-items:center;">
          <img src="${m.icon}" style="width:40px;height:40px;border-radius:6px;" />
          <div><div class="rt-name">${m.name}</div><div class="rt-meta">${m.version} · ${m.author}</div></div>
        </div>
        <label class="grey-switch"><input type="checkbox" ${m.enabled ? "checked" : ""} data-toggle-id="${m.id}" /><span class="slider"></span></label>
      </div>
      <div class="rt-meta">${m.description}</div>
      <div class="rt-btns"><button class="raised-btn raised-sm" data-config-id="${m.id}">Configure</button></div>`;
    grid.appendChild(card);
  });
}

function renderSettings() {
  const cfg = STATE.config;
  const pSel = $("settingPreset");
  pSel.innerHTML = "";
  Object.entries(cfg.presets).forEach(([pid, p]) => {
    const o = document.createElement("option");
    o.value = pid; o.textContent = p.label;
    if (pid === cfg.active_preset) o.selected = true;
    pSel.appendChild(o);
  });
  const rSel = $("settingRuntime");
  rSel.innerHTML = "";
  cfg.runtimes.forEach((rt) => {
    const o = document.createElement("option");
    o.value = rt.id; o.textContent = rt.name;
    if (rt.id === cfg.active_runtime) o.selected = true;
    rSel.appendChild(o);
  });

  $("settingConsole").value = cfg.console || "profile-s";
  $("settingWindowSize").value = cfg.window_size || "800x450";
  $("settingDisplayMode").value = cfg.display_mode || (cfg.fullscreen ? "fullscreen" : "windowed");
  $("settingSmoothMotion").checked = !!cfg.smooth_motion;
  $("settingAutoEnter").checked = cfg.auto_enter_game !== false;
  $("settingGameExe").value = cfg.game?.exe || "./workspace/miami-simulator/MiamiSimulator.exe";
  $("settingWorkspaceDir").value = cfg.workspace_dir || "./workspace";
  $("settingModsDir").value = cfg.game?.mods_dir || "./workspace/mods";
  $("settingTrackerUrl").value = cfg.tracker_url || "";
  $("effectiveEnvBox").textContent = Object.entries(STATE.effective_env).map(([k, v]) => `${k}=${v}`).join("\n");

  const wfList = $("workspaceFoldersList");
  if (wfList && Array.isArray(STATE.workspace_folders)) {
    wfList.innerHTML = "";
    STATE.workspace_folders.forEach((f) => {
      const r = document.createElement("div");
      r.className = "save-row";
      r.innerHTML = `<span><strong>${f.label}</strong> <span class="muted">· ${f.exists ? `${f.file_count} files` : "not initialized"}</span></span><button class="raised-btn raised-xs" data-open-ws="${f.key}">Open</button>`;
      wfList.appendChild(r);
    });
  }
}

function renderRepositories() {
  const cfg = STATE.config;
  const tgt = $("combinerTarget");
  tgt.innerHTML = "";
  STATE.runtimes_info.filter((r) => !r.standalone_only && !r.license.includes("GPL-2.0")).forEach((r) => {
    const o = document.createElement("option");
    o.value = r.id; o.textContent = r.name;
    if (r.id === cfg.active_runtime) o.selected = true;
    tgt.appendChild(o);
  });

  const src = $("combinerSource");
  const curSrc = src.value;
  src.innerHTML = "";
  cfg.tracked_repos.filter((r) => r.combinable).forEach((r) => {
    const o = document.createElement("option");
    o.value = r.repo; o.textContent = `${r.repo} (${r.tag})`;
    if (r.repo === curSrc) o.selected = true;
    src.appendChild(o);
  });

  const tbody = $("workshopRepoTbody");
  tbody.innerHTML = "";
  const rawList = STATE.workshop_repos && STATE.workshop_repos.length ? STATE.workshop_repos : cfg.tracked_repos;
  const list = REPO_VENDOR_FILTER === "all" ? rawList : rawList.filter((r) => (r.vendor || "cross") === REPO_VENDOR_FILTER);
  const vendorLabels = { nvidia: "NVIDIA", amd: "AMD", cross: "CROSS", standalone: "STANDALONE" };
  list.forEach((r) => {
    const isGpl2 = !r.combinable || (r.license && r.license.includes("GPL-2.0"));
    const v = r.vendor || (isGpl2 ? "standalone" : "cross");
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${r.repo}</strong></td>
      <td><span class="vendor-pill ${v}">${vendorLabels[v] || v.toUpperCase()}</span></td>
      <td>${r.tag || ""}</td>
      <td><span class="lic-pill ${isGpl2 ? "lic-gpl2" : "lic-gpl3"}">${r.license || "GPL-3.0"}</span></td>
      <td>${r.stars || "-"}</td>
      <td>${r.pushed_at || "-"}</td>
      <td style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <span>${r.latest_commit || "Tracked fork"}</span>
        <button class="raised-btn raised-xs" data-remove-repo="${r.repo}" title="Remove repo">×</button>
      </td>`;
    tbody.appendChild(tr);
  });
  renderApprovals();
}

function renderLogs() {
  const pre = $("drawerLog");
  if (!pre || !STATE) return;
  const f = ($("logFilterInput")?.value || "").trim().toLowerCase();
  pre.textContent = (STATE.log_tail || []).filter((l) => !f || l.toLowerCase().includes(f)).slice(-120).join("\n");
  pre.scrollTop = pre.scrollHeight;
}

function scheduleRenderLogs() {
  if (LOG_RENDER_TIMER) return;
  LOG_RENDER_TIMER = setTimeout(() => { LOG_RENDER_TIMER = null; if ($("tab-dev")?.classList.contains("active")) renderLogs(); }, 220);
}

async function loadRsiRuns() {
  const tbody = $("rsiRunsTbody");
  if (!tbody) return;
  const res = await api("/api/rsi-runs");
  if (!res.ok) return;
  tbody.innerHTML = "";
  if (!res.runs.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="muted">No telemetry runs recorded under ./workspace/runs yet.</td></tr>`;
    return;
  }
  res.runs.forEach((r) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${r.run_name}</strong><div class="muted" style="font-size:10.5px;">${r.mtime}</div></td>
      <td>${r.console}</td><td>${r.elapsed_s}s</td><td>${r.peak_vram_mb} MB</td>
      <td>${r.peak_ws_mb} MB / ${r.peak_priv_mb} MB</td><td>${r.pso_before_kb} → ${r.pso_after_kb} KB</td>
      <td><strong>${r.non_black_count}</strong> / ${r.captured_count}</td>`;
    tbody.appendChild(tr);
  });
}

async function loadGitDetails() {
  const repoKey = $("devGitRepoSelect")?.value || "launcher";
  const res = await api(`/api/dev/git-details?repo=${encodeURIComponent(repoKey)}`);
  if (!res.ok) { $("devGitSummary").textContent = res.error; $("devGitLogBox").textContent = ""; return; }
  $("devGitSummary").textContent = `${res.label} · Branch: ${res.branch} · Dirty: ${res.dirty_count}`;
  const rSel = $("devRemoteSelect");
  rSel.innerHTML = "";
  (res.remotes || ["origin"]).forEach((rem) => { const o = document.createElement("option"); o.value = rem; o.textContent = rem; rSel.appendChild(o); });
  const statusBlock = res.status_lines.length ? `Pending:\n${res.status_lines.join("\n")}\n\n` : "Working tree clean.\n\n";
  $("devGitLogBox").textContent = `${statusBlock}Recent commits:\n${(res.commits || []).join("\n")}`;
}

function renderAll() {
  if (!STATE) return;
  renderStatusControls(STATE.status, STATE.hw, STATE.telemetry);
  renderTopHeroAndFooter();
  renderHomeLower();
  renderDevRuntimesAndMilestones();
  renderModsFull();
  renderSettings();
  renderRepositories();
  renderLogs();
}

function openConfigModal(modId) {
  const mod = STATE.config.mods.find((m) => m.id === modId);
  if (!mod) return;
  EDITING_MOD_ID = modId;
  $("modalTitle").textContent = `${mod.name} — Configure`;
  const body = $("modalBody");
  body.innerHTML = `<p class="sub">${mod.description}</p>`;
  (mod.config_fields || []).forEach((f) => {
    const wrap = document.createElement("label");
    wrap.style.display = "flex"; wrap.style.flexDirection = "column"; wrap.style.gap = "4px";
    wrap.textContent = `${f.label} (${f.key})`;
    if (f.type === "select" && Array.isArray(f.options)) {
      const sel = document.createElement("select");
      sel.className = "grey-input"; sel.dataset.cfgKey = f.key;
      f.options.forEach((opt) => { const o = document.createElement("option"); o.value = opt; o.textContent = opt; if (String(opt) === String(f.value)) o.selected = true; sel.appendChild(o); });
      wrap.appendChild(sel);
    } else {
      const inp = document.createElement("input");
      inp.className = "grey-input"; inp.value = f.value; inp.dataset.cfgKey = f.key;
      wrap.appendChild(inp);
    }
    body.appendChild(wrap);
  });
  $("configModal").classList.remove("hidden");
}

function handleSearch(query) {
  const box = $("searchResults");
  const q = query.trim().toLowerCase();
  if (!q || !STATE) { box.classList.add("hidden"); return; }
  const hits = [];
  STATE.config.mods.forEach((m) => { if (m.name.toLowerCase().includes(q)) hits.push({ label: m.name, kind: "Mod", tab: "mods" }); });
  STATE.runtimes_info.forEach((r) => { if (r.name.toLowerCase().includes(q)) hits.push({ label: r.name, kind: "Runtime", tab: "dev" }); });
  STATE.config.tracked_repos.forEach((f) => { if (f.repo.toLowerCase().includes(q)) hits.push({ label: f.repo, kind: "Repo", tab: "repositories" }); });
  (CHAT?.rooms || []).forEach((r) => { if (r.name.toLowerCase().includes(q)) hits.push({ label: `#${r.name}`, kind: "Chat", tab: "messages" }); });
  box.innerHTML = hits.length ? "" : `<div class="search-row"><span class="muted">No matches</span></div>`;
  hits.slice(0, 7).forEach((h) => {
    const row = document.createElement("div");
    row.className = "search-row";
    row.innerHTML = `<span>${h.label}</span><span class="search-kind">${h.kind}</span>`;
    row.addEventListener("click", () => { switchTab(h.tab); box.classList.add("hidden"); $("globalSearchInput").value = ""; });
    box.appendChild(row);
  });
  box.classList.remove("hidden");
}

async function applyWindowCompound(compound) {
  const [dm, ws] = compound.split(":");
  const res = await api("/api/settings", "POST", { display_mode: dm, window_size: ws || "800x450", fullscreen: dm === "fullscreen" });
  if (res.ok) { STATE = res.state; renderAll(); showToast(`Window mode: ${dm} (${ws || "800x450"})`); }
}

async function copyPromptBundleModal() {
  const res = await api("/api/dev/prompt-bundle", "POST", {});
  if (!res.ok) return showToast("Failed to build prompt bundle.");
  $("promptBundleText").value = res.markdown;
  try { await navigator.clipboard.writeText(res.markdown); showToast("Prompt bundle copied to clipboard!"); } catch (_) { showToast("Prompt bundle ready."); }
  $("promptModal").classList.remove("hidden");
}

async function refreshState() {
  STATE = await api("/api/state");
  renderAll();
}

function bindEvents() {
  $("titlebarDrag").addEventListener("mousedown", (e) => { if (!e.target.closest("input,button,select")) ipc("win:drag"); });
  $("sidebarBrandDrag").addEventListener("mousedown", () => ipc("win:drag"));
  $("winMinBtn").addEventListener("click", () => ipc("win:minimize"));
  $("winMaxBtn").addEventListener("click", () => ipc("win:maximize"));
  $("winCloseBtn").addEventListener("click", () => ipc("win:close"));

  document.querySelectorAll(".nav-item[data-tab]").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  document.querySelectorAll("#devSubTabs .seg-btn[data-devsub]").forEach((b) => b.addEventListener("click", () => switchDevSubTab(b.dataset.devsub)));
  document.querySelectorAll("#repoVendorFilter .seg-btn[data-vendor]").forEach((b) => {
    b.addEventListener("click", () => {
      REPO_VENDOR_FILTER = b.dataset.vendor || "all";
      document.querySelectorAll("#repoVendorFilter .seg-btn[data-vendor]").forEach((btn) => btn.classList.toggle("active", btn === b));
      if (STATE) renderRepositories();
    });
  });

  // Built-in Guide smooth scrolling + interactive quick triggers
  document.querySelectorAll(".guide-link-btn[data-guide-target]").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".guide-link-btn").forEach((x) => x.classList.toggle("active", x === b));
      $(b.dataset.guideTarget)?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  const initWs = async () => {
    const r = await api("/api/workspace/init", "POST", {});
    if (r.ok) { STATE = r.state; renderAll(); showToast("Living workspace folders initialized!"); }
  };
  $("guideInitWsBtn").addEventListener("click", initWs);
  $("initWorkspaceBtn").addEventListener("click", initWs);
  $("guideOpenSettingsBtn").addEventListener("click", () => switchTab("settings"));
  $("guideOpenMessagesBtn").addEventListener("click", () => switchTab("messages"));
  $("guideOpenReposBtn").addEventListener("click", () => switchTab("repositories"));
  $("guideOpenApprovalsBtn").addEventListener("click", () => switchTab("repositories"));
  $("guideOpenAiBtn").addEventListener("click", () => { switchTab("dev"); switchDevSubTab("ai"); });
  $("guideCopyPromptBtn").addEventListener("click", copyPromptBundleModal);
  $("guideCopyP2pBtn").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(CHAT?.local_addr || "http://127.0.0.1:18420"); showToast("Copied your P2P URL!"); } catch (_) {}
  });

  const doPlay = async (insideDev = false) => {
    const body = insideDev ? { display_mode: "dev_docked", dev_dock: getViewportRectPayload() } : {};
    const res = await api("/api/play", "POST", body);
    if (!res.ok) showToast(res.error);
    else {
      showToast(insideDev ? "Opening inside Developer Dashboard..." : "Launching Miami Simulator...");
      if (insideDev) { switchTab("dev"); switchDevSubTab("viewport"); }
      await refreshState();
    }
  };
  const doStop = async () => { await api("/api/stop", "POST", {}); await refreshState(); showToast("Stopped session cleanly."); };

  $("footerPlayBtn").addEventListener("click", () => doPlay(STATE?.config?.display_mode === "dev_docked"));
  $("devLaunchInsideBtn").addEventListener("click", () => doPlay(true));
  $("heroDevBtn").addEventListener("click", () => doPlay(true));
  $("heroConfigureBtn").addEventListener("click", () => switchTab("mods"));
  $("heroGuideBtn").addEventListener("click", () => switchTab("guide"));
  $("footerStopBtn").addEventListener("click", doStop);
  $("vhudStopBtn").addEventListener("click", doStop);
  $("footerPlayingBtn").addEventListener("click", () => switchTab("dev"));
  $("sideOpenDevBtn").addEventListener("click", () => switchTab("dev"));
  $("homeOpenMessagesBtn").addEventListener("click", () => switchTab("messages"));

  const doFocus = async () => { const r = await api("/api/dev/dock-game", "POST", { mode: "center" }); showToast(r.ok ? "Focused game window." : r.error); };
  $("topFocusBtn").addEventListener("click", doFocus);
  $("focusGameBtn").addEventListener("click", doFocus);
  $("devEmbedNativeBtn").addEventListener("click", async () => { const vp = getViewportRectPayload(); if (!vp) return showToast("Open Live Dev Viewport first."); const r = await api("/api/dev/embed-game", "POST", vp); showToast(r.message || "Embedded!"); });
  $("devSnapBtn").addEventListener("click", async () => { const r = await api("/api/capture-game-window", "POST", {}); showToast(r.ok ? "Snapshot saved" : r.error); });

  $("footerWindowSelect").addEventListener("change", (e) => applyWindowCompound(e.target.value));
  $("footerGameSelect").addEventListener("change", async (e) => { const r = await api("/api/settings", "POST", { active_game: e.target.value }); if (r.ok) { STATE = r.state; renderAll(); } });
  $("footerProfileSelect").addEventListener("change", async (e) => { const r = await api("/api/settings", "POST", { active_preset: e.target.value }); if (r.ok) { STATE = r.state; renderAll(); showToast("Profile updated."); } });
  document.querySelectorAll("#footerPlayModeSeg .seg-btn[data-playmode]").forEach((b) => b.addEventListener("click", async () => { const r = await api("/api/settings", "POST", { play_mode: b.dataset.playmode }); if (r.ok) { STATE = r.state; renderAll(); } }));

  $("feedPrevBtn").addEventListener("click", () => { FEED_IDX--; renderFeedSlide(); });
  $("feedNextBtn").addEventListener("click", () => { FEED_IDX++; renderFeedSlide(); });
  $("feedPauseBtn").addEventListener("click", () => { FEED_PAUSED = !FEED_PAUSED; $("feedPauseBtn").textContent = FEED_PAUSED ? "Resume" : "Pause"; });
  $("feedActionBtn").addEventListener("click", (e) => switchTab(e.target.dataset.actionTab || "guide"));

  // Repositories + Approvals
  $("toggleAddRepoBtn").addEventListener("click", () => $("addRepoForm").classList.toggle("hidden"));
  $("toggleManualApprovalBtn").addEventListener("click", () => $("manualApprovalForm").classList.toggle("hidden"));
  $("addRepoSubmitBtn").addEventListener("click", async () => {
    const r = await api("/api/workshop/add-repo", "POST", {
      repo: $("addRepoSlugInput").value, vendor: $("addRepoVendorSelect").value,
      tag: $("addRepoTagInput").value, license: $("addRepoLicSelect").value,
    });
    if (r.ok) { STATE = r.state; $("addRepoSlugInput").value = ""; $("addRepoTagInput").value = ""; $("addRepoForm").classList.add("hidden"); renderRepositories(); showToast("Shared repository added."); }
    else showToast(r.error);
  });
  $("submitManualApprovalBtn").addEventListener("click", async () => {
    const r = await api("/api/approvals/submit", "POST", {
      runtime_id: $("combinerTarget").value, source_repo: $("appRepoInput").value,
      sha: $("appShaInput").value, subject: $("appSubjInput").value,
      share_to_chat: $("approvalShareChatChk").checked,
    });
    if (r.ok) { APPROVALS = r.approvals; $("appShaInput").value = ""; $("appSubjInput").value = ""; $("manualApprovalForm").classList.add("hidden"); renderApprovals(); await loadChatState(); showToast("Commit submitted for approval."); }
    else showToast(r.error);
  });

  // Messages
  $("toggleNewRoomBtn").addEventListener("click", () => $("newRoomForm").classList.toggle("hidden"));
  $("toggleNewPeerBtn").addEventListener("click", () => $("newPeerForm").classList.toggle("hidden"));
  $("togglePeersBtn").addEventListener("click", () => $("chatPeersRail").classList.toggle("hidden"));
  $("toggleForkBarBtn").addEventListener("click", () => $("chatForkBar").classList.toggle("hidden"));
  $("composerForkBtn").addEventListener("click", () => { $("chatForkBar").classList.remove("hidden"); $("chatForkNoteInput").focus(); });

  const saveHandle = async () => {
    const val = $("chatHandleInput").value.trim();
    if (!val || val === CHAT?.handle) return;
    const r = await api("/api/chat/handle", "POST", { handle: val });
    if (r.ok) { CHAT = r; renderChatAll(); showToast(`Handle saved: ${r.handle}`); } else showToast(r.error);
  };
  $("chatHandleInput").addEventListener("blur", saveHandle);
  $("chatHandleInput").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); });

  $("addRoomBtn").addEventListener("click", async () => {
    const r = await api("/api/chat/rooms", "POST", { name: $("newRoomNameInput").value, topic: "Community P2P channel" });
    if (r.ok) { CHAT = r; $("newRoomNameInput").value = ""; $("newRoomForm").classList.add("hidden"); renderChatAll(); } else showToast(r.error);
  });
  $("copyP2pEndpointBtn").addEventListener("click", async () => { try { await navigator.clipboard.writeText($("chatLocalEndpoint").textContent); showToast("P2P URL copied!"); } catch (_) {} });
  $("addPeerBtn").addEventListener("click", async () => {
    const r = await api("/api/chat/peers", "POST", { name: $("newPeerNameInput").value, url: $("newPeerUrlInput").value });
    if (r.ok) { CHAT = r; $("newPeerNameInput").value = ""; $("newPeerUrlInput").value = ""; $("newPeerForm").classList.add("hidden"); renderChatAll(); showToast("Peer checked & added!"); } else showToast(r.error);
  });
  const sendChat = async () => {
    const txt = $("chatMessageInput").value.trim();
    if (!txt) return;
    const r = await api("/api/chat/send", "POST", { room_id: ACTIVE_ROOM, text: txt });
    if (r.ok) { $("chatMessageInput").value = ""; CHAT = r.chat; renderChatAll(); renderHomeLower(); } else showToast(r.error);
  };
  $("chatSendBtn").addEventListener("click", sendChat);
  $("chatMessageInput").addEventListener("keydown", (e) => { if (e.key === "Enter") sendChat(); });
  $("chatPushForkBtn").addEventListener("click", async () => {
    const r = await api("/api/chat/push-fork", "POST", { room_id: ACTIVE_ROOM, repo_key: $("chatForkRepoSelect").value, note: $("chatForkNoteInput")?.value.trim() || "" });
    if (r.ok) { CHAT = r.chat; $("chatForkNoteInput").value = ""; $("chatForkBar").classList.add("hidden"); renderChatAll(); renderHomeLower(); showToast("Fork shared cleanly!"); }
    else showToast(r.error);
  });

  // Dev, AI Workbench, Settings Bundles
  $("logFilterInput").addEventListener("input", renderLogs);
  $("refreshRsiBtn").addEventListener("click", loadRsiRuns);
  $("copyPromptBtn").addEventListener("click", copyPromptBundleModal);
  $("copyPromptAiBtn").addEventListener("click", copyPromptBundleModal);
  $("closePromptModalBtn").addEventListener("click", () => $("promptModal").classList.add("hidden"));
  $("closePromptBtn2").addEventListener("click", () => $("promptModal").classList.add("hidden"));
  $("copyPromptModalBtn").addEventListener("click", async () => { try { await navigator.clipboard.writeText($("promptBundleText").value); showToast("Copied!"); } catch (_) {} });

  $("aiPresetOllamaBtn").addEventListener("click", () => { $("aiEndpointInput").value = "http://127.0.0.1:11434/v1"; $("aiModelInput").value = "llama3.1"; });
  $("aiPresetLmBtn").addEventListener("click", () => { $("aiEndpointInput").value = "http://127.0.0.1:1234/v1"; $("aiModelInput").value = "local-model"; });
  $("saveAiConfigBtn").addEventListener("click", async () => {
    const keyVal = $("aiKeyInput").value;
    const r = await api("/api/ai/config", "POST", { endpoint: $("aiEndpointInput").value, model: $("aiModelInput").value, api_key: keyVal === "" ? "__KEEP__" : keyVal });
    if (r.ok) showToast("Saved AI settings locally to .vicedeck.local.json");
  });
  $("runAiAnalyzeBtn").addEventListener("click", async () => {
    $("aiOutputBox").textContent = "Querying configured AI endpoint...";
    const r = await api("/api/ai/analyze", "POST", { mode: $("aiModeSelect").value, prompt: $("aiPromptInput").value });
    $("aiOutputBox").textContent = r.ok ? r.reply : (r.error || "Analysis failed.");
  });

  $("devGitRepoSelect").addEventListener("change", loadGitDetails);
  $("devForkBtn").addEventListener("click", async () => { const r = await api("/api/dev/git-branch", "POST", { repo: $("devGitRepoSelect").value, branch: $("devForkBranchInput").value }); showToast(r.ok ? r.message : r.error); await loadGitDetails(); await refreshState(); });
  $("devCommitBtn").addEventListener("click", async () => { const r = await api("/api/dev/git-commit", "POST", { repo: $("devGitRepoSelect").value, message: $("devCommitMsgInput").value }); if (r.ok) $("devCommitMsgInput").value = ""; showToast(r.ok ? r.message : r.error); await loadGitDetails(); await refreshState(); });
  $("devPushBtn").addEventListener("click", async () => { const r = await api("/api/dev/git-push", "POST", { repo: $("devGitRepoSelect").value, remote: $("devRemoteSelect").value, branch: "" }); showToast(r.ok ? r.message : r.error); await loadGitDetails(); });

  $("masterModSwitch").addEventListener("change", async (e) => { const r = await api("/api/mods/toggle", "POST", { master: e.target.checked }); if (r.ok) { STATE = r.state; renderAll(); } });
  $("globalSearchInput").addEventListener("input", (e) => handleSearch(e.target.value));
  document.addEventListener("click", (e) => { if (!e.target.closest("#searchWrap")) $("searchResults").classList.add("hidden"); });

  document.body.addEventListener("change", async (e) => {
    const tid = e.target.dataset?.toggleId;
    if (tid) { const r = await api("/api/mods/toggle", "POST", { id: tid, enabled: e.target.checked }); if (r.ok) { STATE = r.state; renderAll(); } }
  });

  document.body.addEventListener("click", async (e) => {
    const d = e.target.dataset || {};
    if (d.copySha) { try { await navigator.clipboard.writeText(d.copySha); showToast(`Copied SHA ${d.copySha}`); } catch (_) {} return; }
    if (d.copyRemote) { try { await navigator.clipboard.writeText(d.copyRemote); showToast("Copied remote URL"); } catch (_) {} return; }
    if (d.configId) return openConfigModal(d.configId);
    if (d.openWs) { const r = await api("/api/workspace/open", "POST", { key: d.openWs }); if (!r.ok) showToast(r.error); return; }
    if (d.removeRepo) { const r = await api("/api/workshop/remove-repo", "POST", { repo: d.removeRepo }); if (r.ok) { STATE = r.state; renderRepositories(); showToast(`Removed ${d.removeRepo}`); } return; }
    if (d.approveId) { const r = await api("/api/approvals/approve", "POST", { id: d.approveId }); if (r.ok) { APPROVALS = r.approvals; renderApprovals(); await loadChatState(); showToast(r.message || "Approved!"); } else showToast(r.error); return; }
    if (d.rejectId) { const r = await api("/api/approvals/reject", "POST", { id: d.rejectId }); if (r.ok) { APPROVALS = r.approvals; renderApprovals(); showToast("Rejected commit."); } return; }
    if (d.activateRt) { const r = await api("/api/settings", "POST", { active_runtime: d.activateRt }); if (r.ok) { STATE = r.state; renderAll(); } }
    if (d.buildRt) { switchTab("dev"); switchDevSubTab("viewport"); const r = await api("/api/runtime/build", "POST", { runtime_id: d.buildRt }); showToast(r.ok ? `Building ${d.buildRt}...` : r.error); }
    if (d.restoreSave) { const r = await api("/api/saves/restore", "POST", { slot: d.restoreSave }); showToast(r.ok ? r.message : r.error); await refreshState(); }
    if (d.mergeMs) { const r = await api("/api/milestones/merge", "POST", { id: d.mergeMs }); showToast(r.ok ? `Promoted ${d.mergeMs}` : r.error); await refreshState(); }
  });

  $("packageExeBtn").addEventListener("click", async () => { switchTab("dev"); switchDevSubTab("viewport"); const r = await api("/api/milestones/package-exe", "POST", {}); showToast(r.ok ? "Compiling ViceDeck.exe..." : r.error); });
  $("closeModalBtn").addEventListener("click", () => $("configModal").classList.add("hidden"));
  $("cancelModalBtn").addEventListener("click", () => $("configModal").classList.add("hidden"));
  $("saveModalBtn").addEventListener("click", async () => {
    const vals = {};
    $("modalBody").querySelectorAll("[data-cfg-key]").forEach((el) => { vals[el.dataset.cfgKey] = el.value; });
    const res = await api("/api/mods/config", "POST", { id: EDITING_MOD_ID, values: vals });
    $("configModal").classList.add("hidden");
    if (res.ok) { STATE = res.state; renderAll(); showToast("Mod config saved."); }
  });

  $("openOverlayBtn").addEventListener("click", () => api("/api/mods/open-folder", "POST", {}));
  $("openNewModBtn").addEventListener("click", () => $("createModModal").classList.remove("hidden"));
  $("closeCreateModalBtn").addEventListener("click", () => $("createModModal").classList.add("hidden"));
  $("cancelCreateModalBtn").addEventListener("click", () => $("createModModal").classList.add("hidden"));
  $("submitCreateModBtn").addEventListener("click", async () => {
    const res = await api("/api/mods/create", "POST", { name: $("newModName").value, description: $("newModDesc").value, env_key: $("newModKey").value, env_val: $("newModVal").value });
    if (res.ok) { STATE = res.state; $("createModModal").classList.add("hidden"); renderAll(); showToast("Custom mod added!"); }
  });

  $("snapshotSaveBtn").addEventListener("click", async () => { const r = await api("/api/saves/snapshot", "POST", { name: $("snapshotNameInput").value }); if (r.ok) { STATE = r.state; renderAll(); showToast(r.message); } else showToast(r.error); });
  $("scanWorkshopBtn").addEventListener("click", async () => { showToast("Scanning shared repos..."); const r = await api("/api/workshop/scan", "POST", {}); if (r.ok) { await refreshState(); await loadFeed24h(); showToast(`Scanned ${r.repos.length} repos.`); } });
  $("refreshNewsBtn").addEventListener("click", async () => { await loadFeed24h(); await refreshState(); showToast("Feed refreshed."); });

  $("fetchCommitsBtn").addEventListener("click", async () => {
    const repo = $("combinerSource").value;
    $("combinerCommitsList").innerHTML = `<div class="muted">Fetching commits from ${repo}...</div>`;
    const res = await api("/api/workshop/commits", "POST", { repo });
    const box = $("combinerCommitsList");
    if (!res.ok) { box.innerHTML = `<div style="color:#ff8e8e">${res.error}</div>`; return; }
    box.innerHTML = "";
    res.commits.forEach((c) => {
      const row = document.createElement("div");
      row.className = "commit-row";
      row.innerHTML = `<div><span class="commit-sha">${c.sha}</span> ${c.message}</div><div class="pane-actions"><button class="raised-btn raised-xs" data-act="approve">Submit Approval</button><button class="raised-btn raised-xs" data-act="pick">Cherry-Pick</button></div>`;
      row.querySelector('[data-act="approve"]').addEventListener("click", async () => {
        const ar = await api("/api/approvals/submit", "POST", { runtime_id: $("combinerTarget").value, source_repo: repo, sha: c.full_sha, subject: c.message, share_to_chat: $("approvalShareChatChk").checked });
        if (ar.ok) { APPROVALS = ar.approvals; renderApprovals(); await loadChatState(); showToast("Submitted to Approvals Queue!"); } else showToast(ar.error);
      });
      row.querySelector('[data-act="pick"]').addEventListener("click", async () => {
        const cr = await api("/api/workshop/combine", "POST", { runtime_id: $("combinerTarget").value, repo, sha: c.full_sha, commit: true });
        showToast(cr.ok ? cr.message : cr.error);
        await refreshState();
      });
      box.appendChild(row);
    });
  });

  $("saveSettingsBtn").addEventListener("click", async () => {
    const dm = $("settingDisplayMode").value;
    const res = await api("/api/settings", "POST", {
      active_preset: $("settingPreset").value, active_runtime: $("settingRuntime").value,
      console: $("settingConsole").value, window_size: $("settingWindowSize").value,
      display_mode: dm, fullscreen: dm === "fullscreen",
      smooth_motion: $("settingSmoothMotion").checked, auto_enter_game: $("settingAutoEnter").checked,
    });
    if (res.ok) { STATE = res.state; renderAll(); showToast("Settings saved!"); }
  });

  $("savePathsBtn").addEventListener("click", async () => {
    const r = await api("/api/paths", "POST", {
      game_exe: $("settingGameExe").value, workspace_dir: $("settingWorkspaceDir").value,
      mods_dir: $("settingModsDir").value, tracker_url: $("settingTrackerUrl").value,
    });
    if (r.ok) { STATE = r.state; renderAll(); showToast("Workspace paths saved!"); }
  });

  $("exportBundleBtn").addEventListener("click", async () => {
    const r = await api("/api/config/export");
    if (!r.ok) return;
    const blob = new Blob([JSON.stringify(r.bundle, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = "vicedeck-bundle.json"; a.click();
    showToast("Exported shareable ViceDeck bundle!");
  });
  $("importBundleBtn").addEventListener("click", () => $("importBundleFile").click());
  $("importBundleFile").addEventListener("change", async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    try {
      const parsed = JSON.parse(await f.text());
      const r = await api("/api/config/import", "POST", { bundle: parsed });
      if (r.ok) { STATE = r.state; renderAll(); showToast("Imported bundle cleanly!"); }
    } catch (_) { showToast("Invalid bundle JSON file."); }
  });

  $("addCustomEnvBtn").addEventListener("click", async () => {
    const k = $("customEnvKey").value.trim(), v = $("customEnvVal").value.trim();
    if (!k) return;
    const r = await api("/api/settings", "POST", { custom_env: { ...(STATE.config.custom_env || {}), [k]: v } });
    if (r.ok) { STATE = r.state; renderSettings(); showToast(`Set ${k}=${v}`); }
  });
}

function connectSSE() {
  const es = new EventSource("/api/events");
  es.addEventListener("telemetry", (ev) => { const d = JSON.parse(ev.data); renderStatusControls(d.status, d.hw, d.telemetry); });
  es.addEventListener("status", (ev) => { const d = JSON.parse(ev.data); if (STATE) { STATE.status = d.status; renderStatusControls(d.status, STATE.hw, STATE.telemetry); } });
  es.addEventListener("log", (ev) => {
    const d = JSON.parse(ev.data);
    if (STATE) { STATE.log_tail = (STATE.log_tail || []).concat([d.line]).slice(-200); }
    scheduleRenderLogs();
  });
  es.addEventListener("chat_msg", async (ev) => {
    const msg = JSON.parse(ev.data);
    if (!$("tab-messages")?.classList.contains("active")) { CHAT_UNREAD++; renderChatUnread(); }
    await loadChatState();
    showToast(`${msg.author}: ${msg.text.slice(0, 48)}`);
  });
  es.addEventListener("hot_reload", (ev) => {
    const d = JSON.parse(ev.data);
    if (d.file === "styles.css") { const link = $("mainCss"); if (link) link.href = `styles.css?v=${d.ts}`; showToast("Hot-reloaded styles.css"); }
    else location.reload();
  });
  es.addEventListener("job_done", async (ev) => { const d = JSON.parse(ev.data); showToast(`Job ${d.kind} finished (exit ${d.exit_code}).`); await refreshState(); });
}

window.addEventListener("DOMContentLoaded", async () => {
  bindEvents();
  await refreshState();
  await Promise.all([loadFeed24h(), loadChatState(), loadApprovals()]);
  renderHomeLower();
  connectSSE();
});
