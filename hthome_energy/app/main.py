"""Main entry point for HT Home Energy Home Assistant Add-on."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import aiohttp
from aiohttp import web

from .client import HtHomeClient
from .const import ADDON_VERSION, ENERGY_TYPES, TIMEZONE
from .mqtt_bridge import MqttBridge, resolve_command_energy
from .storage import EnergyCacheStorage
from .web import create_web_app

_LOGGER = logging.getLogger(__name__)
OPTIONS_PATH = Path("/data/options.json")
try:
    KST = ZoneInfo(TIMEZONE)
except ZoneInfoNotFoundError:
    KST = timezone(timedelta(hours=9))


class RingBufferHandler(logging.Handler):
    def __init__(self, buffer: deque[str]) -> None:
        super().__init__()
        self.buffer = buffer

    def emit(self, record: logging.LogRecord) -> None:
        self.buffer.append(self.format(record))


async def discover_supervisor_mqtt() -> dict[str, Any] | None:
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return None
    url = "http://supervisor/services/mqtt"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.get(url, headers=headers) as resp:
                if resp.status != 200:
                    _LOGGER.warning("Supervisor MQTT service lookup failed: HTTP %s", resp.status)
                    return None
                payload = await resp.json()
                return payload.get("data") if isinstance(payload, dict) else None
    except Exception as err:
        _LOGGER.warning("Supervisor MQTT service lookup error: %s", err)
        return None


class AddonService:
    def __init__(self, options: dict[str, Any], log_buffer: deque[str]) -> None:
        self.options = options
        self.log_buffer = log_buffer
        self.storage = EnergyCacheStorage("/data/cache.json")
        self.client = HtHomeClient(
            username=str(options.get("username", "")),
            password=str(options.get("password", "")),
            site_id=str(options.get("site_id", "108")),
            dong=str(options.get("dong", "")),
            ho=str(options.get("ho", "")),
            client_id=str(options.get("client_id", "HT-WEB")),
            request_delay_seconds=float(options.get("request_delay_seconds", 3)),
        )
        self.sync_interval_minutes = int(options.get("sync_interval_minutes", 60))
        self.history_years = max(1, min(10, int(options.get("history_years", 3))))
        self.sync_monthly_on_regular = bool(options.get("sync_monthly_on_regular", False))
        self.sync_lock = asyncio.Lock()
        self.current_task: str = ""
        self.mqtt: MqttBridge | None = None
        self._bg_tasks: set[asyncio.Task[Any]] = set()
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        loop = asyncio.get_running_loop()

        mqtt_host = str(self.options.get("mqtt_host") or "").strip()
        mqtt_port = int(self.options.get("mqtt_port") or 1883)
        mqtt_user = str(self.options.get("mqtt_username") or "").strip()
        mqtt_pass = str(self.options.get("mqtt_password") or "").strip()

        if not mqtt_host:
            sup_mqtt = await discover_supervisor_mqtt()
            if sup_mqtt:
                mqtt_host = str(sup_mqtt.get("host") or "core-mosquitto")
                mqtt_port = int(sup_mqtt.get("port") or 1883)
                mqtt_user = str(sup_mqtt.get("username") or "")
                mqtt_pass = str(sup_mqtt.get("password") or "")
                _LOGGER.info("Using Supervisor MQTT service: %s:%s", mqtt_host, mqtt_port)
            else:
                mqtt_host = "core-mosquitto"
                _LOGGER.warning("Fallback MQTT host: %s:%s", mqtt_host, mqtt_port)

        self.mqtt = MqttBridge(
            host=mqtt_host,
            port=mqtt_port,
            username=mqtt_user,
            password=mqtt_pass,
            topic_prefix=str(self.options.get("mqtt_topic_prefix") or "hthome_energy"),
            storage=self.storage,
            loop=loop,
            on_command=self.handle_mqtt_command,
        )
        self.mqtt.start()

        web_app = create_web_app(self)
        runner = web.AppRunner(web_app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "0.0.0.0", 8099)
        await site.start()
        _LOGGER.info("Ingress Web UI listening on port 8099 (v%s)", ADDON_VERSION)

        has_any_cache = any(
            bool(self.storage.get_entry(code).get("last_updated_kst"))
            for code in ENERGY_TYPES
        )
        if not has_any_cache:
            _LOGGER.info(
                "Cache is empty; scheduling initial %d-year sync in background.",
                self.history_years,
            )
            self.schedule_sync(target="ALL", mode="backfill")
        else:
            _LOGGER.info("Loaded persistent cache; skipping startup API calls (zero reboot delay).")

        sched_task = asyncio.create_task(self._scheduler_loop())
        self._bg_tasks.add(sched_task)

        await self._stop_event.wait()

        sched_task.cancel()
        await runner.cleanup()
        if self.mqtt:
            self.mqtt.stop()
        await self.client.close()

    def stop(self) -> None:
        self._stop_event.set()

    async def handle_mqtt_command(self, cmd: str) -> None:
        if cmd == "sync_all":
            self.schedule_sync(target="ALL", mode="incremental")
        elif cmd == "full_resync":
            self.schedule_sync(target="ALL", mode="full")
        else:
            code = resolve_command_energy(cmd)
            if code:
                self.schedule_sync(target=code, mode="incremental")
            else:
                _LOGGER.warning("Unknown MQTT command: %s", cmd)

    def schedule_sync(
        self,
        target: str = "ALL",
        mode: str = "incremental",
        *,
        year: int | None = None,
        month: int | None = None,
        force: bool = False,
    ) -> bool:
        if self.sync_lock.locked():
            _LOGGER.info(
                "Sync already in progress (%s); ignoring duplicate request.",
                self.current_task,
            )
            return False
        task = asyncio.create_task(
            self.run_sync(target=target, mode=mode, year=year, month=month, force=force)
        )
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return True

    async def run_sync(
        self,
        target: str = "ALL",
        mode: str = "incremental",
        *,
        year: int | None = None,
        month: int | None = None,
        force: bool = False,
    ) -> None:
        if not self.options.get("username") or not self.options.get("password"):
            _LOGGER.error("HT Home credentials are not configured in add-on options.")
            return

        codes = list(ENERGY_TYPES.keys()) if target == "ALL" else [target]
        codes = [c for c in codes if c in ENERGY_TYPES]
        if not codes:
            _LOGGER.warning("Invalid sync target: %s", target)
            return

        now_kr = datetime.now(KST)
        async with self.sync_lock:
            self.current_task = f"{target} ({mode})"
            _LOGGER.info(
                "Starting sync: target=%s mode=%s year=%s month=%s force=%s",
                target,
                mode,
                year,
                month,
                force,
            )
            try:
                for code in codes:
                    updated = False

                    if mode == "year" and year is not None:
                        if not force and year < now_kr.year and self.storage.has_year(code, year):
                            _LOGGER.info("Skipping %s %d (already cached).", code, year)
                            continue
                        self.current_task = f"{code} ({year}년 월간)"
                        res = await self.client.fetch_year(code, year)
                        updated = self.storage.merge_year_monthly(code, year, res, now_kr)

                    elif mode == "month_daily" and year is not None and month is not None:
                        is_cur = year == now_kr.year and month == now_kr.month
                        if (
                            not force
                            and not is_cur
                            and self.storage.has_month_daily(code, year, month)
                        ):
                            _LOGGER.info(
                                "Skipping %s %04d-%02d daily (already cached).",
                                code,
                                year,
                                month,
                            )
                            continue
                        self.current_task = f"{code} ({year}-{month:02d} 일간)"
                        res = await self.client.fetch_month_daily(code, year, month)
                        updated = self.storage.merge_daily_month(
                            code, year, month, res, rollup_monthly=is_cur, now_kr=now_kr
                        )

                    else:
                        # incremental / backfill / full
                        # 1) Always fetch current month daily
                        self.current_task = f"{code} (이번 달 일간)"
                        need_cur_year = (
                            mode == "full"
                            or self.sync_monthly_on_regular
                            or self.storage.needs_current_year_fetch(code, now_kr)
                        )
                        daily_res = await self.client.fetch_month_daily(
                            code, now_kr.year, now_kr.month
                        )
                        if self.storage.merge_daily_month(
                            code,
                            now_kr.year,
                            now_kr.month,
                            daily_res,
                            rollup_monthly=not need_cur_year,
                            now_kr=now_kr,
                        ):
                            updated = True

                        # 2) Current year monthly if needed
                        if need_cur_year:
                            self.current_task = f"{code} ({now_kr.year}년 월간)"
                            yr_res = await self.client.fetch_year(code, now_kr.year)
                            if self.storage.merge_year_monthly(code, now_kr.year, yr_res, now_kr):
                                updated = True

                        # 3) Past years: only missing years (or all history_years on full)
                        if mode == "full":
                            past_years = list(
                                range(now_kr.year - self.history_years + 1, now_kr.year)
                            )
                        else:
                            # On incremental or backfill, only fetch missing past years (zero duplicate!)
                            past_years = self.storage.missing_past_years(
                                code,
                                self.history_years if mode == "backfill" else 2,
                                now_kr,
                            )

                        for py in past_years:
                            self.current_task = f"{code} ({py}년 월간)"
                            py_res = await self.client.fetch_year(code, py)
                            if self.storage.merge_year_monthly(code, py, py_res, now_kr):
                                updated = True

                    if updated and self.mqtt:
                        self.mqtt.publish_energy(code)
            finally:
                # Disconnect completely from HT Home server after every sync cycle
                await self.client.close()
                self.current_task = ""
                _LOGGER.info("Sync finished & HT Home session closed: target=%s mode=%s", target, mode)

    async def _scheduler_loop(self) -> None:
        while not self._stop_event.is_set():
            if self.sync_interval_minutes <= 0:
                await asyncio.sleep(300)
                continue
            await asyncio.sleep(self.sync_interval_minutes * 60)
            if not self._stop_event.is_set():
                self.schedule_sync(target="ALL", mode="incremental")


def load_options() -> dict[str, Any]:
    if OPTIONS_PATH.exists():
        return json.loads(OPTIONS_PATH.read_text(encoding="utf-8"))
    return {}


async def async_main() -> None:
    options = load_options()
    level_name = str(options.get("log_level", "info")).upper()
    log_buffer: deque[str] = deque(maxlen=150)

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(getattr(logging, level_name, logging.INFO))

    stream_h = logging.StreamHandler()
    stream_h.setFormatter(fmt)
    root.addHandler(stream_h)

    buf_h = RingBufferHandler(log_buffer)
    buf_h.setFormatter(fmt)
    root.addHandler(buf_h)

    service = AddonService(options, log_buffer)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, service.stop)
        except NotImplementedError:
            pass

    await service.start()


if __name__ == "__main__":
    asyncio.run(async_main())
