"""Official LiMesh authorization helpers.

Uses the existing Home Assistant login session to obtain the service tokens
needed to prepare a LiMesh control profile. Client signing material is supplied
by the user through the authorization form and is never logged or embedded in
the source tree.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlsplit

import requests
from nacl.signing import SigningKey

try:  # HA package
    from .. import ss4
except ImportError:  # direct unit-test import with integration dir on sys.path
    import ss4
from .auth import AuthorizationError, CALLBACK, CLIENT, import_credentials, validate

API_APP = "https://api-app.lixiang.com"
ID_AUTH = "https://id.lixiang.com/api/auth"
IOT2_PATH = "/bcs-kms-jwt/jwt/iot2/v1-0/"
VSS_AUDIENCE = "3WNA2URKRZ6W11qQKo5YJj"
VSS_SCOPE = "create_port_stream:{vin}"
USER_AGENT = "m01/8.28.3"
SIGN_APP_VERSION = "8.25.4-10463"


def _device(api) -> str:
    return str(api._xdev or api._device_id or "")


def _token(api) -> str:
    return str(api._main_bearer or api._app_token or "")


def parse_signing_credential(value: str):
    """Parse 'verifyKey|base64(64-byte Ed25519 secret)|base64(32-byte public)'."""
    text = (value or "").strip()
    if (
        len(text) > 4096
        or "\n" in text
        or "\r" in text
        or len(text.split("|")) != 3
    ):
        raise ValueError("credential")
    verify_key, secret_b64, public_b64 = text.split("|")
    if not re.fullmatch(r"[0-9a-fA-F]{32}", verify_key):
        raise ValueError("credential")
    try:
        secret = base64.b64decode(secret_b64, validate=True)
        public = base64.b64decode(public_b64, validate=True)
    except Exception:
        raise ValueError("credential") from None
    if len(secret) != 64 or len(public) != 32:
        raise ValueError("credential")
    signer = SigningKey(secret[:32])
    if bytes(signer.verify_key) != public:
        raise ValueError("credential")
    return verify_key.lower(), signer


def parse_app_key(value: str) -> str:
    """Return the canonical Base64 form of a 32-byte SHS app key (base64/hex input)."""
    text = (value or "").strip()
    try:
        if re.fullmatch(r"[0-9a-fA-F]{64}", text):
            raw = bytes.fromhex(text)
        else:
            raw = base64.b64decode(text, validate=True)
    except Exception:
        raise ValueError("app_key") from None
    if len(raw) != 32:
        raise ValueError("app_key")
    return base64.b64encode(raw).decode("ascii")


def _idaas_post(api, fields):
    token = _token(api)
    device = _device(api)
    if not token or not device:
        raise AuthorizationError("HA 登录会话中没有可用的手机登录 token")
    headers = {
        "Accept": "application/json",
        "X-CHJ-Token": token,
        "X-CHJ-Deviceid": device,
        "X-CHJ-Timestamp": str(int(time.time() * 1000)),
        "X-CHJ-Nonce": uuid.uuid4().hex,
        "User-Agent": USER_AGENT,
    }
    try:
        response = requests.post(
            ID_AUTH,
            data={**fields, "device_id": device},
            headers=headers,
            timeout=20,
            allow_redirects=False,
        )
    except requests.RequestException as err:
        raise AuthorizationError("IDaaS 网络错误") from err
    if response.status_code in (401, 403):
        raise AuthorizationError("HA 手机登录会话已失效，请重新登录")
    if response.status_code in (300, 301, 302, 303, 307, 308):
        location = urlsplit(response.headers.get("Location", ""))
        if location._replace(query="", fragment="").geturl() != CALLBACK:
            raise AuthorizationError("IDaaS 返回了未知重定向")
        body = dict(parse_qsl(location.fragment or location.query))
    else:
        if not 200 <= response.status_code < 300:
            raise AuthorizationError(f"IDaaS HTTP {response.status_code}")
        try:
            raw = response.json()
        except ValueError as err:
            raise AuthorizationError("IDaaS 返回非 JSON") from err
        body = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    if isinstance(body, dict) and body.get("error"):
        raise AuthorizationError("IDaaS 拒绝授权")
    return body if isinstance(body, dict) else {}


def _family_tokens(api):
    body = _idaas_post(
        api,
        {
            "client_id": CLIENT,
            "audience": ss4.FAMILY_AUD,
            "response_type": "id_token token",
            "scope": "offline_access get initiate cancel delete reject receive sign openid",
            "redirect_uri": CALLBACK,
            "offline_access": "true",
            "prompt": "none",
        },
    )
    access = body.get("access_token") or body.get("accessToken") or body.get("token")
    identity = body.get("id_token") or body.get("idToken")
    if not isinstance(access, str) or not isinstance(identity, str) or not access or not identity:
        raise AuthorizationError("FAMILY 授权未返回完整 token")
    return access, identity


def request_vss_token(api, vin):
    body = _idaas_post(
        api,
        {
            "client_id": CLIENT,
            "audience": VSS_AUDIENCE,
            "response_type": "token",
            "scope": VSS_SCOPE.format(vin=vin),
            "redirect_uri": CALLBACK,
            "offline_access": "true",
            "prompt": "none",
        },
    )
    token = body.get("access_token") or body.get("accessToken") or body.get("token")
    if not isinstance(token, str) or not token:
        raise AuthorizationError("端口授权未返回 token")
    return token


def request_iot2(api, credential_text):
    verify_key, signer = parse_signing_credential(credential_text)
    device = _device(api)
    token = _token(api)
    if not device or not token:
        raise AuthorizationError("HA 登录会话不完整")
    request = {
        "requestId": uuid.uuid4().hex,
        "nonce": uuid.uuid4().hex,
        "timestamp": str(int(time.time() * 1000)),
        "verifyType": "MOBILE",
        "verifyId": device,
        "verifyKey": verify_key,
    }
    message = f"{request['requestId']}:{request['verifyId']}:{request['nonce']}:{request['timestamp']}".encode()
    request["sign"] = base64.b64encode(signer.sign(message).signature).decode("ascii")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-CHJ-Token": token,
        "X-CHJ-Deviceid": device,
        "X-CHJ-Timestamp": str(int(time.time() * 1000)),
        "X-CHJ-Nonce": uuid.uuid4().hex,
        "User-Agent": USER_AGENT,
    }
    try:
        response = requests.post(
            API_APP + IOT2_PATH, json=request, headers=headers, timeout=20
        )
    except requests.RequestException as err:
        raise AuthorizationError("IoT2 KMS 网络错误") from err
    if response.status_code in (401, 403):
        raise AuthorizationError("HA 手机登录会话已失效，请重新登录")
    if response.status_code != 200:
        raise AuthorizationError(f"IoT2 KMS HTTP {response.status_code}")
    try:
        body = response.json()
    except ValueError as err:
        raise AuthorizationError("IoT2 KMS 返回非 JSON") from err
    if not isinstance(body, dict) or str(body.get("code")) != "0" or not body.get("success"):
        code = body.get("code") if isinstance(body, dict) else None
        raise AuthorizationError(f"IoT2 KMS 拒绝授权 (code={code})")
    data = body.get("data") or {}
    jwt = data.get("jwt") if isinstance(data, dict) else None
    if not isinstance(jwt, str) or not jwt:
        raise AuthorizationError("IoT2 KMS 未返回 jwt")
    return jwt


def _role_id(api):
    try:
        for car in api.get_vehicles() or []:
            if str(car.get("vin") or "") != str(api._vin):
                continue
            raw = car.get("vehicleRoleId")
            if raw is None:
                raw = car.get("vehicle_role_id")
            if raw is not None:
                return int(raw)
    except Exception:
        pass
    return 11


def _control_certificate(api, access_token, open_id, app_id, device, role_id):
    key_pem, csr_pem = ss4.generate_key_and_csr(
        device_id=device, open_id=open_id, app_id=app_id,
        vin=str(api._vin), role_id=role_id,
    )
    body = json.dumps(
        {"csr": csr_pem, "template_id": ss4.CERT_TEMPLATE_ID},
        ensure_ascii=False, separators=(",", ":"),
    )
    body_bytes = body.encode("utf-8")
    timestamp = str(int(time.time() * 1000))
    nonce = str(uuid.uuid4())
    content_md5 = base64.b64encode(hashlib.md5(body_bytes).digest()).decode("ascii")
    accept = "application/x-pem-file"
    content_type = "application/json"
    content_language = "zh-CN"
    sign_text = "\n".join(
        [
            "prod", SIGN_APP_VERSION, str(api._key_id), device, "POST",
            accept, content_language, content_md5, content_type, timestamp, nonce,
        ]
    ) + "\n"
    hac = api._hac if isinstance(api._hac, (bytes, bytearray)) else bytes.fromhex(str(api._hac))
    signature = base64.b64encode(
        hmac.new(hac, sign_text.encode("utf-8"), hashlib.sha256).digest()
    ).decode()
    headers = {
        "Content-Type": content_type,
        "Accept": accept,
        "Authorization": f"Bearer {access_token}",
        "X-CHJ-Timestamp": timestamp,
        "X-CHJ-Nonce": nonce,
        "Content-Language": content_language,
        "Content-MD5": content_md5,
        "X-CHJ-Version": SIGN_APP_VERSION,
        "X-CHJ-Key": str(api._key_id),
        "X-CHJ-Deviceid": device,
        "X-CHJ-Env": "prod",
        "X-CHJ-Sign": signature,
        "User-Agent": "FoglUtils_android_1.1.22",
    }
    path = ss4.CONTROL_CERT_PATH.format(vin=quote(str(api._vin), safe=""))
    try:
        response = requests.post(API_APP + path, data=body_bytes, headers=headers, timeout=25)
    except requests.RequestException as err:
        raise AuthorizationError("车控证书请求网络错误") from err
    if response.status_code == 401:
        raise AuthorizationError("FAMILY 授权已失效，请重新登录")
    if response.status_code != 200:
        raise AuthorizationError(f"车控证书 HTTP {response.status_code}")
    text = response.text
    if "BEGIN CERTIFICATE" not in text:
        raise AuthorizationError("车控证书响应不含 PEM")
    cert = ss4.load_leaf_certificate(text)
    return key_pem, text, cert


def build_credentials(api, credential_text, app_key_text):
    """Run the complete official authorization; return a limesh bundle dict."""
    access, identity = _family_tokens(api)
    access_claims = ss4.jwt_claims(access)
    id_claims = ss4.jwt_claims(identity)
    open_id = ss4.pick_open_id(id_claims, access_claims)
    app_id = ss4.pick_app_id(access_claims, id_claims)
    account_id = str(id_claims.get("leg") or "")
    if not open_id or not app_id or not account_id.isdigit():
        raise AuthorizationError("FAMILY token 中缺少身份字段")
    device = _device(api)
    jwt = request_iot2(api, credential_text)
    # Validate the VSS/port token now; limesh/auth.vss_token refreshes per use.
    request_vss_token(api, str(api._vin))
    role_id = _role_id(api)
    key_pem, cert_pem, cert = _control_certificate(
        api, access, open_id, app_id, device, role_id
    )
    data = {
        "account_id": account_id,
        "app_device_id": device,
        "token": _token(api),
        "iot2": jwt,
        "uid": open_id,
        "csn": ss4.cert_serial_hex(cert),
        "key_pem": key_pem,
        "cert_pem": cert_pem,
        "app_key": parse_app_key(app_key_text),
        "terminal": "mob",
    }
    validate(data, str(api._vin))
    return data


def authorize(api, credential_text, app_key_text, path, vin):
    """Build and atomically install the credential bundle. Returns safe metadata."""
    data = build_credentials(api, credential_text, app_key_text)
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    pending = path.with_suffix(".pending.json")
    pending.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    try:
        import_credentials(path, vin)
    except Exception:
        try:
            pending.unlink()
        except OSError:
            pass
        raise
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return {"account_id": data["account_id"], "csn": data["csn"], "terminal": "mob"}
