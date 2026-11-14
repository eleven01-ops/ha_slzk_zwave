"""The Slzk-zwave integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SlzkApiClient, async_load_user_file
from .const import (
    CONF_PASSWORD,
    CONF_PHONENUMBER,
    CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import SlzkCoordinator

_LOGGER = logging.getLogger(__name__)


@dataclass
class SlzkRuntimeData:
    """每个配置条目在 hass.data 中的运行时数据。"""

    client: SlzkApiClient
    coordinator: SlzkCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """设置配置条目：创建 API 客户端与数据协调器，登录成功后立即拉取实体列表。"""
    _LOGGER.info("开始设置集成 %s", entry.title)
    try:
        user = await async_load_user_file(hass)
        client = SlzkApiClient(
            hass,
            async_get_clientsession(hass),
            entry.data[CONF_PHONENUMBER],
            entry.data[CONF_PASSWORD],
            logincookie=(user or {}).get("logincookie") or "",
        )
        coordinator = SlzkCoordinator(
            hass,
            client,
            entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL),
        )

        def _schedule_reload() -> None:
            """设备/情景增删后重载配置条目以重建实体。"""
            hass.config_entries.async_schedule_reload(entry.entry_id)

        coordinator.entities_changed_callback = _schedule_reload

        # 登录成功后立刻拉取一次设备/情景列表（失败会抛出并终止设置）
        _LOGGER.info("首次拉取设备/情景列表")
        await coordinator.async_config_entry_first_refresh()
        data = coordinator.data or {}
        _LOGGER.info(
            "首次拉取成功: devices=%d, scenes=%d",
            len(data.get("devices", [])),
            len(data.get("scenes", [])),
        )

        hass.data.setdefault(DOMAIN, {})[entry.entry_id] = SlzkRuntimeData(
            client=client, coordinator=coordinator
        )

        entry.async_on_unload(entry.add_update_listener(async_update_entry))

        # 兼容不同 HA 版本的平台转发方法名：
        # 2024.7~2025.x 为 async_forward_setups，2024.3 及 2026.1+ 为 async_forward_entry_setups
        if hasattr(hass.config_entries, "async_forward_setups"):
            await hass.config_entries.async_forward_setups(entry, PLATFORMS)
        else:
            await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        _LOGGER.info("集成 %s 设置完成", entry.title)
    except ConfigEntryAuthFailed:
        # 认证失败：HA 会记录日志并触发重新认证流程
        _LOGGER.warning("集成 %s 认证失败，等待重新登录", entry.title)
        raise
    except Exception:
        _LOGGER.exception("设置集成 %s 失败", entry.title)
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """卸载配置条目。"""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def async_update_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """配置条目数据/选项更新（如 reauth 成功或修改轮询间隔）。"""
    runtime: SlzkRuntimeData | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if runtime is None:
        return
    # reauth 成功后新凭据已写入 use.json，同步到运行时客户端
    user = await async_load_user_file(hass)
    if user:
        runtime.client.logincookie = user.get("logincookie") or ""
    runtime.client.update_credentials(
        entry.data.get(CONF_PHONENUMBER, ""),
        entry.data.get(CONF_PASSWORD, ""),
    )
    if CONF_UPDATE_INTERVAL in entry.options:
        runtime.coordinator.update_interval = timedelta(
            seconds=entry.options[CONF_UPDATE_INTERVAL]
        )
    try:
        await runtime.coordinator.async_refresh()
    except ConfigEntryAuthFailed:
        # 凭据错误由下一次轮询统一触发 reauth 登录框
        _LOGGER.warning("Refresh after entry update failed with auth error")
