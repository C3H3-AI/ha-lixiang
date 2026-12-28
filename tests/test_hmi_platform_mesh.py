"""hmi_platform == "1"（8797 平台）全走 LiMesh 的分流测试。

★ 2026-12-22 用户实测：8797 平台（hmi_platform == "1"）HTTP cmd/send
对所有车控都回 2001 → 启用 LiMesh 后必须【全部】走 LiMesh，
不能按 _JOB_CHANNEL_COMMANDS 只让 JOB 类走。
"""
from __future__ import annotations

import importlib.util
import asyncio
import json
import sys
import types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

_INTEG = Path(__file__).resolve().parent.parent / "custom_components" / "lixiang_auto"


def _install_ha_stubs() -> None:
    ha = types.ModuleType("homeassistant")
    sys.modules["homeassistant"] = ha

    def _sub(name: str, **attrs):
        m = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(m, k, v)
        sys.modules[name] = m
        return m

    class _Base:
        def __init__(self, *a, **k):
            pass

    _sub("homeassistant.core", HomeAssistant=_Base, callback=lambda f: f)
    _sub("homeassistant.const", PERCENTAGE="%", UnitOfTemperature=types.SimpleNamespace())
    _sub("homeassistant.config_entries", ConfigEntry=_Base)
    _sub("homeassistant.exceptions", HomeAssistantError=Exception)
    for extra in ("homeassistant.helpers", "homeassistant.util", "homeassistant.util.dt"):
        _sub(extra)
    _sub("homeassistant.helpers.device_registry", DeviceInfo=_Base, async_get=lambda *a, **k: None)
    _sub("homeassistant.helpers.entity_platform", AddEntitiesCallback=_Base)
    _sub("homeassistant.helpers.update_coordinator", CoordinatorEntity=_Base,
         CoordinatorUpdateFailed=Exception)
    _sub("homeassistant.helpers.entity", Entity=_Base)
    _sub("homeassistant.components.number", NumberEntity=_Base,
         NumberDeviceClass=types.SimpleNamespace(TEMPERATURE="TEMPERATURE"),
         NumberMode=types.SimpleNamespace(BOX="BOX"))
    _sub("homeassistant.components.select", SelectEntity=_Base)
    _sub("homeassistant.components.switch", SwitchEntity=_Base)
    _sub("homeassistant.components.time", TimeEntity=_Base)


def _load_li_api():
    _install_ha_stubs()
    pkg = types.ModuleType("lixiang_auto")
    pkg.__path__ = [str(_INTEG)]
    sys.modules["lixiang_auto"] = pkg
    spec = importlib.util.spec_from_file_location("lixiang_auto.li_api", _INTEG / "li_api.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["lixiang_auto.li_api"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def li_api():
    return _load_li_api()


def _api(li_api, hmi_platform: str | None, mesh_enabled: bool):
    class _Api(li_api.LiApiClient):
        @property
        def mesh_enabled(self):
            return mesh_enabled

    api = object.__new__(_Api)
    api._guard = MagicMock()
    api._guard.snapshot.return_value = "ticket"
    api._mesh_command = MagicMock(return_value={"ok": True})
    api.send_command_raw = MagicMock(return_value={"requestId": "rid", "pushState": 5, "resultCode": 0})
    api.wakeup = MagicMock()
    api._use_send_command_channel = MagicMock(return_value=False)
    api._mesh_closed = False
    api._vin = "TESTVIN"
    api._ability = None
    api._last_vss = {}
    if hmi_platform is not None:
        api._last_vss["hu_diag"] = {"value": json.dumps({"hmi_platform": hmi_platform})}
    return api


def test_hmi_platform_1_all_mesh(li_api):
    """8797（hmi_platform=="1"）+ 启用 LiMesh → 非 JOB 命令（锁车）也走 LiMesh。"""
    api = _api(li_api, "1", True)
    api.send_command("remoteVehLockControl", {"lockSw": "1"})
    api._mesh_command.assert_called_once()
    api.send_command_raw.assert_not_called()


def test_hmi_platform_6_only_job_mesh(li_api):
    """L6（hmi_platform=="6"）→ 非 JOB 命令仍走 HTTP（原有行为）。"""
    api = _api(li_api, "6", True)
    try:
        api.send_command("remoteVehLockControl", {"lockSw": "1"})
    except Exception:  # noqa: BLE001 — HTTP 后续依赖未初始化，只关心是否走 mesh
        pass
    api._mesh_command.assert_not_called()
    api.send_command_raw.assert_called_once()


def test_hmi_platform_1_mesh_off_prompt(li_api):
    """8797（hmi_platform=="1"）但未启用 LiMesh → 明确提示（不发 HTTP 2001）。"""
    api = _api(li_api, "1", False)
    with pytest.raises(li_api.LiChannelNotSupported) as ei:
        api.send_command("remoteVehLockControl", {"lockSw": "1"})
    assert li_api.HMI_PLATFORM_1_NOTICE in str(ei.value)
    assert "LiMesh" in str(ei.value) and "2001" in str(ei.value)
    api._mesh_command.assert_not_called()
    api.send_command_raw.assert_not_called()


def test_job_command_notice_mentions_limesh(li_api):
    """JOB 命令未启用 LiMesh → 提示引导启用 LiMesh（而非「当前版本不支持」）。"""
    with pytest.raises(li_api.LiChannelNotSupported) as ei:
        li_api.ensure_job_channel_supported("sentinelModeSetting")
    msg = str(ei.value)
    assert "LiMesh" in msg and "LiNdn" in msg and "不支持" in msg
    assert "LiMesh" in li_api.JOB_CHANNEL_NOTICE


def test_hmi_platform_detection(li_api):
    assert _api(li_api, None, True)._hmi_platform() == ""
    assert _api(li_api, "6", True)._hmi_platform() == "6"
    assert _api(li_api, "1", True)._hmi_platform() == "1"
    assert _api(li_api, "1", True)._mesh_all_commands() is True
    assert _api(li_api, "6", True)._mesh_all_commands() is False


@pytest.fixture
def coordinator_cls(li_api, monkeypatch):
    class Coordinator:
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, hass, *args, **kwargs):
            self.hass = hass
            self.data = None

    ha = sys.modules["homeassistant.helpers.update_coordinator"]
    monkeypatch.setattr(ha, "DataUpdateCoordinator", Coordinator, raising=False)
    monkeypatch.setattr(ha, "UpdateFailed", Exception, raising=False)
    monkeypatch.setattr(sys.modules["homeassistant.exceptions"], "ConfigEntryAuthFailed",
                        type("AuthFailed", (Exception,), {}), raising=False)
    spec = importlib.util.spec_from_file_location(
        "lixiang_auto.coordinator", _INTEG / "coordinator.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.LiCarCoordinator


def _polling_client(li_api, coordinator_cls, enabled=True):
    api = _api(li_api, None, enabled)

    async def execute(fn, *args):
        return fn(*args)

    coordinator = coordinator_cls(types.SimpleNamespace(async_add_executor_job=execute),
                                  types.SimpleNamespace(update=AsyncMock(return_value={})), api)
    coordinator._owner_only_skip = AsyncMock(return_value=True)
    coordinator._async_online = AsyncMock(return_value=True)
    return api, coordinator


def _refresh(api, coordinator, hpcm):
    path = "Vehicle.HU.Diag.Hpcm"
    api.poll = lambda paths: {"vss": {path: {"value": hpcm}}
                              if path in paths and hpcm is not None else {}}
    coordinator.data = asyncio.run(coordinator._async_update_data())


@pytest.mark.parametrize("platform", ["1", 1, "6", "0", None])
def test_poll_to_command(li_api, coordinator_cls, platform):
    api, coordinator = _polling_client(li_api, coordinator_cls)
    _refresh(api, coordinator, json.dumps({"hmi_platform": platform}) if platform is not None else None)
    assert api._hmi_platform() == (str(platform) if platform is not None else "")
    for key in ("remoteVehLockControl", "remoteVehACSmartControl", "sentinelModeSetting"):
        api.send_command(key, {}, poll=False)
        mesh = str(platform) == "1" or key == "sentinelModeSetting"
        assert api._mesh_command.call_count == int(mesh)
        assert api.send_command_raw.call_count == int(not mesh)
        api._mesh_command.reset_mock()
        api.send_command_raw.reset_mock()


def test_incomplete_poll_retains_platform_only(li_api, coordinator_cls):
    api, coordinator = _polling_client(li_api, coordinator_cls)
    _refresh(api, coordinator, {"hmi_platform": "1"})
    for incomplete in (None, "invalid", "{}", {"other": "6"}):
        _refresh(api, coordinator, incomplete)
        assert api._last_vss == coordinator.data["vss"]
        assert api._mesh_all_commands()
    _refresh(api, coordinator, {"hmi_platform": "6"})
    assert api._hmi_platform() == "6"
    assert not api._mesh_all_commands()


def test_poll_mesh_disabled(li_api, coordinator_cls):
    api, coordinator = _polling_client(li_api, coordinator_cls, False)
    _refresh(api, coordinator, {"hmi_platform": "1"})
    with pytest.raises(li_api.LiChannelNotSupported):
        api.send_command("remoteVehLockControl", {}, poll=False)
    api.send_command_raw.assert_not_called()
    api._mesh_command.assert_not_called()


def test_offline_keeps_last_platform(li_api, coordinator_cls):
    api, coordinator = _polling_client(li_api, coordinator_cls)
    _refresh(api, coordinator, {"hmi_platform": "1"})
    coordinator._async_online.return_value = False
    _refresh(api, coordinator, None)
    api.send_command("remoteVehACSmartControl", {}, poll=False)
    api._mesh_command.assert_called_once()
    api.send_command_raw.assert_not_called()


def test_m_series_priority_after_poll(li_api, coordinator_cls):
    api, coordinator = _polling_client(li_api, coordinator_cls)
    _refresh(api, coordinator, {"hmi_platform": "1"})
    api._use_send_command_channel.return_value = True
    api._send_command_via_rvc = MagicMock()
    api.send_command("sentinelModeSetting", {}, poll=False)
    api._send_command_via_rvc.assert_called_once()
    api._mesh_command.assert_not_called()
    api.send_command_raw.assert_not_called()


# ---------------------------------------------------------------------------
# 2026-12-23 复核改动（#178 合并后自己修）
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expect", [
    ("6", "6"), (6, "6"), ("1", "1"), (" 6 ", "6"),
    ("6.0", "6"), (1.0, "1"), ("", ""), (None, ""), ("abc", ""),
])
def test_platform_from_vss_tolerant(li_api, raw, expect):
    """hmi_platform 解析容错：字符串/数字/"6.0"/带空白；非数字→""。"""
    vss = {"hu_diag": {"value": json.dumps({"hmi_platform": raw})}}
    assert li_api.LiApiClient._platform_from_vss(vss) == expect


def test_mesh_all_commands_public_and_alias(li_api):
    """公开方法 mesh_all_commands 与旧内部名 _mesh_all_commands 一致。"""
    api = _api(li_api, "1", True)
    assert api.mesh_all_commands() is True
    assert api._mesh_all_commands() is True
    api6 = _api(li_api, "6", True)
    assert api6.mesh_all_commands() is False


def test_command_error_submitted_passthrough(li_api):
    """submitted 标志：LiCommandError 默认 None；label_command_error 保留它。"""
    e = li_api.LiCommandError("x")
    assert e.submitted is None
    e2 = li_api.LiCommandError("x", submitted=True)
    assert e2.submitted is True
    labeled = li_api.label_command_error("空调控制", e2)
    assert labeled.submitted is True
    assert "空调控制" in str(labeled)


def test_control_error_submitted_flag():
    """limesh.client.ControlError 记录 submitted（已提交未知 / 未发送）。"""
    from lixiang_auto.limesh import client as C
    assert C.ControlError("x").submitted is None
    assert C.ControlError("x", submitted=False).submitted is False


def test_vss_poll_failure_keeps_previous_vss(li_api, coordinator_cls):
    """X 系 VSS 轮询失败（偶发 401）时保留上一帧 vss，不让实体全变 unavailable。"""
    api, coordinator = _polling_client(li_api, coordinator_cls)
    _refresh(api, coordinator, json.dumps({"hmi_platform": "6"}))
    prev_vss = dict(coordinator.data["vss"])
    # 第一次成功后有数据；现在让 poll 抛错（模拟 401）
    def boom(paths, *a, **k):
        raise li_api.LiApiError("POST /ssp-cloud-vss-service/mobile/vss/get-batch: HTTP 401")
    api.poll = boom
    # mock 的 client.update() 必须每次返回新 dict（默认 return_value={} 是同一个对象，
    # 上一轮写进去的 vss 会残留在里面 → 测不到「保留上一帧」分支）
    async def _fresh_update():
        return {}
    coordinator.client = types.SimpleNamespace(update=_fresh_update)
    data = asyncio.run(coordinator._async_update_data())
    assert data is not None
    assert data.get("vss") == prev_vss
    assert data.get("vss_skipped")
