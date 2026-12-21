"""Charging limit capability and read-back. No fallback writes or retries."""

from __future__ import annotations

import asyncio
import re
from functools import partial


def supports_charge_job(ability, vss):
    from .vehicle_ability import compare_versions

    info = ability.version_info("chargingJobVersion") if ability else {}
    if not info.get("isSupport"):
        return False
    minimum = info.get("supportVersion") or info.get("appVersion")
    if not minimum:
        return True
    for name in ("ota_version", "ota_short"):
        raw = (vss.get(name) or {}).get("value")
        match = re.search(r"\d+(?:\.\d+)+", str(raw or ""))
        if match:
            return compare_versions(match.group(), minimum) >= 0
    # VehicleTool.compareVersions returns equality for a missing OTA.
    return True


def limit_value(signal):
    try:
        return float(str(signal["value"]).strip('"'))
    except (KeyError, TypeError, ValueError):
        return None


async def set_limit(entity, target):
    from homeassistant.exceptions import HomeAssistantError
    from .signals import SIGNALS

    coordinator = entity.coordinator
    api = entity._api
    vss = (coordinator.data or {}).get("vss") or {}
    if not supports_charge_job(entity._ability, vss):
        raise HomeAssistantError(
            "车型或 OTA 未确认支持充电任务，HA 不支持旧版 VSS 写入，未发送"
        )
    if not 80 <= target <= 100 or int(target) != target:
        raise HomeAssistantError("充电上限须为 80–100 的整数")
    path = SIGNALS["charge_limit"].path
    run = entity.hass.async_add_executor_job

    async def read():
        values = (await run(api.poll, [path]))["vss"]
        signal = values.get(path)
        if limit_value(signal) is not None:
            current = coordinator.data or {}
            coordinator.async_set_updated_data(
                {
                    **current,
                    "vss": {**(current.get("vss") or {}), "charge_limit": signal},
                }
            )
        return limit_value(signal)

    # A cached entity value may reflect an earlier optimistic write.
    entity._optimistic_value = None
    entity._last_result = None
    try:
        before = await read()
    except Exception:
        before = None
    if before is None or not 0 <= before <= 100:
        raise HomeAssistantError("无法读取车辆当前充电上限，未发送")
    if before == target:
        entity._last_result = {"status": "already_set"}
        return
    if not api.mesh_enabled:
        raise HomeAssistantError("控制方式已变化，未发送")
    send = partial(
        api._mesh_command,
        entity._cmd_key,
        entity._data_builder(target),
        True,
        40,
        api._guard.snapshot(),
    )
    try:
        reply = await run(send)
    except Exception as exc:
        code = getattr(exc, "result_code", None)
        entity._last_result = {"status": "failed", "resultCode": code}
        if isinstance(code, int):
            text = str(exc)
            detail = ""
            if isinstance(text, str) and "：" in text:
                detail = text.split("：", 1)[1].strip()
            if detail:
                raise HomeAssistantError(
                    f"充电上限设置失败，车辆返回 {code}：{detail}，未重发"
                ) from None
            raise HomeAssistantError(
                f"充电上限设置失败，车辆返回 {code}，未重发"
            ) from None
        # Only expose our own static messages. Upstream exceptions may include credentials.
        safe = {
            f"充电上限{stage}失败，未发送"
            for stage in (
                "授权检查",
                "端口授权",
                "网关连接",
                "通道同步",
                "任务准备",
            )
        }
        safe.update(
            {
                "车控配置已变更或禁用，未发送",
                "LiMesh 授权已变更，未发送",
                "LiMesh 等待前一条命令超时，未发送",
            }
        )
        from .limesh.auth import REAUTH

        safe.add(REAUTH)
        if str(exc) in safe:
            entity._last_result = {"status": "not_sent", "reason": str(exc)}
            raise HomeAssistantError(str(exc)) from None
        raise HomeAssistantError("充电上限请求未确认，请核对车辆状态，未重发") from None

    # A job acknowledgement is not a state change. Only publish VSS results.
    entity._last_result = {"status": "waiting_for_vehicle"}
    entity.async_write_ha_state()
    try:
        async with asyncio.timeout(30):
            while True:
                try:
                    observed = await read()
                except Exception:
                    observed = None
                if observed == target:
                    entity._last_result = {
                        "status": "confirmed",
                        "resultCode": reply.get("resultCode"),
                    }
                    return
                await asyncio.sleep(4)
    except TimeoutError:
        entity._last_result = {"status": "unconfirmed"}
        raise HomeAssistantError(
            "30 秒内未确认车辆充电上限变化，请核对车辆状态，未重发"
        ) from None
