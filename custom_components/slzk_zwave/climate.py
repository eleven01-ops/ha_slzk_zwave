"""Climate platform (aircondition + rm code-library AC) for the Slzk-zwave integration."""

from __future__ import annotations

import json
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
from .base import SlzkBaseEntity, from_celsius, to_celsius, to_number
from .const import DOMAIN, TYPE_AC, TYPE_AIRCONDITION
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

# 各 HVAC 模式对应的温度单位属性名
HVAC_TO_SCALE_PROP = {
    HVACMode.HEAT: "hottemperaturescale",
    HVACMode.COOL: "coldtemperaturescale",
    HVACMode.DRY: "drytemperaturescale",
}

# rm 码库AC：acstate.model 值 → HVAC 模式（码库值统一大写，与空调属性返回值一致）
RM_AC_MODEL_TO_HVAC = {
    "AUTO": HVACMode.AUTO,
    "COLD": HVACMode.COOL,
    "DEHUMI": HVACMode.DRY,
    "VENT": HVACMode.FAN_ONLY,
    "HEAT": HVACMode.HEAT,
}
HVAC_TO_RM_AC_MODEL = {mode: value for value, mode in RM_AC_MODEL_TO_HVAC.items()}

# rm 码库AC：acstate.windspeed 值 → HA 风速模式
RM_AC_WIND_TO_FAN = {
    "AUTO": FAN_AUTO,
    "LOW": FAN_LOW,
    "MEDIUM": FAN_MEDIUM,
    "HIGH": FAN_HIGH,
}
FAN_TO_RM_AC_WIND = {fan: value for value, fan in RM_AC_WIND_TO_FAN.items()}

# rm 码库AC 开关状态值（与空调属性返回值一致，大写）
RM_AC_POWER_ON = "ON"
RM_AC_POWER_OFF = "OFF"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置空调实体（zwave 空调控制器 + rm 码库AC）。"""
    coordinator: SlzkCoordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    devices = (coordinator.data or {}).get("devices", [])
    entities: list[ClimateEntity] = []
    for device in devices:
        logicdevicetype = device.get("logicdevicetype")
        if logicdevicetype == TYPE_AIRCONDITION:
            entities.append(SlzkClimate(coordinator, device))
        elif logicdevicetype == TYPE_AC:
            entities.append(SlzkRmAcClimate(coordinator, device))
    async_add_entities(entities)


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
        # 统一显示摄氏度（云端为华氏度时在读取/下发时换算）
        return UnitOfTemperature.CELSIUS

    @property
    def current_temperature(self) -> float | None:
        value = to_number(self._prop("roomtemperature"))
        if value is None or value <= -100:
            return None
        return to_celsius(value, self._prop("roomtemperaturescale"))

    @property
    def target_temperature(self) -> float | None:
        prop = HVAC_TO_TEMP_PROP.get(self.hvac_mode)
        if prop is None:
            return None
        value = to_number(self._prop(prop))
        if value is None or value <= -100:
            return None
        scale = self._prop(HVAC_TO_SCALE_PROP.get(self.hvac_mode))
        return to_celsius(value, scale)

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
        # HA 界面温度为摄氏度，下发前换算回设备上报的单位
        scale = self._prop(HVAC_TO_SCALE_PROP.get(mode))
        device_value = from_celsius(float(temperature), scale)
        await self._operate(
            {
                "mode": HVAC_TO_MODE_CODE.get(mode, 1),
                "temperature": int(round(device_value)),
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


class SlzkRmAcClimate(SlzkBaseEntity, ClimateEntity):
    """rm 码库AC（通过红外码库控制的空调）。

    能力取自 properties.acstate（支持的模式/风速/温度范围），
    当前状态取自 properties.status，
    所有操作通过 /device/rmoperate 的 ACControl 指令下发。
    """

    _attr_precision = PRECISION_WHOLE
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_icon = "mdi:air-conditioner"
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    # 能力列表缺失时的默认值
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
        self._attr_unique_id = f"{device.get('devicedbid')}_{channel}_{TYPE_AC}"
        self._attr_name = device.get("name") or f"空调{device.get('devicedbid')}"

        # 按能力列表裁剪可选模式/风速/温度范围
        caps = self._ac_caps()
        models = [
            str(value).strip().upper()
            for value in caps.get("model", [])
            if str(value).strip().upper() in RM_AC_MODEL_TO_HVAC
        ]
        if models:
            self._attr_hvac_modes = [
                HVACMode.OFF,
                *[RM_AC_MODEL_TO_HVAC[value] for value in models],
            ]
        winds = [
            str(value).strip().upper()
            for value in caps.get("windspeed", [])
            if str(value).strip().upper() in RM_AC_WIND_TO_FAN
        ]
        if winds:
            self._attr_fan_modes = [RM_AC_WIND_TO_FAN[value] for value in winds]
        min_temp = to_number(caps.get("min_temp"))
        max_temp = to_number(caps.get("max_temp"))
        if min_temp is not None and max_temp is not None and min_temp < max_temp:
            self._attr_min_temp = min_temp
            self._attr_max_temp = max_temp

    def _parse_struct(self, key: str) -> dict[str, Any]:
        """properties 中的结构属性（acstate/status，可能为 JSON 字符串）。"""
        value = self._prop(key)
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                return {}
        return value if isinstance(value, dict) else {}

    def _ac_caps(self) -> dict[str, Any]:
        """空调能力描述（可选的模式/风速/温度范围）。"""
        return self._parse_struct("acstate")

    def _ac_status(self) -> dict[str, Any]:
        """空调当前状态（powerState/model/windSpeed/fixedTargetTemperature）。"""
        return self._parse_struct("status")

    @property
    def hvac_mode(self) -> HVACMode:
        status = self._ac_status()
        power = str(status.get("powerState") or "").strip().upper()
        model = str(status.get("model") or "").strip().upper()
        if power == RM_AC_POWER_OFF:
            return HVACMode.OFF
        if power == RM_AC_POWER_ON:
            return RM_AC_MODEL_TO_HVAC.get(model, HVACMode.AUTO)
        # 状态缺失时仅按模式判断
        return RM_AC_MODEL_TO_HVAC.get(model, HVACMode.OFF)

    @property
    def fan_mode(self) -> str | None:
        wind = str(self._ac_status().get("windSpeed") or "").strip().upper()
        return RM_AC_WIND_TO_FAN.get(wind)

    @property
    def target_temperature(self) -> float | None:
        value = to_number(self._ac_status().get("fixedTargetTemperature"))
        if value is None:
            return None
        if self.min_temp is not None:
            value = max(value, self.min_temp)
        if self.max_temp is not None:
            value = min(value, self.max_temp)
        return value

    def _build_acstate(self, **overrides: Any) -> dict[str, Any]:
        """组装完整的 ACControl.acstate。

        文档要求 acstate 携带空调各参数值，且参数值以空调属性
        （acstate 能力列表 / status）返回的原始值（大写）为准。
        未上报的字段用能力列表第一个可用值兜底。
        """
        status = self._ac_status()
        caps = self._ac_caps()

        def _first_known(
            status_key: str, cap_key: str, known: dict[str, Any], fallback: str
        ) -> str:
            value = str(status.get(status_key) or "").strip().upper()
            if value in known:
                return value
            for item in caps.get(cap_key, []):
                candidate = str(item).strip().upper()
                if candidate in known:
                    return candidate
            return fallback

        power_state = str(
            overrides.get("powerState") or status.get("powerState") or ""
        ).strip().upper()
        if power_state not in (RM_AC_POWER_ON, RM_AC_POWER_OFF):
            power_state = RM_AC_POWER_OFF

        acstate = {
            "powerState": power_state,
            "model": str(overrides.get("model") or "").strip().upper()
            or _first_known("model", "model", RM_AC_MODEL_TO_HVAC, "AUTO"),
            "windSpeed": str(overrides.get("windSpeed") or "").strip().upper()
            or _first_known("windSpeed", "windspeed", RM_AC_WIND_TO_FAN, "AUTO"),
        }
        temperature = overrides.get("fixedTargetTemperature")
        if temperature is None:
            temperature = self.target_temperature
        if temperature is None:
            temperature = to_number(caps.get("min_temp"))
        acstate["fixedTargetTemperature"] = (
            int(round(float(temperature))) if temperature is not None else 25
        )
        return acstate

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self._operate_ac(self._build_acstate(powerState=RM_AC_POWER_OFF))
        else:
            await self._operate_ac(
                self._build_acstate(
                    powerState=RM_AC_POWER_ON,
                    model=HVAC_TO_RM_AC_MODEL[hvac_mode],
                )
            )

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get("temperature")
        if temperature is None:
            return
        value = int(round(float(temperature)))
        if self.min_temp is not None:
            value = max(value, int(self.min_temp))
        if self.max_temp is not None:
            value = min(value, int(self.max_temp))
        await self._operate_ac(self._build_acstate(fixedTargetTemperature=value))

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        wind = FAN_TO_RM_AC_WIND.get(fan_mode)
        if wind is None:
            return
        await self._operate_ac(self._build_acstate(windSpeed=wind))

    async def async_turn_on(self) -> None:
        await self._operate_ac(self._build_acstate(powerState=RM_AC_POWER_ON))

    async def async_turn_off(self) -> None:
        await self._operate_ac(self._build_acstate(powerState=RM_AC_POWER_OFF))

    async def _operate_ac(self, acstate: dict[str, Any]) -> None:
        device = self._slzk_device
        command = {"operation": "ACControl", "acstate": acstate}
        try:
            await self.coordinator.client.operate_rm_device(
                device.get("devicedbid"), command
            )
        except SlzkApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self.coordinator.async_request_refresh()
