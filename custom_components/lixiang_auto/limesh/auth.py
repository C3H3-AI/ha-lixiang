"""Load private, entry-scoped credentials. Never log provider responses."""

import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import parse_qsl, urlsplit
import uuid

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
import requests

CLIENT = "2AQClOaegaA7XecMSFx1p"
CALLBACK = "https://app.lixiang.com/login/subidaas/callback"
REAUTH = "LiMesh 授权无效或过期。手机退出登录后车控会失效，请在集成配置中重新授权。"


class AuthorizationError(Exception):
    """Invalid local authorization or a rejected login."""


def private_path(hass, entry):
    return Path(hass.config.path("limesh_private", entry.entry_id + ".json"))


def load_credentials(path, vin):
    try:
        if not vin or path.is_symlink() or path.stat().st_size > 131072:
            raise ValueError
        return validate(json.loads(path.read_bytes()), vin)
    except Exception:
        raise AuthorizationError(REAUTH) from None


def import_credentials(path, vin):
    """Install only validated credentials. Leave active credentials intact on failure."""
    pending = path.with_suffix(".pending.json")
    fresh = load_credentials(pending, vin)
    if path.exists():
        previous = json.loads(path.read_bytes())
        if str(previous["account_id"]) != fresh["account_id"]:
            raise AuthorizationError(REAUTH)
    pending.replace(path)


def validate(data, vin):
    for field in ("account_id", "app_device_id", "token", "iot2", "uid", "csn"):
        if not isinstance(data[field], str) or not data[field].strip():
            raise ValueError
    if not data["account_id"].isascii() or not data["account_id"].isdigit():
        raise ValueError
    key = serialization.load_pem_private_key(data["key_pem"].encode(), password=None)
    cert = x509.load_pem_x509_certificate(data["cert_pem"].encode())
    now = datetime.now(timezone.utc)
    if not cert.not_valid_before_utc <= now < cert.not_valid_after_utc:
        raise ValueError
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(
        key.curve, ec.SECP256R1
    ):
        raise ValueError
    if (
        key.public_key() != cert.public_key()
        or int(data["csn"], 16) != cert.serial_number
    ):
        raise ValueError
    uid, device = data["uid"], data["app_device_id"]
    digest = hashlib.sha256(f"{uid}:{vin[-8:]}".encode()).digest()
    binding = hashlib.sha256(digest + vin.encode()).hexdigest()
    prefix = (
        f"spiffe://likey.chj.cloud/li/device/{device}/{CLIENT}/{uid}/csnVct/{binding}/"
    )
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    if not any(
        uri.startswith(prefix) and uri[len(prefix) :].isdigit()
        for uri in san.get_values_for_type(x509.UniformResourceIdentifier)
    ):
        raise ValueError
    app_key = base64.b64decode(data["app_key"], validate=True)
    if len(app_key) != 32:
        raise ValueError
    return {**data, "app_key": app_key, "key": key}


def vss_token(auth, vin, timeout):
    fields = {
        "client_id": CLIENT,
        "audience": "3WNA2URKRZ6W11qQKo5YJj",
        "response_type": "token",
        "scope": f"create_port_stream:{vin}",
        "redirect_uri": CALLBACK,
        "offline_access": "true",
        "prompt": "none",
        "device_id": auth["app_device_id"],
    }
    headers = {
        "Accept": "application/json",
        "X-CHJ-Token": auth["token"],
        "X-CHJ-Deviceid": auth["app_device_id"],
        "X-CHJ-Timestamp": str(int(time.time() * 1000)),
        "X-CHJ-Nonce": uuid.uuid4().hex,
        "User-Agent": "m01/8.28.3",
    }
    with requests.post(
        "https://id.lixiang.com/api/auth",
        data=fields,
        headers=headers,
        timeout=timeout,
        allow_redirects=False,
    ) as response:
        if response.status_code in (401, 403):
            raise AuthorizationError(REAUTH)
        if response.status_code in (300, 302):
            location = urlsplit(response.headers.get("Location", ""))
            if location._replace(query="", fragment="").geturl() != CALLBACK:
                raise AuthorizationError(REAUTH)
            body = dict(parse_qsl(location.fragment or location.query))
        else:
            response.raise_for_status()
            body = response.json()
            body = body.get("data") or body
        token = body.get("access_token") or body.get("accessToken") or body.get("token")
        if not isinstance(token, str) or not token:
            raise AuthorizationError(REAUTH)
        return token
