"""Serialize commands per entry and never replay a submitted job."""

import base64
from contextlib import contextmanager
import json
import logging
from threading import Lock
import time
import uuid

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from .auth import AuthorizationError, REAUTH, load_credentials, vss_token
from .gns import DEFAULT_GATEWAY
from .relay import Relay, open_socket, remaining

_LOGGER = logging.getLogger(__name__)


class _SyncFailure(Exception):
    """Connection established but channel synchronization failed."""


class ControlError(Exception):
    def __init__(self, message, code=None, detail="", submitted=None):
        super().__init__(message)
        self.code = code
        # 车辆返回的原因（如「车辆已启动，不支持远程拍照」）——不进入 str()，
        # 由展示层决定怎么用（测试断言 str(err) 不含服务端 msg）。
        self.detail = detail
        # ★ 2026-12-23：命令是否【已提交】到车辆：
        #   True  = 已发出，但回执未确认（车辆可能已执行）
        #   False = 未发送（连接/授权/等待超时，车没收到）
        #   None  = 未分类（其它错误）
        # 用于展示层做「回读确认」（不再靠 message 字符串匹配）。
        self.submitted = submitted


def is_limit(key, data):
    return (key == "remote_charge_control" and isinstance(data, dict)
            and data.get("controlType") == "1" and "chargingLimit" in data)


def extra_route(key, data):
    if not isinstance(data, dict):
        return None
    if key == "remote_charge_control":
        # controlType 0 = 启停充电（statusControlRequest：0=停止，非 0=开始）
        # App 的 destParams = mob.metaJobService.remoteChargingControl，
        # 与上限/保温/预约同走 charging 路由（ChargingSerivce.vehCtlJobList）。
        if data.get("controlType") == "0" and "statusControlRequest" in data:
            return "charging"
        if (data.get("controlType") == "2" and "batteryInsulation" in data
                or data.get("controlType") == "3" and "OrderChargingSwitch" in data):
            return "charging"
    if key == "sentinelModeSetting" and "sentinelSwitch" in data:
        return key
    if key == "mobileVehSvm" and data.get("vehImage") == "veh_svm_image":
        return key
    # 场景模式（App：remoteVehScene / closePetModeAndLock）：
    #   cmdKey = open / quit / quit_lock；cmdData = {timestamp, sceneMode}
    #   destParams = mob.metaJobService.sceneModeCtrl
    if key in ("open", "quit", "quit_lock") and "sceneMode" in data:
        return "sceneModeCtrl"
    return None


# 场景模式（App：remoteVehScene / closePetModeAndLock）：job 的 create 参数为
# **平铺**结构 {cmdKey, expireAt, timestamp, sceneMode, sign, payload}（无 cmdData 包裹）——
# 与 App 历史记录一致（App 在 hmi_platform=6 上另加 token，但那与 SS4 的 sign/payload 并存）。
_FLAT_JOB_KEYS = frozenset({"open", "quit", "quit_lock"})


def create_job(auth, key, data, source, node, vat_token="") -> tuple:
    now = int(time.time() * 1000)
    job = f"{key}_{now}{uuid.uuid4().hex[:2]}"
    params = dict(sorted((data or {}).items()))
    route = extra_route(key, data)
    ttl = 120000 if route == "mobileVehSvm" else 40000
    payload = {"exp": now + ttl, "rnd": job, "csn": auth["csn"], "uid": auth["uid"]}
    if key in _FLAT_JOB_KEYS and vat_token:
        # SS3（App 在 hmi_platform != "1" 的 X 系，如 L6）：平铺 + token（VAT），无 sign/payload。
        # App 历史 create：{cmdKey, expireAt, timestamp, sceneMode, token}
        initial = {
            **params,
            "cmdKey": key,
            "expireAt": now + 30000,
            "token": vat_token,
        }
        change = [job, ["create", job, initial, now + ttl, ttl, False]]
        return job, [["_jobList_", change], now, source, node]
    if key in _FLAT_JOB_KEYS:
        # 平铺：params（timestamp/sceneMode）与 cmdKey 同级，不包在 cmdData 里
        signed = {
            **params,
            "cmdKey": key,
            "payload": dict(sorted(payload.items())),
        }
    else:
        signed = {
            "cmdData": params,
            "cmdKey": key,
            "payload": dict(sorted(payload.items())),
        }
    timing = {}
    if is_limit(key, data) or route == "charging":
        timing = {"timestamp": now, "expiresIn": 40}
        signed = dict(sorted({**signed, **timing}.items()))
    raw = json.dumps(
        signed, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()
    signature = auth["key"].sign(raw, ec.ECDSA(hashes.SHA256()))
    expiry = {"mobileVehSvm": 180000, "sentinelModeSetting": 70000}
    if key in _FLAT_JOB_KEYS:
        initial = {
            **params,
            "cmdKey": key,
            "expireAt": now + expiry.get(route, 30000),
            **timing,
            "sign": base64.b64encode(signature).decode(),
            "payload": payload,
        }
    else:
        initial = {
            "cmdKey": key,
            "expireAt": now + expiry.get(route, 40000 if timing else 30000),
            **timing,
            "cmdData": params,
            "sign": base64.b64encode(signature).decode(),
            "payload": payload,
        }
    change = [job, ["create", job, initial, now + ttl, ttl, False]]
    return job, [["_jobList_", change], now, source, node]


def result(updates, job):
    """Return True on an explicit success state for this job.

    Seat/AC jobs may return their terminal success as a ``progress`` update
    with ``code=0, success=true`` and never send a separate ``done`` update.
    Accept both record kinds; only an unambiguous success payload does so.
    """
    for update in updates:
        match update:
            case [["_jobList_", [ref, [kind, *args]]], *_] if ref == job and kind in ("done", "progress"):
                for part in reversed(args):
                    if isinstance(part, str):
                        part = json.loads(part)
                    if not isinstance(part, dict) or "code" not in part:
                        continue
                    code = part["code"]
                    if str(code) == "0" and part.get("success") is True:
                        return True
                    # ★ 2026-12-22：场景模式（xmode）progress 事件码 3029
                    #   "VEHICLE_SUCCESS_XMODE_PROGRESSING" = 还在执行中（App 的
                    #   history 全是 progress(3029) 之后才来 done(code=0 SUCCESS)）→
                    #   继续等 done，不要当失败。
                    if str(code) == "3029":
                        continue
                    if str(code) != "0" or part.get("success") is False:
                        safe = (
                            int(code)
                            if str(code).lstrip("-").isdigit() and len(str(code)) <= 6
                            else None
                        )
                        msg = part.get("msg") or ""
                        detail = msg.strip() if isinstance(msg, str) else ""
                        raise ControlError("LiMesh 车辆执行失败", safe, detail=detail)
                if kind == "done":
                    raise ValueError
    return False


class MeshControl:
    def __init__(self, path, vin, gateway=None, token_getter=None, refresh_main=None,
                 vat_getter=None):
        self.gateway = gateway
        self.path = path
        self.vin = vin
        self.lock = Lock()
        # 场景模式等 SS3 命令：job 用 VAT token（token 平铺）而不是 SS4 的 sign/payload。
        self._vat_getter = vat_getter
        # 动态 token 来源：vss_token 用当前的主 Bearer，而不是授权时保存的
        # 快照（主 Bearer 会过期 → id.lixiang.com 返回 login_required）。
        self._token_getter = token_getter
        # 主 Bearer 过期时的强制刷新回调（refresh_token / 密码重登）。
        self._refresh_main = refresh_main

    @contextmanager
    def _channel(self, deadline, auth, token, charging, route, check):
        gateway = self.gateway
        endpoint = gateway.resolve(timeout=min(5, remaining(deadline))) if gateway else DEFAULT_GATEWAY
        for attempt in range(2):
            check()
            sock = None
            try:
                sock = open_socket(deadline, endpoint)
                relay = Relay(sock, deadline)
                if charging:
                    pending = relay.sync(auth, self.vin, token, charge_limit=True)
                elif route:
                    pending = relay.sync(auth, self.vin, token, route=route)
                else:
                    pending = relay.sync(auth, self.vin, token)
            except Exception as exc:
                if sock is not None:
                    sock.close()
                if isinstance(exc, (ControlError, AuthorizationError)):
                    raise
                if not attempt and gateway is not None:
                    check()
                    updated = gateway.resolve(force=True, timeout=min(5, remaining(deadline)))
                    if updated != endpoint:
                        endpoint = updated
                        continue
                if sock is not None:
                    raise _SyncFailure from None
                raise
            # Submission is outside the reconnect handler. Never replay a job.
            with sock:
                yield relay, pending
            return

    def execute(self, key, data, poll, timeout, check):
        deadline = time.monotonic() + timeout
        submitted = False
        charging = is_limit(key, data)
        route = extra_route(key, data)
        stage = "授权检查"
        if not self.lock.acquire(timeout=timeout):
            raise ControlError("LiMesh 等待前一条命令超时，未发送")
        try:
            check()
            if not self.path.is_file():
                raise AuthorizationError(REAUTH)
            identity = self.path.stat()
            auth = load_credentials(self.path, self.vin)

            def _live_auth(a):
                if self._token_getter is None:
                    return a
                try:
                    live = self._token_getter()
                except Exception:
                    return a
                return {**a, "token": live} if isinstance(live, str) and live else a

            auth = _live_auth(auth)
            stage = "端口授权"
            try:
                token = vss_token(auth, self.vin, min(10, remaining(deadline)))
            except AuthorizationError:
                # 主 Bearer 过期 → 强制刷新（refresh_token / 重登）后再试一次
                if self._refresh_main is None:
                    raise
                try:
                    self._refresh_main()
                except Exception:
                    raise AuthorizationError(REAUTH) from None
                auth = _live_auth(auth)
                token = vss_token(auth, self.vin, min(10, remaining(deadline)))
            stage = "网关连接"
            with self._channel(deadline, auth, token, charging, route, check) as (relay, pending):
                stage = "任务准备"
                remaining(deadline)
                vat = ""
                if key in _FLAT_JOB_KEYS and self._vat_getter is not None:
                    try:
                        vat = self._vat_getter() or ""
                    except Exception:
                        vat = ""
                job, update = create_job(auth, key, data, relay.src, relay.node, vat)
                check()
                if (
                    self.path.stat().st_ino != identity.st_ino
                    or self.path.stat().st_mtime_ns != identity.st_mtime_ns
                ):
                    raise ControlError("LiMesh 授权已变更，未发送")
                submitted = True
                relay.message("res", pending, [update])
                response = {"requestId": job, "operationId": job, "cmdKey": key}
                if not poll:
                    return {**response, "msg": "已发送，未确认执行结果"}
                while True:
                    remaining(deadline)
                    if result(relay.pull(), job):
                        return {
                            **response,
                            "ok": True,
                            "pushState": 5,
                            "resultCode": 0,
                            "msg": "执行成功",
                            "resultMsg": "执行成功",
                        }
        except AuthorizationError:
            raise ControlError(REAUTH) from None
        except ControlError:
            raise
        except Exception as err:
            if isinstance(err, _SyncFailure):
                stage = "通道同步"
            if route and submitted:
                return {"ok": False, "status": "unconfirmed"}
            if charging and submitted:
                _LOGGER.warning("充电上限回执未确认 (%s)，只回读车辆状态", type(err).__name__)
                return {"ok": False, "status": "unconfirmed"}
            if charging:
                _LOGGER.warning("充电上限%s失败，未发送 (%s)", stage, type(err).__name__)
                raise ControlError(f"充电上限{stage}失败，未发送") from None
            _LOGGER.warning("LiMesh 执行失败: %s", type(err).__name__)
            if submitted:
                raise ControlError(
                    "LiMesh 执行结果未知，请核对车辆状态，未自动重试",
                    submitted=True,
                ) from None
            raise ControlError(
                "LiMesh 未发送，请检查连接和授权。手机退出登录后需重新授权。",
                submitted=False,
            ) from None
        finally:
            self.lock.release()
