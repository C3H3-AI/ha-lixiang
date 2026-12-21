"""Serialize commands per entry and never replay a submitted job."""

import base64
import json
import logging
from threading import Lock
import time
import uuid

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from .auth import AuthorizationError, REAUTH, load_credentials, vss_token
from .relay import Relay, open_socket, remaining

_LOGGER = logging.getLogger(__name__)


class ControlError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def create_job(auth, key, data, source, node):
    now = int(time.time() * 1000)
    job = f"{key}_{now}{uuid.uuid4().hex[:2]}"
    params = dict(sorted((data or {}).items()))
    payload = {"exp": now + 40000, "rnd": job, "csn": auth["csn"], "uid": auth["uid"]}
    signed = {
        "cmdData": params,
        "cmdKey": key,
        "payload": dict(sorted(payload.items())),
    }
    raw = json.dumps(
        signed, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()
    signature = auth["key"].sign(raw, ec.ECDSA(hashes.SHA256()))
    initial = {
        "cmdKey": key,
        "expireAt": now + 30000,
        "cmdData": params,
        "sign": base64.b64encode(signature).decode(),
        "payload": payload,
    }
    change = [job, ["create", job, initial, now + 40000, 40000, False]]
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
                    if str(code) != "0" or part.get("success") is False:
                        safe = (
                            int(code)
                            if str(code).lstrip("-").isdigit() and len(str(code)) <= 6
                            else None
                        )
                        raise ControlError("LiMesh 车辆执行失败", safe)
                if kind == "done":
                    raise ValueError
    return False


class MeshControl:
    def __init__(self, path, vin):
        self.path = path
        self.vin = vin
        self.lock = Lock()

    def execute(self, key, data, poll, timeout, check, dest_params=None):
        deadline = time.monotonic() + timeout
        submitted = False
        if not self.lock.acquire(timeout=timeout):
            raise ControlError("LiMesh 等待前一条命令超时，未发送")
        try:
            check()
            if not self.path.is_file():
                raise AuthorizationError(REAUTH)
            identity = self.path.stat()
            auth = load_credentials(self.path, self.vin)
            token = vss_token(auth, self.vin, min(10, remaining(deadline)))
            with open_socket(deadline) as sock:
                relay = Relay(sock, deadline)
                pending = relay.sync(auth, self.vin, token, dest_params=dest_params)
                job, update = create_job(auth, key, data, relay.src, relay.node)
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
            _LOGGER.warning("LiMesh 执行失败: %s: %s", type(err).__name__, err)
            if submitted:
                raise ControlError(
                    "LiMesh 执行结果未知，请核对车辆状态，未自动重试"
                ) from None
            raise ControlError(
                "LiMesh 未发送，请检查连接和授权。手机退出登录后需重新授权。"
            ) from None
        finally:
            self.lock.release()
