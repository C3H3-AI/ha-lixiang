"""Steering-wheel heating capability and status from the App."""
from __future__ import annotations

import re

from .m01_state import is_m_series
from .vehicle_ability import compare_versions
from .vehicle_hpcm import get_hpcm

_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}(?:-[\w.-]+)?")


def supports_wheel_heat_levels(coordinator, api, ability) -> bool:
    if is_m_series(ability):
        return False
    platform = api._hmi_platform() or str(get_hpcm(coordinator).get("hmi_platform") or "")
    if not platform:
        return False
    minimum = "9.2.0" if platform == "1" else (
        ability.temperature_level_support_version("strgWhlHeatSw") if ability else ""
    )
    vss = (coordinator.data or {}).get("vss") or {}
    ota = str((vss.get("ota_version") or {}).get("value") or "").strip().strip('"')
    minimum = str(minimum or "").strip()
    return bool(_VERSION.fullmatch(ota) and _VERSION.fullmatch(minimum)
                and compare_versions(ota, minimum) >= 0)


def uses_wheel_heat_levels(data) -> bool:
    # Both platforms use the same decision for this config-entry setup.
    if "wheel_heat_levels" not in data:
        data["wheel_heat_levels"] = supports_wheel_heat_levels(
            data["coordinator"], data["li_api"], data.get("ability"))
    return data["wheel_heat_levels"]
