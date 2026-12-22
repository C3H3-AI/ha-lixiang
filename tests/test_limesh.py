"""Offline transport, authorization and command routing tests with synthetic data."""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import importlib
import json
from pathlib import Path
import sys
import time
import types
from unittest.mock import MagicMock
import urllib.parse

from cryptography import x509
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import ec
import pytest

from limesh import auth, client, relay


def profile(vin):
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    h = hashlib.sha256(f"test:{vin[-8:]}".encode()).digest()
    binding = hashlib.sha256(h + vin.encode()).hexdigest()
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "test")])
    san = x509.UniformResourceIdentifier(
        f"spiffe://likey.chj.cloud/li/device/demo/{auth.CLIENT}/test/csnVct/{binding}/1"
    )
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(16)
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([san]), False)
        .sign(key, hashes.SHA256())
    )
    return dict(
        account_id="1",
        uid="test",
        app_device_id="demo",
        csn="10",
        token="dummy",
        iot2="dummy",
        app_key=base64.b64encode(bytes(32)).decode(),
        key_pem=key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode(),
        cert_pem=cert.public_bytes(serialization.Encoding.PEM).decode(),
    )


def test_import_rotation_and_signature(tmp_path):
    path = tmp_path / "entry.json"
    staged = path.with_suffix(".pending.json")
    staged.write_text(json.dumps(profile("demo")))
    auth.import_credentials(path, "demo")
    original = path.read_bytes()
    for invalid in (
        profile("other"),
        dict(profile("demo"), account_id="2"),
        dict(profile("demo"), csn="11"),
    ):
        staged.write_text(json.dumps(invalid))
        with pytest.raises(auth.AuthorizationError):
            auth.import_credentials(path, "demo")
        assert path.read_bytes() == original
    staged.write_text(json.dumps(profile("demo")))
    auth.import_credentials(path, "demo")
    assert path.read_bytes() != original
    credentials = auth.load_credentials(path, "demo")
    data = {"z": "中文", "a": 1}
    job, update = client.create_job(credentials, "test", data, "source", "node")
    initial = update[0][1][1][2]
    assert initial["payload"]["rnd"] == job and initial["cmdData"] == data
    signed = {k: initial[k] for k in ("cmdData", "cmdKey", "payload")}
    expected = json.dumps(
        signed, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()
    credentials["key"].public_key().verify(
        base64.b64decode(initial["sign"]), expected, ec.ECDSA(hashes.SHA256())
    )


def test_result_filters():
    def event(job, kind, payload):
        return [
            ["_jobList_", [job, [kind, None, json.dumps(payload)]]],
            1,
            "src",
            "node",
        ]

    ok = {"code": 0, "success": True}
    unrelated = [
        [["_meta_", []], 1, "src", "node"],
        event("other", "done", ok),
    ]
    assert not client.result(unrelated, "id")
    # AC/seat commands can terminate with a success progress update and no separate done.
    assert client.result(unrelated + [event("id", "progress", ok)], "id")
    assert client.result(unrelated + [event("id", "done", ok)], "id")
    with pytest.raises(client.ControlError) as err:
        client.result([event("id", "done", {"code": 2001, "msg": "private"})], "id")
    assert err.value.code == 2001 and "private" not in str(err.value)
    # 车辆原因放在 detail 属性（不进 str）；展示层可选用
    assert err.value.detail == "private"


def test_frames():
    stream = relay.Relay(MagicMock(), time.monotonic() + 10)
    stream.reader = MagicMock()
    encoded = relay.frame(["车" * 200]) + relay.frame([1])
    stream.reader.read.side_effect = [encoded[:1], encoded[1:7], encoded[7:]]
    assert stream.recv() == ["车" * 200]
    assert stream.recv() == [1]


def test_handshake(monkeypatch):
    stream = relay.Relay(MagicMock(), time.monotonic() + 10)
    sent = []
    stream.connect = MagicMock()
    stream.send = sent.append

    def incoming():
        yield {}

        def peer(kind, *args):
            return [
                "peer",
                {},
                kind,
                stream.dst,
                stream.src,
                "remote",
                stream.local,
                *args,
            ]

        yield peer("open", None)
        yield peer("res", sent[1][0], [])
        yield peer("req", None)
        yield peer("req", None)
        yield peer("res", "unrelated", [])
        yield peer("res", sent[-1][0], ["SYNC"])
        yield peer("req", None)
        yield peer("res", sent[-1][0], ["result"])

    stream.recv = incoming().__next__
    assert (
        stream.sync({"account_id": "1", "app_device_id": "demo"}, "demo", "dummy")
        == "peer"
    )
    assert sent[-1][6] == "remote" and sent[-2][8] == ["SYNC"]
    assert stream.pull() == ["result"]


def test_no_replay(tmp_path, monkeypatch):
    path = tmp_path / "entry.json"
    path.write_text(json.dumps(profile("demo")))
    monkeypatch.setattr(client, "vss_token", lambda *_: "fake")
    monkeypatch.setattr(client, "open_socket", MagicMock())
    stream = MagicMock()
    stream.src = "test"
    stream.node = "node"
    stream.pull.side_effect = TimeoutError("private")
    monkeypatch.setattr(client, "Relay", lambda *_: stream)
    control = client.MeshControl(path, "demo")
    with pytest.raises(client.ControlError, match="未知") as err:
        control.execute("test", {}, True, 3, lambda: None)
    assert "private" not in str(err.value)
    stream.message.assert_called_once()
    assert "ok" not in control.execute("test", {}, False, 3, lambda: None)
    assert stream.pull.call_count == 1


@pytest.fixture
def api_module(monkeypatch):
    pkg = types.ModuleType("mesh_fixture")
    pkg.__path__ = [
        str(Path(__file__).resolve().parents[1] / "custom_components" / "lixiang_auto")
    ]
    monkeypatch.setitem(sys.modules, pkg.__name__, pkg)
    monkeypatch.setitem(
        sys.modules,
        "homeassistant.exceptions",
        types.SimpleNamespace(HomeAssistantError=Exception),
    )
    return importlib.import_module("mesh_fixture.li_api")


@pytest.mark.parametrize(
    "key",
    [
        # JOB 类（destParams → metaJobService）：控制通道=limesh 时走 LiMesh
        "remote_charge_control",
        "sentinelModeSetting",
        "mobileVehSvm",
    ],
)
def test_routing_and_readonly(api_module, key):
    m = api_module
    api = m.LiApiClient.__new__(m.LiApiClient)
    api._guard = MagicMock(spec=["snapshot", "assert_current"])
    api._vin = "demo"
    entry = types.SimpleNamespace(options={})
    mesh = MagicMock(vin="demo")
    api.configure_mesh(mesh, entry)
    baseline = m.job_channel_readonly_attrs(key)
    assert m.job_channel_readonly_attrs(key, api) == baseline
    entry.options = {"control_channel": "limesh"}
    assert m.job_channel_readonly_attrs(key, api) == {}
    data = {"test": 1}
    api.send_command(key, data)
    assert mesh.execute.call_args.args[:3] == (key, data, True)
    api.send_vehicle_command(key, data, poll=False)
    assert mesh.execute.call_args.args[:3] == (key, data, False)
    check = mesh.execute.call_args.args[-1]
    check()
    entry.options = {"control_channel": "default"}
    with pytest.raises(Exception, match="未发送"):
        check()
    assert m.job_channel_readonly_attrs(key, api) == baseline
    if baseline:
        with pytest.raises(m.LiChannelNotSupported):
            api.send_command_raw(key, data)


@pytest.mark.parametrize("status", [200, 302])
def test_gns_read_only_transport(api_module, monkeypatch, status):
    api = api_module.LiApiClient.__new__(api_module.LiApiClient)
    api._vin = "A" * 17
    api._key_id = api._xdev = api._app_token = api._main_bearer = "fixture"
    api._hac = bytes(32)
    api.configure_mesh(None, types.SimpleNamespace(options={"control_channel": "limesh"}))
    transport = MagicMock()
    conn = transport.return_value
    reply = conn.getresponse.return_value
    reply.status = status
    reply.read.return_value = b'{"code":0}'
    monkeypatch.setattr(api_module._http_client, "HTTPSConnection", transport)
    if status == 200:
        assert api.get_vehicle_gns(api._vin, 4) == {"code": 0}
    else:
        with pytest.raises(ValueError, match="GNS unavailable"):
            api.get_vehicle_gns(api._vin, 4)
    assert transport.call_args.args[0] == "api-app.lixiang.com"
    conn.request.assert_called_once()
    token = importlib.import_module("mesh_fixture.const").GNS_APP_TOKEN
    assert conn.request.call_args.args == (
        "GET",
        f"/icn-gns/gns/app/service/vin/{api._vin}?"
        + urllib.parse.urlencode({"token": token}),
    )
    conn.close.assert_called_once_with()
    api.disable_mesh_session()
    with pytest.raises(ValueError):
        api.get_vehicle_gns(api._vin, 4)
    transport.assert_called_once()

def test_http_control_keys_do_not_use_mesh(api_module, monkeypatch):
    """App 的 XHttpControlFactory 12 类 ControlType（AC/锁车/车窗…）走 HTTP cmd/send。

    控制通道=limesh 只改变 JOB 类（metaJobService）命令的通道；把 AC 类送到
    LiMesh 的 vehCtrlService.vehCtrlJobList 会被车辆拒绝（resultCode=2001）。
    """
    m = api_module
    for key in ("remoteVehLockControl", "remoteVehACSmartControl",
                "remoteVehWdwControl"):
        assert not m._is_job_channel_command(key)
        api = m.LiApiClient.__new__(m.LiApiClient)
        api._guard = MagicMock(spec=["snapshot", "assert_current"])
        api._vin = "demo"
        entry = types.SimpleNamespace(options={"control_channel": "limesh"})
        mesh = MagicMock(vin="demo")
        api.configure_mesh(mesh, entry)
        # 只要不触碰 mesh.execute 即可：让 HTTP 路径抛可控异常终止调用
        api._use_send_command_channel = lambda: (_ for _ in ()).throw(RuntimeError("http"))
        with pytest.raises(RuntimeError, match="http"):
            api.send_command(key, {"test": 1})
        mesh.execute.assert_not_called()


def test_scene_job_ss3_flat(tmp_path):
    """场景模式（open/quit/quit_lock）走 SS3 平铺 + VAT token（实车验证）。"""
    path = tmp_path / "entry.json"
    staged = path.with_suffix(".pending.json")
    staged.write_text(json.dumps(profile("demo")))
    auth.import_credentials(path, "demo")
    credentials = auth.load_credentials(path, "demo")
    data = {"timestamp": 123, "sceneMode": "3"}
    job, update = client.create_job(
        credentials, "open", data, "source", "node", "vat-token")
    assert job.startswith("open_")
    initial = update[0][1][1][2]
    # 平铺：timestamp/sceneMode 与 cmdKey 同级，无 cmdData / sign / payload
    assert initial["cmdKey"] == "open"
    assert initial["timestamp"] == 123 and initial["sceneMode"] == "3"
    assert initial["token"] == "vat-token"
    assert "cmdData" not in initial and "sign" not in initial
    # 无 vat：退回 SS4（平铺 + sign/payload，无 cmdData）
    job2, update2 = client.create_job(
        credentials, "open", data, "source", "node")
    initial2 = update2[0][1][1][2]
    assert initial2["timestamp"] == 123 and initial2["sceneMode"] == "3"
    assert "cmdData" not in initial2 and "sign" in initial2
    assert "token" not in initial2


def test_result_xmode_3029_progress_waits():
    """3029 = xmode progressing（场景模式进行中）→ 继续等 done，不抛错。"""
    def event(job, kind, payload):
        return [
            ["_jobList_", [job, [kind, None, json.dumps(payload)]]],
            1,
            "src",
            "node",
        ]

    progressing = {"code": 3029, "success": True,
                   "extraMsg": "VEHICLE_SUCCESS_XMODE_PROGRESSING"}
    assert client.result([event("id", "progress", progressing)], "id") is False
    assert client.result(
        [event("id", "progress", progressing),
         event("id", "done", {"code": 0, "success": True})], "id")
