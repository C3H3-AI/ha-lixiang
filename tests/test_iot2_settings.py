"""Offline tests for the two official LiMesh credential fields."""

import base64

import pytest
from nacl.signing import SigningKey

import iot2_settings as settings


def _credential():
    signer = SigningKey.generate()
    verify_key = "abcdef0123456789abcdef0123456789"
    secret = base64.b64encode(bytes(signer._signing_key)).decode()
    public = base64.b64encode(bytes(signer.verify_key)).decode()
    return f"{verify_key}|{secret}|{public}"


def test_official_credentials_and_blank_reuse():
    credential = _credential()
    app_key_hex = "11" * 32
    saved = settings.updated_settings(
        {}, {"credential": credential, "app_key": app_key_hex}
    )
    assert saved == {
        "credential": credential,
        "app_key": base64.b64encode(bytes.fromhex(app_key_hex)).decode(),
    }
    assert settings.updated_settings(
        saved, {"credential": "", "app_key": ""}
    ) == saved
    assert settings.updated_settings(
        {}, {"credential": credential, "app_key": saved["app_key"]}
    ) == saved


def test_bad_values_rejected():
    with pytest.raises(ValueError, match="credential"):
        settings.updated_settings(
            {}, {"credential": "not-a-triple", "app_key": base64.b64encode(bytes(32)).decode()}
        )
    with pytest.raises(ValueError, match="app_key"):
        settings.updated_settings(
            {}, {"credential": _credential(), "app_key": "too-short"}
        )
    with pytest.raises(ValueError, match="app_key"):
        settings.updated_settings(
            {}, {"credential": _credential(), "app_key": base64.b64encode(bytes(31)).decode()}
        )


def test_parse_app_key_formats():
    from limesh.official import parse_app_key

    raw = bytes(range(32))
    b64 = base64.b64encode(raw).decode()
    assert parse_app_key(b64) == b64
    assert parse_app_key(raw.hex()) == b64
