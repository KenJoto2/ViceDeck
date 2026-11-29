/* ViceDeck guide layer (loaded after app.js).
 *
 * - Setup wizard: a 3-step guided flow that ends ready to PLAY (find the game, get the recommended game engine, ready check).
 * - Guided tour: spotlight overlay over the main areas, restartable from Guide and Settings.
 * - Guide tab: rendered from the structured GUIDE_SECTIONS below (GUIDE.md is the long-form version).
 * - Messages tab: mesh status, trusted vs discovered peers, connection test and per-message delivery badges.
 *
 * Uses app.js globals (api, STATE, CHAT, ACTIVE_ROOM, PAGES_MODE, $, esc, showToast, switchTab, ...).
 * Everything here is additive: app.js keeps working if this file is missing.
 */
(function () {
  "use strict";

  const TOUR_KEY = "vicedeck_tour_seen_v1";
  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (_) {} };
  const h = (s) => (typeof esc === "function" ? esc(s) : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const byId = (id) => document.getElementById(id);
  const toast = (m) => { if (typeof showToast === "function") showToast(m); };
  const withTimeout = (promise, ms) => Promise.race([promise, new Promise((resolve) => setTimeout(() => resolve([{ ok: false, error: "timeout" }]), ms))])
    .then((v) => v);
  // One visible line in the wizard footer for a step that could not be saved (never a silent dead button).
  function wizardError(msg) {
    let el = byId("gwStepError");
    if (!el) {
      const foot = byId("gwNextBtn")?.parentElement;
      if (!foot) return;
      el = document.createElement("div");
      el.id = "gwStepError"; el.className = "gw-status gw-error gw-step-error hidden"; el.setAttribute("role", "alert");
      foot.parentElement.insertBefore(el, foot);
    }
    el.textContent = msg || "";
    el.classList.toggle("hidden", !msg);
  }
  const gotoTab = (t) => { if (typeof switchTab === "function") switchTab(t); };

  // ---------------------------------------------------------------------------
  // Focus trap shared by the wizard and the tour
  // ---------------------------------------------------------------------------
  const FOCUSABLE = 'button:not([disabled]):not(.hidden), [href], input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  function trapFocus(container, onEscape) {
    const handler = (e) => {
      if (e.key === "Escape") { e.preventDefault(); onEscape?.(); return; }
      if (e.key !== "Tab") return;
      const items = [...container.querySelectorAll(FOCUSABLE)].filter((el) => el.offsetParent !== null);
      if (!items.length) return;
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      else if (!container.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", handler, true);
    return () => document.removeEventListener("keydown", handler, true);
  }

  // ===========================================================================
  // 1. GUIDE CONTENT (structured; GUIDE.md carries the same facts in long form)
  // ===========================================================================
  const GUIDE_SECTIONS = [
    {
      id: "g-quickstart", nav: "Quick start", title: "1. QUICK START: FROM ZIP TO PLAY",
      actions: [{ label: "Run setup wizard", act: "wizard", primary: true }, { label: "Take the tour", act: "tour" }, { id: "guideOpenSettingsBtn", label: "Open Settings", act: "noop" }],
      blocks: [
        { p: "ViceDeck is a portable launcher: no installer, no admin rights, nothing bundled that runs on its own. You need <strong>Python 3.10+</strong> (tick <em>Add python.exe to PATH</em>) and, for cloning runtimes and git updates, <strong>Git</strong>." },
        { ol: [
          "From <code>github.com/KenJoto2/ViceDeck</code>, download either the <strong>release ZIP</strong> (<code>ViceDeck-&lt;version&gt;.zip</code>, smallest, has <code>release-manifest.json</code>) or the <strong>repo ZIP</strong> (Code &rarr; Download ZIP, full source). Both run the same way.",
          "Extract the <strong>whole</strong> ZIP to a normal folder (not inside the ZIP viewer, not Program Files).",
          "Double-click <code>Launch-ViceDeck.bat</code> (Linux/macOS: <code>bash app/launch.sh</code>). The first run creates <code>config.json</code>, <code>workspace/</code> and <code>logs/</code> next to it.",
          "The <strong>setup wizard</strong> opens: point it at the game, accept the GPU preset, get a runtime, and run preflight. Then press <strong>&#9654; PLAY</strong>.",
        ] },
        { p: "Launcher options: <code>--port N</code>, <code>--browser</code> (use your browser instead of the app window), <code>--dev</code> (live reload), <code>--install-extras</code> (optional pywebview window), <code>--help</code>." },
      ],
    },
    {
      id: "g-play", nav: "Playing & runtimes", title: "2. PLAYING: RUNTIMES, PRESETS & THE LAUNCH GUARD",
      actions: [{ label: "Get the game engine (setup step 2)", act: "wizard3" }, { label: "Open Repositories", act: "tab:repositories" }],
      blocks: [
        { p: "ViceDeck does not ship the game or a runtime. A <strong>runtime</strong> is the community program that actually runs the game on PC (VIctory, Leonida/Mandy, Xbox2Windows, ...). PLAY starts the active runtime with your game exe, preset and mods." },
        { ul: [
          "<strong>Launch guard:</strong> if the active runtime is not built or downloaded yet, PLAY refuses with <em>Runtime ... is not built or downloaded yet</em> and sends you to Repositories. Fix it with <em>Download release</em> (prebuilt binary from GitHub Releases into <code>workspace/runtimes/&lt;id&gt;/release-bin/</code>) or <em>Clone &amp; build</em> (needs Git, and Rust/cargo for the VIctory family).",
          "<strong>Presets</strong> are bundles of graphics settings (internal resolution, upscaler, texture pool, FPS cap). The wizard recommends one from your GPU; change it any time in the footer <code>PROFILE</code> menu.",
          "<strong>Single Player / Multiplayer</strong> in the footer sets <code>VD_MP_ENABLED</code> and writes <code>vicedeck_mp.json</code> for runtimes and mods that read it.",
          "<strong>Preview Launch Command</strong> (Settings &rarr; Graphics) shows the exact command line and environment before you launch.",
          "On a crash, ViceDeck decodes the exit code (see Troubleshooting) and offers <strong>Launch Safe Mode</strong> and a <strong>PII-scrubbed diagnostic ZIP</strong>.",
        ] },
      ],
    },
    {
      id: "g-p2p-friend", nav: "Play with a friend (P2P)", title: "3. PLAY WITH A FRIEND (P2P WALKTHROUGH)",
      actions: [{ id: "guideCopyP2pBtn", label: "Copy my node address", act: "noop" }, { id: "guideOpenMessagesBtn", label: "Open Messages", act: "noop" }, { label: "Set Mesh Passphrase", act: "settings:multiplayer" }],
      blocks: [
        { p: "ViceDeck nodes talk directly to each other. There is no ViceDeck server in the middle, so both of you need to be able to reach each other: same home network (LAN), or a VPN such as <strong>Tailscale</strong> or <strong>ZeroTier</strong>. Avoid opening the port to the whole internet." },
        { ol: [
          "<strong>Both:</strong> agree on a <strong>Mesh Passphrase</strong> and enter the same one in <em>Settings &rarr; Multiplayer &amp; P2P</em>. It is stored only in <code>.vicedeck.local.json</code> and never sent; messages are signed with it (HMAC) and anything signed with another passphrase is rejected.",
          "<strong>Both:</strong> when Windows Firewall asks about Python, allow <strong>Private networks</strong> (TCP 18430 for messages, UDP 18429 for LAN discovery).",
          "<strong>You:</strong> open <em>Messages</em> &rarr; Peers. Copy <em>Your node address</em> (for example <code>http://192.168.1.20:18430</code>, or your Tailscale <code>100.x</code> address) and send it to your friend.",
          "<strong>Friend:</strong> clicks <strong>+</strong> under Peers and pastes it. <strong>You</strong> do the same with theirs. On the same LAN you can instead click <strong>Approve</strong> on a <em>discovered</em> peer.",
          "Click <strong>Test</strong> on the peer: you should see a latency in ms. If it says <em>mesh secret mismatch</em>, the passphrases differ; <em>connection refused</em> or <em>timed out</em> means the address, port, VPN or firewall is wrong.",
          "Send a message. Under it you see <em>sent to 1/1 peer</em>. Use <strong>Push Fork</strong> to share the branch and commit you are running, or <strong>Share Peer</strong> on an agent to send a secret-free agent card.",
        ] },
        { p: "<strong>What it is and is not:</strong> messages go one hop, only to peers <em>you</em> added or approved. Your friend's replies reach you only after they add you too. Nobody relays for anyone else. This chat is for coordinating; in-game multiplayer itself is handled by the runtime and co-op mods (for example the <em>MiamiNet P2P Co-Op Bridge</em> warehouse config)." },
      ],
    },
    {
      id: "g-p2p", nav: "Messages & P2P reference", title: "4. MESSAGES & P2P REFERENCE",
      actions: [{ label: "Open Messages", act: "tab:messages" }],
      blocks: [
        { ul: [
          "<strong>Ports:</strong> the control panel listens on <code>127.0.0.1:18420</code> only. The P2P listener on <code>0.0.0.0:18430</code> (configurable) accepts exactly two things: <code>GET /api/chat/ping</code> and <code>POST /api/chat/p2p-receive</code>. Everything else returns 404.",
          "<strong>Discovery:</strong> a small UDP broadcast on port <code>18429</code> every 10 s announces your handle and P2P port. Discovered peers are display-only until you approve them. Turn it off in Settings &rarr; Multiplayer &amp; P2P.",
          "<strong>Limits:</strong> 64 KB per message, 20 messages per 10 s per sender IP, text up to 1200 characters, 150 messages kept per channel, 32 channels. A remote peer cannot create channels on your node: messages for an unknown channel land in <code>#general-lobby</code>.",
          "<strong>Signing:</strong> with a passphrase set, every ping and message carries <code>X-ViceDeck-Ts</code> + <code>X-ViceDeck-Sig</code> (HMAC-SHA256 of timestamp and body). Signatures older than 5 minutes are rejected, so keep clocks roughly right. Without a passphrase, anyone who can reach your P2P port can post into your chat.",
          "<strong>Delivery status:</strong> each message you send shows <em>sending...</em>, <em>sent to N/M peers</em>, or which peer failed and why.",
        ] },
      ],
    },
    {
      id: "g-repos", nav: "Mods & Warehouse", title: "5. MODS, WAREHOUSE & LIVING FOLDERS",
      actions: [{ id: "guideOpenModsBtn", label: "Open Mods", act: "noop" }],
      blocks: [
        { ul: [
          "<strong>Install Mod ZIP / File</strong> unpacks into <code>workspace/mods/overlay/&lt;pack&gt;/</code> and adds a toggle card. Load order is the list order (&uarr; / &darr;).",
          "<strong>Overlay staging:</strong> at launch, enabled mods are hardlinked (copied across drives) into the overlay folder and tracked in <code>.vicedeck_manifest.json</code>, so disabling a mod removes its files next launch. Overlapping files show in the conflict list.",
          "<strong>Warehouse packages are config templates:</strong> they write <code>.ini</code>/<code>.json</code> files and <code>VD_*</code> hints. They only do something if your runtime or mod reads them. ViceDeck does not patch the game and nothing bypasses online checks. Tool bridges can optionally clone their GitHub repo into <code>workspace/tools/&lt;id&gt;/</code>.",
          "<strong>Saves:</strong> <em>Snapshot</em> copies the live save folder into a named checkpoint. Saves are only replaced when you click <strong>Restore</strong>; before that ViceDeck backs up the current saves as <code>pre_restore_YYYYMMDD_HHMMSS</code> (last 10 kept; toggle in Settings &rarr; App).",
        ] },
      ],
    },
    {
      id: "g-megafork", nav: "Repos, families & MegaFork", title: "6. REPOSITORIES, CODE FAMILIES & MEGAFORK",
      actions: [{ id: "guideOpenReposBtn", label: "Open Repositories", act: "noop" }, { id: "guideOpenApprovalsBtn", label: "Approvals queue", act: "noop" }],
      blocks: [
        { ul: [
          "<strong>Families:</strong> every runtime has a <code>family</code> (<code>victory</code>, <code>leonida</code>, <code>independent</code>, <code>isolated</code>). Forks in the same family share git history and can be merged; different families cannot.",
          "<strong>MegaFork</strong> clones a base with full history and merges each donor fork with <code>git merge --no-ff</code>. Donors with no common history are skipped as <em>unrelated</em>, conflicting merges are aborted and reported, and the result is a new runtime entry you can build and select.",
          "<strong>License firewall:</strong> each donor's SPDX license is checked against the target. GPL-2.0-only / standalone runtimes (the <code>isolated</code> family, e.g. xcl) are never combined.",
          "<strong>Aggregator &amp; approvals:</strong> queue commits from several forks for review, or merge them onto an <code>aggregated-stack</code> branch.",
          "<strong>Watchlist &amp; discovery:</strong> drop GitHub links or <code>.txt</code>/<code>.json</code> lists to track forks; PortWatch and GitHub search rank candidates.",
        ] },
      ],
    },
    {
      id: "g-updates", nav: "Updates & rollback", title: "7. UPDATES & ROLLBACK",
      actions: [{ label: "Settings: App & Updates", act: "settings:app" }],
      blocks: [
        { ul: [
          "<strong>The topbar update button shows the state:</strong> <em>Up to date ✓</em>, <em>Restart to Update vX</em> when a new version is ready (the top bar is the one place to restart), or <em>Rolled back ⚠</em> if the last update failed. Click it to review.",
          "<strong>Restart to Update</strong> opens a confirm dialog listing what changes and what is kept (your <code>config.json</code>, <code>workspace/</code>, <code>.vicedeck.local.json</code>, chat, approvals). If a game is running it offers <em>Stop &amp; Restart to Update</em>.",
          "A progress window then walks through <strong>Download → Verify → Backup → Apply → Restart → Health check</strong>. If the new version fails its startup health check, the previous version is restored automatically.",
          "<strong>Roll back:</strong> for 10 minutes after an update a Roll back button restores the backed-up files and restarts. One-Click Rollback stays in Settings.",
          "<strong>Git installs</strong> update with a fast-forward-only pull and refuse to merge a diverged checkout. <strong>ZIP / release installs</strong> stage, compile-check and back up files in <code>.update_backup/</code> first.",
          "<strong>No GitHub?</strong> Set a <em>Local / LAN update feed</em> (a folder or share containing <code>ViceDeck-&lt;version&gt;.zip</code> release files) to update from there.",
        ] },
      ],
    },
    {
      id: "g-ai", nav: "Agents & tooling", title: "8. AGENTS, DEV DASHBOARD & TOOLING",
      actions: [{ id: "guideCopyPromptBtn", label: "Copy prompt bundle", act: "noop" }, { id: "guideOpenAiBtn", label: "Open AI Workbench", act: "noop" }],
      blocks: [
        { ul: [
          "<strong>AI Workbench</strong> (Developer Dashboard): describe a goal, review the generated tool plan, and run it only after <em>Approve &amp; Execute</em>. Works offline with the built-in heuristic agent or with a local OpenAI-compatible endpoint (Ollama, LM Studio).",
          "<strong>Agent cards:</strong> <em>Share Peer</em> sends a secret-free card (name, role, transport, endpoint, model, prompt, allowed tools) to the current channel. API keys stay in <code>.vicedeck.local.json</code>.",
          "<strong>Local repo vault:</strong> clone, branch, commit and push from <em>Dev &rarr; Git, Fork &amp; Push</em>. A PAT is sent as a one-off header, never written to <code>.git/config</code>.",
        ] },
      ],
    },
    {
      id: "g-security", nav: "Security model", title: "9. SECURITY MODEL",
      blocks: [
        { ul: [
          "The control API is loopback-only and every <code>/api</code> call needs the per-session token. The launcher sets it as an HttpOnly cookie when it opens the UI; local scripts can read it from <code>.vicedeck.session</code> and send <code>X-ViceDeck-Token</code>. Foreign Host/Origin headers and non-JSON POSTs are refused, so other websites cannot drive ViceDeck.",
          "The P2P port can only receive chat. It cannot change settings, launch anything or install updates.",
          "Secrets (GitHub token, agent keys, mesh passphrase) live in gitignored <code>.vicedeck.local.json</code> and are never put in release ZIPs, bundles or diagnostic ZIPs.",
        ] },
      ],
    },
    {
      id: "g-trouble", nav: "Troubleshooting", title: "10. TROUBLESHOOTING",
      actions: [{ label: "Run preflight", act: "settings:workspace" }],
      blocks: [
        { dl: [
          ["ViceDeck can't find my game's .exe", "Pick the <strong>folder</strong> you extracted the game into (Setup Wizard &rarr; <em>Pick the folder instead...</em>, or <em>+ Add game files...</em>). ViceDeck searches it, subfolders too. Still <strong>zipped</strong>? Right-click the .zip &rarr; <em>Extract All...</em> first. Game files there but the .exe <strong>missing</strong> or 0 bytes? Windows Security probably removed it: Windows Security &rarr; Virus &amp; threat protection &rarr; Protection history &rarr; <em>Restore</em> (only if you trust the source). Keep the .exe with the rest of the game files. No .exe at the end of names? Windows hides extensions: look for Type <em>Application</em>."],
          ["Python 3.10 or newer was not found", "Install Python from python.org and tick <em>Add python.exe to PATH</em> (the <code>py</code> launcher also works). Close the window and run <code>Launch-ViceDeck.bat</code> again."],
          ["Windows protected your PC / SmartScreen / Defender", "Downloaded <code>.bat</code> files get flagged. Click <em>More info &rarr; Run anyway</em>, or before extracting: right-click the ZIP &rarr; Properties &rarr; <em>Unblock</em>. ViceDeck ships no .exe/.dll/.ps1; the .bat only starts Python."],
          ["Firewall prompt for Python", "That is the P2P listener (TCP 18430) and LAN discovery (UDP 18429). Allow <em>Private</em> networks to chat with friends; deny if you do not use P2P. The control panel stays on 127.0.0.1 either way."],
          ["Port already in use", "<em>A ViceDeck server is already running on port 18420</em> means ViceDeck is already open: use that window or <code>http://127.0.0.1:18420/</code>. To run a second copy: <code>Launch-ViceDeck.bat --port 18421</code>. If the log says <em>failed to bind P2P listener</em>, change the P2P port in Settings &rarr; Multiplayer &amp; P2P and restart."],
          ["Runtime ... is not built or downloaded yet", "PLAY needs a runtime binary. Open the setup wizard step 3 (or Repositories &rarr; Runtimes) and use <em>Download release</em>, or <em>Clone &amp; build</em> (needs Git; VIctory-family builds need Rust from rustup.rs). Download needs the runtime to publish GitHub Releases."],
          ["Crash 0x887A0005 / 0x887A0006", "GPU removed / hung (driver reset). Use a lighter preset, set TdrDelay to 8 s (preflight shows the copyable fix), purge the shader cache after driver updates, undo overclocks."],
          ["Crash 0xC0000005", "Access violation, often a conflicting ASI/overlay mod. Launch Safe Mode (mods off), then re-enable mods one by one."],
          ["Crash 0xC0000135", "A DLL is missing, usually the Visual C++ 2015-2022 x64 redistributable."],
          ["Crash 0xC00000FD / crash within 10 s", "Stack overflow or immediate exit: try Safe Mode, reset custom launch args, rebuild/re-download the runtime."],
          ["P2P message shows failed", "Read the reason under the message or click <em>Test</em>: <em>secret mismatch</em> = different passphrases; <em>refused</em> = ViceDeck not running there or wrong port (use 18430, not 18420); <em>timed out</em> = VPN/firewall/address."],
          ["Session expired (401)", "After a restart the page reloads itself to pick up the new token. If it does not, reload the page."],
          ["Update refused, failed, or Rolled back ⚠", "Click the update button for details. Git: the checkout diverged; run <code>git status</code> and resolve. ZIP: a failed health check rolls back automatically; you can also Roll back within 10 minutes or use One-Click Rollback. No GitHub access: set a Local / LAN update feed."],
          ["GitHub rate limit", "Add a GitHub token in Settings &rarr; App (stored in <code>.vicedeck.local.json</code>)."],
        ] },
      ],
    },
    {
      id: "g-faq", nav: "FAQ", title: "11. FAQ",
      blocks: [
        { dl: [
          ["Does ViceDeck include the game or a runtime?", "No. You bring your own game files; runtimes are community projects ViceDeck downloads or builds for you."],
          ["Does it change my game files?", "Mods are staged into an overlay folder and tracked by a manifest; disabling a mod removes its files at the next launch. Saves are only replaced on an explicit Restore, after a backup."],
          ["Is the chat on the internet?", "Only between peers you add. There is no central server; use a LAN or a VPN like Tailscale/ZeroTier."],
          ["Release ZIP or repo ZIP?", "Release ZIP is smaller and carries a SHA-256 manifest. Repo ZIP has the full source (tools, tests, desktop). Both update in place; a git clone updates with fast-forward pulls."],
          ["Where are my settings?", "<code>config.json</code> (settings), <code>.vicedeck.local.json</code> (secrets), <code>chat_store.json</code> (chat), <code>workspace/</code> (runtimes, mods, saves, caches). Export an <em>Edition Bundle</em> in Settings to move them."],
          ["Can I fork ViceDeck?", "Yes, it is GPL-3.0-or-later. Use <strong>⑂ Fork</strong> (Easy Fork) to name, branch and push your own edition."],
          ["Does the Pages preview do anything real?", "No. It runs entirely in your browser with simulated data so you can look around. Download the ZIP to use it for real."],
        ] },
      ],
    },
    {
      id: "g-glossary", nav: "Glossary", title: "12. GLOSSARY",
      blocks: [
        { dl: [
          ["Runtime", "The program that runs the game on PC (e.g. VIctory, Project Mandy, Xbox2Windows). ViceDeck launches it with your game exe."],
          ["Family", "A group of runtimes that share git history (victory, leonida, independent, isolated). Only same-family forks can be merged."],
          ["MegaFork", "A runtime built by merging several same-family forks onto one base, with license checks and a report of what was merged, skipped or conflicted."],
          ["Overlay", "The folder where enabled mods are staged for the game at launch, tracked by a manifest so it can be cleaned up."],
          ["Preset", "A named bundle of graphics settings (internal resolution, upscaler, texture pool, FPS cap) tuned for a GPU class."],
          ["Peer (trusted / discovered)", "Another ViceDeck node. Trusted peers (added or approved by you) receive your messages; discovered peers were only seen on the LAN."],
          ["Mesh Passphrase", "Shared secret used to sign P2P messages. Same passphrase on both sides or messages are rejected."],
          ["Warehouse", "Built-in catalog of config templates and tool bridges you can stage as mods."],
          ["Checkpoint", "A named copy of your save folder. Restore replaces live saves after backing them up."],
          ["Session token", "Random per-boot token that every control API call must carry (cookie or X-ViceDeck-Token)."],
        ] },
      ],
    },
  ];

  function renderBlock(b) {
    if (b.p) return `<p>${b.p}</p>`;
    if (b.ul) return `<ul class="guide-list">${b.ul.map((x) => `<li>${x}</li>`).join("")}</ul>`;
    if (b.ol) return `<ol class="guide-list gd-ol">${b.ol.map((x) => `<li>${x}</li>`).join("")}</ol>`;
    if (b.dl) return `<dl class="gd-dl">${b.dl.map(([t, d]) => `<div class="gd-dl-row"><dt>${t}</dt><dd>${d}</dd></div>`).join("")}</dl>`;
    return "";
  }

  function renderGuideTab() {
    const layout = byId("guideLayout");
    if (!layout || layout.dataset.rendered === "1") return;
    layout.dataset.rendered = "1";
    const nav = GUIDE_SECTIONS.map((s, i) => `<button type="button" class="guide-link-btn${i === 0 ? " active" : ""}" data-guide-target="${s.id}">${h(s.nav)}</button>`).join("");
    const body = GUIDE_SECTIONS.map((s) => {
      const acts = (s.actions || []).map((a) => `<button type="button" class="raised-btn raised-xs${a.primary ? " raised-play-sm" : ""}"${a.id ? ` id="${a.id}"` : ""} data-gd-act="${h(a.act)}">${h(a.label)}</button>`).join("");
      return `<div class="grey-card guide-card" id="${s.id}" data-gd-text="${h((s.title + " " + s.blocks.map((b) => JSON.stringify(b)).join(" ")).toLowerCase().replace(/<[^>]+>/g, ""))}">
        <div class="card-head"><span>${h(s.title)}</span>${acts ? `<div class="pane-actions">${acts}</div>` : ""}</div>
        <div class="guide-content">${s.blocks.map(renderBlock).join("")}</div></div>`;
    }).join("");
    layout.innerHTML = `
      <aside class="grey-card guide-nav">
        <div class="card-head"><span>SECTIONS</span></div>
        <div class="gd-search-wrap"><input type="search" id="guideSearchInput" class="grey-input rect-sm" placeholder="Search the guide..." aria-label="Search the guide" /></div>
        <div class="guide-links" role="navigation" aria-label="Guide sections">${nav}</div>
        <div class="gd-nav-foot muted">Long version: <code>GUIDE.md</code> in your ViceDeck folder or on <a href="https://github.com/KenJoto2/ViceDeck/blob/main/GUIDE.md" target="_blank" rel="noopener">GitHub</a>.</div>
      </aside>
      <div class="guide-body" id="guideScrollBody">${body}<div class="grey-card guide-card hidden" id="guideNoHits"><div class="guide-content">No section matches that search.</div></div></div>`;
    byId("guideSearchInput")?.addEventListener("input", (e) => {
      const q = String(e.target.value || "").trim().toLowerCase();
      let hits = 0;
      layout.querySelectorAll(".guide-card[data-gd-text]").forEach((card) => {
        const show = !q || card.dataset.gdText.includes(q);
        card.classList.toggle("hidden", !show);
        if (show) hits++;
      });
      byId("guideNoHits")?.classList.toggle("hidden", hits > 0);
    });
  }

  function runAction(act) {
    if (!act || act === "noop") return;
    if (act === "wizard") return openWizard();
    if (act === "wizard3") return openWizard(2);
    if (act === "tour") return startTour();
    if (act.startsWith("tab:")) return gotoTab(act.slice(4));
    if (act.startsWith("settings:")) {
      gotoTab("settings");
      if (typeof switchSettingsSubTab === "function") switchSettingsSubTab(act.slice(9));
    }
  }

  document.addEventListener("click", (e) => {
    const btn = e.target.closest?.("[data-gd-act]");
    if (btn) runAction(btn.dataset.gdAct);
  });

  // ===========================================================================
  // 2. SETUP WIZARD
  // ===========================================================================
  const WZ = { step: 1, guide: null, exeTimer: null, exeOk: null, job: null, untrap: null, selectedRuntime: "", lastFocus: null };

  async function loadSetupGuide() {
    const r = await api("/api/setup/guide");
    if (r && r.ok) WZ.guide = r;
    return WZ.guide;
  }

  async function sendGpuHint(vendor) {
    const vram = Number(byId("gwGpuVram")?.value || 0);
    const r = await api("/api/setup/gpu-hint", "POST", { vendor, vram_gb: vram });
    if (r && r.ok) { WZ.guide = r; fillPresetStep(); renderRuntimeStep(); }
  }
  document.addEventListener("click", (e) => {
    const b = e.target?.closest?.("[data-gw-gpu]");
    if (b) sendGpuHint(b.dataset.gwGpu);
  });
  document.addEventListener("change", (e) => {
    if (e.target?.id === "gwGpuVram") sendGpuHint(WZ.guide?.gpu?.hint?.vendor || "");
  });

  // Steps: 1 = your game, 2 = game engine (+ graphics), 3 = ready check. Older callers pass 3 for the engine and 4 for preflight.
  const LEGACY_STEP = { 1: 1, 2: 2, 3: 2, 4: 3 };
  const PANE_OF = { 1: 1, 2: 3, 3: 4 };
  async function openWizard(startStep = 1, legacy = true) {
    if (legacy) startStep = LEGACY_STEP[Number(startStep)] || 1;
    const modal = byId("setupWizardModal");
    if (!modal || !byId("gwPane1")) return;
    if (!STATE?.config && typeof refreshState === "function") await refreshState();
    const cfg = STATE?.config || {};
    // The shipped placeholder path is not a real choice: show an empty field instead of a red "not found".
    const exeCfg = String(cfg.game?.exe || "");
    byId("gwGameExe").value = exeCfg;
    if (/^\.?[\\/]?workspace[\\/]miami-simulator[\\/]MiamiSimulator\.exe$/i.test(exeCfg)) {
      const chk = await api("/api/setup/check-exe", "POST", { path: exeCfg });
      if (!chk?.ok) byId("gwGameExe").value = "";
    }
    byId("gwWorkspaceDir").value = cfg.workspace_dir || "./workspace";
    byId("gwWindowModeSel").value = cfg.app_prefs?.window_mode || "auto";
    byId("gwDisplayModeSel").value = ["windowed", "borderless", "fullscreen"].includes(cfg.display_mode) ? cfg.display_mode : "windowed";
    WZ.selectedRuntime = cfg.active_runtime || "";
    WZ.lastFocus = document.activeElement;
    modal.classList.remove("hidden");
    WZ.untrap?.();
    WZ.untrap = trapFocus(modal, closeWizard);
    await loadSetupGuide();
    fillPresetStep();
    checkExeNow();
    goStep(startStep);
  }

  function closeWizard() {
    byId("setupWizardModal")?.classList.add("hidden");
    WZ.untrap?.(); WZ.untrap = null;
    try { WZ.lastFocus?.focus?.(); } catch (_) {}
  }

  function goStep(n) {
    const prev = WZ.step;
    WZ.step = Math.max(1, Math.min(3, n));
    if (prev !== WZ.step) { byId("toastBox")?.classList.add("hidden"); wizardError(""); }
    [1, 3, 4].forEach((pane) => byId(`gwPane${pane}`)?.classList.toggle("hidden", pane !== PANE_OF[WZ.step]));
    [1, 2, 3].forEach((i) => {
      const pill = document.querySelector(`#gwSteps [data-gwstep="${i}"]`);
      if (pill) {
        pill.classList.toggle("active", i === WZ.step);
        pill.classList.toggle("done", i < WZ.step);
        pill.setAttribute("aria-current", i === WZ.step ? "step" : "false");
      }
    });
    const fill = byId("gwProgressFill"); if (fill) fill.style.width = `${(WZ.step - 1) * 50}%`;
    byId("gwBackBtn")?.classList.toggle("hidden", WZ.step === 1);
    byId("gwNextBtn")?.classList.toggle("hidden", WZ.step === 3);
    byId("gwFinishBtn")?.classList.toggle("hidden", WZ.step !== 3);
    if (WZ.step === 2) renderRuntimeStep();
    updateNextLabel();
    if (WZ.step === 3) renderPreflightStep();
    const pane = byId(`gwPane${PANE_OF[WZ.step]}`);
    const first = pane?.querySelector(".raised-play-sm, input, select, button");
    setTimeout(() => (first || byId("gwNextBtn"))?.focus?.(), 30);
  }

  function selectedRt() {
    return (WZ.guide?.runtimes?.families || []).flatMap((f) => f.runtimes).find((r) => r.id === WZ.selectedRuntime) || null;
  }
  function updateNextLabel() {
    const next = byId("gwNextBtn"); if (!next || next.disabled) return;
    const rt = selectedRt();
    next.textContent = WZ.step === 2 && rt && !rt.exe_exists && rt.downloadable ? "Download and continue →" : "Next →";
  }

  // ----- Step 1: live exe validation --------------------------------------
  function scheduleExeCheck() { clearTimeout(WZ.exeTimer); WZ.exeTimer = setTimeout(checkExeNow, 350); }

  async function checkExeNow() {
    const input = byId("gwGameExe"); const box = byId("gwExeStatus"); const sug = byId("gwExeSuggest");
    if (!input || !box) return;
    if (!input.value.trim()) {
      WZ.exeOk = false;
      box.className = "gw-status";
      box.innerHTML = `<span class="gw-ico" aria-hidden="true">•</span><span>Not set yet. Press <strong>Find it for me</strong>, <strong>Choose the file myself...</strong> for the .exe, or <strong>Pick the folder instead...</strong>. You can also skip this and set it later.</span>`;
      sug?.classList.add("hidden");
      return;
    }
    const r = await api("/api/setup/check-exe", "POST", { path: input.value });
    WZ.exeOk = !!r?.ok;
    // A picked folder resolves to the game .exe found inside it (subfolders too): show and save that file.
    if (r?.ok && r.picked_from_folder && r.resolved) input.value = r.resolved;
    const level = r?.level || (r?.ok ? "ok" : "error");
    box.className = `gw-status gw-${level}`;
    box.innerHTML = `<span class="gw-ico" aria-hidden="true">${level === "ok" ? "✓" : level === "warn" ? "!" : "✕"}</span><span>${h(r?.message || r?.error || "Could not check this path.")}</span>`;
    if (sug) {
      const list = Array.isArray(r?.suggestions) ? r.suggestions : [];
      sug.innerHTML = list.map((p) => `<button type="button" class="raised-btn raised-xs gw-sug" data-gw-sug="${h(p)}" title="${h(p)}">${h(p.split(/[\\/]/).pop())}</button>`).join("");
      sug.classList.toggle("hidden", !list.length);
    }
  }

  // ----- Step 2: GPU + preset ---------------------------------------------
  function fillPresetStep() {
    const cfg = STATE?.config || {};
    const g = WZ.guide;
    const sel = byId("gwPresetSel"); if (!sel) return;
    sel.innerHTML = "";
    const rec = g?.preset?.preset || "";
    Object.entries(cfg.presets || {}).forEach(([pid, p]) => {
      const o = document.createElement("option"); o.value = pid; o.textContent = `${p.label || pid}${pid === rec ? "  (recommended)" : ""}`; sel.appendChild(o);
    });
    sel.value = rec && cfg.presets?.[rec] ? rec : (cfg.active_preset || sel.value);
    const gpu = g?.gpu || {};
    const vram = Number(gpu.vram_total_mb || 0);
    if (gpu.detected === false) {
      // Detection failed: ask instead of pretending to know. The answer drives the preset and runtime picks.
      const hv = gpu.hint?.vendor || "";
      const hg = gpu.hint?.vram_mb ? Math.round(gpu.hint.vram_mb / 1024) : 0;
      byId("gwGpuBox").innerHTML = `<div class="gw-gpu-name">ViceDeck couldn't detect your graphics card. Which one do you have?</div>
        <div class="gw-gpu-ask">${["nvidia", "amd", "intel"].map((v) => `<button type="button" class="raised-btn raised-xs${hv === v ? " active" : ""}" data-gw-gpu="${v}">${{ nvidia: "NVIDIA", amd: "AMD", intel: "Intel" }[v]}</button>`).join("")}
        <label class="muted">Video memory <select id="gwGpuVram" class="grey-input">${[0, 4, 6, 8, 10, 12, 16, 24].map((g) => `<option value="${g}" ${g === hg ? "selected" : ""}>${g ? `${g} GB` : "not sure"}</option>`).join("")}</select></label></div>`;
    } else {
      byId("gwGpuBox").innerHTML = `<div class="gw-gpu-name">${h(gpu.name || "GPU not detected")}</div><div class="muted">${vram ? `${(vram / 1024).toFixed(0)} GB video memory` : "video memory unknown"} · vendor: ${h(gpu.vendor || "unknown")}</div>`;
    }
    byId("gwPresetWhy").innerHTML = g?.preset ? `<strong>Recommended: ${h(g.preset.label)}.</strong> ${h(g.preset.reason)}` : "Pick the preset that matches your graphics card.";
  }

  // ----- Step 3: get a runtime --------------------------------------------
  const VENDOR_LABEL = { amd: "AMD", nvidia: "NVIDIA", cross: "any GPU" };
  function renderRuntimeStep() {
    const g = WZ.guide; const list = byId("gwRuntimeList"); if (!list) return;
    const tools = g?.tools || {};
    byId("gwToolsLine").innerHTML = `For building from source only: Git <strong class="${tools.git ? "gw-okc" : "gw-badc"}">${tools.git ? "found" : "missing"}</strong> · Rust <strong class="${tools.cargo ? "gw-okc" : "gw-warnc"}">${tools.cargo ? "found" : "not found"}</strong>`
      + (g?.controllers?.hint ? `<div class="gw-warnc">${h(g.controllers.hint)}</div>` : "");
    if (!g?.runtimes?.families?.length) { list.innerHTML = `<div class="muted">No runtimes in your config.</div>`; return; }
    const rec = g.runtimes.recommended || {};
    const forYou = g.runtimes.for_you;
    const all = g.runtimes.families.flatMap((f) => f.runtimes);
    const cur = all.find((r) => r.id === WZ.selectedRuntime);
    // First run: if the configured runtime is not installed, preselect the best match for this GPU.
    const forYouRt = all.find((r) => r.id === forYou);
    if (!WZ.job && !WZ.userPicked && (!cur || (!cur.exe_exists && (forYouRt?.exe_exists || forYouRt?.downloadable)))) WZ.selectedRuntime = forYou || WZ.selectedRuntime || "";
    renderPickCard(g);
    const recFor = (id) => Object.entries(rec).filter(([, rid]) => rid === id).map(([v]) => VENDOR_LABEL[v] || v);
    list.innerHTML = g.runtimes.families.map((fam) => `
      <fieldset class="gw-family"><legend>${h(fam.family)} engines${fam.family === "isolated" ? " (separate code family)" : ""}</legend>
      ${fam.runtimes.map((rt) => {
        const recs = recFor(rt.id);
        const status = rt.exe_exists ? `<span class="gw-chip gw-chip-ok">installed</span>` : rt.repo_exists ? `<span class="gw-chip">source only, not built</span>` : rt.downloadable ? `<span class="gw-chip gw-chip-dim">download</span>` : `<span class="gw-chip gw-chip-dim">build from source</span>`;
        return `<div class="gw-rt${rt.id === WZ.selectedRuntime ? " selected" : ""}${rt.id === forYou ? " for-you" : ""}">
          <label class="gw-rt-main"><input type="radio" name="gwRuntime" value="${h(rt.id)}" ${rt.id === WZ.selectedRuntime ? "checked" : ""} />
            <span><strong>${h(rt.name)}</strong> ${recs.length ? `<span class="gw-chip gw-chip-rec">recommended for ${h(recs.join(" / "))}</span>` : ""} ${rt.own_launcher ? `<span class="gw-chip" title="This engine refuses other launchers: PLAY opens ${h(rt.own_launcher)}, and you set graphics there. ViceDeck's graphics options and mods don't reach it.">opens its own launcher</span>` : ""} ${rt.id === forYou ? `<span class="gw-chip gw-chip-you">${g.gpu?.detected === false && !g.gpu?.hint?.vendor ? "safe start (GPU not detected)" : "best match for your GPU"}</span>` : ""} ${status}
            <span class="muted gw-rt-meta">${h(rt.upstream)} · ${h(rt.license || "license ?")}${rt.notes ? ` · ${h(rt.notes)}` : ""}</span></span></label>
          <div class="gw-rt-actions">
            <button type="button" class="raised-btn raised-xs" data-gw-dl="${h(rt.id)}" ${rt.downloadable ? "" : "disabled title=\"No ready-made download\""}>⬇ Download</button>
            <button type="button" class="raised-btn raised-xs" data-gw-build="${h(rt.id)}" ${tools.git ? "" : "disabled title=\"Install Git first\""}>${rt.has_build ? "Clone &amp; build" : "Clone source"}</button>
          </div></div>`;
      }).join("")}</fieldset>`).join("") + `
      <div class="gw-local-line">Already have an engine folder or .zip on this PC?
        <button type="button" class="raised-btn raised-xs" data-gw-local="1">📁 Use a folder I already have</button>
        <button type="button" class="raised-btn raised-xs" data-gw-local="find">🔎 Find them for me</button></div>`;
  }

  function renderPickCard(g) {
    const box = byId("gwPickCard"); if (!box) return;
    const rt = selectedRt();
    const gpu = g?.gpu?.name ? h(g.gpu.name) : "your computer";
    if (!rt) { box.innerHTML = `<div class="gw-status gw-warn"><span class="gw-ico">!</span><span>No game engine is listed. Open "Pick a different engine" below.</span></div>`; return; }
    const name = h(String(rt.name).replace(/\s*\(.*\)\s*$/, "")) || h(rt.id);
    const state = rt.exe_exists
      ? `<div class="gw-pick-state ok">✓ Installed and ready</div>`
      : rt.downloadable
        ? `<button type="button" class="raised-btn raised-play-sm gw-pick-btn" data-gw-dl="${h(rt.id)}">⬇ Download and set up</button><div class="muted gw-pick-note">Free download from the project's GitHub page. Takes a minute or two.</div>`
        : `<div class="gw-pick-state warn">This one has no ready-made download. Pick one marked "download" below, or build it from source.</div>`;
    box.innerHTML = `<div class="gw-pick-card${rt.exe_exists ? " ready" : ""}">
      <div class="gw-pick-kicker">${rt.id === g?.runtimes?.for_you ? `Best match for ${gpu}` : "Your choice"}</div>
      <div class="gw-pick-name">${name}</div>
      <div class="muted gw-pick-meta">by ${h(rt.upstream || "the community")}${rt.license ? ` · ${h(rt.license)}` : ""}</div>
      ${rt.own_launcher ? `<div class="muted gw-pick-note">Starts only from its own launcher: PLAY opens ${h(rt.own_launcher)}, where you pick the game folder and graphics. ViceDeck's graphics options and mods don't reach it.</div>` : ""}
      ${state}</div>`;
  }

  function jobUI(show) {
    byId("gwJobPanel")?.classList.toggle("hidden", !show);
  }
  function jobLog(line) {
    const pre = byId("gwJobLog"); if (!pre) return;
    pre.textContent = (pre.textContent + line + "\n").split("\n").slice(-160).join("\n");
    pre.scrollTop = pre.scrollHeight;
    const m = /(\d{1,3})%/.exec(line);
    if (m && WZ.job) setJobProgress(Math.min(100, Number(m[1])));
  }
  function setJobProgress(pct) {
    const bar = byId("gwJobBar"); if (!bar) return;
    bar.classList.toggle("indeterminate", pct == null);
    bar.style.width = pct == null ? "" : `${pct}%`;
  }
  function setJobTitle(text, state) {
    const t = byId("gwJobTitle"); if (!t) return;
    t.textContent = text; t.dataset.state = state || "";
  }

  async function startDownload(rid) {
    if (WZ.downloading) return false;
    WZ.downloading = true;
    document.querySelectorAll("[data-gw-dl], #gwNextBtn").forEach((b) => { b.disabled = true; });
    try { return await doDownload(rid); } finally {
      WZ.downloading = false;
      document.querySelectorAll("[data-gw-dl], #gwNextBtn").forEach((b) => { b.disabled = false; });
      updateNextLabel();
    }
  }
  async function doDownload(rid) {
    const rtName = String(selectedRt()?.name || rid).replace(/\s*\(.*\)\s*$/, "");
    jobUI(true); byId("gwJobLog").textContent = ""; byId("gwJobCancelBtn").classList.add("hidden");
    setJobTitle(`Downloading ${rtName}... this can take a minute or two.`, "running"); setJobProgress(null);
    const r = await api("/api/runtime/download-release", "POST", { runtime_id: rid });
    setJobProgress(100);
    if (r.ok) {
      setJobTitle(`✓ ${rtName} is installed (${r.tag || r.release_tag || "latest"}).`, "ok");
      (r.notes || []).forEach((n) => jobLog(n));
      jobLog(r.message || `Saved to ${r.path || "workspace/runtimes/" + rid + "/release-bin/"}`);
      WZ.selectedRuntime = rid;
      await api("/api/settings", "POST", { active_runtime: rid });
      await loadSetupGuide(); renderRuntimeStep();
      return true;
    } else {
      setJobTitle(`Couldn't download ${rtName}`, "error");
      jobLog(r.error || "Unknown error");
      if (window.vdOfferDownloadAlternative && ["no_release", "no_windows_asset", "no_exe", "no_repo"].includes(r.kind)) {
        jobLog("Checking the other runtimes for one with a ready-made download...");
        if (await window.vdOfferDownloadAlternative(rid, r)) {
          setJobTitle("Switched to an engine that has a download.", "ok");
          await loadSetupGuide(); renderRuntimeStep();
          return false;
        }
      }
      jobLog(r.hint ? `Next step: ${r.hint}` : "Try another engine under \"Pick a different engine\", or skip for now.");
      return false;
    }
  }

  async function startCloneBuild(rid) {
    const rt = (WZ.guide?.runtimes?.families || []).flatMap((f) => f.runtimes).find((x) => x.id === rid);
    WZ.job = { rid, phase: "clone", build: !!rt?.has_build };
    jobUI(true); byId("gwJobLog").textContent = ""; byId("gwJobCancelBtn").classList.remove("hidden");
    setJobTitle(`Cloning ${rt?.upstream || rid}...`, "running"); setJobProgress(null);
    WZ.selectedRuntime = rid;
    renderRuntimeStep();
    await api("/api/settings", "POST", { active_runtime: rid });
    const r = await api("/api/runtime/install", "POST", { runtime_id: rid });
    if (!r.ok) { setJobTitle("Could not start the clone", "error"); jobLog(r.error || "Unknown error"); WZ.job = null; byId("gwJobCancelBtn").classList.add("hidden"); return; }
    if (PAGES_MODE) { await simulatePagesJob(rid); return; }
    jobLog(`$ ${r.kind || "clone"} started`);
  }

  async function onJobDone(d) {
    const job = WZ.job; if (!job) return;
    const kind = String(d?.kind || "");
    if (!kind.endsWith(`:${job.rid}`)) return;
    const okExit = Number(d?.exit_code) === 0;
    if (!okExit) {
      setJobTitle(`${job.phase === "build" ? "Build" : "Clone"} failed (exit ${d?.exit_code})`, "error"); setJobProgress(100);
      byId("gwJobCancelBtn").classList.add("hidden"); WZ.job = null; await loadSetupGuide(); renderRuntimeStep(); return;
    }
    if (job.phase === "clone" && job.build) {
      job.phase = "build"; setJobTitle(`Building ${job.rid} (cargo build, this can take a while)...`, "running"); setJobProgress(null);
      const r = await api("/api/runtime/build", "POST", { runtime_id: job.rid });
      if (!r.ok) { setJobTitle("Could not start the build", "error"); jobLog(r.error || ""); WZ.job = null; byId("gwJobCancelBtn").classList.add("hidden"); }
      return;
    }
    setJobTitle(job.phase === "build" ? `Built ${job.rid}.` : `Cloned ${job.rid}.`, "ok"); setJobProgress(100);
    byId("gwJobCancelBtn").classList.add("hidden"); WZ.job = null;
    await loadSetupGuide(); renderRuntimeStep();
  }

  async function simulatePagesJob(rid) {
    for (const [i, line] of ["Cloning into 'workspace/runtimes/" + rid + "'...", "Receiving objects:  40% (preview)", "Receiving objects: 100% (preview)", "Compiling runtime (preview)...", "Finished release build (preview)"].entries()) {
      if (!WZ.job) return;
      await new Promise((res) => setTimeout(res, 350));
      jobLog(line); if (i === 3) setJobTitle(`Building ${rid} (preview)...`, "running");
    }
    await api("/api/runtime/build", "POST", { runtime_id: rid });
    setJobTitle(`Built ${rid} (Pages preview simulation).`, "ok"); setJobProgress(100);
    byId("gwJobCancelBtn").classList.add("hidden"); WZ.job = null;
    await loadSetupGuide(); renderRuntimeStep();
  }

  async function cancelJob() {
    const r = await api("/api/jobs/cancel", "POST", {});
    setJobTitle(r.ok ? `Cancelled ${r.cancelled || "job"}.` : (r.error || "Nothing to cancel."), r.ok ? "error" : "");
    setJobProgress(100);
    WZ.job = null; byId("gwJobCancelBtn")?.classList.add("hidden");
  }

  // ----- Step 4: preflight with fix-it links ------------------------------
  const FIX = {
    game_exe: { label: "Find the game", run: () => goStep(1) },
    workspace: { label: "Create folders", run: async () => { await api("/api/workspace/init", "POST", {}); renderPreflightStep(); } },
    runtime_bin: { label: "Get the game engine", run: () => goStep(2) },
    git: { label: "Get Git", href: "https://git-scm.com/download/win" },
    cargo: { label: "Get Rust (optional)", href: "https://rustup.rs/" },
    python: { label: "Get Python", href: "https://www.python.org/downloads/" },
    mods_overlay: { label: "Open Mods", run: () => { closeWizard(); gotoTab("mods"); } },
    vc_runtime: { label: "Get VC++ x64", href: "https://aka.ms/vs/17/release/vc_redist.x64.exe" },
  };

  async function renderPreflightStep() {
    const box = byId("gwPreflight"); if (!box) return;
    const mustBox = byId("gwPreflightMust");
    box.innerHTML = `<div class="muted">Checking...</div>`;
    if (mustBox) mustBox.innerHTML = `<div class="muted">Checking...</div>`;
    const pf = await api("/api/preflight");
    if (!pf?.ok) { box.innerHTML = `<div class="gw-status gw-error">${h(pf?.error || "Preflight failed")}</div>`; return; }
    const checks = pf.checks || [];
    const must = ["game_exe", "runtime_bin"];
    const blocking = checks.filter((c) => must.includes(c.id) && !c.ok);
    box.innerHTML = checks.map((c, idx) => {
      const fix = !c.ok ? FIX[c.id] || (c.fix_hint ? { label: "Copy fix", copy: c.fix_hint } : null) : null;
      const fixBtn = fix ? (fix.href ? `<a class="raised-btn raised-xs" href="${h(fix.href)}" target="_blank" rel="noopener">${h(fix.label)}</a>` : `<button type="button" class="raised-btn raised-xs" data-gw-fix="${idx}">${h(fix.label)}</button>`) : "";
      return `<div class="gw-pf-row ${c.ok ? "ok" : must.includes(c.id) ? "bad" : "warn"}"><span class="gw-pf-dot" aria-hidden="true"></span>
        <div class="gw-pf-text"><strong>${h(c.label)}</strong><span class="muted">${h(c.detail || "")}</span>${!c.ok && c.fix_hint ? `<code>${h(c.fix_hint)}</code>` : ""}</div>
        <span class="gw-pf-state">${c.ok ? "OK" : must.includes(c.id) ? "NEEDED" : "OPTIONAL"}</span>${fixBtn}</div>`;
    }).join("");
    if (mustBox) {
      mustBox.innerHTML = blocking.map((c) => `<div class="gw-pf-row bad"><span class="gw-pf-dot" aria-hidden="true"></span>
        <div class="gw-pf-text"><strong>${h(c.id === "runtime_bin" ? "The game engine isn't installed yet" : c.id === "game_exe" ? "ViceDeck doesn't know where the game is" : c.label)}</strong></div>
        <button type="button" class="raised-btn raised-sm" data-gw-fix="${checks.indexOf(c)}">${h(FIX[c.id]?.label || "Fix")}</button></div>`).join("");
    }
    [box, mustBox].filter(Boolean).forEach((el) => el.querySelectorAll("[data-gw-fix]").forEach((b) => b.addEventListener("click", async () => {
      const c = checks[Number(b.dataset.gwFix)]; const fix = FIX[c.id];
      if (fix?.run) return fix.run();
      try { await navigator.clipboard.writeText(c.fix_hint); toast("Fix command copied. Run it in an admin terminal."); } catch (_) { toast(c.fix_hint); }
    })));
    const ready = byId("gwReadyLine");
    if (ready) {
      ready.className = `gw-status ${blocking.length ? "gw-warn" : "gw-ok"}`;
      ready.innerHTML = blocking.length
        ? `<span class="gw-ico">!</span><span>Almost there. Fix ${blocking.length === 1 ? "this" : "these"} and PLAY will work:</span>`
        : `<span class="gw-ico">✓</span><span>All set. Press Play.</span>`;
    }
    byId("gwPlayBtn")?.toggleAttribute("disabled", blocking.length > 0 && !PAGES_MODE);
  }

  async function completeSetup() {
    const r = await api("/api/settings", "POST", { setup_completed: true });
    if (r?.ok && r.state) { STATE = r.state; if (typeof renderAll === "function") renderAll(); }
    closeWizard();
  }

  function bindWizard() {
    const modal = byId("setupWizardModal"); if (!modal || !byId("gwPane1")) return;
    byId("gwGameExe").addEventListener("input", scheduleExeCheck);
    byId("gwExeSuggest").addEventListener("click", (e) => {
      const b = e.target.closest("[data-gw-sug]"); if (!b) return;
      byId("gwGameExe").value = b.dataset.gwSug; checkExeNow();
    });
    byId("gwBrowseExeBtn").addEventListener("click", async () => {
      const r = await api("/api/dialog/pick-file", "POST", { title: "Select the game executable", filetypes: "exe" });
      if (r.ok && r.path) { byId("gwGameExe").value = r.path; checkExeNow(); } else if (r.error && !r.cancelled) toast(r.error);
    });
    byId("gwBrowseDirBtn")?.addEventListener("click", async () => {
      const r = await api("/api/dialog/pick-folder", "POST", { title: "Select the folder you extracted the game into" });
      if (r.ok && r.path) { byId("gwGameExe").value = r.path; checkExeNow(); } else if (r.error && !r.cancelled) toast(r.error);
    });
    byId("gwBrowseWsBtn").addEventListener("click", async () => {
      const r = await api("/api/dialog/pick-folder", "POST", { title: "Select the ViceDeck workspace folder" });
      if (r.ok && r.path) byId("gwWorkspaceDir").value = r.path; else if (r.error && !r.cancelled) toast(r.error);
    });
    byId("gwInitWsBtn").addEventListener("click", async () => {
      await api("/api/paths", "POST", { workspace_dir: byId("gwWorkspaceDir").value });
      const r = await api("/api/workspace/init", "POST", {});
      toast(r.ok ? "Workspace folders created." : (r.error || "Could not create folders."));
    });
    byId("gwCloseBtn").addEventListener("click", closeWizard);
    byId("gwSkipAllBtn").addEventListener("click", async () => { await completeSetup(); toast("Setup skipped. Re-run it any time from Settings or the Guide."); });
    byId("gwBackBtn").addEventListener("click", () => goStep(WZ.step - 1));
    byId("gwFindExeBtn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget; btn.disabled = true; btn.textContent = "Looking...";
      try {
        const r = await api("/api/setup/find-exe", "POST", {});
        const list = Array.isArray(r?.found) ? r.found : [];
        const sug = byId("gwExeSuggest");
        if (list.length === 1) { byId("gwGameExe").value = list[0]; checkExeNow(); }
        else if (sug && list.length) {
          sug.innerHTML = list.map((p) => `<button type="button" class="raised-btn raised-xs gw-sug" data-gw-sug="${h(p)}" title="${h(p)}">${h(p)}</button>`).join("");
          sug.classList.remove("hidden");
        }
        if (!list.length) {
          // Nothing to pick, but maybe a zipped download or a game folder whose .exe antivirus removed: point there.
          const near = (r?.missing_exe || [])[0] || ((r?.archives || [])[0] || "").replace(/[\\/][^\\/]*$/, "");
          if (near && !byId("gwGameExe").value.trim()) byId("gwGameExe").value = near;
          const box = byId("gwExeStatus");
          if (box) { box.className = "gw-status gw-warn"; box.innerHTML = `<span class="gw-ico" aria-hidden="true">!</span><span>${h(r?.message || "Not found.")}</span>`; }
        }
        toast(list.length > 1 ? `Found ${list.length} copies. Pick one below.` : (r?.message || r?.error || "Search finished."));
      } finally { btn.disabled = false; btn.textContent = "Find it for me"; }
    });
    byId("gwSteps").addEventListener("click", (e) => {
      const p = e.target.closest("[data-gwstep]"); if (!p) return;
      const n = Number(p.dataset.gwstep); if (n < WZ.step) goStep(n);
    });
    byId("gwNextBtn").addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      if (btn.disabled) return;
      const from = WZ.step;
      const label = btn.textContent;
      btn.disabled = true; btn.textContent = "Saving...";
      wizardError("");
      try {
        const saves = [];
        if (from === 1) {
          let exe = byId("gwGameExe").value.trim();
          if (exe && WZ.exeOk === false) {
            // Never save a path PLAY can't start (a zip, an empty file, a folder with no game): say why and move on.
            toast("The game isn't set yet. You can fix it later with + Add game files... at the bottom of the window.");
            exe = "";
          }
          saves.push(api("/api/paths", "POST", { ...(exe ? { game_exe: exe } : {}), workspace_dir: byId("gwWorkspaceDir").value.trim() || "./workspace" }));
        } else if (from === 2) {
          const dm = byId("gwDisplayModeSel").value;
          const body = { display_mode: dm, fullscreen: dm === "fullscreen", app_prefs: { ...(STATE?.config?.app_prefs || {}), window_mode: byId("gwWindowModeSel").value } };
          if (byId("gwPresetSel").value) body.active_preset = byId("gwPresetSel").value;
          if (WZ.selectedRuntime) body.active_runtime = WZ.selectedRuntime;
          saves.push(api("/api/settings", "POST", body));
          if (byId("gwInstallCoopChk")?.checked) saves.push(api("/api/mods/warehouse/install", "POST", { id: "mp_p2p_coop_bridge" }));
          if (byId("gwInstallAsiChk")?.checked) saves.push(api("/api/mods/warehouse/install", "POST", { id: "loader_ultimate_asi" }));
        }
        const results = await withTimeout(Promise.all(saves), 15000);
        // Step 2 ends with an installed engine: "Download and continue" downloads the picked one first.
        const rt = from === 2 ? selectedRt() : null;
        if (rt && !rt.exe_exists && rt.downloadable && !results.find((r) => !r || r.ok === false)) {
          btn.textContent = "Downloading...";
          const ok = await startDownload(rt.id);
          if (!ok) { wizardError("The download didn't finish, so nothing is installed yet. Try again, pick another engine below, or press Skip for now."); return; }
        }
        const bad = results.find((r) => !r || r.ok === false);
        if (bad) {
          wizardError(bad.error === "timeout" || /Failed to fetch|Connection|NetworkError/i.test(String(bad.error || ""))
            ? "ViceDeck's background service is not answering, so nothing was saved. Close this window and start Launch-ViceDeck.bat again."
            : `Could not save this step: ${bad.error || "unknown error"}`);
          return;
        }
        try { if (typeof refreshState === "function") await withTimeout(refreshState(), 8000); } catch (_) { /* the step is saved; a render hiccup must not block the wizard */ }
        goStep(from + 1);
      } catch (err) {
        wizardError(`Could not save this step: ${err?.message || err}`);
      } finally {
        btn.disabled = false;
        if (WZ.step === from) btn.textContent = label;
        updateNextLabel();
      }
    });
    byId("gwSkipRuntimeBtn").addEventListener("click", () => goStep(3));
    byId("gwRuntimeList").addEventListener("change", (e) => {
      if (e.target.name === "gwRuntime") { WZ.selectedRuntime = e.target.value; WZ.userPicked = true; renderPickCard(WZ.guide); updateNextLabel(); byId("gwRuntimeList").querySelectorAll(".gw-rt").forEach((row) => row.classList.toggle("selected", row.querySelector("input")?.value === WZ.selectedRuntime)); }
    });
    byId("gwRuntimeList").addEventListener("click", (e) => {
      const loc = e.target.closest("[data-gw-local]");
      if (loc && window.VDLocal) {
        window.VDLocal.open({ kind: "runtime", discover: loc.dataset.gwLocal === "find", onDone: async (r) => { if (r.runtime_id) WZ.selectedRuntime = r.runtime_id; await loadSetupGuide(); renderRuntimeStep(); } });
        return;
      }
      const dl = e.target.closest("[data-gw-dl]"); const bd = e.target.closest("[data-gw-build]");
      if (dl) { WZ.selectedRuntime = dl.dataset.gwDl; WZ.userPicked = true; }
      if (WZ.job && (dl || bd)) { toast("A clone/build is already running. Cancel it first."); return; }
      if (dl) startDownload(dl.dataset.gwDl);
      if (bd) startCloneBuild(bd.dataset.gwBuild);
    });
    byId("gwJobCancelBtn").addEventListener("click", cancelJob);
    byId("gwPickCard")?.addEventListener("click", (e) => {
      const dl = e.target.closest("[data-gw-dl]"); if (!dl) return;
      if (WZ.job) { toast("A build is already running. Cancel it first."); return; }
      startDownload(dl.dataset.gwDl);
    });
    byId("gwRecheckBtn").addEventListener("click", renderPreflightStep);
    byId("gwFinishBtn").addEventListener("click", async () => { await completeSetup(); });
    byId("gwPlayBtn").addEventListener("click", async () => { await completeSetup(); byId("footerPlayBtn")?.click(); });
    byId("gwModsBtn").addEventListener("click", async () => { await completeSetup(); gotoTab("mods"); });
    byId("gwTourBtn").addEventListener("click", async () => { await completeSetup(); startTour(); });
  }

  // ===========================================================================
  // 3. GUIDED TOUR
  // ===========================================================================
  const TOUR_STOPS = [
    { sel: ".sidebar", title: "Navigation", text: "Every area of ViceDeck lives in this sidebar. Home shows status, news and quick actions." },
    { sel: ".app-footer", title: "Play bar", text: "Pick the game, your graphics PROFILE (preset) and Single/Multiplayer, then press PLAY. If no runtime is ready, PLAY tells you what is missing." },
    { sel: '.nav-item[data-tab="mods"]', title: "Mods", text: "Install mod ZIPs, toggle and reorder them, and stage config templates from the Warehouse. Snapshots and Restore for saves live here too." },
    { sel: '.nav-item[data-tab="repositories"]', title: "Repositories & MegaFork", text: "Track runtime forks, download or build runtimes, review approvals, and merge same-family forks into your own MegaFork." },
    { sel: '.nav-item[data-tab="messages"]', title: "Messages (P2P)", text: "Chat directly with friends' ViceDeck nodes over LAN or VPN. Share your node address, add theirs, and set the same Mesh Passphrase." },
    { sel: '.nav-item[data-tab="dev"]', title: "Developer Dashboard", text: "Logs, runtimes, git tools, the in-window viewport and the approval-gated AI Workbench." },
    { sel: '.nav-item[data-tab="guide"]', title: "Guide", text: "Step-by-step help, troubleshooting, FAQ and glossary. You can restart this tour from there." },
    { sel: '#settingsSubTabs [data-setsub="app"]', tab: "settings", sub: "app", title: "Settings → Updates", text: "Choose the update channel, a local/LAN update feed, and auto-checks. When an update is ready the top-bar button turns into Restart to Update; it shows progress and can roll back for 10 minutes." },
  ];
  const TOUR = { idx: 0, untrap: null, prevFocus: null, onResize: null };

  function startTour(from = 0) {
    closeWizard();
    endTour(false);
    TOUR.prevFocus = document.activeElement;
    const root = document.createElement("div");
    root.id = "vdTour"; root.className = "vd-tour";
    root.innerHTML = `<div class="vd-tour-spot" id="vdTourSpot"></div>
      <div class="vd-tour-pop grey-card" id="vdTourPop" role="dialog" aria-modal="true" aria-labelledby="vdTourTitle" aria-describedby="vdTourText">
        <div class="vd-tour-count" id="vdTourCount"></div>
        <h3 id="vdTourTitle"></h3><p id="vdTourText"></p>
        <div class="vd-tour-actions"><button type="button" class="raised-btn raised-xs" id="vdTourSkip">Skip tour</button><span style="flex:1"></span>
        <button type="button" class="raised-btn raised-xs" id="vdTourBack">← Back</button><button type="button" class="raised-btn raised-play-sm" id="vdTourNext">Next →</button></div>
      </div>`;
    document.body.appendChild(root);
    byId("vdTourSkip").addEventListener("click", () => endTour(true));
    byId("vdTourBack").addEventListener("click", () => showStop(TOUR.idx - 1));
    byId("vdTourNext").addEventListener("click", () => (TOUR.idx >= TOUR_STOPS.length - 1 ? endTour(true) : showStop(TOUR.idx + 1)));
    root.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") { e.preventDefault(); byId("vdTourNext").click(); }
      if (e.key === "ArrowLeft" && TOUR.idx > 0) { e.preventDefault(); showStop(TOUR.idx - 1); }
    });
    TOUR.untrap = trapFocus(byId("vdTourPop"), () => endTour(true));
    TOUR.onResize = () => showStop(TOUR.idx, true);
    window.addEventListener("resize", TOUR.onResize);
    showStop(from);
  }

  function showStop(i, quiet = false) {
    const root = byId("vdTour"); if (!root) return;
    TOUR.idx = Math.max(0, Math.min(TOUR_STOPS.length - 1, i));
    const stop = TOUR_STOPS[TOUR.idx];
    if (!quiet && stop.tab) { gotoTab(stop.tab); if (stop.sub && typeof switchSettingsSubTab === "function") switchSettingsSubTab(stop.sub); }
    const el = document.querySelector(stop.sel);
    const spot = byId("vdTourSpot"), pop = byId("vdTourPop");
    byId("vdTourCount").textContent = `Step ${TOUR.idx + 1} of ${TOUR_STOPS.length}`;
    byId("vdTourTitle").textContent = stop.title;
    byId("vdTourText").textContent = stop.text + (el ? "" : " (This area is hidden in your layout.)");
    byId("vdTourBack").disabled = TOUR.idx === 0;
    byId("vdTourNext").textContent = TOUR.idx === TOUR_STOPS.length - 1 ? "Finish ✓" : "Next →";
    const vw = window.innerWidth, vh = window.innerHeight;
    let r = el?.getBoundingClientRect();
    if (!r || r.width === 0) r = { left: vw / 2 - 60, top: vh / 2 - 30, width: 120, height: 60, right: vw / 2 + 60, bottom: vh / 2 + 30 };
    const pad = 6;
    Object.assign(spot.style, { left: `${r.left - pad}px`, top: `${r.top - pad}px`, width: `${r.width + pad * 2}px`, height: `${r.height + pad * 2}px` });
    const pw = Math.min(340, vw - 24); pop.style.width = `${pw}px`;
    const ph = pop.offsetHeight || 170;
    let left = r.right + 14, top = r.top;
    if (left + pw > vw - 12) { left = Math.max(12, Math.min(vw - pw - 12, r.left)); top = r.bottom + 14; }
    if (top + ph > vh - 12) top = Math.max(12, r.top - ph - 14);
    Object.assign(pop.style, { left: `${left}px`, top: `${Math.max(12, top)}px` });
    if (!quiet) setTimeout(() => byId("vdTourNext")?.focus(), 20);
  }

  function endTour(markSeen) {
    const root = byId("vdTour");
    if (root) root.remove();
    TOUR.untrap?.(); TOUR.untrap = null;
    if (TOUR.onResize) window.removeEventListener("resize", TOUR.onResize);
    if (markSeen) { lsSet(TOUR_KEY, "1"); try { TOUR.prevFocus?.focus?.(); } catch (_) {} }
  }

  // ===========================================================================
  // 4. MESSAGES TAB: mesh panel, peers, delivery badges
  // ===========================================================================
  function deliveryText(d) {
    if (!d) return "";
    const t = Number(d.total || 0), s = Number(d.sent || 0);
    if (d.state === "local" || !t) return "local only: no trusted peers yet";
    if (d.state === "sending") return `sending to ${t} peer${t === 1 ? "" : "s"}...`;
    if (d.state === "sent") return `✓ sent to ${s}/${t} peer${t === 1 ? "" : "s"}`;
    if (d.state === "failed") return `✕ failed for ${t === 1 ? "the peer" : `all ${t} peers`}`;
    return `sent to ${s}/${t} peers, ${t - s} failed`;
  }

  function decorateFeed() {
    const feed = byId("chatMessageFeed"); if (!feed || !CHAT) return;
    const msgs = CHAT.messages_by_room?.[ACTIVE_ROOM] || [];
    const rows = feed.querySelectorAll(":scope > .chat-row");
    msgs.forEach((m, i) => {
      const row = rows[i]; if (!row || !m.delivery) return;
      const d = m.delivery;
      const fails = (d.failed || []).map((f) => `${f.name}: ${f.error}`).join("\n");
      row.dataset.msgId = m.id || "";
      row.querySelector(".gd-delivery")?.remove();
      const el = document.createElement("div");
      el.className = `gd-delivery gd-${d.state}`;
      el.textContent = deliveryText(d);
      if (fails) { el.title = fails; el.textContent += ` — ${(d.failed[0] || {}).error || ""}`; }
      row.querySelector(".chat-row-body")?.appendChild(el);
    });
  }

  function renderMeshPanel() {
    const box = byId("chatMeshPanel"); if (!box || !CHAT) return;
    const mesh = CHAT.mesh || { secret_set: !!CHAT.has_mesh_secret, udp_discovery: true, p2p_listening: true, p2p_port: CHAT.p2p_port || 18430, addresses: CHAT.local_addr ? [{ url: CHAT.local_addr, kind: "LAN / VPN" }] : [] };
    const addrs = (mesh.addresses || []).slice(0, 4);
    box.innerHTML = `
      <div class="gd-mesh-row"><span class="footer-lbl">YOUR NODE ADDRESS (share this)</span></div>
      ${addrs.map((a) => `<div class="gd-addr"><div class="gd-addr-txt"><code>${h(a.url)}</code><span class="muted">${h(a.kind || "")}</span></div><button type="button" class="raised-btn raised-xs" data-gd-copy="${h(a.url)}">Copy</button></div>`).join("") || `<div class="muted">No address detected.</div>`}
      <div class="gd-mesh-flags">
        <span class="gd-flag ${mesh.p2p_listening ? "on" : "off"}" title="P2P listener on TCP ${Number(mesh.p2p_port)}">${mesh.p2p_listening ? "Listening" : "Not listening"} :${Number(mesh.p2p_port)}</span>
        <span class="gd-flag ${mesh.secret_set ? "on" : "warn"}" title="${mesh.secret_set ? "Messages are signed; peers need the same passphrase." : "No passphrase: anyone who can reach your P2P port can post here."}">Passphrase ${mesh.secret_set ? "set" : "not set"}</span>
        <span class="gd-flag ${mesh.udp_discovery ? "on" : "off"}">LAN discovery ${mesh.udp_discovery ? "on" : "off"}</span>
      </div>
      ${mesh.p2p_listening ? "" : `<div class="gd-peer-err">P2P port ${Number(mesh.p2p_port)} is busy or blocked (another ViceDeck copy?). Pick another P2P port in Settings and restart; friends cannot reach you until then.</div>`}
      ${mesh.secret_set ? "" : `<button type="button" class="raised-btn raised-xs" data-gd-act="settings:multiplayer">Set a Mesh Passphrase</button>`}
      <div class="muted gd-mesh-note">Messages go one hop to <em>trusted</em> peers only. Friends must add you too to reply.</div>`;
  }

  function renderPeers() {
    const pList = byId("chatPeerList"); if (!pList || !CHAT) return;
    const peers = CHAT.peers || [];
    const trusted = peers.filter((p) => p.trusted || !p.discovered);
    const found = peers.filter((p) => p.discovered && !p.trusted);
    const row = (p, kind) => {
      const stateTxt = kind === "found" ? "discovered on LAN" : p.online ? `${p.latency_ms != null ? Number(p.latency_ms) + " ms" : "online"}` : (p.last_error ? "unreachable" : "untested");
      return `<div class="chat-peer-row gd-peer" data-url="${h(p.url)}">
        <div class="news-title"><span><span class="tray-dot ${p.online && kind !== "found" ? "on" : ""}" style="display:inline-block;margin-right:5px;"></span>${h(p.name || p.url)}</span><span class="news-tag">${h(stateTxt)}</span></div>
        <div class="muted" style="font-size:10.5px;word-break:break-all;">${h(p.url)}</div>
        ${p.last_error ? `<div class="gd-peer-err">${h(p.last_error)}</div>` : ""}
        <div class="gd-peer-actions">${kind === "found"
          ? `<button type="button" class="raised-btn raised-xs" data-gd-peer="approve" title="Trust this LAN peer so your messages are sent to it">Approve</button>`
          : `<button type="button" class="raised-btn raised-xs" data-gd-peer="test">Test</button><button type="button" class="raised-btn raised-xs" data-gd-peer="remove">Remove</button>`}</div></div>`;
    };
    pList.innerHTML = `
      <div class="gd-peer-head">TRUSTED (${trusted.length}) <span class="muted">receive your messages</span></div>
      ${trusted.map((p) => row(p, "trusted")).join("") || `<div class="muted gd-empty">None yet. Click <strong>+</strong> and paste a friend's node address (port 18430).</div>`}
      <div class="gd-peer-head">DISCOVERED (${found.length}) <span class="muted">seen on LAN, not trusted</span></div>
      ${found.map((p) => row(p, "found")).join("") || `<div class="muted gd-empty">Nobody seen on UDP 18429 yet.</div>`}`;
  }

  async function peerAction(btn) {
    const card = btn.closest(".gd-peer"); const url = card?.dataset.url; const act = btn.dataset.gdPeer;
    if (!url) return;
    const peer = (CHAT?.peers || []).find((p) => p.url === url) || {};
    btn.disabled = true;
    if (act === "test") btn.textContent = "Testing...";
    const r = await api("/api/chat/peers", "POST", act === "remove" ? { action: "remove", url, remove_id: peer.id || "" } : { action: act, url, name: peer.name || "" });
    if (r && (r.ok || r.peers)) { CHAT = { ...CHAT, ...r }; delete CHAT.test; if (typeof renderChatAll === "function") renderChatAll(); }
    if (act === "test") {
      const t = r?.test || {};
      toast(t.ok ? `${peer.name || url}: ${t.latency_ms} ms${t.warning ? " — " + t.warning : ""}` : `${peer.name || url}: ${t.error || r?.error || "unreachable"}`);
    } else if (act === "approve") toast(r?.ok ? `Trusted ${peer.name || url}` : (r?.error || "Approve failed"));
    else if (act === "remove") toast(r?.ok ? `Removed ${peer.name || url}` : (r?.error || "Remove failed"));
  }

  document.addEventListener("click", async (e) => {
    const c = e.target.closest?.("[data-gd-copy]");
    if (c) { try { await navigator.clipboard.writeText(c.dataset.gdCopy); toast("Node address copied. Send it to your friend."); } catch (_) { toast(c.dataset.gdCopy); } return; }
    const p = e.target.closest?.("[data-gd-peer]");
    if (p) peerAction(p);
  });

  // Wrap app.js renderChatAll so the Messages tab gets the extra panels after every render.
  if (typeof renderChatAll === "function") {
    const baseRenderChatAll = renderChatAll;
    renderChatAll = function () { // eslint-disable-line no-global-assign
      baseRenderChatAll.apply(this, arguments);
      try { renderMeshPanel(); renderPeers(); decorateFeed(); } catch (err) { console.warn("guide.js chat decorate failed", err); }
    };
  }

  // Pages preview mocks for the endpoints this file adds (wraps app.js mockPagesApi).
  if (typeof mockPagesApi === "function") {
    const baseMock = mockPagesApi;
    mockPagesApi = async function (path, method, body) { // eslint-disable-line no-global-assign
      if (path === "/api/setup/find-exe") return { ok: true, found: [], message: "Preview: run ViceDeck on your PC to search your game folders." };
      if (path === "/api/setup/gpu-hint") return { ok: false, error: "Preview only." };
      if (path === "/api/setup/check-exe") {
        const p = String(body?.path || "").trim();
        if (!p) return { ok: false, level: "error", message: "Pick the game's .exe or the folder you extracted the game into.", suggestions: [] };
        const exe = /\.(exe|xex)$/i.test(p);
        return exe ? { ok: true, level: "ok", message: "Preview: path accepted (the real app checks the file exists and looks like the game).", suggestions: [] }
          : { ok: false, level: "error", message: "Preview: that does not end in .exe. The real app also checks the file exists.", suggestions: [] };
      }
      if (path === "/api/setup/guide") {
        const snap = await baseMock("/api/state", "GET", null);
        const cfg = snap?.config || {};
        const rts = snap?.runtimes_info || cfg.runtimes || [];
        const fams = {};
        rts.forEach((r) => { (fams[r.family || "independent"] = fams[r.family || "independent"] || []).push({ id: r.id, name: r.name, vendor: r.vendor || "cross", upstream: r.upstream || "", license: r.license || "", notes: r.notes || "", standalone_only: !!r.standalone_only, featured: !!r.featured, exe_exists: !!r.exe_exists, repo_exists: !!r.repo_exists, has_build: !!(r.build_args || []).length }); });
        const pick = (v) => (rts.filter((r) => (r.vendor || "cross") === v && !r.standalone_only).sort((a, b) => Number(!!b.featured) - Number(!!a.featured))[0] || {}).id;
        const rec = { amd: pick("amd"), nvidia: pick("nvidia"), cross: pick("cross") };
        const preset = cfg.presets?.nvidia_8gb_speed ? "nvidia_8gb_speed" : Object.keys(cfg.presets || {})[0];
        return { ok: true, gpu: { name: "Preview GPU (NVIDIA 8GB)", vram_total_mb: 8192, vendor: "nvidia" }, preset: { preset, label: cfg.presets?.[preset]?.label || preset, vendor: "nvidia", reason: "Preview: an 8 GB NVIDIA card renders at 540p and upscales to 1080p for a steady frame rate." }, runtimes: { families: Object.entries(fams).map(([family, runtimes]) => ({ family, runtimes })), recommended: rec, for_you: rec.nvidia || rec.cross }, active_runtime: cfg.active_runtime, tools: { git: true, cargo: false } };
      }
      if (path === "/api/jobs/cancel") return { ok: true, cancelled: "preview job" };
      if (path === "/api/chat/peers" && body?.action === "test") {
        const res = await baseMock("/api/chat/state", "GET", null);
        const p = (res?.peers || []).find((x) => x.url === body.url);
        if (p) { p.online = true; p.latency_ms = 3; p.last_error = ""; }
        return { ...res, ok: true, test: { ok: true, url: body.url, latency_ms: 3, peer: p?.name || "preview" } };
      }
      const out = await baseMock(path, method, body);
      if (path === "/api/chat/send" && out?.chat) {
        const arr = out.chat.messages_by_room?.[body?.room_id || "general-lobby"] || [];
        const last = arr[arr.length - 1];
        const n = (out.chat.peers || []).filter((p) => !p.discovered || p.trusted).length;
        if (last && !last.delivery) last.delivery = n ? { state: "sent", total: n, sent: n, failed: [] } : { state: "local", total: 0, sent: 0, failed: [] };
      }
      if (path === "/api/chat/state" && out && !out.mesh) {
        out.mesh = { secret_set: false, p2p_listening: true, p2p_port: 18430, udp_discovery: true, addresses: [{ url: "http://192.168.1.20:18430", kind: "LAN / VPN (preview)" }], relay: "one-hop" };
      }
      return out;
    };
  }

  // Delegate the old wizard entry point to the new wizard.
  if (typeof openSetupWizard === "function") {
    openSetupWizard = function () { return openWizard(1); }; // eslint-disable-line no-global-assign
  }

  // SSE hook (called from app.js connectSSE).
  function attachSSE(es) {
    es.addEventListener("log", (ev) => { if (!WZ.job) return; try { jobLog(JSON.parse(ev.data).line || ""); } catch (_) {} });
    es.addEventListener("job_done", (ev) => { try { onJobDone(JSON.parse(ev.data)); } catch (_) {} });
    es.addEventListener("chat_delivery", (ev) => {
      try {
        const d = JSON.parse(ev.data);
        const m = (CHAT?.messages_by_room?.[d.room_id] || []).find((x) => x.id === d.id);
        if (m) { m.delivery = d.delivery; if (d.room_id === ACTIVE_ROOM) decorateFeed(); }
        if (d.delivery?.state === "failed" || d.delivery?.state === "partial") toast(`Message not delivered to ${(d.delivery.failed || []).map((f) => f.name).join(", ")}`);
      } catch (_) {}
    });
  }

  // "+ Add game files..." hands over a path it couldn't use, so step 1 shows the full reason and any suggestions.
  async function openWizardWithPath(path) {
    await openWizard(1);
    if (!byId("gwGameExe")) return;
    byId("gwGameExe").value = String(path || "");
    byId("gwGameExe").closest("details")?.setAttribute("open", "");
    await checkExeNow();
  }

  window.VDGuide = { openWizard, openWizardWithPath, closeWizard, startTour, endTour, attachSSE, sections: GUIDE_SECTIONS, tourSeen: () => lsGet(TOUR_KEY) === "1" };

  // The guide tab is rendered right away (before app.js binds its guide buttons on DOMContentLoaded).
  renderGuideTab();
  document.addEventListener("DOMContentLoaded", () => {
    bindWizard();
    byId("settingsTourBtn")?.addEventListener("click", () => startTour());
    byId("guideTourBtn")?.addEventListener("click", () => startTour());
    byId("guideWizardBtn")?.addEventListener("click", () => openWizard(1));
  });
})();
