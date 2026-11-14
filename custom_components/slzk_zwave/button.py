"""Button platform for the Slzk-zwave integration (scene execute)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import SlzkApiError
from .const import DOMAIN, MANUFACTURER
from .coordinator import SlzkCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置情景执行按钮与设备刷新按钮。"""
    coordinator: SlzkCoordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    data = coordinator.data or {}
    scenes = data.get("scenes", [])
    entities: list[ButtonEntity] = [
        SlzkSceneButton(coordinator, scene)
        for scene in scenes
        if scene.get("scenedbid") is not None
    ]
    # 情景列表设备：刷新按钮
    entities.append(SlzkRefreshButton(coordinator, "slzk_scenes", "SLZK 情景列表"))
    # 每台聚合设备各一个刷新按钮（挂在设备详情页下）
    for devicedbid, group in data.get("device_groups", {}).items():
        entities.append(
            SlzkRefreshButton(
                coordinator,
                str(devicedbid),
                group.get("name") or str(devicedbid),
                group.get("majortype") or None,
            )
        )
    async_add_entities(entities)


class SlzkSceneButton(CoordinatorEntity, ButtonEntity):
    """情景实体：仅保留"执行"操作。"""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SlzkCoordinator, scene: dict[str, Any]) -> None:
        super().__init__(coordinator)
        self._scene = scene
        self._attr_unique_id = f"scene_{scene.get('scenedbid')}"
        self._attr_name = scene.get("name") or f"情景{scene.get('scenedbid')}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, "slzk_scenes")},
            name="SLZK 情景列表",
            manufacturer=MANUFACTURER,
        )

    async def async_press(self, **kwargs: Any) -> None:
        """执行情景。"""
        try:
            await self.coordinator.client.execute_scene(self._scene.get("scenedbid"))
        except SlzkApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self.coordinator.async_request_refresh()

    @callback
    def _handle_coordinator_update(self) -> None:
        scenes = (self.coordinator.data or {}).get("scenes", [])
        updated = next(
            (
                scene
                for scene in scenes
                if scene.get("scenedbid") == self._scene.get("scenedbid")
            ),
            None,
        )
        if updated is not None:
            self._scene = updated
            self._attr_name = updated.get("name") or self._attr_name
        self.async_write_ha_state()


class SlzkRefreshButton(CoordinatorEntity, ButtonEntity):
    """刷新按钮：按下后立即重新拉取云端数据，更新该设备下所有实体的最新状态。

    云端没有单设备查询接口（logicdevice/get 每次返回全量），因此
    "刷新该设备" = 触发一次协调器立即刷新，所有实体经
    _handle_coordinator_update 自动更新。
    """

    _attr_has_entity_name = False

    def __init__(
        self,
        coordinator: SlzkCoordinator,
        device_id: str,
        device_name: str,
        model: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"refresh_{device_id}"
        self._attr_name = f"{device_name} 刷新"
        # 与 base.py 中其他实体相同的 identifiers，使按钮挂到同一台设备详情页
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=device_name,
            manufacturer=MANUFACTURER,
            model=model,
        )

    async def async_press(self, **kwargs: Any) -> None:
        """立即刷新云端数据。

        DataUpdateCoordinator.async_refresh() 会吞掉 UpdateFailed 异常
        （仅记日志并置 last_update_success=False），因此这里刷新后自行
        检查结果，失败时抛出 HomeAssistantError 让 HA 弹出失败通知。
        """
        await self.coordinator.async_refresh()
        if not self.coordinator.last_update_success:
            raise HomeAssistantError(f"刷新失败：{self.coordinator.last_exception}")
