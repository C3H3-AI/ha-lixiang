"""服务输入 schema（vol.Schema）—— ★ 2026-12-18 新增。

此前 14 个服务（lixiang_auto.*）都没有 schema：HA 不做任何参数校验，
用户在自动化里传错字段/类型时，只会在 handler 里默默地拿不到值
（比如 year 传 "2026" 还被 int() 兜住，但传 "abc" 就直接炸在深一点的地方）。

本模块集中定义每个服务的 Schema：
  · extra=vol.ALLOW_EXTRA —— 老脚本/自动化里的多余字段不报错（不破坏兼容）
  · 类型宽松（Coerce(int) 等）—— 接受 "2026" / 2026 两种写法
  · 必填严格对齐 services.yaml 的 required 语义 + handler 的实际要求

用法（__init__.py::async_register_services 里）：
    from .service_schemas import SERVICE_SCHEMAS
    hass.services.async_register(DOMAIN, SERVICE_REFRESH, _handle_refresh,
                                 schema=SERVICE_SCHEMAS[SERVICE_REFRESH])
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.helpers import config_validation as cv

# 所有服务共用的可选 vin 字段（多车时限定目标车辆）
_VIN = vol.Optional("vin")


def _id_value():
    """必填 id（config_id 等）：接受 int/str，但拒绝 None/空串。

    避免 vol.Coerce(str) 把 None 静默转成 "None"（会被当合法 id 传下去）。
    """
    def _check(v):
        if v is None or str(v).strip() == "" or str(v) == "None":
            raise vol.Invalid("不能为空")
        return str(v)
    return vol.All(vol.Any(vol.Coerce(int), cv.string), _check)


def _opt(schema):
    """可选字段的值也允许 None（HA 表单/模板求值可能给 None）。

    若不给 None 留口：cv.string 会把 None 变成字符串 "None"
    （如 charging_type: None → "None" → 被当类型分支解析错），
    vol.All(vol.Coerce(int), ...) 会直接抛错。None 保留给 handler 按「未传」处理。
    """
    return vol.Any(None, schema)

# ── 各服务 ─────────────────────────────────────────────────────────────

SCHEMA_REFRESH = vol.Schema({_VIN: _opt(cv.string)}, extra=vol.ALLOW_EXTRA)
SCHEMA_WAKEUP = vol.Schema({_VIN: _opt(cv.string)}, extra=vol.ALLOW_EXTRA)
SCHEMA_DUMP_ABILITY = vol.Schema({_VIN: _opt(cv.string)}, extra=vol.ALLOW_EXTRA)
SCHEMA_DUMP_REALTIME_STATE = vol.Schema({_VIN: _opt(cv.string)}, extra=vol.ALLOW_EXTRA)
SCHEMA_PROBE_SEND_CMD = vol.Schema(
    {vol.Optional("entry_id"): _opt(cv.string)}, extra=vol.ALLOW_EXTRA)

SCHEMA_GET_TRAVEL = vol.Schema(
    {
        _VIN: _opt(cv.string),
        vol.Optional("year"): _opt(vol.All(vol.Coerce(int), vol.Range(min=2019, max=2100))),
        vol.Optional("month"): _opt(vol.All(vol.Coerce(int), vol.Range(min=1, max=12))),
        vol.Optional("start_date"): _opt(cv.string),
        vol.Optional("end_date"): _opt(cv.string),
    },
    extra=vol.ALLOW_EXTRA,
)

SCHEMA_GET_CHARGE = vol.Schema(
    {
        _VIN: _opt(cv.string),
        vol.Optional("dt"): _opt(cv.string),
        # handler 里 ctype 既可能是 "1"/1 又可能是 "all"/0（见 _handle_get_charge）
        vol.Optional("charging_type"): _opt(vol.Any(vol.Coerce(int), cv.string)),
    },
    extra=vol.ALLOW_EXTRA,
)

SCHEMA_GET_SVM_PHOTO = vol.Schema(
    {
        _VIN: _opt(cv.string),
        vol.Optional("time"): _opt(cv.string),
        # 方位列表（["Front","Rear"]）或单字符串都行
        vol.Optional("angles"): _opt(vol.Any([cv.string], cv.string)),
        # handler 读 car_type（未写进 services.yaml，但确实在用）
        vol.Optional("car_type"): _opt(cv.string),
    },
    extra=vol.ALLOW_EXTRA,
)

SCHEMA_GET_SENTINEL_VIDEOS = vol.Schema(
    {
        _VIN: _opt(cv.string),
        vol.Optional("limit"): _opt(vol.All(vol.Coerce(int), vol.Range(min=1, max=100))),
    },
    extra=vol.ALLOW_EXTRA,
)

SCHEMA_GET_FILE_URLS = vol.Schema(
    {
        # 必填：filekey 列表（或逗号分隔字符串）
        vol.Required("file_keys"): vol.Any([cv.string], cv.string),
        _VIN: _opt(cv.string),
    },
    extra=vol.ALLOW_EXTRA,
)

SCHEMA_CREATE_TASK = vol.Schema(
    {
        vol.Required("name"): cv.string,
        # actions 必填（build_task_payload 校验：非空列表）
        vol.Required("actions"): vol.Any([dict], cv.string),
        vol.Optional("conditions"): _opt(vol.Any([dict], cv.string)),
        vol.Optional("automate"): _opt(cv.boolean),
        vol.Optional("voice_execute"): _opt(cv.boolean),
        vol.Optional("run_once"): _opt(cv.boolean),
        vol.Optional("enabled"): _opt(cv.boolean),
        _VIN: _opt(cv.string),
    },
    extra=vol.ALLOW_EXTRA,
)

SCHEMA_GET_TASKS = vol.Schema({_VIN: _opt(cv.string)}, extra=vol.ALLOW_EXTRA)

SCHEMA_UPDATE_TASK = vol.Schema(
    {
        vol.Required("config_id"): _id_value(),
        vol.Optional("name"): _opt(cv.string),
        vol.Optional("conditions"): _opt(vol.Any([dict], cv.string)),
        vol.Optional("actions"): _opt(vol.Any([dict], cv.string)),
        vol.Optional("automate"): _opt(cv.boolean),
        vol.Optional("voice_execute"): _opt(cv.boolean),
        vol.Optional("run_once"): _opt(cv.boolean),
        vol.Optional("enabled"): _opt(cv.boolean),
        _VIN: _opt(cv.string),
    },
    extra=vol.ALLOW_EXTRA,
)

SCHEMA_DELETE_TASK = vol.Schema(
    {
        vol.Required("config_id"): _id_value(),
        _VIN: _opt(cv.string),
    },
    extra=vol.ALLOW_EXTRA,
)

#: 服务名常量来自 const —— 但为避免循环 import，本表以字符串服务名为主键，
#  __init__.py 里的 SERVICE_* 常量值与此严格一致（有测试守卫）。
SERVICE_SCHEMAS: dict[str, vol.Schema] = {
    "refresh": SCHEMA_REFRESH,
    "wakeup": SCHEMA_WAKEUP,
    "dump_ability": SCHEMA_DUMP_ABILITY,
    "dump_realtime_state": SCHEMA_DUMP_REALTIME_STATE,
    "probe_send_command": SCHEMA_PROBE_SEND_CMD,
    "get_travel": SCHEMA_GET_TRAVEL,
    "get_charge": SCHEMA_GET_CHARGE,
    "get_svm_photo": SCHEMA_GET_SVM_PHOTO,
    "get_sentinel_videos": SCHEMA_GET_SENTINEL_VIDEOS,
    "get_file_urls": SCHEMA_GET_FILE_URLS,
    "create_task": SCHEMA_CREATE_TASK,
    "get_tasks": SCHEMA_GET_TASKS,
    "update_task": SCHEMA_UPDATE_TASK,
    "delete_task": SCHEMA_DELETE_TASK,
}
