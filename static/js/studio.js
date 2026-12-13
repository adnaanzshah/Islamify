(() => {
  "use strict";

  const state = {
    generationMode: "auto",
    contentType: "short",
    surahs: [],
    currentPreviewFile: null,
    lastPreviewRenderedKey: "",
    nextUpIso: null,
    lastKnownSubs: null,
    lastKnownViews: null,
    lastKnownLikes: null,
    lastKnownPublicCount: null,
    lastSyncRequestMs: 0,
    initialRetryDone: false,
    seoTimer: null,
    toastTimer: null,
  };

  const el = (id) => document.getElementById(id);

  function fmtUtcDateTime(dateInput) {
    const d = dateInput instanceof Date ? dateInput : new Date(dateInput);
    if (Number.isNaN(d.getTime())) return "--";
    const pad = (n) => String(n).padStart(2, "0");
    const dd = pad(d.getUTCDate());
    const mm = pad(d.getUTCMonth() + 1);
    const yy = String(d.getUTCFullYear()).slice(-2);
    const hh = pad(d.getUTCHours());
    const mi = pad(d.getUTCMinutes());
    const ss = pad(d.getUTCSeconds());
    return `${dd}/${mm}/${yy} ${hh}:${mi}:${ss} UTC`;
  }

  function showToast(msg) {
    const t = el("celebration-toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => t.classList.add("hidden"), 4500);
  }

  function pulseEl(id) {
    const node = el(id);
    if (!node) return;
    node.classList.remove("kpi-pulse");
    void node.offsetWidth;
    node.classList.add("kpi-pulse");
  }

  const fwCanvas = el("fireworks-canvas");
  const fwCtx = fwCanvas ? fwCanvas.getContext("2d") : null;
  let fwParticles = [];
  let fwRaf = null;

  function resizeFw() {
    if (!fwCanvas) return;
    fwCanvas.width = window.innerWidth;
    fwCanvas.height = window.innerHeight;
  }

  function launchFireworks(bursts = 4, reason = "") {
    if (reason) showToast(reason);
    if (!fwCanvas || !fwCtx) return;
    resizeFw();
    const colors = ["#d4a373", "#ff2d55", "#0a84ff", "#30d158", "#ffffff"];
    for (let b = 0; b < bursts; b++) {
      const cx = Math.random() * fwCanvas.width * 0.8 + fwCanvas.width * 0.1;
      const cy = Math.random() * fwCanvas.height * 0.45 + fwCanvas.height * 0.12;
      const color = colors[b % colors.length];
      for (let i = 0; i < 44; i++) {
        const angle = (Math.PI * 2 * i) / 44 + Math.random() * 0.12;
        const speed = 2.2 + Math.random() * 4.8;
        fwParticles.push({
          x: cx,
          y: cy,
          vx: Math.cos(angle) * speed,
          vy: Math.sin(angle) * speed,
          alpha: 1,
          color,
          size: 2 + Math.random() * 2.5,
        });
      }
    }
    if (!fwRaf) animateFw();
  }

  function animateFw() {
    if (!fwCtx || !fwCanvas) return;
    fwCtx.clearRect(0, 0, fwCanvas.width, fwCanvas.height);
    fwParticles = fwParticles.filter((p) => p.alpha > 0.02);
    for (const p of fwParticles) {
      p.x += p.vx;
      p.y += p.vy;
      p.vy += 0.06;
      p.alpha -= 0.015;
      fwCtx.globalAlpha = Math.max(0, p.alpha);
      fwCtx.fillStyle = p.color;
      fwCtx.beginPath();
      fwCtx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
      fwCtx.fill();
    }
    fwCtx.globalAlpha = 1;
    if (fwParticles.length) {
      fwRaf = requestAnimationFrame(animateFw);
    } else {
      fwRaf = null;
      fwCtx.clearRect(0, 0, fwCanvas.width, fwCanvas.height);
    }
  }

  function crossedStep(prevVal, newVal, step) {
    if (prevVal === null || newVal <= prevVal) return false;
    return Math.floor(newVal / step) > Math.floor(prevVal / step);
  }

  function fmtUtcClock() {
    const clock = el("utc-clock");
    if (clock) clock.textContent = fmtUtcDateTime(new Date());
  }

  function triggerQuickSync() {
    const now = Date.now();
    if (now - state.lastSyncRequestMs < 15000) return;
    state.lastSyncRequestMs = now;
    fetch("/api/sync", { method: "POST" }).then(() => pollState()).catch(() => {});
  }

  function updateCountdown() {
    const pill = el("next-up-countdown");
    if (!pill) return;
    if (!state.nextUpIso) {
      pill.textContent = "--:--:--";
      return;
    }
    const targetMs = new Date(state.nextUpIso).getTime();
    const diff = Math.floor((targetMs - Date.now()) / 1000);
    if (diff <= 0) {
      pill.textContent = "LIVE NOW";
      launchFireworks(5, "New video just went live!");
      state.nextUpIso = null;
      triggerQuickSync();
      return;
    }
    const h = String(Math.floor(diff / 3600)).padStart(2, "0");
    const m = String(Math.floor((diff % 3600) / 60)).padStart(2, "0");
    const s = String(diff % 60).padStart(2, "0");
    pill.textContent = `${h}:${m}:${s}`;
  }

  function setDefaultStartUtc() {
    const input = el("input-start-utc");
    if (!input) return;
    const dt = new Date(Date.now() + 60 * 60 * 1000);
    const pad = (n) => String(n).padStart(2, "0");
    input.value = `${dt.getUTCFullYear()}-${pad(dt.getUTCMonth() + 1)}-${pad(dt.getUTCDate())}T${pad(dt.getUTCHours())}:${pad(dt.getUTCMinutes())}`;
  }

  function syncDynamicControls() {
    const countNode = el("input-count");
    const modeNode = el("input-upload-mode");
    if (!countNode || !modeNode) return;
    const count = Math.max(1, Math.min(50, parseInt(countNode.value, 10) || 1));
    const uploadMode = modeNode.value;
    const isPost = state.contentType === "post";
    const isAuto = state.generationMode === "auto";

    const toggle = (id, hide) => {
      const n = el(id);
      if (n) n.classList.toggle("hidden", hide);
    };

    toggle("wrap-manual-verse", isAuto);
    toggle("custom-title-wrap", isAuto || count !== 1);
    toggle("wrap-duration", isPost);
    toggle("wrap-strict-duration", isPost);
    toggle("wrap-reciter", isPost);
    toggle("wrap-voice", isPost);
    toggle("wrap-auto-upload", isPost);
    toggle("wrap-upload-mode", isPost);

    const showScheduleTime = !isPost && uploadMode === "schedule";
    toggle("wrap-start-utc", !showScheduleTime);
    toggle("wrap-gap", !(showScheduleTime && !isAuto && count > 1));
  }

  function updateRangeHint() {
    const hint = el("range-hint");
    if (!hint) return;
    if (state.generationMode === "auto") {
      hint.textContent = "Auto mode: X AI picks a trending Quran topic, pattern, and winning tags.";
      syncDynamicControls();
      return;
    }

    const sNode = el("input-surah");
    const aNode = el("input-start-ayah");
    const cNode = el("input-count");
    if (!sNode || !aNode || !cNode) return;

    const surahNum = parseInt(sNode.value, 10) || 1;
    const startAyah = parseInt(aNode.value, 10) || 1;
    const count = Math.max(1, Math.min(50, parseInt(cNode.value, 10) || 1));
    const surahObj = state.surahs.find((s) => s.number === surahNum);
    const name = surahObj ? surahObj.name : `Surah ${surahNum}`;
    const endAyah = startAyah + count - 1;
    const rangeStr = count === 1 ? `Ayah ${startAyah}` : `Ayahs ${startAyah}–${endAyah} (${count} items)`;
    hint.textContent = `Range: Surah ${surahNum} (${name}), ${rangeStr}`;
    syncDynamicControls();
  }

  function applyGenerationMode(mode) {
    state.generationMode = mode;
    document.querySelectorAll("[data-gen-mode]").forEach((b) => {
      b.classList.toggle("active", b.dataset.genMode === mode);
    });
    updateRangeHint();
  }

  function applyContentTypePreset(type) {
    state.contentType = type;
    document.querySelectorAll("[data-type]").forEach((b) => {
      b.classList.toggle("active", b.dataset.type === type);
    });
    const w = el("input-width");
    const h = el("input-height");
    if (w && h) {
      if (type === "short") {
        w.value = 1080;
        h.value = 1920;
      } else if (type === "video") {
        w.value = 1920;
        h.value = 1080;
      } else {
        w.value = 1080;
        h.value = 1350;
      }
    }
    syncDynamicControls();
    scheduleInlineSeo();
  }

  function switchTab(tabName) {
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tabName);
    });
    document.querySelectorAll(".tab-panel").forEach((p) => {
      p.classList.toggle("active", p.id === `tab-${tabName}`);
    });
  }

  function initTabs() {
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });
  }

  function renderModules(modules) {
    const grid = el("modules-grid");
    if (!grid) return;
    grid.innerHTML = (modules || []).map((m) => {
      const badgeCls =
        m.status === "working" ? "badge-blue" : m.status === "error" ? "badge-red" : "badge-green";
      return `
        <div class="bot-card">
          <div class="bot-top">
            <span class="bot-name">${m.name}</span>
            <span class="badge ${badgeCls}">${m.status}</span>
          </div>
          <div class="bot-role">${m.category}</div>
          <div class="muted">${m.description}</div>
          <div class="muted" style="margin-top:6px;">${m.last_action}</div>
          <div class="bot-meta">
            <span>Runs: <strong>${m.runs}</strong></span>
          </div>
        </div>
      `;
    }).join("");
  }

  function renderTeam(team) {
    const grid = el("team-grid");
    if (!grid) return;
    grid.innerHTML = (team || []).map((bot) => {
      const badgeCls =
        bot.status === "working" ? "badge-blue" : bot.status === "error" ? "badge-red" : "badge-green";
      return `
        <div class="bot-card">
          <div class="bot-top">
            <span class="bot-name">${bot.name}</span>
            <span class="badge ${badgeCls}">${bot.status}</span>
          </div>
          <div class="bot-role">${bot.role}</div>
          <div class="muted">${bot.last_action}</div>
          <div class="bot-meta">
            <span>Queue: <strong>${bot.queue}</strong></span>
            <span>Done: <strong>${bot.processed}</strong></span>
          </div>
        </div>
      `;
    }).join("");
  }

  function renderLogs(logs) {
    const feed = el("logs-feed");
    if (!feed) return;
    feed.innerHTML = (logs || []).map((entry) => `
      <div class="log-line log-${entry.level}">
        <span class="log-time">${entry.time}</span>
        <span class="log-bot">${entry.bot}</span>
        <span class="log-msg">${entry.message}</span>
      </div>
    `).join("");
  }

  function renderRendersGrid(renders) {
    const grid = el("renders-grid");
    if (!grid) return;
    if (!renders || !renders.length) {
      grid.innerHTML = `<div class="muted">No local renders yet. Start a batch in Batch Studio.</div>`;
      return;
    }
    grid.innerHTML = renders.map((item) => {
      const mediaTag = item.media_type === "image"
        ? `<img src="${item.url}" alt="${item.filename}" />`
        : `<video src="${item.url}" controls preload="metadata"></video>`;
      return `
        <div class="media-card">
          <div class="media-thumb">${mediaTag}</div>
          <div class="media-body">
            <div class="media-name">${item.filename}</div>
            <div class="muted mono">${item.size_mb} MB</div>
            <div class="action-row">
              <button type="button" class="btn btn-sm btn-outline" data-preview-url="${item.url}" data-preview-type="${item.media_type}" data-preview-name="${item.filename}">Preview</button>
              <button type="button" class="btn btn-sm btn-danger" data-del-file="${item.filename}">Delete</button>
            </div>
          </div>
        </div>
      `;
    }).join("");

    grid.querySelectorAll("[data-del-file]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await fetch("/api/renders/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filename: btn.dataset.delFile }),
        });
        pollState();
      });
    });

    grid.querySelectorAll("[data-preview-url]").forEach((btn) => {
      btn.addEventListener("click", () => {
        showPreviewMedia(btn.dataset.previewUrl, btn.dataset.previewType, btn.dataset.previewName);
        switchTab("batch");
      });
    });
  }

  function renderYoutubeTable(videos, lastSyncUtc) {
    const lbl = el("last-sync-label");
    if (lbl) lbl.textContent = `Auto-sync: ${lastSyncUtc || "--"}`;
    const tbody = el("youtube-tbody");
    if (!tbody) return;
    if (!videos || !videos.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="muted">No videos returned yet. SyncBot refreshes automatically.</td></tr>`;
      return;
    }
    tbody.innerHTML = videos.map((v) => {
      const statusBadge = v.is_scheduled
        ? `<span class="badge badge-blue">Scheduled</span>`
        : `<span class="badge badge-green">${v.privacy}</span>`;
      const whenIso = v.publish_at || v.published_at || "";
      const whenFmt = whenIso ? fmtUtcDateTime(whenIso) : "--";
      return `
        <tr>
          <td><a href="${v.url}" target="_blank" rel="noreferrer" style="color:#fff;text-decoration:none;font-weight:600;">${v.title}</a></td>
          <td>${statusBadge}</td>
          <td class="muted mono">${whenFmt}</td>
          <td class="mono">${v.views}</td>
          <td class="action-row">
            ${v.is_scheduled ? `<button type="button" class="btn btn-blue btn-sm" data-yt-live="${v.id}">Go Live</button>` : ""}
            <button type="button" class="btn btn-outline btn-sm" data-yt-resched="${v.id}">Reschedule</button>
            <button type="button" class="btn btn-danger btn-sm" data-yt-del="${v.id}">Delete</button>
          </td>
        </tr>
      `;
    }).join("");

    tbody.querySelectorAll("[data-yt-live]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const videoId = btn.dataset.ytLive;
        if (!confirm(`Publish video ${videoId} PUBLIC right now?`)) return;
        const res = await fetch("/api/youtube/update-status", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ video_id: videoId, action: "go_live" }),
        });
        const data = await res.json();
        if (data.ok) {
          launchFireworks(5, "Video flipped to LIVE!");
        } else {
          showToast(`Go Live failed: ${data.error || "Unknown error"}`);
        }
        pollState();
      });
    });

    tbody.querySelectorAll("[data-yt-resched]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const videoId = btn.dataset.ytResched;
        const defaultPrompt = fmtUtcDateTime(new Date(Date.now() + 3600 * 1000)).replace(" UTC", "");
        const dt = prompt("Enter new UTC date-time (DD/MM/YY HH:MM:SS):", defaultPrompt);
        if (!dt) return;
        const res = await fetch("/api/youtube/update-status", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ video_id: videoId, action: "reschedule", publish_utc: dt.trim() }),
        });
        const data = await res.json();
        if (data.ok) {
          showToast(`Rescheduled ${videoId} to ${dt} UTC`);
        } else {
          showToast(`Reschedule failed: ${data.error || "Unknown error"}`);
        }
        pollState();
      });
    });

    tbody.querySelectorAll("[data-yt-del]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const videoId = btn.dataset.ytDel;
        if (!confirm(`Permanently delete YouTube video ${videoId}?`)) return;
        await fetch("/api/youtube/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ video_id: videoId }),
        });
        pollState();
      });
    });
  }

  function showPreviewMedia(url, mediaType, filename) {
    state.currentPreviewFile = filename;
    const stage = el("preview-stage");
    if (!stage) return;
    if (mediaType === "image") {
      stage.innerHTML = `<img src="${url}?t=${Date.now()}" alt="${filename}" />`;
    } else {
      stage.innerHTML = `<video src="${url}?t=${Date.now()}" controls></video>`;
    }
  }

  async function refreshInlineSeoScore() {
    const titleNode = el("meta-title");
    const descNode = el("meta-desc");
    const tagsNode = el("meta-tags");
    const badge = el("inline-seo-badge");
    const notesBox = el("inline-seo-notes");
    if (!titleNode || !descNode || !badge || !notesBox) return;

    const title = titleNode.value.trim();
    const description = descNode.value.trim();
    const tags = tagsNode ? tagsNode.value.trim() : "";

    if (!title && !description) {
      badge.textContent = "SEO --/100";
      notesBox.innerHTML = "";
      return;
    }
    try {
      const res = await fetch("/api/seo/score", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title,
          description,
          tags,
          content_type: state.contentType === "video" ? "video" : "short",
        }),
      });
      const data = await res.json();
      badge.textContent = `SEO ${data.score ?? 0}/100`;
      notesBox.innerHTML = (data.notes || [])
        .map((n) => `<div class="note-item">${n}</div>`)
        .join("");
    } catch (err) {
      console.error("Inline SEO check failed:", err);
    }
  }

  function scheduleInlineSeo() {
    clearTimeout(state.seoTimer);
    state.seoTimer = setTimeout(refreshInlineSeoScore, 250);
  }

  async function pollState() {
    try {
      const res = await fetch("/api/state");
      if (!res.ok) return;
      const data = await res.json();

      // Live YouTube Data API v3 Quota Pill
      const q = data.yt_quota;
      if (q && el("yt-quota-pill")) {
        el("yt-quota-pill").textContent = `API: ${q.used} / ${q.limit} (${q.pct}%)`;
        el("yt-quota-pill").classList.toggle("badge-red", q.pct >= 80);
      }

      // Live Dynamic 1 GB Storage Pill
      const st = data.storage;
      if (st && el("storage-pill")) {
        el("storage-pill").textContent = `Storage: ${st.total_used_mb} / ${st.total_budget_mb} MB (${st.pct}%)`;
        el("storage-pill").classList.toggle("badge-red", st.pct >= 85);
        if (el("storage-free-badge")) {
          el("storage-free-badge").textContent = `Free: ${st.free_mb} MB`;
        }
        const list = el("storage-dept-list");
        if (list) {
          list.innerHTML = (st.departments || []).map((d) => {
            const pct = Math.min(100, Math.round((d.used_mb / Math.max(1, d.allocated_mb)) * 100));
            const borrowNote = d.borrowed_mb > 0 ? ` (+${d.borrowed_mb} MB diverted)` : "";
            return `
              <div style="font-size: 12px;">
                <div style="display:flex; justify-content:space-between; margin-bottom:2px;">
                  <span><strong>${d.name}</strong></span>
                  <span class="mono muted">${d.used_mb} / ${d.allocated_mb} MB${borrowNote}</span>
                </div>
                <div style="width:100%; height:5px; background:rgba(255,255,255,0.12); border-radius:4px; overflow:hidden;">
                  <div style="width:${pct}%; height:100%; background:${pct >= 85 ? '#ff453a' : '#0a84ff'};"></div>
                </div>
              </div>
            `;
          }).join("");
        }
      }

      // Debug Mode Toggle
      const dbgBtn = el("btn-debug-toggle");
      if (dbgBtn) {
        dbgBtn.textContent = data.debug_mode ? "DEBUG: ON" : "DEBUG: OFF";
        dbgBtn.classList.toggle("badge-red", Boolean(data.debug_mode));
      }

      // X AI Live Status + Progress Bar
      const rl = data.rl_status;
      if (rl && el("rl-train-badge") && el("rl-train-note")) {
        const pct = Number(rl.progress_pct || 0);
        el("rl-train-badge").textContent = `X AI: ${String(rl.training_status || "idle").toUpperCase()} (${pct}%)`;
        if (el("rl-progress-bar")) el("rl-progress-bar").style.width = `${pct}%`;
        if (el("rl-current-job")) el("rl-current-job").textContent = `Job: ${rl.current_job || "Standing by"}`;
        const wKb = rl.weekly ? rl.weekly.size_kb : 0;
        const gKb = rl.golden ? rl.golden.size_kb : 0;
        const cpKb = rl.checkpoint_kb || 0;
        el("rl-train-note").textContent =
          `${rl.last_train_note || ""} | W:${wKb}KB G:${gKb}KB CP:${cpKb}KB | ${data.db_summary || ""}`;
      }

      // Trending / Avoid Recommendations
      const rec = data.recommendations;
      if (rec && el("rl-rec-do") && el("rl-rec-avoid")) {
        const doTxt = (rec.do_more || []).slice(0, 2).map((r) => r.pattern).join(" • ");
        const avTxt = (rec.avoid || []).slice(0, 1).map((r) => r.pattern).join(" • ");
        el("rl-rec-do").textContent = doTxt ? `Trending / Use: ${doTxt}` : "";
        el("rl-rec-avoid").textContent = avTxt ? `Avoid: ${avTxt}` : "";
      }

      const gpuBadge = el("gpu-badge");
      if (gpuBadge) gpuBadge.textContent = data.gpu || "RTX 3050 NVENC";

      const stats = data.stats || {};
      const subs = Number(stats.subscribers || 0);
      const views = Number(stats.views || 0);
      const vidCount = Number(stats.videos || 0);
      const videos = data.youtube_videos || [];

      const isInitialEmpty = subs === 0 && views === 0 && vidCount === 0 && videos.length === 0;
      if (isInitialEmpty) {
        if (state.lastKnownSubs === null) {
          if (el("stat-subs")) el("stat-subs").textContent = "Syncing...";
          if (el("stat-views")) el("stat-views").textContent = "Syncing...";
          if (el("stat-videos")) el("stat-videos").textContent = "Syncing...";
        }
        if (!state.initialRetryDone) {
          state.initialRetryDone = true;
          setTimeout(pollState, 1500);
        }
      } else {
        const likes = videos.reduce((acc, v) => acc + Number(v.likes || 0), 0);

        const subStep = subs <= 50 ? 5 : 10;
        if (crossedStep(state.lastKnownSubs, subs, subStep)) {
          launchFireworks(6, `Milestone: ${subs} Subscribers!`);
        } else if (state.lastKnownSubs !== null && subs > state.lastKnownSubs) {
          pulseEl("stat-subs");
        }
        state.lastKnownSubs = subs;

        const viewStep = views < 1000 ? 100 : views < 10000 ? 500 : 1000;
        if (crossedStep(state.lastKnownViews, views, viewStep)) {
          launchFireworks(5, `Milestone: ${views} Total Views!`);
        } else if (state.lastKnownViews !== null && views > state.lastKnownViews) {
          pulseEl("stat-views");
        }
        state.lastKnownViews = views;

        if (crossedStep(state.lastKnownLikes, likes, 25)) {
          launchFireworks(4, `Milestone: ${likes} Total Likes!`);
        }
        state.lastKnownLikes = likes;

        if (el("stat-subs")) el("stat-subs").textContent = `${subs} Subs`;
        if (el("stat-views")) el("stat-views").textContent = `${views} Views`;
        if (el("stat-videos")) el("stat-videos").textContent = `${vidCount} Videos`;

        const publicCount = videos.filter((v) => v.privacy === "public" && !v.is_scheduled).length;
        if (state.lastKnownPublicCount !== null && publicCount > state.lastKnownPublicCount) {
          launchFireworks(5, "A scheduled video is now live!");
        }
        state.lastKnownPublicCount = publicCount;
      }

      if (data.next_up && data.next_up.publish_at) {
        const pubMs = new Date(data.next_up.publish_at).getTime();
        if (pubMs > Date.now()) {
          if (el("next-up-title")) el("next-up-title").textContent = data.next_up.title || "Scheduled Video";
          state.nextUpIso = data.next_up.publish_at;
          if (el("next-up-time")) el("next-up-time").textContent = fmtUtcDateTime(state.nextUpIso);
        } else {
          state.nextUpIso = null;
          triggerQuickSync();
        }
      } else if (!isInitialEmpty) {
        if (el("next-up-title")) el("next-up-title").textContent = "No upcoming scheduled video";
        if (el("next-up-time")) el("next-up-time").textContent = "--";
        state.nextUpIso = null;
      }

      const team = data.team || [];
      renderTeam(team);
      renderModules(data.modules || []);

      const renderBot = team.find((b) => b.name === "RenderBot");
      const uploadBot = team.find((b) => b.name === "UploadBot");
      if (renderBot && el("op-render-badge") && el("op-render-text")) {
        el("op-render-badge").textContent = `RENDER: ${renderBot.status.toUpperCase()}`;
        el("op-render-text").textContent = `${renderBot.last_action} (Q:${renderBot.queue})`;
      }
      if (uploadBot && el("op-upload-badge") && el("op-upload-text")) {
        el("op-upload-badge").textContent = `UPLOAD: ${uploadBot.status.toUpperCase()}`;
        el("op-upload-text").textContent = `${uploadBot.last_action} (Q:${uploadBot.queue})`;
      }

      renderLogs(data.logs || []);
      renderRendersGrid(data.renders || []);
      renderYoutubeTable(videos, data.last_sync_utc);

      const lp = data.last_preview;
      if (lp && lp.filename !== state.lastPreviewRenderedKey) {
        state.lastPreviewRenderedKey = lp.filename;
        showPreviewMedia(lp.url, lp.media_type, lp.filename);
        if (el("meta-title")) el("meta-title").value = lp.title || "";
        if (el("meta-desc")) el("meta-desc").value = lp.description || "";
        if (el("meta-tags")) el("meta-tags").value = (lp.tags || []).join(", ");
        if (el("inline-seo-badge")) el("inline-seo-badge").textContent = `SEO ${lp.seo_score ?? "--"}/100`;
        if (el("inline-seo-notes")) {
          el("inline-seo-notes").innerHTML = (lp.notes || [])
            .map((n) => `<div class="note-item">${n}</div>`)
            .join("");
        }
      }
    } catch (err) {
      console.error("Silent poll failed:", err);
    }
  }

  async function bootstrap() {
    try {
      const res = await fetch("/api/bootstrap");
      const data = await res.json();
      state.surahs = data.surahs || [];

      if (el("input-surah")) {
        el("input-surah").innerHTML = state.surahs
          .map((s) => `<option value="${s.number}">${s.number}. ${s.name}</option>`)
          .join("");
      }
      if (el("input-voice")) {
        el("input-voice").innerHTML = (data.voices || [])
          .map((v) => `<option value="${v.id}">${v.label}</option>`)
          .join("");
      }
      if (el("input-reciter")) {
        el("input-reciter").innerHTML = (data.reciters || [])
          .map((r) => `<option value="${r.id}">${r.label}</option>`)
          .join("");
      }
      if (el("gpu-badge")) el("gpu-badge").textContent = data.gpu || "RTX 3050 NVENC";
    } catch (err) {
      console.error("Bootstrap error:", err);
    }
    setDefaultStartUtc();
    updateRangeHint();
    pollState();
  }

  function initEvents() {
    initTabs();
    window.addEventListener("resize", resizeFw);

    const storagePill = el("storage-pill");
    const storageDropdown = el("storage-dropdown");
    if (storagePill && storageDropdown) {
      storagePill.addEventListener("click", (ev) => {
        ev.stopPropagation();
        storageDropdown.classList.toggle("hidden");
      });
      document.addEventListener("click", (ev) => {
        if (!ev.target.closest("#storage-dropdown") && !ev.target.closest("#storage-pill")) {
          storageDropdown.classList.add("hidden");
        }
      });
    }

    const dbgBtn = el("btn-debug-toggle");
    if (dbgBtn) {
      dbgBtn.addEventListener("click", async () => {
        const isOn = dbgBtn.textContent.includes("OFF");
        const res = await fetch("/api/debug/toggle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: isOn }),
        });
        const d = await res.json();
        showToast(d.debug_mode ? "Debug ON — nothing saved to DB/RL" : "Debug OFF — live saving enabled");
        pollState();
      });
    }

    const trainBtn = el("btn-train-now");
    if (trainBtn) {
      trainBtn.addEventListener("click", async () => {
        if (el("rl-train-badge")) el("rl-train-badge").textContent = "X AI: TRAINING (0%)";
        if (el("rl-progress-bar")) el("rl-progress-bar").style.width = "5%";
        if (el("rl-current-job")) el("rl-current-job").textContent = "Job: Starting background trainer...";
        try {
          const res = await fetch("/api/rl/train-now", { method: "POST" });
          const d = await res.json();
          if (d.ok) {
            showToast("X AI training started — watching live progress...");
            const fastPoll = setInterval(async () => {
              await pollState();
              const badgeTxt = el("rl-train-badge") ? el("rl-train-badge").textContent : "";
              if (badgeTxt.includes("100%") || badgeTxt.includes("TRAINED") || badgeTxt.includes("IDLE")) {
                clearInterval(fastPoll);
              }
            }, 500);
            setTimeout(() => clearInterval(fastPoll), 90000);
          }
        } catch (err) {
          showToast(`Train failed: ${err}`);
        }
      });
    }

    document.addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        if (el("trie-search")) el("trie-search").focus();
      } else if (ev.key === "Escape") {
        if (el("search-results")) el("search-results").classList.add("hidden");
        if (el("storage-dropdown")) el("storage-dropdown").classList.add("hidden");
      }
    });

    const testFw = el("btn-test-fireworks");
    if (testFw) {
      testFw.addEventListener("click", () => launchFireworks(5, "Fireworks test active!"));
    }

    const askBtn = el("btn-ask-assistant");
    if (askBtn) {
      askBtn.addEventListener("click", async () => {
        const q = el("assistant-input") ? el("assistant-input").value.trim() : "";
        if (el("assistant-reply")) el("assistant-reply").textContent = "Querying Duck.ai with live studio state...";
        const res = await fetch("/api/assistant/ask", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question: q }),
        });
        const data = await res.json();
        if (el("assistant-reply")) el("assistant-reply").textContent = data.reply || "No answer returned.";
      });
    }

    const assistantInput = el("assistant-input");
    if (assistantInput && askBtn) {
      assistantInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" && !ev.ctrlKey && !ev.metaKey && !ev.shiftKey) {
          ev.preventDefault();
          askBtn.click();
        } else if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) {
          ev.preventDefault();
          const start = assistantInput.selectionStart;
          const end = assistantInput.selectionEnd;
          const val = assistantInput.value;
          assistantInput.value = val.slice(0, start) + "\n" + val.slice(end);
          assistantInput.selectionStart = assistantInput.selectionEnd = start + 1;
        }
      });
    }

    const goldenBtn = el("btn-restore-golden");
    if (goldenBtn) {
      goldenBtn.addEventListener("click", async () => {
        await fetch("/api/rl/restore-golden", { method: "POST" });
        if (el("assistant-reply")) el("assistant-reply").textContent = "Weekly RL Model restored from Golden Backup.";
      });
    }

    ["stat-subs", "stat-views", "stat-videos"].forEach((id) => {
      const node = el(id);
      if (node) node.addEventListener("click", () => switchTab("youtube"));
    });

    document.querySelectorAll("[data-gen-mode]").forEach((btn) => {
      btn.addEventListener("click", () => applyGenerationMode(btn.dataset.genMode));
    });

    document.querySelectorAll("[data-type]").forEach((btn) => {
      btn.addEventListener("click", () => applyContentTypePreset(btn.dataset.type));
    });

    ["input-surah", "input-start-ayah", "input-count"].forEach((id) => {
      const node = el(id);
      if (node) {
        node.addEventListener("input", updateRangeHint);
        node.addEventListener("change", updateRangeHint);
      }
    });

    ["input-upload-mode", "input-auto-upload"].forEach((id) => {
      const node = el(id);
      if (node) node.addEventListener("change", syncDynamicControls);
    });

    ["meta-title", "meta-desc", "meta-tags"].forEach((id) => {
      const node = el(id);
      if (node) node.addEventListener("input", scheduleInlineSeo);
    });

    const startBtn = el("btn-start-batch");
    if (startBtn) {
      startBtn.addEventListener("click", async () => {
        const fb = el("batch-feedback");
        if (fb) fb.textContent = "Queueing batch...";
        const isAuto = state.generationMode === "auto";
        const payload = {
          generation_mode: state.generationMode,
          content_type: state.contentType,
          surah: isAuto ? 1 : (parseInt(el("input-surah").value, 10) || 1),
          start_ayah: isAuto ? 1 : (parseInt(el("input-start-ayah").value, 10) || 1),
          count: isAuto ? 1 : Math.max(1, Math.min(50, parseInt(el("input-count").value, 10) || 1)),
          duration: Math.max(10, parseInt(el("input-duration").value, 10) || 15),
          strict_duration: el("input-strict-duration").checked,
          width: parseInt(el("input-width").value, 10) || 1080,
          height: parseInt(el("input-height").value, 10) || 1920,
          reciter: el("input-reciter").value,
          voice: el("input-voice").value,
          upload_mode: el("input-upload-mode").value,
          gap_minutes: parseInt(el("input-gap").value, 10) || 60,
          start_ist: el("input-start-utc").value,
          custom_title: isAuto ? "" : el("input-custom-title").value.trim(),
          auto_upload: el("input-auto-upload").checked,
        };
        const res = await fetch("/api/render/batch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (fb) {
          if (data.ok) {
            const reasonTxt = data.picked_reason ? ` — X AI picked: ${data.picked_reason}` : "";
            fb.textContent = `Queued ${data.queued} item(s) starting at ${data.first_ref}${reasonTxt}.`;
          } else {
            fb.textContent = `Error: ${data.error || "Batch failed"}`;
          }
        }
        pollState();
      });
    }

    const uploadPrevBtn = el("btn-upload-preview");
    if (uploadPrevBtn) {
      uploadPrevBtn.addEventListener("click", async () => {
        const fb = el("batch-feedback");
        if (!state.currentPreviewFile) {
          if (fb) fb.textContent = "No preview file selected.";
          return;
        }
        const res = await fetch("/api/youtube/upload-local", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            filename: state.currentPreviewFile,
            title: el("meta-title").value.trim(),
            description: el("meta-desc").value.trim(),
            tags: el("meta-tags").value.trim(),
            mode: el("input-upload-mode").value,
            start_utc: el("input-start-utc").value,
          }),
        });
        const data = await res.json();
        if (data.ok) {
          if (el("meta-title")) el("meta-title").value = data.signed_title || el("meta-title").value;
          if (fb) fb.textContent = `Queued upload: ${data.queued} (signature verified: #islamify-ai)`;
        } else {
          if (fb) fb.textContent = `Error: ${data.error}`;
        }
        pollState();
      });
    }

    const delAllBtn = el("btn-delete-all-renders");
    if (delAllBtn) {
      delAllBtn.addEventListener("click", async () => {
        if (!confirm("Delete all local rendered files in outputs/?")) return;
        await fetch("/api/renders/delete-all", { method: "POST" });
        pollState();
      });
    }

    const searchInput = el("trie-search");
    const dropdown = el("search-results");
    if (searchInput && dropdown) {
      searchInput.addEventListener("input", async () => {
        const q = searchInput.value.trim();
        if (!q) {
          dropdown.classList.add("hidden");
          dropdown.innerHTML = "";
          return;
        }
        const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
        const data = await res.json();
        const items = data.results || [];
        if (!items.length) {
          dropdown.innerHTML = `<div class="search-item muted">No matching renders or YouTube videos.</div>`;
        } else {
          dropdown.innerHTML = items.map((it) => `
            <div class="search-item" data-url="${it.url}" data-source="${it.source}" data-id="${it.id}">
              <span>${it.title}</span>
              <span class="badge ${it.source === "youtube" ? "badge-red" : "badge-blue"}">${it.source}</span>
            </div>
          `).join("");
          dropdown.querySelectorAll(".search-item[data-url]").forEach((row) => {
            row.addEventListener("click", () => {
              if (row.dataset.source === "youtube") {
                window.open(row.dataset.url, "_blank", "noreferrer");
              } else {
                const isImg = row.dataset.id.toLowerCase().endsWith(".png");
                showPreviewMedia(row.dataset.url, isImg ? "image" : "video", row.dataset.id);
                switchTab("batch");
              }
              dropdown.classList.add("hidden");
            });
          });
        }
        dropdown.classList.remove("hidden");
      });

      document.addEventListener("click", (ev) => {
        if (!ev.target.closest(".search-wrap")) {
          dropdown.classList.add("hidden");
        }
      });
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    initEvents();
    bootstrap();
    fmtUtcClock();
    setInterval(() => {
      fmtUtcClock();
      updateCountdown();
    }, 1000);
    setInterval(pollState, 4000);
  });
})();