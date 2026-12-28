import asyncio
import sys
from enum import IntFlag
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from .test_charge_readonly import _FakeCoordinator, _FakeHass, _load, mods
from .test_hmi_platform_mesh import _api


@pytest.fixture
def fan(mods, monkeypatch):
    class Feature(IntFlag):
        SET_SPEED = 1
        PRESET_MODE = 8
        TURN_OFF = 16
        TURN_ON = 32

    monkeypatch.setitem(sys.modules, "homeassistant.components.fan", SimpleNamespace(
        FanEntity=type("Fan", (), {"async_write_ha_state": lambda self: None}),
        FanEntityFeature=Feature,
    ))
    return _load("fan")


@pytest.mark.parametrize(("platform", "ota", "minimum", "expected"), [
    ("1", "9.1.9", "", False),
    ("1", "9.2.0", "", True),
    ("1", '"9.2.0-production"', "", True),
    ("1", "", "", False),
    ("6", "9.2.0", "", False),
    ("6", "9.2.0", "9.2.1", False),
    ("6", "9.2.1", "9.2.1", True),
    ("", "9.2.1", "9.2.1", False),
])
def test_capability(mods, platform, ota, minimum, expected):
    from lixiang_auto.vehicle_ability import VehicleAbility
    from lixiang_auto.wheel_heat import supports_wheel_heat_levels

    ability = VehicleAbility(None)
    ability._cfg = {"temp": {"config": [{"key": "strgWhlHeatSw", "levelSupportVersion": minimum}]}}
    coordinator = _FakeCoordinator({"ota_version": {"value": ota}})
    assert supports_wheel_heat_levels(coordinator, SimpleNamespace(_hmi_platform=lambda: platform), ability) is expected


def test_three_levels_and_off(mods, fan):
    api = _api(mods["li_api"], "1", True)
    coordinator = _FakeCoordinator({"wheel_heat": {"value": "0"}})
    coordinator.async_request_refresh = AsyncMock()
    entity = fan.LiCarSeatFan(coordinator, api, None, "TESTVIN",
                             "wheel_heat", "方向盘加热", "mdi:steering", "wheel_heat", "strgWhlHeatSwV2")
    entity.hass = _FakeHass()
    for level, percent in enumerate((0, 33, 66, 100)):
        coordinator.data["vss"]["wheel_heat"]["value"] = str(level)
        entity._optimistic_level = None
        assert entity.percentage == percent
        asyncio.run(entity.async_set_percentage(percent))
        args = api._mesh_command.call_args.args
        assert args[0] == "remoteVehACSmartControl"
        assert args[1]["acCtrlType"] == "strgWhlHeatSwV2"
        assert args[1]["acCtrlValue"] == ("OFF" if level == 0 else f"LEVEL{level}")
    api.send_command_raw.assert_not_called()
    assert coordinator.async_request_refresh.await_count == 4


def test_entity_registration_is_exclusive(mods, fan, monkeypatch):
    api = _api(mods["li_api"], "1", True)
    for ota, levels in (("9.1.9", False), ("9.2.0", True)):
        coordinator = _FakeCoordinator({"ota_version": {"value": ota}, "wheel_heat": {"value": 0}})
        entry = SimpleNamespace(entry_id="entry", data={})
        state = {"coordinator": coordinator, "li_api": api}
        hass = SimpleNamespace(data={"lixiang_auto": {"entry": state}})
        for module in (mods["switch"], mods["select"], fan):
            monkeypatch.setattr(module, "build_device_info", MagicMock())
        monkeypatch.setattr(mods["switch"], "_purge_legacy_task_switches", AsyncMock())
        switches = []
        selects = []
        fans = []
        asyncio.run(mods["switch"].async_setup_entry(hass, entry, switches.extend))
        asyncio.run(mods["select"].async_setup_entry(hass, entry, selects.extend))
        asyncio.run(fan.async_setup_entry(hass, entry, fans.extend))
        assert any(entity._state_key == "wheel_heat" for entity in switches) is not levels
        assert any(entity._state_key == "wheel_heat" for entity in fans) is levels
        assert all(not entity._attr_unique_id.endswith("_sel_wheel_heat") for entity in selects)
