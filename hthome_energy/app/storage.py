"""Persistent JSON archive storage for multi-year HT Home Energy data (schema v2)."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .const import ENERGY_TYPES, MAX_DAILY_HISTORY_DAYS, TIMEZONE

_LOGGER = logging.getLogger(__name__)
try:
    KST = ZoneInfo(TIMEZONE)
except ZoneInfoNotFoundError:
    KST = timezone(timedelta(hours=9))


class EnergyCacheStorage:
    """Stores multi-year monthly and full daily history on /data with zero duplicate fetches."""

    SCHEMA_VERSION = 2

    def __init__(self, path: str | Path = "/data/cache.json") -> None:
        self.path = Path(path)
        self.data: dict[str, Any] = {"version": self.SCHEMA_VERSION, "energies": {}}
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self._ensure_schema()
            return
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("energies"), dict):
                self.data = loaded
        except Exception as err:
            _LOGGER.warning("Failed to load cache %s, starting fresh: %s", self.path, err)
            self.data = {"version": self.SCHEMA_VERSION, "energies": {}}
        self._migrate_and_ensure_schema()

    def _migrate_and_ensure_schema(self) -> None:
        """Migrate v1 cache (monthly + monthly_last_year) into unified multi-year v2 archive."""
        changed = self.data.get("version") != self.SCHEMA_VERSION
        self.data["version"] = self.SCHEMA_VERSION
        energies = self.data.setdefault("energies", {})

        for code in ENERGY_TYPES:
            entry = energies.setdefault(code, {})
            entry.setdefault("daily", {})
            monthly = entry.setdefault("monthly", {})
            fetched_years = set(entry.get("fetched_years") or [])
            fetched_months = set(entry.get("fetched_months") or [])

            # Migrate v1 monthly_last_year into unified monthly map
            old_last_year = entry.pop("monthly_last_year", None)
            if isinstance(old_last_year, dict):
                for k, v in old_last_year.items():
                    if k not in monthly:
                        monthly[k] = float(v)
                changed = True

            old_my = entry.pop("monthly_year", None)
            if isinstance(old_my, int):
                fetched_years.add(old_my)
                changed = True

            old_ly = entry.pop("last_year_fetched", None)
            if isinstance(old_ly, int):
                fetched_years.add(old_ly)
                changed = True

            entry["fetched_years"] = sorted(fetched_years)
            entry["fetched_months"] = sorted(fetched_months)
            entry.setdefault("last_updated_kst", None)

        if changed and self.path.exists():
            self.save()

    def _ensure_schema(self) -> None:
        self._migrate_and_ensure_schema()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.path)

    def get_entry(self, energy_code: str) -> dict[str, Any]:
        self._ensure_schema()
        return self.data["energies"][energy_code]

    def has_year(self, energy_code: str, year: int) -> bool:
        entry = self.get_entry(energy_code)
        return int(year) in (entry.get("fetched_years") or [])

    def has_month_daily(self, energy_code: str, year: int, month: int) -> bool:
        entry = self.get_entry(energy_code)
        ym = f"{int(year):04d}-{int(month):02d}"
        return ym in (entry.get("fetched_months") or [])

    def missing_past_years(
        self, energy_code: str, history_years: int, now_kr: datetime | None = None
    ) -> list[int]:
        """Return past years (excluding current year) not yet cached within history_years."""
        now_kr = now_kr or datetime.now(KST)
        span = max(1, int(history_years))
        start_year = now_kr.year - span + 1
        return [
            y
            for y in range(start_year, now_kr.year)
            if not self.has_year(energy_code, y)
        ]

    def needs_current_year_fetch(
        self, energy_code: str, now_kr: datetime | None = None
    ) -> bool:
        now_kr = now_kr or datetime.now(KST)
        entry = self.get_entry(energy_code)
        if not self.has_year(energy_code, now_kr.year):
            return True
        if now_kr.month > 1:
            prev_ym = f"{now_kr.year:04d}-{now_kr.month - 1:02d}"
            if prev_ym not in entry.get("monthly", {}):
                return True
        return False

    def merge_daily_month(
        self,
        energy_code: str,
        year: int,
        month: int,
        daily_payload: dict[str, Any] | None,
        *,
        rollup_monthly: bool = True,
        now_kr: datetime | None = None,
    ) -> bool:
        """Merge one month's daily readings into permanent archive without trimming old days."""
        if not isinstance(daily_payload, dict) or not isinstance(
            daily_payload.get("history"), dict
        ):
            return False

        now_kr = now_kr or datetime.now(KST)
        entry = self.get_entry(energy_code)
        daily_map: dict[str, float] = entry["daily"]
        for k, v in daily_payload["history"].items():
            daily_map[k] = float(v)
        entry["daily"] = dict(sorted(daily_map.items()))

        ym = f"{int(year):04d}-{int(month):02d}"
        is_current_month = year == now_kr.year and month == now_kr.month

        # Mark past months as permanently fetched so they are never re-queried
        if not is_current_month:
            fm = set(entry.get("fetched_months") or [])
            fm.add(ym)
            entry["fetched_months"] = sorted(fm)

        if rollup_monthly and is_current_month:
            prefix = f"{ym}-"
            month_sum = sum(
                float(v) for k, v in entry["daily"].items() if k.startswith(prefix)
            )
            entry["monthly"][ym] = round(month_sum, 3)
            entry["monthly"] = dict(sorted(entry["monthly"].items()))

        entry["last_updated_kst"] = now_kr.strftime("%Y-%m-%d %H:%M:%S")
        self.save()
        return True

    def merge_year_monthly(
        self,
        energy_code: str,
        year: int,
        monthly_payload: dict[str, Any] | None,
        now_kr: datetime | None = None,
    ) -> bool:
        """Merge a full year's monthly readings into permanent archive."""
        if not isinstance(monthly_payload, dict) or not isinstance(
            monthly_payload.get("history"), dict
        ):
            return False

        now_kr = now_kr or datetime.now(KST)
        entry = self.get_entry(energy_code)
        year_prefix = f"{int(year):04d}-"
        monthly_map: dict[str, float] = entry["monthly"]
        count = 0
        for k, v in monthly_payload["history"].items():
            if k.startswith(year_prefix):
                monthly_map[k] = float(v)
                count += 1

        if count == 0:
            _LOGGER.warning(
                "No %d-xx monthly records in API response for %s (returned keys: %s)",
                year,
                energy_code,
                sorted(monthly_payload["history"].keys())[:5],
            )
            return False

        _LOGGER.info("Stored %d monthly records for %s (%d)", count, energy_code, year)

        entry["monthly"] = dict(sorted(monthly_map.items()))
        fy = set(entry.get("fetched_years") or [])
        fy.add(int(year))
        entry["fetched_years"] = sorted(fy)
        entry["last_updated_kst"] = now_kr.strftime("%Y-%m-%d %H:%M:%S")
        self.save()
        return True

    def available_years(self, energy_code: str) -> list[int]:
        entry = self.get_entry(energy_code)
        years: set[int] = set(entry.get("fetched_years") or [])
        for k in entry.get("monthly", {}):
            if len(k) >= 4 and k[:4].isdigit():
                years.add(int(k[:4]))
        for k in entry.get("daily", {}):
            if len(k) >= 4 and k[:4].isdigit():
                years.add(int(k[:4]))
        return sorted(years, reverse=True)

    def available_daily_months(self, energy_code: str) -> list[str]:
        entry = self.get_entry(energy_code)
        months: set[str] = set(entry.get("fetched_months") or [])
        for k in entry.get("daily", {}):
            if len(k) >= 7:
                months.add(k[:7])
        return sorted(months, reverse=True)

    def get_year_monthly_series(self, energy_code: str, year: int) -> list[dict[str, Any]]:
        entry = self.get_entry(energy_code)
        monthly_map: dict[str, float] = entry.get("monthly", {})
        return [
            {
                "month": m,
                "date": f"{int(year):04d}-{m:02d}",
                "value": float(monthly_map.get(f"{int(year):04d}-{m:02d}", 0.0)),
                "has_data": f"{int(year):04d}-{m:02d}" in monthly_map,
            }
            for m in range(1, 13)
        ]

    def get_month_daily_series(
        self, energy_code: str, year: int, month: int
    ) -> list[dict[str, Any]]:
        entry = self.get_entry(energy_code)
        daily_map: dict[str, float] = entry.get("daily", {})
        prefix = f"{int(year):04d}-{int(month):02d}-"
        return [
            {"date": k, "day": int(k[8:10]), "value": float(v)}
            for k, v in sorted(daily_map.items())
            if k.startswith(prefix)
        ]

    def build_sensor_payloads(
        self, energy_code: str, now_kr: datetime | None = None
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return (daily_payload, monthly_payload) for HA MQTT Discovery (current + last year)."""
        now_kr = now_kr or datetime.now(KST)
        entry = self.get_entry(energy_code)
        today_key = now_kr.strftime("%Y-%m-%d")
        month_key = now_kr.strftime("%Y-%m")
        last_updated = entry.get("last_updated_kst") or ""

        # Keep MQTT daily attribute compact (last 65 days) while archive keeps everything!
        cutoff = (now_kr.date() - timedelta(days=MAX_DAILY_HISTORY_DAYS)).strftime("%Y-%m-%d")
        daily_map: dict[str, float] = entry.get("daily", {})
        daily_val = float(daily_map.get(today_key, 0.0))
        daily_history = [
            {"date": k, "value": v}
            for k, v in sorted(daily_map.items())
            if k >= cutoff
        ]

        monthly_map: dict[str, float] = entry.get("monthly", {})
        monthly_val = float(monthly_map.get(month_key, 0.0))
        cur_year_prefix = f"{now_kr.year:04d}-"
        last_year_prefix = f"{now_kr.year - 1:04d}-"

        monthly_history = [
            {"date": k, "value": v}
            for k, v in sorted(monthly_map.items())
            if k.startswith(cur_year_prefix)
        ]
        last_year_history = [
            {"date": k, "value": v}
            for k, v in sorted(monthly_map.items())
            if k.startswith(last_year_prefix)
        ]

        return (
            {
                "state": daily_val,
                "attributes": {
                    "last_updated_kst": last_updated,
                    "history": daily_history,
                },
            },
            {
                "state": monthly_val,
                "attributes": {
                    "last_updated_kst": last_updated,
                    "history": monthly_history,
                    "history_bf": last_year_history,
                },
            },
        )
