"""前备箱原始状态/命令极性（按官方 App 的平台与控制路径区分）。

手机 App 8.28.3 的 JS `isFrontTrunkOpen(value, hmiPlatform)`：
  * hmiPlatform == "1" → value > 0 为开，0 为关；
  * 其他平台 → value == 2 为开。

控制路径的极性也不同：
  * LiMesh / XVehicleJobHelper：打开 → lockSw "1"，关闭 → "0"；
  * 旧 HTTP XHttpFrunkControl：打开 → lockSw "0"，关闭 → "1"。
    旧路径的映射来自 2026-10-14 实车验证，继续保留。
"""

from __future__ import annotations

from typing import Any


def frunk_is_closed(value: Any, hmi_platform: Any) -> bool | None:
    """把原始 FrontTrunkDoor 值转为 HA cover.is_closed（None=未知）。"""
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None

    if str(hmi_platform or "") == "1":
        if v == 0:
            return True
        if v > 0:
            return False
        return None

    # 旧路径：保留 2026-10-14 实车验证的映射（1=关、0=开）。
    if v == 1:
        return True
    if v == 0:
        return False
    return None


def frunk_lock_sw(*, mesh_enabled: bool, opening: bool) -> str:
    """返回 fTkC 的 lockSw 值；LiMesh 与旧 HTTP 路径极性相反。"""
    if mesh_enabled:
        return "1" if opening else "0"
    return "0" if opening else "1"
