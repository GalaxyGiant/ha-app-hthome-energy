"""Persistent JSON cache for incremental HT Home Energy synchronization."""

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
    """Stores energy usage history on /data so reboots require zero API calls."""

    def __init__(self, path: str | Path = "/data/cache.json") -> None:
        self.path = Path(path)
        self.data: dict[str, Any] = {"version": 1, "energies": {}}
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
            self.data = {"version": 1, "energies": {}}
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        energies = self.data.setdefault("energies", {})
        for code in ENERGY_TYPES:
            entry = energies.setdefault(code, {})
            entry.setdefault("daily", {})
            entry.setdefault("monthly", {})
            entry.setdefault("monthly_last_year", {})
            entry.setdefault("monthly_year", None)
            entry.setdefault("last_year_fetched", None)
            entry.setdefault("last_updated_kst", None)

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

    def needs_monthly_fetch(self, energy_code: str, now_kr: datetime | None = None) -> bool:
        now_kr = now_kr or datetime.now(KST)
        entry = self.get_entry(energy_code)
        if entry.get("monthly_year") != now_kr.year:
            return True
        if not entry.get("monthly"):
            return True
        # Ensure previous months of current year exist (e.g., on month rollover)
        if now_kr.month > 1:
            prev_month_key = f"{now_kr.year:04d}-{now_kr.month - 1:02d}"
            if prev_month_key not in entry["monthly"]:
                return True
        return False

    def needs_last_year_fetch(
        self, energy_code: str, now_kr: datetime | None = None
    ) -> bool:
        now_kr = now_kr or datetime.now(KST)
        entry = self.get_entry(energy_code)
        return (
            entry.get("last_year_fetched") != now_kr.year - 1
            or not entry.get("monthly_last_year")
        )

    def merge_result(
        self,
        energy_code: str,
        fetched: dict[str, Any],
        now_kr: datetime | None = None,
    ) -> bool:
        """Merge newly fetched buckets into persistent cache. Returns True if any data updated."""
        now_kr = now_kr or datetime.now(KST)
        entry = self.get_entry(energy_code)
        updated = False

        # 1. Merge daily (keep up to MAX_DAILY_HISTORY_DAYS so 30-day charts never break on month 1st)
        daily_payload = fetched.get("daily")
        if isinstance(daily_payload, dict) and isinstance(daily_payload.get("history"), dict):
            daily_map: dict[str, float] = entry["daily"]
            for k, v in daily_payload["history"].items():
                daily_map[k] = float(v)
            cutoff = (now_kr.date() - timedelta(days=MAX_DAILY_HISTORY_DAYS)).strftime("%Y-%m-%d")
            entry["daily"] = {k: v for k, v in sorted(daily_map.items()) if k >= cutoff}
            updated = True

        # 2. Merge current-year monthly
        monthly_payload = fetched.get("monthly")
        if isinstance(monthly_payload, dict) and isinstance(
            monthly_payload.get("history"), dict
        ):
            cur_year_prefix = f"{now_kr.year:04d}-"
            entry["monthly"] = {
                k: float(v)
                for k, v in sorted(monthly_payload["history"].items())
                if k.startswith(cur_year_prefix)
            }
            entry["monthly_year"] = now_kr.year
            updated = True
        elif updated:
            # No YEAR query this round: roll up current month's daily sum into monthly[YYYY-MM]
            cur_month_key = now_kr.strftime("%Y-%m")
            cur_month_prefix = f"{cur_month_key}-"
            month_sum = sum(
                float(v)
                for k, v in entry["daily"].items()
                if k.startswith(cur_month_prefix)
            )
            entry["monthly"][cur_month_key] = round(month_sum, 3)

        # 3. Merge last-year monthly
        last_year_payload = fetched.get("monthly_last_year")
        if isinstance(last_year_payload, dict) and isinstance(
            last_year_payload.get("history"), dict
        ):
            last_year_prefix = f"{now_kr.year - 1:04d}-"
            entry["monthly_last_year"] = {
                k: float(v)
                for k, v in sorted(last_year_payload["history"].items())
                if k.startswith(last_year_prefix)
            }
            entry["last_year_fetched"] = now_kr.year - 1
            updated = True

        if updated:
            entry["last_updated_kst"] = now_kr.strftime("%Y-%m-%d %H:%M:%S")
            self.save()
        return updated

    def build_sensor_payloads(
        self, energy_code: str, now_kr: datetime | None = None
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return (daily_payload, monthly_payload) matching hthome_energy sensor schema."""
        now_kr = now_kr or datetime.now(KST)
        entry = self.get_entry(energy_code)
        today_key = now_kr.strftime("%Y-%m-%d")
        month_key = now_kr.strftime("%Y-%m")
        last_updated = entry.get("last_updated_kst") or ""

        daily_map: dict[str, float] = entry.get("daily", {})
        daily_val = float(daily_map.get(today_key, 0.0))
        daily_history = [
            {"date": k, "value": v} for k, v in sorted(daily_map.items())
        ]

        monthly_map: dict[str, float] = entry.get("monthly", {})
        monthly_val = float(monthly_map.get(month_key, 0.0))
        monthly_history = [
            {"date": k, "value": v} for k, v in sorted(monthly_map.items())
        ]
        last_year_map: dict[str, float] = entry.get("monthly_last_year", {})
        last_year_history = [
            {"date": k, "value": v} for k, v in sorted(last_year_map.items())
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
