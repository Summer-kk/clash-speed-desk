/**
 * Clash 带宽测速 - 现代磨砂前端控制脚本
 * 对接本地 HTTP + SSE 服务（02_src/s02_server/__init__.py）
 */
(function () {
  "use strict";

  const THEME_STORAGE_KEY = "clash_speed_theme";

  const PHASE_TEXT_MAP = {
    idle: "空闲就绪",
    starting: "正在启动隔离核心",
    pinging: "正在并发初筛可用性",
    benchmarking: "正在测试真实下载带宽",
    stopping: "正在安全停止核心",
    completed: "测速已完成",
    cancelled: "测速已中止",
    error: "测速出现异常",
  };

  const dom = {
    html: document.documentElement,
    envBadge: document.getElementById("env-badge"),
    hyperIsland: document.getElementById("status-capsule"),
    islandLabel: document.getElementById("island-label"),
    islandPercent: document.getElementById("island-percent"),
    islandProgressFill: document.getElementById("island-progress-fill"),
    btnRefreshEnv: document.getElementById("btn-refresh-env"),
    btnTheme: document.getElementById("btn-theme"),
    themeLabel: document.getElementById("theme-label"),
    alertBanner: document.getElementById("alert-banner"),
    alertText: document.getElementById("alert-text"),
    btnAlertClose: document.getElementById("btn-alert-close"),
    liveNodePill: document.getElementById("live-node-pill"),
    liveSpeedMbs: document.getElementById("live-speed-mbs"),
    liveSpeedMbps: document.getElementById("live-speed-mbps"),
    livePhaseText: document.getElementById("live-phase-text"),
    liveTtfb: document.getElementById("live-ttfb"),
    liveBytes: document.getElementById("live-bytes"),
    liveProgress: document.getElementById("live-progress"),
    chartPeak: document.getElementById("chart-peak"),
    speedChart: document.getElementById("speed-chart"),
    btnPrimary: document.getElementById("btn-primary"),
    btnPrimaryText: document.getElementById("btn-primary-text"),
    btnExport: document.getElementById("btn-export"),
    btnReset: document.getElementById("btn-reset"),
    segSourceType: document.getElementById("seg-source-type"),
    panelSourceYaml: document.getElementById("panel-source-yaml"),
    panelSourceUrl: document.getElementById("panel-source-url"),
    yamlDropZone: document.getElementById("yaml-drop-zone"),
    yamlDropText: document.getElementById("yaml-drop-text"),
    btnPickYaml: document.getElementById("btn-pick-yaml"),
    inputYamlFile: document.getElementById("input-yaml-file"),
    inputSubUrl: document.getElementById("input-sub-url"),
    btnLoadUrl: document.getElementById("btn-load-url"),
    inputFilter: document.getElementById("input-filter"),
    btnClearFilter: document.getElementById("btn-clear-filter"),
    segSize: document.getElementById("seg-size"),
    segTimeout: document.getElementById("seg-timeout"),
    segTop: document.getElementById("seg-top"),
    toggleSkipPing: document.getElementById("toggle-skip-ping"),
    toggleStrictEgress: document.getElementById("toggle-strict-egress"),
    statBestName: document.getElementById("stat-best-name"),
    statBestSpeed: document.getElementById("stat-best-speed"),
    statAliveRatio: document.getElementById("stat-alive-ratio"),
    statTotalNodes: document.getElementById("stat-total-nodes"),
    statSuccessCount: document.getElementById("stat-success-count"),
    statFailedCount: document.getElementById("stat-failed-count"),
    statAvgMbs: document.getElementById("stat-avg-mbs"),
    statAvgMbps: document.getElementById("stat-avg-mbps"),
    rankingCount: document.getElementById("ranking-count"),
    segStatusFilter: document.getElementById("seg-status-filter"),
    segSortBy: document.getElementById("seg-sort-by"),
    rankingTbody: document.getElementById("ranking-tbody"),
    emptyState: document.getElementById("empty-state"),
    emptyTitle: document.getElementById("empty-title"),
    emptyDesc: document.getElementById("empty-desc"),
    toastStack: document.getElementById("toast-stack"),
  };

  const appState = {
    env: null,
    serverState: null,
    pendingAction: false,
    statusFilter: "all",
    sortBy: "speed",
    params: {
      filter: "",
      size_mb: 5,
      timeout_sec: 6,
      top_n: 0,
      skip_ping: false,
      strict_egress: false,
    },
    eventSource: null,
    reconnectTimer: null,
    filterResetTimer: null,
  };

  /**
   * 实时带宽平滑波形绘制器（支持高 DPI 缩放）
   */
  class SpeedChart {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.samples = [];
      this.maxSamples = 48;
      this.peak = 0;

      if (typeof ResizeObserver !== "undefined") {
        this.observer = new ResizeObserver(() => this.draw());
        this.observer.observe(this.canvas);
      }
      this.draw();
    }

    push(value) {
      const numeric = Number(value) || 0;
      this.samples.push(numeric);
      if (this.samples.length > this.maxSamples) {
        this.samples.shift();
      }
      if (numeric > this.peak) {
        this.peak = numeric;
      }
      dom.chartPeak.textContent = `峰值 ${this.peak.toFixed(2)} MiB/s`;
      this.draw();
    }

    reset() {
      this.samples = [];
      this.peak = 0;
      dom.chartPeak.textContent = "峰值 0.00 MiB/s";
      this.draw();
    }

    draw() {
      const rect = this.canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) {
        return;
      }

      const dpr = Math.max(window.devicePixelRatio || 1, 1);
      const width = Math.round(rect.width * dpr);
      const height = Math.round(rect.height * dpr);
      if (this.canvas.width !== width || this.canvas.height !== height) {
        this.canvas.width = width;
        this.canvas.height = height;
      }

      const ctx = this.ctx;
      ctx.save();
      ctx.scale(dpr, dpr);
      ctx.clearRect(0, 0, rect.width, rect.height);

      const styles = getComputedStyle(document.documentElement);
      const gridColor = styles.getPropertyValue("--chart-grid").trim() || "rgba(0,0,0,0.06)";
      const lineColor = styles.getPropertyValue("--chart-line").trim() || "#0D6EFF";
      const fillTop = styles.getPropertyValue("--chart-fill-top").trim() || "rgba(13,110,255,0.28)";
      const fillBottom = styles.getPropertyValue("--chart-fill-bottom").trim() || "rgba(13,110,255,0.01)";

      const padX = 6;
      const padTop = 10;
      const padBottom = 8;
      const plotW = Math.max(rect.width - padX * 2, 10);
      const plotH = Math.max(rect.height - padTop - padBottom, 10);

      // 参考水平网格线
      ctx.strokeStyle = gridColor;
      ctx.lineWidth = 1;
      for (let i = 0; i <= 2; i++) {
        const y = padTop + (plotH * i) / 2;
        ctx.beginPath();
        ctx.moveTo(padX, y);
        ctx.lineTo(padX + plotW, y);
        ctx.stroke();
      }

      if (this.samples.length === 0) {
        ctx.restore();
        return;
      }

      const pointsData = this.samples.length === 1 ? [this.samples[0], this.samples[0]] : this.samples;
      const maxVal = Math.max(this.peak * 1.15, 2);
      const stepX = plotW / Math.max(pointsData.length - 1, 1);

      const coords = pointsData.map((val, idx) => ({
        x: padX + idx * stepX,
        y: padTop + plotH - Math.min(val / maxVal, 1) * plotH,
      }));

      // 绘制渐变面积
      ctx.beginPath();
      ctx.moveTo(coords[0].x, padTop + plotH);
      ctx.lineTo(coords[0].x, coords[0].y);
      for (let i = 1; i < coords.length; i++) {
        const prev = coords[i - 1];
        const curr = coords[i];
        const midX = (prev.x + curr.x) / 2;
        ctx.quadraticCurveTo(prev.x, prev.y, midX, (prev.y + curr.y) / 2);
      }
      const last = coords[coords.length - 1];
      ctx.lineTo(last.x, last.y);
      ctx.lineTo(last.x, padTop + plotH);
      ctx.closePath();

      const grad = ctx.createLinearGradient(0, padTop, 0, padTop + plotH);
      grad.addColorStop(0, fillTop);
      grad.addColorStop(1, fillBottom);
      ctx.fillStyle = grad;
      ctx.fill();

      // 绘制平滑速率折线
      ctx.beginPath();
      ctx.moveTo(coords[0].x, coords[0].y);
      for (let i = 1; i < coords.length; i++) {
        const prev = coords[i - 1];
        const curr = coords[i];
        const midX = (prev.x + curr.x) / 2;
        ctx.quadraticCurveTo(prev.x, prev.y, midX, (prev.y + curr.y) / 2);
      }
      ctx.lineTo(last.x, last.y);
      ctx.strokeStyle = lineColor;
      ctx.lineWidth = 2.4;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.stroke();

      // 领航脉冲亮点
      ctx.beginPath();
      ctx.arc(last.x, last.y, 4, 0, Math.PI * 2);
      ctx.fillStyle = lineColor;
      ctx.fill();

      ctx.restore();
    }
  }

  const chart = new SpeedChart(dom.speedChart);

  function escapeHtml(text) {
    return String(text ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message) {
    const item = document.createElement("div");
    item.className = "toast-item";
    item.textContent = message;
    dom.toastStack.appendChild(item);
    setTimeout(() => {
      item.remove();
    }, 3400);
  }

  function showAlert(message) {
    if (!message) {
      dom.alertBanner.classList.add("hidden");
      dom.alertText.textContent = "";
      return;
    }
    dom.alertText.textContent = message;
    dom.alertBanner.classList.remove("hidden");
  }

  function applyTheme(theme) {
    const normalized = theme === "dark" ? "dark" : "light";
    dom.html.setAttribute("data-theme", normalized);
    dom.themeLabel.textContent = normalized === "dark" ? "浅色" : "深色";
    try {
      localStorage.setItem(THEME_STORAGE_KEY, normalized);
    } catch (_err) {
      // 忽略本地存储受限场景
    }
    chart.draw();
  }

  function initTheme() {
    let saved = null;
    try {
      saved = localStorage.getItem(THEME_STORAGE_KEY);
    } catch (_err) {
      saved = null;
    }
    if (saved === "light" || saved === "dark") {
      applyTheme(saved);
      return;
    }
    const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(prefersDark ? "dark" : "light");
  }

  async function apiRequest(url, options = {}) {
    const resp = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const errMsg = data.error || `请求失败 (${resp.status})`;
      throw Object.assign(new Error(errMsg), { code: data.code });
    }
    return data;
  }

  function renderEnvironment(env) {
    appState.env = env;
    if (env && env.source_type) {
      setSegmentedActive(dom.segSourceType, env.source_type);
      dom.panelSourceYaml.classList.toggle("hidden", env.source_type !== "yaml");
      dom.panelSourceUrl.classList.toggle("hidden", env.source_type !== "url");
    }

    if (!env || !env.ok) {
      const hasNodes = env && Number(env.total_nodes || 0) > 0;
      dom.envBadge.textContent = hasNodes
        ? `${env.source_label || "配置已加载"} · 缺少 Mihomo 核心`
        : "未就绪 · 请导入 YAML / 订阅或检查 Verge";
      if (env && env.error) {
        showAlert(env.error);
      }
      dom.statTotalNodes.textContent = `配置总节点 ${env ? env.total_nodes || 0 : 0}`;
      renderRankingTable(appState.serverState);
      return;
    }

    showAlert("");
    const sourceTag = env.source_label || "Clash Verge";
    dom.envBadge.textContent = `${sourceTag} · 共 ${env.total_nodes} 个节点`;
    dom.statTotalNodes.textContent = `配置总节点 ${env.total_nodes}`;
    if (!appState.serverState || !appState.serverState.running) {
      renderRankingTable(appState.serverState);
    }
  }

  function setSegmentedActive(container, value) {
    const buttons = container.querySelectorAll(".seg-btn");
    for (const btn of buttons) {
      btn.classList.toggle("active", String(btn.dataset.value) === String(value));
    }
  }

  function syncControlsDisabled(running) {
    const disabled = Boolean(running);
    dom.inputFilter.disabled = disabled;
    dom.btnClearFilter.disabled = disabled;
    dom.toggleSkipPing.disabled = disabled;
    dom.toggleStrictEgress.disabled = disabled;
    dom.btnRefreshEnv.disabled = disabled;
    dom.btnPickYaml.disabled = disabled;
    dom.inputSubUrl.disabled = disabled;
    dom.btnLoadUrl.disabled = disabled;

    for (const group of [dom.segSourceType, dom.segSize, dom.segTimeout, dom.segTop]) {
      const buttons = group.querySelectorAll(".seg-btn");
      for (const btn of buttons) {
        btn.disabled = disabled;
      }
    }
  }

  function updateIslandAndButtons(state) {
    const phase = state.phase || "idle";
    const running = Boolean(state.running);
    const pct = Number((state.progress && state.progress.percent) || 0);

    dom.hyperIsland.setAttribute("data-phase", phase);
    const expanded = running || phase === "completed" || phase === "cancelled" || phase === "error";
    dom.hyperIsland.classList.toggle("is-expanded", expanded);

    if (phase === "idle" && appState.env && appState.env.ok) {
      dom.islandLabel.textContent = `就绪 · 共 ${appState.env.total_nodes} 个节点`;
    } else {
      dom.islandLabel.textContent = state.message || PHASE_TEXT_MAP[phase] || "就绪";
    }

    dom.islandPercent.textContent = `${pct.toFixed(0)}%`;
    dom.islandProgressFill.style.width = `${Math.max(0, Math.min(100, pct))}%`;

    // 主按钮防连点与状态联动
    dom.btnPrimary.disabled = appState.pendingAction || phase === "stopping";
    dom.btnPrimary.classList.toggle("is-stop", running);
    if (phase === "stopping") {
      dom.btnPrimaryText.textContent = "正在停止...";
    } else if (running) {
      dom.btnPrimaryText.textContent = "停止测速";
    } else {
      dom.btnPrimaryText.textContent = "开始测速";
    }

    const hasResults = Array.isArray(state.results) && state.results.length > 0;
    dom.btnExport.disabled = running || !hasResults;
    dom.btnReset.disabled = running || !hasResults;

    syncControlsDisabled(running);
  }

  function updateLiveTelemetry(state) {
    const phase = state.phase || "idle";
    const live = state.live_speed || {};
    const progress = state.progress || { current: 0, total: 0 };

    dom.livePhaseText.textContent = PHASE_TEXT_MAP[phase] || phase;
    dom.liveNodePill.textContent = state.current_node || (state.running ? "准备中" : "等待开始");
    dom.liveProgress.textContent = `${progress.current || 0} / ${progress.total || 0}`;

    const mbs = Number(live.speed_mb_s || 0);
    const mbps = Number(live.speed_mbps || 0);
    const ttfb = Number(live.ttfb_ms || 0);
    const downMb = Number(live.downloaded_bytes || 0) / (1024 * 1024);
    const totalMb = Number(live.total_bytes || 0) / (1024 * 1024);

    dom.liveSpeedMbs.textContent = mbs.toFixed(2);
    dom.liveSpeedMbps.textContent = `${mbps.toFixed(2)} Mbps`;
    dom.liveTtfb.textContent = ttfb > 0 ? `${ttfb} ms` : "-- ms";
    dom.liveBytes.textContent = `${downMb.toFixed(1)} / ${totalMb.toFixed(1)} MiB`;
  }

  function updateSummaryStats(state) {
    const summary = state.summary || {};
    const results = state.results || [];
    const totalConfigNodes = (appState.env && appState.env.total_nodes) || summary.total || 0;
    const matched = summary.matched || 0;
    const alive = summary.alive || 0;

    dom.statAliveRatio.textContent = `${alive} / ${matched}`;
    dom.statTotalNodes.textContent = `配置总节点 ${totalConfigNodes}`;
    dom.statSuccessCount.textContent = String(summary.success || 0);
    dom.statFailedCount.textContent = `短样本 ${summary.short_samples || 0} · 异常或超时 ${summary.failed || 0}`;

    const best = summary.best_node;
    if (best) {
      dom.statBestName.textContent = best.name;
      dom.statBestSpeed.textContent = `${Number(best.speed_mb_s || 0).toFixed(2)} MiB/s (${Number(best.speed_mbps || 0).toFixed(2)} Mbps)`;
    } else {
      dom.statBestName.textContent = "--";
      dom.statBestSpeed.textContent = "等待测速结果";
    }

    const okNodes = results.filter((item) => item.status === "SUCCESS");
    if (okNodes.length > 0) {
      const avgMbs = okNodes.reduce((acc, item) => acc + Number(item.speed_mb_s || 0), 0) / okNodes.length;
      dom.statAvgMbs.textContent = `${avgMbs.toFixed(2)} MiB/s`;
      const avgMbps = okNodes.reduce((acc, item) => acc + Number(item.speed_mbps || 0), 0) / okNodes.length;
      dom.statAvgMbps.textContent = `${avgMbps.toFixed(2)} Mbps`;
    } else {
      dom.statAvgMbs.textContent = "0.00 MiB/s";
      dom.statAvgMbps.textContent = "0.00 Mbps";
    }
  }

  function sortAndFilterResults(rawResults) {
    const list = Array.isArray(rawResults) ? rawResults.slice() : [];
    const filtered = list.filter((item) => {
      const isOk = item.status === "SUCCESS";
      if (appState.statusFilter === "success") {
        return isOk;
      }
      if (appState.statusFilter === "other") {
        return !isOk;
      }
      return true;
    });

    const priority = { SUCCESS: 2, SHORT_SAMPLE: 1 };
    filtered.sort((a, b) => {
      const rankDifference = (priority[b.status] || 0) - (priority[a.status] || 0);
      if (rankDifference) {
        return rankDifference;
      }
      if (appState.sortBy === "delay") {
        const da = typeof a.delay_ms === "number" ? a.delay_ms : 1e9;
        const db = typeof b.delay_ms === "number" ? b.delay_ms : 1e9;
        return da - db;
      }
      if (appState.sortBy === "ttfb") {
        const ta = a.ttfb_ms > 0 ? a.ttfb_ms : 1e9;
        const tb = b.ttfb_ms > 0 ? b.ttfb_ms : 1e9;
        return ta - tb;
      }
      return Number(b.speed_mb_s || 0) - Number(a.speed_mb_s || 0);
    });

    return filtered;
  }

  function renderRankingTable(state) {
    const rawResults = (state && state.results) || [];
    const rows = sortAndFilterResults(rawResults);
    dom.rankingCount.textContent = `${rows.length} 项`;

    if (rawResults.length === 0) {
      appState.rankingRows = new Map();
      if (state && state.running) {
        dom.rankingTbody.innerHTML = "";
        dom.emptyState.classList.remove("hidden");
        dom.emptyTitle.textContent = "测速正在进行中";
        dom.emptyDesc.textContent = state.message || "正在并发检测节点可用性，结果将实时呈现在此处。";
        return;
      }

      const previewNodes =
        appState.env && appState.env.ok && Array.isArray(appState.env.nodes)
          ? appState.env.nodes
          : [];

      if (previewNodes.length > 0) {
        dom.emptyState.classList.add("hidden");
        dom.rankingCount.textContent = `共 ${previewNodes.length} 项`;
        dom.rankingTbody.innerHTML = previewNodes
          .map(
            (item, idx) => `
              <tr>
                <td class="col-rank"><span class="rank-badge">${idx + 1}</span></td>
                <td class="node-name-cell">${escapeHtml(item.name || "Unknown")}</td>
                <td><span class="proto-pill">${escapeHtml(item.type || "unknown")}</span></td>
                <td>--</td>
                <td>--</td>
                <td><span class="speed-cell-sub">待测速</span></td>
                <td><span class="status-pill skip">待测</span></td>
              </tr>
            `
          )
          .join("");
        return;
      }

      dom.rankingTbody.innerHTML = "";
      dom.emptyState.classList.remove("hidden");
      dom.emptyTitle.textContent = "尚未开始测速";
      dom.emptyDesc.textContent = "点击「开始测速」，将在独立沙盒端口启动测试核心，不影响当前日常上网。";
      return;
    }

    dom.emptyState.classList.add("hidden");
    const maxSpeed = rawResults.reduce(
      (max, item) => Math.max(max, item.status === "SUCCESS" ? Number(item.speed_mb_s || 0) : 0),
      0.01
    );

    const previous = appState.rankingRows || new Map();
    const next = new Map();
    rows.forEach((item, idx) => {
      const existing = previous.get(item.name);
      const row = existing && existing.item === item ? existing.row : createRankingRow(item);
      const rank = idx + 1;
      const badge = row.querySelector(".rank-badge");
      const rankText = String(rank);
      if (badge.textContent !== rankText) badge.textContent = rankText;
      const rankCls = rank <= 3 && item.status === "SUCCESS" ? " top-" + rank : "";
      if (badge.className !== "rank-badge" + rankCls) badge.className = "rank-badge" + rankCls;
      const speed = Number(item.speed_mb_s || 0);
      const width = item.status === "SUCCESS" ? Math.max(2, Math.min(100, (speed / maxSpeed) * 100)) : 0;
      const bar = row.querySelector(".speed-bar-fill");
      if (bar.style.width !== width.toFixed(1) + "%") bar.style.width = width.toFixed(1) + "%";
      if (dom.rankingTbody.children[idx] !== row) {
        dom.rankingTbody.insertBefore(row, dom.rankingTbody.children[idx] || null);
      }
      next.set(item.name, { item, row });
    });
    while (dom.rankingTbody.children.length > rows.length) {
      dom.rankingTbody.lastElementChild.remove();
    }
    appState.rankingRows = next;
  }

  function createRankingRow(item) {
      const delayText = typeof item.delay_ms === "number" ? `${item.delay_ms} ms` : "--";
      const shortSample = item.status === "SHORT_SAMPLE";
      const hasSample = item.status === "SUCCESS" || shortSample;
      const ttfbText = item.ttfb_ms > 0 && hasSample ? `${item.ttfb_ms} ms` : "--";
      const mbs = Number(item.speed_mb_s || 0);
      const mbps = Number(item.speed_mbps || 0);
      const sampleDetails = shortSample
        ? `<span class="speed-cell-sub">${Number(item.downloaded_bytes).toLocaleString()} B · ${Number(item.duration_s).toFixed(3)} s</span>`
        : "";

      let statusCls = "err";
      const statusText = {
        SWITCH_FAILED: "切换失败", PATH_BLOCKED: "出站未验证", INVALID_RESPONSE: "响应无效",
        SHORT_SAMPLE: "短样本", TIMEOUT: "超时",
      };
      let statusLabel = statusText[item.status] || item.status || "未知";
      if (item.status === "SUCCESS") {
        statusCls = "ok";
        statusLabel = "正常";
      } else if (shortSample || String(item.status || "").includes("已略过")) {
        statusCls = "skip";
      }

      const table = document.createElement("tbody");
      table.innerHTML = `
        <tr>
          <td class="col-rank"><span class="rank-badge"></span></td>
          <td class="node-name-cell">${escapeHtml(item.name || "Unknown")}</td>
          <td><span class="proto-pill">${escapeHtml(item.type || "unknown")}</span></td>
          <td>${escapeHtml(delayText)}</td>
          <td>${escapeHtml(ttfbText)}</td>
          <td>
            <div class="speed-cell-wrap">
              <div class="speed-cell-nums">
                <span class="speed-cell-main">${hasSample ? mbs.toFixed(2) + " MiB/s" : "--"}</span>
                <span class="speed-cell-sub">${hasSample ? mbps.toFixed(2) + " Mbps" : "--"}</span>
                ${sampleDetails}
              </div>
              <div class="speed-bar-track">
                <div class="speed-bar-fill"></div>
              </div>
            </div>
          </td>
          <td><span class="status-pill ${statusCls}" title="${escapeHtml(item.reason || statusLabel)}">${escapeHtml(statusLabel)}</span></td>
        </tr>
      `;
      return table.firstElementChild;
  }

  function currentEvent(payload) {
    const state = appState.serverState;
    if (!state || payload.run_id !== state.run_id || payload.revision <= state.revision) return false;
    state.revision = payload.revision;
    return true;
  }

  function applyFullState(state) {
    if (appState.serverState && state.revision < appState.serverState.revision) return;
    appState.serverState = state;
    updateIslandAndButtons(state);
    updateLiveTelemetry(state);
    updateSummaryStats(state);
    renderRankingTable(state);
    if (state.error) {
      showAlert(state.error);
    }
  }

  async function resetOldResultsIfNeeded() {
    const st = appState.serverState;
    if (!st || st.running || !st.results || st.results.length === 0) {
      return;
    }
    try {
      const resp = await apiRequest("/api/reset", { method: "POST", body: "{}" });
      chart.reset();
      if (resp && resp.state) {
        applyFullState(resp.state);
      }
      showToast("参数已变更，已自动清空旧测速结果");
    } catch (_err) {
      // 运行态冲突时静默忽略
    }
  }

  function connectSSE() {
    if (appState.eventSource) {
      appState.eventSource.close();
      appState.eventSource = null;
    }

    const es = new EventSource("/api/events");
    appState.eventSource = es;

    es.onopen = () => {
      if (appState.reconnectTimer) {
        clearTimeout(appState.reconnectTimer);
        appState.reconnectTimer = null;
      }
    };

    es.addEventListener("snapshot", (ev) => {
      const data = JSON.parse(ev.data);
      if (data.phase === "idle") {
        chart.reset();
      }
      applyFullState(data);
    });

    es.addEventListener("status", (ev) => {
      const data = JSON.parse(ev.data);
      applyFullState(data);
    });

    es.addEventListener("node_start", (ev) => {
      const payload = JSON.parse(ev.data);
      if (!currentEvent(payload)) return;
      appState.serverState.current_node = payload.current_node;
      appState.serverState.live_speed = payload.live_speed;
      updateLiveTelemetry(appState.serverState);
    });

    es.addEventListener("ping_result", (ev) => {
      const payload = JSON.parse(ev.data);
      if (!currentEvent(payload)) {
        return;
      }
      appState.serverState.progress = payload.progress;
      appState.serverState.summary = payload.summary;
      updateIslandAndButtons(appState.serverState);
      updateLiveTelemetry(appState.serverState);
      updateSummaryStats(appState.serverState);
    });

    es.addEventListener("speed_sample", (ev) => {
      const payload = JSON.parse(ev.data);
      if (!currentEvent(payload)) {
        return;
      }
      appState.serverState.current_node = payload.node;
      appState.serverState.live_speed = payload.sample;
      chart.push(payload.sample.speed_mb_s || 0);
      updateLiveTelemetry(appState.serverState);
    });

    es.addEventListener("node_result", (ev) => {
      const payload = JSON.parse(ev.data);
      if (!currentEvent(payload)) {
        return;
      }
      appState.serverState.progress = payload.progress;
      appState.serverState.summary = payload.summary;
      appState.serverState.results.push(payload.result);
      updateIslandAndButtons(appState.serverState);
      updateLiveTelemetry(appState.serverState);
      updateSummaryStats(appState.serverState);
      renderRankingTable(appState.serverState);
    });

    es.addEventListener("done", (ev) => {
      const data = JSON.parse(ev.data);
      if (appState.serverState && data.revision < appState.serverState.revision) return;
      appState.pendingAction = false;
      applyFullState(data);
      if (data.phase === "completed") {
        showToast("测速已完成");
      } else if (data.phase === "cancelled") {
        showToast("已中止测速并安全清理测试核心");
      } else if (data.phase === "error") {
        showAlert(data.error || "测速过程出现异常");
      }
    });

    es.onerror = () => {
      if (es.readyState === EventSource.CLOSED) {
        appState.reconnectTimer = setTimeout(connectSSE, 2000);
      }
    };
  }

  async function loadEnvironment() {
    try {
      const env = await apiRequest("/api/env");
      renderEnvironment(env);
    } catch (err) {
      showAlert(`读取配置失败：${err.message}`);
    }
  }

  function bindEvents() {
    dom.btnTheme.addEventListener("click", () => {
      const current = dom.html.getAttribute("data-theme");
      applyTheme(current === "dark" ? "light" : "dark");
    });

    dom.btnAlertClose.addEventListener("click", () => showAlert(""));

    dom.btnRefreshEnv.addEventListener("click", async () => {
      await loadEnvironment();
      showToast("已刷新 Clash Verge 节点列表");
    });

    dom.btnPrimary.addEventListener("click", async () => {
      if (appState.pendingAction) {
        return;
      }
      const isRunning = Boolean(appState.serverState && appState.serverState.running);
      appState.pendingAction = true;
      dom.btnPrimary.disabled = true;

      try {
        showAlert("");
        if (isRunning) {
          const resp = await apiRequest("/api/stop", { method: "POST", body: "{}" });
          if (resp && resp.state) {
            applyFullState(resp.state);
          }
        } else {
          chart.reset();
          const resp = await apiRequest("/api/start", {
            method: "POST",
            body: JSON.stringify(appState.params),
          });
          if (resp && resp.state) {
            applyFullState(resp.state);
          }
        }
      } catch (err) {
        showAlert(err.message);
      } finally {
        appState.pendingAction = false;
        if (appState.serverState) {
          updateIslandAndButtons(appState.serverState);
        } else {
          dom.btnPrimary.disabled = false;
        }
      }
    });

    dom.btnExport.addEventListener("click", async () => {
      try {
        const exportReport = (overwrite) => apiRequest("/api/export", {
          method: "POST", body: JSON.stringify({ overwrite }),
        });
        let resp;
        try {
          resp = await exportReport(false);
        } catch (err) {
          if (err.code !== "REPORT_EXISTS") throw err;
          if (!window.confirm(err.message)) return;
          resp = await exportReport(true);
        }
        showToast("报告已导出至 " + resp.path);
      } catch (err) {
        showAlert(err.message);
      }
    });

    dom.btnReset.addEventListener("click", async () => {
      try {
        const resp = await apiRequest("/api/reset", { method: "POST", body: "{}" });
        chart.reset();
        if (resp && resp.state) {
          applyFullState(resp.state);
        }
        showToast("已清空测速结果");
      } catch (err) {
        showAlert(err.message);
      }
    });

    // 配置来源切换与导入
    dom.segSourceType.addEventListener("click", async (ev) => {
      const btn = ev.target.closest(".seg-btn");
      if (!btn || btn.disabled) {
        return;
      }
      const nextType = btn.dataset.value;
      setSegmentedActive(dom.segSourceType, nextType);
      dom.panelSourceYaml.classList.toggle("hidden", nextType !== "yaml");
      dom.panelSourceUrl.classList.toggle("hidden", nextType !== "url");
      if (nextType === "verge") {
        try {
          const resp = await apiRequest("/api/source", {
            method: "POST",
            body: JSON.stringify({ type: "verge" }),
          });
          chart.reset();
          if (resp.env) {
            renderEnvironment(resp.env);
          }
          if (resp.state) {
            applyFullState(resp.state);
          }
          showToast("已切换为 Clash Verge 自动探测");
        } catch (err) {
          showAlert(err.message);
        }
      }
    });

    const uploadYamlFile = async (file) => {
      if (!file) {
        return;
      }
      try {
        const content = await file.text();
        const resp = await apiRequest("/api/source", {
          method: "POST",
          body: JSON.stringify({ type: "yaml", filename: file.name, content }),
        });
        chart.reset();
        dom.yamlDropText.textContent = `已加载: ${file.name}`;
        if (resp.env) {
          renderEnvironment(resp.env);
        }
        if (resp.state) {
          applyFullState(resp.state);
        }
        showToast(`已加载 ${resp.env ? resp.env.total_nodes : 0} 个节点`);
      } catch (err) {
        showAlert(err.message);
      }
    };

    dom.btnPickYaml.addEventListener("click", () => {
      if (!dom.btnPickYaml.disabled) {
        dom.inputYamlFile.click();
      }
    });

    dom.inputYamlFile.addEventListener("change", () => {
      const file = dom.inputYamlFile.files && dom.inputYamlFile.files[0];
      uploadYamlFile(file);
      dom.inputYamlFile.value = "";
    });

    dom.yamlDropZone.addEventListener("dragover", (ev) => {
      ev.preventDefault();
      dom.yamlDropZone.classList.add("is-dragover");
    });

    dom.yamlDropZone.addEventListener("dragleave", () => {
      dom.yamlDropZone.classList.remove("is-dragover");
    });

    dom.yamlDropZone.addEventListener("drop", (ev) => {
      ev.preventDefault();
      dom.yamlDropZone.classList.remove("is-dragover");
      const file = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
      uploadYamlFile(file);
    });

    dom.btnLoadUrl.addEventListener("click", async () => {
      const url = dom.inputSubUrl.value.trim();
      if (!url) {
        showAlert("请先输入 Clash 订阅链接");
        return;
      }
      dom.btnLoadUrl.disabled = true;
      dom.btnLoadUrl.textContent = "加载中...";
      try {
        const resp = await apiRequest("/api/source", {
          method: "POST",
          body: JSON.stringify({ type: "url", url }),
        });
        chart.reset();
        if (resp.env) {
          renderEnvironment(resp.env);
        }
        if (resp.state) {
          applyFullState(resp.state);
        }
        showToast(`已从订阅加载 ${resp.env ? resp.env.total_nodes : 0} 个节点`);
      } catch (err) {
        showAlert(err.message);
      } finally {
        dom.btnLoadUrl.disabled = false;
        dom.btnLoadUrl.textContent = "加载订阅";
      }
    });

    // 参数区绑定：修改即联动并自动清理旧结果
    dom.inputFilter.addEventListener("input", () => {
      const val = dom.inputFilter.value.trim();
      appState.params.filter = val;
      dom.btnClearFilter.classList.toggle("hidden", val.length === 0);
      clearTimeout(appState.filterResetTimer);
      appState.filterResetTimer = setTimeout(() => {
        resetOldResultsIfNeeded();
      }, 240);
    });

    dom.btnClearFilter.addEventListener("click", () => {
      dom.inputFilter.value = "";
      appState.params.filter = "";
      dom.btnClearFilter.classList.add("hidden");
      resetOldResultsIfNeeded();
    });

    const bindSegmented = (container, paramKey, parser) => {
      container.addEventListener("click", (ev) => {
        const btn = ev.target.closest(".seg-btn");
        if (!btn || btn.disabled) {
          return;
        }
        const val = parser(btn.dataset.value);
        appState.params[paramKey] = val;
        setSegmentedActive(container, btn.dataset.value);
        resetOldResultsIfNeeded();
      });
    };

    bindSegmented(dom.segSize, "size_mb", (v) => parseInt(v, 10));
    bindSegmented(dom.segTimeout, "timeout_sec", (v) => parseFloat(v));
    bindSegmented(dom.segTop, "top_n", (v) => parseInt(v, 10));

    for (const [toggle, param] of [
      [dom.toggleSkipPing, "skip_ping"],
      [dom.toggleStrictEgress, "strict_egress"],
    ]) {
      toggle.addEventListener("change", () => {
        appState.params[param] = toggle.checked;
        resetOldResultsIfNeeded();
      });
    }

    // 榜单筛选与排序
    dom.segStatusFilter.addEventListener("click", (ev) => {
      const btn = ev.target.closest(".seg-btn");
      if (!btn) {
        return;
      }
      appState.statusFilter = btn.dataset.value;
      setSegmentedActive(dom.segStatusFilter, appState.statusFilter);
      renderRankingTable(appState.serverState);
    });

    dom.segSortBy.addEventListener("click", (ev) => {
      const btn = ev.target.closest(".seg-btn");
      if (!btn) {
        return;
      }
      appState.sortBy = btn.dataset.value;
      setSegmentedActive(dom.segSortBy, appState.sortBy);
      renderRankingTable(appState.serverState);
    });
  }

  async function bootstrap() {
    initTheme();
    bindEvents();
    await loadEnvironment();
    try {
      const state = await apiRequest("/api/state");
      applyFullState(state);
    } catch (_err) {
      // 初次连接失败交由 SSE 重连与提示处理
    }
    connectSSE();
  }

  bootstrap();
})();
