# 更新日志

本项目遵循[语义化版本](https://semver.org/lang/zh-CN/)。

---

## [1.8.14] — 2026-12-28

### 修复

- **VSS 轮询偶发失败时保留上一帧数据**（PR #185）：VSS 偶发 HTTP 401（自动重试一次后仍 401、
  或网络抖动/SSL 超时）时，之前 `coordinator` 的 except 分支不保留 `vss` → 那一轮所有实体
  闪成 unavailable。现在保留上一帧 `vss` / `vss_polled_at` 并标 `vss_skipped`（诊断可见）。

---

## [1.8.13] — 2026-12-28

### 修复

- **续航显示工况（CLTC / WLTC）支持模板路径**（PR #183，作者 lifanxi）：
  - 带 `{{AccountId}}` 的模板路径（`Vehicle.{{AccountId}}.CarSettings.Preference.CLTCWLTC`）
    不再放进 `paths`（服务端 400），改走 `templatePaths: [{templatePath, keyVars}]`，
    从 `templateItems` 读；`AccountId` 取 `Vehicle.Account.Cloud.VehicleAccounts` 里 owner 账号
  - 补 `CLTCWLTC` 翻译（0=CLTC，1=WLTC）
  - 前端卡片按工况自动切换 CLTC / WLTC（`lixiang-auto-bind.js` / `lixiang-app-home.js` /
    `lixiang-overview-card.js` / `lixiang-charge-page.js`），`lixiang-app.js` 补
    `window.LixiangAutoBind` 判断防旧缓存
- 测试：`test_range_mode_auto_switch.py` 在 Node 26 下兼容（`navigator` 只读 → `Object.defineProperty`）

### 补记（此前发布漏写 CHANGELOG）

- v1.8.11：#181 三档方向盘加热（`wheel_heat.py` + `fan.py`/`switch.py` 支持）+ 状态门控顺序修正
- v1.8.12：移除 app_config 中未使用的 WeChat App ID

---

## [1.8.10] — 2026-12-23

### 新增

- **冰箱 Climate 实体**（PR #179）：按手机 APK 的冰箱能力值区分策略 ——
  - V1（能力值 1）：关闭 / 制冷 / 制热；制冷 0–7°C，制热 35–50°C
  - V2（能力值 2，`hmi_platform=1`）：电源 + 六档预设（冷冻/冰沙/冷藏/药妆/温奶/热饮）；
    制冷 −6–15°C，制热 35–50°C；负温以有符号字符串下发
  - 能力判定优先 `Hpcm.hc_car_refrigeratory`，缺失时回退 `ConfigCode.vehRefrigerator == "LI1"`
  - 停止注册「空调控制类型」select 与「空调设定温度」number 控制实体，
    空调统一由 climate 实体提供（只读温度信号保留）

### 说明

- v1.8.9 发布于 #179 合并之前（不含冰箱功能），本版补上。

---

## [1.8.9] — 2026-12-23

### 修复

- **8797 平台（`hmi_platform == "1"`）的 LiMesh 分流真正生效**（PR #178）：
  - 正常 VSS 轮询路径补 `set_last_vss`（此前只在 M 系分支回填 → X 系 `_hmi_platform()` 恒为空，
    「8797 全走 LiMesh」实际不生效）
  - `hmi_platform` 缓存：某轮缺 Hpcm 时保留上一次有效值
- **8797 车型 LiMesh 空调参数**（PR #178，作者 8797 实车验证）：
  开机 `acCtrlType=frtACAUTOSw`（`acCountdownTimer=30`）；独立调温 `setACTemp`；
  回执未知时回读 VSS 开关状态确认（避免重复发送）

### 重构

- PR #178 复核修正（PR #180）：
  - LiMesh 错误加结构化 `submitted` 标志（已提交回执未知 / 未发送），climate 回读确认不再靠消息字符串
  - `li_api.mesh_all_commands()` 公开（`_mesh_all_commands` 保留兼容）
  - `_platform_from_vss` 容错 `"6.0"` / 数字 / 空白
  - mesh 调温分支补乐观温度（UI 立即显示新设定）

---

## [1.8.8] — 2026-12-23

### 修复

- **未启用 LiMesh 的明确提示**（PR #177）：
  - **8797 平台（`hmi_platform == "1"`）未启用 LiMesh**：`send_command` 直接抛
    `LiChannelNotSupported`（不再白发一次 HTTP 2001），提示
    「请在集成选项把『车控方式』设为 LiMesh —— 该平台 HTTP 通道对所有车控都会返回 2001」。
  - **X 系 JOB 类命令未启用 LiMesh**：只读原因/异常文案从「当前版本不支持控制」
    改为引导启用 LiMesh（仍含 LiNdn / 不支持 关键词，两处逐字一致）。

---

## [1.8.7] — 2026-12-23

### 修复

- **场景模式 select：VSS `SceneMode.ModeState=1` 也视为「关闭」**（PR #176）—— 实车采样
  （L6）：`open` 露营 → 3；`quit` 后稳定为 **1**（不是 0）。#174 只把 0 当「关闭」，
  导致退出后 select 显示 unknown、再选「关闭」报「无法确定当前场景模式」。
  现在 `ModeState in (0,1)` → 「关闭」；已是关闭时选「关闭」= no-op。
- 场景模式实车复验（充电完成时）：选「露营」→ `open` 3 成功；选「关闭」→ `quit` 3 成功；
  select 状态正确跟随 VSS。

---

## [1.8.6] — 2026-12-23

### 新增

- **8797 平台（`hmi_platform == "1"`）启用 LiMesh 后全部车控走 LiMesh**（PR #175）：
  该平台 HTTP 通道对所有车控返回 2001（实测）→ 不再按 `_JOB_CHANNEL_COMMANDS` 分流，
  启用 LiMesh 后锁车/空调/车窗/尾门等全部走 LiMesh（默认 vehCtrlJobList 路由，SS4）。
  `hmi_platform != "1"` 的平台（如 L6 的 6）行为不变。**i6 车主实车验证通过**。
  - 判据：`_last_vss` 的 `hu_diag`（`Vehicle.HU.Diag.Hpcm`）→ `hmi_platform`

---

## [1.8.5] — 2026-12-22

### 新增

- **X 系启用 LiMesh 后「开始充电 / 停止充电」按钮**（PR #172）：
  `button.li_xiang_l6_kai_shi_chong_dian` / `..._ting_zhi_chong_dian`
  （`remote_charge_control` + `controlType="0"` + `statusControlRequest` 1/0）。
  仅非 M 系且启用 LiMesh 时创建。
- **场景模式控制**（PR #173 + #174）：启用 LiMesh 且车型支持 `remoteSceneMode` 时
  创建 `select.li_xiang_l6_chang_jing_mo_shi`（**露营 / 洗车 / 离车不下电 / 宠物 / 关闭**）
  与 `button.li_xiang_l6_chong_wu_tui_chu_bing_bi_suo`（宠物退出并闭锁）。
  - 走 JOB：`open` / `quit` / `quit_lock` + `{timestamp, sceneMode}` →
    `mob.metaJobService.sceneModeCtrl`
  - **SS3 形态**（平铺 + VAT `token`，对齐 App `hmi_platform=6` 的 L6 行为）
  - `3029 VEHICLE_SUCCESS_XMODE_PROGRESSING` 视为进行中，继续等 `done`
  - VSS `Vehicle.CarSettings.SceneMode.ModeState` 直接是场景编号（0=未设置、3=露营…），
    select 按号显示当前模式
  - 实车（L6，充电中）验证：露营/宠物 开启与退出、宠物退出并闭锁 均成功
  - 「小憩(2)」L6 车端返回 301「未知的模式」→ 不在选项中

### 修复

- `LiMesh` 车辆拒绝原因显示（进入 1.8.3 之前的累积说明见各版本）
- 文档：README 恢复 QQ 群与赞助二维码（PR #169）、同步功能/服务表（PR #170）、
  纠正 LiNdn 长连接状态（PR #171）

---

## [1.8.4] — 2026-12-21

### 修复

- **主 Bearer 续期后同步 `_app_token`**（PR #167）：`refresh_token` 免密续期只更新了
  `_main_bearer`，而 `X-CHJ-TOKEN` 用的是 `_app_token` —— 续期后仍发旧 token，
  可能触发「账号登录已过期」。现在续期后同步更新。
- **车辆拒绝原因改用独立字段传递**（PR #167/#168）：服务端 `msg` 不再拼进
  `str(ControlError)`（保持错误文本干净，符合既有安全断言），改由 `ControlError.detail`
  / `LiCommandError.detail` 传递，展示层（哨兵/拍照/充电上限）再拼成
  「车辆返回 {code}：{原因}，未重发」；`label_command_error` 重建错误时也保留 `detail`。
- **M 系判据兜底**（PR #167）：`li_api._ability` 改为在 try 外挂载（`get_ability` 失败也置
  `None`）；`mesh_enabled` 增加 `_use_send_command_channel()` 兜底（能力表缺失时仍能识别 M 系）。
- 删除 `get_realtime_state` 中一行不可达 `return`。

---

## [1.8.3] — 2026-12-21

### 修复

- **LiMesh 车辆拒绝原因显示**（PR #166）：失败回执带上服务端 `msg`，不再只显示一个数字；
  例如远程拍照在车辆已启动时显示「车辆返回 2：车辆已启动，不支持远程拍照，未重发」。
  适用：哨兵/拍照/充电上限等走 LiMesh 的设置类命令。

---

## [1.8.2] — 2026-12-21

> 补齐 LiMesh 移动端设置（充电上限、预约充电、电池保温、哨兵模式、远程拍照等），
> 修复 LiMesh 在 L6 / 老平台与长连通道上的多处兼容问题，并统一 M 系车型判据。

### 新功能

- **LiMesh 移动端设置**（PR #161，社区贡献者 `gao19970120`）：充电上限、预约充电开关、
  预约开始/结束时间、充电模式、电池保温、哨兵模式、远程拍照均可通过 LiMesh 控制；
  新增前备箱极性处理、按车辆动态查询 GNS 网关、设置请求排队（最多 3 条）。
- **`remote_ai_open` / `remote_ai_close`** 等年卡 AI 开关归入 JOB 通道命令表。

### 修复

- **各 scope token 按 `expires_in` 动态刷新**（PR #160）：不再固定缓存 780 秒，
  避免 MMS 等短有效期令牌过期后持续 HTTP 500。
- **LiMesh 路由通道兼容**（PR #162）：
  - 兼容 cnhz2n01 网关返回的 `_jobList_` 历史（不再要求必须以 `["SYNC"]` 结尾）；
  - 跳过 keepalive `ping` 消息（等待回执超过 20 秒不再被 `ValueError` 打断）；
  - 哨兵确认同时接受 `sentinelSwitch` 的 `1` 与 `2`（激活态），不再误报 unconfirmed；
  - `control_channel=limesh` 时仅 JOB 类命令走 LiMesh，其余命令（空调、座椅、车窗、锁车、
    后备箱等）仍走 HTTP `cmd/send`——与 App 前台行为一致（此前 AC/锁车发 LiMesh 返回 2001）；
  - M 系优先于 LiMesh，不走 LiMesh。
- **移除路由通道 8 秒回执截断**（PR #163）：充电/哨兵按调用方超时（40 秒）等待完整回执，
  拍照 120 秒；提交后仍不自动重发。
- **统一 M 系判据**（PR #164）：`fan.py` / `number.py` / `features.py` 等统一使用
  `m01_state.is_m_series(ability)`（`platform=="1"` 或 `unityModel` 以 `M0` 开头）；
  `li_api._ability` 挂载、`mesh_enabled` 对 M 系门控；button 的「通道」属性按实际通道显示。
- **LiMesh 授权过期**（PR #165）：`vss_token` 改用当前主 Bearer，不再使用授权时保存的快照；
  授权失效时自动刷新（`refresh_token` 续期，失败则密码重登）后重试一次。
  README / `docs/LIMESH.md` 同步更新分流与授权刷新说明。

---

## [1.8.0] — 2026-12-20

> 新增**可选的 LiMesh 车控通道（实验性）**——由社区贡献者 `gao19970120` 实现（PR #157），
> 为 8797 平台车型在传统控制方式无效时提供另一条路径。默认关闭，不影响现有控制方式与用户配置。

### 新功能（实验性）

- **LiMesh 车控通道**：在集成选项里把「车控方式」选为 `LiMesh` 即可启用。首次需填写「凭据」和 `key`
  完成授权；之后使用当前 HA 登录会话自动完成 FAMILY → VSS → IoT2 → 证书授权。
  - 纯 Python 实现完整 LiMesh 协议栈：SHS 密钥交换 + BoxStream 加密流 + NDN relay
    （网关 `11026` 端口）+ SS4/P-256 ECDSA 车控签名，凭据本地 0600 权限存储。
  - 命令结果回执兼容 `progress` / `done` 两种明确成功状态（`code=0 success=true`），
    避免「已执行成功却显示结果未知」。
  - 命令代际守卫 + 提交后不重放，失败时明确提示「结果未知，请核对车辆状态」。
  - 作者已在 8797 平台车型实测座椅通风成功；**其他车型/命令未验证，请谨慎使用**。
  - 新增 `lixiang_auto.probe_limesh_auth` 诊断服务（仅管理员可调用）。
  - 新增 `docs/LIMESH.md` 配置说明。

### 修复

- **LiMesh 授权失败提示**：补齐 `strings.json` / `zh-Hans.json` 缺失的 `iot2_auth_failed`
  翻译键（此前中文用户只能看到原始 key）；移除未使用的 `mesh_invalid` 死配置。
- **依赖声明**：`PyNaCl==1.6.2` 改为 `pynacl>=1.6.2`（hassfest 不允许用 `==` 锁死 HA 自身依赖的版本）。
- **CI 敏感扫描**：`validate.yml` 内置 `SENSITIVE_PATTERNS` 正则的 `\.` 改为 `\\.`
  （原写法不是合法 JSON 转义，fork PR 无 secret 时 fallback 触发失败）。

## [1.7.3] — 2026-12-18

> 修复 + 性能/健壮性优化（参照社区 fork `shinnaluo/ha-lixiang` 的改进，逐项在本仓库核对后落地）。

### 修复

- **「401 自动重试」从未生效**：`policy.run_with_retry` 只 `except TokenExpired`，
  但 `_signed_call_raw` 遇 HTTP 401 抛的是普通 `LiApiError`（`urllib.error.HTTPError`
  分支），不是 `TokenExpired` 子类 → 进不了重试分支。自 2026-09-23 引入「401
  自动重试」以来实际一次都没生效（用户只能点两次才成功）。改用兼容层
  `is_token_expired` 判定（结构化类型 / `status==401` / 旧消息格式三种都认），
  并补充车控被 401 拒绝时的可操作提示。
- **首次登录信任探测 7 次连发**：`config_flow._RETRY_GAPS` 里 `if _i < len(...) - 1:
  sleep(_gap)` 缩进在 `for` 外面 → 7 次 `try_login` 背靠背连发（每次都撞 429 限流），
  只在最后睡一次。修复为每次失败按 `_RETRY_GAPS`（1/2/3/5/5/8/10 秒）等待后重试。
- **`/lixiang-login/create` 匿名可调**：该端点会创建登录会话（手机号+密码+device_id），
  此前 `requires_auth=False` → 未登录 HA 的客户端可匿名 POST 建会话。改为 `requires_auth=True`
  （前端 `login_page.html` 只调 `/lixiang-login/status`，不存在匿名调用方）。

### 性能 / 健壮性

- **basics 10 分钟 TTL 缓存**：车辆基础信息每轮都拉（每周期 3 次请求之一）→
  缓存 10 分钟；在线场景每周期 3 → 2 次请求（-33%）。
- **派生信号 `eval` 编译缓存**：`compute` 表达式每轮每信号重新 `eval` → 按字符串缓存只编译一次。
- **传感器属性热点缓存**：`extra_state_attributes` 的 `device_registry` 查询 +
  车型/车系/能力计算按 `(device, data 帧)` 缓存，避免 100+ 实体每轮重复查询。
- **通知轮询失败退避**：`_NotifyPoller` 连续失败时指数拉长间隔（60s→…→30min 封顶），
  成功一次回到 60s —— 此前每 60s 重试，被限流/服务异常时持续轰炸 MMS 并刷屏。
- **只读接口 keep-alive**：VSS `vss:get-batch` / 通知列表 / M 系 `real-time-state` /
  travel 等幂等只读请求改走线程局部 `http.client.HTTPSConnection`（省掉每轮 TLS 握手）；
  连接层异常自动回退原 `urllib` 路径；**车控等命令请求不走 keep-alive**（避免重试重复下发）。

### 服务输入校验 / 工程质量

- **14 个服务补 `vol.Schema`**（新文件 `service_schemas.py`）：
  `extra=vol.ALLOW_EXTRA`（老脚本多余字段不报错）、类型宽松（`Coerce(int)` 接受 "2026"/2026）、
  必填对齐 handler 要求（`create_task` 的 name/actions、`get_file_urls` 的 file_keys、
  `update_task`/`delete_task` 的 config_id）；可选字段容忍 `None`；config_id 拒绝空值。
- **`strings.json` 补 `rate_limited`**（与 `translations/zh-Hans.json` 一致；修 v1.7.1 遗留）
- **`by_freq`/`paths_for` 结果缓存**、**派生信号 eval globals 提到模块级**（不再每轮复制 `signals.__dict__`）
- **清掉 12 处未定义名**（`__init__.py` 的 `json`/`Any`/`CONF_ACCESS_TOKEN`/`safe_filename_token` 顺序，
  `button.py` 的 `_label`/`err`，`diag_redact.__all__` 的 `LOCATION_SIGNAL_IDS`）
  —— 都是历史遗留、运行时 NameError 隐患（只在对应路径被走到时炸）
- **CI**：新增 pyflakes 未定义名字检查；敏感扫描未配置 `SENSITIVE_PATTERNS` 时用内置默认规则
  （手机号/内网 IP，仅告警，不再空转跳过）；`actions/checkout@v5`、`setup-python@v6`
- **manifest**：补 `after_dependencies`(frontend)、`categories`；`loggers` 改为完整名
- **brand 图标**：`icon.png` 192→256、`icon@2x.png` 384→512（HA 规范尺寸）

---

## [1.7.2] — 2026-12-05

> 修复：空调温度属性迁移保持旧版 HA 兼容。

### 修复

- **HA ≤ 2026.10 上空调「当前温度 / 设定温度」显示为空**：#152 把
  `current_temperature` / `target_temperature` 改名为 `native_*`，
  但 `native_*` 直到 HA 2026.11 才引入，而 `hacs.json` 仍声明最低
  2024.1。现在按基类能力二选一：新版用 `native_*`（不再产生弃用告警），
  旧版继续用旧名，两种版本温度显示都正常。控制逻辑（开关 / 调温 /
  模式）无变化。

---

## [1.7.1] — 2026-11-07

> 修复：登录被限流时只显示「未知错误」。

### 修复

- **添加集成时遇到 HTTP 429 只显示「未知错误」**：`config_flow` 的错误映射
  只有 `sms_required` / `401` / `(idps|auth|devices)` 三个分支，429 落到
  `else → unknown`。用户看到的是「未知错误，请查看 HA 日志」，
  完全不知道真实原因是「登录太频繁，等一会再试」。
  现在 429（及 `Too Many Requests`）映射为 `rate_limited`，
  中英文都给出明确提示：**不是密码错误，等 10–30 分钟重试**。

---

## [1.7.0] — 2026-11-03

> 正式版：新增**哨兵视频页**（首页哨兵卡进入）、三处界面修复，
> 并**移除会干扰官方 App 的任务大师开关实体**。

### ⚠️ 破坏性变更

- **不再为每个任务生成 `switch.<任务名>` 实体。**
  升级后这些实体消失（含注册表清理），若你在自动化/脚本里引用过，
  改用 `lixiang_auto.update_task`：
  ```yaml
  service: lixiang_auto.update_task
  data:
    config_id: "任务 configId"
    enabled: false
  ```
  原因见下方「修复」。

### 新功能

- **哨兵视频页**：从车控首页「哨兵模式」卡进入，查看近 7 天哨兵事件
  （时间 / 视角数 / 上传状态）、封面缩略图、点击播放。
  卡片主体进入页面，卡内仍保留**独立小开关**一键切换哨兵。
- 新服务 `lixiang_auto.get_sentinel_videos`：返回事件列表
  （`eventId` / `startTs` / `status` / `videos[{coverFilekey, eventDirection, videoFilekey}]`）。
- 新服务 `lixiang_auto.get_file_urls`：把 OSS filekey 换成有时效的签名链接
  （视频与封面按需换取，不预取）。

### 修复

- **任务大师开关会冲掉 App 上的修改（重要）**：旧实现切换时把
  `dict(task)` 整条 `update_task` 回传，而 `task` 取自集成缓存（10 分钟轮询）
  —— 在 App 改完任务后再点 HA 开关，会用最长 10 分钟前的旧快照整条覆盖
  服务端，App 的修改被静默冲掉。这是「集成导致 App 任务大师无法正常使用」
  的直接原因。已删除该实体类，并从注册表清理历史实体。
- **二级页手机右划返回**：改为回到车控主页（此前会直接退出到 HA 主界面）。
  左上角返回按钮与右划手势现在行为一致。
- **车控首页入口区只显示 1 列**：部分环境（小屏、或卡片被放进较窄容器如
  桌面分栏 / 平板多列）入口会掉成单列。现固定两列、卡片自适应缩放。
- **二级页返回箭头方向**：此前图标为「进入」语义（尖朝右），改为朝左的返回箭头。

### 变更

- `sensor.任务大师` 保留（只读汇总：任务数 / 启用数 / 每任务摘要）。
- 四个任务服务保留；`update_task` 的实现是「先 `get_tasks` 拉线上最新 →
  只覆盖传入字段」，不会写回旧快照，可安全用于启停。
- `get_tasks` 失败时的永久性错误（如老车型 `error_code=120009`）不再每
  60 秒重试刷日志。

### 已知限制

- 官方哨兵视频为 **H.265** 编码：Safari 可直接播放，多数 Chrome 桌面与
  Firefox 不支持 —— 此时页面自动降级为「下载观看」，不会只给黑屏。
- 真实车辆近 7 天无哨兵事件时，页面显示「近 7 天没有哨兵视频」。

---

## [1.6.2-beta.4] — 2026-11-03

> 预发布：**移除任务大师的单任务启停开关实体**（修复「集成把 App 任务大师搞坏」）。

### ⚠️ 破坏性变更

- **不再为每个任务生成 `switch.<任务名>` 实体。**
  升级后这些实体消失，如果你在自动化/脚本里引用过它们，改用
  `lixiang_auto.update_task`（见下）。

### 修复

- **任务开关会冲掉 App 上的修改**：旧实现切换时把 `dict(task)` 整条
  `update_task` 回传，而 `task` 取自集成缓存（10 分钟轮询）
  —— 在 App 改完任务后再点 HA 开关，会用最长 10 分钟前的旧快照
  整条覆盖服务端，App 的修改被静默冲掉。这是「集成导致 App 任务大师
  无法正常使用」的直接原因。已删除该类实体，从根上消除该路径。

### 变更

- `sensor.任务大师` **保留**（只读汇总：任务数 / 启用数 / 每任务摘要），无害。
- 四个任务服务 **保留**。启停任务请改用：
  ```yaml
  service: lixiang_auto.update_task
  data:
    config_id: "任务 configId"
    enabled: false
  ```
  `update_task` 的实现是「先 `get_tasks` 拉线上最新 → 只覆盖传入字段」，
  不会写回旧快照。

---

## [1.6.2-beta.3] — 2026-10-30

> 预发布：新增**哨兵视频页**（从车控首页「哨兵模式」卡进入）。

### 新功能

- 新页面**哨兵视频**：近 7 天事件列表（时间 / 视角数 / 上传状态）、
  封面缩略图、点击播放。
- 新服务 `lixiang_auto.get_sentinel_videos`：返回事件列表
  （`eventId` / `startTs` / `status` / `videos[{coverFilekey, eventDirection, videoFilekey}]`）。
- 新服务 `lixiang_auto.get_file_urls`：把 OSS filekey 换成有时效的签名链接
  （视频与封面按需换取，不预取）。
- 车控首页「哨兵模式」卡：**点卡片主体进入视频页**；
  卡内保留**独立小开关**可一键切换哨兵（原能力不丢）。

### 已知限制

- 官方视频为 **H.265** 编码：Safari 可直接播放，多数 Chrome 桌面与
  Firefox 不支持 —— 此时页面自动降级为「下载观看」，不会只给黑屏。
- 真实车辆近 7 天无哨兵事件时，页面显示「近 7 天没有哨兵视频」。

---

## [1.6.2-beta.2] — 2026-10-28

> 预发布：三处界面修复（返回手势 / 入口列数 / 返回箭头方向）。

### 修复

- **二级页手机右划返回**：改为回到车控主页（此前会直接退出到 HA 主界面）。
  左上角返回按钮与右划手势现在行为一致。
- **车控首页入口区只显示 1 列**：部分环境下（小屏设备、或卡片被放进较窄的
  容器如桌面分栏/平板多列）入口会掉成单列。现固定两列、卡片自适应缩放，
  与官方 App 一致。
- **二级页返回箭头方向**：此前使用的图标为「进入」语义（尖朝右），
  已改为朝左的返回箭头。

---

## [1.6.2-beta.1] — 2026-10-27

> 预发布：新增**哨兵视频事件列表**（只读）。

### 新功能

- 新服务 `lixiang_auto.get_sentinel_videos`：返回近 7 天哨兵视频事件
  （eventId / 开始时间 / 上传状态 / 视频文件 key）。
- 参数：`vin`（多车时指定）、`limit`（条数上限，默认 20）。
- 下载：拿返回里的 `videoFilekey`，用现有的 OIS 交换（驻车照片同款）按需换签名 URL。
- 已知：视频为 H.265 编码，部分浏览器不能直接播放。
- 解析行为与官方 App 对齐：`videoList` 字符串解析、空视频事件过滤。

> 接口规格由 L7 车主实测提供（#140/#142）。L7 上的验证结果欢迎回帖。

---

## [1.6.1] — 2026-10-27

> 维护版本：**信息安全加固**、代码注释措辞清理，以及车控页 / 总览卡的一批
> 界面修复与对齐。

### 安全与合规

- **信息安全加固**（2026-10-26）。
- 代码注释措辞清理：移除不必要的内部实现来源描述。

### 空调页

- 新增**座椅可视化区**：按车型自动匹配座椅布局图（5 座 / 6 座 / 4 座）。
- 座椅加热 / 通风支持**三档循环**（关 → 1 档 → 2 档 → 3 档 → 关），
  图标随档位变化（加热暖色线条、通风蓝色扇叶，数量与深浅同步）。
- 方向盘加热改用官方图标。
- 座椅按钮位置与间距校准。

### 车辆总览

- 宽屏下「车辆位置」与「更多车辆数据」改为**左右布局**（窄屏仍为上下）。
- 车辆位置地图放大。
- 续航进度条改用语义色（纯电绿 / 燃油蓝）。

### 车控主页

- 卡片高度对齐（电量 / 哨兵 / 功能入口卡等高）。
- 卡片支持拖拽换位、长按隐藏与恢复。
- 修复二级界面点击无响应的问题。

### 其他

- 清理 3 个不再使用的占位图标文件。

---

## [1.6.0] — 2026-10-20

> **正式版**。本版核心是**理想ONE（M 系）车控从不可用到可用**，
> 以及**影响所有车主的数值型 sensor 崩溃修复**。
> 车控已由 ONE 车主真机验证通过。

### ★★★ 理想ONE 车控打通（本版最大成果）

**背景**：ONE 的**所有**车控命令都失败（锁车、车窗、尾门、空调、座椅…）。
逐层排查与车主日志实证，定位到 **4 处缺口**并全部补齐：

| 缺口 | 根因 | 修复 |
|---|---|---|
| **① 取 token 被拒（真凶）** | `SCOPE_MESH` 只有 **3 项**，官方是 **5 项**；我们 2026-10-08 就实测过「子集被 SSO 拒、完整包才通过」 | 新增 `SCOPE_MESH_FULL`（官方 5 项），M 系用它取 MESH |
| ② cmdKey 只映射了锁车一把 | 其余用 X 系键发 send-command | 补全 10 条映射 + 反向表 + 13 个官方 cmdKey |
| ③ cmdData 格式错 | M 系简单命令**不带参数**（官方 `setCommandKey` 后直接发，无 `setCommandData`） | 新增 `_M01_CMDDATA_KEYS` 白名单 |
| ④ AC 家族完全没做 | M 系换的是 **commandKey**（9 个）+ `{Type:"编号",Temp}` | 新增 `m01_control.py`（补齐 M 系 commandKey 与参数映射）|

**AC 家族 Type 编号表**（官方实证）：
```
1/2 方向盘 · 3-6 主驾 · 7-10 副驾 · 11-14 后排左 · 15-18 后排右
19/20 空调开关 · 21 调温 · 22/23 快冷快热 · 24/26 关 · 25/27 通风档
```

**哨兵模式**：M 系 commandKey = 官方 **`55.0`**（HTTP send-command，非 JOB）

**token 兜底**：MESH 换取失败时退回主 Bearer（`send-command` 与 `real-time-state`
同属 `/ssp-as-mobile-api/v3-0/`，后者在 ONE 上实测可用）

**车型判据改为事实驱动**：用 `real-time-state` 里 M 系独有的顶层字段
（`versionSupport` / `wheelWarmStatus` / …）做指纹，不再依赖取不到的 `modelId`。

### 🐛 影响所有车主的崩溃修复

数值型 sensor（有 `state_class` 或 `unit`）拿到字符串值时，
HA 内部 `int()` 抛 `ValueError` ⇒ **整个 coordinator 的 listener 崩掉**
⇒ 那一轮所有实体都不刷新（实测 396 次/6h）。
修法：平台出口统一拦截 —— 数值型 sensor 拿到非数值就返回 `None`。

### ✨ 显示：全部裸值翻译（车主截图驱动）

| 信号 | 实测 → 现在 |
|---|---|
| 电源模式 | `0` → **熄火**（`2` → 整车通电）|
| 充电口盖 | `0` → **关闭** |
| 环灯 | `1` → **开启** |
| 远程启动状态 | `0` → **未启动** |
| 充电状态 | `10` → **未充电**（官方 `LXVehicleChargingStatus` 15 项）|
| 空调开关 | `1` → **开启** |
| 在线状态 | `0` → **离线** |
| 钥匙在车提醒 | `0` → **正常** |

★ 只翻译**开关位/布尔**字段，不动状态枚举（避免「用状态冒充开关」）✓
★ X 系不带 `__m01_` 标记 ⇒ **完全不受影响** ✓

### 📊 传感器大幅补齐（ONE）

ONE 的 `real-time-state` 响应含 **150 个叶子字段**，此前只映射 42 个。
补齐后达 **71 个**（复用 signals.py 已有键名，不重造）：
充电电压/电流 · **车外温度**（新键）· 四座加热通风档位 · 副驾/两后门锁。

### 🖱️ 车控卡片支持拖拽排序

在 `.row2` 内的卡片（空调/位置/里程/电量/哨兵）支持**长按拖拽换位**：
· 纯 Pointer Events 自绘跟手（**不依赖 HTML5 drag&drop** ⇒ iOS 也能用）
· **长按 350ms 才起拖** —— 卡片本身可点（点空调卡跳空调页）
· 支持**跨组拖动**，顺序存 `[{id, host}]` 全局结构，刷新后还原
· 拖动过会**吞掉随后补发的 click** ⇒ 不会误跳二级界面

### 🐛 其它修复

- 任务大师 120009：不再当「永久失败」（它是缺参数问题），改为降噪重试
- 行程查询：M 系前置拦截（此前 10 秒刷 13 条 100035）
- `_task_permanent` 属性补声明（此前每轮 AttributeError）
- 充电页/车控页布局：手机宽度阈值 330px → **340px**（对齐官方 358px 实测）
- 错误文案如实化（不再声称「尚未适配」）

### 测试

- 全量 **2519 passed, 9 skipped**
- 新增 `tests/test_drag_browser.mjs`（无头 Chrome + 真 PointerEvent）与
  `tests/test_drag_jsdom.mjs` —— 拖拽 7 项真浏览器验证
- 防回归：判据不得用猜的 modelId / 属性必须初始化 / AC 翻译 / 裸值翻译 /
  X 系不受影响 / 数字键不得下发 / 480px 不收两卡

### ⚠️ 已知限制

- 数字键 8 条里 7 条走专用 HTTP 端点（更可靠），哨兵走 `55.0`
- 剩 2 项未实现：自动泊车、蓝牙尾门（未找到可用 commandKey）
- 快速制热/制冷的 22/23 对应为推断（一行可对调）
- 拖拽目前只支持 `.row2` 内的卡片；快捷按钮/入口瓦片未做
- 长连接（LiNdn）仍未通 —— X 系充电控制等 JOB 命令暂不可用

## [1.6.0-beta.6] — 2026-10-20

> **预发布（Beta）**：理想ONE（M 系）**车控协议层完整覆盖** + **全部裸值显示修复**。

### ★★ 核心：为什么 beta.5 没变化、这个版本才真正生效

beta.5 里**错误文案已经写了**「M 系已改走 send-command」，
但**根因修复当时还没提交** ⇒ 文案承诺了、代码没兑现 ⇒ 报错一模一样。

本版把 10 个修复一次性带上（均为实测验证，非推测）。

### ✅ 车控：M 系命令协议层补齐

| 缺口 | 根因 | 修复 |
|---|---|---|
| **① 取 token 被拒（真凶）** | `SCOPE_MESH` 只有 **3 项**，官方是 **5 项**；我们 2026-10-08 就实测过「子集被 SSO 拒、完整包才通过」 | 新增 `SCOPE_MESH_FULL`（官方 5 项），M 系用它取 MESH |
| ② cmdKey 只映射了锁车一把 | 其余用 X 系键发 send-command | 补全 10 条映射 + 反向表 + 13 个官方 cmdKey |
| ③ cmdData 格式错 | M 系简单命令**不带参数**（官方 `setCommandKey` 后直接发，无 `setCommandData`） | 新增 `_M01_CMDDATA_KEYS` 白名单 |
| ④ token 类型静态定不了 | `Authorization` 不在 M 系库里（上层注入） | MESH 失败时退回主 Bearer（有依据的备选） |
| ⑤ AC 家族完全没做 | M 系换的是 **commandKey**（9 个）+ `{Type:"编号",Temp}` | 新增 `m01_control.py`（补齐 M 系 commandKey 与参数映射） |

**AC 家族 Type 编号表**（官方实证）：
```
1/2 方向盘 · 3-6 主驾 · 7-10 副驾 · 11-14 后排左 · 15-18 后排右
19/20 空调开关 · 21 调温 · 22/23 快冷快热 · 24/26 关 · 25/27 通风档
```

**哨兵模式**：M 系 commandKey = 官方 **`55.0`**（HTTP send-command，非 JOB）
⇒ ⚠️ 但该车 `versionSupport` 无哨兵项（服务端未开通）⇒ 实体不会创建 ✓

### ✅ 显示：全部裸值翻译（车主截图驱动）

截图「电源模式 = 2」→ 裸数字看不懂。本版修完**所有同类**：

| 信号 | 实测 → 现在 |
|---|---|
| 电源模式 | `0` → **熄火**（`2` → 整车通电）|
| 充电口盖 | `0` → **关闭** |
| 环灯 | `1` → **开启** |
| 远程启动状态 | `0` → **未启动** |
| 充电状态 | `10` → **未充电**（官方 `LXVehicleChargingStatus` 15 项）|
| 空调开关 | `1` → **开启** |
| 在线状态 | `0` → **离线** |
| 钥匙在车提醒 | `0` → **正常** |

★ 只翻译**开关位/布尔**字段，不动状态枚举（避免「用状态冒充开关」）✓
★ X 系不带 `__m01_` 标记 ⇒ **完全不受影响** ✓

### 🐛 其它修复

- 任务大师 120009：不再当「永久失败」（它是缺参数问题），改为降噪重试
- 行程查询：M 系前置拦截（此前 10 秒刷 13 条 100035）
- `_task_permanent` 属性补声明（此前每轮 AttributeError）
- 车型判据改为**事实驱动**（`real-time-state` M 系独有字段，不再是猜的 modelId 前缀）
- 错误文案如实化（不再声称「尚未适配」）

### 测试

- 全量 **2515 passed, 9 skipped**
- 新增防回归：判据不得用猜的 modelId / 属性必须初始化 / AC 翻译 / 裸值翻译 / X 系不受影响
- 变异测试确认测试有效（删掉声明/改回 3 项 scope → 测试失败）

### ⚠️ 已知限制

- **理想ONE 车控：协议层全部证据化，但仍待真机验证**（账号受短信风控，本方无法登录）
- 数字键 8 条里 7 条走专用 HTTP 端点（更可靠），哨兵走 `55.0`
- 剩 2 项未实现：自动泊车、蓝牙尾门（未找到可用 commandKey）
- 快速制热/制冷的 22/23 对应为推断（一行可对调）

## [1.6.0-beta.5] — 2026-10-19

> **预发布（Beta）**：★ 修复理想 ONE 车控「按车型分派」失效 ——
> beta.4 里的分派判据是从未被实测过的猜测值，导致 M 系车控**根本没有走新通道**。

### ★★ 核心：车型判据改为**事实驱动**（beta.4 的分派恒为 False）

**beta.4 的判据**：

```python
modelId.startswith("1002043") or platform == "1"
```

**问题**（对方 2026-10-19 实机反馈暴露）：

| 判据 | 实际情况 |
|---|---|
| `modelId` | 要靠 `get_vehicles()`，**M 系车主往往取不到** ⇒ 恒 False |
| `platform` | `get_vehicles()` **根本不返回该字段** |

⇒ **分派从未触发** ⇒ M 系一直走 `cmd/send` ⇒ 一直 `access_denied`
⇒ 也就是说 beta.4 宣称的「M 系改走 send-command」**实际未生效**。

**修复**：改用 `real-time-state` 响应里**只有 M 系才有**的顶层字段做车型指纹：

```
versionSupport · wheelWarmStatus · ringLightStatus · remoteStartStatus
vehPowerMode · otaUpgradeInfo · vehOnlineStatus · seatStatus
airConditioningStatus · chargeSetting · caseCoverStatus · rearviewMirrorFoldStatus
```

**为什么可靠**：

1. 这些字段在 ONE 的实测响应里**确实存在**（逐字段核对）；
2. 在 L6（X 系 VSS）响应里**不存在** ⇒ 不会误判 X 系；
3. 集成本来就在拉这个接口（只读数据正常 ⇒ 已验证可用）。

### 🐛 错误文案更正

原文案称「M 系的授权体系尚未适配」—— **已经适配了，说法不实**。
现改为如实说明：M 系已改走官方 `send-command`（仅需 MESH）；
若仍失败，请核对 ① 版本 ② 账号是否车主本人 ③ `probe_send_command` 的结果。

### ✅ 验证（真实 ONE 数据）

```
无数据          → False ✓（不误判）
真实 ONE 响应  → True  ✓（12 个字段全命中）
X 系形态响应   → False ✓（不误伤 X 系）
```

（过程中实测抓出一个真 bug：类属性漏写 `self.` 导致 `NameError` ⇒ 已修 ✓）

### 🧪 测试

- 全量 **2421 passed, 9 skipped**
- 新增 4 条防回归：
  - 判据里不得再出现猜的 `modelId`
  - 必须用 M 系独有响应字段做判据
  - `get_realtime_state()` 必须写入缓存（否则判据永远拿不到数据）
  - 错误文案不得再声称「尚未适配」

### ⚠️ 已知限制

- **理想 ONE 车控：通道与判据均已改对，但仍待真机确认**
  （若失败，请在「开发者工具 → 动作」调用 `lixiang_auto.probe_send_command`
  并把结果反馈 —— 它能区分「通道已通，只差 cmdKey」与「入口即拒，需换授权」）
- 家人 / 授权账号的远程车控受服务端角色限制（与官方 App 一致）

## [1.6.0-beta.4] — 2026-10-19

> **预发布（Beta）**：理想 ONE 车控改走正确通道 + 传感器大幅补齐 + 一个
> **影响所有车主**的崩溃修复。

### ★ 本版核心：理想 ONE 车控改走 `send-command`（只用 MESH）

**此前 ONE 的所有车控都失败** —— 因为它们都走 `cmd/send`，那需要
**MESH + VAT 两个 token**，而服务端不向 M 系签发 VAT（实测 `access_denied`）。

**改为**：M 系走官方指定的 `send-command`，**只用 MESH**（ONE 拿得到 ✅）。

**依据链（三条独立证据，非推测）**：

1. `subTokenData`（内置 `m01config.json` 的**权威 token 配置表**）：
   - `httpLiMeshServiceV2.scope` 含 `veh-ctrl:cmd-send`（= MESH）
   - `VAT.scope` 全是 X 系 cmdKey ⇒ **VAT 属于 cmd/send 专用**
2. `MControlKeyConst`（M 系 cmdKey 常量表）
   ＋ `BaseAppWidget.H(String, boolean)` 是真正的下发入口
3. L6 实测：`send-command` 仅带 MESH → `100035`（X 系不开放），
   **不是「token 无效」** ⇒ MESH 就够了，不需要 VAT

**一处改，全平台受益**：分派点在 `send_command` 内
（lock / cover / climate / fan / button 都调它），不用改 5 个文件。

**验证**：L6（X 系）`_use_send_command_channel() = False`（不受影响 ✅）；
模拟 ONE（`modelId 1002043…`）= `True` ✅，cmdKey 正确转换为
`remote_central_lock_lock` ✅。

### ✨ 传感器大幅补齐（ONE 的响应 150 字段：42 → 71）

沿用 signals.py 里**已有**的键名（不重造）：

| 补的 | 实测来源 |
|---|---|
| 充电电压 / 电流 | `chargeStatus.voltage=377.0 / current=0.0` |
| **车外温度**（新键）| `temperatureStatus.outdoorTemperature=17.5` |
| 四座加热通风档位 | `seatStatus.{fl,fr,rl,rr}SeatHeatVent` |
| 副驾/两后门锁 | `doorSwitchStatus.<门>.isLock`（此前只有主驾）|

### 🔧 诊断服务 `probe_send_command`

用**服务端一定不存在**的 cmdKey 探测（**不会动到车**）：
- 返回「命令不存在」→ 通道已通（只是 cmdKey 不对）
- 返回 `100035` / `access_denied` → 入口就拒（需换授权）

用于确认 ONE 车控的真实状态（HACS 用户点一次即可）。

### 🐛 任务大师 120009：更正为「缺参数」（不是不支持）

- ONE 的 `versionSupport.taskMaster = 1` → 服务端明确说**支持**
- `120009 = AG_SYSTEM_MISS_PARAM` = **系统缺少参数**
- 同样代码在 L6 上正常（实测 44 条任务）
⇒ 只做**拉长退避**降噪，**不放弃**（保留修复空间）

### 🐛 数值型 sensor 守卫补上 unit

> 详见 beta.3；本条是**影响所有车主**的崩溃修复。

### ✅ Tests

- 全量 **2417 passed, 9 skipped**
- 新增断言：M 系车控分派（4）、传感器覆盖（4）、任务大师处理（3）
- 测试机 0 ERROR · 崩溃 listener 0 次

### ⚠️ 已知限制

- **理想 ONE 车控：代码已改、依据充分，但等真车实测确认**
  （ONE 车主账号当前卡在短信风控，需先在手机 App 登录一次）
- 家人 / 授权账号的远程车控受服务端角色限制（与官方 App 一致）
- 长连接（LiMesh/NDN）尚未接入

## [1.6.0-beta.3] — 2026-10-18

> **预发布（Beta）**：修一个**影响所有车主**的崩溃 bug + 理想 ONE 车控诊断。
> 建议所有测试版用户升级。

### 🐛 Fixed — 数值型 sensor 把 HA 监听器搞崩（**影响所有车主 · 本版最重要**）

**现象**：HA 日志持续刷

```
Unexpected error updating listener <id> for lixiang_auto
  栈：components/sensor/__init__.py:730  numerical_value = int(value)
       ValueError: invalid literal for int() with base 10: '未知'
```

**后果**：整个 coordinator 的 listener 崩掉 → **那一轮所有实体都不刷新**。

**实测频率**：车主 396 次 / 6h；我们自己的测试机 234 次 / 6h（约 55 秒一次，稳定复现）。
**两个账号（X 系 / M 系）都会发生** —— 此前一直没被发现是因为没人翻日志。

**根因**（抓栈 + 逐实体核对得出，非推测）：

1. `render_value()` 对「无数据」返回**字符串** `STATE_UNKNOWN`（共 25 处）；
2. 本集成有 **43 个声明了 `state_class` 的 sensor**（电量 / 功率 / 里程 / 温度…），
   HA 会对它们 `int()` / `float()` 状态值 → 字符串必然抛 `ValueError`；
3. 理想 ONE（M 系）不上报这些信号 → 全部落到 `"unknown"` → 稳定复现；
   X 系上有值所以不崩。实测 M 系数据下有 **17 个** sensor 会触发。

**修法**：在 sensor 平台出口统一拦截 —— 声明了 `state_class` 的实体若渲染结果
无法转成数字则返回 `None`（HA 对 `None` 显示 unknown，且不做数值转换）。
字符串型 sensor 不受影响（「未知」「已关闭」等本就是合法展示值）。

**验证**：部署前约 55 秒 1 次异常 → 部署后连续观察 5 分钟 **0 次** ✓

### 🐛 Fixed — 车控报错不再误导（依据车主实测日志修正两次）

车主实测反馈：理想 ONE **所有控制**都失败，报错是一屏糊满的
`换 token 失败 (remoteVehACSmartControl:… 共 14 个 cmdKey…): HTTP 300 access_denied`。

**本版先去掉那 14 个 cmdKey** —— 服务端 JSON 里带着本次请求的全部 cmdKey，
对用户毫无帮助、还抖出内部细节。改为按 `error` 类型给出「发生了什么 + 下一步」。

**★ 顺带修正了两次错误说法**（留档，避免以后再犯）：

| 曾经的错误说法 | 实测结论 |
|---|---|
| 「家人账号被服务端限制」 | ❌ **车主账号同样被拒** |
| 「车主跑的是 v1.3.0 老版本」 | ❌ 那是**当前代码**的 scope 格式 |

**真实原因**（本机对照实测）：

```
车控需要两个 token：
  ① MESH（aud=1j0vg…）认证      → ✅ 换得到
  ② VAT （aud=5Tc7y…）业务授权  → ❌ access_denied   ← 就是它

  L6 （X 系 · 车主）→ VAT ✅ 1884 字符 JWT
  ONE（M 系 · 车主）→ VAT ❌ access_denied
  同代码 + 同 scope 格式 ⇒ 这套「cmdKey:VIN」scope 属于 X 系，M 系不认
```

**当前状态**：理想 ONE 的远程车控**尚未适配**（M 系授权体系待取证）。
只读数据完全不受影响。提示文案已按车型分情况给出准确说明。

### 🐛 Fixed — 地图在网络受限环境下空白

车控「位置页」一直正常、总览卡却空白 —— 因为两者地图源不同：

| 卡片 | 原实现 | 结果 |
|---|---|---|
| 车控位置页 | 自拉高德瓦片 | ✅ 正常 |
| 总览卡 | HA 官方 `<ha-map>` → 代理 `/api/map_tiles` → OSM | ❌ 空白 |

**实测根因**（非猜测）：

```
OSM 真实 A 记录（DoH）：151.101.193.91 …
国内 DNS 返回：108.160.166.49 / 2a03:2880:…   ← ★ 都是假 IP ★
→ Errno 101 Network unreachable → 代理 502 → 地图空白
同容器内高德 / GitHub / 理想 API 均正常 → 是针对 openstreetmap.org 的 DNS 污染
```

**修法**：总览卡改用与车控位置页**同一套**自绘高德瓦片实现，不再依赖 HA 地图服务。
顺带修正：高德**已下线 `style=6`（深色）→ 404**，统一改用 `style=8`（已加守卫断言）。

### 🐛 Fixed — 多车账号时自动绑定串车

账号里有两辆车时，卡片按中文名匹配会拿到**另一辆**的同名实体 →
「车辆位置」整段不显示。修法：`_pool()` 在配置了 `vin` 时只收该车实体；
新增 `_pick()` 在多候选时优先选状态有值的（仍分不清就不猜，保持既有语义）。

### 📖 Docs

- README 新增「🚗 多车账号」章节（含每车一卡 + `vin` 的写法）
- README 新增「地图不显示」的 **DNS 污染诊断**（含 F12 自查表）
- 调研文档新增 `L系充电管理路径_20261018.md`：查清 L 系车控**只走 JOB 长连接**
  （5 个 JOB 服务清单），解释了「为什么 L 系能看不能控」

### ✅ Tests

- 全量 **2405 passed, 9 skipped**
- 新增断言：数值型 sensor 守卫（3）、M 系专用端点分派（4）、充电按钮（4）、
  车锁取反（1）、家人账号车控提示（4）、多车消歧（2）等
- 测试机双车并存 · **0 ERROR**

### ⚠️ 已知限制

- **理想 ONE 远程车控不可用** —— 服务端不向 M 系签发这套车控授权（见上），
  正在取证适配。**只读数据不受影响** ✓
- 家人 / 授权账号的远程车控受服务端角色限制（与官方 App 一致）
- 长连接（LiMesh/NDN）尚未接入（JWT 已能拿到，NDN 握手未解出）

## [1.6.0-beta.2] — 2026-10-18

> **预发布（Beta）**：理想 ONE 深度补齐 —— 车控通道修正 + 本车功能支持表。
> 请 ONE 车主继续实测反馈。

### ✨ Added — 理想 ONE 专属功能（官方配置表差集确认，非推测）

对比官方两份权威配置表定位到 **ONE 专属 3 项**（X 系表里没有）：

| 功能 | 官方依据 | 说明 |
|---|---|---|
| **充电阈值** | M 系表 `SetChargeLimit` | 复用 `charge_limit`（充电上限 number）|
| **充电保温** | M 系表 `SetChargeInsulation` | 新增 switch + 专用端点 |
| **预约充电** | M 系表 `SetChargeAppointment` | 开关 + 起止时间 |

**同时新增「开始充电 / 停止充电」按钮** —— 依据官方
`assets/2025/LXMVehicleConfig2025.json`：`remote_charging_start` / `remote_charging_stop`。

### ✨ Added — 本车功能支持表（`versionSupport`）

`real-time-state` 里带 App 自己上报的**本车功能支持表** ✓（1=支持 / 0=不支持）✓，
已映射为 `support_*` 信号。实测 ONE 15 项：

```
支持(1): acAppointment · energyCostV2 · familyKey · independentTemperatureCtrl
        rapidTemCtrl · taskMaster · autoParking · bluetoothCtrlTailGate
不支持(0): chargingRecord · energyCost · wakeupHu · rapidVent · enableCalibrate
```

★ 价值：这是**这台车实际上报**的能力 ✓，比「App 静态能力表有没有这条标签」更准 ✓。
由此判定**唤醒车辆 / 充电记录**这台车不支持 ✓ → 按项目既有原则不做「盲开关」✓。

### 🐛 Fixed — 三个此前**必然不可用**的车控（M 系走错通道）

官方 M 系配置表给出了这些功能的 `sendUrl`，而我们此前对**所有车型**都用
`remote_charge_control`（走 JOB 长连接 → **HTTP 必返 2009** ✓ 已实测 ✓）：

| 功能 | 之前 | 现在（M 系）| 官方端点 |
|---|---|---|---|
| 充电启停 | ❌ 2009 | ✅ `send-command` | `remote_charging_start/stop` |
| 电池保温 | ❌ 2009 | ✅ 同步端点 | `POST /vehicles/battery-warm-switch` |
| 预约充电 | ❌ 2009 | ✅ 同步端点 | `POST /vehicles/charge-appointment-update` |

**X 系（L6）行为不变** ✓（仍走原路径 ✓ —— 那个端点它们本来就没有 ✓）。

★ **顺带纠正一处过时注释**：`button.py` 里「充电类走 LiNdn 长连接、HTTP 不支持」
  只对 **X 系**成立 ✓，不能套到 M 系 ✓。

### 🐛 Fixed — 理想 ONE 车锁状态

此前只映射门开合（`isOpen`），漏了门锁（`isLock`）→ `lock.车锁` 永远 unknown。
实测：`unknown → locked` ✓（语义依据写在代码注释里 ✓）。

### 🐛 Fixed — 家人/授权账号车控报错不再误导

家人账号（`vehicleType=authorized` / `vehicleRoleId=15`）发车控时，
`cmd/send` 返回 **HTTP 503「服务暂时不可用」** —— 但真实原因是**服务端按角色拒绝**
（同一辆车走 `send-command` 会明确报 `241000 用户没有权限`）。

原样透传会让用户干等 ✓。现在改为：

> 「当前是【家人/授权账号】，服务端按角色限制不允许远程车控
> （用车主账号即可；App 对家人账号同样不开放车控）。
> 注：cmd/send 对此返回 HTTP 503，并非服务端故障。」

### 🐛 Fixed — 首次 setup 时 M 系开关被永久跳过

首次 setup 时 coordinator 还没跑完第一轮轮询 → `data["vss"]` 为空 →
状态门控误判「这台车不上报」而**永久跳过**预约充电 / 电池保温。
这两个键只有 M 系会有 → 首次 setup 放行 ✓（取不到值时显示 unknown ✓ 不谎报 off ✓）。

### 🔧 工具

- **信息安全加固**（2026-10-26）。
- `scripts/li-release.sh` 支持 `--prerelease`。

### ⚠️ 已知限制（不是 bug）

- **家人/授权账号不能远程车控**：服务端按角色限制（见上）。数据读取不受影响 ✓。
- 理想 ONE 的 **WLTC 续航 / 本月油耗 / 陪伴里程 / 冰箱模式 / 预约空调**
  该车型不上报 → 保持 unknown ✓（冰箱/预约空调状态不可读，不做「盲开关」✓）。
- 长连接（LiMesh/NDN）**尚未接入** ✓ —— NDN 握手格式未解出 ✓。

### ✅ Tests

- 全量 **2619 passed, 9 skipped**（信息安全加固后）
- 变异测试多处验证断言真能失败
- 测试机双车并存（L6 208 实体 + ONE 167 实体）· 0 ERROR
- 理想 ONE 实测：映射 47 → **65** 个有真实值

## [1.6.0-beta.1] — 2026-10-17

> **预发布（Beta）**：新增 **理想 ONE（M01 / 老平台）实时数据支持**。
> 请 ONE 车主先试用反馈，稳定后再发正式版。
> HACS 里需要打开「显示 Beta 版」才能看到本版本。

### ✨ Added — 理想 ONE（M01）实时数据通道

理想 ONE / M01 平台车型**没有 VSS 信号服务**（`vss:get-batch` 恒返 HTTP 503），
其数据走**另一条通道**：

```
GET /ssp-as-mobile-api/v3-0/vehicles/{vin}/real-time-state
```

现在会自动识别（`platform == '1'`，与 App 的 `isM()` 判定一致）并改用该通道，
把 23 个顶层字段（`chargeSetting` / `doorSwitchStatus` / `windowSwitchStatus` /
`seatStatus` / `airConditioningStatus` / `locationStatus` …）映射进**同一套
signal-key 空间** —— 实体、卡片、自动化用法与 L 系列**完全一致**，无需改动。

**首次实测（2026-10-17，理想 ONE 家人账号）**：
```
电量 79%   纯电续航(CLTC) 123km   燃油续航(CLTC) 202km   油量 28%
车内温度 22℃   档位 P   在线状态 离线   车窗 closed   位置 not_home
车门×5 / 座椅加热通风×4 / 空调 / 四窗+天窗 / 环灯 / OTA版本
→ 163 个实体里 51 个有真实值（其余是该车型本来没有的 VSS 专有信号）
```

### 🐛 Fixed — 三个叠加 bug（这才是 ONE 之前"全 unknown"的真因）

1. **`X-CHJ-Token` 请求头用了配置条目里上次保存的旧 token**
   登录成功后只更新了 `main_bearer`（`Authorization` 头），从不同步 `app_token`
   → 会话一过期重登，`X-CHJ-Token` 就永远是旧的。实测（同账号、同一份会话）：
   ```
   X-CHJ-Token = 旧值     → 240225 账号登录已过期，请重新登录
   X-CHJ-Token = 登录返回 → code=0 SUCCESS（23 字段真实车况）
   ```
   ★ 这个 bug **不只影响 ONE** —— 任何「会话过期后自动重登」场景都会踩到，
   多车 / 多账号用户可能表现为「数据突然不动了」。

2. **M 系「补拉 real-time-state」写在 VSS 的 try 块内部 → 永不执行**
   M 系的 VSS 是 503（不是 `access_denied`），异常一抛就跳 except，
   补拉代码根本执行不到。现改为在异常分支里直接走 real-time-state。

3. **503 被当成普通失败** → 每分钟刷一条 WARNING。现对 M 系抑制并只提示一次。

### 🐛 Fixed — 其它

- **「在线状态」取错层**：`rendering.py` 读的是顶层 `data["vehicle_status"]`，
  而 M01 映射只写了 `data["vss"]["online_status"]` → 永远 unknown。现两者都写。

### 🔧 工具

- `scripts/li-release.sh` 新增 `--prerelease`：把草稿 Release 以**预发布**形式发布
  （HACS 需勾选「显示 Beta 版」才可见）。

### ⚠️ 已知限制（不是 bug）

- **家人 / 授权账号（`vehicleType=authorized`）无法远程车控**：服务端返回
  `241000 用户没有权限`。数据读取不受影响。需要车控请用**车主账号**再添加一个条目
  （本集成支持多账号多条目并存）。
- 理想 ONE 的 **WLTC 续航**、**本月油耗**、**陪伴里程** 等字段该车型不上报 → 保持 unknown。

### ✅ Tests

- 新增 `tests/test_m01_channel.py`（7 条）：token 同步 / 回写 / M 系分支 /
  告警抑制 / `is_m_series` 三态 / 映射真值 / `online_status` 键
- **变异测试**：删掉 M 系补拉 → 对应断言 FAILED
- 全量 **2370 passed, 9 skipped**
- 测试机（HA 2026.8.3）双车并存：L6 242 实体 + ONE 188 实体，重启 **0 ERROR**

## [1.5.15] — 2026-10-17

> 本版 10 个提交全部来自车主实机反馈，核心是**修「官方 App 有、我们显示不对」**。

### ✨ Added

- **总览卡新增车辆位置地图**：复用 **HA 官方 `ha-map`**（2026.8.3 实测属性
  `entities / paths / layers / auto-fit / zoom / theme-mode / cluster-markers`，底层 leaflet），
  不自接瓦片、主题与缩放跟随 HA。
  · 照顾其它车主：卡片配置 `show_map: false` 可关闭；**拿不到经纬度就不渲染**
    （不留空框、不破图）；位置实体走既有自动发现，零配置。
- **`tools/probe_auth_state.py`**：VSS 路径探测器（只读、凭据运行时读取）。
  服务端对**任一无效 path 返回 400**（整批失败），故必须逐条试。

### ♻️ Changed

- **车控首页小三角改为「快捷键展开/收起」**（对齐官方）：默认只显示第一行 4 个，
  按下展开更多；快捷项 ≤4 时自动隐藏箭头。
  **车模不再由小三角控制**，改为**滚动驱动**（上滑收起 / 下拉展开，与官方一致）；
  右上角小车图是车模自己的开关。
- **授权驾驶按钮不再永远显示「已授权」**，恒显官方动作名「授权驾驶」。
- **总览「更多车辆数据」默认展开**（用户手动开合后沿用其状态）。

### 🐛 Fixed

- **车模收起后留 188px 空白**：手机断点里裸 `.big3d` 覆盖了收起态的 `height:0`。
- **总览车模「一会儿有一会儿没」**：`_render()` 用 `innerHTML` 整块重画，
  而车图 src 只在初始化赋过一次 → 每次重画后丢失。现在每次渲染后重新贴上。
- **本月充电次数一直显示「—」**：月度统计到位后只刷了记录区、没刷顶部统计。
- **剩余充电时间显示错**：车给 0（刚插枪的校准阶段）时不再显示「剩余0分钟」，
  改为官方文案**「充电校准中，预计5-10分钟」**；实测校准期过后该字段恢复
  （163 分钟），与官方 App 的 157 分钟吻合。
- **充电页未充电时自动收起空指标**（4 项全是 `—`，既占版面又像坏了）。
- **卡片语法兜底**（`tests/test_cards_syntax.py`）：曾因 CSS 注释里一个反引号
  提前终结模板字符串、导致整卡白屏；现在每个卡片源文件都做语法检查。

### ✅ Tests

- **2363 passed, 9 skipped**（新增/改写 20 余条断言）
- **变异测试** 6 处：删掉保护逻辑后对应断言分别 FAILED（确认测试真能失败）
- 无头浏览器逐项量测：指标行 4 列、总览统计区 `[4,4]`、充电页三态、快捷 7→4→7、
  滚动收车模 188→0→188、车模连续重画 ×3 仍在、地图三种情形
- **实车探测 15 条 VSS 路径**确认：车端只有 `Provision.*` 三条一次性开通记录
  （`FinishSuccess.huTime = 2024-07-25`、连续 10 次采样恒定），
  **无实时授权会话态** → 官方那个会变回「授权驾驶」的状态在服务端/手机侧，HA 拿不到。

### ⚠️ 升级注意（行为变化，无 entity_id 变更）

| 位置 | 之前 | 现在 |
|---|---|---|
| 车控首页小三角 | 收起/展开车模 | **展开/收起快捷键** |
| 车模显隐 | 小三角控制 | **滚动驱动**（上滑收起/下拉展开）|
| 授权驾驶标签 | 会一直显示「已授权」 | 恒显「授权驾驶」|

`entity_id` 全部未变，自动化不受影响。

## [1.5.14] — 2026-10-16

### ✨ Added

- **新增「充电功率」实体**（kW）= **输入电压 × 输入电流**
  · 依据：官方充电页 4 项指标（充电效率 / 充电功率 / 输入电流 / 输入电压），
    其 i18n 键名 `av` 即 **A×V** —— App 自己就是乘出来的；车辆侧没有独立信号
  · 交流慢充取 AC 一对，直流/桩侧回退 OGC 一对；停车未充电显示 0，无数据 unknown
- **充电页对齐官方「充电管理」页**：环形电量表（SOC + 绿弧 + 闪电）· 充电上限
  **可拖滑杆**（读实体 min/max，实测 80–100%）· **预约充电开关** · **按时结束**
  （time 选择器）· 标题「充电管理」+ 右上「充电记录」入口 · 官方提示与页脚原文
- **车控首页补齐**：远程拍照按钮（接 `button.远程拍照`）· 空调卡座椅插图 ·
  顶部徽标（**胎压告警 / 哨兵**，用官方 header 图标）· 空调风扇**开启 = 蓝底 + 白图标 + 转动**

### ♻️ Changed

- **充电指标语义修正**：`充电功率(CLTC/WLTC) · kW` → **`充电效率(CLTC/WLTC) · km/hr`**
  （官方把该项显示为「充电效率」，单位是速率 —— 每小时充入续航）
  ⚠️ **仅显示名/单位变化，`entity_id` 未变**，自动化不受影响（README 已登记）
- **`车机版本` → `整车软件版本`**（官方 OTA 措辞，`Vehicle.Version.OTA.Baseline`；ID 未变）
- **文案 9 处按官方校准**（自建官方词库 diff 得出）：除霜→**除雪除霜** · 座椅→**座椅加热** ·
  吹风→**极速制冷** · 交流枪/直流枪→**交流慢充/直流快充** · 预约时段→**预约时间段** ·
  定时出发→**按时出发** · 空气→**空气质量** · 已插枪→**充电枪已插入** ·
  未充电/已充满→**等待充电/充电完成**
- **手机宽度版式对齐官方**：下方两卡**两列** · 入口瓦片**一行两个** ·
  快捷按钮**四列** · 充电页 4 项指标**一行四列** · 总览卡统计区**一行四个**（原来被逐级压成 3/2/1 列）
- **安静修掉一个跨 13 个卡片的 bug**：主题变量写在 `:host`，但卡片是 light DOM，
  `:host` 永不匹配 → 强调色变量 `--lx-green/orange/red` **一直是空的**
  （状态点不变绿、告警不变琥珀）。13 卡改为各自标签名，`BASE_CSS` 改 `:where(.root)`
- **车图稳定性**：静态路径**无条件注册**（原来 `if is_dir()` → 首次 404 到下次重启）+
  `cache_headers=True`（实测 `max-age=2678400`）；前端改为**缓存优先**（上次成功的 URL 存
  localStorage）+ JSON 失败重试 + `<img>` 带 `?v=` 重试

### 🐛 Fixed

- **「充电功率」派生恒为 unknown**：键名误用 VSS 路径（应为信号 key）+ 未拆 `{"value":…}`。
  实车验证：`219.2 V × 30 A = 6.58 kW` 逐位吻合
- **车图时有时无**（见上「Changed」的技术细节）
- **授权驾驶常亮**：改为官方两态（授权驾驶 ↔ **已授权/已启动**）+ 二次确认弹框（含「不再提醒」）
- **空调风扇不转**：`ac` 绑的是 climate 实体，用 `_on()` 判开关永远为假（状态是 `cool/heat/auto`）
- **快捷按钮激活态**：改为官方同款**实心深色圆 + 白色图标**（原来只换图标，白色图标在浅底上看不见）

### ✅ Tests

- 新增 `tests/test_charge_power.py`（派生公式 + 实车数据 + 「用 VSS 路径当键必须取不到值」回归）
- `test_overview_card.py` +566：快捷按钮/授权流程/风扇/座椅插图/徽标/一行四列/车图加固/
  官方文案与页脚/`:host` **跨卡片回归**（13 卡统一钉住）
- 变异测试确认新断言**能失败**：把 4 列改回 2 列、把 `:where(.root)` 改回 `:host`、
  删掉车图缓存键 → 三个测试分别 FAILED ✅
- **2333 passed, 9 skipped**

## [1.5.13] — 2026-10-14

### ✨ Added

- **车控首页显示四轮胎压**（叠在车图的四个轮子旁）
  · 取值走实体自动发现，kPa → bar 自动换算（与「车辆健康」页同一规则）
  · 位置按**车图实际渲染区域**计算 —— 车图是 `object-fit:contain`，
    不铺满容器，所以不能用容器百分比硬套（实测轮心 x≈28%/71%、y≈29%/71%）
  · 方位按旋转后的俯视图（车头朝左）：车头在左端、车左侧在下方
  · **带单位**显示（"2.5 bar"），低压/高压标黄（<2.0 / >2.9 bar），
    悬停显示"左前 2.5 bar"
  · 窗口尺寸变化自动重排

### ♻️ Changed

- **卡片选择器只列两张卡**：`理想汽车 · 全部页面` 与 `理想汽车 · 车辆总览`。
  13 张单页卡仍是有效自定义元素（YAML 里直接写 `type: custom:xxx-page` 可用），
  只是不再占满卡片列表；需要列出时置 `window.__LX_PICKER_ALL = true`。
- **发布包只含单文件** `lixiang-all.js`：`draft-release.yml` 排除 18 个源 JS，
  包体积约减半；单文件缺失时发布会直接失败（防止发布出没有卡片的包）。

### ✅ Tests

- 新增胎压贴轮定位断言；2290 passed, 9 skipped


## [1.5.12] — 2026-10-14

> 本轮修掉两个**致命交互 bug**（车控页点不动、点入口跳回首页），外加前备箱反向、
> 单位错误、桌面适配，以及"零配置 + 单文件"的发布形态改造。

### 🐛 Fixed

- **车控页"只能看不能点"** —— 入口卡片的点击处理器写在 `_build()` 中，且位于快捷键
  网格的早退 `return` 之后：首帧实体未就绪（HA 刚启动）时 8 个入口全部没挂上监听，
  而 `_build()` 只执行一次 → 整页点不动。同时 `_applyQuick()` 只更新已有按钮、
  从不重建网格 → "该车型暂无可用快捷功能"永久停留。
  现网格渲染与入口接线抽成可重复调用且**无条件执行**，实体到位后网格自动重建。

- **"点击都回到首页"** —— 12 张页面卡点击只调 `history.pushState`，外壳只能靠猴补丁
  拦截；一旦被 HA 路由抢先就会真的切换 HA 视图。现统一改用 `lxNavigate()`：
  先派发可取消的 `lx-navigate` 事件问外壳，被接管则不改 URL，否则回退 HA 路由。

- **前备箱状态与命令方向双反**（车主实车实测）：打开 `lockSw:"0"`、关闭 `lockSw:"1"`；
  状态 1=关、0=开。命令表记为 `lockSw:"1"` 为开，与实车相反 —— 以实车为准，
  差异已登记在 `_ACCEPTED_DIFFERENCES`。实体属性新增原始值/命令方向诊断。

- **胎压单位**：实体是 kPa（250.25），总览卡曾直接当 bar 显示（"250.3 bar"）。
  现按实体 `unit_of_measurement` 换算（kPa/psi/bar），阈值与健康页一致。

- **油量单位**：`residueFuel` 实为百分比却标成 `L`（78 L 对 65 L 油箱不可能；
  同源 `residueBattery=98` 亦是百分比；满油续航反推 893/0.78≈1145km≈官方 1183km）。

### ✨ Added

- **总览卡桌面适配**：≥1250px 内容限宽 1440 居中 + 车图/字号放大；
  ≤750px 身份区与能量区并排 + 车况整行。

- **前端资源自动注入**：由集成调用 `frontend.add_extra_js_url` 完成，用户**零配置**
  （HACS 不会替集成注册 Lovelace 资源，漏加就会"只有第一页能用"）。

- **单文件卡片包**：`scripts/build-cards.mjs` 把全部卡片合并为 `lixiang-all.js`
  —— **1 个资源 = 全部 15 个卡片**，无相对路径依赖；外壳跳过已定义元素，
  单文件版下省掉 13 个 import 请求。

### ✅ Tests

- 新增 `test_frunk_polarity.py`（9 条，含"旧写法 `v != 1` 不得残留"）
- 新增 `test_shell_navigation.py`（11 条，钉住入口接线不被早退跳过、子卡片必须通知外壳）
- 新增 `test_card_bundle.py`（10 条，含单文件新鲜度校验 —— 生成物过期必须失败）


## [1.5.11] — 2026-10-14

> 修复：**没有自建图标目录的用户，快捷按钮等图标永久破图**。

### 🐛 Fixed

- **JS 赋值的图标没有回退机制**（车主实测：别人的理想 L8 八个快捷按钮全是破图）
  v1.5.6 的图标回退是用正则往 HTML 模板注入 `onerror`，只能覆盖
  `src="${__iconBase}/x"` 这种**模板内联**写法；而快捷按钮的图标是
  **JS 赋值**的（`img.src = this._img(...)`、`d.innerHTML` 模板插值）→
  挂不上 `onerror`。用户机器上没有 `/config/www/lixiang-icons/` 时，
  `/local/lixiang-icons/...` 全部 404 → **永久破图**。

- **回退被一次性保护卡死**
  `__lxIconFallback` 用 `dataset.lxFb` 防重复；而 `_applyQuick` 每次刷新都
  重新赋 `/local` 值，回退救回来的内置图标又被写坏且不再回退。

### ✨ Added

- **图标基址自动降级**：页面加载时用 `Image` 探测一次 `/local/lixiang-icons`，
  不存在就把 13 张卡片的图标基址整体切到集成内置路径（343 个图标随集成发布）。
  · 用 `Image` 探测而非 DOM 查询 —— HA 卡片在 Shadow DOM 内，
    document 级选择器查不到（仓库既有约定也禁止）。
  · 探测块放在 `__iconBase` 声明之后：插在前面会因 TDZ 抛错而静默失效。
  · `/local` 存在时**仍优先使用**（自定义图标不受影响），
    仅逐个回退 `/local` 中缺失的图标。

### ✅ Tests

- 新增 `tests/test_icon_fallback.py`（58 条）：含 TDZ 位置断言、
  Shadow DOM 合规断言、以及 node 真跑探测两条分支。


## [1.5.10] — 2026-10-14

> 修复：卡片的容器查询断点**从未生效过**。

### 🐛 Fixed

- **容器查询断点全部失效**（v1.5.7 起的遗留缺陷）
  v1.5.7 的写法是 `:host { container-type: inline-size; }`，但集成卡片用的是
  **light DOM**（`this.appendChild(style)`）—— `:host` 只在 shadow DOM 里成立，
  因此 `container-type` 从未应用，**所有 `@container` 断点一次都没触发过**。
  现把 `container-type` 挂到真实根元素 `.root` 上。

  实测（400px 宽）：`app-home` 的 `.row2`/`.entries` 从 2 列→**1 列**、
  `.quick` 从 4 列→**2 列**；充电页三栏指标 3 列→**2 列**。
  桌面 1000px 布局**完全不变**；toast（`position:fixed`）位置不变 ——
  容器 containment 未引入回归。

- **app-home 补上从未有过的手机断点**
  v1.5.7 的提交说明曾声称「13 个页面卡 + app-home 全部加 container-type」，
  但实际 diff 只有 11 张页面卡，app-home 没有任何断点。本次补齐
  （快捷键 4→2 列、双卡区 2→1 列、3D 区与缩略图尺寸）。

- 断点内的网格统一为 `minmax(0,1fr)`，遵循仓库既有约定（避免长内容撑破容器）。

### ✅ Tests

- 新增 `tests/test_card_container_queries.py`（20 条）
  · 有 `@container` 规则的卡片，`container-type` 不得只挂在 `:host` 上
  · 容器必须挂在真实根元素 `.root`
  · `STYLE` 模板字符串内不得出现裸反引号（本次修复时踩过：
    注释里写反引号把模板提前闭合 → 运行期 SyntaxError，`node --check` 不报）
  · 已验证有效性：把任意一张卡退回旧写法，测试立即失败


## [1.5.9] — 2026-10-14

> 新增「车辆总览」卡 —— 深色玻璃风格、只读、**零配置**。

### ✨ Added

- **新增卡片 `custom:lixiang-overview-card`（车辆总览）**
  参考社区分享的「尊界 S800 车辆总览」卡设计（桌面三栏 / 窄屏两栏 / 手机单栏），
  但数据全部走本集成的**实体自动发现** —— 不需要手填任何实体 ID。

  | 区域 | 内容 |
  |---|---|
  | 身份 | 车型 · 在线状态 · 行驶状态 · 哨兵开关 · 官方车图（自动匹配车型与车漆色）|
  | 能量 | 总续航 · 电池电量 % + 进度条 + 纯电续航 · 油量 % + 进度条 + 燃油续航 · 充电状态 + 充电功率 |
  | 车况 | 四轮胎压（含俯视示意，低于 2.0 bar 标黄）· 车内温度 · 空调状态 |
  | 页脚 | 数据更新时间（超 5 分钟标「数据较旧」）· 总里程 |
  | 可展开 | WLTC 总续航 · 充电电压/电流 · 剩余充电时间 · 空调设定温度 · 电池包电压 · 本月里程 · 累计充电量 |

- 实体自动发现新增字段：`range_total` / `fuel` / `wltc_total` / `wltc_elec` /
  `wltc_fuel` / `charge_voltage` / `charge_current`。

### 🐛 Fixed

- 总览卡采用 **shadow DOM**：用 light DOM 时 `:host{container-type:inline-size}`
  不生效，容器查询不触发，窄屏下仍是三栏、数字被挤断（实测复现）。
  shadow DOM 下 `:host` 才成立，断点才真正生效。

### 📝 Docs

- `docs/CARDS.md`：卡片清单加「车辆总览」、资源注册表补该卡 URL、
  新增使用章节（含可选项 `image` / `vin` / `entities`）。


## [1.5.8] — 2026-10-13

> 首页车模与「抬头固定」三处实测修复，车图改为横版。

### ✨ Added

- **横版车模图**：官方只发竖版俯视图（420×846），塞进横容器后车仅占 12% 宽度。
  现由后端在竖图缓存后**逆时针旋转 90°**（车头朝左，车主确认方向）派生横版，
  像素原样旋转、零加工，颜色与官方素材完全一致。
  `car-image.json` 新增 `horizontal` 字段，卡片横图优先、竖图兜底。

### 🐛 Fixed

- **「抬头固定」失效**（车主：滚下去抬头消失）
  `overflow-x:hidden` 会让 `overflow-y` 计算成 `auto`，`:host`/`.root` 因此成为
  滚动容器，里面的 `.head{position:sticky}` 被困住。改用 `overflow-x:clip`
  （同样裁剪、不创建滚动容器）。测试断言同步改为强制 clip、禁止 hidden。

- **车图「被切 / 遮挡」**
  官方竖图车身紧贴透明边，按 alpha bbox 裁剪后横图同样齐边，放进容器即顶到
  四周边缘。生成横图时补留白（左右 8%、上下 9%）→ 886×416，车身占宽 86%；
  卡片容器高度 210→270px（手机断点 170→210）。

- **粘住态标题被压到小车图底边**
  `.root.stuck .head .hrow{align-items:baseline}` 与右侧 96px 小车图同排时，
  基线对齐把标题压到底部（左上留一大块空白）。改为 `center`。


## [1.5.7] — 2026-10-13

> 卡片 UI 补齐窄容器断点 —— 平板 / HA 仪表盘窄列 / 电脑窄窗口下布局不再拥挤。

### ♻️ Changed

- **全部 14 张卡片启用容器查询断点**（`container-type: inline-size` + `≤480px` 规则）
  - 首页：快捷键 4→2 列（对齐 App 原生大按钮布局）、双卡区 2→1 列
  - 充电页：三栏指标 3→2 列
  - 其余页面：窄容器统一单列降级

> 手机为卡片的原生设计目标（UI 逐页对齐 App），本次主要是让平板与
> 桌面窄列场景获得同等观感。


## [1.5.6] — 2026-10-13

> UI 资源随集成分发 —— 新用户装完即得完整图标观感，不再需要自备图标文件。

### ✨ Added

- **内置 342 个 App 界面图标**（约 1.9 MB）
  来源：瀚思彼岸论坛社区分享的图标整理包（图标源自理想 App，版权归理想汽车所有，
  仓库内附 NOTICE 及移除通道）。新用户装完即有完整图标，无需任何手动操作。

- **内置 Roboto 数字子集**（3 KB，Apache 2.0）
  续航 / 里程 / 电量等大数字跨设备渲染一致。

### ♻️ Changed

- **图标加载回退链**：`/local/lixiang-icons/`（用户自定义）优先，
  缺失时自动回退到集成内置路径 —— 18 个卡片全覆盖。

### 📝 Docs

- 字体说明：正文字体不随集成打包（走系统字体栈，零版权负担）；
  需完全还原 App 排版者，可将理想官方字体（Licium）放
  `/config/www/lixiang-fonts/licium_*.ttf` 自动启用。


## [1.5.5] — 2026-10-12

> 补齐**初代理想 ONE（M01A）** —— 该车型此前门控整体失效，且实时状态只取了个位数字段。
> 同时把车控命令的来源从「推断值」换成 **App 自带权威配置表**。

### ✨ Added

- **初代理想 ONE（M01A）完整支持**
  此前 `vehicle_configs/` 缺该车型配置，门控查不到车型就**整体不生效** ——
  理想 ONE 用户的功能开关形同虚设。补齐后门控恢复正常。

- **理想 ONE 实时状态补齐至 26 个字段**
  官方 `DynamicInfoRes` 返回 26 个字段，集成此前只用了个位数。
  现在逐个映射，仪表盘信息完整。

- **「未达充电上限继续充电」** —— 理想 ONE 专属能力。

### 🐛 Fixed

- **充电上限的平台归属错误**
  M 系（理想 ONE）与 X 系（L6/L7/L8/L9）的充电上限走**不同的 payload 结构**，
  此前未区分平台。现已按 `VehicleAbility.platform` 分流。

### ♻️ Changed

- **车控命令改用 App 权威配置表**
  此前 cmdKey 为推断值；现在直接采用 App 自带的权威配置
  `assets/2025/LXXVehicleConfig2025.json`（X 系）/ `LXMVehicleConfig2025.json`（M 系），
  并新增 `send-command` 与 3 个同步充电 API 的接入。

### 🧪 Tests

- 新增 `test_command_table_consistency.py`（248 行）—— **冻结**官方配置表快照，防止回归
- 新增 `test_m01_state_mapping.py`（329 行）—— 26 个字段逐个断言
- 新增 `test_vehicle_configs_integrity.py`（303 行）—— 车型配置完整性
- 已做**变异测试**：删掉 M01A 配置 → 测试确实失败，恢复后通过

### 📝 Docs

- 新增调研文档：车控通道完整地图（239 行）

> ⚠️ **诚实说明**：M 系新能力（26 字段 / 继续充电）**只做了单元测试，没有真机验证** ——
> 维护者手上只有 X 系车。如 M 系用户反馈异常请开 Issue。

---

## [1.5.4] — 2026-10-12

> 车模改用**官方静态图**（按车辆色码自动配色），车控失败告知**是哪个部件**。

### ✨ Added

- **车模改用官方静态图，颜色自动匹配**
  自建 3D 车模虽已修好，但落地时有三个集成侧无法解决的问题：
  官方素材缺车门外覆件、GLB 有 42 MB、车漆色不在模型里。
  改用官方静态图接口后，按 `modelId` + `colorCode` 取图，**无需人工确认颜色**，
  体积小、无需下载大文件。新增 `GET /lixiang_auto/car-image.json`。

- **车模尺寸自动适配**：静态图按车型配置加载对应大图/小图。

### 🐛 Fixed

- **车控失败告诉你「是哪个部件」**：此前只回裸错误码，无法判断哪里出问题。

### 🔒 Security

- 移除源码中的**真实 VIN 识别段**与本机绝对路径。
  复扫 VIN / 手机号 / 本机路径均为 0。

---

## [1.5.3] — 2026-10-11

> 本版把两天的积累一次发出：**4 个用户可感知的 bug 修复** + **5 个页面的车型适配**。
> 起因是车主发现后视镜「展开 / 收起」显示颠倒 —— 复盘发现那是**推断伪装成实证**的经典案例，
> 于是顺手把「每条映射必须说得出凭什么」的制度立了起来。

### 🐛 Fixed（用户可直接感知）

- **车控失败现在显示人话了**
  此前 `send_command()` 取的是 `resultMsg`，而服务端返回的是 `msg` → 恒为 `None`，
  中文原因被整段丢弃。现在显示的是服务端原话，例如：
  **「车辆已启动，不支持远程控制」**、**「闭锁失败，主驾有人，请稍后再试」**（与 App 一致）。

- **情景模式页不再有「假开关」**
  此前 4 个场景各有一个 `role="switch"` 的开关造型，但集成里**没有情景模式的控制实体**
  （控制走 LiNdn/JOB 未打通），且状态恒显「关」→ 看起来能点、点下去只弹一句提示。
  现改为只读徽标 + 顶部说明（不再用状态冒充开关）。

- **任务触发条件不再给「必失败」的选项**
  动作列表本来就过滤了实体缺失的项，触发条件却没有 →
  没有 `lock` 实体的车也能选「车辆上锁」，提交后必然创建失败。

- **后视镜折叠开关：on = 展开**
  与其他开关「打开 = 功能开启」同向，不用再心里反转一次。

### ✨ UI 车型适配（5 个页面）

统一的判据是 **「实体是否存在」**（服务端已按车型能力门控）——
前端**不猜车型**、不维护「车型 → 功能」映射表：

| 页面 | 改进 |
|---|---|
| 首页 | 快捷功能按能力过滤；直线召唤标注 `unsupported`（不给必然失败的入口）|
| 设置页 | 数据驱动（`SECTIONS` 表）；**空区块整块消失** |
| 空调页 | 模式按能力过滤；回读 `MAP` 由模式表派生（消除第二份硬编码）|
| 座椅页 | 模式按能力过滤；★ **空座椅排整排隐藏**（5 座车的二排中不再画空座椅）|
| 能量页 | 每日数据加**迷你条形图**（以当月最大值为基准）+ **按数值排序** |

### 🔬 质量制度（本次事故的复盘产物）

- **信号映射证据等级**：`[实测]` / `[实证]` / `[推断]`，**未标注一律按推断处理**
  —— 事故根因是把「推断」写成了带行号的出处，让未验证的映射看起来已验证
- **车控 cmdKey 全集 + 防漏守卫**：App 有 31 条 `remoteVeh*`，此前只实现了少数几条
  （含后视镜展开/收起）；并明确「字符串不同 ≠ 能力缺失」（车窗/风扇的 Open/Close/Vent 只是同一 cmdKey 的不同入口）
- **翻译表重复键守卫**：三个键曾被定义两次且文案冲突，后者静默覆盖前者

### 🧪 Tests

- 单元测试 **1600 个通过**
- 每处新逻辑都做了变异验证；多次发现「我的测试能失败吗」的答案是否
  （包括：测试用了副本而非真实现、断言落在注释上、只检查了一侧分支）

### ⚠️ 已知限制（诚实标注）

- **车辆未熄火时（含 READY 待启动）无法远程车控** —— 服务端返回
  `resultCode=-4 车辆已启动，不支持远程控制`；App 同样如此。通电状态下仅**前风挡除霜**可控。
- 后视镜折叠 / 前排通风已在真车验证「熄火状态下开/关均成功」；
  失败时若提示上述中文，请先熄火重试。
- 情景模式、充电控制、按时出发走 LiNdn（JOB）通道，HTTP 不可达（App 侧亦受限）。

**Full Changelog**: https://github.com/C3H3-AI/ha-lixiang/compare/v1.5.2...v1.5.3
---

## [1.5.2] — 2026-10-11

> 本版聚焦两件事：**修掉两个"看起来对其实错"的显示/判定**，以及**给信号映射立证据制度**。
> 起因是车主发现后视镜「展开/收起」显示颠倒，复盘发现这是**推断伪装成实证**的经典案例。

### 🐛 Fixed

- **左右后视镜「展开 / 收起」显示颠倒**（车主反馈后核实确认）
  实车对照：锁车且后视镜物理**收起**时服务端裸值为 **1**，而此前映射写的是
  `{0:"收起", 1:"展开"}` → 已改为 **0 = 展开 / 1 = 收起**。
  （旧值来自 2026-09 的**推断**，且当时依据的"实测值"取自模拟器 VIN `TESTVIN0000000001`。）

- **充电枪「未插枪却显示已插」**（shinnaluo 贡献，实测确认）
  改用精确判定 **AC == 2 / DC == 1**（`LXLiMeshStateDelegate` 四处一致），替代旧的宽松规则 `n != 0`。

- **理想ONE 在线状态永远 unknown**
  `vehOnlineStatus.status` 是**字符串枚举**（实测休眠时 `"Sleeping"`），
  而代码按 0/1 解析必然失败 → 现按休眠态集合正确识别。

- **顺带**：3 个翻译键被**静默覆盖**（同一键定义两次，Python 字典后者覆盖前者）
  → 清理死定义 + 新增守卫禁止重复键。

### ✨ Added

- **后视镜折叠 / 展开**（开关，on = 展开）
  `rmCtrl` + `{"ctrlType":"FOLD","ctrlValue":"ON"/"OFF"}`（实车验证）
- **前排通风**（开关）
  `ssCtrl` + `{"ctrlType":"ABS","fPos":2,"rPos":1}`（实车验证）
- **UI 车型资源层**：`lixiang-assets.js` 三级回退（用户图 → 车系剪影 → 占位）+ 资源版本化
- **UI 共享基座**：`lixiang-base.js` + 通用信息页 `lixiang-info-page.js`
  （消除 13 处重复，页面改数据驱动，支持按能力显隐）
- **理想ONE 实测校准**：补 14 个信号（座椅加热/通风 ×4、油量、挡位、环形灯、
  车内钥匙提醒、空调细分），并**复用 L 系已有实体**，UI/自动化不必按车型写两套

### 🔬 Internal（质量制度，本次事故的复盘产物）

- **信号映射证据等级制度**：`[实测]` / `[实证]` / `[推断]`，未标注一律按推断处理
  —— 事故根因是「推断被写成了带行号的出处」，让未验证的映射看起来已验证
- **车控 cmdKey 全集 + 防漏守卫**：App 31 条 `remoteVeh*`，此前只实现了少数几条
- **别名机制**：`字符串不同 ≠ 能力缺失`（车窗/风扇的 Open/Close/Vent 只是同一 cmdKey 的不同入口）

### 🧪 Tests

- 单元测试 **1500 个通过**（新增映射证据守卫、cmdKey 清单守卫、真实响应回归等）
- 变异测试：每处新逻辑均验证「我的测试能失败吗」

### ⚠️ 仍待确认

- **后视镜折叠 / 前排通风**是否在 HTTP 白名单：需真车点一次（无法由自动化代劳）
- **充电枪插枪态**：已确认「未插枪不再误报」；插枪时的真实裸值待回传
- 空调 / 温控类 8 条 `[推断]` 映射待实测（App 静态查不到对照，只能实测）

**Full Changelog**: https://github.com/C3H3-AI/ha-lixiang/compare/v1.5.1...v1.5.2
---

## [1.5.1] — 2026-10-11

### Fixed

- **左右后视镜「展开 / 收起」显示颠倒**（用户反馈后核实确认）。
  实车对照：锁车且后视镜物理**收起**时，服务端裸值为 **1** —— 而此前映射写的是
  `{0:"收起", 1:"展开"}`，导致收起状态显示成"展开"。已改为 **0 = 展开 / 1 = 收起**。

  （旧映射来自 2026-09 的**推断**，且当时依据的"实测值"取自模拟器 VIN
  `TESTVIN0000000001`，不能作为语义依据；App 侧符号名
  `Left/RightRearviewMirrorFolded`（Folded = 折叠）同样指向 1 = 折叠。）

- 顺带修：后视镜字段在 App 侧类型是 **String**，服务端可能返回 `"0"/"1"`；
  此前数字字符串查不到翻译会显示裸数字，现在按数字查表。

### Verified

- 真机：裸值 **1** + 车门锁 locked → HA 显示 **收起** ✅（修复前显示"展开"）
- 单元测试 **1440 个通过**（新增后视镜映射回归 6 项，含变异验证）

---

## [1.5.0] — 2026-10-11

> **新增：理想ONE（老平台 / M 系）实时状态支持** —— 此前这类车型的实时信号恒为 0
> （VSS 服务对它们不开放），现在改走与官方 App 相同的 `real-time-state` 通道。

### Added

- **理想ONE / M 系（M01A、M01B）实时状态通道**。此前集成只有 VSS 一路数据源，
  而理想ONE 上 `vss:get-batch` 恒返 `access_denied` → 实时信号全空（车主日志实证：49 分钟内 `实时信号=0 条`）。
  现在按 App 的同一条链路取数：
  `GET /ssp-as-mobile-api/v3-0/vehicles/{vin}/real-time-state` → `DynamicInfoRes`，
  映射进集成现有的 signal-key 空间（实体 / 渲染 / 卡片无需改动）。

  已覆盖：电量、纯电续航、燃油续航、充电状态、五门、四窗 + 天窗、车内温度、
  车外空气质量、车辆定位、在线状态。
  （对应 App `LXM01StateDelegate` 的 14 项状态面里的 12 项；余下 2 项是我们没有对应实体概念的聚合项。）

### Changed

- **仅对 M 系生效**（判定与 App 一致：`platform == '1'`），X 系（L6/L7/L8/L9）与 W 系仍走 VSS，行为不变。
- 老平台数据只**补 VSS 拿不到的键**，不会覆盖 VSS 已给出的真实值。

### 依据（实测数据）

- 端点来自 `NetApiConst.GET_VEHICLE_STATE(vin)`；响应模型 `DynamicInfoRes`；M 系解析 `LXM01StateDelegate`
- 平台开关来自 `LXVehicleManagerFactory.delegateMap`（键 = 整数 1 → M 系代理）
- 与社区方案 hasscc 的 `update_status()` 互证（同一端点、同名字段）

### 验证

- 真机（L6，X 系）：实体 196 / 有值 189、总续航正常刷新，**未误启用**老平台通道 → 对现有车型零影响
- 单元测试 **1411 个通过**

⚠️ **理想ONE 车主请在更新后执行一次 `lixiang_auto.dump_realtime_state`** 并把导出的 JSON 反馈给我们 ——
用于校准量纲（电量是否 %、续航是否 km、车窗开度是否百分比等）；校准结果会在后续小版本落地。

---

## [1.4.10] — 2026-10-11

> 三件事：手机 App 不再被反复顶下线、总续航真正显示出来、以及为**理想ONE 等老平台
> 车型**准备好实时数据的诊断通道（VSS 对它们不开放）。

### Fixed

- **手机上的「理想汽车」App 被反复顶下线**。定位并修掉三个都会在启动时触发
  **密码登录**的缺陷 —— ①会话 cookie 从不落盘 → 每次启动都重新登录；
  ②`refresh_token` / `main_bearer` **只写不读** → 通行里程与充电统计首次调用必然重登，
  且「免密续期」在启动路径上永远不会生效；③把**任何**换取失败都当会话失效（5xx 也重登）。
  实测：连续 3 次重启 **0 次密码登录**（修复前每次重启必登一次）；主 Bearer 现在优先用
  `refresh_token` **免密续期**。
- **总续航（CLTC / WLTC）一直显示 unknown**。派生信号是本地算出来的、没有「上报时间」，
  被「从未上报」判定拦下 → 首轮返回空、历史值永远建立不起来。
  （此前 `available` 已豁免派生信号，`native_value` 漏了同一豁免。）

### Added

- **`lixiang_auto.dump_realtime_state` 诊断服务**：为**理想ONE 等老平台车型**探测
  `real-time-state` 通道（这些车型没有 VSS 服务），把原始响应导出为 JSON 以便补齐字段映射。
  内置**对照组**，可区分「端点不可用」与「会话 / 权限问题」；只读，不触发任何车控。

### Changed

- **VSS 被拒时不再每分钟刷 WARNING**：`access_denied` 属于「该车型未开通 VSS」
  （老平台车型走 real-time-state），现在首次给出可执行提示，之后降级为 debug。
- 文案更正：删除「理想同学不会踢出任何手机 App」的不实断言，改为事实说明，
  并新增「手机 App 被登出」的排错问答。

### Verified

- **真机**：连续 3 次重启 **0 次密码登录**；总续航 978 → 1065 正常刷新；
  未就绪实体 9 → 7。
- **真机（L6）**：探针对照组 `ok`；`real-time-state v3 → 100035`、`v1 → 100012`
  —— 与既有分析结论一致。
- 单元测试 **1381 个通过**。

---

## [1.4.9] — 2026-10-10

> 修掉理想同学登录位下两个「看着能跑、其实缺东西」的问题：车型识别与账号角色
> 探测拿不到（能力门控退化成「保守全建」，还多建了这辆车根本不存在的实体），
> 以及首次信任链接会跳到理想同学的「绑定特斯拉」页、导致无法完成设备验证。

### Fixed

- **理想同学登录位：车型识别与账号角色恢复正常**。换 `saos_vehicle`（车辆列表）
  scope 时，理想同学的身份凭据被服务端拒绝（该 audience 的白名单只认主 App
  client）→ 拿不到 `modelId` / 车辆显示名 → 车型能力表不可用 → 能力门控退化为
  「保守全建」。现在被拒时**自动回退主 App client 重试一次**，并记住胜出的
  client；其余接口仍用登录身份自己的 client，不会被一刀切。
  实测：车型能力表恢复为 `L6Pro (modelId=…)`、账号角色识别出「车主」、
  不再出现这辆车没有的滑门 / 三排实体。
- **换 token 不再申请 `offline_access`**：该字段会让服务端签发一份无人使用的
  refresh token；去掉后照样换到 token，对账号凭据零额外接触。
- **首次信任链接固定用主 App 参数**：设备信任按 `device_id` **全局**生效、
  与 client 无关；而按登录身份切到理想同学参数会跳到「绑定特斯拉」页，无法完成
  信任建立。真正登录（PAKE）仍按所选身份走各自 client。
- **信任检测改为前密后疏探测**：固定 5 秒盲等（8 次 ≈ 40 秒）改为
  `[1, 2, 3, 5, 5, 8, 10]`（总 ≈ 34 秒）—— 信任同步实测 1~3 秒即生效。

### Docs

- 「理想同学」登录身份的描述更正：实测为独立登录会话，**不会踢出任何手机 App**。

### Verified

- **真机**（理想同学登录位）：回退日志实测触发；`车型能力表: L6Pro (modelId=…)`；
  `账号角色: 车主 (owner)`；`dump_ability` 导出真实 modelId 文件（不再是
  `lixiang_ability_unknown.json`）。
- 单元测试 **1305 个通过**。

---

## [1.4.8] — 2026-10-10

> 一批「用户看得见但修不好」的问题：老条目的签名身份会自动迁移成自己的、
> 密码改了 HA 会主动提醒重新认证、改登录身份/VIN 不必再删条目重加；
> 顺带修掉运维脚本的假告警与日志看不见的问题。

### Added

- **「重配置」流程**：集成页菜单里可以直接改**登录身份**（理想汽车 ↔ 理想同学）
  与 **VIN**，不必再删除条目重新添加。切换登录身份会用新身份重新登录并
  **重新派生签名身份**（两个 App 的签名凭据不同）；只改 VIN 则不触发登录。
- **集成日志走标准命名空间**：HA 的「启用调试日志」一键入口（以及
  `logger.logs.custom_components.lixiang_auto`）现在对**全部模块**生效 ——
  此前只覆盖 4 个模块，用户按标准做法开了日志也看不到 coordinator 的关键信息。

### Changed

- **老条目的签名身份自动迁移**：v1.4.7 之前创建的条目内置的是**抓包抄来的
  单台 iPad 身份（所有用户共用）**；现在会在下次登录后自动迁移成该设备
  **自己**的派生身份，并把设备号对齐（PAKE / 签名 / 换 token 三者一致）。
  迁移失败会保留原身份并重试，不会把条目变砖。
- **凭据被拒时主动提示重新认证**：账号密码被修改后，HA 会直接弹出
  「需要重新认证」（而不是只给一条「网络中断/车辆离线/凭据失效」的含糊通知）。
  集成会区分「凭据问题」与「网络问题」，只有前者才弹这个提示。

### Fixed

- **「重新认证」看着成功却没修好**：此前它沿用旧的签名凭据，用户输入新密码后
  界面提示成功、功能却照旧全挂；现在会真正重新派生身份。
- **签名错误（`100005`）自愈**：同时识别 HTTP 非 2xx 与「200 + 业务码」
  两种形态（后者此前只表现为「没有数据」），带 10 分钟冷却避免重登风暴。
- **运维脚本的假告警**：脚本里仍是旧组织名 `c3h3-ci`（还有一处拼错成
  `c3h3-bi`）→ 会误报「main 分支保护未开启」；现已更正，且所有者从仓库名派生。
- **`gh-release-bind.sh` 在没装 `gh` CLI 的机器上误报**「找不到 Release」；
  现在自动改用 curl + token，缺凭据时明确报原因。

### Docs

- README：新增「登录身份」「查看集成日志」与「提示需要重新认证」三节；
  更正已过期的「集成已内置签名凭据」描述（v1.4.7 起改为现场派生）。

### Verified

- **真机**：注入伪造的老身份后重启 → `key_id` / `hac_key` 全部换成服务端按
  设备下发的派生值，`x_chj_deviceid` 与登录设备对齐，集成 210 实体正常。
- **真机**：重配置流程可被 HA 正确启动并渲染（`step_id=reconfigure`，
  字段 `app_type` / `vin` / `password`，当前身份占位正确）。
- 单元测试 **1292 个通过**。

---

## [1.4.7] — 2026-10-10

> 登录方式新增「理想同学」入口（与「理想汽车」并列；默认不变、老配置零迁移）。
> 顺带修好「总续航」恒为 unknown，以及「充电明细 / 陪伴里程 / 任务大师」服务
> 静默返回空结果这两个老问题。

### Added

- **登录方式二选一：理想汽车 / 理想同学**：配置流程新增登录方式下拉
  （默认「理想汽车」，行为与之前完全一致 → 老配置零迁移）。选「理想同学」时
  走其独立登录位（独立 client → 独立 `LISA-` 会话，有效期 90 天），
  与主 App 账号并存、互不影响 —— 两种登录位实测功能完全一致。
- **登录身份现场派生（去 iPad 化）**：签名身份（`hac` / `key_id` / `xdev`）
  改为登录时向服务端现场派生（新增 `key_suite.py`），不再内置此前抓包抄下来的
  某一台 iPad 的运行时值。新装用户拿到的都是自己的身份，也不再回退到他人设备号。

### Changed

- **账号角色探测不再阻塞事件循环**：角色判定改到执行线程并缓存 6 小时
  （此前在事件循环里同步发 HTTP，会触发 HA blocking-call 告警）。
- **排障可观测性**：派生信号成功时记录计算值与输入键；「总续航」取不到值时
  打印上下文（`debug` 级）。

### Fixed

- **「总续航」恒为 unknown**（纯电 / 燃油分项正常，两者相加才是总续航 —— 与 App 一致）：
  派生信号没有「上报时间」字段，被可用性判定当成「该车型从不上报」而永久置为
  不可用；不可用后框架不再取值 → 自锁。现派生信号跳过该判定。
- **「充电明细 / 陪伴里程 / 任务大师」服务静默返回空**：服务处理里同步发 HTTP
  被 HA 拦截抛错，异常被吞且配置项遍历中断 → 返回空结果。现改到执行线程并缓存。
- **派生信号计算报 `NameError`**：计算表达式求值时缺所属模块的命名空间
  （导致总续航这类派生值算不出来）。

### Verified

- **功能一致性（理想同学登录位，同一辆车实测）**：实时状态、车控、
  任务大师（42 条，车主权限服务端认可）、充电量统计、充电明细（多种充电类型聚合）、
  陪伴里程、通知 —— 全部与主 App 一致可用。
- **实机**：同一 `device_id` 复登 PAKE 直接成功，未再要求短信验证码。
- 单元测试 **1228 个通过**（新增登录身份派生 / 阻塞调用 / 派生信号等回归守卫）。

---

## [1.4.6] — 2026-10-09

> 实车确认「充电盖」「后视镜加热」两路车控可用并接进卡片；主界面抬头固定，
> 且不再被 HA 顶栏遮挡。同时修好一批点了没反应的按钮（服务名写错 / 绑到只读实体）。

### Added

- **充电口盖开关接入卡片**：充电页的「充电口盖」胶囊可点开合
  （`switch.<车名>_充电盖`，cmdKey=cpCtrl）；没有该实体时自动降级为仅显示状态，
  并明确说明原因，不静默失败。
- **后视镜加热接入空调页**：空调页新增第 5 个模式按钮（`switch.<车名>_后视镜加热`，
  rmCtrl，App 侧 660s 长命令），点开/点关均走 `switch.turn_on/turn_off`。
- **充电页补齐提示能力**：该卡片此前没有 toast（无 `.toast` 元素与方法），
  开合充电口盖所需的「已下发 / 失败原因」反馈现可正常显示。

### Changed

- **主界面抬头固定**：滚动时头部（车型 / 续航 / 状态）粘顶常驻；粘顶后自动收紧为单行
  （标题 + 续航 + 状态），缩略 3D 让位给内容，回顶自动复原。
- **抬头避让 HA 顶栏**：HA 顶栏是 `position:fixed` 覆盖层（高度 = `--header-height`，
  实测 56px）。粘顶位置现按实测布局计算并写入 `--lx-head-top`：覆盖式布局
  （窄屏 / 移动端）下移一个顶栏高度；预留式布局（宽屏桌面）不下移，否则会露空白。
  切换带 0.18s 过渡。卡片 `.root` 暴露 `data-head-top` 便于排查。

### Fixed

- **抬头被 HA 顶栏遮挡**：抬头曾钉在顶栏覆盖区内（`top:0`）→ 被顶栏盖住；
  现已改为按实测布局避让（详见上条）。
- **首页快捷按钮点不动 / 静默失败**（四个按钮同时中招）：
  · 「车窗」「尾门」调用 `cover.open` / `cover.close` —— HA **没有**这两个服务，
    正确是 `open_cover` / `close_cover`，此前的调用必然失败；
  · 「充电口盖」在自动发现表里**没有对应字段**（只有只读的二进制传感器
    「充电口盖」），因此永远显示“尚未接入”；
  · 「后视镜加热」绑到了只读的 `sensor.左后视镜`，点击只提示只读；
  · 「授权驾驶」绑到只读的 `binary_sensor.车辆授权`，而真实可执行实体是
    `button.<车名>_授权驾驶`（状态显示另用「车辆授权」）。
- **自动发现引擎的 domain 声明失效**：`{ any: [...], domain: "..." }` 现在也按
  domain 过滤（此前只对 name/regex 分支生效，导致错绑只读实体）。
- **空调页「除雪除冰」绑错**：规则写的是 `any:["除霜"]`，实体名却是「除雪除冰」，
  实际绑到了只读的 `sensor.除霜模式`；现按真名绑定，并对只读域给出明确提示。
- **设置页缺「授权驾驶」按钮**：规则找「远程启动」，实体名早已改为「授权驾驶」，
  该按钮在此之前一直缺位。
- **充电页下拉刷新报错**：`this.this._refreshAll()` 拼写错误，下拉刷新必抛 TypeError。
- **「上拉自动收起 3D」在 HA 里不生效**：原逻辑只读 `window.scrollY`，
  而 HA 的滚动发生在外层滚动容器里（`window.scrollY` 恒为 0）→ 永不触发。
  现改为读取滚动事件目标的 `scrollTop`，顺带把滚动监听统一登记、断开时清理。

### Verified

- **实车**：充电盖（cpCtrl）与后视镜加热（rmCtrl）开/关均生效，实体属性新增
  「实车验证」标注。
- **真机 CDP 实测**：抬头 `data-head-top = 56`，顶端稳定钉在 y=56（HA 顶栏正下方），
  下滚 / 上滚 / 回顶三种状态均完整可见；修复前 `top:0` 时被顶栏覆盖。
- **浏览器 DOM 仿真**：真实 DOM + 真点击，7 次点击的服务调用全部正确、0 运行期错误。
- 单元测试 **1178 个通过**（新增卡片绑定 / 服务名 / helper 定义 / 抬头避让等回归守卫）。

## [1.4.5] — 2026-10-09

> 家人共享 / 试驾账号不再反复报错；并修正一处关于账号能力的说明。

### Fixed

- **家人 / 试驾账号的报错刷屏**：任务大师与充电记录是服务端按账号角色
  限制的能力（仅车主可用）。此前集成不判断角色，导致这些账号下相关功能
  反复请求失败、持续刷出警告，而这些错误无法通过配置解决。
  现在会先判断账号角色：非车主时相关实体与服务直接标注
  「仅车主账号可用」，不再反复重试。
- **账号能力说明更正**：README 此前称家人账号的能力与车主「基本一致」，
  实际任务大师与充电记录为车主专属，现已更正。

## [1.4.4] — 2026-10-09

> 修复卡片 `theme:` 强制主题配置在多数卡片上不生效的问题。

### Fixed

- **卡片主题配置不生效**：此前 13 个界面卡片里只有 4 个支持 `theme:` 配置，
  在其余卡片里写入 `theme: dark` 或 `theme: light` 不会生效。
  现全部卡片均已支持，可显式指定明暗而不跟随系统设置。

  ```yaml
  type: custom:lixiang-vehicle-info-page
  theme: dark      # 强制深色（light = 强制浅色；不填则跟随系统）
  ```

## [1.4.3] — 2026-10-09

> 修复两处问题：集成信息指向失效地址、充电明细只能看到单一充电类型。

### Fixed

- **充电记录明细不完整**：查询某月充电明细时，默认只取「直流」一种
  充电方式，看不到 5C 超充与理想超充的记录。现默认聚合全部四种
  充电方式（也可指定某一种），与 App 明细页一致。
- **集成信息里的文档 / 反馈地址失效**：HACS 界面上「文档」「提交反馈」
  按钮此前会跳到已失效的旧地址（404）。现已指向正确的仓库。

## [1.4.2] — 2026-10-08

> 修复三处问题：任务大师恢复过慢、会话失效后无法自动恢复、充电量统计漏算。

### Fixed

- **充电量统计漏算超充**：「本月充电量 / 累计充电量」此前只统计直流与
  交流两种充电方式，**漏掉了 5C 超充与理想超充**，导致数值偏小
  （实测同一月少算约 53 kWh）。现统计全部四种充电方式。
  ⚠️ 修复后这两个数值会**增大**（此前少算），累计量为递增型，
  不会影响能源面板曲线。
- **会话失效后无法自动恢复**：服务端返回「需要重新登录」时被误判为
  「权限不足」，导致通知、车辆状态、任务大师**同时持续失败且无法自愈**，
  只能手动重载集成。现可自动重新登录并恢复。
- **任务大师恢复过慢**：服务端临时拒绝时会立即重新获取授权并重试，
  不再等待授权缓存自然过期。

> 以上重试只影响对应模块，**不会触发额外的登录动作**，也不影响
> 车辆控制与车辆状态读取的正常流程。

## [1.4.1] — 2026-10-08

> 修复任务大师接口鉴权，恢复任务列表与增删改查服务可用。

### Fixed

- 修复任务大师请求被服务端拒绝（签名校验失败）的问题：签名版本段
  现已与请求头的版本一致
- 修复换取任务权限被拒时被误判为会话失效，导致反复重新登录的问题
  （避免不必要的登录与凭据缓存清理）
- 任务大师接口改用与 App 一致的请求头与签名，提升兼容性

## [1.4.0] — 2026-10-08

> 新增任务大师支持（列表 / 动态开关 / 增删改查服务）。

### Added

- 任务大师传感器：任务数、启用数、任务清单与拉取状态
- 任务动态开关：在集成里直接启停单个任务
- 四个服务：create_task / get_tasks / update_task / delete_task
  （update 只传要改的字段，其余保持原值）
- 条件与动作参数须使用 App 任务字典中的类型（详见配套技能文档）
- 配套技能文档（docs/skills/lixiang-task-master/）

## [1.3.3] — 2026-10-08

> 新增两个车控开关，并修正部分命令的通道判定。

### Added

- 充电盖开关
- 后视镜加热开关（长命令）

### Fixed

- 哨兵模式与远程拍照命令改为发送前拦截并标注只读原因
  （这两个命令走理想 App 的 LiNdn 通道，当前版本不支持控制）

## [1.3.2] — 2026-10-05

> 修复快速制冷/制热开关状态显示（回应 Issue #1）。

### Fixed

- 快速制冷/制热 switch 的 `state_key` 改为 `ac_fan_speed`（`ExSpeedStatus`）——
  此前 key 在 VSS 里不存在，实体状态恒为 unknown，导致巴法云等
  外部平台无法识别（Issue #1）

## [1.3.1] — 2026-10-04

> 修复**驻车照片无法显示**（核心修复）与**地图车标样式**。

### Fixed

- **驻车照片**：改用 VSS `Vehicle.360Svm.Park.Filekey` 自带的 `fileKeys`
  换取签名 URL（此前自行拼接路径，因文件名时间戳与 `picTime` 存在秒级偏差而必然失败）
  —— 照片现可正常加载并展示 5 路视角
- 车控服务在实体不可用时不再提前返回「无拍照时间」
- 地图车标改为小车图形（22px/18px），并修复首页车标不显示的问题
- 敏感信息扫描规则加单词边界（消除长数字常量的误报）

## [1.3.0] — 2026-10-03

> 本版本新增 **13 个 Lovelace 卡片**（对齐理想 App 界面）与**实体自动发现**，
> 并修复保养实体被隐藏的问题。无需额外配置 —— 装完即可用卡片。

### Added — 13 个 Lovelace 卡片

UI 逐页对齐官方 App，随集成发布（静态路径 `/lixiang_auto/lixiang-cards/`）：

| 卡片 | 内容 |
|---|---|
| `lixiang-app-home` | 车控首页：8 圆按钮 + 双态 3D + 空调/位置/里程/电量/哨兵 + 9 个入口 |
| `lixiang-energy-page` | 里程能耗：环形图（陪伴里程 + 电/油占比）+ 智驾占比 + 年/月/日折叠 |
| `lixiang-charge-page` | 充电：实时状态 + 年月记录 + 单次明细 |
| `lixiang-health-page` | 车辆健康：胎压图（bar + 胎温）+ 车辆保养计划 |
| `lixiang-setting-page` | 车辆设置：空调/充电/安全/远程操作 |
| `lixiang-scene-page` | 情景模式：宠物/露营/擦车/离车不下电 |
| `lixiang-ad-page` | 智驾统计：NOA/LCC/ACC 里程与占比 |
| `lixiang-climate-page` | 空调控制：温度 + 4 种模式 + 空气质量 |
| `lixiang-seat-page` | 座椅控制：座椅俯视图（主/副驾 + 二排三座 + 方向盘加热）|
| `lixiang-location-page` | 车辆位置：坐标/地图 + 距离 + 闪灯/鸣笛 + 驻车照片 |
| `lixiang-vehicle-info-page` | 车辆信息：昵称/车牌/型号/车架号/配置等级 |
| `lixiang-task-page` | 任务大师（HA 版）：用 App 的交互创建 HA 自动化 |
| `lixiang-bindings-card` | 实体自动发现诊断 |

卡片特性：键盘可达（167 个元素）· 屏幕阅读器友好 · 深色模式 ·
尊重 `prefers-reduced-motion` · 资源缺失优雅降级 · 下拉刷新 · 错误重试。

### Added — 实体自动发现（无需手填实体 ID）

卡片按**中文名**自动匹配实体（非实体 ID 字符串，避免拼音变动影响）：

```yaml
type: custom:lixiang-app-home
# 就这样，其他全自动
```

- 77 个字段映射，实测匹配率 **98.7%**
- 用 `device_id` 归属校验（多车不串）
- 优先级：手填配置 > 自动发现 > 空
- `lixiang-bindings-card` 可查看绑定详情并一键复制反馈

### Added — 任务大师（用 HA 自动化替代云端规则）

App 的「任务大师」是云端规则引擎（集成无 API）。本卡片用**同样的交互**
（如果 / 就执行）创建 **HA 自动化**：

- 本地执行（更快、不依赖网络）
- 可联动所有 HA 设备、支持通知与脚本
- 内置 6 个车控模板，一键创建
- 写入 `POST /api/config/automation/config/{id}`（HA 校验合法性）

### Added — 车型信息暴露给前端

所有实体附加属性，供卡片按车型适配：

```python
"车型"     = "理想L6 Pro"     # 从设备注册表读
"车系"     = "L6"
"车型能力" = {15 项运行时探测能力}
```

### Fixed — 保养实体被当作诊断项默认禁用

**现象**：集成已正确生成 6 个保养实体（增程器小/大保养、火花塞、
空调滤芯、油液、冷却液），但用户看不到。

**根因**：被归入 `_DIAGNOSTIC_KEYS` → `entity_registry_enabled_default=False`。
而 App 把「车辆保养」放在车辆健康页显眼位置，属主要功能，不应默认隐藏。

**修复**：`signals.py` 新增 `MAINTAIN_KEYS` 白名单，保养项默认启用
（仍归诊断类以便在设备页折叠）。

> ⚠️ 注意：实体描述表实际由 `signals.py` 的 `specs_for("sensor")` 动态生成，
> `sensor.py` 的 `_mk()` 是已废弃路径。已在两处加注释指路。

### Added — 防真实数据泄露扫描

新增 `tests/test_no_real_data_leak.py`（13 项），**本地即可运行**（不依赖
CI Secret），按**形态规则**识别 VIN / 车牌 / 手机号 / 未知密钥 / 具体里程，
覆盖 `custom_components/` · `tests/` · `README.md` · `docs/` · `.github/`。

### Changed — 车辆位置页

原 `location` 视图改为 `lixiang-location-page` 一比一页面。

### 说明

- 本版本同时是**仓库重建后的首个版本**（原仓库因历史中含车主真实数据
  —— 车牌与保养里程的注释/测试样本 —— 已删除重建，新仓库无此问题）
- 测试：**1068 passed, 3 skipped**

---

## [1.2.4] — 2026-09-30

> 两个用户反馈的问题：i6 没有总续航，前备箱开关方向反了。

### Fixed — i6 等纯电车型看不到「总续航」实体

**现象**：i6 用户说集成里没有总续航这个 sensor。

**根因**：服务端路径规则证实 ——
**服务端不返回**  路径！
App 自己在 XEnduranceDataHandle 里把 PureElec + Fuel 加起来。
我们此前直接订阅 EnduranceMil，服务端对纯电车型（或部分车型）
返回 null → 实体不存在。

**修复**：总续航改成 **compute 派生信号**
（不在 signals.py 里请求 VSS，而是 poll 完后自己算）：



- 纯电车型：只取 PureElecEnduranceMileInd（fuel=0）
- 增程车型：PureElec + Fuel
- 覆盖全部车型 ✓

### Fixed — 前备箱开/关方向反了

**现象**：i6 用户点「打开」→ 车实际关了。

**根因**：命名上看方向似乎相反，
但实测行为确为相反。DoorLockStatus.FrontTrunkDoor 的编码
也不是我们注释里的 1=关/2=开（那是 DoorSwitchStatus 的编码）。

**修复**：命令方向翻过来
-  = 开（不是 "0"）
-  = 关（不是 "1"）

同时更新 DoorLockStatus 编码注释：
- 0 = 上锁/关（车门正常锁着 MainDoor=0）
- 1 = 解锁/开（FrontTrunkDoor 实测为 1）

---

## [1.2.3] — 2026-09-29

> 回应车主反馈：「App 车控左上角的续航数，和集成显示的不一样」。
> 顺带修掉「该车型不上报的信号显示成 unknown」这个误导性表现。

### Added — 「总续航」实体（App 车控左上角显示的就是它）

**现象**：车主反馈 App 里的续航数与集成不一致。

**根因**：App 车控头部（`headerControl.enduranceTag`）订阅的是
`LXVehicleInfoKeyEndurance`，其中：

| 字段 | 含义 | 我们此前 |
|---|---|---|
| `Cabin.{CLTC,WLTC}.PureElecEnduranceMileInd` | 纯电续航 | ✅ 有 |
| `Cabin.{CLTC,WLTC}.FuelEnduranceMileInd` | 燃油续航 | ✅ 有 |
| **`Cabin.{CLTC,WLTC}.EnduranceMil`** | **总续航** ← App 显示的是它 | ❌ 缺 |

**我们只有分项，App 显示的是总续航** —— 数字自然对不上。

新增两个实体：

```
sensor.…_zong_xu_hang_cltc   总续航(CLTC)   Vehicle.Cabin.CLTC.EnduranceMil
sensor.…_zong_xu_hang_wltc   总续航(WLTC)   Vehicle.Cabin.WLTC.EnduranceMil
```

### Added — 「续航显示工况」实体

App 里 CLTC/WLTC 是**可切换的**，取决于账号偏好：

```
Vehicle.{{AccountId}}.CarSettings.Preference.CLTCWLTC
  description = "续航显示工况"
  datatype    = string,  default = "1",  type = actuator
```

新增 `sensor.…_xu_hang_xian_shi_gong_kuang`。

> ⚠️ 路径带 `{{AccountId}}` 模板 —— App 用
> `LXVssDelegate.resolveTemplateAccountId()` 替换成车主账号
> （账号取自 `Vehicle.Account.Cloud.VehicleAccounts`）。
> 不带模板去查是查不到的。

### Fixed — 「该车型不上报的信号」不再显示成 unknown

**现象**：L6 上的总续航实体显示 `unknown`，看起来像「再等等就有」。

**实测**：连续 **112 次轮询**都拿不到数据，而同批次的纯电/燃油续航
（172 / 147 / 139 / 115）都有值 —— 说明不是车辆休眠。

**根因**：这类信号有**两种**缺席形态，而且**服务端都不报 400**：

| 信号 | 服务端行为 |
|---|---|
| `range_total_*` | 返回路径，但 **ts 恒空** |
| `range_display_mode` | **不在响应里** |

原有的「路径无效就跳过」机制（bisect）抓不到它们。

**改法**：新增**数据驱动的车型门控** ——

```
连续 30 轮（≈2.5 小时）满足「本批整体有数据、但该 key 始终缺席」
  → 判定该车型不支持 → 实体报 unavailable
```

★ **为什么不按车型名硬编码**：App 的 VSS 路径清单是**按车型下发**的，
我们**没有**「哪些车型有该字段」的证据，硬编码就是猜。
数据驱动不需要先验知识 —— **支持的车型有数据，实体就自动出现**。

**防误判**（车辆休眠时整批为空，不设防会把所有实体误判）：
- 只在「本批至少拿到 5 条」时才计数
- 虚拟信号（path 为空，如 `online_status`）跳过
- 信号重新出现时清除计数并解除判定

同时修正一处语义 bug：原代码注释写「从未上报 → unavailable」，
实际 `return None` → HA 显示 **unknown**。两者含义不同
（`unknown` = 再等等，`unavailable` = 本车没有），已加 `available` 属性修正。

### Changed — 胎压 / 胎温降频（HIGH → MID）

**背景**：日志出现 `Updating state ... took 0.5~10 seconds`，
数据库涨到 512 MB。

**实测**：胎压/胎温的写入有约 **900:1 的重复率**：

| 实体 | 写入行数 | 不同值 |
|---|---|---|
| `…tai_ya_zuo_qian` | 9,978 | **11** |
| `…tai_wen_zuo_qian` | 9,046 | **17** |

而且值只在 **2.75 kPa 的整数倍**档位间抖动
（250.25 / 253.0 / 255.75 / 258.5）—— 是**传感器分辨率**造成的跳变，
不是真实压力变化。

胎压/胎温从 `HIGH`(5 分钟) 降到 `MID`(1 小时) → **轮询请求量降 92%**。

> ★ 胎压**告警**（`tire_xx_warning`）**保持 HIGH** —— 爆胎/扎钉要第一时间发现。

### 升级注意

- 已存在的实体**不会消失**，只是轮询频率变化
- 若你的车型不上报总续航，那两个新实体会显示**不可用**（这是正确表现）
- 胎压/胎温的**实时值不受影响**，只是刷新间隔从 5 分钟变为 1 小时

## [1.2.2] — 2026-09-29

> 修掉「用信号存在推断硬件」这一类缺陷的最后一处，并更正一处误导性的车型标注。

### Fixed — L6 出现滑门 / 前备箱实体（用户报告「L6没有滑门」）

**现象**：L6（五座，无滑门无前备箱）上出现了 4 个滑门实体，其中两个还是**可控**的：

```
cover.li_xiang_l6_zuo_hua_men / _you_hua_men            ← 可控！
binary_sensor.li_xiang_l6_pro_zuo_hua_men / _you_hua_men
```

**根因**：`cover.py` 用「信号在不在 vss 里」推断硬件，而这个条件**恒为真**：

```python
for k in ("door_slide_left", "door_slide_right",
          "Vehicle.Body.SeatLDoor.InterferenceSts", ...):
    if k in vss:
        slide_ok = True
```

两处错，而且第一处掩盖了第二处：

1. `vss` 的键是**信号 key**，不是 VSS 路径 → 那两个路径**永远不在** vss 里（恒为假）
2. `door_slide_left` 只要**被轮询**就在 vss 里，而轮询路径来自 `signals.by_freq()`、
   **不按车型过滤** → **每一辆车**都被判定有滑门

L6 实测三项证据全说「没有」，却仍建了两个可控实体：

| 证据 | L6 实测 |
|---|---|
| App `version.sideDoor.isSupport` | `false` |
| `features_detected["侧滑门"]` | `false` |
| Hpcm `hc_psd` / `hc_automatic_door` | `"0"` / `"0"` |

**修法**：滑门是**可控**能力，按「宁可少做，也不给出虚假的可控能力」→
必须有**肯定证据**才建：① `features["侧滑门"]`（App 能力表）② Hpcm `hc_psd`/`hc_automatic_door`。
并删除两条错误推断：`in vss`（恒真）与 `seat_count >= 6`
（L8/L9 是 6 座但**没有**滑门 —— App 里 `sideDoor` 只在 W01/W01B/W10B 为真）。

**同一处代码里还修掉了第三次同类错误**（前备箱）：
`frunk_ok = any(k in vss for k in ("door_front_trunk",))` 同样恒真 ——
L6 上没暴露只因 Hpcm 走了另一条分支，**Hpcm 一旦不可用就会给每辆车建前备箱**。

> 升级后如需清理：删掉这些实体即可。删除的是**本不该存在**的实体，
> 不影响任何真实能力。若自动化引用过它们，请一并删除。

### Fixed — `KNOWN_FEATURES` 的车型键：`M01` → `X04`

原键名依据「我们车的 App 委托类叫 `LXM01StateDelegate` → 我们车属于 M01 平台」——
**该推理不成立**。服务端实测我们车 `seriesNo = 'X04'`、`bleModuleCode = 'XTA2B6'`；
App 自己把 M 与 X 当**不同车系**（`isM()` 判 `platform === '1'`，
而 M01B 正是 68 个配置里唯一 `platform='1'`）。

**无功能变化**（该表只在拿不到车型能力表时才用，且内容一直是实车验证过的），
仅修正键名与此前会被证伪的注释。

### Changed — 测试与文档

- 新增 `tests/test_model_config_anomalies.py`：记录 **M01B 是配置异常体**
  （17 个标签只在它上面为假，`version` 块仅 34 个标签而其他车型 40–43），
  并加守卫禁止**新增**依赖它的门控
- 新增滑门判定、`KNOWN_FEATURES` 键名等回归测试

---

## [1.2.1] — 2026-09-28

> 用户实测反馈的第二批修复，并解决 Issue #6（方向盘加热无法使用）。

### Fixed — 方向盘加热无法使用（Issue #6）

**现象**：在 HA 里点「方向盘加热」没反应，车辆不加热、状态也不变。

**根因**：v1.2.0 把它挂在 **fan 平台**，`fan._custom()` 无条件下发
`LEVEL{n}`，而协议白名单 `_AC_ONOFF_TYPES` 里 `strgWhlHeatSw` 属
**ON/OFF 类** → 下发 `LEVEL3` 服务端不接受。

| 场景 | v1.2.0 实际下发 | 协议要求 | 结果 |
|---|---|---|---|
| 打开 | `LEVEL3` | `ON` | ❌ 无效值 |
| 关闭 | `OFF` | `OFF` | ✅ |

**修复**：fan → switch，直接复用已有的 ON/OFF 白名单 → 折成 `"ON"/"OFF"`。
方向盘的协议能力**本来就是开/关，没有档位**。

> ⚠️ 实体 ID 随之变化：`fan.…` → `switch.…`，升级注意见 README。
> 顺带修掉：该实体此前因 `fan.py` 的 5 元组取值失败而**完全不受车型门控**。

### Fixed — 纯电车型出现增程专属实体（用户报告 i6）

**现象**：i6（i 系列纯电，W 系）显示「燃油续航」「油量」等 L 系才有的传感器。

**根因**：功能门控靠一张**独立的**、只登记了 21/156 个信号的映射表；
没登记的默认「所有车型都创建」。燃油系列从未登记。

**修复**：逐字照搬 App 的车型判定 —— 先找到 App 的原始函数：

```javascript
u.isBev = function() {
    var u = (VehicleTool.getVehicleDetails()?.config?.energy?.power) || [];
    return !(u.length !== 1 || !u.includes('1'));
}
```

即用车型配置的 `config.energy.power`（实测 68 个车型完美分离：
`["1"]` 21 个全是 W 系纯电；`["1","2"]` 47 个全是增程）。

一并补齐同类遗漏：**油箱盖 / 机油 / 火花塞**（纯电车同样不该有）。

### Fixed — 前备箱 / 滑门状态（服务端 invalid_path）

**现象**：前备箱、左右滑门状态永远不对。

**根因**：两条路径在 App 里**根本不存在**，服务端直接拒绝：
```
HTTP 400 invalid_path|desc:Vehicle.Body.DoorSwitchStatus.FrontTrunkDoor
HTTP 400 invalid_path|desc:Vehicle.Body.SeatLDoor.DoorStatus
```
⚠️ 危害不止于显示：**轮询路径不按车型过滤**，无效路径每一轮都让整批
VSS 失败 → 触发二分重试 → 长期白耗请求。

**修复**：
- 前备箱 → `DoorLockStatus.FrontTrunkDoor`（唯一可用的路径）
- 滑门 → `DoorPosition.BackLeftDoor/BackRightDoor`（spec 描述为
  「W二排左侧/右侧侧滑门开度值」）

**效果**：151 条路径的请求数由 **22 次降到 4 次**，无效路径 2 → 0。

新增可复用审计工具 `tools/audit_vss_paths.py`。

### Fixed — 冰箱模式状态

`Fridge.ModeState` 被映射成 `{0:关闭, 1:开启}`，但它其实是
**「冰箱制冷/制热模式」**。依 App `getCurrentMode()`
（`1→COOL`、`2→HEAT`、默认`→CLOSE`）改为 `{0:关闭, 1:制冷, 2:制热}`，
并补上按两段键 `Fridge.ModeState`（避免误伤 `SceneMode.ModeState`）。

### Fixed — L8/L9 的「幽灵二排中座椅」

`seat_sm_heat` 使用**复合**功能「二排座椅」（secL **或** secM **或** secR），
而 L8/L9（6座）有二排左/右、**没有二排中** → 被错误创建。

改为逐座位标签（`secMSeatSw` / `thirdLSeatSw` / …）。

### Added — 车型能力声明化（156 个信号逐个表态）

`SignalSpec` 新增 `requires` / `universal`：
```python
requires="version:fridge"        # App version 标签
requires="ability:thirdLSeatSw"  # App temp.config 硬件等级
requires="feature:前备箱"          # 我们自己的 VSS 探测
requires="combustion" / "bev"    # 能量类型（同 App isBev）
universal=True                   # 所有车型都有（也必须显式写）
```

**156/156 全部声明**，并由测试强制「不允许留空」——
「忘记分类」在结构上不再可能。

### Added — 系统性守卫（多条）

- **穷尽性**：任何信号没声明车型需求 → 测试失败
- **标签存在性**：`version:`/`ability:` 引用的标签必须真的存在于 68 个车型配置（抓拼写错误）
- **已知无效路径**：服务端拒绝过的路径不得再被使用
- **增程关键词守卫**：名字像增程专属却没有门控的新信号 → 测试失败
- **测试必须能失败**：CONTRIBUTING 记录并强制变异测试

### Changed

- `SENSITIVE_PATTERNS` 接入 CI（此前两个扫描步骤都是**空操作** ——
  Secret 从未映射成环境变量，是真实 VIN 泄漏的直接原因）
- 新增**提交消息**敏感扫描（原扫描只看文件内容）
- 修复浅克隆导致的扫描静默失效 + fail-closed

### Docs

- 新增审计工具 `tools/audit_vss_paths.py`
- README 新增「升级注意（实体 ID 变更）」

---

## [1.2.0] — 2026-09-28

> 一批用户实测发现的**显示错误**修复 + 账号角色区分 + 信号语义全量审计。

### Fixed — 显示错误（用户报告）

- **充电状态显示 `—`** —— 车未充电时 `Battery.ChargeStatus=15`，本应显示「未充电」。
  根因：`rendering.py` 的 charge_status 分支对未匹配值直接 `return "—"`，
  而该分支在 `translate()` 调用**之前**就返回，导致 `translations.py` 的
  `ChargeStatus` 映射表永远轮不到。现改为「兜底先查映射表」，
  App 的 8 个状态分支（3/5/7/2/4/预约）**一字未动**。
- **「充电位置」语义错误** —— 该信号（`ChargeHere`）是
  **「此地执行预约状态」**（App spec 原文），表示是否启用
  「仅在固定地点执行预约充电」，**与车的位置无关**。
  实测车不在充电位却显示「在充电位」。现更名为**「仅在此地预约」**，
  翻译改为 `{0:未启用, 1:仅在此地预约}`（不改 key，避免孤儿实体）。
- **「总里程」语义错误** —— `Cabin.CLTC.MileageFinalResult` 的官方描述是
  **「动态续航，预测续航」**，是续航预测而非累计里程。现更名为「续航预测」。
- **「按时出发」显示「已开启」但实际未开启** —— 旧逻辑只看 `mainSwitch`
  （功能模板层总开关），忽略了该条计划自身的 `subSwitch` 与每天的
  `weekOfDayStates`。实测 `mainSwitch=true` + `subSwitch=false` + 七天全 `DISABLE`，
  用户看到「未打开」却被显示为「已开启 · 07:00 空调22°C」。

### Fixed — 充电类实体诚实化

- 6 个充电实体（充电上限 / 充电模式 / 预约充电 / 电池保温 / 充电起止时间）
  是**可写平台**，但命令必然失败（走 LiNdn 通道返回 `2009`）且无解释 ——
  看起来像集成坏了。现在：
  - 属性里暴露 `只读原因`，说明为什么不能控制
  - **写入前**立即抛出明确错误（不再白跑一次网络往返）
  - 修正 `number.py` 的失实注释（原文称「只读展示」，实际一直可写）

### Fixed — 其他

- `to_binary_description()` 静默忽略 `spec.diagnostic`（只有 sensor 版处理），
  导致二元传感器无法默认禁用。已补齐。
- 删除死代码 `routing.py`（70 行，0 引用）。

### Added — 账号角色区分

- 新增 `vehicle_role.py`，复刻 App 的 `setupVehicleUserRelation()`：
  由 `(vehicleType, vehicleRoleId)` 推导 `relationType`（车主 / 家人共享 / 试驾）。
- **实测结论**：App 对家人账号的「限制」大部分是 **UI 隐藏而非权限拦截** ——
  车控 30 项、位置、保养、里程均**照常可用**；仅 OTA 与行程查询是服务端真拦。
  因此集成**不按角色禁用任何车控**（有回归测试锁定）。

### Added — 5 个 VSS 信号（默认禁用）

对比 App 的信号定义（197 条）与我们的声明，得 30 条缺失，
**逐条实测**后仅 11 条有数据。本次新增 5 个（全部 `diagnostic=True` 默认隐藏）：

- 左/右后视镜加热（`binary_sensor`）
- 主驾有人（`binary_sensor`，隐私敏感）
- 前/后遮阳帘位置（`sensor`）

### Docs

- 新增 17 篇 App 调研分析文档（功能清单 / 接口参数 / 账号权限 / 语义审计 / 架构）
- `CONTRIBUTING.md` 新增「测试必须真的能失败」+ 变异测试要求
  （源于一次真实教训：测试全绿但删掉保护后仍全过）

### 信号语义审计（方法）

把 App 的 `spec_X01-VSS-Path_148.json`（children 嵌套树）展平成
**1563 条完整路径**，与我们的 150 个信号按**完整路径**逐一对照。
结果：142 个语义正确、2 个我们错（已修）、2 个 **spec 自身标注有误**。

> ⚠️ 审计必须按完整路径匹配 —— 只看字段末段会产生大量假阳性
> （`Switch`/`Status` 等在不同路径下重名）。

---

## [1.1.1] — 2026-09-27

> 补齐 v1.1.0 tag 之后遗留在 main 上、但从未进入任何 release 的 2 个提交。
> 同时修复 CI —— 此前工作流因 YAML 语法错误从未真正执行过。

### Added — 前备箱 / 左右滑门 + 整车配置表（Hpcm）驱动

来源：App 内部定义梳理

- **新增 3 个 cover 实体**
  - **前备箱** `cmdKey="fTkC"`（★ 不是 `remoteVehXxx`），`cmdData={"lockSw":"0"/"1"}`
  - **左滑门** `cmdKey="remoteVehPlgControl"`（与尾门共用），`lSlidingDoor="100"/"0"`
    - ★ 开值是 `"100"` 而非 `"1"` —— App 源码实测
  - **右滑门** 同上，`rSlidingDoor="100"/"0"`
  - ⚠️ L6/L7 无这些硬件 → 按能力表条件创建
- **新增 `vehicle_hpcm.py`** —— 整车配置表（`Vehicle.HU.Diag.Hpcm`）
  - 解析 120+ 字段的整车配置 JSON
  - `is_ss4()` 复刻 App 的 `shouldUseSS4`（`hmi_platform == "1"`）
  - `has(field)` 硬件判断（`hc_frunk` / `hc_psd` / `hc_car_refrigeratory` …）
  - `supported_features()` / `unsupported_features()` / `dump()`

### Security — 移除 CI 脚本中的敏感信息占位符

- `.github/pre-commit.sh` 与 `.github/workflows/validate.yml` 曾硬编码手机号/密码/VIN
- 已从全历史清除（`git-filter-branch` + force push）
- 彻底改为**空数组 + `SENSITIVE_PATTERNS` 环境变量**注入，不留任何占位符模式
  - 想启用扫描：在 GitHub Secrets 设 `SENSITIVE_PATTERNS`，格式 `{"手机号":"139xxx","VIN":"LSVXXX"}`

### Fixed — CI 从未真正运行（YAML 语法错误）

- **现象**：每次 CI 都是 failure 且 **jobs 数为 0** —— 工作流根本没启动（main 同样失败）
- **根因 ①**：「敏感信息扫描」步骤内嵌 `python3 -c "` 多行字符串，但 Python 代码从第 1 列开始，
  提前终止了 YAML 块标量 → 整份 `validate.yml` 无法解析
  （`ScannerError: while scanning a simple key, line 88, column 1`）
- **根因 ②**：`echo "$JSON" | python3 - <<'PY'` 中 heredoc 覆盖管道，
  `json.load(sys.stdin)` 读到脚本自身而非 JSON → `JSONDecodeError`
- **修法**：改用 `python3 - <<'PY' ... PY`（与「manifest 必填字段」步骤写法一致）；
  JSON 改从环境变量读取，不走 stdin；`sys.exit(fail)` 显式退出码
- **修复后**：hassfest / HACS validate / lint & security 三个 job 全部执行并通过

### Notes

- 测试：`518 passed, 3 skipped`
- 实机验证：`./li-verify.sh` 7/7（HA 测试机）
- 方向盘加热三档（fan 实体）与型号字段修复见后续版本（PR #5 合并后发布）

---

## [1.1.0] — 2026-09-26

### Added — 🎯 车型能力表 / 配置表 / 多车支持（2026-09-26 大批量改进）

#### 车型能力表（数据驱动）
- **`vehicle_configs/`**（68 个车型 JSON）—— 随集成提供
  - `temp.config` → 9 种座椅/温控能力（`value`: 1=无，>=2=有）
  - `version` → 45 种功能开关（`isSupport` + `supportVersion`）
- **`vehicle_ability.py`** —— 复刻 App 的 `VehicleDetails` 机制
  - `ability_level()` / `vehicle_seat()` / `is_supported()` / `app_name()`
- **L8/L9 三排座椅自动支持**（L6 五座自动不建三排）

#### App 配置表（权威来源）
- **`app_config/sub_token_data.json`**（40 个 token 配置）
  - 每个接口的 type/audience/scope/urls
- **`app_config.py`** —— `audience_for(path)` 等反查 API

#### 多车账号支持
- **config entry title** = 账号级（`Li Auto (1820)`）
- **device name** = 车辆级（`理想L6 Pro`）
  - 用户自定义昵称优先
  - 同款多辆时加车牌 / VIN 尾号区分
- **按 VIN 精确匹配**（不再盲取第一辆）

#### 诊断
- **`lixiang_auto.dump_ability`** 服务（导出车型能力表 JSON）

### Fixed
- **设备名硬编码「理想 L6」** —— L8/L9 用户会看到错误车型（严重）
- **低频信号首次不拉取** —— 23 个实体长期 unknown
  （`need_low = (now - 0.0) > 24h` 在进程启动 <24h 时恒 False）
- **VAT scope 多请求导致整批降级** —— 14 个自拼 → 只给 8 个
  （改为 App 的精确 12 个 → 全给）
- **L6 被误判为「有三排座椅」** —— VSS 探测无法区分，改由能力表权威确定
- **充电控制静默失败** —— 现在给出明确提示（LiNdn 通道限制）
- **实体名对齐 App** —— 「车门锁」→「车锁」

### Tests
- 从 **221** 增至 **461** 个测试
- 新增：`test_vehicle_ability.py` / `test_device_names.py` /
  `test_app_config.py` / `test_charge_channel.py` /
  `test_no_hardcoded.py` / `test_freq_first_poll.py`

## [1.0.0] — 2026-09-25

**首个稳定版。** 从 0.1.0 起的完整功能集：信号读取、车控、首次登录、
错误处理、离线优化，200 个单元测试全绿。

### 新增

- **座椅控制**（`fan` 域，9 个实体）
  主/副驾 + 二排左中右的加热与通风，HA 原生「关闭/低/中/高」档位 UI
- **可开合实体**（`cover` 域，2 个实体）
  尾门 / 全车窗，支持开合 + 位置读回（车窗可拖到任意开度）
- **哨兵开关**（`switch`），带状态读回
- **首次登录：浏览器直连方案**
  HA 配置页直接给出理想官方登录链接（含 `device_id`），
  用户在新窗口完成「滑块 + 短信」验证即可，无需中间页面
- **车控命令**（`button` 5 个）
  寻车 / 授权驾驶 / 闪灯 / 鸣笛 / 远程拍照
- **乐观更新 + TTL**
  下发命令后立即显示目标状态，避免"刚点开就显示关闭"
- **离线跳过**
  车辆离线时只探测 2 个连接字段，跳过全量轮询（省流量、降低风控风险）
- **三档轮询分频**
  HIGH（每轮）/ MID（1 小时）/ LOW（24 小时），可在选项里调主间隔（30~3600 秒）

### 修复

- `_LazySecret` 导致 VIN 获取失败（hac_key/key_id/xdev 被当成空字符串）
- `async_turn_on` 签名与 HA 基类不兼容（`preset_mode` 缺失）→ 座椅完全不可用
- 乐观值被旧 VSS 值立即覆盖 → 切换档位后显示"关闭"
- 二排座椅被误归到 MID 频率（1 小时）→ 控制后长时间显示旧状态
- `maint_engine_level2` 被 `maint_` 前缀逻辑误判为"正常"
- `ota_short` 的 `diagnostic` 与实际注册状态不一致
- 登录页文案含 HTML `<details>` 触发 formatjs `MISSING_VALUE`
- 翻译占位符校验失败（废弃的 sms 步骤残留 `{url}` / `{device}`）
- device_id 为空时未生成随机值 → 首次登录永远"提交不上去"

### 移除

- **充电启停开关**：实测服务端返回 `resultCode=2009`，
  Android 版 App 亦未实现该页面。充电状态仍由 sensor 展示。
- **泊车状态 / 泊车启动进度**：改为诊断类（默认禁用）
  原因：`ParkStatus` 服务端从不返回（永远 unknown）；
  `FSDBootProgress` 值恒为 0 且时间戳停留不动。
  泊车状态在 App 里走【实时事件通道】，VSS 轮询拿不到。
- **冗余按钮 4 个**：开/关尾门、开/关车窗（已由 `cover` 提供）
- **冗余哨兵按钮 2 个**：开启/关闭哨兵（已由 `switch` 提供）
- **重复实体**：`binary_sensor` 哨兵开关（与 `switch` 状态源相同）

### 变更

- `远程启动` → `授权驾驶`（命令 `remoteVehAuth` 的语义更贴切）
- 13 个信号补充中文名与单位（`charge_current_ac` 等）
- 二排中座椅加热补充（`SMSeatHeatState` 存在；无通风信号）

### 已知问题

- 部分信号语义仍在核实（`charge_gun_ac` 等）
- 车控命令下发后车辆状态可能有几十秒延迟（已用乐观更新缓解）
- 多车场景未实现

### ⚠️ 待实车验证

以下 `controlType` 未找到明确依据，依据同族命名推测：

| 实体 | 推测值 | 依据 |
|---|---|---|
| 二排中座椅加热 | `secMSeatHeatSw` | 状态信号存在 |
| 二排左座椅通风 | `secLSeatVentSw` | 状态信号新鲜 |
| 二排右座椅通风 | `secRSeatVentSw` | 同上 |

---

## [0.11.0] — 2026-09-24

### 新增

- 车型功能探测（15 项能力，按探测结果动态裁剪实体）
- 诊断实体（OTA / 保养 / 激活流程，默认禁用）
- `docs/实体清单.md`、`VERIFY.md`、`ROADMAP.md`

### 修复

- 多平台实体因功能探测失败被全部跳过

---

## [0.10.0] — 2026-09-23

### 新增

- 车窗 `cover`（位置控制）
- 尾门 `cover`
- 座椅 `fan`（主/副驾）

### 修复

- 首次登录流程不再死锁（`require=SMS_CODE` 时进入浏览器辅助）

---

## [0.9.0] — 2026-09-23

### 新增

- 三档轮询分频（HIGH / MID / LOW）
- 信号新鲜度（数据年龄 + 未上报判定）
- 分级错误处理 + HA 持久通知

---

## [0.8.0] — 2026-09-22

### 新增

- 车控通道打通（`x-chj` 签名 + VAT token）
- `button` 平台（寻车 / 远程启动 / 闪灯 / 鸣笛 / 哨兵 / 拍照）

---

## [0.1.0] — 2026-09-21

### 新增

- 初始版本：手机号 + 密码登录、VSS 信号读取、sensor / binary_sensor
