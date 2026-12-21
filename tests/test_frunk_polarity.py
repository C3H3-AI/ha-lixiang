"""前备箱方向 —— 回归测试（2026-12-21 更新）。

2026-10-14 的旧路径实测：
  · 旧 HTTP XHttpFrunkControl：打开 → lockSw "0"，关闭 → "1"。
  · 旧路径状态：1 = 关、0 = 开。

2026-12-21 用户反馈在 LiMesh 下再次反了。查手机 App 8.28.3：
  · XVehicleJobHelper：打开 → lockSw "1"，关闭 → "0"（与旧 HTTP 相反）。
  · JS isFrontTrunkOpen(value, hmiPlatform)：hmiPlatform == "1" 时
    value > 0 为开（0 为关）。本车 HPCM hmi_platform 就是 "1"。
  · 状态语义属于车辆平台，不随当前选中的控制通道变化；因此按 hmi_platform
    区分，不能仅按 mesh_enabled 判断。
"""
from __future__ import annotations

import re
from pathlib import Path

from frunk_polarity import frunk_is_closed, frunk_lock_sw

ROOT = Path(__file__).resolve().parent.parent
COVER = ROOT / "custom_components" / "lixiang_auto" / "cover.py"


def _frunk_src() -> str:
    """只取 LiCarFrunkCover 类体（到下一个顶层 class 为止）。"""
    s = COVER.read_text(encoding="utf-8")
    i = s.find("class LiCarFrunkCover")
    assert i > 0, "未找到 LiCarFrunkCover"
    m = re.search(r"\nclass \w+\(", s[i + 10:])
    return s[i:i + 10 + m.start()] if m else s[i:]


class TestFrunkStatePolarity:
    def test_platform_one_uses_official_js_mapping(self):
        # hmi_platform == "1" (本车)：>0 为开，0 为关。
        assert frunk_is_closed(0, "1") is True
        assert frunk_is_closed(1, "1") is False
        assert frunk_is_closed(2, "1") is False
        assert frunk_is_closed(0.0, "1") is True
        assert frunk_is_closed(1.0, "1") is False

    def test_other_platform_keeps_legacy_mapping(self):
        assert frunk_is_closed(1, "6") is True
        assert frunk_is_closed(0, "6") is False

    def test_unknown_values_are_not_guessed(self):
        assert frunk_is_closed(None, "1") is None
        assert frunk_is_closed(-1, "1") is None
        assert frunk_is_closed("bad", "1") is None
        assert frunk_is_closed(2, "6") is None

    def test_no_legacy_inverted_expression(self):
        assert "v != 1" not in _frunk_src(), "仍残留旧的 v != 1 反向判定"


class TestFrunkCommandPolarity:
    def test_limesh_uses_job_helper_direction(self):
        # XVehicleJobHelper：打开=1、关闭=0。
        assert frunk_lock_sw(mesh_enabled=True, opening=True) == "1"
        assert frunk_lock_sw(mesh_enabled=True, opening=False) == "0"

    def test_old_http_path_keeps_tested_direction(self):
        # XHttpFrunkControl + 2026-10-14 实车路径：打开=0、关闭=1。
        assert frunk_lock_sw(mesh_enabled=False, opening=True) == "0"
        assert frunk_lock_sw(mesh_enabled=False, opening=False) == "1"


class TestWiring:
    def test_cover_uses_helpers(self):
        seg = _frunk_src()
        assert "frunk_is_closed(v, self._hmi_platform)" in seg
        assert "frunk_lock_sw(" in seg
        assert "opening=True" in seg and "opening=False" in seg

    def test_cover_gets_platform_from_hpcm(self):
        full = COVER.read_text(encoding="utf-8")
        assert "hmi_platform=hpcm.hmi_platform" in full

    def test_optimistic_direction_matches(self):
        """乐观状态方向必须与命令一致（open → closed=False）。"""
        seg = _frunk_src()
        j = seg.find("async_open_cover")
        assert "closed=False" in seg[j:j + 500], "打开命令的乐观状态应为「未关闭」"
        j2 = seg.find("async_close_cover")
        assert "closed=True" in seg[j2:j2 + 500], "关闭命令的乐观状态应为「已关闭」"


class TestDiagnosticsExposed:
    def test_raw_value_exposed(self):
        seg = _frunk_src()
        assert "原始锁定值" in seg, "缺少原始值诊断属性"

    def test_platform_exposed(self):
        seg = _frunk_src()
        assert '"hmi_platform": self._hmi_platform' in seg
