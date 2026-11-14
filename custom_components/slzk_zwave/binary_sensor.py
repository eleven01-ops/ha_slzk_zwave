"""Binary sensor platform for the Slzk-zwave integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .base import SlzkBaseEntity, display_name, parse_on_off
from .const import DOMAIN, TYPE_DOOR_WINDOW, TYPE_MOTION, TYPE_SMOKE
from .coordinator import SlzkCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置二进制传感器实体。"""
    coordinator: SlzkCoordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    entities: list[BinarySensorEntity] = []
    for device in (coordinator.data or {}).get("devices", []):
        logicdevicetype = device.get("logicdevicetype")
        if logicdevicetype == TYPE_MOTION:
            entities.append(SlzkMotionSensor(coordinator, device))
        elif logicdevicetype == TYPE_DOOR_WINDOW:
            entities.append(SlzkDoorWindowSensor(coordinator, device))
        elif logicdevicetype == TYPE_SMOKE:
            entities.append(SlzkSmokeSensor(coordinator, device))
    async_add_entities(entities)


class SlzkMotionSensor(SlzkBaseEntity, BinarySensorEntity):
    """移动感应：on/tamper 视为检测到。"""

    _attr_device_class = BinarySensorDeviceClass.MOTION

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = (
            f"{device.get('devicedbid')}_{device.get('channelid') or 0}_motion"
        )
        self._attr_name = display_name(device, "移动")

    @property
    def is_on(self) -> bool | None:
        # 注意：云端属性名存在拼写变体 statuts/status
        raw = self._prop("statuts", self._prop("status"))
        return parse_on_off(raw, on_extra=("tamper",))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = super().extra_state_attributes
        attrs["motion_status"] = self._prop("statuts", self._prop("status"))
        return attrs


class SlzkDoorWindowSensor(SlzkBaseEntity, BinarySensorEntity):
    """门窗磁：status=on 表示打开。"""

    _attr_device_class = BinarySensorDeviceClass.DOOR

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = (
            f"{device.get('devicedbid')}_{device.get('channelid') or 0}_doorwindow"
        )
        self._attr_name = display_name(device, "门窗")

    @property
    def is_on(self) -> bool | None:
        return parse_on_off(self._prop("status"))


class SlzkSmokeSensor(SlzkBaseEntity, BinarySensorEntity):
    """烟感：优先取报警类字段，云端无报警字段时状态未知。"""

    _attr_device_class = BinarySensorDeviceClass.SMOKE

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = (
            f"{device.get('devicedbid')}_{device.get('channelid') or 0}_smoke"
        )
        self._attr_name = display_name(device, "烟雾")

    @property
    def is_on(self) -> bool | None:
        raw = self._prop("alarm", self._prop("smoke", self._prop("status")))
        return parse_on_off(raw)
