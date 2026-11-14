"""Cover platform (curtain) for the Slzk-zwave integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import SlzkApiError
from .base import SlzkBaseEntity, to_number
from .const import DOMAIN, TYPE_CURTAIN
from .coordinator import SlzkCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置窗帘实体。"""
    coordinator: SlzkCoordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    devices = (coordinator.data or {}).get("devices", [])
    async_add_entities(
        SlzkCover(coordinator, device)
        for device in devices
        if device.get("logicdevicetype") == TYPE_CURTAIN
    )


class SlzkCover(SlzkBaseEntity, CoverEntity):
    """窗帘：开关 + 开合度(0~99)。"""

    _attr_device_class = CoverDeviceClass.CURTAIN
    _attr_supported_features = (
        CoverEntityFeature.OPEN
        | CoverEntityFeature.CLOSE
        | CoverEntityFeature.SET_POSITION
    )

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        channel = device.get("channelid") or 0
        self._attr_unique_id = f"{device.get('devicedbid')}_{channel}_{TYPE_CURTAIN}"
        self._attr_name = device.get("name") or f"窗帘{channel}"

    @property
    def current_cover_position(self) -> int | None:
        percentage = to_number(self._prop("openpercentage"))
        if percentage is None:
            return None
        return max(0, min(100, int(round(percentage))))

    @property
    def is_closed(self) -> bool | None:
        position = self.current_cover_position
        return position is None or position <= 0

    async def async_open_cover(self, **kwargs: Any) -> None:
        await self._operate({"operation": "open"})

    async def async_close_cover(self, **kwargs: Any) -> None:
        await self._operate({"operation": "close"})

    async def async_set_cover_position(self, position: int, **kwargs: Any) -> None:
        value = max(0, min(99, int(round(position / 100 * 99))))
        await self._operate({"operation": "open", "value": value})

    async def _operate(self, command: dict[str, Any]) -> None:
        device = self._slzk_device
        try:
            await self.coordinator.client.operate_device(
                device.get("devicedbid"), device.get("channelid") or 0, command
            )
        except SlzkApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self.coordinator.async_request_refresh()
