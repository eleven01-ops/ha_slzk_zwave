"""Climate platform (aircondition) for the Slzk-zwave integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    FAN_HIGH,
    FAN_LOW,
    FAN_MEDIUM,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PRECISION_WHOLE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

try:
    from homeassistant.components.climate import FAN_AUTO
except ImportError:
    from homeassistant.components.climate.const import FAN_ON as FAN_AUTO

from .api import SlzkApiError
from .base import SlzkBaseEntity, to_number
from .const import DOMAIN, TYPE_AIRCONDITION
from .coordinator import SlzkCoordinator

# 属性 mode 值 → HVAC 模式
PROP_MODE_TO_HVAC = {
    "hot": HVACMode.HEAT,
    "cold": HVACMode.COOL,
    "auto": HVACMode.AUTO,
    "dry": HVACMode.DRY,
    "fan": HVACMode.FAN_ONLY,
}

# HVAC 模式 ↔ 操作接口 mode 编码
HVAC_TO_MODE_CODE = {
    HVACMode.HEAT: 1,
    HVACMode.COOL: 2,
    HVACMode.AUTO: 3,
    HVACMode.FAN_ONLY: 6,
    HVACMode.DRY: 8,
}
MODE_CODE_TO_HVAC = {code: mode for mode, code in HVAC_TO_MODE_CODE.items()}

# 属性 fanmode 值（字符串或数字）→ HA 风速模式
PROP_FAN_TO_FAN_MODE = {
    "auto": FAN_AUTO,
    "0": FAN_AUTO,
    "low": FAN_LOW,
    "1": FAN_LOW,
    "medium": FAN_MEDIUM,
    "5": FAN_MEDIUM,
    "high": FAN_HIGH,
    "3": FAN_HIGH,
}

# HA 风速模式 → 操作接口 fan 编码
FAN_MODE_TO_CODE = {
    FAN_AUTO: 0,
    FAN_LOW: 1,
    FAN_MEDIUM: 5,
    FAN_HIGH: 3,
}

# 各 HVAC 模式对应的目标温度属性名
HVAC_TO_TEMP_PROP = {
    HVACMode.HEAT: "hottemperature",
    HVACMode.COOL: "coldtemperature",
    HVACMode.DRY: "drytemperature",
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置空调实体。"""
    coordinator: SlzkCoordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    devices = (coordinator.data or {}).get("devices", [])
    async_add_entities(
        SlzkClimate(coordinator, device)
        for device in devices
        if device.get("logicdevicetype") == TYPE_AIRCONDITION
    )


class SlzkClimate(SlzkBaseEntity, ClimateEntity):
    """空调控制器。"""

    _attr_precision = PRECISION_WHOLE
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_hvac_modes = [
        HVACMode.OFF,
        HVACMode.AUTO,
        HVACMode.HEAT,
        HVACMode.COOL,
        HVACMode.DRY,
        HVACMode.FAN_ONLY,
    ]
    _attr_fan_modes = [FAN_AUTO, FAN_LOW, FAN_MEDIUM, FAN_HIGH]

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        channel = device.get("channelid") or 0
        self._attr_unique_id = (
            f"{device.get('devicedbid')}_{channel}_{TYPE_AIRCONDITION}"
        )
        self._attr_name = device.get("name") or f"空调{device.get('devicedbid')}"

    @property
    def temperature_unit(self) -> str:
        scale = str(
            self._prop("roomtemperaturescale")
            or self._prop("coldtemperaturescale")
            or "C"
        ).upper()
        return UnitOfTemperature.FAHRENHEIT if scale == "F" else UnitOfTemperature.CELSIUS

    @property
    def current_temperature(self) -> float | None:
        value = to_number(self._prop("roomtemperature"))
        if value is None or value <= -100:
            return None
        return value

    @property
    def target_temperature(self) -> float | None:
        prop = HVAC_TO_TEMP_PROP.get(self.hvac_mode)
        if prop is None:
            return None
        value = to_number(self._prop(prop))
        if value is None or value <= -100:
            return None
        return value

    @property
    def hvac_mode(self) -> HVACMode:
        status = self._prop("status")
        if status is not None and str(status).strip().lower() == "off":
            return HVACMode.OFF
        mode = self._prop("mode")
        if isinstance(mode, (int, float)) or (
            isinstance(mode, str) and mode.strip().isdigit()
        ):
            return MODE_CODE_TO_HVAC.get(int(mode), HVACMode.OFF)
        if isinstance(mode, str):
            return PROP_MODE_TO_HVAC.get(mode.strip().lower(), HVACMode.OFF)
        return HVACMode.OFF

    @property
    def fan_mode(self) -> str | None:
        value = self._prop("fanmode")
        if value is None:
            return None
        return PROP_FAN_TO_FAN_MODE.get(str(value).strip().lower())

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            command = {"mode": 1, "power": 0}
        else:
            command = {"mode": HVAC_TO_MODE_CODE[hvac_mode]}
            if self.hvac_mode == HVACMode.OFF:
                # 关机状态下切换模式时同时开机（沿用接口"开"命令格式）
                command["power"] = 5
        await self._operate(command)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get("temperature")
        if temperature is None:
            return
        mode = self.hvac_mode if self.hvac_mode != HVACMode.OFF else HVACMode.HEAT
        await self._operate(
            {
                "mode": HVAC_TO_MODE_CODE.get(mode, 1),
                "temperature": int(round(float(temperature))),
            }
        )

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        code = FAN_MODE_TO_CODE.get(fan_mode)
        if code is None:
            return
        await self._operate({"fan": code})

    async def async_turn_on(self) -> None:
        await self._operate({"mode": 1, "power": 5})

    async def async_turn_off(self) -> None:
        await self._operate({"mode": 1, "power": 0})

    async def _operate(self, command: dict[str, Any]) -> None:
        device = self._slzk_device
        try:
            await self.coordinator.client.operate_device(
                device.get("devicedbid"), device.get("channelid") or 0, command
            )
        except SlzkApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self.coordinator.async_request_refresh()
