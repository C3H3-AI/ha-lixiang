"""Single-job synchronous relay. Run only in a Home Assistant executor."""

import json
import socket
import time
import uuid

from nacl.bindings import crypto_secretbox_easy

from .boxstream import BoxStreamReader, BoxStreamWriter
from .shs import ShsClient, ZERO_NONCE

HOST = "li-mesh-gateway-cnbj2d01-a.chehejia.com"
SERVER_PUBLIC_KEY = bytes.fromhex(
    "bb3b185513026792a719ed7b4b63dc7868f46fbf537712e95d2e24db23fb79a4"
)
LIMIT = 1024 * 1024

#: App 的 destParams（XControlDestParamsConst，JADX 实证 2026-12-21）：
#: 走 metaJobService 多目标通道的命令必须带对应 destParams，
#: 服务端按它路由到独立的 RMetaJobList；普通 vehCtrlService 命令 destParams=None。
DEST_PARAMS = {
    "sentinelModeSetting": "mob.metaJobService.sentinelModeSetting",
    "sceneModeCtrl": "mob.metaJobService.sceneModeCtrl",
    "CarKeyAIStatusAndInteractiveOpen": "mob.metaJobService.CarKeyAIStatusAndInteractive",
    "CarKeyAIStatusAndInteractiveClose": "mob.metaJobService.CarKeyAIStatusAndInteractive",
    "MoveOffOnTimeData": "mob.metaJobService.MoveOffOnTimeData",
    "ReserveFridgeData": "mob.metaJobService.ReserveFridgeData",
    "mobAdControl": "mob.metaJobService.mobAdControl",
}

#: destParams → destJobSourceUri 的服务后缀（LXUriUtils.destJobSourceUri，
#: JADX 实证）。未列出的 destParams 用 "remoteChargingControl" 兜底，
#: 与 App 逻辑一致。
_DEST_PARAMS_SUFFIX = {
    "mob.metaJobService.mobileVehSvm": ".jobService.mobileVehSvm",
    "mob.metaJobService.sentinelModeSetting": ".metaJobService.sentinelModeSetting",
    "mob.metaJobService.sceneModeCtrl": ".metaJobService.sceneModeCtrl",
    "mob.metaJobService.CarKeyAIStatusAndInteractive": ".metaJobService.CarKeyAIStatusAndInteractive",
    "mob.metaJobService.MoveOffOnTimeData": ".metaJobService.MoveOffOnTimeData",
    "mob.metaJobService.ReserveFridgeData": ".metaJobService.ReserveFridgeData",
    "mob.metaJobService.mobAdControl": ".metaJobService.mobAdControl",
}


def dest_job_uris(terminal, vin, account_id, dest_params):
    """按 App 的 destJobSourceUri/jobOtherDestUri 生成 (source, dest) URI。

    返回 None 表示走普通 vehCtrlService.vehCtrlJobList 通道。
    """
    if not dest_params:
        return None
    src = f"{terminal}.{vin}.{terminal}.{account_id}"
    suffix = _DEST_PARAMS_SUFFIX.get(dest_params, ".vehCtrlService.remoteChargingControl")
    dst = f"clo.{terminal}.{vin}.{dest_params}"
    return src + suffix, dst


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def frame(value):
    payload = json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()
    n = len(payload)
    if n > LIMIT:
        raise ValueError
    prefix = bytearray()
    while n >= 128:
        prefix.append(128 | (n & 127))
        n >>= 7
    return bytes(prefix) + bytes([n]) + payload


class Relay:
    def __init__(self, sock, deadline):
        self.sock = sock
        self.deadline = deadline
        self.buffer = bytearray()
        self.local = "py" + uuid.uuid4().hex[:8]
        self.remote = ""
        self.node = "watch-py-" + uuid.uuid4().hex[:8]

    def exact(self, n):
        data = bytearray()
        while len(data) < n:
            self.sock.settimeout(remaining(self.deadline))
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise EOFError
            data.extend(chunk)
        return bytes(data)

    def connect(self, auth):
        jwt = (auth["iot2"] + "." + auth["app_device_id"]).encode()
        client = ShsClient(auth["app_key"], SERVER_PUBLIC_KEY, jwt=jwt)
        self.sock.sendall(client.client_challenge())
        client.accept_server_challenge(self.exact(64))
        proof = client.create_auth()
        header = crypto_secretbox_easy(
            len(jwt).to_bytes(2, "little"), ZERO_NONCE, client.state.box_key_auth
        )
        self.sock.sendall(header + proof)
        client.accept_server_accept(self.exact(80))
        keys = client.session_keys()
        self.writer = BoxStreamWriter(
            self.sock, keys["encrypt_key"], keys["encrypt_nonce"]
        )
        self.reader = BoxStreamReader(
            self.sock, keys["decrypt_key"], keys["decrypt_nonce"]
        )

    def send(self, value):
        self.sock.settimeout(remaining(self.deadline))
        self.writer.write(frame(value))

    def recv(self):
        while True:
            size = 0
            for i, b in enumerate(self.buffer):
                if i >= 4:
                    raise ValueError
                size |= (b & 127) << (7 * i)
                if size > LIMIT:
                    raise ValueError
                if b < 128:
                    end = i + 1 + size
                    if len(self.buffer) >= end:
                        value = json.loads(self.buffer[i + 1 : end])
                        del self.buffer[:end]
                        return value
                    break
            self.sock.settimeout(remaining(self.deadline))
            chunk = self.reader.read()
            if not chunk:
                raise EOFError
            self.buffer.extend(chunk)

    def message(self, kind, *args, meta=None):
        mid = str(uuid.uuid4())
        self.send(
            [mid, meta or {}, kind, self.src, self.dst, self.local, self.remote, *args]
        )
        return mid

    def receive(self, kind, request=None):
        while True:
            msg = self.recv()
            if (
                not isinstance(msg, list)
                or len(msg) < 8
                or msg[3:5] != [self.dst, self.src]
                or msg[6] != self.local
            ):
                raise ValueError
            if self.remote and msg[5] != self.remote:
                raise ValueError
            if msg[2] == kind and (request is None or msg[7] == request):
                return msg
            if msg[2] not in ("req", "res"):
                raise ValueError
            # The peer may request another outbound update while we await a pull.
            # This session sends exactly one job, so leave that request pending.

    def pull(self):
        mid = self.message("req", None)
        return self.receive("res", mid)[8]

    def sync(self, auth, vin, token, dest_params=None):
        self.connect(auth)
        terminal = auth.get("terminal") or "watch"
        uris = dest_job_uris(terminal, vin, auth["account_id"], dest_params)
        if uris is not None:
            # metaJobService 多目标通道：src/dst 都换成该目标服务的独立 jobList
            self.src, self.dst = uris
        else:
            self.src = (
                f"{terminal}.{vin}.{terminal}.{auth['account_id']}.vehCtrlService.vehCtrlJobList"
            )
            self.dst = f"clo.{terminal}.{vin}.{terminal}.vehCtrlService.vehCtrlJobList"
        self.send(
            {
                "incomingFilterConfig": {"allow": [f"/^{terminal}.*/"]},
                "receivingIdleTimeout": 30000,
                "extra": {
                    "currentVin": vin,
                    "deviceId": auth["app_device_id"],
                    "deviceType": terminal,
                    "domain": terminal,
                },
            }
        )
        self.recv()
        mid = self.message("open", None, meta={"token": token})
        peer = self.receive("open")
        self.remote = peer[5]
        if not self.remote:
            raise ValueError
        self.receive("res", mid)
        self.message("res", peer[0], [{"id": self.node, "clock": {self.node: 0}}])
        self.message("res", self.receive("req")[0], ["SYNC"])
        pending = self.receive("req")[0]
        if self.pull() != ["SYNC"]:
            raise ValueError
        return pending


def open_socket(deadline):
    return socket.create_connection((HOST, 11026), timeout=min(10, remaining(deadline)))
