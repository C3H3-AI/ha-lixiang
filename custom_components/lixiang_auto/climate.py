"""理想汽车空调实体（climate 平台）— 车控 cmd/send 实测打通.

命令（2026-09-22 实测 pushState=5 / resultCode=0）:
  开空调: remoteVehACSmartControl
    {"acCtrlValue":"ON","acCtrlType":"frtACSw",
     "acCountdownTimer":"15","acCtrlTemp":26}
  关空调: remoteVehACSmartControl
    {"acCtrlValue":"OFF","acCtrlType":"frtACSw","acCountdownTimer":"15"}

★★ 类型陷阱（实测踩过）:
  acCtrlTemp 必须是 **Number**（26 或 26.0），传字符串 "26" 会被服务端拒绝。
  而 acCtrlValue / acCtrlType / acCountdownTimer 必须是 **String**。
  acCtrlType: frtACSw（前排空调开关）/ frtACAUTOSw（自动）均可。

状态读取: VSS 实时信号（Vehicle.Cabin.AC.*）
  ac_on        ← Vehicle.Cabin.AC.ExSpeedStatus（风速非 0 判为开启）
  ac_set_temp  ← Vehicle.Cabin.AC.SetTemp
  inside_temp  ← Vehicle.Cabin.AC.FrtACIncarTemp
  ac_defrost   ← Vehicle.Cabin.AC.DefrostModeStatus

⚠️ 车控会真实作用于车辆。
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_VIN, DOMAIN, LOGGER_NAME
from .gate import require_control
from .entity_helper import route_id_of_vin
from .device import build_device_info

_LOGGER = logging.getLogger(LOGGER_NAME)

CMD_AC = "remoteVehACSmartControl"

MIN_TEMP = 16
MAX_TEMP = 30
DEFAULT_TEMP = 26

# ★ 2026-09-24 乐观更新有效期（秒）
#   依据：HA 轮询间隔 DEFAULT_SCAN_INTERVAL_SECONDS = 60 秒
#   取 2.5 倍轮询周期 = 150 秒 → 保证至少 2 次轮询机会让 VSS 追上
#   （过短：VSS 还没更新乐观值就失效 → 显示回退；
#     过长：服务端真实变化被掩盖过久）
OPTIMISTIC_TTL = 150.0
TARGET_STEP = 1.0
# 空调运行倒计时（分钟，字符串）
AC_COUNTDOWN = "15"

# 空调控制类型
AC_TYPE_FRONT = "frtACSw"          # 前排空调开关（实测可用）
AC_TYPE_AUTO = "frtACAUTOSw"       # 前排自动空调（实测亦可）

# 状态 VSS key
KEY_AC_ON = "ac_on"                # ★ 空调真实开关信号（Vehicle.Cabin.AC.FOffStatus）
KEY_FAN_SPEED = "ac_fan_speed"     # 语义实为"快冷快热"（getNeedRapidCoolheat）
KEY_SET_TEMP = "ac_set_temp"
KEY_INSIDE_TEMP = "inside_temp"
KEY_DEFROST = "ac_defrost"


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
        _LOGGER.warning("无密码登录凭据，跳过 climate 实体")
        return
    from .fridge import FridgeClimate, fridge_capability

    entities = [LiCarClimate(coordinator, li_api, device_info, vin)]
    capability = fridge_capability(coordinator, li_api)
    if capability:
        entities.append(FridgeClimate(coordinator, li_api, device_info, vin, capability=capability))
    async_add_entities(entities)


class LiCarClimate(CoordinatorEntity, ClimateEntity):
    """理想汽车前排空调."""

    _attr_has_entity_name = True
    _attr_name = "空调"
    _attr_icon = "mdi:air-conditioner"
    # ★ 温度单位属性名分两个时期（见类体下方的兼容块），此处不写死
    _attr_min_temp = MIN_TEMP
    _attr_max_temp = MAX_TEMP
    _attr_target_temperature_step = TARGET_STEP
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.COOL, HVACMode.HEAT, HVACMode.AUTO]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator, li_api, device_info, vin: str) -> None:
        super().__init__(coordinator)
        self._api = li_api
        self._rid = route_id_of_vin(vin)

        self._attr_unique_id = f"{DOMAIN}_{self._rid}_climate_front"
        self._attr_device_info = device_info
        # 本地乐观状态: 车控下发后 VSS 可能延迟数十秒才刷新
        self._optimistic_on: bool | None = None
        self._optimistic_mode: HVACMode | None = None
        self._optimistic_temp: float | None = None
        self._optimistic_until: float = 0.0
        self._last_result: dict | None = None

    # ---------- 状态读取 ----------

    def _sig(self, key: str) -> Any:
        sig = (self.coordinator.data or {}).get("vss", {}).get(key)
        return None if not sig else sig.get("value")

    def _ac_running(self) -> bool | None:
        """空调是否运行。

        ★ 2026-09-23 修复：改用 Vehicle.Cabin.AC.FOffStatus（App 官方信号）
          App 源码（LiMeshPathHelper）里 LXVehicleInfoKeyAC → FOffStatus，
          XAcDataHandle 逻辑：FOffStatus==1 → setACSwitch(true)。
          实测：开空调=1，关=0，且时间戳随操作实时更新。

        旧实现用 ExSpeedStatus（风速），但远程开空调时该信号不上报（恒为 0），
        导致"实际已开启但 HA 显示关闭"。
        """
        val = self._sig(KEY_AC_ON)
        if val is not None:
            try:
                return int(float(val)) == 1
            except (TypeError, ValueError):
                return str(val).strip().upper() not in ("0", "OFF", "FALSE")
        # 回退：用风速推断（旧逻辑）
        val = self._sig(KEY_FAN_SPEED)
        if val is None:
            return None
        try:
            return int(float(val)) > 0
        except (TypeError, ValueError):
            return str(val).strip().upper() not in ("0", "OFF", "FALSE", "CLOSED", "NONE")

    @property
    def hvac_mode(self) -> HVACMode | None:
        """当前模式: 关闭 / 制冷 / 制热 / 自动.

        车辆未上报明确模式时: 若空调运行且车内温度高于设定温度 → 制冷, 否则制热。
        """
        if self._optimistic_on is False:
            return HVACMode.OFF
        running = self._ac_running()
        if running is None:
            return self._optimistic_mode or HVACMode.OFF
        if not running:
            return HVACMode.OFF
        # 运行中: 优先用上次下发的模式, 否则按温差推断
        if self._optimistic_mode and self._optimistic_mode != HVACMode.OFF:
            return self._optimistic_mode
        inside, target = self._sig(KEY_INSIDE_TEMP), self._read_target_temperature()
        try:
            if inside is not None and target is not None:
                return (HVACMode.COOL if float(inside) > float(target)
                        else HVACMode.HEAT)
        except (TypeError, ValueError):
            pass
        return HVACMode.COOL

    def _read_current_temperature(self) -> float | None:
        """车内温度."""
        val = self._sig(KEY_INSIDE_TEMP)
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    def _read_target_temperature(self) -> float | None:
        """设定温度.

        ★ 2026-09-24 修复：乐观更新带 TTL
          （原先"VSS 优先"，设置后立刻被旧值覆盖）
        """
        import time as _t

        vss_t: float | None = None
        try:
            t = float(self._sig(KEY_SET_TEMP))
            if MIN_TEMP <= t <= MAX_TEMP:
                vss_t = t
        except (TypeError, ValueError):
            pass

        if self._optimistic_temp is not None:
            if _t.monotonic() < self._optimistic_until:
                if vss_t is None or abs(vss_t - self._optimistic_temp) > 0.1:
                    return self._optimistic_temp
            self._optimistic_temp = None

        return vss_t if vss_t is not None else DEFAULT_TEMP

    # ★ 兼容两个时期，按基类能力判断而不是解析 HA 版本号：
    #   HA 2026.11+ 只读 native_*，旧名会触发弃用告警；
    #   ≤2026.10 只读旧名，若只提供 native_* 则温度恒为 None（hacs.json 仍声明 2024.1+）。
    if hasattr(ClimateEntity, "native_current_temperature"):
        native_current_temperature = property(_read_current_temperature)
        native_target_temperature = property(_read_target_temperature)
        _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    else:
        current_temperature = property(_read_current_temperature)
        target_temperature = property(_read_target_temperature)
        _attr_temperature_unit = UnitOfTemperature.CELSIUS

    @property
    def extra_state_attributes(self) -> dict:
        attrs: dict = {
            "countdown_minutes": AC_COUNTDOWN,
            "ac_ctrl_type": AC_TYPE_FRONT,
        }
        defrost = self._sig(KEY_DEFROST)
        if defrost is not None:
            attrs["defrost"] = bool(defrost)
        fan = self._sig(KEY_FAN_SPEED)
        if fan is not None:
            attrs["fan_speed"] = fan
        if self._last_result is not None:
            attrs["last_command_result"] = self._last_result
        return attrs

    # ---------- 控制 ----------

    @require_control
    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self.async_turn_off()
            return
        # 开空调 + 设定温度一并下发
        temp = self._read_target_temperature() or DEFAULT_TEMP
        await self._send_ac_on(float(temp), mode=hvac_mode)

    @require_control
    async def async_turn_on(self, **kwargs: Any) -> None:
        temp = kwargs.get(ATTR_TEMPERATURE)
        await self._send_ac_on(float(temp) if temp is not None else (self._read_target_temperature() or DEFAULT_TEMP))

    @require_control
    async def async_turn_off(self, **kwargs: Any) -> None:
        cmd_data = {
            "acCtrlValue": "OFF",
            "acCtrlType": AC_TYPE_FRONT,
            "acCountdownTimer": AC_COUNTDOWN,
        }
        await self._dispatch(cmd_data)
        self._optimistic_on = False
        self._optimistic_mode = HVACMode.OFF
        import time as _t1
        self._optimistic_until = _t1.monotonic() + OPTIMISTIC_TTL

    @require_control
    async def async_set_temperature(self, **kwargs: Any) -> None:
        """调温: 若空调已开则仅改温度, 未开则一并开机."""
        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is None:
            return
        temp = max(MIN_TEMP, min(MAX_TEMP, float(temp)))
        if self._uses_limesh_ac():
            await self._dispatch({
                "acCtrlType": "setACTemp",
                "acCtrlValue": "OFF",
                "acCountdownTimer": 30,
                "acCtrlTemp": _temp_as_number(temp),
            })
            # ★ 2026-12-23：与 HTTP 路径一致，给乐观温度（立刻在 UI 显示新设定，
            #   VSS 回来后自动让位）。之前 mesh 分支没设 → 设完要等 ~60s 轮询才变。
            self._optimistic_temp = temp
            import time as _t4
            self._optimistic_until = _t4.monotonic() + OPTIMISTIC_TTL
            self.async_write_ha_state()
            return
        self._optimistic_temp = temp
        import time as _t2
        self._optimistic_until = _t2.monotonic() + OPTIMISTIC_TTL
        running = self._ac_running()
        if self._optimistic_on is False or running is False:
            # 空调当前关闭 → 只记录温度, 等用户开机时下发
            self.async_write_ha_state()
            return
        await self._send_ac_on(temp, mode=self._optimistic_mode)

    def _uses_limesh_ac(self) -> bool:
        """是否走 8797 的 LiMesh 空调参数（frtACAUTOSw / setACTemp）。

        条件同 li_api 的 mesh 全走判据（hmi_platform == "1" 且启用 LiMesh）。
        """
        if not self._api.mesh_enabled:
            return False
        check = getattr(self._api, "mesh_all_commands", None) or getattr(
            self._api, "_mesh_all_commands", None)
        return bool(check()) if callable(check) else False

    async def _send_ac_on(self, temp: float, mode: HVACMode | None = None) -> None:
        mesh = self._uses_limesh_ac()
        cmd_data = {
            "acCtrlValue": "ON",
            "acCtrlType": "frtACAUTOSw" if mesh else AC_TYPE_FRONT,
            "acCountdownTimer": 30 if mesh else AC_COUNTDOWN,
            # ★ 必须是 Number, 不能 str()
            "acCtrlTemp": _temp_as_number(temp),
        }
        await self._dispatch(cmd_data)
        self._optimistic_on = True
        self._optimistic_mode = mode if mode not in (None, HVACMode.OFF) else HVACMode.COOL
        self._optimistic_temp = temp
        import time as _t3
        self._optimistic_until = _t3.monotonic() + OPTIMISTIC_TTL

    async def _dispatch(self, cmd_data: dict) -> None:
        from .li_api import LiCommandError, label_command_error

        before = self._ac_switch_sample()
        try:
            res = await self.hass.async_add_executor_job(
                self._api.send_command, CMD_AC, cmd_data)
            self._last_result = res
            _LOGGER.info("空调控制 %s 已执行: %s", cmd_data, res)
        except Exception as err:  # noqa: BLE001
            # ★ 2026-12-23：「已提交但回执未知」用结构化标志（err.submitted is True）
            #   判断，不再依赖 message 字符串（文案一改就会静默失效）。
            _submitted_unknown = (
                isinstance(err, LiCommandError)
                and getattr(err, "submitted", None) is True
            )
            if (
                _submitted_unknown
                and cmd_data["acCtrlType"] in (AC_TYPE_FRONT, "frtACAUTOSw")
                and await self._confirm_ac_switch(before, cmd_data["acCtrlValue"] == "ON")
            ):
                self._last_result = {"ok": True, "msg": "车辆状态回读已确认"}
                self.async_write_ha_state()
                return
            _LOGGER.error("空调控制 %s 失败: %s", cmd_data, err)
            # 下发失败 → 回滚乐观状态, 避免 UI 显示假成功
            self._optimistic_on = None
            self._optimistic_mode = None
            # ★ 2026-10-12：补上「是哪个部件」（见 li_api.label_command_error）
            raise label_command_error(getattr(self, "_attr_name", None) or "空调控制", err) from err
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    def _ac_switch_sample(self) -> tuple[bool | None, str]:
        signal = ((self.coordinator.data or {}).get("vss") or {}).get(KEY_AC_ON) or {}
        value = str(signal.get("value")).strip().upper()
        if value in ("1", "1.0", "ON", "TRUE"):
            return True, signal.get("ts") or ""
        if value in ("0", "0.0", "OFF", "FALSE"):
            return False, signal.get("ts") or ""
        return None, ""

    async def _confirm_ac_switch(self, before: tuple[bool | None, str], expected: bool) -> bool:
        """回读 VSS：仅当开关状态从「相反」翻到「预期」且时间戳更新才确认成功。

        before = 发命令前的 (状态, ts)。状态未知（None）或无 ts → 不确认，
        避免把「本来就是这样」误判成命令生效。
        """
        before_state, before_ts = before
        if before_state is None or before_state == expected or not before_ts:
            return False
        try:
            await self.coordinator.async_request_refresh()
        except Exception:  # noqa: BLE001
            _LOGGER.debug("空调回执未确认，状态回读异常", exc_info=True)
            return False
        state, timestamp = self._ac_switch_sample()
        return (self.coordinator.last_update_success
                and state is expected
                and timestamp > before_ts)


def _temp_as_number(temp: float) -> int | float:
    """acCtrlTemp 序列化为 Number（整数优先）. 见模块 docstring 类型陷阱."""
    f = float(temp)
    return int(f) if f.is_integer() else round(f, 1)
