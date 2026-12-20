"""Official LiMesh signing credential settings (stored in HA's private Store)."""

from __future__ import annotations


def updated_settings(previous, fields):
    """Validate the two credential fields; blank fields keep the saved value."""
    previous = previous if isinstance(previous, dict) else {}
    credential = str(fields.get("credential") or "").strip()
    if not credential:
        credential = str(previous.get("credential") or "")
    if not credential:
        raise ValueError("credential")
    try:
        from .limesh.official import parse_signing_credential
    except ImportError:  # direct unit-test import
        from limesh.official import parse_signing_credential

    try:
        parse_signing_credential(credential)
    except Exception:
        raise ValueError("credential") from None

    app_key = str(fields.get("app_key") or "").strip()
    if not app_key:
        app_key = str(previous.get("app_key") or "")
    if not app_key:
        raise ValueError("app_key")
    try:
        from .limesh.official import parse_app_key
    except ImportError:  # direct unit-test import
        from limesh.official import parse_app_key

    try:
        app_key = parse_app_key(app_key)
    except Exception:
        raise ValueError("app_key") from None
    return {"credential": credential, "app_key": app_key}


def settings_store(hass, entry):
    from homeassistant.helpers.storage import Store

    return Store(hass, 1, f"lixiang_auto.iot2.{entry.entry_id}", private=True)
