"""Constants for HT Home Energy Add-on."""

from __future__ import annotations

ADDON_VERSION = "1.1.0"
TIMEZONE = "Asia/Seoul"

# API energyType -> entity suffix
ENERGY_TYPES: dict[str, str] = {
    "HEATING": "heating",
    "WATER": "water",
    "GAS": "gas",
    "HOTWATER": "hot_water",
    "ELEC": "electric",
}

SUFFIX_TO_CODE: dict[str, str] = {v: k for k, v in ENERGY_TYPES.items()}

ENERGY_META: dict[str, dict[str, str]] = {
    "HEATING": {
        "suffix": "heating",
        "label_ko": "난방",
        "label_en": "Heating",
        "unit": "m³",
        "device_class": "water",
        "icon": "mdi:fire",
    },
    "WATER": {
        "suffix": "water",
        "label_ko": "수도",
        "label_en": "Water",
        "unit": "m³",
        "device_class": "water",
        "icon": "mdi:water",
    },
    "GAS": {
        "suffix": "gas",
        "label_ko": "가스",
        "label_en": "Gas",
        "unit": "m³",
        "device_class": "gas",
        "icon": "mdi:meter-gas",
    },
    "HOTWATER": {
        "suffix": "hot_water",
        "label_ko": "온수",
        "label_en": "Hot water",
        "unit": "m³",
        "device_class": "water",
        "icon": "mdi:water-boiler",
    },
    "ELEC": {
        "suffix": "electric",
        "label_ko": "전기",
        "label_en": "Electric",
        "unit": "kWh",
        "device_class": "energy",
        "icon": "mdi:lightning-bolt",
    },
}

MAX_DAILY_HISTORY_DAYS = 65
