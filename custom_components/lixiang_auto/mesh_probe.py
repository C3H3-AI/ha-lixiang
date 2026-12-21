"""Non-controlling LiMesh capability check using the current HA session only."""

from __future__ import annotations

import socket
import time
from urllib.parse import parse_qsl, urlsplit

import requests

from .const import DOMAIN
from .limesh.gns import DEFAULT_GATEWAY
from .pake_login import (
    APP_LOGIN_PARAMS,
    APP_VERSION,
    BASE_ID,
    SDK_VERSION,
    LixiangDirectLogin,
)

SERVICE = "probe_limesh_auth"
PORT_AUD = "3WNA2URKRZ6W11qQKo5YJj"
FAMILY_AUD = "33AcCvpP7cria8lXhkgpJS"
FAMILY_SCOPE = "offline_access get initiate cancel delete reject receive sign openid"
ERRORS = {
    "login_required",
    "access_denied",
    "invalid_scope",
    "invalid_client",
    "unauthorized_client",
    "consent_required",
    "interaction_required",
    "invalid_request",
}


def _grant(session, app, device, audience, scope, *, identity=False):
    """Return only an allowlisted status. Never propagate provider content."""
    client, _, redirect = APP_LOGIN_PARAMS[app]
    fields = {
        "prompt": "none",
        "redirect_uri": redirect,
        "scope": scope,
        "response_type": "id_token token" if identity else "token",
        "device_id": device,
        "client_id": client,
        "audience": audience,
    }
    headers = {
        "idaas-data": (
            f"model_name=OpenHarmony;device_id={device};"
            f"app_version={APP_VERSION};client_id={client};"
            f"sdk_version={SDK_VERSION};timestamp={int(time.time() * 1000)}"
        ),
        "origin": "https://account.lixiang.com",
        "referer": "https://account.lixiang.com/",
    }
    try:
        with session.post(
            f"{BASE_ID}/api/auth",
            data=fields,
            headers=headers,
            allow_redirects=False,
            timeout=(4, 8),
        ) as response:
            status = response.status_code
            if status == 429:
                return "rate_limited"
            if status == 401:
                return "login_required"
            if status == 403:
                return "access_denied"
            if status not in (300, 302, 303):
                return f"http_{status}"
            loc = urlsplit(response.headers.get("location", ""))
            params = dict(parse_qsl(loc.query) + parse_qsl(loc.fragment))
            if "error" in params:
                return params["error"] if params["error"] in ERRORS else "oauth_error"
            if loc._replace(query="", fragment="").geturl() != redirect:
                return "unexpected_redirect"
            if not params.get("access_token"):
                return "missing_access_token"
            if identity and not params.get("id_token"):
                return "missing_id_token"
            if params.get("scope") and not set(scope.split()) <= set(
                params["scope"].split()
            ):
                return "partial_scope"
            return "tokens_returned" if identity else "token_returned"
    except requests.RequestException:
        return "network_error"


def diagnose(api):
    report = dict(
        session="missing",
        port="not_checked",
        family="not_checked",
        gateway_tcp="not_checked",
        iot2="not_implemented",
        certificate="not_requested",
        handshake="not_attempted",
        command_sent=False,
    )
    try:
        app, device, vin = api._app_type, api._device_id, api._vin
        if app not in APP_LOGIN_PARAMS or not device or not vin:
            report["session"] = "incomplete_entry"
            return report
        ticket = api._guard.snapshot()
        cookies = (
            api._cli.export_session_cookies()
            if api._cli is not None
            else list(api._session_cookies or [])
        )
        # Reuse a copy. No automatic login, token refresh, fallback or persistence.
        cli = LixiangDirectLogin(
            device_id=api._xdev or device, debug=False, app_type=app
        )
        with cli._sess as session:
            if not cli.import_session_cookies(cookies):
                return report
            report["session"] = "cookies_loaded"
            api._guard.assert_current(ticket)
            report["port"] = _grant(
                session, app, device, PORT_AUD, f"create_port_stream:{vin}"
            )
            if report["port"] in (
                "login_required",
                "rate_limited",
                "network_error",
                "http_500",
                "http_503",
            ):
                return report
            api._guard.assert_current(ticket)
            report["family"] = _grant(
                session, app, device, FAMILY_AUD, FAMILY_SCOPE, identity=True
            )
            if report["port"] == "token_returned":
                try:
                    gateway = getattr(getattr(api, "_mesh", None), "gateway", None)
                    endpoint = DEFAULT_GATEWAY
                    if gateway is not None and api.mesh_enabled:
                        endpoint = gateway.resolve(force=True)
                        report["gns"] = gateway.source
                    api._guard.assert_current(ticket)
                    with socket.create_connection(endpoint, timeout=4):
                        report["gateway_tcp"] = "reachable"
                except OSError:
                    report["gateway_tcp"] = "unreachable"
        api._guard.assert_current(ticket)
    except Exception:
        report["error"] = "session_changed_or_check_failed"
    return report


def register_probe(hass):
    """Require explicit invocation by an administrator. Never guess among vehicles."""
    import voluptuous as vol
    from homeassistant.core import SupportsResponse

    if hass.services.has_service(DOMAIN, SERVICE):
        return
    busy = False

    async def handle(call):
        nonlocal busy
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if not user or not user.is_admin:
            return {"error": "admin_required"}
        entries = {
            eid: item["li_api"]
            for eid, item in hass.data.get(DOMAIN, {}).items()
            if isinstance(item, dict) and item.get("li_api") is not None
        }
        eid = call.data.get("entry_id")
        if not eid and len(entries) == 1:
            eid = next(iter(entries))
        if eid not in entries:
            return {"error": "select_one_loaded_entry"}
        if busy:
            return {"error": "already_running"}
        busy = True
        try:
            return await hass.async_add_executor_job(diagnose, entries[eid])
        finally:
            busy = False

    hass.services.async_register(
        DOMAIN,
        SERVICE,
        handle,
        schema=vol.Schema({vol.Optional("entry_id"): str}),
        supports_response=SupportsResponse.ONLY,
    )
