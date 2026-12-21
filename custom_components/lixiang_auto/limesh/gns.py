"""VIN-scoped LiMesh discovery. All I/O runs in the executor."""

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time

DEFAULT_GATEWAY = ("iot-cloud-proxy-service-cell0.chehejia.com", 11026)
SERVICE = "limesh-cloud-proxy-shs"
INTERVAL = 10


def select_gateway(data):
    """Match the APK's first matching instance and first address, in server order."""
    for service in data["serviceList"]:
        if service.get("serviceName") != SERVICE:
            continue
        instances = service["serviceInstanceList"]
        if not instances:
            continue
        address = instances[0]["addressInfo"][0]
        host = address["host"].lower().rstrip(".")
        port = address["port"]
        if (
            len(host) > 253
            or not re.fullmatch(
                r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:chehejia|lixiang)\.com",
                host,
            )
            or type(port) is not int
            or not 1 <= port <= 65535
        ):
            raise ValueError("Invalid gateway")
        return host, port
    raise ValueError("Missing gateway")


class Gateway:
    def __init__(self, api, path, vin):
        self.api = api
        self.vin = vin
        self.path = path.with_suffix(".gns.json")
        self.key = hashlib.sha256(vin.encode()).hexdigest()
        self.lock = threading.Lock()
        self.endpoint = DEFAULT_GATEWAY
        self.source = "default"
        self.loaded = False
        self.last = float("-inf")
        self.records = {}

    def _load(self):
        if self.loaded:
            return
        self.loaded = True
        try:
            if self.path.is_symlink() or self.path.stat().st_size > 4 * 1024 * 1024:
                return
            records = json.loads(self.path.read_bytes())
            self.records = {
                k: v for k, v in records.items() if re.fullmatch("[0-9a-f]{64}", k)
            }
            self.endpoint = select_gateway(self.records[self.key])
            self.source = "cache"
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            pass

    def _save(self, data):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        records = {**self.records, self.key: data}
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as f:
                tmp = Path(f.name)
                f.write(
                    json.dumps(
                        records, ensure_ascii=False, separators=(",", ":")
                    ).encode()
                )
            os.replace(tmp, self.path)
            self.records = records
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)

    def refresh(self):
        return self.resolve(force=True)

    def resolve(self, *, force=False, timeout=5):
        """Keep the last valid response on errors. Never refresh login or send jobs."""
        api = self.api
        with self.lock:
            self._load()
            if not force and time.monotonic() - self.last < INTERVAL:
                return self.endpoint
            if (
                not api.mesh_enabled
                or api._mesh_closed
                or api._vin != self.vin
                or not re.fullmatch("[A-Za-z0-9]{17}", self.vin)
            ):
                return self.endpoint
            ticket = api._guard.snapshot()
            self.last = time.monotonic()
            try:
                result = api.get_vehicle_gns(self.vin, timeout)
                if type(result.get("code")) is not int or result["code"] != 0:
                    raise ValueError
                data = result["data"]
                endpoint = select_gateway(data)
                api._guard.assert_current(ticket)
                if (
                    api._mesh_closed
                    or not api.mesh_enabled
                    or api._vin != self.vin
                ):
                    return self.endpoint
            except Exception:
                # HTTP exceptions can include the VIN and the private query string.
                self.source = "default" if self.source == "default" else "cache"
                return self.endpoint
            self.endpoint = endpoint
            self.source = "gns"
            if self.records.get(self.key) != data:
                try:
                    self._save(data)
                except (OSError, UnicodeError):
                    pass
            return endpoint
