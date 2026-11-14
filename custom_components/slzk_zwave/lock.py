"""Lock platform for the Slzk-zwave integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.lock import LockEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import SlzkApiError
from .base import SlzkBaseEntity, parse_on_off
from .const import DOMAIN, TYPE_LOCK
from .coordinator import SlzkCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置门锁实体。"""
    coordinator: SlzkCoordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    devices = (coordinator.data or {}).get("devices", [])
    async_add_entities(
        SlzkLock(coordinator, device)
        for device in devices
        if device.get("logicdevicetype") == TYPE_LOCK
    )


class SlzkLock(SlzkBaseEntity, LockEntity):
    """门锁：locked=true 表示已落锁。"""

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        channel = device.get("channelid") or 0
        self._attr_unique_id = f"{device.get('devicedbid')}_{channel}_{TYPE_LOCK}"
        self._attr_name = device.get("name") or f"门锁{channel}"

    @property
    def is_locked(self) -> bool | None:
        return parse_on_off(self._prop("locked"))

    async def async_lock(self, **kwargs: Any) -> None:
        await self._operate({"operation": "doorlockclose"})

    async def async_unlock(self, **kwargs: Any) -> None:
        await self._operate({"operation": "doorlockopen"})

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = super().extra_state_attributes
        attrs["locked_from_inside"] = parse_on_off(self._prop("lockedfrominside"))
        return attrs

    async def _operate(self, command: dict[str, Any]) -> None:
        device = self._slzk_device
        try:
            await self.coordinator.client.operate_device(
                device.get("devicedbid"), device.get("channelid") or 0, command
            )
        except SlzkApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self.coordinator.async_request_refresh()
