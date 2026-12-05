"""MQTT Discovery & state publisher for HT Home Energy Add-on."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import paho.mqtt.client as mqtt

from .const import ADDON_VERSION, ENERGY_META, ENERGY_TYPES, SUFFIX_TO_CODE
from .storage import EnergyCacheStorage

_LOGGER = logging.getLogger(__name__)

CommandCallback = Callable[[str], Awaitable[None]]


class MqttBridge:
    """Publishes HA MQTT Discovery configs, retained sensor states, and listens for button commands."""

    def __init__(
        self,
        host: str,
        port: int,
        username: str | None,
        password: str | None,
        topic_prefix: str,
        storage: EnergyCacheStorage,
        loop: asyncio.AbstractEventLoop,
        on_command: CommandCallback,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.username = username or None
        self.password = password or None
        self.prefix = (topic_prefix or "hthome_energy").strip("/")
        self.storage = storage
        self.loop = loop
        self.on_command = on_command
        self.connected = False

        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"{self.prefix}_addon",
        )
        if self.username:
            self._client.username_pw_set(self.username, self.password)

        self._client.will_set(
            f"{self.prefix}/availability", payload="offline", qos=1, retain=True
        )
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._client.reconnect_delay_set(min_delay=2, max_delay=60)

    def start(self) -> None:
        _LOGGER.info("Connecting to MQTT broker %s:%s ...", self.host, self.port)
        self._client.connect_async(self.host, self.port, keepalive=60)
        self._client.loop_start()

    def stop(self) -> None:
        try:
            if self.connected:
                self._client.publish(
                    f"{self.prefix}/availability", "offline", qos=1, retain=True
                )
            self._client.loop_stop()
            self._client.disconnect()
        except Exception as err:
            _LOGGER.debug("MQTT stop error: %s", err)

    def _device_info(self) -> dict[str, Any]:
        return {
            "identifiers": [f"{self.prefix}_addon"],
            "name": "HT Home Energy",
            "manufacturer": "HT Home",
            "model": "HT Home Energy Add-on",
            "sw_version": ADDON_VERSION,
        }

    def _on_connect(self, client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any) -> None:
        if reason_code == 0 or str(reason_code) == "Success":
            self.connected = True
            _LOGGER.info("Connected to MQTT broker %s:%s", self.host, self.port)
            client.subscribe(f"{self.prefix}/command/+", qos=1)
            client.subscribe("homeassistant/status", qos=1)
            client.publish(f"{self.prefix}/availability", "online", qos=1, retain=True)
            self.publish_discovery()
            self.publish_all_states()
        else:
            self.connected = False
            _LOGGER.error("MQTT connection failed: %s", reason_code)

    def _on_disconnect(self, client: mqtt.Client, userdata: Any, disconnect_flags: Any, reason_code: Any, properties: Any) -> None:
        self.connected = False
        _LOGGER.warning("Disconnected from MQTT broker (%s)", reason_code)

    def _on_message(self, client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        topic = msg.topic
        payload = msg.payload.decode("utf-8", errors="replace").strip()
        if topic == "homeassistant/status" and payload == "online":
            _LOGGER.info("Home Assistant came online; republishing discovery & cached states.")
            self.publish_discovery()
            self.publish_all_states()
            return

        prefix_cmd = f"{self.prefix}/command/"
        if topic.startswith(prefix_cmd):
            cmd = topic[len(prefix_cmd) :]
            _LOGGER.info("Received MQTT command: %s", cmd)
            asyncio.run_coroutine_threadsafe(self.on_command(cmd), self.loop)

    def publish_discovery(self) -> None:
        device = self._device_info()
        avail_topic = f"{self.prefix}/availability"

        # 1. Sensors (10 total: daily + monthly for 5 energy types)
        for code, meta in ENERGY_META.items():
            suffix = meta["suffix"]
            label_ko = meta["label_ko"]
            unit = meta["unit"]
            device_class = meta["device_class"]
            icon = meta["icon"]

            # Daily sensor -> sensor.hthome_energy_<suffix>
            daily_id = f"hthome_energy_{suffix}"
            daily_cfg = {
                "name": f"{label_ko} 일간 사용량",
                "default_entity_id": f"sensor.{daily_id}",
                "unique_id": f"{self.prefix}_{suffix}_daily",
                "state_topic": f"{self.prefix}/{suffix}/state",
                "json_attributes_topic": f"{self.prefix}/{suffix}/attributes",
                "availability_topic": avail_topic,
                "unit_of_measurement": unit,
                "device_class": device_class,
                "state_class": "total_increasing",
                "icon": icon,
                "device": device,
            }
            self._client.publish(
                f"homeassistant/sensor/{self.prefix}/{suffix}_daily/config",
                json.dumps(daily_cfg, ensure_ascii=False),
                qos=1,
                retain=True,
            )

            # Monthly sensor -> sensor.hthome_energy_<suffix>_monthly
            monthly_id = f"hthome_energy_{suffix}_monthly"
            monthly_cfg = {
                "name": f"{label_ko} 월간 사용량",
                "default_entity_id": f"sensor.{monthly_id}",
                "unique_id": f"{self.prefix}_{suffix}_monthly",
                "state_topic": f"{self.prefix}/{suffix}_monthly/state",
                "json_attributes_topic": f"{self.prefix}/{suffix}_monthly/attributes",
                "availability_topic": avail_topic,
                "unit_of_measurement": unit,
                "device_class": device_class,
                "state_class": "total_increasing",
                "icon": icon,
                "device": device,
            }
            self._client.publish(
                f"homeassistant/sensor/{self.prefix}/{suffix}_monthly/config",
                json.dumps(monthly_cfg, ensure_ascii=False),
                qos=1,
                retain=True,
            )

        # 2. Action Buttons (sync_all, full_resync, + 5 per-energy sync buttons)
        buttons: list[tuple[str, str, str]] = [
            ("sync_all", "전체 증분 동기화 (이번 달)", "mdi:refresh"),
            ("full_resync", "전체 새로 가져오기 (전년도 포함)", "mdi:database-refresh"),
        ]
        for code, meta in ENERGY_META.items():
            buttons.append(
                (
                    f"sync_{meta['suffix']}",
                    f"{meta['label_ko']} 갱신",
                    meta["icon"],
                )
            )

        for cmd_key, btn_name, btn_icon in buttons:
            btn_cfg = {
                "name": btn_name,
                "default_entity_id": f"button.hthome_energy_{cmd_key}",
                "unique_id": f"{self.prefix}_btn_{cmd_key}",
                "command_topic": f"{self.prefix}/command/{cmd_key}",
                "payload_press": "PRESS",
                "availability_topic": avail_topic,
                "icon": btn_icon,
                "device": device,
            }
            self._client.publish(
                f"homeassistant/button/{self.prefix}/{cmd_key}/config",
                json.dumps(btn_cfg, ensure_ascii=False),
                qos=1,
                retain=True,
            )

    def publish_energy(self, energy_code: str) -> None:
        if not self.connected:
            return
        suffix = ENERGY_TYPES[energy_code]
        daily_payload, monthly_payload = self.storage.build_sensor_payloads(energy_code)

        self._client.publish(
            f"{self.prefix}/{suffix}/state",
            str(daily_payload["state"]),
            qos=1,
            retain=True,
        )
        self._client.publish(
            f"{self.prefix}/{suffix}/attributes",
            json.dumps(daily_payload["attributes"], ensure_ascii=False),
            qos=1,
            retain=True,
        )
        self._client.publish(
            f"{self.prefix}/{suffix}_monthly/state",
            str(monthly_payload["state"]),
            qos=1,
            retain=True,
        )
        self._client.publish(
            f"{self.prefix}/{suffix}_monthly/attributes",
            json.dumps(monthly_payload["attributes"], ensure_ascii=False),
            qos=1,
            retain=True,
        )

    def publish_all_states(self) -> None:
        for code in ENERGY_TYPES:
            self.publish_energy(code)


def resolve_command_energy(cmd: str) -> str | None:
    if cmd.startswith("sync_"):
        return SUFFIX_TO_CODE.get(cmd[5:])
    return None
