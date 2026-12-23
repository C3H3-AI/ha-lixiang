"""8797 LiMesh 空调回执未知 → 回读 VSS 确认（2026-12-23 复核 #178 后）。

行为要点：
  · 只有「已提交但回执未知」（err.submitted is True，结构化标志）才尝试回读确认；
    「未发送」（submitted is False）或其它错误 → 不确认，直接报错。
  · 回读确认要求：发前状态 == 目标的反面，且新 ts 比发前更新（不把旧状态当成功）。
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

_INTEG = Path(__file__).resolve().parent.parent / "custom_components" / "lixiang_auto"


def _stub_ha():
    ha = types.ModuleType("homeassistant")
    ha.__path__ = []
    sys.modules["homeassistant"] = ha

    def _sub(name, **attrs):
        m = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(m, k, v)
        sys.modules[name] = m
        return m

    _sub("homeassistant.exceptions", HomeAssistantError=Exception)

    class _Base:
        def __init__(self, *a, **k):
            pass

    class HVACMode:
        OFF = "off"
        COOL = "cool"
        HEAT = "heat"
        AUTO = "auto"
        FAN_ONLY = "fan_only"
        DRY = "dry"

    class HVACAction:
        OFF = "off"
        COOLING = "cooling"
        HEATING = "heating"
        IDLE = "idle"
        FAN = "fan"
        DRYING = "drying"

    class ClimateEntityFeature:
        TARGET_TEMPERATURE = 1
        FAN_MODE = 2
        HVAC_MODE = 4
        TURN_ON = 8
        TURN_OFF = 16

    class ClimateEntity(_Base):
        pass

    _sub("homeassistant.components")
    _sub("homeassistant.components.climate", ClimateEntity=ClimateEntity,
         HVACMode=HVACMode, HVACAction=HVACAction,
         ClimateEntityFeature=ClimateEntityFeature,
         FAN_AUTO="auto", FAN_LOW="low", FAN_MEDIUM="medium", FAN_HIGH="high")
    _sub("homeassistant.config_entries", ConfigEntry=_Base)
    _sub("homeassistant.const", ATTR_TEMPERATURE="temperature",
         UnitOfTemperature=types.SimpleNamespace(CELSIUS="°C"),
         PERCENTAGE="%")
    _sub("homeassistant.core", HomeAssistant=_Base, callback=lambda f: f)
    _sub("homeassistant.helpers")
    _sub("homeassistant.helpers.device_registry", DeviceInfo=dict)
    _sub("homeassistant.helpers.entity_platform", AddEntitiesCallback=_Base)
    class _CoordEntity:
        def __init__(self, *a, **k):
            pass
    _sub("homeassistant.helpers.update_coordinator", CoordinatorEntity=_CoordEntity)


def _load_modules():
    _stub_ha()
    pkg = types.ModuleType("lixiang_auto")
    pkg.__path__ = [str(_INTEG)]
    sys.modules.setdefault("lixiang_auto", pkg)
    for name in ("lixiang_auto.li_api", "lixiang_auto.const", "lixiang_auto.gate",
                 "lixiang_auto.entity_helper", "lixiang_auto.device"):
        if name not in sys.modules:
            spec = importlib.util.spec_from_file_location(
                name, _INTEG / (name.split(".")[-1] + ".py"))
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod
            spec.loader.exec_module(mod)
    spec = importlib.util.spec_from_file_location("lixiang_auto.climate", _INTEG / "climate.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["lixiang_auto.climate"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def climate():
    return _load_modules()


def _make(climate, api, ac_on="0", ts="2026-12-23T10:00:00"):
    ent = object.__new__(climate.LiCarClimate)
    ent._api = api
    async def _exec(fn, *args):
        return fn(*args)
    ent.hass = types.SimpleNamespace(async_add_executor_job=_exec)
    ent.coordinator = types.SimpleNamespace(
        data={"vss": {climate.KEY_AC_ON: {"value": ac_on, "ts": ts}}},
        last_update_success=True,
        async_request_refresh=MagicMock(),
    )
    async def _refresh():
        ent.coordinator.data = {"vss": {climate.KEY_AC_ON: {"value": "1", "ts": "2026-12-23T10:00:10"}}}
    ent.coordinator.async_request_refresh = MagicMock(side_effect=_refresh)
    ent.async_write_ha_state = MagicMock()
    ent._last_result = None
    return ent


def test_uses_limesh_ac_public_method(climate):
    api = types.SimpleNamespace(mesh_enabled=True, mesh_all_commands=lambda: True)
    assert climate.LiCarClimate._uses_limesh_ac(types.SimpleNamespace(_api=api)) is True
    api2 = types.SimpleNamespace(mesh_enabled=False, mesh_all_commands=lambda: True)
    assert climate.LiCarClimate._uses_limesh_ac(types.SimpleNamespace(_api=api2)) is False
    api3 = types.SimpleNamespace(mesh_enabled=True, mesh_all_commands=lambda: False)
    assert climate.LiCarClimate._uses_limesh_ac(types.SimpleNamespace(_api=api3)) is False


def test_submitted_unknown_confirms_by_readback(climate):
    """err.submitted=True + 回读状态翻到 ON 且 ts 变新 → 视为成功（不再抛错）。"""
    li = sys.modules["lixiang_auto.li_api"]
    err = li.LiCommandError("LiMesh 执行结果未知", submitted=True)
    api = types.SimpleNamespace(send_command=MagicMock(side_effect=err))
    ent = _make(climate, api, ac_on="0")

    async def _run():
        await ent._dispatch({"acCtrlValue": "ON", "acCtrlType": "frtACAUTOSw",
                             "acCountdownTimer": 30, "acCtrlTemp": 22})

    asyncio.run(_run())
    assert ent._last_result == {"ok": True, "msg": "车辆状态回读已确认"}
    ent.coordinator.async_request_refresh.assert_called_once()


def test_not_sent_does_not_confirm(climate):
    """submitted=False（未发送）→ 不尝试回读确认，直接抛错。"""
    li = sys.modules["lixiang_auto.li_api"]
    err = li.LiCommandError("LiMesh 未发送", submitted=False)
    api = types.SimpleNamespace(send_command=MagicMock(side_effect=err))
    ent = _make(climate, api, ac_on="0")

    async def _run():
        await ent._dispatch({"acCtrlValue": "ON", "acCtrlType": "frtACAUTOSw"})

    with pytest.raises(li.LiCommandError):
        asyncio.run(_run())
    ent.coordinator.async_request_refresh.assert_not_called()


def test_confirm_requires_opposite_before_state(climate):
    """发前状态已是目标（ON→ON）或未知（None）→ 不确认（防把原有状态误判成功）。"""
    ent = _make(climate, types.SimpleNamespace())
    assert asyncio.run(ent._confirm_ac_switch((True, "2026-12-23T10:00:00"), True)) is False
    assert asyncio.run(ent._confirm_ac_switch((None, ""), True)) is False
    assert asyncio.run(ent._confirm_ac_switch((False, ""), True)) is False
