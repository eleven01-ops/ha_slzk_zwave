"""DataUpdateCoordinator for the Slzk-zwave integration."""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import Any, Callable

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SlzkApiClient, SlzkApiError, SlzkAuthError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


def process_logicdevices(
    logicdevices: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]]]:
    """按 (devicedbid, channelid, logicdevicetype) 去重，并按 devicedbid 分组。

    同一 devicedbid 下的多个逻辑设备（多通道、多传感器）会被聚合为
    同一个 HA 设备（device registry），各自的实体挂在该设备下。
    """
    entities: dict[tuple, dict[str, Any]] = {}
    groups: dict[int, dict[str, Any]] = {}
    for item in logicdevices:
        devicedbid = item.get("devicedbid")
        logicdevicetype = item.get("logicdevicetype")
        if not devicedbid or not logicdevicetype:
            continue
        # properties 可能是 JSON 字符串，统一转为 dict
        properties = item.get("properties")
        if isinstance(properties, str):
            try:
                properties = json.loads(properties)
            except json.JSONDecodeError:
                properties = {}
        normalized = {**item, "properties": properties or {}}
        key = (devicedbid, item.get("channelid") or 0, logicdevicetype)
        entities[key] = normalized
        if devicedbid not in groups:
            groups[devicedbid] = {
                "devicedbid": devicedbid,
                "name": item.get("name") or item.get("deviceid") or str(devicedbid),
                "deviceid": item.get("deviceid") or "",
                # 注意：云端字段名是 marjortype（带 r），不是 majortype
                "majortype": item.get("marjortype") or "",
            }
    return list(entities.values()), groups


def build_data_signature(data: dict[str, Any]) -> tuple:
    """构建实体集合签名，用于检测设备/情景的增删。"""
    device_keys = tuple(
        sorted(
            (
                item.get("devicedbid"),
                item.get("channelid") or 0,
                item.get("logicdevicetype"),
            )
            for item in data.get("devices", [])
        )
    )
    scene_keys = tuple(
        sorted(str(scene.get("scenedbid")) for scene in data.get("scenes", []))
    )
    return (device_keys, scene_keys)


class SlzkCoordinator(DataUpdateCoordinator):
    """定时从 SLZK 云端拉取情景列表与逻辑设备列表。"""

    def __init__(
        self, hass: HomeAssistant, client: SlzkApiClient, update_interval: int
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} coordinator",
            update_interval=timedelta(seconds=update_interval),
        )
        self.client = client
        self._data_signature: tuple | None = None
        # 设备/情景增删时由 __init__.py 注入，用于重载配置条目重建实体
        self.entities_changed_callback: Callable[[], None] | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            logicdevices = await self.client.get_logicdevices()
            scenes = await self.client.get_scenes()
        except SlzkAuthError as exc:
            # 会话过期自动重登录仍失败：触发 reauth，HA 会弹出登录框
            raise ConfigEntryAuthFailed(f"登录失败: {exc}") from exc
        except SlzkApiError as exc:
            raise UpdateFailed(str(exc)) from exc

        devices, groups = process_logicdevices(logicdevices)
        data: dict[str, Any] = {
            "devices": devices,
            "device_groups": groups,
            "scenes": scenes,
        }

        signature = build_data_signature(data)
        if (
            self._data_signature is not None
            and signature != self._data_signature
            and self.entities_changed_callback is not None
        ):
            # 设备/情景有增删时重载配置条目以重建实体
            self.entities_changed_callback()
        self._data_signature = signature
        return data
