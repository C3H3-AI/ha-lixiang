"""Charging-only tests with a synthetic session and VSS feed."""

import asyncio
import json
from importlib import import_module
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, AsyncMock
import sys
import time

import pytest
from limesh import client, relay


@pytest.fixture
def limit(monkeypatch):
    pkg = ModuleType("fake_charge")
    pkg.__path__ = [
        str(Path(__file__).resolve().parents[1] / "custom_components" / "lixiang_auto")
    ]
    monkeypatch.setitem(sys.modules, pkg.__name__, pkg)
    monkeypatch.setitem(
        sys.modules,
        "homeassistant.exceptions",
        SimpleNamespace(HomeAssistantError=RuntimeError),
    )
    return import_module("fake_charge.charge_limit")


def ability():
    return SimpleNamespace(
        version_info=lambda key: (
            {"isSupport": True, "appVersion": "5.2.0"}
            if key == "chargingJobVersion"
            else {}
        )
    )


@pytest.mark.parametrize(
    "ota,expected",
    [("5.1.9", False), ("5.2.0", True), ("5.10.0-test", True), ("", True)],
)
def test_version(limit, ota, expected):
    vss = {"ota_version": {"value": ota}}
    assert limit.supports_charge_job(ability(), vss) is expected
    assert not limit.supports_charge_job(None, vss)


def entity(values):
    api = MagicMock(mesh_enabled=True)
    path = "Vehicle.Powertrain.ChargingPile.ChargingLimit"
    api.poll.side_effect = [{"vss": {path: {"value": v}}} for v in values]
    api._mesh_command.return_value = {"ok": False, "status": "unconfirmed"}
    coord = MagicMock(data={"vss": {}})

    async def run(fn, *args):
        return fn(*args)

    return SimpleNamespace(
        hass=SimpleNamespace(async_add_executor_job=run),
        coordinator=coord,
        _ability=ability(),
        _api=api,
        _cmd_key="remote_charge_control",
        _data_builder=lambda value: {"chargingLimit": str(value)},
        async_write_ha_state=MagicMock(),
    )


@pytest.mark.parametrize("initial,target", [(100, 99), (99, 100)])
def test_readback(limit, monkeypatch, initial, target):
    e = entity([initial, initial, target])
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    asyncio.run(limit.set_limit(e, target))
    assert e._last_result["status"] == "confirmed"
    assert e._optimistic_value is None
    e._api._mesh_command.assert_called_once()
    assert e._api.poll.call_count == 3


def test_same_or_invalid(limit):
    e = entity([100])
    asyncio.run(limit.set_limit(e, 100))
    assert e._last_result["status"] == "already_set"
    with pytest.raises(RuntimeError):
        asyncio.run(limit.set_limit(e, 99.5))
    e._api._mesh_command.assert_not_called()


def test_rejected(limit):
    e = entity([100])
    error = RuntimeError()
    error.result_code = 119
    e._api._mesh_command.side_effect = error
    with pytest.raises(RuntimeError, match="119"):
        asyncio.run(limit.set_limit(e, 99))
    e._api._mesh_command.assert_called_once()
    assert e._optimistic_value is None


def test_timeout(limit, monkeypatch):
    e = entity([100, 100])
    monkeypatch.setattr(asyncio, "sleep", AsyncMock(side_effect=TimeoutError))
    with pytest.raises(RuntimeError, match="30"):
        asyncio.run(limit.set_limit(e, 99))
    assert e._last_result["status"] == "unconfirmed"
    e._api._mesh_command.assert_called_once()


@pytest.mark.parametrize(
    "history,valid",
    [
        (["SYNC"], True),
        ([[["_meta_", []], 1, "a", "b"], "SYNC"], True),
        (
            [
                [["_meta_", []], 1, "a", "b", "extra", None],
                [
                    ["_jobList_", ["old", ["done", None, "{}"]]],
                    2,
                    "a",
                    "b",
                    "extra",
                    None,
                ],
                "SYNC",
            ],
            True,
        ),
        (
            [
                [
                    ["_jobList_", ["old", ["create", "!!!!!1s2", {"cmdKey": "x"}]]],
                    1791074665873.0,
                    "veh.demo",
                    "clo-demo",
                    "",
                    None,
                ],
            ],
            True,
        ),
        ([[1, 2, 3, 4, 5, 6], "SYNC"], False),
        ([[1, 2, 3, 4, 5, 6]], False),
        ([], False),
        (["SYNC", "bad"], False),
    ],
)
def test_charging_history(history, valid):
    r = relay.Relay(MagicMock(), time.monotonic() + 2)
    r.connect = r.send = r.recv = MagicMock()
    r.receive = MagicMock(
        side_effect=[
            ["peer", {}, None, None, None, "remote"],
            [],
            ["first"],
            ["second"],
        ]
    )
    r.pull = MagicMock(return_value=history)
    args = (
        {"terminal": "mob", "app_device_id": "demo", "account_id": "1"},
        "demo",
        "fixture",
    )
    if valid:
        assert r.sync(*args, charge_limit=True) == "second"
        assert r.src.endswith(".ChargingSerivce.vehCtlJobList")
        assert r.dst.endswith(".metaJobService.remoteChargingControl")
    else:
        with pytest.raises(ValueError):
            r.sync(*args, charge_limit=True)


def test_route_waits_full_timeout(tmp_path, monkeypatch):
    """The route channels must not cut the caller timeout down to 8 seconds."""
    from contextlib import contextmanager

    path = tmp_path / "entry.json"
    path.write_text("{}")
    control = client.MeshControl(path, "demo")
    seen = {}
    stream = MagicMock()
    stream.src = "test"
    stream.node = "node"
    stream.pull.side_effect = TimeoutError("end")

    @contextmanager
    def channel(deadline, auth, token, charging, route, check):
        seen["deadline"] = deadline
        stream.deadline = deadline
        yield stream, "pending"

    monkeypatch.setattr(control, "_channel", channel)
    monkeypatch.setattr(client, "load_credentials", lambda *_: {})
    monkeypatch.setattr(client, "vss_token", lambda *_: "fake")
    monkeypatch.setattr(client, "create_job", lambda *_: ("job", ["update"]))

    result = control.execute(
        "sentinelModeSetting", {"sentinelSwitch": 0}, True, 40, lambda: None
    )
    assert result == {"ok": False, "status": "unconfirmed"}
    assert stream.deadline == seen["deadline"]


def test_limit_scope():
    key = "remote_charge_control"
    data = {"controlType": "1", "chargingLimit": "99", "statusControlRequest": 255}
    assert client.is_limit(key, data)
    assert not client.is_limit(key, {"controlType": "3"})
    assert not client.is_limit("other", data)
    cred = {"key": MagicMock(), "csn": "fake", "uid": "test"}
    cred["key"].sign.return_value = b"dummy"
    _, update = client.create_job(cred, key, data, "test", "unit")
    job = update[0][1][1][2]
    assert job["timestamp"] == update[1]
    assert job["expiresIn"] == 40
    assert job["expireAt"] == update[1] + 40000
    assert job["cmdData"] == data


@pytest.mark.parametrize("known", [False, True])
def test_submission_error_redaction(limit, known):
    e = entity([100])
    reason = "充电上限通道同步失败，未发送" if known else "opaque-sensitive-detail"
    e._api._mesh_command.side_effect = RuntimeError(reason)
    with pytest.raises(RuntimeError) as exc:
        asyncio.run(limit.set_limit(e, 99))
    assert ("未发送" in str(exc.value)) == known
    assert "opaque-sensitive-detail" not in str(exc.value) + str(e._last_result)
    e._api._mesh_command.assert_called_once()


@pytest.mark.parametrize(
    "key,target,route",
    [
        ("scheduled_charge_start", "22:30", "charging"),
        ("scheduled_charge_end", "07:30", "charging"),
        ("scheduled_charge_switch", "1", "charging"),
        ("charge_order_mode", "2", "charging"),
        ("battery_insulation", "1", "charging"),
        ("sentry_switch", "1", "sentinelModeSetting"),
        ("svm_filekey", None, "mobileVehSvm"),
    ],
)
def test_mobile_settings(limit, key, target, route):
    m = import_module("fake_charge.mesh_settings")
    e = entity([])
    e.coordinator._entry.entry_id = "demo"
    e.hass.data = {m.DOMAIN: {"demo": {"ability": ability()}}}
    state = {
        m.START: "23:00",
        m.END: "07:00",
        m.MODE: 0,
        m.SWITCH: False,
        "battery_insulation": False,
        "sentry_switch": '{"sentinelSwitch":0}',
        m.PHOTO: "old",
    }

    def poll(paths):
        return {"vss": {m.SIGNALS[k].path: {"value": v} for k, v in state.items()}}

    def send(cmd, data, *args):
        assert client.extra_route(cmd, data) == route
        assert not client.is_limit(cmd, data)
        if key in m.SCHEDULE:
            assert data["OrderChargingMode"] == ("2" if key == m.MODE else "0")
            assert data["OrderChargingSwitch"] == ("1" if key == m.SWITCH else "0")
            assert data["reserveStartTime"] == (target if key == m.START else "23:00")
            assert data["NewReserveFinishTime"] == (target if key == m.END else "07:00")
        state[key] = (
            {"sentinelSwitch": 1} if key == "sentry_switch" else target or "new"
        )
        return {"ok": False}

    e._api.poll.side_effect = poll
    e._api._mesh_command.side_effect = send
    asyncio.run(m.apply_setting(e, key, target))
    assert e._last_result["status"] == "confirmed"
    e._api._mesh_command.assert_called_once()


def test_mobile_settings_queue(limit, monkeypatch):
    """A second setting waits for the first confirmation window instead of erroring."""
    m = import_module("fake_charge.mesh_settings")
    e = entity([])
    order = []
    release = asyncio.Event()

    async def slow_apply(entity, key, target):
        order.append(("start", target))
        if target == "first":
            await release.wait()
        order.append(("end", target))

    monkeypatch.setattr(m, "_apply", slow_apply)

    async def runner():
        first = asyncio.create_task(m.apply_setting(e, "scheduled_charge_start", "first"))
        await asyncio.sleep(0)
        second = asyncio.create_task(m.apply_setting(e, "scheduled_charge_mode", "second"))
        await asyncio.sleep(0.01)
        # The second request remains queued; it is not rejected or run concurrently.
        assert order == [("start", "first")]
        release.set()
        await asyncio.gather(first, second)
        return order

    assert asyncio.run(runner()) == [
        ("start", "first"),
        ("end", "first"),
        ("start", "second"),
        ("end", "second"),
    ]


def test_mobile_settings_queue_limit(limit, monkeypatch):
    """Three outstanding settings are allowed; the fourth is rejected until one drains."""
    m = import_module("fake_charge.mesh_settings")
    e = entity([])
    started = []
    release = asyncio.Event()

    async def slow_apply(entity, key, target):
        started.append(target)
        if target != "fourth":
            await release.wait()

    monkeypatch.setattr(m, "_apply", slow_apply)

    async def runner():
        tasks = [
            asyncio.create_task(
                m.apply_setting(e, "scheduled_charge_start", target)
            )
            for target in ("first", "second", "third")
        ]
        await asyncio.sleep(0.01)
        assert m.MOBILE_SETTING_QUEUE_LIMIT == 3
        with pytest.raises(RuntimeError, match="上限 3"):
            await m.apply_setting(e, "scheduled_charge_mode", "fourth")
        assert e.coordinator._mobile_setting_queue_depth == 3
        assert started == ["first"]

        release.set()
        await asyncio.gather(*tasks)
        assert e.coordinator._mobile_setting_queue_depth == 0
        await m.apply_setting(e, "scheduled_charge_mode", "fourth")
        assert started == ["first", "second", "third", "fourth"]

    asyncio.run(runner())


def test_slots(limit):
    import json

    m = import_module("fake_charge.mesh_settings")
    state = {m.START: "23:00", m.END: "07:00", m.MODE: "2", m.SWITCH: "1"}
    slots = [
        dict(StartTime="23:00", FinishTime="07:00", ReserveStatue="1"),
        dict(StartTime="12:00", FinishTime="14:00", ReserveStatue="1"),
    ]
    _, data = m.command(
        m.START, "22:00", state, {"reserveTimeStatue": json.dumps(slots)}
    )
    result = json.loads(data["reserveTimeStatue"])
    assert result[1] == slots[1] and result[0]["StartTime"] == "22:00"
    with pytest.raises(RuntimeError):
        m.command(m.START, "22:00", {}, {})


def test_wrapped_empty_slots(limit):
    """Observed VSS value is '{"data":"[]"}' (a JSON string inside a wrapper)."""
    m = import_module("fake_charge.mesh_settings")
    state = {m.START: "23:15", m.END: "07:00", m.MODE: "1", m.SWITCH: "0"}
    extra = {
        "reserveTimeStatue": '{"data":"[]"}',
        "reserveStartTime2026": "23:15",
        "NewReserveFinishTime2026": "07:00",
    }
    _, data = m.command(m.MODE, "2", state, extra)
    assert data["OrderChargingMode"] == "2"
    assert data["OrderChargingSwitch"] == "0"
    assert data["reserveStartTime"] == "23:15"
    assert data["NewReserveFinishTime"] == "07:00"
    assert data["reserveStartTime2026"] == "23:15"
    assert data["NewReserveFinishTime2026"] == "07:00"
    assert data["reserveTimeStatue"] is None
    assert data["isContinue"] == 0


def test_wrapped_nonempty_slots_preserved(limit):
    m = import_module("fake_charge.mesh_settings")
    state = {m.START: "23:00", m.END: "07:00", m.MODE: "2", m.SWITCH: "1"}
    slots = [
        dict(StartTime="23:00", FinishTime="07:00", ReserveStatue="1"),
        dict(StartTime="12:00", FinishTime="14:00", ReserveStatue="0"),
    ]
    extra = {"reserveTimeStatue": json.dumps({"data": json.dumps(slots)})}
    _, data = m.command(m.START, "22:00", state, extra)
    result = json.loads(data["reserveTimeStatue"])
    assert result[1] == slots[1]
    assert result[0]["StartTime"] == "22:00"


@pytest.mark.parametrize(
    "route,source,dest",
    [
        ("charging", "ChargingSerivce.vehCtlJobList", "remoteChargingControl"),
        ("mobileVehSvm", "jobService.mobileVehSvm", "mobileVehSvm"),
        (
            "sentinelModeSetting",
            "metaJobService.sentinelModeSetting",
            "sentinelModeSetting",
        ),
        ("sceneModeCtrl", "metaJobService.sceneModeCtrl", "sceneModeCtrl"),
    ],
)
def test_mobile_routes(route, source, dest):
    r = relay.Relay(MagicMock(), time.monotonic() + 2)
    r.connect = r.send = r.recv = MagicMock()
    r.receive = MagicMock(
        side_effect=[
            ["peer", {}, None, None, None, "remote"],
            [],
            ["first"],
            ["second"],
        ]
    )
    r.pull = MagicMock(return_value=["SYNC"])
    r.sync(
        {"terminal": "mob", "app_device_id": "demo", "account_id": "1"},
        "demo",
        "fixture",
        route=route,
    )
    assert r.src.endswith("." + source)
    assert r.dst.endswith(".metaJobService." + dest)


def test_charge_start_stop_route():
    # X 系开始/停止充电：remote_charge_control + controlType=0 + statusControlRequest
    # → 与上限/保温/预约同走 charging 路由（destParams 为 remoteChargingControl）。
    assert client.extra_route(
        "remote_charge_control",
        {"controlType": "0", "statusControlRequest": "1"},
    ) == "charging"
    assert client.extra_route(
        "remote_charge_control",
        {"controlType": "0", "statusControlRequest": "0"},
    ) == "charging"
    # 没有 statusControlRequest 时不算启停（保持原样）
    assert client.extra_route(
        "remote_charge_control", {"controlType": "0"}) is None
    # 已限定的 charging 路由类型保持不变
    assert client.is_limit(
        "remote_charge_control",
        {"controlType": "1", "chargingLimit": "90"},
    ) is True


def test_scene_mode_route():
    # 场景模式：open/quit/quit_lock + sceneMode → sceneModeCtrl（metaJobService）
    for key in ("open", "quit", "quit_lock"):
        assert client.extra_route(
            key, {"timestamp": 1, "sceneMode": "3"}) == "sceneModeCtrl"
    assert client.extra_route("open", {"timestamp": 1}) is None
    assert client.extra_route("open", {}) is None
