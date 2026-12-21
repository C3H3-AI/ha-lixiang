"""Synthetic responses only. No Home Assistant, vehicle or account required."""

import asyncio
import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, AsyncMock

import pytest


@pytest.fixture
def probe(monkeypatch):
    pkg = ModuleType("fixture_probe")
    pkg.__path__ = [
        str(Path(__file__).resolve().parents[1] / "custom_components" / "lixiang_auto")
    ]
    monkeypatch.setitem(sys.modules, pkg.__name__, pkg)
    mod = importlib.import_module("fixture_probe.mesh_probe")
    monkeypatch.setattr(mod.socket, "create_connection", MagicMock())
    return mod


def fixture_api():
    return SimpleNamespace(
        _app_type="livis",
        _device_id="device",
        _vin="vehicle",
        _guard=MagicMock(spec=["snapshot", "assert_current"]),
        _cli=None,
        _session_cookies=[dict(name="fixture", value="fake", domain="id.lixiang.com")],
        _xdev="",
    )


@pytest.mark.parametrize(
    "grant,family,expected,expected_family",
    [
        (
            "access_token=private",
            "access_token=private&id_token=private",
            "token_returned",
            "tokens_returned",
        ),
        (
            "error=access_denied",
            "access_token=private",
            "access_denied",
            "missing_id_token",
        ),
        ("error=login_required", "", "login_required", "not_checked"),
        ("error=private", "", "oauth_error", "missing_access_token"),
        (
            "access_token=private&scope=other",
            "error=invalid_scope",
            "partial_scope",
            "invalid_scope",
        ),
    ],
)
def test_diagnosis(probe, monkeypatch, grant, family, expected, expected_family):
    calls = []

    def post(self, url, *, data, allow_redirects, **kw):
        assert not allow_redirects and url == probe.BASE_ID + "/api/auth"
        assert self.cookies.get("fixture") == "fake"
        calls.append(data["response_type"])
        value = grant if len(calls) == 1 else family
        r = MagicMock(
            status_code=302, headers={"location": data["redirect_uri"] + "#" + value}
        )
        r.__enter__.return_value = r
        return r

    monkeypatch.setattr(probe.requests.Session, "post", post)
    report = probe.diagnose(fixture_api())
    assert report["port"] == expected and report["family"] == expected_family
    assert calls == (
        ["token"] if expected_family == "not_checked" else ["token", "id_token token"]
    )
    assert probe.socket.create_connection.call_count == int(
        expected == "token_returned"
    )
    assert not report["command_sent"]
    assert all(
        term not in str(report) for term in ("private", "vehicle", "device", "fixture")
    )


def test_expired(probe, monkeypatch):
    api = fixture_api()
    api._session_cookies[0]["expires"] = 1
    post = MagicMock()
    monkeypatch.setattr(probe.requests.Session, "post", post)
    assert probe.diagnose(api)["session"] == "missing"
    post.assert_not_called()


def test_admin_and_selection(probe, monkeypatch):
    monkeypatch.setitem(
        sys.modules, "voluptuous", SimpleNamespace(Schema=dict, Optional=str)
    )
    monkeypatch.setitem(
        sys.modules,
        "homeassistant.core",
        SimpleNamespace(SupportsResponse=SimpleNamespace(ONLY="only")),
    )
    hass = MagicMock()
    hass.services.has_service.return_value = False
    hass.data = {
        probe.DOMAIN: {"a": {"li_api": fixture_api()}, "b": {"li_api": fixture_api()}}
    }
    hass.auth.async_get_user = AsyncMock(return_value=SimpleNamespace(is_admin=False))
    hass.async_add_executor_job = AsyncMock(return_value={"ok": True})
    probe.register_probe(hass)
    handle = hass.services.async_register.call_args.args[2]
    call = SimpleNamespace(context=SimpleNamespace(user_id="admin"), data={})
    assert asyncio.run(handle(call)) == {"error": "admin_required"}
    hass.auth.async_get_user.return_value.is_admin = True
    assert asyncio.run(handle(call)) == {"error": "select_one_loaded_entry"}
    hass.async_add_executor_job.assert_not_called()
    call.data["entry_id"] = "a"
    assert asyncio.run(handle(call)) == {"ok": True}
    hass.async_add_executor_job.assert_awaited_once_with(
        probe.diagnose, hass.data[probe.DOMAIN]["a"]["li_api"]
    )


def test_probe_uses_discovery_without_leaking_address(probe, monkeypatch):
    api = fixture_api()
    api.mesh_enabled = True
    gateway = MagicMock(source="gns")
    gateway.resolve.return_value = ("fixture.chehejia.com", 12001)
    api._mesh = SimpleNamespace(gateway=gateway)
    monkeypatch.setattr(probe, "_grant", MagicMock(side_effect=["token_returned", "tokens_returned"]))
    report = probe.diagnose(api)
    assert report["gns"] == "gns"
    assert "gns_token_configured" not in report
    assert not report["command_sent"]
    assert all(x not in str(report) for x in ("fixture", "private", "vehicle"))
    gateway.resolve.assert_called_once_with(force=True)
    probe.socket.create_connection.assert_called_once_with(("fixture.chehejia.com", 12001), timeout=4)
