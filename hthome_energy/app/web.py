"""Tabbed Ingress Web UI for HT Home Energy Add-on (Overview + 5 Energy Archive Tabs)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiohttp import web

from .const import ADDON_VERSION, ENERGY_META, ENERGY_TYPES, TIMEZONE

if TYPE_CHECKING:
    from .main import AddonService

try:
    KST = ZoneInfo(TIMEZONE)
except ZoneInfoNotFoundError:
    KST = timezone(timedelta(hours=9))

ENERGY_COLOR = {
    "HEATING": "#ff5722",
    "WATER": "#007fee",
    "GAS": "#10b981",
    "HOTWATER": "#ef4444",
    "ELEC": "#eab308",
}

INDEX_HTML = """<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>HT Home Energy 관리</title>
  <style>
    :root {
      --bg: #0f1115;
      --card: #181c23;
      --card2: #222834;
      --border: #2c3444;
      --text: #eef1f6;
      --muted: #98a2b3;
      --accent: #3b82f6;
      --green: #22c55e;
      --orange: #f59e0b;
      --red: #ef4444;
      --radius: 16px;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 16px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg); color: var(--text);
    }
    .wrap { max-width: 1020px; margin: 0 auto; }
    header {
      display: flex; flex-wrap: wrap; justify-content: space-between;
      align-items: center; gap: 10px; margin-bottom: 14px;
    }
    h1 { margin: 0; font-size: 20px; }
    .badges { display: flex; gap: 8px; flex-wrap: wrap; }
    .badge {
      padding: 5px 11px; border-radius: 999px; font-size: 12px; font-weight: 600;
      background: var(--card2); color: var(--muted);
    }
    .badge.ok { background: rgba(34,197,94,0.18); color: #86efac; }
    .badge.busy { background: rgba(245,158,11,0.2); color: #fcd34d; }
    .badge.err { background: rgba(239,68,68,0.2); color: #fca5a5; }
    .tabs {
      display: flex; gap: 6px; overflow-x: auto; padding-bottom: 6px; margin-bottom: 16px;
      border-bottom: 1px solid var(--border);
    }
    .tab {
      border: 0; border-radius: 12px; padding: 9px 15px; font-size: 13px; font-weight: 700;
      background: transparent; color: var(--muted); cursor: pointer; white-space: nowrap;
    }
    .tab.active { background: var(--accent); color: #fff; }
    .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
    button {
      border: 0; border-radius: 12px; padding: 9px 14px;
      font-size: 13px; font-weight: 600; cursor: pointer;
      background: var(--card2); color: var(--text);
      transition: opacity 0.15s;
    }
    button:hover { opacity: 0.9; }
    button:disabled { opacity: 0.45; cursor: not-allowed; }
    button.primary { background: var(--accent); color: #fff; }
    button.good { background: #15803d; color: #fff; }
    button.warn { background: #b45309; color: #fff; }
    input[type="number"], input[type="month"], select {
      background: var(--card2); color: var(--text); border: 1px solid var(--border);
      border-radius: 10px; padding: 8px 10px; font-size: 13px;
    }
    .grid {
      display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
      gap: 12px; margin-bottom: 16px;
    }
    .card {
      background: var(--card); border-radius: var(--radius); padding: 16px; margin-bottom: 14px;
    }
    .card-head {
      display: flex; flex-wrap: wrap; justify-content: space-between;
      align-items: center; gap: 8px; margin-bottom: 12px;
    }
    .card-title { font-size: 16px; font-weight: 700; }
    .metrics {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
      gap: 8px; margin-bottom: 12px;
    }
    .metric { background: var(--card2); border-radius: 12px; padding: 10px; }
    .metric .lbl { font-size: 11px; color: var(--muted); margin-bottom: 4px; }
    .metric .val { font-size: 16px; font-weight: 700; }
    .meta { font-size: 11.5px; color: var(--muted); margin-bottom: 12px; line-height: 1.55; }
    .card-btns { display: flex; gap: 8px; }
    .card-btns button { flex: 1; padding: 8px 10px; font-size: 12px; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    .chip {
      padding: 6px 12px; border-radius: 999px; font-size: 12px; font-weight: 700;
      background: var(--card2); color: var(--text); cursor: pointer; border: 1px solid transparent;
    }
    .chip.active { background: var(--accent); color: #fff; }
    .chart-wrap {
      display: flex; align-items: flex-end; gap: 6px; height: 190px;
      padding: 22px 6px 26px; background: var(--card2); border-radius: 14px;
      overflow-x: auto; margin-bottom: 14px;
    }
    .bar-col {
      flex: 1 0 34px; display: flex; flex-direction: column; align-items: center;
      height: 100%; justify-content: flex-end; position: relative;
    }
    .bar-pair {
      display: flex; align-items: flex-end; gap: 3px; height: 100%; width: 100%; justify-content: center;
    }
    .bar {
      width: 14px; min-height: 2px; border-radius: 5px 5px 0 0; position: relative;
      transition: height 0.25s;
    }
    .bar.bf { background: #64748b; opacity: 0.65; }
    .bar-val {
      position: absolute; top: -16px; left: 50%; transform: translateX(-50%);
      font-size: 9.5px; color: var(--text); white-space: nowrap;
    }
    .bar-lbl {
      position: absolute; bottom: -20px; font-size: 10.5px; color: var(--muted); white-space: nowrap;
    }
    .daily-bar-col { flex: 1 0 18px; }
    .daily-bar-col .bar { width: 11px; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th, td { padding: 8px 10px; border-bottom: 1px solid var(--border); text-align: right; }
    th:first-child, td:first-child { text-align: left; }
    th { color: var(--muted); font-weight: 600; font-size: 11.5px; }
    .pos { color: #fca5a5; }
    .neg { color: #86efac; }
    pre {
      margin: 0; max-height: 260px; overflow: auto; font-size: 11.5px; line-height: 1.5;
      color: #cbd5e1; white-space: pre-wrap; word-break: break-all;
    }
    .hidden { display: none; }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>HT Home Energy <span id="ver" style="font-size:12px;color:var(--muted);font-weight:500;"></span></h1>
      <div class="badges" style="align-items:center;">
        <span id="mqttBadge" class="badge">MQTT 확인 중...</span>
        <span id="syncBadge" class="badge">대기 중</span>
        <button id="btnBackHome" class="btn-secondary" style="padding:5px 11px;font-size:12px;border-radius:999px;cursor:pointer;" title="에너지 대시보드로 돌아가기">🏠 대시보드</button>
      </div>
    </header>

    <div class="tabs" id="tabBar">
      <button class="tab active" data-tab="OVERVIEW" onclick="selectTab('OVERVIEW')">관리 · 로그</button>
      <button class="tab" data-tab="HEATING" onclick="selectTab('HEATING')">🔥 난방</button>
      <button class="tab" data-tab="WATER" onclick="selectTab('WATER')">💧 수도</button>
      <button class="tab" data-tab="GAS" onclick="selectTab('GAS')">⛽ 가스</button>
      <button class="tab" data-tab="HOTWATER" onclick="selectTab('HOTWATER')">♨️ 온수</button>
      <button class="tab" data-tab="ELEC" onclick="selectTab('ELEC')">⚡ 전기</button>
    </div>

    <!-- Overview Tab -->
    <section id="viewOverview">
      <div class="actions">
        <button id="btnSyncAll" class="primary" onclick="triggerSync({target:'ALL', mode:'incremental'})">이번 달 전체 증분 동기화</button>
        <button id="btnBackfill" class="good" onclick="triggerSync({target:'ALL', mode:'backfill'})">미수집 과거 연도 백필</button>
        <button id="btnFullResync" class="warn" onclick="confirmFullResync()">전체 강제 재조회</button>
      </div>
      <div id="overviewGrid" class="grid"></div>
      <div class="card">
        <div class="card-head"><div class="card-title" style="font-size:14px;color:var(--muted);">최근 동기화 로그</div></div>
        <pre id="logBox">로딩 중...</pre>
      </div>
    </section>

    <!-- Energy Detail Tab -->
    <section id="viewEnergy" class="hidden">
      <div class="card">
        <div class="card-head">
          <div class="card-title" id="enTitle">연도별 월간 사용량</div>
          <div class="chips">
            <input id="addYearInput" type="number" min="2018" max="2035" style="width:90px;" />
            <button id="btnFetchYear" class="primary" onclick="fetchSelectedYear(false)">연도 불러오기</button>
            <button id="btnForceYear" onclick="fetchSelectedYear(true)">선택 연도 재조회</button>
          </div>
        </div>
        <div id="yearChips" class="chips" style="margin-bottom:12px;"></div>
        <div id="yearSummary" class="metrics"></div>
        <div id="yearChart" class="chart-wrap"></div>
        <div style="overflow-x:auto;">
          <table>
            <thead>
              <tr><th>월</th><th>선택 연도</th><th>전년 동월</th><th>전년 대비</th></tr>
            </thead>
            <tbody id="yearTable"></tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div class="card-title">월별 일간 사용량</div>
          <div class="chips">
            <input id="monthPicker" type="month" onchange="onMonthChanged()" />
            <button id="btnFetchMonth" class="primary" onclick="fetchSelectedMonth(false)">이 달 일간 불러오기</button>
            <button id="btnForceMonth" onclick="fetchSelectedMonth(true)">강제 재조회</button>
          </div>
        </div>
        <div id="dailySummary" class="metrics"></div>
        <div id="dailyChart" class="chart-wrap"></div>
        <div style="overflow-x:auto; max-height:320px;">
          <table>
            <thead>
              <tr><th>날짜</th><th>사용량</th></tr>
            </thead>
            <tbody id="dailyTable"></tbody>
          </table>
        </div>
      </div>
    </section>
  </div>

  <script>
    let activeTab = 'OVERVIEW';
    let selectedYear = new Date().getFullYear();
    let selectedMonth = new Date().toISOString().slice(0, 7);
    let lastStatus = null;

    document.getElementById('addYearInput').value = selectedYear - 1;
    document.getElementById('monthPicker').value = selectedMonth;

    function selectTab(tab) {
      activeTab = tab;
      document.querySelectorAll('.tab').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
      document.getElementById('viewOverview').classList.toggle('hidden', tab !== 'OVERVIEW');
      document.getElementById('viewEnergy').classList.toggle('hidden', tab === 'OVERVIEW');
      if (tab !== 'OVERVIEW') loadEnergyDetail();
    }

    async function loadStatus() {
      try {
        const res = await fetch('./api/status', { cache: 'no-store' });
        const d = await res.json();
        lastStatus = d;
        document.getElementById('ver').textContent = 'v' + d.version;

        const mb = document.getElementById('mqttBadge');
        mb.textContent = d.mqtt_connected ? 'MQTT 연결됨' : 'MQTT 끊김';
        mb.className = 'badge ' + (d.mqtt_connected ? 'ok' : 'err');

        const sb = document.getElementById('syncBadge');
        sb.textContent = d.sync_in_progress
          ? ('동기화 중: ' + (d.current_task || ''))
          : ('대기 중 · 주기 ' + d.sync_interval_minutes + '분 · 보관 ' + d.history_years + '년');
        sb.className = 'badge ' + (d.sync_in_progress ? 'busy' : '');

        ['btnSyncAll','btnBackfill','btnFullResync','btnFetchYear','btnForceYear','btnFetchMonth','btnForceMonth'].forEach(id => {
          const el = document.getElementById(id);
          if (el) el.disabled = d.sync_in_progress;
        });

        const grid = document.getElementById('overviewGrid');
        grid.innerHTML = d.energies.map(e => `
          <div class="card" style="margin-bottom:0;">
            <div class="card-head">
              <div class="card-title">${e.label_ko}</div>
              <span class="badge">${e.code}</span>
            </div>
            <div class="metrics">
              <div class="metric"><div class="lbl">오늘</div><div class="val">${e.daily_value} ${e.unit}</div></div>
              <div class="metric"><div class="lbl">이번 달</div><div class="val">${e.monthly_value} ${e.unit}</div></div>
            </div>
            <div class="meta">
              최근 갱신: ${e.last_updated_kst || '없음'}<br/>
              보관 연도: ${(e.years && e.years.length) ? e.years.join(', ') : '없음'}<br/>
              일간 누적: ${e.daily_count}일 (${e.daily_months_count}개월)
            </div>
            <div class="card-btns">
              <button ${d.sync_in_progress ? 'disabled' : ''} onclick="triggerSync({target:'${e.code}', mode:'incremental'})">이번 달 갱신</button>
              <button onclick="selectTab('${e.code}')">상세 조회 →</button>
            </div>
          </div>
        `).join('');

        document.getElementById('logBox').textContent = (d.logs || []).join('\\n') || '로그 없음';
        if (activeTab !== 'OVERVIEW' && !d.sync_in_progress) loadEnergyDetail();
        scheduleNextPoll(d.sync_in_progress);
      } catch (err) {
        console.error(err);
        scheduleNextPoll(false);
      }
    }

    async function loadEnergyDetail() {
      if (activeTab === 'OVERVIEW') return;
      try {
        const url = `./api/energy/${activeTab}?year=${selectedYear}&month=${encodeURIComponent(selectedMonth)}`;
        const res = await fetch(url, { cache: 'no-store' });
        const d = await res.json();

        document.getElementById('enTitle').textContent = `${d.label_ko} (${d.unit}) — ${d.year}년 월간 사용량`;

        const years = d.available_years.length ? d.available_years : [d.year];
        document.getElementById('yearChips').innerHTML = years.map(y =>
          `<span class="chip ${y === d.year ? 'active' : ''}" onclick="pickYear(${y})">${y}년</span>`
        ).join('');

        const curSum = d.monthly.reduce((a, b) => a + b.value, 0);
        const bfSum = d.monthly_bf.reduce((a, b) => a + b.value, 0);
        const activeMonths = d.monthly.filter(x => x.value > 0).length || 1;
        const diffSum = curSum - bfSum;
        document.getElementById('yearSummary').innerHTML = `
          <div class="metric"><div class="lbl">${d.year}년 합계</div><div class="val">${curSum.toFixed(2)} ${d.unit}</div></div>
          <div class="metric"><div class="lbl">${d.year - 1}년 합계</div><div class="val">${bfSum.toFixed(2)} ${d.unit}</div></div>
          <div class="metric"><div class="lbl">월평균 (사용월)</div><div class="val">${(curSum / activeMonths).toFixed(2)} ${d.unit}</div></div>
          <div class="metric"><div class="lbl">전년 대비</div><div class="val ${diffSum > 0 ? 'pos' : 'neg'}">${diffSum >= 0 ? '+' : ''}${diffSum.toFixed(2)} ${d.unit}</div></div>
        `;

        const maxM = Math.max(0.01, ...d.monthly.map(x => x.value), ...d.monthly_bf.map(x => x.value));
        document.getElementById('yearChart').innerHTML = d.monthly.map((m, idx) => {
          const bf = d.monthly_bf[idx] ? d.monthly_bf[idx].value : 0;
          const hCur = Math.max(2, Math.round((m.value / maxM) * 130));
          const hBf = Math.max(2, Math.round((bf / maxM) * 130));
          return `
            <div class="bar-col">
              <div class="bar-pair">
                <div class="bar bf" style="height:${hBf}px;" title="${d.year-1}년 ${m.month}월: ${bf} ${d.unit}"></div>
                <div class="bar" style="height:${hCur}px;background:${d.color};" title="${d.year}년 ${m.month}월: ${m.value} ${d.unit}">
                  ${m.value > 0 ? `<span class="bar-val">${m.value.toFixed(m.value >= 10 ? 0 : 2)}</span>` : ''}
                </div>
              </div>
              <span class="bar-lbl">${m.month}월</span>
            </div>
          `;
        }).join('');

        document.getElementById('yearTable').innerHTML = d.monthly.map((m, idx) => {
          const bf = d.monthly_bf[idx] ? d.monthly_bf[idx].value : 0;
          const diff = m.value - bf;
          const cls = diff > 0 ? 'pos' : (diff < 0 ? 'neg' : '');
          return `<tr>
            <td>${m.date}</td>
            <td>${m.value.toFixed(2)} ${d.unit}</td>
            <td>${bf.toFixed(2)} ${d.unit}</td>
            <td class="${cls}">${diff >= 0 ? '+' : ''}${diff.toFixed(2)} ${d.unit}</td>
          </tr>`;
        }).join('');

        // Daily section
        const daily = d.daily || [];
        const dSum = daily.reduce((a, b) => a + b.value, 0);
        const nonZero = daily.filter(x => x.value > 0);
        const maxDay = daily.reduce((best, x) => (!best || x.value > best.value) ? x : best, null);
        document.getElementById('dailySummary').innerHTML = `
          <div class="metric"><div class="lbl">${d.month} 합계</div><div class="val">${dSum.toFixed(2)} ${d.unit}</div></div>
          <div class="metric"><div class="lbl">일평균 (사용일)</div><div class="val">${(nonZero.length ? dSum / nonZero.length : 0).toFixed(2)} ${d.unit}</div></div>
          <div class="metric"><div class="lbl">최대 사용일</div><div class="val">${maxDay && maxDay.value > 0 ? (maxDay.date.slice(5) + ' (' + maxDay.value.toFixed(2) + ')') : '없음'}</div></div>
          <div class="metric"><div class="lbl">보관 일수</div><div class="val">${daily.length}일</div></div>
        `;

        if (!daily.length) {
          document.getElementById('dailyChart').innerHTML =
            '<div style="margin:auto;color:var(--muted);font-size:13px;">저장된 일간 데이터가 없습니다. 상단 [이 달 일간 불러오기]를 눌러 조회하세요.</div>';
          document.getElementById('dailyTable').innerHTML = '<tr><td colspan="2" style="text-align:center;color:var(--muted);">데이터 없음</td></tr>';
        } else {
          const maxD = Math.max(0.01, ...daily.map(x => x.value));
          document.getElementById('dailyChart').innerHTML = daily.map(x => {
            const h = Math.max(2, Math.round((x.value / maxD) * 130));
            return `
              <div class="bar-col daily-bar-col">
                <div class="bar" style="height:${h}px;background:${d.color};" title="${x.date}: ${x.value} ${d.unit}"></div>
                <span class="bar-lbl">${x.day}</span>
              </div>
            `;
          }).join('');
          document.getElementById('dailyTable').innerHTML = [...daily].reverse().map(x =>
            `<tr><td>${x.date}</td><td>${x.value.toFixed(2)} ${d.unit}</td></tr>`
          ).join('');
        }
      } catch (err) {
        console.error(err);
      }
    }

    function pickYear(y) {
      selectedYear = y;
      loadEnergyDetail();
    }

    function onMonthChanged() {
      selectedMonth = document.getElementById('monthPicker').value;
      loadEnergyDetail();
    }

    function fetchSelectedYear(force) {
      const y = force ? selectedYear : parseInt(document.getElementById('addYearInput').value, 10);
      if (!y || y < 2015 || y > 2040) return;
      selectedYear = y;
      triggerSync({ target: activeTab, mode: 'year', year: y, force });
    }

    function fetchSelectedMonth(force) {
      const ym = document.getElementById('monthPicker').value;
      if (!ym || !ym.includes('-')) return;
      const [y, m] = ym.split('-').map(n => parseInt(n, 10));
      triggerSync({ target: activeTab, mode: 'month_daily', year: y, month: m, force });
    }

    async function triggerSync(payload) {
      await fetch('./api/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      setTimeout(loadStatus, 400);
    }

    function confirmFullResync() {
      if (confirm('설정된 보관 연수 전체를 강제로 다시 조회합니다 (서버 부하 방지를 위해 시간이 걸립니다). 계속할까요?')) {
        triggerSync({ target: 'ALL', mode: 'full', force: true });
      }
    }

    let pollTimer = null;
    function scheduleNextPoll(inProgress) {
      if (pollTimer) clearTimeout(pollTimer);
      pollTimer = setTimeout(loadStatus, inProgress ? 2500 : 30000);
    }

    function hideParentHaIngressHeader() {
      try {
        if (!window.top || window.top === window) return;
        const ua = (navigator.userAgent || "") + " " + (window.top.navigator?.userAgent || "");
        const haEl = window.top.document.querySelector("home-assistant");
        const isAdmin = haEl?.hass?.user?.is_admin;
        const isHaApp =
          /home\s*assistant/i.test(ua) ||
          Boolean(window.top.externalApp) ||
          Boolean(window.top.webkit?.messageHandlers?.externalBus);
        // 모바일 HA 앱이거나 비관리자일 때 상단 HA 타이틀바 숨김
        if (!isHaApp && isAdmin !== false) return;

        const isAndroidApp = isHaApp && /android/i.test(ua);
        let safeTopExpr = "max(var(--safe-area-inset-top, 0px), env(safe-area-inset-top, 0px))";
        try {
          const probe = window.top.document.createElement("div");
          probe.style.cssText = `position:fixed;top:0;left:0;visibility:hidden;pointer-events:none;padding-top:${safeTopExpr};`;
          window.top.document.body.appendChild(probe);
          const px = parseFloat(window.top.getComputedStyle(probe).paddingTop) || 0;
          probe.remove();
          if (px <= 0 && isAndroidApp) safeTopExpr = "36px";
        } catch (e) {}

        const css = `
          .toolbar, header, .header, .mdc-top-app-bar, ha-menu-button, .title {
            display: none !important;
            height: 0 !important;
            min-height: 0 !important;
            padding: 0 !important;
            margin: 0 !important;
          }
          .content, main, .mdc-top-app-bar--fixed-adjust {
            padding-top: 0 !important;
            margin-top: 0 !important;
            top: 0 !important;
            height: 100dvh !important;
            max-height: 100dvh !important;
          }
          iframe {
            padding-top: ${safeTopExpr} !important;
            box-sizing: border-box !important;
            margin-top: 0 !important;
            top: 0 !important;
            height: 100dvh !important;
            max-height: 100dvh !important;
            background: var(--primary-background-color, #ffffff) !important;
          }
        `;

        const injectIntoRoot = (root) => {
          if (!root || root.querySelector("#hthome-energy-hide-ha-header")) return;
          const st = window.top.document.createElement("style");
          st.id = "hthome-energy-hide-ha-header";
          st.textContent = css;
          root.appendChild(st);
        };

        const applyFromFrame = () => {
          let node = window.frameElement;
          if (!node) return false;
          let hit = false;
          for (let depth = 0; depth < 8 && node; depth++) {
            const root = node.getRootNode ? node.getRootNode() : null;
            const host = root && root.host ? root.host : null;
            const hostTag = (host?.tagName || "").toLowerCase();
            if (hostTag === "home-assistant-main" || hostTag === "home-assistant") break;

            if (root && root !== window.top.document) {
              injectIntoRoot(root);
              root.querySelectorAll("hass-subpage, ha-top-app-bar-fixed, hass-tabs-subpage").forEach(el => {
                if (el.shadowRoot) injectIntoRoot(el.shadowRoot);
              });
              hit = true;
            }
            const nodeTag = (node.tagName || "").toLowerCase();
            if (node.shadowRoot && (nodeTag.includes("subpage") || nodeTag.includes("app-bar") || nodeTag.includes("ingress"))) {
              injectIntoRoot(node.shadowRoot);
              hit = true;
            }
            node = node.parentElement || host;
          }
          return hit;
        };

        let tries = 0;
        const tick = () => {
          applyFromFrame();
          if (tries < 6) {
            tries++;
            setTimeout(tick, 300);
          }
        };
        tick();
      } catch (e) {}
    }

    hideParentHaIngressHeader();

    document.getElementById("btnBackHome").addEventListener("click", () => {
      const target = "/home-bubble/home";
      try {
        if (window.top && window.top !== window) {
          window.top.history.pushState(null, "", target);
          window.top.dispatchEvent(new Event("location-changed"));
          return;
        }
      } catch (e) {}
      try {
        window.top.location.href = target;
      } catch (e) {
        window.location.href = target;
      }
    });

    loadStatus().then(() => scheduleNextPoll(lastStatus && lastStatus.sync_in_progress));
  </script>
</body>
</html>
"""


def create_web_app(service: AddonService) -> web.Application:
    app = web.Application()

    async def handle_index(request: web.Request) -> web.Response:
        return web.Response(text=INDEX_HTML, content_type="text/html")

    async def handle_status(request: web.Request) -> web.Response:
        energies: list[dict[str, Any]] = []
        for code in ENERGY_TYPES:
            meta = ENERGY_META[code]
            entry = service.storage.get_entry(code)
            daily_p, monthly_p = service.storage.build_sensor_payloads(code)
            energies.append(
                {
                    "code": code,
                    "suffix": meta["suffix"],
                    "label_ko": meta["label_ko"],
                    "unit": meta["unit"],
                    "daily_value": daily_p["state"],
                    "monthly_value": monthly_p["state"],
                    "last_updated_kst": entry.get("last_updated_kst"),
                    "daily_count": len(entry.get("daily", {})),
                    "daily_months_count": len(service.storage.available_daily_months(code)),
                    "years": service.storage.available_years(code),
                }
            )
        return web.json_response(
            {
                "version": ADDON_VERSION,
                "mqtt_connected": service.mqtt.connected if service.mqtt else False,
                "sync_in_progress": service.sync_lock.locked(),
                "current_task": service.current_task,
                "sync_interval_minutes": service.sync_interval_minutes,
                "history_years": service.history_years,
                "energies": energies,
                "logs": list(service.log_buffer),
            }
        )

    async def handle_energy_detail(request: web.Request) -> web.Response:
        code = request.match_info.get("code", "").upper()
        if code not in ENERGY_TYPES:
            return web.json_response({"error": "unknown energy code"}, status=404)

        now_kr = datetime.now(KST)
        try:
            year = int(request.query.get("year") or now_kr.year)
        except ValueError:
            year = now_kr.year

        month_str = request.query.get("month") or now_kr.strftime("%Y-%m")
        try:
            m_year, m_month = [int(x) for x in month_str.split("-", 1)]
        except ValueError:
            m_year, m_month = now_kr.year, now_kr.month
            month_str = now_kr.strftime("%Y-%m")

        meta = ENERGY_META[code]
        return web.json_response(
            {
                "code": code,
                "label_ko": meta["label_ko"],
                "unit": meta["unit"],
                "color": ENERGY_COLOR.get(code, "#3b82f6"),
                "year": year,
                "month": month_str,
                "available_years": service.storage.available_years(code),
                "available_daily_months": service.storage.available_daily_months(code),
                "monthly": service.storage.get_year_monthly_series(code, year),
                "monthly_bf": service.storage.get_year_monthly_series(code, year - 1),
                "daily": service.storage.get_month_daily_series(code, m_year, m_month),
            }
        )

    async def handle_sync(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            body = {}
        target = str(body.get("target", "ALL")).upper()
        mode = str(body.get("mode", "incremental"))
        if body.get("full") is True:
            mode = "full"
        year = int(body["year"]) if body.get("year") is not None else None
        month = int(body["month"]) if body.get("month") is not None else None
        force = bool(body.get("force", False))
        started = service.schedule_sync(
            target=target, mode=mode, year=year, month=month, force=force
        )
        return web.json_response(
            {"accepted": started, "target": target, "mode": mode, "year": year, "month": month}
        )

    app.router.add_get("/", handle_index)
    app.router.add_get("/api/status", handle_status)
    app.router.add_get("/api/energy/{code}", handle_energy_detail)
    app.router.add_post("/api/sync", handle_sync)
    return app
