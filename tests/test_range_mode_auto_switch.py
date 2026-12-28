"""续航显示工况（templatePaths）与前端按工况自动切换 CLTC/WLTC 的单元测试（#182）。

覆盖范围：
1. `li_api.get_vss_state()`：
   - 含 `{{AccountId}}` 的模板路径不进 `paths`，而是经 `templatePaths` + `keyVars` 请求；
   - 解析 `templateItems` 并按 `templatePath` 回填，天然对齐 `VSS_PATHS`；
   - 缺少 `template_vars` 时静默跳过模板路径，不触发 400 二分；
   - 模板批次遇 400 时自动二分隔离无效模板路径。
2. `coordinator._extract_owner_account_id()`：
   - 优先提取 `role` 含 `owner` 的车主账号，跳过 `control-sharer`；
   - 兼容 JSON 字符串、dict、list 及空值兜底。
3. `translations.translate()`：
   - `CarSettings.Preference.CLTCWLTC` 的 `"0"`/`0` → `"CLTC"`、`"1"`/`1` → `"WLTC"`。
4. 前端卡片（`lixiang-all.js` 单文件包端到端）：
   - `lixiang-app-home` / `lixiang-overview-card` / `lixiang-charge-page` 按「续航显示工况」
     在 WLTC 与 CLTC 间自动切换；
   - 手动实体配置覆盖始终优先于自动切换；
   - `lixiang-app.js` 已加载 `window.LixiangAutoBind` 时不再重复 import 无版本号的
     `lixiang-auto-bind.js`（防止浏览器旧缓存覆盖新版绑定表）。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CC = ROOT / "custom_components" / "lixiang_auto"
CARDS = CC / "www" / "lixiang-cards"
BUNDLE = CARDS / "lixiang-all.js"

TPL_PATH = "Vehicle.{{AccountId}}.CarSettings.Preference.CLTCWLTC"
PLAIN_PATH = "Vehicle.Cabin.WLTC.PureElecEnduranceMileInd"


def _load_extract_owner_fn():
    src = (CC / "coordinator.py").read_text(encoding="utf-8")
    ns: dict = {"json": json}
    start = src.index("def _extract_owner_account_id")
    end = src.index("def _is_permanent_task_error")
    exec(src[start:end], ns)
    return ns["_extract_owner_account_id"]


def _make_stub_li_api():
    """不依赖 homeassistant 运行时，加载 li_api.LiApiClient。"""
    ha_mod = sys.modules.get("homeassistant")
    ha_exc = sys.modules.get("homeassistant.exceptions")
    if ha_mod is None:
        ha_mod = types.ModuleType("homeassistant")
        sys.modules["homeassistant"] = ha_mod
    if ha_exc is None:
        ha_exc = types.ModuleType("homeassistant.exceptions")

        class _HomeAssistantError(Exception):
            pass

        ha_exc.HomeAssistantError = _HomeAssistantError
        sys.modules["homeassistant.exceptions"] = ha_exc

    pkg = sys.modules.get("custom_components")
    if pkg is None:
        pkg = types.ModuleType("custom_components")
        pkg.__path__ = [str(ROOT / "custom_components")]
        sys.modules["custom_components"] = pkg
    lx = sys.modules.get("custom_components.lixiang_auto")
    if lx is None:
        lx = types.ModuleType("custom_components.lixiang_auto")
        lx.__path__ = [str(CC)]
        sys.modules["custom_components.lixiang_auto"] = lx

    from custom_components.lixiang_auto.li_api import LiApiClient, LiApiError
    return LiApiClient, LiApiError


class TestVssTemplatePaths:
    """vss/get-batch 模板路径拆分与 templateItems 解析。"""

    def _client(self, handler):
        LiApiClient, _ = _make_stub_li_api()
        cli = LiApiClient.__new__(LiApiClient)
        cli._vin = "HLX32XXXXXXXXXXXX"
        cli._get_scoped = lambda *a, **k: "mock-vss-token"
        cli._signed_call = handler
        return cli

    def test_splits_plain_and_template_paths(self):
        calls: list[dict] = []

        def fake_call(method, path, body, tok):
            payload = json.loads(body)
            calls.append(payload)
            if "paths" in payload:
                assert TPL_PATH not in payload["paths"], "模板路径不得放入 paths"
                return {
                    "items": [
                        {
                            "path": PLAIN_PATH,
                            "dp": {"value": "120", "tsFormat": "2026-12-28 12:00:00.000"},
                        }
                    ],
                    "templateItems": [],
                }
            if "templatePaths" in payload:
                assert payload["templatePaths"] == [
                    {"templatePath": TPL_PATH, "keyVars": {"AccountId": "100001"}}
                ]
                return {
                    "items": [],
                    "templateItems": [
                        {
                            "templatePath": TPL_PATH,
                            "keyVars": {"AccountId": "100001"},
                            "dp": {"value": "1", "tsFormat": "2026-12-28 12:30:23.312"},
                        }
                    ],
                }
            raise AssertionError(f"unexpected payload: {payload}")

        cli = self._client(fake_call)
        out = cli.get_vss_state([PLAIN_PATH, TPL_PATH], template_vars={"AccountId": "100001"})
        assert len(calls) == 2
        assert out[PLAIN_PATH] == {"value": "120", "ts": "2026-12-28 12:00:00"}
        assert out[TPL_PATH] == {"value": "1", "ts": "2026-12-28 12:30:23"}

    def test_skips_template_path_when_vars_missing(self):
        calls: list[dict] = []

        def fake_call(method, path, body, tok):
            payload = json.loads(body)
            calls.append(payload)
            assert "templatePaths" not in payload
            assert TPL_PATH not in payload.get("paths", [])
            return {
                "items": [{"path": PLAIN_PATH, "dp": {"value": "120", "tsFormat": "2026-12-28 12:00:00"}}],
                "templateItems": [],
            }

        cli = self._client(fake_call)
        out = cli.get_vss_state([PLAIN_PATH, TPL_PATH])
        assert len(calls) == 1
        assert PLAIN_PATH in out
        assert TPL_PATH not in out

    def test_template_batch_bisects_on_400(self):
        _, LiApiError = _make_stub_li_api()
        bad_tpl = "Vehicle.{{AccountId}}.CarSettings.Preference.InvalidKey"

        def fake_call(method, path, body, tok):
            payload = json.loads(body)
            entries = payload.get("templatePaths") or []
            paths = [e["templatePath"] for e in entries]
            if bad_tpl in paths:
                raise LiApiError("HTTP 400 invalid_path")
            return {
                "items": [],
                "templateItems": [
                    {
                        "templatePath": TPL_PATH,
                        "keyVars": {"AccountId": "100001"},
                        "dp": {"value": "1", "tsFormat": "2026-12-28 12:30:23"},
                    }
                ],
            }

        cli = self._client(fake_call)
        out = cli.get_vss_state([bad_tpl, TPL_PATH], template_vars={"AccountId": "100001"})
        assert TPL_PATH in out and out[TPL_PATH]["value"] == "1"
        assert bad_tpl not in out


class TestExtractOwnerAccountId:
    """从 Vehicle.Account.Cloud.VehicleAccounts 提取车主 AccountId。"""

    def setup_method(self):
        self.fn = _load_extract_owner_fn()

    def test_prefers_owner_role_over_sharer(self):
        raw = json.dumps({
            "200002": {"role": "control-sharer", "bindAtStamp": 2},
            "100001": {"role": "X01-owner", "bindAtStamp": 1},
            "300003": {"role": "control-sharer", "bindAtStamp": 3},
        })
        assert self.fn(raw) == "100001"

    def test_falls_back_to_first_key_when_no_owner_role(self):
        assert self.fn({"900001": {"role": "member"}}) == "900001"

    def test_handles_list_and_invalid_inputs(self):
        assert self.fn([
            {"accountId": "200002", "role": "sharer"},
            {"accountId": "100001", "role": "owner"},
        ]) == "100001"
        assert self.fn(None) is None
        assert self.fn("") is None
        assert self.fn("{not-json") is None


class TestCltcWltcTranslation:
    """CarSettings.Preference.CLTCWLTC 翻译验证。"""

    @pytest.mark.parametrize("raw,expected", [
        ("1", "WLTC"),
        (1, "WLTC"),
        ("0", "CLTC"),
        (0, "CLTC"),
    ])
    def test_translates_cltc_wltc(self, raw, expected):
        import translations as tr
        assert tr.translate(TPL_PATH, raw) == expected


class TestFrontendDynamicRangeSwitch:
    """前端卡片（单文件包 lixiang-all.js）按工况自动切换 WLTC / CLTC。"""

    def test_shell_skips_reimporting_autobind_when_already_loaded(self):
        shell = (CARDS / "lixiang-app.js").read_text(encoding="utf-8")
        assert "if (window.LixiangAutoBind) return;" in shell, (
            "lixiang-app.js 必须在 window.LixiangAutoBind 已存在时跳过动态 import，"
            "否则不带 ?v= 的 lixiang-auto-bind.js 可能命中旧缓存覆盖新版绑定表"
        )

    def test_bundled_cards_switch_between_wltc_and_cltc(self):
        if not shutil.which("node"):
            pytest.skip("未安装 node")
        script = f"""
globalThis.window = globalThis;
const defs = {{}};
globalThis.customElements = {{ get: (n) => defs[n], define: (n, c) => {{ defs[n] = c; }} }};
globalThis.HTMLElement = class {{ constructor() {{}} attachShadow() {{ return {{ firstChild: null, appendChild() {{}} }}; }} }};
globalThis.Image = class {{}};
globalThis.matchMedia = () => ({{ matches: false, addEventListener() {{}} }});
globalThis.document = {{ createElement: () => ({{ innerHTML: "", querySelector: () => ({{}}) }}) }};
Object.defineProperty(globalThis, "navigator", {{ value: {{ userAgent: "" }}, configurable: true }});
globalThis.localStorage = {{ getItem: () => null, setItem: () => {{}} }};
globalThis.location = {{ pathname: "/", href: "http://localhost/" }};
globalThis.history = {{ state: null, pushState: () => {{}}, back: () => {{}} }};
await import("file://{BUNDLE}");

const mk = (name) => ({{ platform: "lixiang_auto", original_name: name, device_id: "d1" }});
const ENT = {{
  "sensor.bat": mk("电池电量"),
  "sensor.rt_c": mk("总续航(CLTC)"),
  "sensor.re_c": mk("纯电续航(CLTC)"),
  "sensor.rf_c": mk("燃油续航(CLTC)"),
  "sensor.rt_w": mk("总续航(WLTC)"),
  "sensor.re_w": mk("纯电续航(WLTC)"),
  "sensor.rf_w": mk("燃油续航(WLTC)"),
  "sensor.ce_c": mk("充电效率(CLTC)"),
  "sensor.ce_w": mk("充电效率(WLTC)"),
  "sensor.mode": mk("续航显示工况"),
}};
const makeHass = (modeVal) => ({{
  entities: Object.fromEntries(Object.entries(ENT).map(([k,v]) => [k, Object.assign({{entity_id: k}}, v)])),
  states: {{
    "sensor.bat": {{ state: "70" }},
    "sensor.rt_c": {{ state: "500.0" }},
    "sensor.re_c": {{ state: "150" }},
    "sensor.rf_c": {{ state: "350" }},
    "sensor.rt_w": {{ state: "420.0" }},
    "sensor.re_w": {{ state: "125" }},
    "sensor.rf_w": {{ state: "295" }},
    "sensor.ce_c": {{ state: "44" }},
    "sensor.ce_w": {{ state: "37" }},
    "sensor.mode": {{ state: modeVal }},
  }},
  devices: {{}},
}});

const Home = defs["lixiang-app-home"];
const Overview = defs["lixiang-overview-card"];
const Charge = defs["lixiang-charge-page"];

const h = new Home(); h._config = {{}};
const o = new Overview(); o._config = {{}};
const c = new Charge(); c._config = {{}};

// 1. WLTC（字符串及裸值 "1"）
for (const m of ["WLTC", "1"]) {{
  h._hass = makeHass(m); o._hass = makeHass(m); c._hass = makeHass(m);
  if (h._rangeEid("range_elec", "wltc_elec") !== "sensor.re_w") throw new Error("home elec WLTC");
  if (h._rangeEid("range_fuel", "wltc_fuel") !== "sensor.rf_w") throw new Error("home fuel WLTC");
  if (o.fmt(o._rangeField("range_elec", "wltc_elec")) !== "125") throw new Error("overview elec WLTC");
  if (o.fmt(o._rangeField("range_total", "wltc_total")) !== "420") throw new Error("overview total WLTC");
  if (c._powerEid() !== "sensor.ce_w") throw new Error("charge eff WLTC");
}}

// 2. CLTC / unavailable 回退 CLTC
for (const m of ["CLTC", "0", "unavailable"]) {{
  h._hass = makeHass(m); o._hass = makeHass(m); c._hass = makeHass(m);
  if (h._rangeEid("range_elec", "wltc_elec") !== "sensor.re_c") throw new Error("home elec CLTC");
  if (o.fmt(o._rangeField("range_elec", "wltc_elec")) !== "150") throw new Error("overview elec CLTC");
  if (c._powerEid() !== "sensor.ce_c") throw new Error("charge eff CLTC");
}}

// 3. 手填配置优先于自动切换
h._config = {{ range_elec: "sensor.re_c" }}; h._hass = makeHass("WLTC");
if (h._rangeEid("range_elec", "wltc_elec") !== "sensor.re_c") throw new Error("home manual override");
o._config = {{ entities: {{ range_elec: "sensor.re_c" }} }}; o._hass = makeHass("WLTC");
if (o._rangeField("range_elec", "wltc_elec") !== "range_elec") throw new Error("overview manual override");
c._config = {{ power: "sensor.ce_c" }}; c._hass = makeHass("WLTC");
if (c._powerEid() !== "sensor.ce_c") throw new Error("charge manual override");

process.stdout.write("OK");
"""
        r = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            capture_output=True, text=True, timeout=30,
        )
        assert r.returncode == 0, r.stderr[:500]
        assert r.stdout.strip() == "OK"
