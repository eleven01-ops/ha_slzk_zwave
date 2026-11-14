"""Switch platform for the Slzk-zwave integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import SlzkApiError
from .base import SlzkBaseEntity, parse_on_off
from .const import DOMAIN, TYPE_SWITCH
from .coordinator import SlzkCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置开关实体。"""
    coordinator: SlzkCoordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    devices = (coordinator.data or {}).get("devices", [])
    async_add_entities(
        SlzkSwitch(coordinator, device)
        for device in devices
        if device.get("logicdevicetype") == TYPE_SWITCH
    )


class SlzkSwitch(SlzkBaseEntity, SwitchEntity):
    """Z-Wave 开关。"""

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        channel = device.get("channelid") or 0
        self._attr_unique_id = f"{device.get('devicedbid')}_{channel}_{TYPE_SWITCH}"
        self._attr_name = device.get("name") or f"开关{channel}"

    @property
    def is_on(self) -> bool | None:
        return parse_on_off(self._prop("status"))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._operate({"operation": "open"})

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
