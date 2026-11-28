/* ViceDeck benchmark card: run VD-Bench-1, show history and the best preset learned on this PC.
 * Server: app/benchmark.py + /api/bench/* in app/server.py. */
(function () {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toast = (m) => (typeof showToast === "function" ? showToast(m) : console.log(m));
  let timer = null;

  function presetLabel(pid) {
    if (pid === "native") return "Runtime's own settings";
    const p = (typeof STATE !== "undefined" && STATE?.config?.presets?.[pid]) || null;
    return p?.label || pid || "?";
  }

  function render(r) {
    if (!r || !r.ok) return;
    const live = byId("benchLive");
    const running = !!r.running;
    byId("benchStartBtn")?.classList.toggle("hidden", running);
    byId("benchCancelBtn")?.classList.toggle("hidden", !running);
    if (live) {
      live.classList.toggle("hidden", !running);
      if (running) {
        const rr = r.running;
        if (rr.runtime_bench) {
          live.textContent = `${rr.method || "Runtime benchmark"} running: ${rr.elapsed_s} s so far. The runtime plays its own fixed scene and exits when it is done; leave the input alone.`;
          return renderRest(r);
        }
        const left = rr.phase === "warm-up" ? rr.warmup_s - rr.elapsed_s : rr.warmup_s + rr.duration_s - rr.elapsed_s;
        live.textContent = `Benchmark ${rr.phase}: ${Math.max(0, left)} s left. Keep playing the same route each time for comparable numbers.`;
      }
    }
    renderRest(r);
  }

  const KIND = { bench: "benchmark", runtime_bench: "runtime bench", session: "session" };

  function renderRest(r) {
    const rb = r.runtime_bench || {};
    const rbox = byId("benchRuntime");
    if (rbox) {
      rbox.classList.toggle("hidden", !rb.available);
      rbox.innerHTML = rb.available ? `<div><strong>This runtime measures itself:</strong> ${h(rb.label)}</div>
        <div class="muted">${h(rb.note)}${rb.source ? ` <span class="gw-chip">${h(rb.source)}</span>` : ""}</div>
        <button type="button" class="raised-btn raised-xs" id="benchRuntimeBtn" ${r.running ? "disabled" : ""}>▶ Use the runtime's own bench</button>` : "";
    }
    const best = r.learned?.best;
    const box = byId("benchBest");
    if (box) {
      const cfg = typeof STATE !== "undefined" ? STATE?.config || {} : {};
      const active = r.learned?.mode === "native" ? "native" : cfg.active_preset;
      box.innerHTML = best
        ? `<strong>Best for this PC (${h(r.learned.runtime_id)}):</strong> ${h(presetLabel(best.preset))} · ${h(best.why)} ${best.preset !== active ? `<button class="raised-btn raised-xs" data-bench-apply="${h(best.preset)}">Use it</button>` : `<span class="gw-chip gw-chip-ok">in use</span>`}`
        : "No learned result yet for this runtime on this GPU. Run a benchmark, or just play: two sessions of a minute or more are enough.";
    }
    const hist = byId("benchHistory");
    if (hist) {
      const rows = r.history || [];
      hist.innerHTML = rows.length ? `<table class="bench-table"><thead><tr><th>When</th><th>Type</th><th>Runtime</th><th>Preset</th><th>Avg</th><th>1% low</th><th>Freezes</th><th></th></tr></thead><tbody>${rows.slice(0, 12).map((x) => {
        const s = x.summary || {};
        return `<tr class="${s.valid ? "" : "bench-invalid"}"><td>${h(x.at)}</td><td>${h(KIND[x.kind] || x.kind)}${s.stamp ? ` <span class="gw-chip">${h(s.stamp)}</span>` : ""}</td><td>${h(x.runtime_name || x.runtime_id)}</td><td>${h(presetLabel(x.preset))}</td><td>${s.valid ? h(s.avg_fps) : "–"}</td><td>${s.valid ? `${h(s.low1_fps)}${s.low1_from_p99 ? ` <span class="muted" title="Hydra prints no 1% low; this is 1000 / p99 frame time">≈ from p99</span>` : ""}` : "–"}</td><td>${s.valid ? h(s.freezes) : "–"}</td><td class="muted">${s.valid ? `${Math.round(s.duration_s)} s` : h(s.reason || "")}${x.exit_code ? ` · exit ${h(x.exit_code)}` : ""}</td></tr>`;
      }).join("")}</tbody></table>` : "";
    }
  }

  async function refresh() {
    const r = await api("/api/bench/overview", "POST", {});
    render(r);
    if (r?.running && !timer) timer = setInterval(refresh, 2000);
    if (!r?.running && timer) { clearInterval(timer); timer = null; setTimeout(refresh, 1500); }
  }

  async function start() {
    const duration = Number(byId("benchDurationSel")?.value || 180);
    const r = await api("/api/bench/start", "POST", { duration_s: duration, auto_stop: true });
    toast(r.message || r.error);
    if (r.ok && typeof refreshState === "function") await refreshState();
    refresh();
  }

  async function startRuntime() {
    const r = await api("/api/bench/runtime-start", "POST", { duration_s: Number(byId("benchDurationSel")?.value || 300) });
    toast(r.message || r.error);
    if (r.ok && typeof refreshState === "function") await refreshState();
    refresh();
  }

  function init() {
    if (!byId("benchCard")) return;
    byId("benchStartBtn").addEventListener("click", start);
    byId("benchCancelBtn").addEventListener("click", async () => { const r = await api("/api/bench/cancel", "POST", {}); toast(r.message || r.error); setTimeout(refresh, 1200); });
    byId("benchCard").addEventListener("click", async (e) => {
      if (e.target.closest("#benchRuntimeBtn")) { startRuntime(); return; }
      const b = e.target.closest("[data-bench-apply]");
      if (!b) return;
      const pid = b.dataset.benchApply;
      const r = pid === "native"
        ? await api("/api/runtime/launch/set", "POST", { mode: "native" })
        : (await api("/api/runtime/launch/set", "POST", { mode: "custom" }), await api("/api/settings", "POST", { active_preset: pid }));
      if (r.ok) { if (r.state && typeof STATE !== "undefined") { STATE = r.state; if (typeof renderAll === "function") renderAll(); } toast("Preset switched to the best one for this PC."); }
      else toast(r.error || "Could not switch preset.");
      refresh();
    });
    document.addEventListener("click", (e) => { if (e.target.closest('[data-setsub="workspace"], [data-tab="settings"]')) setTimeout(refresh, 80); });
    refresh();
  }

  window.VDBench = { refresh };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
