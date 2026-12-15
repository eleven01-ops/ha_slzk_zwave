"""Base entity class shared by all Slzk-zwave platforms."""

from __future__ import annotations

from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import SlzkCoordinator


def to_number(value: Any) -> float | None:
    """安全转换为 float，失败返回 None。"""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_on_off(
    value: Any, on_extra: tuple = (), off_extra: tuple = ()
) -> bool | None:
    """解析 on/off 等状态字符串为布尔值。"""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("on", "true", "1", *on_extra):
        return True
    if text in ("off", "false", "0", *off_extra):
        return False
    return None


def to_celsius(value: Any, scale: Any) -> float | None:
    """把云端温度值按 scale（C/F）统一换算为摄氏度。"""
    number = to_number(value)
    if number is None:
        return None
    if str(scale or "").strip().upper() == "F":
        return (number - 32) * 5 / 9
    return number


def from_celsius(value: float, scale: Any) -> float:
    """把摄氏度换算回云端设备的温度单位（scale 为 F 时转华氏度）。"""
    if str(scale or "").strip().upper() == "F":
        return value * 9 / 5 + 32
    return value


def display_name(device: dict[str, Any], suffix: str) -> str:
    """逻辑设备原始名称 + 类型后缀（区分同设备的多个传感器）。"""
    raw_name = device.get("name") or f"设备{device.get('devicedbid')}"
    return f"{raw_name} {suffix}"


class SlzkBaseEntity(CoordinatorEntity):
    """绑定到一个 SLZK 逻辑设备的实体基类。

    相同 devicedbid 的所有实体共享同一个 DeviceInfo，
    从而在 HA 中聚合为同一台设备。
    """

    # 实体名已包含逻辑设备名（如"感应 温度"），关闭 HA 的设备名前缀拼接
    _attr_has_entity_name = False

    def __init__(self, coordinator: SlzkCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator)
        self._slzk_device = device
        devicedbid = device.get("devicedbid")
        group = (coordinator.data or {}).get("device_groups", {}).get(devicedbid, {})
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(devicedbid))},
            name=group.get("name") or str(devicedbid),
            manufacturer=MANUFACTURER,
            model=group.get("majortype") or None,
        )

    def _prop(self, key: str, default: Any = None) -> Any:
        """读取逻辑设备 properties 中的属性值。"""
        return (self._slzk_device.get("properties") or {}).get(key, default)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {}
        props = self._slzk_device.get("properties") or {}
        if "batterypercentage" in props:
            attrs["battery_percentage"] = props["batterypercentage"]
        if "isfault" in props:
            attrs["is_fault"] = props["isfault"]
        return attrs

    def _find_updated_device(self) -> dict[str, Any] | None:
        """在 coordinator 最新数据中查找自身对应的逻辑设备。"""
        if self.coordinator.data is None:
            return None
        for device in self.coordinator.data.get("devices", []):
            if (
                device.get("devicedbid") == self._slzk_device.get("devicedbid")
                and (device.get("channelid") or 0)
                == (self._slzk_device.get("channelid") or 0)
                and device.get("logicdevicetype")
                == self._slzk_device.get("logicdevicetype")
            ):
                return device
        return None

    @callback
    def _handle_coordinator_update(self) -> None:
        updated = self._find_updated_device()
        if updated is not None:
            self._slzk_device = updated
        self.async_write_ha_state()
