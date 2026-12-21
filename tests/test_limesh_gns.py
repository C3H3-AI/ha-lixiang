"""Synthetic gateway selection and delivery tests. No sockets or accounts."""

import json
from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from limesh import client, gns


FIRST = ("one.chehejia.com", 11026)
SECOND = ("two.chehejia.com", 12001)


def response(endpoint=FIRST):
    host, port = endpoint
    return {
        "code": 0,
        "data": {
            "serviceList": [
                {"serviceName": "other", "serviceInstanceList": []},
                {
                    "serviceName": gns.SERVICE,
                    "serviceInstanceList": [
                        {
                            "addressInfo": [
                                {"host": host, "port": port},
                                {"host": SECOND[0], "port": SECOND[1]},
                            ]
                        },
                        {"addressInfo": [{"host": SECOND[0], "port": SECOND[1]}]},
                    ],
                },
            ]
        },
    }


@pytest.fixture
def gateway(tmp_path):
    api = SimpleNamespace(
        _vin="A" * 17,
        _mesh_closed=False,
        mesh_enabled=True,
        _guard=MagicMock(spec=["snapshot", "assert_current"]),
        get_vehicle_gns=MagicMock(return_value=response()),
    )
    return gns.Gateway(api, tmp_path / "unit.json", api._vin)


def test_discovery_cache_and_change(gateway):
    assert gateway.resolve() == FIRST
    gateway.api.get_vehicle_gns.assert_called_once_with("A" * 17, 5)
    assert gateway.resolve() == FIRST
    assert gateway.api.get_vehicle_gns.call_count == 1
    assert gateway.source == "gns"
    raw = gateway.path.read_text()
    assert gateway.vin not in raw
    assert json.loads(raw)[gateway.key] == response()["data"]
    gateway.api.get_vehicle_gns.return_value = response((FIRST[0], 12000))
    assert gateway.refresh() == (FIRST[0], 12000)
    gateway.api.get_vehicle_gns.return_value = response(SECOND)
    assert gateway.refresh() == SECOND
    gateway.api.get_vehicle_gns.side_effect = TimeoutError("private")
    restored = gns.Gateway(gateway.api, gateway.path.parent / "unit.json", gateway.vin)
    assert restored.resolve() == SECOND
    assert restored.source == "cache"
    gateway.api._vin = "B" * 17
    other = gns.Gateway(
        gateway.api, gateway.path.parent / "unit.json", gateway.api._vin
    )
    assert other.resolve() == gns.DEFAULT_GATEWAY
    assert other.source == "default"


@pytest.mark.parametrize(
    "bad",
    [
        {"code": 401},
        {"code": 0, "data": {"serviceList": []}},
        None,
        response(("127.0.0.1", 80)),
        response(("one.chehejia.com.invalid", 443)),
        response(("user@one.chehejia.com", 443)),
        response((FIRST[0], 0)),
        response((FIRST[0], 65536)),
        response((FIRST[0], True)),
    ],
)
def test_bad_result_does_not_replace_cache(gateway, bad):
    assert gateway.resolve() == FIRST
    previous = gateway.path.read_bytes()
    gateway.api.get_vehicle_gns.return_value = bad
    assert gateway.refresh() == FIRST
    assert gateway.source == "cache"
    assert gateway.path.read_bytes() == previous


def test_disabled_or_stale(gateway):
    gateway.api.mesh_enabled = False
    gateway.refresh()
    gateway.api.mesh_enabled = True
    gateway.api._mesh_closed = True
    gateway.refresh()
    gateway.api.get_vehicle_gns.assert_not_called()
    gateway.api._mesh_closed = False
    gateway.api._guard.assert_current.side_effect = RuntimeError
    assert gateway.refresh() == gns.DEFAULT_GATEWAY
    assert not gateway.path.exists()


def test_read_only_disk(gateway, monkeypatch):
    monkeypatch.setattr(gateway, "_save", MagicMock(side_effect=OSError))
    assert gateway.refresh() == FIRST
    assert gateway.source == "gns"


@pytest.mark.parametrize("failure", ["connect", "sync", "same", "submitted"])
def test_no_replay(gateway, monkeypatch, failure):
    gateway.api.get_vehicle_gns.side_effect = [
        response(),
        response(FIRST if failure == "same" else SECOND),
    ]
    sock = MagicMock()
    connect = MagicMock(return_value=sock)
    if failure in ("connect", "same"):
        connect.side_effect = [OSError(), sock]
    relay = MagicMock()
    if failure == "sync":
        relay.sync.side_effect = [OSError(), "ok"]
    if failure == "submitted":
        relay.message.side_effect = TimeoutError()
    monkeypatch.setattr(client, "open_socket", connect)
    monkeypatch.setattr(client, "Relay", MagicMock(return_value=relay))
    control = client.MeshControl(gateway.path, gateway.vin, gateway)

    def send():
        with control._channel(
            time.monotonic() + 30, {}, "fake", False, None, lambda: None
        ) as (stream, pending):
            stream.message("res", pending, [])

    if failure in ("submitted", "same"):
        with pytest.raises(OSError):
            send()
    else:
        send()
    addresses = [c.args[1] for c in connect.call_args_list]
    assert addresses == ([FIRST, SECOND] if failure in ("connect", "sync") else [FIRST])
    assert relay.message.call_count == int(failure != "same")
    assert gateway.api.get_vehicle_gns.call_count == (
        1 if failure == "submitted" else 2
    )


def test_reuse_per_vehicle(gateway):
    gateway.refresh()
    path = gateway.path.parent / "unit.json"
    gateway.api._vin = "B" * 17
    gateway.api.get_vehicle_gns.return_value = response(SECOND)
    assert gns.Gateway(gateway.api, path, gateway.api._vin).refresh() == SECOND
    gateway.api.get_vehicle_gns.side_effect = OSError()
    for vin, endpoint in [(gateway.vin, FIRST), ("B" * 17, SECOND)]:
        gateway.api._vin = vin
        assert gns.Gateway(gateway.api, path, vin).resolve() == endpoint


def test_refresh_window_and_bad_cache(gateway, monkeypatch):
    clock = MagicMock(return_value=10)
    monkeypatch.setattr(gns.time, "monotonic", clock)
    gateway.path.write_bytes(b"not-json")
    gateway.api.get_vehicle_gns.side_effect = [OSError(), response()]
    assert gateway.resolve() == gns.DEFAULT_GATEWAY
    clock.return_value = 19
    assert gateway.resolve() == gns.DEFAULT_GATEWAY
    clock.return_value = 20
    assert gateway.resolve() == FIRST
    assert gateway.api.get_vehicle_gns.call_count == 2


def test_gns_token_is_not_user_configurable():
    root = Path(__file__).resolve().parents[1] / "custom_components" / "lixiang_auto"
    for name in ("config_flow.py", "strings.json", "translations/en.json", "translations/zh-Hans.json"):
        assert "gns_token" not in (root / name).read_text(encoding="utf-8")
