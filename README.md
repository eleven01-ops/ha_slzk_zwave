# Slzk-zwave — SLZK 智能家居 Home Assistant 集成

将 SLZK 智能家居云平台（smarthome.lloong.com）接入 Home Assistant（以下简称 HA），
在 HA 内统一展示情景列表与 Z-Wave 设备，并支持直接控制。

- **集成名称（domain）**：`slzk_zwave`，UI 显示名 **Slzk-zwave**
- **语言**：Python
- **最低 HA 版本**：2024.3.0（兼容 2024.3 ~ 2026.1+，已针对 HA 2026.1.3 实测核对 API）

---

## 1. 功能特性

- **账号登录**：添加集成时输入手机号 + 密码登录，登录成功后自动保存 `logincookie` 至本机
- **会话自动续期**：任何接口返回 `resultCode=10012`（Session 已过期）时，自动用保存的账号重新登录并重试一次
- **登录框自动弹出**：自动重登录仍失败（如密码被修改）时，HA 自动弹出重新登录框（reauth），并提示具体错误（用户名或密码错误 / 用户已被锁定 / 用户不存在）
- **情景列表实体**：每个情景生成一个 Button 实体，仅保留"执行"操作
- **设备列表实体**：同一 `devicedbid` 下的所有逻辑设备（多通道、多传感器）聚合为 **一台 HA 设备**，各操作实体挂在该设备详情页下
- **支持设备类型**：开关、机械手、窗帘、可调灯、门锁、空调控制器、门窗磁、移动感应、温度计、亮度计、湿度计、烟感，以及各设备的电池电量
- **rm 红外转发器**（`marjortype=rm`）：
  - **TV / 自学习AC**（`logicdevicetype=TV`）：按云端 `allfunction` 功能键列表，每个功能生成一个 Button 实体（电源、静音、音量±、频道±、数字键等），按下即发送对应红外功能
  - **码库AC**（`logicdevicetype=AC`）：映射为 Climate 空调实体，支持开关、模式、风速、设定温度，能力取自 `acstate`，状态取自 `status`
- **定时轮询**：默认每 15 秒在后台自动刷新一次所有实体状态（已移除手动刷新按钮），间隔可在集成"配置"页修改

---

## 2. 目录结构

```
Ha-zawe-plus/
├── need.md                        # 原始需求文档
├── README.md                      # 本说明文档
├── hacs.json                      # HACS 自定义仓库配置
└── custom_components/
    └── slzk_zwave/                # 集成本体（整个目录放入 HA 即可）
        ├── manifest.json          # 集成声明（config_flow: true → 可被搜索到）
        ├── __init__.py            # 入口：客户端 + 数据协调器 + 平台装载
        ├── config_flow.py         # 添加集成时的登录框 / 重新认证框 / 选项
        ├── const.py               # 常量、接口地址、错误码
        ├── api.py                 # SLZK 云接口客户端（登录、Cookie、10012 自动重登）
        ├── coordinator.py         # 定时拉取情景/设备数据，按 devicedbid 聚合分组
        ├── base.py                # 实体基类（device_info 聚合、公共属性）
        ├── button.py              # 情景执行按钮 + rm TV/自学习AC 功能键按钮
        ├── switch.py              # 开关
        ├── light.py               # 可调灯
        ├── cover.py               # 窗帘
        ├── lock.py                # 门锁
        ├── climate.py             # 空调控制器 + rm 码库AC
        ├── sensor.py              # 温度/亮度/湿度/电池电量
        ├── binary_sensor.py       # 移动感应/门窗磁/烟感
        ├── strings.json           # 配置流程文案（英文）
        └── translations/
            └── zh-Hans.json       # 配置流程文案（中文）
```

---

## 3. 安装：让 Home Assistant 识别本集成的方案

### 3.0 原理（为什么能被"搜索到"）

HA 启动时会扫描配置目录下 `custom_components/<domain>/manifest.json`，
只有 `manifest.json` 中声明了 `"config_flow": true` 的集成，才会出现在
**设置 → 设备与服务 → 添加集成** 的搜索列表中（可按显示名 "Slzk-zwave" 或
domain "slzk_zwave" 搜索到）。本集成的 manifest.json 已声明该字段。

> ⚠️ 关键点：`manifest.json` 必须位于 `custom_components/slzk_zwave/` 目录下，
> 且目录名（`slzk_zwave`）必须与 manifest 中的 `domain` 完全一致。

以下 6 种方案任选其一：

### 方案一：手动复制（最直接，所有安装形态通用）

1. 把本仓库中的 `custom_components/slzk_zwave` 整个文件夹复制到 HA 配置目录的
   `custom_components` 下：

   | 安装形态 | 配置目录示例 |
   |---------|-------------|
   | HAOS / Supervised | `/config/custom_components/`（通过 Samba/SSH 插件访问） |
   | Docker (homeassistant 镜像) | `/path/to/your/config/custom_components/` |
   | Core (Python venv) | `~/.homeassistant/custom_components/` |

2. 确认最终路径为：`<配置目录>/custom_components/slzk_zwave/manifest.json`
3. **重启 Home Assistant**
4. 设置 → 设备与服务 → 添加集成 → 搜索 `slzk`，即可看到 **Slzk-zwave**

### 方案二：HACS 自定义仓库（推荐长期使用，便于更新）

1. 把本目录（含 `hacs.json`）推送到 GitHub / Gitee 仓库
2. HA 中打开 HACS → 集成 → 右上角 `⋮` → **自定义存储库**
3. 填入仓库 URL，类别选择 **集成**
4. 在 HACS 中搜索并安装 **Slzk-zwave**，按提示重启 HA
5. 后续仓库更新后可一键升级

### 方案三：软链接（开发调试，改动即时生效）

适用于 HA Core 或与源码在同一台机器的场景：

```bash
ln -s /path/to/Ha-zawe-plus/custom_components/slzk_zwave \
      /config/custom_components/slzk_zwave
```

### 方案四：Docker 卷挂载

在 `docker run` 或 `docker-compose.yml` 中挂载集成目录：

```yaml
services:
  homeassistant:
    image: ghcr.io/home-assistant/home-assistant:stable
    volumes:
      - ./ha-config:/config
      # 挂载集成目录（宿主机路径按实际修改）
      - /path/to/Ha-zawe-plus/custom_components/slzk_zwave:/config/custom_components/slzk_zwave
```

### 方案五：HAOS 通过插件上传

HAOS 无法直接 ssh 到容器时：

1. Supervisor → 附加组件商店 → 安装 **Samba share** 或 **SSH & Web Terminal** 插件
2. 通过 Samba 网络共享（`\\<HA的IP>\config`）或 Web Terminal 上传
3. 上传至 `config/custom_components/slzk_zwave/`

### 方案六：一键脚本安装

在 HA 宿主机上执行：

```bash
#!/usr/bin/env bash
# 将本仓库的集成安装到 HA 配置目录（按实际路径修改 HA_CONFIG）
HA_CONFIG="/config"
TARGET="${HA_CONFIG}/custom_components/slzk_zwave"
mkdir -p "${HA_CONFIG}/custom_components"
cp -r ./custom_components/slzk_zwave "${TARGET}"
echo "已安装到 ${TARGET}，请重启 Home Assistant"
```

### 安装后验证

1. **开发者工具 → YAML → 检查配置**：无报错（自定义集成本身不写 YAML）
2. 添加集成搜索 `slzk` 或 `Slzk-zwave`，能看到集成卡片
3. 若搜不到，按以下顺序排查：
   - 确认文件在 `<配置目录>/custom_components/slzk_zwave/manifest.json`
   - 确认已**重启 HA**（改文件后必须重启，HA 不热加载新集成）
   - 查看日志 `设置 → 系统 → 日志` 中是否有 `slzk_zwave` 相关报错（如 manifest 格式错误）
   - 确认 HA 版本 ≥ 2024.7.0

---

## 4. 使用说明

### 4.1 添加集成（登录）

1. **设置 → 设备与服务 → 添加集成 → 搜索 "Slzk-zwave"**
2. 输入手机号与密码，点击提交
3. 登录失败会停留在登录框并提示具体原因：
   - `10010` 用户名或密码错误
   - `10011` 用户已被锁定
   - `10016` 用户不存在
4. 登录成功后，集成会创建情景按钮与设备实体

### 4.2 凭据与 Cookie 存储（use.json）

登录成功后，集成会在 **HA 配置目录** 下生成 `use.json`，内容如下：

```json
{
  "phonenumber": "12312341234",
  "password": "123456",
  "logincookie": "{\"tokenid\":2681484,\"securitytoken\":\"...\",\"Usertoken\":\"...\"}"
}
```

- 每次登录成功（含自动重登录、重新认证）都会更新该文件
- 所有接口调用都会把 `logincookie` 解析为 Cookie 请求头（`tokenid`/`securitytoken`/`Usertoken`）
- 删除 `use.json` 后，下次刷新会自动重新登录并重建该文件

### 4.3 实体

- **情景**：`button.xxx`，点按即执行对应情景
- **设备**：同一 `devicedbid` 的实体聚合为同一台设备，进入设备详情页即可看到该设备下所有可操作实体（如某网关的"按键1""按键2"两个开关 + 感应器的温度/湿度/亮度/移动实体）
- **状态自动刷新**：所有实体由集成自身的后台协调器定时拉取云端数据自动刷新，无需手动操作

### 4.4 集成配置（查看账号 / 切换账号 / 刷新间隔）

1. **设置 → 设备与服务 → 集成** → 点击 **SLZK** 集成卡片
2. 点击卡片右上角的 **"配置"** 按钮（该入口由集成声明，显示为配置选项表单）
3. 表单顶部显示 **当前登录账号**（手机号）
4. **切换账号**：同时填写 **"新手机号"** 和 **"新密码"**（两者都填才生效；保存时会先向云端验证新账号，验证通过后立即用新账号会话刷新所有实体，验证失败会提示原因）。无需切换时保持为空
5. 修改 **"状态刷新间隔（秒）"**（默认 15 秒，最小 5 秒，保存后立即生效，无需重启）

> 说明：卡片内"系统选项"下的 **"启用轮询更新"** 是 HA 通用的实体轮询开关，
> 对本集成实体**无效**——本集成的实体由集成自身的后台协调器按上述间隔刷新，
> 不需要（也无法通过）该开关控制。状态刷新的唯一开关就是上面第 2 步的
> "状态刷新间隔（秒）"。

---

## 5. 实体映射表

| 云端 logicdevicetype | HA 平台 | 实体类型 | 支持操作 |
|---------------------|---------|---------|---------|
| scene（情景列表） | button | Button | 执行情景 |
| switch | switch | Switch | 开 / 关 |
| mechanicalarm（机械手） | switch | Switch | 开 / 关（状态取自 properties.status，操作命令与 switch 一致） |
| dimmer | light | Light | 开 / 关 / 亮度(0~99) |
| curtain | cover | Cover | 开 / 关 / 开合度(0~99) |
| lock | lock | Lock | 开锁(doorlockopen) / 落锁(doorlockclose) |
| aircondition | climate | Climate | 开关 / 模式 / 目标温度 / 风速（温度统一显示 ℃） |
| motion | binary_sensor | 移动感应 | 只读（on/tamper=检测到） |
| doorwindowsensor | binary_sensor | 门窗磁 | 只读（on=打开） |
| smokesensor | binary_sensor | 烟感 | 只读 |
| temperaturesensor | sensor | 温度计 | 只读（统一显示 ℃） |
| luminancesensor | sensor | 亮度计 | 只读（Lux/%） |
| humiditysensor | sensor | 湿度计 | 只读（%/g/m³） |
| 任意含 batterypercentage（按设备去重，每台设备 1 个） | sensor | 电池电量 | 只读（诊断类） |
| TV（marjortype=rm，含自学习AC） | button | 功能键按钮（每个 allfunction 功能 1 个） | 发送功能键（CustomFunctionControl） |
| AC（marjortype=rm，码库AC） | climate | 空调 | 开关 / 模式 / 风速 / 设定温度（ACControl） |

说明：

- **情景实体**只保留"执行"操作（Button 按下即调用 `scene/get` 接口并携带 `scenedbid` 表单参数）
- **设备聚合**：以 `devicedbid` 为设备唯一标识；同一设备下按 `(devicedbid, channelid, logicdevicetype)` 生成实体，多通道开关各自独立
- **无效数据防护**：温度 `-300`、湿度/亮度负值等哨兵值显示为"未知"，不影响其他属性
- **温度单位统一为 ℃**：集成内所有温度（温度计传感器、zwave 空调的室温/设定温度）统一以摄氏度显示；云端上报华氏度（scale=`F`）时自动换算（读取时 ℉→℃，zwave 空调设定温度下发时 ℃→℉ 换回设备单位，保证设备收到正确数值）。温度计传感器通过 `suggested_unit_of_measurement` 强制前端按 ℃ 显示（即使 HA 单位制偏好为英制也不会被自动换算成 ℉）；温度计实体的属性中保留 `temperature_scale` 显示云端原始单位。若空调卡片仍显示 ℉，点击空调实体详情右上角的 ℃/℉ 切换按钮即可切回 ℃
- 移动感应的状态字段兼容云端拼写变体 `statuts` / `status`
- `scenepanel`（情景面板）与 `camera`（摄像头）无对应操作接口，暂不生成实体
- 每个实体的属性中附带 `battery_percentage`、`is_fault` 等原始信息
- **rm TV/自学习AC**：云端只返回功能键列表（`allfunction`），无状态反馈，故每个功能键生成为 Button；功能键显示名内置中文映射（power→电源、volume_up→音量+ 等），未识别的功能键按原名显示
- **rm 码库AC**：可选模式/风速/温度范围由 `acstate` 能力列表决定；空调参数值按空调属性返回值（大写，如 `COLD`/`HIGH`/`ON`）原样下发，未上报的字段用能力列表第一个可用值兜底

### 设备操作命令映射

| 设备类型 | 操作 | 接口 command 参数 |
|---------|------|------------------|
| switch | 开 / 关 | `{"operation":"open"}` / `{"operation":"close"}` |
| dimmer | 开 / 关 / 亮度 | `{"operation":"open"}` / `{"operation":"close"}` / `{"operation":"open","value":0~99}` |
| curtain | 开 / 关 / 开合度 | 同上（value 为打开百分比 0~99） |
| aircondition | 开 / 关 | `{"mode":1,"power":5}` / `{"mode":1,"power":0}` |
| | 模式 | `{"mode":N}`（1制热 2制冷 3自动 6通风 8抽湿） |
| | 温度 | `{"mode":N,"temperature":T}` |
| | 风速 | `{"fan":N}`（0自动 1低 5中 3高） |
| lock | 开锁 / 落锁 | `{"operation":"doorlockopen"}` / `{"operation":"doorlockclose"}` |
| TV（rm） | 功能键 | `{"operation":"CustomFunctionControl","func":{"function":"power"}}`（function 取 allfunction 中的功能名） |
| 码库AC（rm） | 控制 | `{"operation":"ACControl","acstate":{"powerState":"ON","model":"COLD","windSpeed":"HIGH","fixedTargetTemperature":26}}`（参数值为空调属性返回的原始值） |

---

## 6. 登录与会话机制

```
┌────────────────────────────────────────────────────────────┐
│  接口调用（带 Cookie: tokenid/securitytoken/Usertoken）      │
│                    │                                       │
│        resultCode=10012（Session 过期）？                   │
│          ┌─否──→ 返回结果                                    │
│          └─是──→ 自动重新登录（use.json 中的账号密码）        │
│                    │                                       │
│              登录成功？─是──→ 更新 use.json 中的 logincookie  │
│                    │          用新 Cookie 重试原请求         │
│                    └─否──→ 抛 ConfigEntryAuthFailed         │
│                             └──→ HA 自动弹出重新登录框(reauth)│
│                                  用户输入后重试，失败继续弹框  │
└────────────────────────────────────────────────────────────┘
```

- **登录接口**：`POST /iremote/phoneuser/login`，固定参数 `countrycode=86`、`language=zh_CN`、`platform=24`，仅 `phonenumber`、`password` 由用户输入
- **Cookie 来源**：登录返回的 `logincookie`（JSON 字符串），每次登录成功都会更新
- **列表接口**：`POST /iremote/scene/get`（情景）、`POST /iremote/logicdevice/get`（设备）
- **执行接口**：`POST /iremote/scene/get`（带 `scenedbid` 表单参数，按需求文档定义）、`POST /iremote/device/operate`（`zwavedeviceid`、`channel`、`command`）、`POST /iremote/device/rmoperate`（`rmremoteid`、`command`，rm 红外转发器专用）

---

## 7. 错误码参考

### 登录接口

| resultCode | 含义 |
|-----------|------|
| 0 | 成功 |
| 10010 | 用户名或密码错误 |
| 10011 | 用户已被锁定 |
| 10016 | 用户不存在 |
| 其他 | 错误 |

### 情景执行接口

| resultCode | 含义 |
|-----------|------|
| 0 | 成功 |
| 10012 | Session 已过期（自动重登录后重试） |
| 30546 | 没有定义联动 |
| 其他 | 错误 |

### 设备操作接口

| resultCode | 含义 |
|-----------|------|
| 0 | 成功 |
| 10012 | Session 已过期（自动重登录后重试） |
| 30300 | 无效的 token |
| 30311 / 10023 | 找不到指定的设备 |
| 30312 | 网关离线 |
| 30021 | 不支持的设备类型 |
| 10022 | 没有权限 |
| 10006 | 设备超时 |
| 10024 | 设备没有响应 |
| 30514 | 禁止远程开锁 |
| 其他 | 错误 |

### rm 设备操作接口（/device/rmoperate）

| resultCode | 含义 |
|-----------|------|
| 0 | 成功 |
| 10012 | Session 已过期（自动重登录后重试） |
| 30300 | 无效的 token |
| 30311 | 找不到指定的设备 |
| 10022 | 没有权限 |
| 30021 | 不支持的设备类型 |
| 30660 | 红外码不存在 |
| 30315 | 参数错误 |
| 70000 | 未知错误 |
| 70001 | 设备离线 |
| 70002 | 设备不存在 |
| 70003 | 请求格式不对 |
| 70004 | 设备已经复位 |
| 70005 | 指令错误 |
| 70006 | token 失效 |
| 70007 | 签名非法 |
| 70008 | 其他错误 |
| 70009 | 值越界（如空调设置温度超出 16~30 度） |
| 70010 | 功能不支持（如红外码不存在） |
| 70011 | 无法理解 |
| 70012 | 服务器不可用 |
| 70013 | 设备网络超时 |
| 其他 | 错误 |

操作失败时，HA 会以通知形式显示上述中文错误信息。

---

## 8. 常见问题（FAQ）

**Q1：添加集成时搜索不到 Slzk-zwave？**
A：确认 `manifest.json` 在 `custom_components/slzk_zwave/` 下且已重启 HA；确认 HA 版本 ≥ 2024.7.0；查看系统日志有无 manifest 解析报错。

**Q2：登录一直提示失败？**
A：确认手机号/密码正确；确认 HA 所在网络可访问 `https://smarthome.lloong.com`（如服务器在境外网络环境需检查出口网络）。

**Q3：实体显示"不可用"？**
A：通常是网络不通或会话过期且重登录失败。查看日志 `设置 → 系统 → 日志` 中 `custom_components.slzk_zwave` 的记录；若弹出重新登录框，输入新密码即可恢复。

**Q4：use.json 在哪里？可以换账号吗？**
A：在 HA 配置目录根下（如 `/config/use.json`）。换账号请直接删除集成后重新添加；或删除 use.json 后等待自动重登录（会使用已保存的账号，如需换号请走重新认证流程）。

**Q5：传感器数值显示为"未知"？**
A：云端返回了无效哨兵值（如温度 -300、湿度 -1），集成会屏蔽为未知；设备 `isfault=true` 时属正常现象。

**Q6：界面上温度还是显示 ℉（华氏度）？**
A：集成内部已统一为 ℃。若仍显示 ℉，按顺序检查：① 确认网关上的集成已更新到最新版并**完全重启 HA**（在"开发者工具 → 状态"里找到温度实体，属性中存在 `temperature_scale` 即说明新版本已生效，且 `unit_of_measurement` 应为 `°C`）；② 若属性已是 `°C` 但卡片仍显示 ℉，说明 HA 单位制偏好为英制，去 `设置 → 系统 → 通用 → 单位制` 改为公制（v1.6.0 起的温度计传感器已强制 ℃ 显示，不受该设置影响）；③ 空调卡片若显示 ℉，点击空调实体详情右上角的 ℃/℉ 切换按钮切回 ℃。

**Q7：如何查看详细调试日志？**
A：在 HA 的 `configuration.yaml` 中加入：

```yaml
logger:
  default: warning
  logs:
    custom_components.slzk_zwave: debug
```

重启后日志中会输出每次接口调用与 10012 重登录的过程。

---

## 9. 安全提示

- `use.json` 与 HA 的配置条目中会**明文保存密码**（需求要求），请妥善保护 HA 配置目录的访问权限
- `logincookie` 等同于登录凭证，请勿将 use.json 泄露给他人
- 删除集成不会自动删除 use.json，如需彻底清除请手动删除该文件

---

## 10. 图标说明（icon 放在哪里）

本集成共涉及三类图标，放置位置各不相同：

### 10.1 实体图标（推荐做法，不需要放任何图片文件）

实体的图标在**代码**中通过 `_attr_icon` 属性指定，直接使用 HA 内置的
**MDI 图标名**（`mdi:xxx`），HA 前端自动渲染，无需放置图片文件。
本集成已为 rm 设备实体配置好图标：

| 实体 | 图标定义位置 | 当前图标 |
|------|------------|---------|
| rm TV/自学习AC 功能键按钮 | `button.py` 中的 `TV_FUNCTION_ICONS` / `DIGIT_ICONS` 字典 | `mdi:power`、`mdi:volume-plus`、`mdi:numeric-0-circle` …（未识别的功能键为 `mdi:remote`） |
| rm 码库AC 空调 | `climate.py` 中的 `SlzkRmAcClimate._attr_icon` | `mdi:air-conditioner` |

更换方法：修改上述字典/属性中的 MDI 图标名 → **重启 HA** 生效。
（图标名列表可在 https://pictogrammers.com/library/mdi/ 查询；修改后先确保图标名在
HA 前端已收录，否则显示空白图标。）

### 10.2 集成品牌图标（放在集成目录内，需放置图片文件）

在 HA 的"添加集成"列表、设备厂商信息等处展示的**品牌图标**，需要把图片文件
放到集成目录内（与 `manifest.json` 同级）：

```
custom_components/slzk_zwave/
├── icon.png       # 256×256，集成列表中显示的方形图标
├── icon@2x.png    # 512×512，高清屏用
├── logo.png       # 品牌 logo（设备详情页等处）
└── logo@2x.png    # 高清屏用 logo
```

放置后重启 HA 生效。如果没有这些文件，HA 使用默认占位图标。

### 10.3 自定义图片图标（放在 HA 的 www 目录）

如果希望某个实体显示自定义图片（而非 MDI 图标），把图片放到 HA 配置目录的
`www/` 下，然后通过 `/local/` 路径引用：

```
<HA配置目录>/www/images/my_tv_icon.png   ← 图片放这里
```

引用方式（在实体类的 `__init__` 中设置）：

```python
self._attr_entity_picture = "/local/images/my_tv_icon.png"
```

`www/` 目录下的文件会被 HA 以 `http://<HA地址>:8123/local/...` 直接访问。

> 小结：**改实体图标 → 改代码里的 `_attr_icon`（MDI 名）**；
> **换集成品牌图标 → 在集成目录放 `icon.png`/`logo.png` 系列文件**；
> **用自定义图片 → 放 `www/` 目录并用 `/local/` 引用**。
