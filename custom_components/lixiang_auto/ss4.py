"""SS4 secure-control cryptographic helpers.

Pure Python helpers for FAMILY token claim handling, certificate signing
requests, certificate metadata and SS4 payload signing. This module only
depends on cryptography and can be unit-tested without Home Assistant.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ObjectIdentifier

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

#: FAMILY 服务授权参数
FAMILY_AUD = "33AcCvpP7cria8lXhkgpJS"
FAMILY_SCOPE = (
    "offline_access get initiate cancel delete reject receive sign openid"
)

#: 申请车控服务证书；{vin} 在运行时替换
CONTROL_CERT_PATH = "/iam-vehicle-api/api/v1/vehicles/{vin}/control-certificates"

CERT_SERVICE_NAME = "csnVct"
#: 自定义扩展 OID（OID_VEHICLE_CONTROL）
OID_VEHICLE_CONTROL = "1.3.6.1.4.1.62342.4.1"
#: 新生成的 P-256 密钥使用的证书模板
CERT_TEMPLATE_ID = "private_30day_csr_e1"

#: 签名 payload 的固定有效期（毫秒）
PAYLOAD_TTL_MS = 30_000

#: 从 payload 中剔除、不参与签名的请求字段
UNSIGNED_BODY_KEYS = frozenset(
    {"vin", "domain", "expire", "jobExpire", "expireAt", "token", "sign", "payload"}
)

#: 凭据文件默认位置（与 identity.py 的 .identity.json 同一目录）
DEFAULT_STORE_FILE = os.path.join(os.path.dirname(__file__), ".ss4_credentials.json")


class Ss4Error(RuntimeError):
    """SS4 证书/签名过程中的可读错误。"""


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def _b64url_json_part(part: str) -> dict[str, Any]:
    """解码 JWT 的一段（不验证签名）；失败返回空 dict。"""
    try:
        raw = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
        obj = json.loads(raw.decode("utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def jwt_claims(token: str | None) -> dict[str, Any]:
    """读取 JWT payload。只用于取 sub/cli 等公开声明，不做信任边界。"""
    if not isinstance(token, str):
        return {}
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    return _b64url_json_part(parts[1])


def pick_open_id(id_claims: dict[str, Any], access_claims: dict[str, Any]) -> str:
    """openId 取自 id_token 的 sub；缺失时仅在 access token 里找同名字段。"""
    for claims in (id_claims, access_claims):
        for key in ("sub", "openId", "openid", "open_id"):
            val = claims.get(key)
            if isinstance(val, (str, int)) and str(val):
                return str(val)
    return ""


def pick_app_id(access_claims: dict[str, Any], id_claims: dict[str, Any]) -> str:
    """客户端标识优先取 cli；IDaaS 版本差异时兼容 azp/client_id 等字段。"""
    for claims in (access_claims, id_claims):
        for key in ("cli", "appId", "app_id", "appid", "azp", "client_id"):
            val = claims.get(key)
            if isinstance(val, (str, int)) and str(val):
                return str(val)
    return ""


def vin_binding_hash(open_id: str, vin: str) -> str:
    """计算证书绑定值：SHA256(SHA256(openId:vin[-8:]) || vin) 的小写十六进制。"""
    if not open_id or len(vin) < 8:
        raise Ss4Error("openId 或 VIN 为空，无法计算证书绑定值")
    h1 = hashlib.sha256(f"{open_id}:{vin[-8:]}".encode("utf-8")).digest()
    return hashlib.sha256(h1 + vin.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# CSR / 密钥
# ---------------------------------------------------------------------------


def _der_length(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    out = bytearray()
    while n:
        out.append(n & 0xFF)
        n >>= 8
    return bytes([0x80 | len(out)]) + bytes(reversed(out))


def _der_utf8(value: str) -> bytes:
    raw = value.encode("utf-8")
    return b"\x0c" + _der_length(len(raw)) + raw


def generate_key_and_csr(
    *,
    device_id: str,
    open_id: str,
    app_id: str,
    vin: str,
    role_id: int,
    service_name: str = CERT_SERVICE_NAME,
) -> tuple[str, str]:
    """生成 P-256 私钥与申请车控证书的 CSR。

    返回 `(private_key_pkcs8_pem, csr_pem)`。

    CSR 内容遵循以下约定：
      CN = deviceId.openId
      OU = "Device Mobile " + appId
      SAN URI = spiffe://likey.chj.cloud/li/device/{deviceId}/{appId}/{openId}/
                {service}/{vinHash}/{roleId}
      SAN DNS = {openId}.{appId}.device.chehejia.com
      SAN DNS = {deviceId}.{openId}
      扩展 1.3.6.1.4.1.62342.4.1 = vinHash
    """
    if not device_id or not open_id or not app_id or not vin:
        raise Ss4Error(
            "CSR 缺少 deviceId/openId/appId/vin（不能申请车控服务证书）")
    try:
        role = int(role_id)
    except (TypeError, ValueError):
        role = 11

    key = ec.generate_private_key(ec.SECP256R1())
    vin_hash = vin_binding_hash(open_id, vin)

    subject = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, f"{device_id}.{open_id}"),
        x509.NameAttribute(
            NameOID.ORGANIZATIONAL_UNIT_NAME, f"Device Mobile {app_id}"),
    ])

    san_uri = (
        "spiffe://likey.chj.cloud/li/device/"
        f"{device_id}/{app_id}/{open_id}/{service_name}/{vin_hash}/{role}"
    )
    san = x509.SubjectAlternativeName([
        x509.UniformResourceIdentifier(san_uri),
        x509.DNSName(f"{open_id}.{app_id}.device.chehejia.com"),
        x509.DNSName(f"{device_id}.{open_id}"),
    ])

    try:
        oid = ObjectIdentifier(OID_VEHICLE_CONTROL)
    except Exception:  # noqa: BLE001
        oid = None

    builder = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(subject)
        .add_extension(san, critical=False)
    )
    if oid is not None:
        # 将绑定值按 ASN.1 UTF8String 编码放入自定义扩展。
        builder = builder.add_extension(
            x509.UnrecognizedExtension(oid, _der_utf8(vin_hash)),
            critical=False,
        )

    csr = builder.sign(key, hashes.SHA256())
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("ascii")
    csr_pem = csr.public_bytes(serialization.Encoding.PEM).decode("ascii")
    return key_pem, csr_pem


# ---------------------------------------------------------------------------
# 证书解析 / 持久化
# ---------------------------------------------------------------------------


def load_leaf_certificate(pem: str | bytes) -> x509.Certificate:
    """从服务端返回的 PEM（可能带证书链）中取叶子证书。"""
    data = pem.encode("utf-8") if isinstance(pem, str) else bytes(pem)
    certs: list[x509.Certificate]
    loader = getattr(x509, "load_pem_x509_certificates", None)
    if loader is not None:
        try:
            certs = list(loader(data))
        except Exception:  # noqa: BLE001
            certs = []
    else:
        certs = []
    if not certs:
        # 兼容旧版 cryptography：拆出第一个 PEM 块再解析。
        marker = b"-----END CERTIFICATE-----"
        start = data.find(b"-----BEGIN CERTIFICATE-----")
        end = data.find(marker, start)
        if start < 0 or end < 0:
            raise Ss4Error("control-certificates 响应中没有 PEM 证书")
        certs = [x509.load_pem_x509_certificate(
            data[start:end + len(marker)] + b"\n")]
    if not certs:
        raise Ss4Error("control-certificates 响应中证书为空")
    return certs[0]


def cert_not_after_ts(cert: x509.Certificate) -> float:
    """证书 notAfter 的时间戳（兼容新旧 cryptography）。"""
    attr = getattr(cert, "not_valid_after_utc", None)
    if attr is not None:
        return float(attr.timestamp())
    dt = cert.not_valid_after
    if dt.tzinfo is None:
        import datetime as _dt
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    return float(dt.timestamp())


def cert_not_before_ts(cert: x509.Certificate) -> float:
    """证书 notBefore 的时间戳（兼容新旧 cryptography）。"""
    attr = getattr(cert, "not_valid_before_utc", None)
    if attr is not None:
        return float(attr.timestamp())
    dt = cert.not_valid_before
    if dt.tzinfo is None:
        import datetime as _dt
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    return float(dt.timestamp())


def cert_serial_hex(cert: x509.Certificate) -> str:
    """返回证书序列号的规范十六进制形式：大写、偶数位、无冒号/0x。"""
    n = int(cert.serial_number)
    if n == 0:
        return "0"
    s = format(n, "X")
    return ("0" + s) if len(s) % 2 else s


@dataclass
class Ss4Credential:
    """某辆车的车控服务证书 + 对应私钥（明文 PEM，文件 0600）。"""

    vin: str
    device_id: str
    open_id: str
    app_id: str
    role_id: int
    key_pem: str
    cert_pem: str
    csn: str
    not_before: float
    not_after: float
    issued_at: float
    template_id: str = CERT_TEMPLATE_ID

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Ss4Credential":
        return cls(
            vin=str(d.get("vin") or ""),
            device_id=str(d.get("device_id") or ""),
            open_id=str(d.get("open_id") or ""),
            app_id=str(d.get("app_id") or ""),
            role_id=int(d.get("role_id") or 11),
            key_pem=str(d.get("key_pem") or ""),
            cert_pem=str(d.get("cert_pem") or ""),
            csn=str(d.get("csn") or ""),
            not_before=float(d.get("not_before") or 0),
            not_after=float(d.get("not_after") or 0),
            issued_at=float(d.get("issued_at") or 0),
            template_id=str(d.get("template_id") or CERT_TEMPLATE_ID),
        )

    def is_valid_at(self, now: float, renewal_margin: float = 24 * 3600) -> bool:
        if not self.key_pem or not self.cert_pem or not self.csn:
            return False
        if not self.vin or not self.open_id:
            return False
        # 到期前 24h 提前续期，避免车控在临界点失败。
        return bool(
            self.not_before <= now < self.not_after
            and self.not_after - now > renewal_margin
        )


def load_credential_store(path: str = DEFAULT_STORE_FILE) -> dict[str, Any]:
    """读取凭据 JSON；损坏时返回空（并保留原文件，不静默覆盖）。"""
    try:
        with open(path, encoding="utf-8") as fh:
            obj = json.load(fh)
        return obj if isinstance(obj, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception:  # noqa: BLE001
        return {}


def save_credential_store(data: dict[str, Any], path: str = DEFAULT_STORE_FILE) -> None:
    """原子写凭据文件，权限 0600（Windows 上 chmod 可能是 no-op）。"""
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# SS4 签名与请求体
# ---------------------------------------------------------------------------


def gson_dumps(obj: Any) -> str:
    """尽量贴近 Gson 默认 toJson 的 JSON 字符串（无空格、HTML 安全转义）。"""
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    # Gson 默认 HtmlEscaping 会把这些字符转成 \uXXXX。
    for ch, esc in (
        ("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"),
        ("=", "\\u003d"), ("'", "\\u0027"),
    ):
        s = s.replace(ch, esc)
    return s


def _sort_cmd_data(value: Any) -> Any:
    """Phone 端 SS4 只对 cmdData 的最外层 HashMap keys 做字典序排序。"""
    if isinstance(value, dict):
        return {k: value[k] for k in sorted(value, key=lambda x: str(x))}
    return value


def build_ss4_body(
    base_body: dict[str, Any],
    credential: Ss4Credential,
    *,
    now_ms: int | None = None,
    short_uuid: str | None = None,
) -> dict[str, Any]:
    """根据普通 cmd/send body 生成 SS4 请求体（含 sign + payload）。

    base_body 至少要有 vin/cmdKey/cmdData/domain/jobExpire/expire/expireAt；
    token 会被替换成 App 的占位值 "token"（SS4 不用 VAT）。
    """
    if now_ms is None:
        now_ms = int(time.time() * 1000)
    if not credential.key_pem or not credential.cert_pem or not credential.csn:
        raise Ss4Error("没有可用的 SS4 车控服务证书")
    cmd_key = str(base_body.get("cmdKey") or "")
    if not cmd_key:
        raise Ss4Error("cmdKey 为空，无法生成 SS4 签名")
    vin = str(base_body.get("vin") or "")
    if credential.vin and vin and credential.vin != vin:
        raise Ss4Error("SS4 凭据的 VIN 与当前车辆不一致")

    cmd_data = _sort_cmd_data(base_body.get("cmdData"))
    if cmd_data is None:
        cmd_data = {}

    # 1) SS4 实际发送的 map = {"token":"token"} + control.getParams()
    out: dict[str, Any] = {"token": "token"}
    for k, v in base_body.items():
        if k in ("token", "sign", "payload"):
            continue
        out[k] = cmd_data if k == "cmdData" else v

    # 2) jobDataParams：去掉 vin/domain/expire/jobExpire/expireAt（以及占位 token）
    job_data: dict[str, Any] = {
        k: v for k, v in out.items()
        if k not in UNSIGNED_BODY_KEYS
    }
    # out 的 cmdData 已经排序；再加入证书序列号和 openId，然后整体按 key 排序
    job_data["csn"] = credential.csn
    job_data["uid"] = credential.open_id
    nested = {k: job_data[k] for k in sorted(job_data)}

    # 3) 外层的插入顺序 = exp, rnd, 然后 put("payload", ...)
    #    ★ io.jsonwebtoken.a.f100958l5 的值是 "exp"（不是 "expiration"！）
    #    Gson 对 LinkedHashMap 保留插入顺序，所以不是按字母排序。
    short = short_uuid if short_uuid is not None else uuid.uuid4().hex[:2]
    rnd = f"{cmd_key}_{now_ms}{short}"
    signed_payload: dict[str, Any] = {
        "exp": int(now_ms) + PAYLOAD_TTL_MS,
        "rnd": rnd,
    }
    signed_payload["payload"] = nested

    # 4) sign = Base64(SHA256withECDSA DER(privateKey, UTF8(Gson(signed_payload))))
    signing_text = gson_dumps(signed_payload)
    try:
        private_key = serialization.load_pem_private_key(
            credential.key_pem.encode("utf-8"), password=None)
        signature = private_key.sign(signing_text.encode("utf-8"),
                                     ec.ECDSA(hashes.SHA256()))
    except Exception as err:  # noqa: BLE001
        raise Ss4Error(f"SS4 私钥签名失败: {type(err).__name__}") from err

    out["sign"] = base64.b64encode(signature).decode("ascii")
    out["payload"] = signed_payload
    return out


def verify_ss4_body(body: dict[str, Any], cert: x509.Certificate | None = None,
                     key_pem: str | None = None) -> bool:
    """测试用：验证 body 的 sign 与 payload 是否匹配。"""
    payload = body.get("payload")
    sign = body.get("sign")
    if not isinstance(payload, dict) or not isinstance(sign, str):
        return False
    raw = base64.b64decode(sign)
    data = gson_dumps(payload).encode("utf-8")
    pub = None
    if cert is not None:
        pub = cert.public_key()
    elif key_pem:
        pub = serialization.load_pem_private_key(
            key_pem.encode("utf-8"), password=None).public_key()
    if pub is None:
        return False
    try:
        pub.verify(raw, data, ec.ECDSA(hashes.SHA256()))
        return True
    except Exception:  # noqa: BLE001
        return False


__all__ = [
    "CERT_SERVICE_NAME", "CERT_TEMPLATE_ID", "CONTROL_CERT_PATH",
    "DEFAULT_STORE_FILE", "FAMILY_AUD", "FAMILY_SCOPE", "OID_VEHICLE_CONTROL",
    "Ss4Credential", "Ss4Error", "build_ss4_body", "cert_not_after_ts",
    "cert_not_before_ts", "cert_serial_hex", "generate_key_and_csr", "gson_dumps",
    "jwt_claims", "load_credential_store", "load_leaf_certificate",
    "pick_app_id", "pick_open_id", "save_credential_store",
    "verify_ss4_body", "vin_binding_hash",
]
