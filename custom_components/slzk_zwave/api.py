"""SLZK cloud API client for the Slzk-zwave integration."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aiohttp

from .const import (
    BASE_URL,
    CONF_PASSWORD,
    CONF_PHONENUMBER,
    DEVICE_OPERATE_PATH,
    LOGICDEVICE_GET_PATH,
    LOGIN_FIXED_PARAMS,
    LOGIN_PATH,
    RC_SESSION_EXPIRED,
    RC_SUCCESS,
    RM_OPERATE_PATH,
    SCENE_GET_PATH,
    USER_FILE,
)

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=15)

# 登录接口错误码 → 提示信息
LOGIN_ERROR_MESSAGES = {
    10010: "用户名或密码错误",
    10011: "用户已被锁定",
    10016: "用户不存在",
}

# 设备操作接口错误码 → 提示信息
OPERATE_ERROR_MESSAGES = {
    30300: "无效的token",
    30311: "找不到指定的设备",
    10023: "找不到指定的设备",
    30312: "网关离线",
    30021: "不支持的设备类型",
    10022: "没有权限",
    10006: "设备超时",
    10024: "设备没有响应",
    30514: "禁止远程开锁",
}

# rm 设备操作接口（/device/rmoperate）错误码 → 提示信息
RM_OPERATE_ERROR_MESSAGES = {
    30300: "无效的token",
    30311: "找不到指定的设备",
    10022: "没有权限",
    30021: "不支持的设备类型",
    30660: "红外码不存在",
    70000: "未知错误",
    30315: "参数错误",
    70001: "设备离线",
    70002: "设备不存在",
    70003: "请求格式不对",
    70004: "设备已经复位",
    70005: "指令错误",
    70006: "token失效",
    70007: "签名非法",
    70008: "其他错误",
    70009: "值越界",
    70010: "功能不支持",
    70011: "无法理解",
    70012: "服务器不可用",
    70013: "设备网络超时",
}

# 情景执行接口错误码 → 提示信息
SCENE_ERROR_MESSAGES = {
    30546: "该情景没有定义联动",
}


class SlzkApiError(Exception):
    """SLZK 接口调用失败。"""


class SlzkAuthError(SlzkApiError):
    """登录失败（用户名密码错误 / 用户锁定 / 用户不存在等）。"""

    def __init__(self, code: int | None, message: str) -> None:
        super().__init__(message)
        self.code = code


class SlzkApiClient:
    """SLZK 云平台接口客户端，统一管理 Cookie 与自动重登录。"""

    def __init__(
        self,
        hass: Any,
        session: aiohttp.ClientSession,
        phonenumber: str,
        password: str,
        logincookie: str = "",
    ) -> None:
        self._hass = hass
        self._session = session
        self._phonenumber = phonenumber
        self._password = password
        self._logincookie = logincookie
        self._lock = asyncio.Lock()

    @property
    def logincookie(self) -> str:
        """当前登录返回的 logincookie 原始 JSON 字符串。"""
        return self._logincookie

    @logincookie.setter
    def logincookie(self, value: str) -> None:
        self._logincookie = value or ""

    def update_credentials(self, phonenumber: str, password: str) -> None:
        """reauth 成功后更新本地凭据。"""
        self._phonenumber = phonenumber
        self._password = password

    def _cookie_header(self) -> dict[str, str]:
        """将 logincookie JSON 转换为 Cookie 请求头。"""
        try:
            data = json.loads(self._logincookie)
        except (TypeError, json.JSONDecodeError):
            return {}
        parts = [
            f"{key}={data[key]}"
            for key in ("tokenid", "securitytoken", "Usertoken")
            if key in data
        ]
        return {"Cookie": ";".join(parts)} if parts else {}

    async def login(self) -> dict[str, Any]:
        """登录，成功后更新 logincookie 并写入 use.json；失败抛 SlzkAuthError。"""
        form = aiohttp.FormData()
        for key, value in LOGIN_FIXED_PARAMS.items():
            form.add_field(key, value)
        form.add_field(CONF_PHONENUMBER, self._phonenumber)
        form.add_field(CONF_PASSWORD, self._password)
        data = await self._do_post(LOGIN_PATH, form, with_cookie=False)
        code = data.get("resultCode")
        if code != RC_SUCCESS:
            message = LOGIN_ERROR_MESSAGES.get(code, f"登录失败(错误码:{code})")
            raise SlzkAuthError(code, message)
        self._logincookie = data.get("logincookie") or ""
        await self._persist_user_file()
        _LOGGER.info("登录成功，logincookie 已保存到 use.json")
        return data

    async def _do_post(
        self,
        path: str,
        form: aiohttp.FormData | None = None,
        with_cookie: bool = True,
    ) -> dict[str, Any]:
        headers = self._cookie_header() if with_cookie else {}
        try:
            async with self._session.post(
                BASE_URL + path, data=form, headers=headers, timeout=TIMEOUT
            ) as resp:
                resp.raise_for_status()
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, ValueError) as exc:
            raise SlzkApiError(f"无法连接服务器: {exc}") from exc

    async def _request(
        self, path: str, form: aiohttp.FormData | None = None
    ) -> dict[str, Any]:
        """统一请求入口：会话过期(10012)时自动重新登录并重试一次。"""
        async with self._lock:
            if not self._logincookie:
                await self.login()
            data = await self._do_post(path, form)
            if data.get("resultCode") == RC_SESSION_EXPIRED:
                _LOGGER.info("Session expired, re-login and retry")
                await self.login()
                data = await self._do_post(path, form)
            return data

    async def get_scenes(self) -> list[dict[str, Any]]:
        """获取情景列表。"""
        data = await self._request(SCENE_GET_PATH)
        if data.get("resultCode") != RC_SUCCESS:
            _LOGGER.warning(
                "获取情景列表失败 resultCode=%s（返回空列表）", data.get("resultCode")
            )
        return data.get("scenes") or []

    async def get_logicdevices(self) -> list[dict[str, Any]]:
        """获取逻辑设备列表。"""
        data = await self._request(LOGICDEVICE_GET_PATH)
        if data.get("resultCode") != RC_SUCCESS:
            _LOGGER.warning(
                "获取设备列表失败 resultCode=%s（返回空列表）", data.get("resultCode")
            )
        return data.get("logicdevices") or []

    async def execute_scene(self, scenedbid: int) -> None:
        """执行情景。"""
        form = aiohttp.FormData()
        form.add_field("scenedbid", str(scenedbid))
        data = await self._request(SCENE_GET_PATH, form)
        code = data.get("resultCode")
        if code != RC_SUCCESS:
            message = SCENE_ERROR_MESSAGES.get(code, f"情景执行失败(错误码:{code})")
            raise SlzkApiError(message)

    async def operate_device(
        self, zwavedeviceid: int, channel: int, command: dict[str, Any]
    ) -> None:
        """设备操作。"""
        form = aiohttp.FormData()
        form.add_field("zwavedeviceid", str(zwavedeviceid))
        form.add_field("channel", str(channel))
        form.add_field("command", json.dumps(command))
        data = await self._request(DEVICE_OPERATE_PATH, form)
        code = data.get("resultCode")
        if code != RC_SUCCESS:
            message = OPERATE_ERROR_MESSAGES.get(code, f"设备操作失败(错误码:{code})")
            raise SlzkApiError(message)

    async def operate_rm_device(
        self, rmremoteid: int, command: dict[str, Any]
    ) -> None:
        """rm 设备操作（红外转发器：TV/自学习AC 功能键、码库AC 空调控制）。"""
        form = aiohttp.FormData()
        form.add_field("rmremoteid", str(rmremoteid))
        form.add_field("command", json.dumps(command))
        data = await self._request(RM_OPERATE_PATH, form)
        code = data.get("resultCode")
        if code != RC_SUCCESS:
            message = RM_OPERATE_ERROR_MESSAGES.get(
                code, f"设备操作失败(错误码:{code})"
            )
            raise SlzkApiError(message)

    def _user_file_path(self) -> str:
        return self._hass.config.path(USER_FILE)

    async def _persist_user_file(self) -> None:
        """将手机号、密码、logincookie 写入 HA 配置目录下的 use.json。"""

        def _write() -> None:
            payload = {
                CONF_PHONENUMBER: self._phonenumber,
                CONF_PASSWORD: self._password,
                "logincookie": self._logincookie,
            }
            with open(self._user_file_path(), "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)

        await self._hass.async_add_executor_job(_write)


async def async_load_user_file(hass: Any) -> dict[str, Any] | None:
    """读取 HA 配置目录下的 use.json。"""

    def _read() -> dict[str, Any] | None:
        path = hass.config.path(USER_FILE)
        try:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError):
            return None

    return await hass.async_add_executor_job(_read)
