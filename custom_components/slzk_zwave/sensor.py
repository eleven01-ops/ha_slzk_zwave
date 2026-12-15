"""Sensor platform for the Slzk-zwave integration.

包括：温度计、亮度计、湿度计，以及各设备附带的电池电量传感器。
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .base import SlzkBaseEntity, display_name, to_celsius, to_number
from .const import DOMAIN, TYPE_HUMIDITY, TYPE_LUMINANCE, TYPE_TEMPERATURE
from .coordinator import SlzkCoordinator


def _valid_temperature(value: Any) -> float | None:
    """温度哨兵值（如 -300）视为无效。"""
    number = to_number(value)
    if number is None or number <= -100:
        return None
    return number


def _valid_non_negative(value: Any) -> float | None:
    """负值视为无效（如湿度 -1、亮度 -1）。"""
    number = to_number(value)
    if number is None or number < 0:
        return None
    return number


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置传感器实体。"""
    coordinator: SlzkCoordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    entities: list[SensorEntity] = []
    battery_seen: set = set()
    for device in (coordinator.data or {}).get("devices", []):
        logicdevicetype = device.get("logicdevicetype")
        if logicdevicetype == TYPE_TEMPERATURE:
            entities.append(SlzkTemperatureSensor(coordinator, device))
        elif logicdevicetype == TYPE_LUMINANCE:
            entities.append(SlzkLuminanceSensor(coordinator, device))
        elif logicdevicetype == TYPE_HUMIDITY:
            entities.append(SlzkHumiditySensor(coordinator, device))
        # 电池是设备级属性：同一 devicedbid 只生成一个电量实体
        props = device.get("properties") or {}
        devicedbid = device.get("devicedbid")
        if "batterypercentage" in props and devicedbid not in battery_seen:
            battery_seen.add(devicedbid)
            entities.append(SlzkBatterySensor(coordinator, device))
    async_add_entities(entities)


class SlzkTemperatureSensor(SlzkBaseEntity, SensorEntity):
    """温度计。"""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    # 强制前端按 °C 显示：即使 HA 单位制偏好为英制（°F），也不做自动换算
    _attr_suggested_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = (
            f"{device.get('devicedbid')}_{device.get('channelid') or 0}_temperature"
        )
        self._attr_name = display_name(device, "温度")

    @property
    def native_value(self) -> float | None:
        raw = _valid_temperature(self._prop("temperature"))
        if raw is None:
            return None
        # 统一显示摄氏度：云端为华氏度时换算
        return to_celsius(raw, self._prop("temperaturescale"))

    @property
    def native_unit_of_measurement(self) -> str | None:
        # 固定摄氏度显示（显式指定可避免跟随 HA 的英制单位偏好）
        return UnitOfTemperature.CELSIUS

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = super().extra_state_attributes
        attrs["temperature_scale"] = str(
            self._prop("temperaturescale") or "C"
        ).upper()
        return attrs


class SlzkLuminanceSensor(SlzkBaseEntity, SensorEntity):
    """亮度计。"""

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = (
            f"{device.get('devicedbid')}_{device.get('channelid') or 0}_luminance"
        )
        self._attr_name = display_name(device, "亮度")

    @property
    def native_value(self) -> float | None:
        return _valid_non_negative(self._prop("luminance"))

    @property
    def native_unit_of_measurement(self) -> str | None:
        scale = str(self._prop("luminancescale") or "Lux").strip().lower()
        return "lx" if scale == "lux" else "%"

    @property
    def device_class(self) -> SensorDeviceClass | None:
        return (
            SensorDeviceClass.ILLUMINANCE
            if self.native_unit_of_measurement == "lx"
            else None
        )


class SlzkHumiditySensor(SlzkBaseEntity, SensorEntity):
    """湿度计。"""

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = (
            f"{device.get('devicedbid')}_{device.get('channelid') or 0}_humidity"
        )
        self._attr_name = display_name(device, "湿度")

    @property
    def native_value(self) -> float | None:
        return _valid_non_negative(self._prop("humidity"))

    @property
    def native_unit_of_measurement(self) -> str | None:
        scale = str(self._prop("humidityscale") or "%").strip().lower()
        return "g/m³" if scale == "g/m3" else "%"

    @property
    def device_class(self) -> SensorDeviceClass | None:
        return (
            SensorDeviceClass.HUMIDITY
            if self.native_unit_of_measurement == "%"
            else None
        )


class SlzkBatterySensor(SlzkBaseEntity, SensorEntity):
    """电池电量。"""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = "%"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator, device)
        devicedbid = device.get("devicedbid")
        self._attr_unique_id = f"{devicedbid}_battery"
        group = (coordinator.data or {}).get("device_groups", {}).get(devicedbid, {})
        group_name = group.get("name") or device.get("name") or f"设备{devicedbid}"
        self._attr_name = f"{group_name} 电量"

    @property
    def native_value(self) -> float | None:
        number = to_number(self._prop("batterypercentage"))
        if number is None or number < 0 or number > 100:
            return None
        return number
