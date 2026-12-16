"""Constants for the Slzk-zwave integration."""

from homeassistant.const import Platform

DOMAIN = "slzk_zwave"
MANUFACTURER = "SLZK"

# SLZK 云平台地址
BASE_URL = "https://smarthome.lloong.com"

# 接口路径
LOGIN_PATH = "/iremote/phoneuser/login"
SCENE_GET_PATH = "/iremote/scene/get"
LOGICDEVICE_GET_PATH = "/iremote/logicdevice/get"
DEVICE_OPERATE_PATH = "/iremote/device/operate"
RM_OPERATE_PATH = "/iremote/device/rmoperate"

# 本地凭据文件（位于 HA 配置目录下）
USER_FILE = "use.json"

# 配置项
CONF_PHONENUMBER = "phonenumber"
CONF_PASSWORD = "password"
CONF_UPDATE_INTERVAL = "update_interval"

DEFAULT_UPDATE_INTERVAL = 15  # 秒（后台定时轮询，可在集成选项中修改）
MIN_UPDATE_INTERVAL = 5

# 登录接口固定参数（只有手机号、密码由用户输入）
LOGIN_FIXED_PARAMS = {"countrycode": "86", "language": "zh_CN", "platform": "24"}

# resultCode 错误码
RC_SUCCESS = 0
RC_SESSION_EXPIRED = 10012
RC_INVALID_CREDENTIALS = 10010
RC_USER_LOCKED = 10011
RC_USER_NOT_FOUND = 10016

# 逻辑设备类型
TYPE_SWITCH = "switch"
TYPE_MECHANICAL_ARM = "mechanicalarm"
TYPE_CURTAIN = "curtain"
TYPE_DIMMER = "dimmer"
TYPE_LOCK = "lock"
TYPE_AIRCONDITION = "aircondition"
TYPE_DOOR_WINDOW = "doorwindowsensor"
TYPE_MOTION = "motion"
TYPE_TEMPERATURE = "temperaturesensor"
TYPE_LUMINANCE = "luminancesensor"
TYPE_HUMIDITY = "humiditysensor"
TYPE_SMOKE = "smokesensor"
TYPE_AC = "AC"
TYPE_TV = "TV"

# 本集成注册的实体平台
PLATFORMS = [
    Platform.BUTTON,
    Platform.BINARY_SENSOR,
    Platform.CLIMATE,
    Platform.COVER,
    Platform.LIGHT,
    Platform.LOCK,
    Platform.SENSOR,
    Platform.SWITCH,
]
