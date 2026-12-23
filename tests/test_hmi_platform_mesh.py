"""hmi_platform == "1"（8797 平台）全走 LiMesh 的分流测试。

★ 2026-12-22 用户实测：8797 平台（hmi_platform == "1"）HTTP cmd/send
对所有车控都回 2001 → 启用 LiMesh 后必须【全部】走 LiMesh，
不能按 _JOB_CHANNEL_COMMANDS 只让 JOB 类走。
"""
from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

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
