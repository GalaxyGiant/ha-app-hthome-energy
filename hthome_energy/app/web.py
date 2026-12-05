"""Ingress Web UI for HT Home Energy Add-on."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from aiohttp import web

from .const import ADDON_VERSION, ENERGY_META, ENERGY_TYPES

if TYPE_CHECKING:
    from .main import AddonService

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
      --text: #eef1f6;
      --muted: #98a2b3;
      --accent: #3b82f6;
      --green: #22c55e;
      --orange: #f59e0b;
      --red: #ef4444;
      --radius: 18px;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 18px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg); color: var(--text);
    }
    .wrap { max-width: 920px; margin: 0 auto; }
    header {
      display: flex; flex-wrap: wrap; justify-content: space-between;
      align-items: center; gap: 12px; margin-bottom: 18px;
    }
    h1 { margin: 0; font-size: 20px; }
    .badges { display: flex; gap: 8px; flex-wrap: wrap; }
    .badge {
      padding: 5px 12px; border-radius: 999px; font-size: 12px; font-weight: 600;
      background: var(--card2); color: var(--muted);
    }
    .badge.ok { background: rgba(34,197,94,0.18); color: #86efac; }
    .badge.busy { background: rgba(245,158,11,0.2); color: #fcd34d; }
    .badge.err { background: rgba(239,68,68,0.2); color: #fca5a5; }
    .actions {
      display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 18px;
    }
    button {
      border: 0; border-radius: 14px; padding: 11px 16px;
      font-size: 13px; font-weight: 600; cursor: pointer;
      background: var(--card2); color: var(--text);
      transition: opacity 0.15s, transform 0.1s;
    }
    button:hover { opacity: 0.9; }
    button:active { transform: scale(0.98); }
    button:disabled { opacity: 0.45; cursor: not-allowed; }
    button.primary { background: var(--accent); color: #fff; }
    button.warn { background: #b45309; color: #fff; }
    .grid {
      display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
      gap: 12px; margin-bottom: 18px;
    }
    .card {
      background: var(--card); border-radius: var(--radius); padding: 16px;
    }
    .card-head {
      display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;
    }
    .card-title { font-size: 16px; font-weight: 700; }
    .metrics {
      display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 12px;
    }
    .metric {
      background: var(--card2); border-radius: 12px; padding: 10px;
    }
    .metric .lbl { font-size: 11px; color: var(--muted); margin-bottom: 4px; }
    .metric .val { font-size: 16px; font-weight: 700; }
    .meta { font-size: 11px; color: var(--muted); margin-bottom: 12px; line-height: 1.5; }
    .card-btns { display: flex; gap: 8px; }
    .card-btns button { flex: 1; padding: 8px 10px; font-size: 12px; }
    .logs {
      background: var(--card); border-radius: var(--radius); padding: 14px;
    }
    .logs h2 { margin: 0 0 10px; font-size: 14px; color: var(--muted); }
    pre {
      margin: 0; max-height: 260px; overflow: auto; font-size: 11.5px; line-height: 1.5;
      color: #cbd5e1; white-space: pre-wrap; word-break: break-all;
    }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>HT Home Energy <span id="ver" style="font-size:12px;color:var(--muted);font-weight:500;"></span></h1>
      <div class="badges">
        <span id="mqttBadge" class="badge">MQTT 확인 중...</span>
        <span id="syncBadge" class="badge">대기 중</span>
      </div>
    </header>

    <div class="actions">
      <button id="btnSyncAll" class="primary" onclick="triggerSync('all', false)">이번 달 전체 증분 동기화</button>
      <button id="btnFullResync" class="warn" onclick="confirmFullResync()">전체 새로 가져오기 (전년도 포함)</button>
    </div>

    <div id="grid" class="grid"></div>

    <div class="logs">
      <h2>최근 로그</h2>
      <pre id="logBox">로딩 중...</pre>
    </div>
  </div>

  <script>
    async function loadStatus() {
      try {
        const res = await fetch('./api/status', { cache: 'no-store' });
        const d = await res.json();
        document.getElementById('ver').textContent = 'v' + d.version;

        const mb = document.getElementById('mqttBadge');
        mb.textContent = d.mqtt_connected ? 'MQTT 연결됨' : 'MQTT 끊김';
        mb.className = 'badge ' + (d.mqtt_connected ? 'ok' : 'err');

        const sb = document.getElementById('syncBadge');
        sb.textContent = d.sync_in_progress ? ('동기화 중: ' + (d.current_task || '')) : ('대기 중 · 주기 ' + d.sync_interval_minutes + '분');
        sb.className = 'badge ' + (d.sync_in_progress ? 'busy' : '');

        document.getElementById('btnSyncAll').disabled = d.sync_in_progress;
        document.getElementById('btnFullResync').disabled = d.sync_in_progress;

        const grid = document.getElementById('grid');
        grid.innerHTML = d.energies.map(e => `
          <div class="card">
            <div class="card-head">
              <div class="card-title">${e.label_ko}</div>
              <span class="badge">${e.code}</span>
            </div>
            <div class="metrics">
              <div class="metric">
                <div class="lbl">오늘</div>
                <div class="val">${e.daily_value} ${e.unit}</div>
              </div>
              <div class="metric">
                <div class="lbl">이번 달</div>
                <div class="val">${e.monthly_value} ${e.unit}</div>
              </div>
            </div>
            <div class="meta">
              최근 갱신: ${e.last_updated_kst || '없음'}<br/>
              캐시: 일간 ${e.daily_count}일 · 올해 ${e.monthly_count}개월 · 작년 ${e.last_year_count}개월
            </div>
            <div class="card-btns">
              <button ${d.sync_in_progress ? 'disabled' : ''} onclick="triggerSync('${e.code}', false)">이번 달 갱신</button>
              <button ${d.sync_in_progress ? 'disabled' : ''} onclick="triggerSync('${e.code}', true)">전체 재조회</button>
            </div>
          </div>
        `).join('');

        document.getElementById('logBox').textContent = (d.logs || []).join('\\n') || '로그 없음';
      } catch (err) {
        console.error(err);
      }
    }

    async function triggerSync(target, full) {
      await fetch('./api/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target, full })
      });
      setTimeout(loadStatus, 400);
    }

    function confirmFullResync() {
      if (confirm('전년도 포함 전체 데이터를 다시 조회합니다 (서버 부하 방지를 위해 약 1분 소요). 계속할까요?')) {
        triggerSync('all', true);
      }
    }

    loadStatus();
    setInterval(loadStatus, 3000);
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
                    "monthly_count": len(entry.get("monthly", {})),
                    "last_year_count": len(entry.get("monthly_last_year", {})),
                }
            )
        return web.json_response(
            {
                "version": ADDON_VERSION,
                "mqtt_connected": service.mqtt.connected if service.mqtt else False,
                "sync_in_progress": service.sync_lock.locked(),
                "current_task": service.current_task,
                "sync_interval_minutes": service.sync_interval_minutes,
                "energies": energies,
                "logs": list(service.log_buffer),
            }
        )

    async def handle_sync(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            body = {}
        target = str(body.get("target", "all")).upper()
        full = bool(body.get("full", False))
        started = service.schedule_sync(target=target, full=full)
        return web.json_response({"accepted": started, "target": target, "full": full})

    app.router.add_get("/", handle_index)
    app.router.add_get("/api/status", handle_status)
    app.router.add_post("/api/sync", handle_sync)
    return app
