"""Async HTTP client for HT Home Energy with incremental queries and rate-limit protection."""

from __future__ import annotations

import asyncio
import logging
import random
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import aiohttp

from .const import TIMEZONE
from .encryption import encrypt_hthome

_LOGGER = logging.getLogger(__name__)
try:
    KST = ZoneInfo(TIMEZONE)
except ZoneInfoNotFoundError:
    KST = timezone(timedelta(hours=9))


class HtHomeClient:
    BASE_URL = "https://www2.hthomeservice.com"
    URL_LOGIN = f"{BASE_URL}/login"
    URL_AUTH = f"{BASE_URL}/isAuthenticated"
    URL_TOKEN = f"{BASE_URL}/getctoctoken"
    URL_DATA_BASE = f"{BASE_URL}/proxy/ctoc/ems/usage/history"

    def __init__(
        self,
        username: str,
        password: str,
        site_id: str,
        dong: str,
        ho: str,
        client_id: str = "HT-WEB",
        request_delay_seconds: float = 3.0,
    ) -> None:
        self._username = username
        self._password = password
        self.site_id = str(site_id)
        self.dong = str(dong)
        self.ho = str(ho)
        self.client_id = client_id or "HT-WEB"
        self.request_delay_seconds = max(1.0, float(request_delay_seconds))
        self.session: aiohttp.ClientSession | None = None
        self.auth_token: str | None = None
        self._has_requested = False

    async def _get_session(self) -> aiohttp.ClientSession:
        if self.session is None or self.session.closed:
            timeout = aiohttp.ClientTimeout(total=20)
            self.session = aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(ssl=False),
                timeout=timeout,
            )
        return self.session

    async def _throttle(self) -> None:
        if self._has_requested:
            jitter = random.uniform(0.0, 0.8)
            await asyncio.sleep(self.request_delay_seconds + jitter)
        self._has_requested = True

    async def async_login(self) -> bool:
        session = await self._get_session()
        headers = {
            "Content-Type": "application/json",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Origin": self.BASE_URL,
            "Referer": f"{self.BASE_URL}/login",
        }
        payload = {
            "id": encrypt_hthome(self._username),
            "password": encrypt_hthome(self._password),
            "rememberMe": False,
        }
        try:
            async with session.post(self.URL_LOGIN, json=payload, headers=headers) as resp:
                if resp.status != 200:
                    _LOGGER.error("HT Home login failed: HTTP %s", resp.status)
                    return False
            async with session.post(self.URL_AUTH, json={}, headers=headers):
                pass

            headers["Referer"] = f"{self.BASE_URL}/"
            token_payload = {
                "siteId": self.site_id,
                "dong": self.dong,
                "ho": self.ho,
                "clientId": self.client_id,
                "uuid": "",
            }
            async with session.post(
                self.URL_TOKEN, json=token_payload, headers=headers
            ) as resp_token:
                token_text = await resp_token.text()
                if resp_token.status == 200 and token_text.strip():
                    self.auth_token = token_text.strip()
                    _LOGGER.info("HT Home login succeeded.")
                    return True
                _LOGGER.error("HT Home token request failed: HTTP %s", resp_token.status)
                return False
        except Exception as err:
            _LOGGER.error("HT Home login exception: %s", err)
            return False

    async def _fetch_period(
        self, energy_code: str, period: str, target_date: date, retry_auth: bool = True
    ) -> dict[str, Any] | None:
        if not self.auth_token:
            ok = await self.async_login()
            if not ok:
                return None

        await self._throttle()
        session = await self._get_session()
        headers = {
            "Referer": f"{self.BASE_URL}/",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
        }
        query_date_str = target_date.strftime("%Y-%m-%d")
        url = (
            f"{self.URL_DATA_BASE}"
            f"?energyType={energy_code}&period={period}&date={query_date_str}"
        )
        _LOGGER.debug("Fetching %s period=%s date=%s", energy_code, period, query_date_str)

        try:
            async with session.get(url, headers=headers) as resp:
                if resp.status in (401, 403) and retry_auth:
                    _LOGGER.warning(
                        "Auth expired on %s (%s), re-logging in...", energy_code, period
                    )
                    self.auth_token = None
                    if await self.async_login():
                        return await self._fetch_period(
                            energy_code, period, target_date, retry_auth=False
                        )
                    return None
                if resp.status != 200:
                    _LOGGER.warning(
                        "Unexpected HTTP %s for %s (%s)", resp.status, energy_code, period
                    )
                    return None
                data = await resp.json(content_type=None)
        except Exception as err:
            _LOGGER.error("Request error for %s (%s): %s", energy_code, period, err)
            return None

        parsed = self._parse_data(data, target_date, period)
        if parsed is None and retry_auth:
            _LOGGER.warning(
                "Invalid payload for %s (%s), re-logging in once...", energy_code, period
            )
            self.auth_token = None
            if await self.async_login():
                return await self._fetch_period(
                    energy_code, period, target_date, retry_auth=False
                )
        return parsed

    async def fetch_energy(
        self,
        energy_code: str,
        *,
        fetch_daily: bool = True,
        fetch_monthly: bool = False,
        fetch_last_year: bool = False,
    ) -> dict[str, Any]:
        """Fetch only the requested period buckets for a single energy type."""
        now_kr = datetime.now(KST)
        today = now_kr.date()
        first_of_month = now_kr.replace(day=1).date()
        try:
            last_year_date = now_kr.replace(year=now_kr.year - 1).date()
        except ValueError:
            last_year_date = now_kr.replace(year=now_kr.year - 1, day=28).date()

        result: dict[str, Any] = {}
        if fetch_daily:
            result["daily"] = await self._fetch_period(energy_code, "MONTH", today)
        if fetch_monthly:
            result["monthly"] = await self._fetch_period(
                energy_code, "YEAR", first_of_month
            )
        if fetch_last_year:
            result["monthly_last_year"] = await self._fetch_period(
                energy_code, "YEAR", last_year_date
            )
        return result

    def _parse_data(
        self, json_data: Any, target_date: date, period: str
    ) -> dict[str, Any] | None:
        try:
            if not isinstance(json_data, dict) or json_data.get("resultStatus") != "success":
                return None

            usage_list = json_data["data"]["usageList"][0]
            display_dates = usage_list["displayDate"]
            usages = usage_list["usage"]

            current_value: float | None = None
            history: dict[str, float] = {}

            for idx, timestamp in enumerate(display_dates):
                dt_obj = datetime.fromtimestamp(timestamp / 1000, KST)
                if period == "YEAR":
                    date_str = dt_obj.strftime("%Y-%m")
                    check_date = dt_obj.replace(day=1).date()
                    comp_target = target_date.replace(day=1)
                else:
                    date_str = dt_obj.strftime("%Y-%m-%d")
                    check_date = dt_obj.date()
                    comp_target = target_date

                raw_val = usages[idx]
                try:
                    usage_val = float(raw_val) if raw_val is not None else 0.0
                except (ValueError, TypeError):
                    usage_val = 0.0

                history[date_str] = usage_val
                if check_date == comp_target:
                    current_value = usage_val

            return {"today": current_value, "history": history}
        except Exception as err:
            _LOGGER.error("Parsing error: %s", err)
            return None

    async def fetch_year(
        self, energy_code: str, year: int
    ) -> dict[str, Any] | None:
        """Fetch all 12 monthly values for a specific calendar year.

        HT Home's period=YEAR endpoint returns the 12 months ending at `date`.
        Use Dec 1 for past years (YYYY-12-01) and current month 1st for current year.
        """
        now_kr = datetime.now(KST)
        if int(year) < now_kr.year:
            target = date(int(year), 12, 1)
        else:
            target = date(int(year), now_kr.month, 1)
        return await self._fetch_period(energy_code, "YEAR", target)

    async def fetch_month_daily(
        self, energy_code: str, year: int, month: int
    ) -> dict[str, Any] | None:
        """Fetch daily values for a specific calendar month."""
        now_kr = datetime.now(KST)
        if int(year) == now_kr.year and int(month) == now_kr.month:
            target = now_kr.date()
        else:
            target = date(int(year), int(month), 1)
        return await self._fetch_period(energy_code, "MONTH", target)

    async def close(self) -> None:
        """Close HTTP session completely and clear auth token."""
        if self.session and not self.session.closed:
            await self.session.close()
        self.session = None
        self.auth_token = None
        self._has_requested = False
