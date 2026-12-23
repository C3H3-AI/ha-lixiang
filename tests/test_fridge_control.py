import asyncio
import importlib
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from .test_hmi_platform_mesh import _api, li_api


@pytest.fixture
def fridge(li_api, monkeypatch):
    def init(entity, coordinator):
        entity.coordinator = coordinator
        entity.hass = SimpleNamespace(async_add_executor_job=execute)

    async def execute(func, *args):
        return func(*args)

    coordinator_base = sys.modules["homeassistant.helpers.update_coordinator"]
    monkeypatch.setattr(sys.modules["homeassistant.const"].UnitOfTemperature,
                        "CELSIUS", "°C", raising=False)
    monkeypatch.setattr(sys.modules["homeassistant.const"], "ATTR_TEMPERATURE", "temperature", raising=False)
    monkeypatch.setitem(sys.modules, "homeassistant.components.climate", SimpleNamespace(
        ClimateEntity=type("Climate", (), {}),
        ClimateEntityFeature=SimpleNamespace(TARGET_TEMPERATURE=1, TURN_ON=2, TURN_OFF=4, PRESET_MODE=8),
        HVACMode=SimpleNamespace(OFF="off", AUTO="auto"),
    ))
    monkeypatch.setattr(coordinator_base, "CoordinatorEntity", type("Coordinator", (), {"__init__": init}))
    return importlib.import_module("lixiang_auto.fridge")


@pytest.mark.parametrize("platform, mesh", [("1", True), ("6", False)])
def test_fridge_actions(fridge, li_api, platform, mesh):
    api = _api(li_api, platform, True)
    if not mesh:
        api._poll_result = lambda *args: {}
    coordinator = SimpleNamespace(async_request_refresh=AsyncMock(), data={"vss": {
        "hu_diag": {"value": {"hc_car_refrigeratory": "1"}},
        "fridge_status": {"value": 0 if mesh else 1},
        "fridge_mode": {"value": 0 if mesh else 1},
        "fridge_cool_temp": {"value": "4294967290"},
    }})
    assert fridge.fridge_supported({"coordinator": coordinator})
    entity = fridge.FridgeClimate(coordinator, api, None, "TESTVIN")
    assert entity.hvac_mode == "auto"
    assert entity.preset_mode == "冷冻" and entity.target_temperature == -6
    actions = [
        (entity.async_set_hvac_mode, {"hvac_mode": "auto"}, "frgModeState", "ON"),
        (entity.async_set_hvac_mode, {"hvac_mode": "off"}, "frgModeState", "OFF"),
        (entity.async_set_temperature, {"temperature": -3}, "frgClTmp", "-3"),
        (entity.async_set_temperature, {"temperature": 42}, "frgHtTmp", "42"),
    ]
    for name, field, value in [
        ("冷冻", "frgClTmp", "-6"), ("冰沙", "frgClTmp", "-2"),
        ("冷藏", "frgClTmp", "3"), ("药妆", "frgClTmp", "7"),
        ("温奶", "frgHtTmp", "38"), ("热饮", "frgHtTmp", "50"),
    ]:
        actions.append((entity.async_set_preset_mode, {"preset_mode": name}, field, value))
    for action, args, field, value in actions:
        api._mesh_command.reset_mock()
        api.send_command_raw.reset_mock()
        coordinator.async_request_refresh.reset_mock()
        asyncio.run(action(**args))
        call = api._mesh_command if mesh else api.send_command_raw
        other = api.send_command_raw if mesh else api._mesh_command
        assert call.call_args.args[:2] == ("remoteVehFrgControl", {
            "frgCtrlType": field, "frgCtrlValue": value,
        })
        other.assert_not_called()
        coordinator.async_request_refresh.assert_awaited_once()

    coordinator.data["vss"]["fridge_mode"]["value"] = 1 if mesh else 2
    coordinator.data["vss"]["fridge_heat_temp"] = {"value": 9}
    assert entity.target_temperature == 38 and entity.preset_mode == "温奶"
    coordinator.data["vss"]["fridge_cool_temp"] = {"value": 50}
    assert entity.target_temperature == 50 and entity.preset_mode == "热饮"
    assert entity.extra_state_attributes["制冷目标温度"] is None

    api._mesh_command.reset_mock()
    api.send_command_raw.reset_mock()
    for action in (entity.async_set_hvac_mode("heat"), entity.async_set_temperature(temperature=25)):
        with pytest.raises(fridge.HomeAssistantError):
            asyncio.run(action)
    api._mesh_command.assert_not_called()
    api.send_command_raw.assert_not_called()
