"""理想汽车按钮实体（button 平台）— 一次性车控命令（已实测打通）.

功能（2026-09-22 实测 pushState=5 / resultCode=0）:
  - 寻车:     remoteVehSearch      {"searchType":"0"}                 ✅ 已实测成功
  - 开尾门:   remoteVehPlgControl  {"plgPosi":"100"}                  ✅ 格式已实测
  - 关尾门:   remoteVehPlgControl  {"plgPosi":"0"}
  - 开窗:     remoteVehWdwControl  {"flWindPosi":"99",...}            ✅ 格式已实测
  - 关窗:     remoteVehWdwControl  {"flWindPosi":"0",...}             ✅ 已实测成功
  - 远程启动: remoteVehAuth        {}                                 ✅ 已实测成功

★ 旧的 remote_veh_search / remote_plg_open 等下划线命名是错的（APK 字符串枚举值，
  不是真实 cmdKey），已按实测结果修正为真实 cmdKey。

⚠️ 车控会真实作用于车辆。
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_VIN, DOMAIN, LOGGER_NAME
from .gate import require_control
from .entity_helper import route_id_of_vin
from .device import build_device_info
from .li_api import job_channel_readonly_attrs

_LOGGER = logging.getLogger(LOGGER_NAME)

# 车窗四位置（前左/前右/后左/后右）



# (唯一后缀, 名称, 图标, cmdKey, cmdData, 是否等待结果)
# ★ 2026-09-24 精简（用户反馈"开窗关窗开两个实体好像是多余的"）：
#   删除了 4 个被 cover 替代的按钮：
#     plg_open / plg_close      → cover.wei_men（尾门）
#     window_open / window_close → cover.che_chuang（车窗）
#
#   HA 的 cover 域本身支持 open_cover / close_cover / stop_cover，
#   且带状态读回 → 比两个 button 更符合惯例。
BUTTONS = (
    ("veh_search", "寻车", "mdi:car-search",
     "remoteVehSearch", {"searchType": "0"}, False),
    # ★ 2026-09-24 改名（用户要求）：远程启动 → 远程授权 → 授权驾驶
    #   依据：App 的实现类是 XHttpRemoteStartControl，
    #        但 cmdKey 是 remoteVehAuth（Auth = 授权驾驶）
    ("engine_start", "授权驾驶", "mdi:key-chain",
     "remoteVehAuth", {}, True),
    # ★ 2026-09-24 补充：其余 App 支持的车控
    #   参数来源：MControlKeyConst + 车控命令全集报告
    #
    # 闪灯（searchType=1，Integer）
    ("flash_light", "闪灯", "mdi:car-light-high",
     "remoteVehSearch", {"searchType": 1}, False),
    # 鸣笛（searchType=2，Integer）
    ("whistle", "鸣笛", "mdi:bullhorn",
     "remoteVehSearch", {"searchType": 2}, False),
    # ★ 2026-09-24 移除哨兵开关按钮（用户建议）：
    #   改用 switch.sentry（有状态可读），见 switch.py
    #   （SettingsStatus.sentinelSwitch 能读到当前状态）
    # 远程拍照
    #   ⚠️ 同样用 "timestap"；vehImage 固定 "veh_svm_image"
    ("svm_photo", "远程拍照", "mdi:camera",
     "mobileVehSvm", {"vehImage": "veh_svm_image"}, True),
)

# ★ 2026-10-18：充电启停（**仅 M 系 / 理想ONE**）—— cmdKey 与发送通道都和 X 系不同
#
#   权威依据（官方配置表，不是推测）：
#     · M 系 assets/2025/LXMVehicleConfig2025.json
#         开始充电 StartCharging → cmdKey = remote_charging_start
#         停止充电 StopCharging → cmdKey = remote_charging_stop
#         sendUrl = /ssp-as-mobile-api/v3-0/remote-vehicle-control/send-command
#           → 走【send-command】通道（M 系权威车控通道，不是 JOB 长连接）
#     · X 系 assets/2025/LXXVehicleConfig2025.json
#         开始/停止充电 cmdKey 均为 remote_charge_control
#           → 走 JOB(LiNdn) 长连接，**HTTP 必返 2009**
#           （我们 2026-09 已实测 remote_charge_control → 2009 不可控）
#
#   → 只给 M 系建；L 系建了也必然 2009，不建（不给「点了没用」的实体）。
#   ★ 发送路径也不同：M 系必须走 send-command（li_api.send_vehicle_command），
#     不能用 cmd/send —— 故单独一个实体类，不复用 LiCarButton。
M_SERIES_CHARGE_BUTTONS = (
    ("charge_start", "开始充电", "mdi:play-circle", "remote_charging_start"),
    ("charge_stop", "停止充电", "mdi:stop-circle", "remote_charging_stop"),
)

# ★ X 系（L / i / X 系，含 L6）：开始 / 停止充电 —— 启用 LiMesh 后可用
#   权威来源（App JS bundle，2026-09-26 提取；见
#   lixiang-reverse/docs/充电控制完整破解_20260926.md §2.4 + 充电控制_权威状态_20260928.md）：
#     cmdKey = remote_charge_control
#     cmdData = { controlType: "0", statusControlRequest: 1(开始) / 0(停止) }
#     destParams = mob.metaJobService.remoteChargingControl（→ LiMesh charging 路由）
#   X 系不启用 LiMesh 时该命令走 HTTP 必返 2009（已实测）→ 这两个按钮只在
#   mesh_enabled 时创建（M 系有各自 send-command 的按钮，不走这里）。
X_SERIES_CHARGE_BUTTONS = (
    ("charge_start", "开始充电", "mdi:play-circle", "1"),
    ("charge_stop", "停止充电", "mdi:stop-circle", "0"),
)

# ★ 2026-12-22：宠物模式「退出并闭锁」（App：closePetModeAndLock）
#   cmdKey = quit_lock；cmdData = {timestamp, sceneMode: "6"}
#   destParams = mob.metaJobService.sceneModeCtrl（JOB）→ 仅 mesh_enabled 时建。
PET_QUIT_LOCK_BUTTON = ("pet_quit_lock", "宠物退出并闭锁",
                        "mdi:paw", "quit_lock", "6")


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][config_entry.entry_id]
    coordinator, li_api = data["coordinator"], data.get("li_api")
    vin = config_entry.data.get(CONF_VIN) or ""
    identifiers = {(DOMAIN, vin)} if vin else {(DOMAIN, config_entry.entry_id)}
    # ★ 名字全取自服务端（vehicleNickname / spu），不硬编码车型
    _d = hass.data[DOMAIN][config_entry.entry_id]
    device_info = build_device_info(
        _d.get("coordinator"), config_entry, _d.get("li_api"),
        ability=_d.get("ability"),
    )
    if li_api is None:
        _LOGGER.warning("无密码登录凭据，跳过 button 实体")
        return
    async_add_entities([
        LiCarButton(coordinator, li_api, device_info, vin, *spec) for spec in BUTTONS
    ])

    # ★ M 系（理想ONE）专属：充电启停 —— cmdKey 不同，且必须走 send-command 通道
    try:
        from .m01_state import is_m_series

        if is_m_series(_d.get("ability")):
            async_add_entities([
                LiM01ChargeButton(coordinator, li_api, device_info, vin, *spec)
                for spec in M_SERIES_CHARGE_BUTTONS
            ])
        elif getattr(li_api, "mesh_enabled", False):
            # ★ X 系：启用 LiMesh 后，开始/停止充电走 remote_charge_control
            #   （controlType=0 / statusControlRequest 1|0 → charging 路由）；
            #   未启用 LiMesh 时 HTTP 必返 2009，不建实体。
            async_add_entities([
                LiXChargeButton(coordinator, li_api, device_info, vin, *spec)
                for spec in X_SERIES_CHARGE_BUTTONS
            ])
            # 场景模式：宠物退出并闭锁（能力 remoteSceneMode）
            ability = _d.get("ability")
            try:
                if ability is not None and ability.is_supported("remoteSceneMode"):
                    async_add_entities([
                        LiXSceneButton(coordinator, li_api, device_info, vin,
                                       *PET_QUIT_LOCK_BUTTON)
                    ])
            except Exception as _err2:  # noqa: BLE001
                _LOGGER.debug("场景按钮判定失败（忽略）: %s", _err2)
    except Exception as _err:  # noqa: BLE001
        _LOGGER.debug("充电按钮判定失败（忽略）: %s", _err)


class LiCarButton(CoordinatorEntity, ButtonEntity):
    """理想车控按钮."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, li_api, device_info, vin: str,
                 suffix: str, name: str, icon: str,
                 cmd_key: str, cmd_data: dict, wait_result: bool) -> None:
        super().__init__(coordinator)
        self._api = li_api
        self._cmd_key = cmd_key
        self._cmd_data = cmd_data
        self._wait_result = wait_result
        self._attr_name = name
        self._attr_icon = icon
        self._rid = route_id_of_vin(vin)

        self._attr_unique_id = f"{DOMAIN}_{self._rid}_btn_{suffix}"
        self._attr_device_info = device_info
        self._last_result: dict | None = None

    @property
    def extra_state_attributes(self) -> dict:
        attrs: dict = {"cmd_key": self._cmd_key, "cmd_data": self._cmd_data}
        # ★ 2026-10-07：JOB 通道按钮（如远程拍照 mobileVehSvm）自曝只读原因，
        #   与写入时 li_api 抛出的错误逐字一致（复用统一只读标注）。
        attrs.update(job_channel_readonly_attrs(self._cmd_key, self._api))
        if self._last_result is not None:
            attrs["last_command_result"] = self._last_result
        return attrs

    @require_control
    async def async_press(self, **kwargs: Any) -> None:
        """下发命令.

        寻车/闪灯/鸣笛 (wait_result=False) 用 fire-and-forget:
        这类命令无明确终态，轮询只会白等到超时。

        ★ 2026-09-24：哨兵与 SVM 的 cmdData 需要 "timestap" 字段
          （App 的拼写就是少一个 m，必须照抄）——
          这里自动注入当前毫秒时间戳。
        """
        import time as _t

        if self._cmd_key == "mobileVehSvm" and getattr(self._api, "mesh_enabled", False):
            from .mesh_settings import apply_setting

            await apply_setting(self, "svm_filekey", None)
            return

        cmd_data = dict(self._cmd_data)
        # 哨兵 / 拍照 需要时间戳（字段名 timestap，非 timestamp）
        if self._cmd_key in ("sentinelModeSetting", "mobileVehSvm"):
            cmd_data["timestap"] = int(_t.time() * 1000)

        try:
            if self._wait_result:
                res = await self.hass.async_add_executor_job(
                    self._api.send_command, self._cmd_key, cmd_data)
            else:
                res = await self.hass.async_add_executor_job(
                    self._api.send_command_fire_and_forget,
                    self._cmd_key, cmd_data)
            self._last_result = res
            _LOGGER.info("车控 %s %s 已执行: %s", self._cmd_key, cmd_data, res)
        except Exception as err:  # noqa: BLE001
            _LOGGER.error("车控 %s %s 失败: %s", self._cmd_key, cmd_data, err)
            # ★ 2026-10-12：补上「是哪个部件」（见 li_api.label_command_error）
            from .li_api import label_command_error as _label
            raise _label(getattr(self, "_attr_name", None) or self._cmd_key, err) from err
        await self.coordinator.async_request_refresh()


class LiXChargeButton(LiCarButton):
    """X 系（L / i / X 系）启用 LiMesh 后的开始 / 停止充电按钮。

    cmdKey = remote_charge_control；cmdData = {controlType: "0",
    statusControlRequest: 1(开始)/0(停止)}；destParams 走
    mob.metaJobService.remoteChargingControl（LiMesh charging 路由）。
    """

    def __init__(self, coordinator, li_api, device_info, vin: str,
                 key: str, name: str, icon: str, request: str) -> None:
        super().__init__(coordinator, li_api, device_info, vin, key, name, icon,
                         "remote_charge_control",
                         {"controlType": "0", "statusControlRequest": request},
                         True)


class LiXSceneButton(LiCarButton):
    """X 系场景模式按钮（宠物退出并闭锁）。

    cmdKey = quit_lock；cmdData = {timestamp, sceneMode: "6"}
    destParams = mob.metaJobService.sceneModeCtrl（LiMesh JOB 路由）。
    """

    def __init__(self, coordinator, li_api, device_info, vin: str,
                 key: str, name: str, icon: str, cmd_key: str,
                 scene_mode: str) -> None:
        import time as _t
        super().__init__(coordinator, li_api, device_info, vin, key, name, icon,
                         cmd_key,
                         {"timestamp": int(_t.time() * 1000),
                          "sceneMode": scene_mode},
                         True)


class LiM01ChargeButton(CoordinatorEntity, ButtonEntity):
    """理想 ONE（M 系）专属：开始 / 停止充电。

    ★ 为什么必须单独一个类（不复用 LiCarButton）：
      M 系充电启停**不走 cmd/send**，而是走官方配置表指定的
      `/ssp-as-mobile-api/v3-0/remote-vehicle-control/send-command`
      （M 系权威车控通道），cmdKey 也不同（remote_charging_start / _stop）。
      而 L 系的 remote_charge_control 走 JOB(LiNdn) 长连接 → HTTP 必返 2009
      （我们 2026-09 已实测），所以**只给 M 系建**。

    依据：assets/2025/LXMVehicleConfig2025.json（M 系 70 条权威配置表）。
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator, li_api, device_info, vin: str,
                 key: str, name: str, icon: str, command_key: str) -> None:
        # ★ 必须调 super().__init__(coordinator)：
        #   CoordinatorEntity 在里面设置 coordinator_context 等内部状态，
        #   漏掉会 AttributeError: no attribute 'coordinator_context'
        #   （与 LiCarButton 保持一致）
        super().__init__(coordinator)
        self._api = li_api
        self._rid = route_id_of_vin(vin)
        self._attr_unique_id = f"{DOMAIN}_{self._rid}_m01_{key}"
        self._attr_device_info = device_info
        self._attr_name = name
        self._attr_icon = icon
        self._command_key = command_key
        self._last_result: dict | None = None

    @require_control
    async def async_press(self) -> None:
        """下发充电启停（M 系 send-command 通道）并等待结果。"""
        # ★ 2026-12-18：原先这里用了未定义的 `_label` 与 `err`（复制粘贴残留）
        #   → NameError。改为与其它按钮一致：失败时用 label_command_error 包一层。
        from homeassistant.exceptions import HomeAssistantError
        from .li_api import label_command_error as _label
        try:
            res = await self.hass.async_add_executor_job(
                self._api.send_vehicle_command, self._command_key, {})
        except Exception as err:  # noqa: BLE001
            _LOGGER.error("车控 %s 失败: %s", self._command_key, err)
            raise _label(getattr(self, "_attr_name", None) or "车控", err) from err
        self._last_result = res
        _LOGGER.info("车控 %s 已执行: %s", self._command_key, res)
        if not (res or {}).get("ok"):
            _fail = (res or {}).get("msg") or "下发失败"
            raise HomeAssistantError(
                f"{getattr(self, '_attr_name', None) or '车控'}：{_fail}")

    @property
    def extra_state_attributes(self) -> dict:
        from .li_api import _is_job_channel_command

        if self._api.mesh_enabled and _is_job_channel_command(self._command_key):
            channel = "LiMesh"
        elif self._api._use_send_command_channel():
            channel = "send-command（M 系权威车控通道，非 cmd/send）"
        else:
            channel = "HTTP cmd/send"
        attrs: dict = {
            "通道": channel,
            "cmdKey": self._command_key,
        }
        if self._last_result is not None:
            attrs["结果"] = self._last_result.get("msg") or ""
            attrs["operationId"] = self._last_result.get("operationId") or ""
        return attrs
