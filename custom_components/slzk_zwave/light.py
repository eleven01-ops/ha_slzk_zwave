"""Light platform (dimmer) for the Slzk-zwave integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import SlzkApiError
from .base import SlzkBaseEntity, to_number
from .const import DOMAIN, TYPE_DIMMER
from .coordinator import SlzkCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置可调灯实体。"""
    coordinator: SlzkCoordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    devices = (coordinator.data or {}).get("devices", [])
    async_add_entities(
        SlzkLight(coordinator, device)
        for device in devices
        if device.get("logicdevicetype") == TYPE_DIMMER
    )


class SlzkLight(SlzkBaseEntity, LightEntity):
    """可调灯：开关 + 亮度(0~99)。"""

    _attr_supported_color_modes = {ColorMode.ONOFF, ColorMode.BRIGHTNESS}

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        channel = device.get("channelid") or 0
        self._attr_unique_id = f"{device.get('devicedbid')}_{channel}_{TYPE_DIMMER}"
        self._attr_name = device.get("name") or f"调光{channel}"

    @property
    def is_on(self) -> bool | None:
        percentage = to_number(self._prop("openpercentage"))
        if percentage is None:
            return None
        return percentage > 0

    @property
    def brightness(self) -> int | None:
        percentage = to_number(self._prop("openpercentage"))
        if percentage is None:
            return None
        return max(0, min(255, int(round(percentage / 99 * 255))))

    async def async_turn_on(self, brightness: int | None = None, **kwargs: Any) -> None:
        if brightness is None:
            await self._operate({"operation": "open"})
        else:
            value = max(0, min(99, int(round(brightness / 255 * 99))))
            await self._operate({"operation": "open", "value": value})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._operate({"operation": "close"})

    async def _operate(self, command: dict[str, Any]) -> None:
        device = self._slzk_device
        try:
            await self.coordinator.client.operate_device(
                device.get("devicedbid"), device.get("channelid") or 0, command
            )
        except SlzkApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self.coordinator.async_request_refresh()
