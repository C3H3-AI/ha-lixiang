"""Single-job synchronous relay. Run only in a Home Assistant executor."""

import json
import socket
import time
import uuid

from nacl.bindings import crypto_secretbox_easy

from .boxstream import BoxStreamReader, BoxStreamWriter
from .shs import ShsClient, ZERO_NONCE

SERVER_PUBLIC_KEY = bytes.fromhex(
    "bb3b185513026792a719ed7b4b63dc7868f46fbf537712e95d2e24db23fb79a4"
)
LIMIT = 1024 * 1024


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


def check_charge_history(history):
    """Accept the Scuttlebutt history that gates a sync.

    Some relays end it with a bare ``["SYNC"]`` sentinel; others (e.g. the
    cnhz2n01 gateway) return a plain list of job-list update rows
    (``_jobList_``) whose last element is a ``create`` row.  Both prove the
    handshake completed; reject only empty/unexpected payloads.
    """
    if not isinstance(history, list) or not history:
        raise ValueError("Incomplete charging sync")
    rows = history[:-1] if history[-1:] == ["SYNC"] else history
    for row in rows:
        if not (isinstance(row, list) and len(row) >= 4
                and isinstance(row[0], list) and len(row[0]) == 2
                and isinstance(row[0][0], str)):
            raise ValueError("Invalid charging history")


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
            # Keepalive pings are short (``["id", null, "ping", "", "", "", null]``)
            # and carry no src/dst/local.  Skip them instead of failing the wait.
            if isinstance(msg, list) and len(msg) >= 3 and msg[2] == "ping":
                continue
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

    def sync(self, auth, vin, token, *, charge_limit=False, route=None):
        self.connect(auth)
        terminal = auth.get("terminal") or "watch"
        self.src = (
            f"{terminal}.{vin}.{terminal}.{auth['account_id']}.vehCtrlService.vehCtrlJobList"
        )
        self.dst = f"clo.{terminal}.{vin}.{terminal}.vehCtrlService.vehCtrlJobList"
        if charge_limit or route == "charging":
            if terminal != "mob":
                raise ValueError("Unsupported charging terminal")
            # The spelling is part of the mobile protocol.
            self.src = f"mob.{vin}.mob.{auth['account_id']}.ChargingSerivce.vehCtlJobList"
            self.dst = f"clo.mob.{vin}.mob.metaJobService.remoteChargingControl"
        elif route:
            if terminal != "mob" or route not in (
                    "mobileVehSvm", "sentinelModeSetting", "sceneModeCtrl"):
                raise ValueError("Unsupported mobile job")
            service = "jobService" if route == "mobileVehSvm" else "metaJobService"
            self.src = f"mob.{vin}.mob.{auth['account_id']}.{service}.{route}"
            self.dst = f"clo.mob.{vin}.mob.metaJobService.{route}"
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
        history = self.pull()
        if charge_limit or route:
            # History always predates this command. Do not process it as a result.
            check_charge_history(history)
        elif history != ["SYNC"]:
            raise ValueError
        return pending


def open_socket(deadline, endpoint):
    return socket.create_connection(endpoint, timeout=min(10, remaining(deadline)))
