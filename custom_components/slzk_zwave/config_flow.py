"""Config flow for the Slzk-zwave integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SlzkApiClient, SlzkApiError, SlzkAuthError
from .const import (
    CONF_PASSWORD,
    CONF_PHONENUMBER,
    CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    MIN_UPDATE_INTERVAL,
    RC_INVALID_CREDENTIALS,
    RC_USER_LOCKED,
    RC_USER_NOT_FOUND,
)

PASSWORD_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PHONENUMBER): str,
        vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
    }
)


def _auth_error_key(code: int | None) -> str:
    """将登录错误码映射为 strings.json 中的错误 key。"""
    if code == RC_INVALID_CREDENTIALS:
        return "invalid_auth"
    if code == RC_USER_LOCKED:
        return "user_locked"
    if code == RC_USER_NOT_FOUND:
        return "user_not_found"
    return "cannot_connect"


class SlzkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Slzk-zwave 配置流程：第一步为账号登录。"""

    VERSION = 1

    async def _test_login(self, phonenumber: str, password: str) -> None:
        """调用登录接口验证账号，成功后自动将 logincookie 写入 use.json。"""
        client = SlzkApiClient(
            self.hass,
            async_get_clientsession(self.hass),
            phonenumber,
            password,
        )
        await client.login()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        """添加集成：输入手机号和密码登录。"""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await self._test_login(
                    user_input[CONF_PHONENUMBER], user_input[CONF_PASSWORD]
                )
            except SlzkAuthError as exc:
                errors["base"] = _auth_error_key(exc.code)
            except SlzkApiError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(user_input[CONF_PHONENUMBER])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"SLZK ({user_input[CONF_PHONENUMBER]})",
                    data={
                        CONF_PHONENUMBER: user_input[CONF_PHONENUMBER],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )
        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_reauth(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        """会话失效、自动重登录失败后触发，弹出登录框要求重新输入账号密码。"""
        return await self.async_step_reauth_confirm(user_input)

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await self._test_login(
                    user_input[CONF_PHONENUMBER], user_input[CONF_PASSWORD]
                )
            except SlzkAuthError as exc:
                errors["base"] = _auth_error_key(exc.code)
            except SlzkApiError:
                errors["base"] = "cannot_connect"
            else:
                entry = await self._reauth_entry()
                if entry is None:
                    return self.async_abort(reason="reauth_successful")
                self.hass.config_entries.async_update_entry(
                    entry,
                    data={
                        **entry.data,
                        CONF_PHONENUMBER: user_input[CONF_PHONENUMBER],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )
                if hasattr(self, "_abort_if_unique_id_mismatch"):
                    return self._abort_if_unique_id_mismatch(
                        reason="reauth_successful"
                    )
                return self.async_abort(reason="reauth_successful")

        entry = await self._reauth_entry()
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_PHONENUMBER,
                        default=entry.data.get(CONF_PHONENUMBER, "") if entry else "",
                    ): str,
                    vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                }
            ),
            errors=errors,
        )

    async def _reauth_entry(self):
        """获取正在重新认证的配置条目（兼容不同 HA 版本）。"""
        entry_id = self.context.get("entry_id")
        if entry_id is None:
            return None
        return await self.hass.config_entries.async_get_entry(entry_id)

    @staticmethod
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return SlzkOptionsFlow(config_entry)

    @classmethod
    @callback
    def async_supports_options_flow(cls, config_entry: ConfigEntry) -> bool:
        """显式声明支持选项流，确保集成卡片上出现"配置"入口。

        基类的默认判定是比对 async_get_options_flow 是否被重写，
        为兼容不同 HA 版本（2024.3 ~ 2026.1+）的判定差异，这里直接返回 True。
        """
        return True


class SlzkOptionsFlow(OptionsFlow):
    """集成选项：状态轮询间隔等。"""

    def __init__(self, config_entry: ConfigEntry) -> None:
        try:
            # 新版本 HA（2024.12+）：OptionsFlow 构造函数接受 config_entry
            super().__init__(config_entry)
        except TypeError:
            # 旧版本（如 2024.3）：OptionsFlow 无参构造，config_entry 由流管理器注入
            super().__init__()
            self.config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_UPDATE_INTERVAL,
                        default=self.config_entry.options.get(
                            CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=MIN_UPDATE_INTERVAL, max=86400)),
                }
            ),
        )
