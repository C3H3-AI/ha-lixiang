"""Mobile-only settings. Read back state without resubmitting a job."""

import asyncio
from functools import partial
import json
import re
import time

from homeassistant.exceptions import HomeAssistantError

from .charge_limit import supports_charge_job
from .const import DOMAIN
from .signals import SIGNALS

START = "scheduled_charge_start"
END = "scheduled_charge_end"
MODE = "charge_order_mode"
SWITCH = "scheduled_charge_switch"
SCHEDULE = (START, END, MODE, SWITCH)
PHOTO = "svm_filekey"
PREFIX = "Vehicle.Powertrain.ChargingPile.ScheduledCharging."
EXTRA = {
    "reserveStartTime2026": PREFIX + "ReserveStartTime26",
    "NewReserveFinishTime2026": PREFIX + "NewReserveFinishTime26",
    "reserveTimeStatue": PREFIX + "ReserveTimeStatus",
}
#: 同一协调器最多保留 3 个仍在执行或等待中的设置请求（含正在执行的那条）。
MOBILE_SETTING_QUEUE_LIMIT = 3


def value(key, signal):
    raw = (signal or {}).get("value")
    if key == "sentry_switch":
        try:
            raw = (json.loads(raw) if isinstance(raw, str) else raw).get(
                "sentinelSwitch"
            )
        except (ValueError, AttributeError):
            return None
    if raw is None:
        return None
    if isinstance(raw, bool):
        return str(int(raw))
    text = str(raw).strip('"')
    if key in (START, END):
        return text if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", text) else None
    if key == PHOTO:
        return text if text not in ("", "null", "0") else None
    return {"true": "1", "false": "0"}.get(text.lower(), text)


def command(key, target, state, extra):
    if key == PHOTO:
        return "mobileVehSvm", {
            "vehImage": "veh_svm_image",
            "timestap": int(time.time() * 1000),
        }
    if key == "sentry_switch":
        return "sentinelModeSetting", {
            "sentinelSwitch": int(target),
            "timestap": int(time.time() * 1000),
        }
    data = {"statusControlRequest": 255}
    if key == "battery_insulation":
        return "remote_charge_control", {
            **data,
            "controlType": "2",
            "batteryInsulation": target,
        }
    new = {**state, key: target}
    if (
        key not in SCHEDULE
        or new.get(SWITCH) not in ("0", "1")
        or new.get(MODE) not in ("0", "1", "2")
        or not new.get(START)
        or not new.get(END)
    ):
        raise HomeAssistantError("预约充电配置不完整，未发送")
    data.update(
        controlType="3",
        OrderChargingSwitch=new[SWITCH],
        OrderChargingMode=new[MODE],
        reserveStartTime=new[START],
        NewReserveFinishTime=new[END],
        isContinue=0,
    )
    # Preserve a second slot. A single HA time cannot describe two active slots.
    if any(extra.values()):
        slots = _parse_reserve_slots(extra.get("reserveTimeStatue"))
        if slots:
            try:
                active = next(s for s in slots if str(s["ReserveStatue"]) == "1")
                if (active["StartTime"], active["FinishTime"]) != (
                    state[START],
                    state[END],
                ):
                    raise ValueError
                active.update(StartTime=new[START], FinishTime=new[END])
                data["reserveTimeStatue"] = json.dumps(slots, separators=(",", ":"))
                return "remote_charge_control", data
            except (KeyError, ValueError, TypeError, StopIteration):
                raise HomeAssistantError("无法匹配当前预约时段，未发送") from None
        for field, name in (
            ("reserveStartTime2026", START),
            ("NewReserveFinishTime2026", END),
        ):
            data[field] = new[name] if key == name else extra.get(field) or new[name]
        data["reserveTimeStatue"] = None
    return "remote_charge_control", data


def _parse_reserve_slots(status):
    """Return the room-reservation slot list in the shape sent to the vehicle.

    VSS ``ReserveTimeStatus`` currently comes back as a JSON string containing
    a wrapper object whose ``data`` member is another JSON string, e.g.
    ``'{"data":"[]"}'``.  The official RN code unwraps ``data`` and parses it
    again before treating it as a slot array.  Accept both the wrapped value
    and the plain array form used by older fixtures.
    """
    if status in (None, "", "null", "[]", []):
        return []
    try:
        slots = json.loads(status) if isinstance(status, str) else status
        if isinstance(slots, dict) and "data" in slots:
            slots = slots["data"]
        if isinstance(slots, str):
            text = slots.strip()
            if text in ("", "null", "[]"):
                return []
            slots = json.loads(text)
        if not isinstance(slots, list):
            raise ValueError
        return slots
    except (TypeError, ValueError):
        raise HomeAssistantError("无法匹配当前预约时段，未发送") from None


async def apply_setting(entity, key, target):
    coordinator = entity.coordinator
    # 所有移动端设置共用一个 FIFO 队列（含正在执行的一条）；队列最多 3 条，
    # 第 4 条直接拒绝。进入队列后等待前一条完成（含 VSS 确认窗口）。
    # MeshControl 仍有自己的发送锁。
    depth = getattr(coordinator, "_mobile_setting_queue_depth", 0)
    if not isinstance(depth, int) or depth < 0:
        depth = 0
    if depth >= MOBILE_SETTING_QUEUE_LIMIT:
        raise HomeAssistantError(
            f"车控排队已满（上限 {MOBILE_SETTING_QUEUE_LIMIT} 个），未发送"
        )
    coordinator._mobile_setting_queue_depth = depth + 1
    lock = getattr(coordinator, "_mobile_setting_queue_lock", None)
    if not isinstance(lock, asyncio.Lock):
        lock = asyncio.Lock()
        coordinator._mobile_setting_queue_lock = lock
    try:
        async with lock:
            try:
                await _apply(entity, key, target)
            finally:
                entity.async_write_ha_state()
    finally:
        coordinator._mobile_setting_queue_depth -= 1


async def _apply(entity, key, target):
    coordinator = entity.coordinator
    api = entity._api
    run = entity.hass.async_add_executor_job
    ticket = api._guard.snapshot()
    if key in SCHEDULE or key == "battery_insulation":
        ability = entity.hass.data[DOMAIN][coordinator._entry.entry_id].get("ability")
        if not supports_charge_job(ability, (coordinator.data or {}).get("vss") or {}):
            raise HomeAssistantError("车型或 OTA 未确认支持充电任务，未发送")
    for attr in ("_optimistic_on", "_optimistic"):
        if hasattr(entity, attr):
            setattr(entity, attr, None)
    entity._last_result = None

    async def read(keys):
        paths = {k: SIGNALS[k].path for k in keys}
        values = (await run(api.poll, list(paths.values())))["vss"]
        signals = {k: values.get(p) for k, p in paths.items()}
        state = {k: value(k, sig) for k, sig in signals.items()}
        updates = {k: signals[k] for k in keys if state[k] is not None and k != PHOTO}
        if updates:
            current = coordinator.data or {}
            coordinator.async_set_updated_data(
                {**current, "vss": {**(current.get("vss") or {}), **updates}}
            )
        return state

    extra = {}
    try:
        if key in SCHEDULE:
            raw = (await run(api.poll, list(EXTRA.values())))["vss"]
            extra = {k: (raw.get(p) or {}).get("value") for k, p in EXTRA.items()}
        state = await read(SCHEDULE if key in SCHEDULE else (key,))
    except Exception:
        raise HomeAssistantError("读取车辆配置失败，未发送") from None
    if key != PHOTO and state[key] == target:
        entity._last_result = {"status": "already_set"}
        return
    cmd, data = command(key, target, state, extra)
    if not api.mesh_enabled:
        raise HomeAssistantError("控制方式已变化，未发送")
    try:
        reply = await run(
            partial(
                api._mesh_command, cmd, data, True, 120 if key == PHOTO else 40, ticket
            )
        )
    except Exception as exc:
        code = getattr(exc, "result_code", None)
        entity._last_result = {"status": "failed"}
        if isinstance(code, int):
            text = str(exc)
            detail = ""
            if isinstance(text, str) and "：" in text:
                detail = text.split("：", 1)[1].strip()
            if detail:
                raise HomeAssistantError(
                    f"车辆返回 {code}：{detail}，未重发"
                ) from None
            raise HomeAssistantError(f"车辆返回 {code}，未重发") from None
        from .limesh.auth import REAUTH

        if str(exc) == REAUTH:
            raise HomeAssistantError(REAUTH) from None
        raise HomeAssistantError("车控请求未确认，请核对车辆状态，未重发") from None
    if key == PHOTO and reply.get("ok") is True:
        entity._last_result = {"status": "acknowledged"}
        return
    entity._last_result = {"status": "waiting_for_vehicle"}
    entity.async_write_ha_state()
    try:
        async with asyncio.timeout(30):
            while True:
                try:
                    observed = (await read((key,)))[key]
                except Exception:
                    observed = None
                if key == PHOTO:
                    matched = bool(state[key] and observed and observed != state[key])
                elif key == "sentry_switch":
                    # VSS reports {"sentinelSwitch": 2} once armed; "1" is only the
                    # requested value.  Both mean "open" for the switch.
                    matched = (
                        str(observed) in ("1", "2")
                        if target == "1"
                        else observed == target
                    )
                else:
                    matched = observed == target
                if matched:
                    entity._last_result = {"status": "confirmed"}
                    return
                await asyncio.sleep(4)
    except TimeoutError:
        entity._last_result = {"status": "unconfirmed"}
        raise HomeAssistantError("未确认车辆状态变化，请核对理想 App，未重发") from None
