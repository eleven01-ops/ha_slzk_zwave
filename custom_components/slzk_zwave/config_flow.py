"""Config flow for the Slzk-zwave integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import HomeAssistant, callback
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


async def _test_login(hass: HomeAssistant, phonenumber: str, password: str) -> None:
    """调用登录接口验证账号，成功后自动将 logincookie 写入 use.json。"""
    client = SlzkApiClient(
        hass,
        async_get_clientsession(hass),
        phonenumber,
        password,
    )
    await client.login()


class SlzkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Slzk-zwave 配置流程：第一步为账号登录。"""

    VERSION = 1

    async def _test_login(self, phonenumber: str, password: str) -> None:
        """调用登录接口验证账号，成功后自动将 logincookie 写入 use.json。"""
        await _test_login(self.hass, phonenumber, password)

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
    """集成选项：显示当前登录账号、切换账号、状态轮询间隔。"""

    def __init__(self, config_entry: ConfigEntry) -> None:
        # HA 各版本基类构造签名不一，且 2024.12+ 起 OptionsFlow.config_entry
        # 是只读 property（依赖 hass/handler，构造期不可用、不可赋值），
        # 因此统一把配置条目保存到私有属性，由步骤函数读取 self._entry。
        try:
            super().__init__(config_entry)
        except TypeError:
            super().__init__()
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> Any:
        """集成选项：显示当前登录账号、切换账号、状态轮询间隔。"""
        entry = self._entry
        errors: dict[str, str] = {}
        if user_input is not None:
            new_phone = str(user_input.get(CONF_PHONENUMBER) or "").strip()
            new_password = str(user_input.get(CONF_PASSWORD) or "")
            if bool(new_phone) != bool(new_password):
                errors["base"] = "account_incomplete"
            elif new_phone:
                # 切换账号：先向云端验证新账号（成功即写入 use.json），
                # 再更新配置条目数据；更新监听器会同步运行时客户端凭据与
                # cookie 并立即用新账号刷新实体
                try:
                    await _test_login(self.hass, new_phone, new_password)
                except SlzkAuthError as exc:
                    errors["base"] = _auth_error_key(exc.code)
                except SlzkApiError:
                    errors["base"] = "cannot_connect"
                else:
                    self.hass.config_entries.async_update_entry(
                        entry,
                        data={
                            **entry.data,
                            CONF_PHONENUMBER: new_phone,
                            CONF_PASSWORD: new_password,
                        },
                    )
            if not errors:
                return self.async_create_entry(
                    title="",
                    data={CONF_UPDATE_INTERVAL: user_input[CONF_UPDATE_INTERVAL]},
                )
        current_phone = str(entry.data.get(CONF_PHONENUMBER) or "未设置")
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_UPDATE_INTERVAL,
                        default=(
                            user_input[CONF_UPDATE_INTERVAL]
                            if user_input
                            else entry.options.get(
                                CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
                            )
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=MIN_UPDATE_INTERVAL, max=86400)),
                    vol.Optional(
                        CONF_PHONENUMBER,
                        default=user_input.get(CONF_PHONENUMBER, "") if user_input else "",
                    ): str,
                    vol.Optional(CONF_PASSWORD, default=""): PASSWORD_SELECTOR,
                }
            ),
            description_placeholders={"current_phone": current_phone},
            errors=errors,
        )
