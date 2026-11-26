"""Read-only access to a frame's AWS IoT device shadow (online state, pause state). See docs/iot-shadow.md.

This module deliberately sends NO commands: every command tried against the frame was ignored or is destructive
(see docs/limitations.md).
"""
from __future__ import annotations

import json
import os
import ssl
import sys
import tempfile
import threading
import uuid
from pathlib import Path

SENSITIVE_KEYS = ("password", "preset_wlan", "used_user", "mail", "photo_url", "wifi", "wlan", "token")
CRED_FILE = "iot-client.json"
ALPN = "x-amzn-mqtt-ca"


def redact(obj):
    """A shadow contains Wi-Fi credentials and account emails; never print or log it unredacted."""
    if isinstance(obj, dict):
        return {k: ("<redacted>" if any(w in k.lower() for w in SENSITIVE_KEYS) else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    return obj


def register_client(cozyla, state, name: str) -> dict:
    """Register this installation as an 'APP' client once (like installing the phone app) and cache the certificate.

    Re-running reuses the cached certificate. It appears as an extra client in the account's device list.
    """
    cached = state.load(CRED_FILE)
    if cached:
        return cached
    uid = f"{name}_com_cozyla_smart_frame"
    res = cozyla._ok("/device/register/v3", {
        "deviceUid": uid, "deviceName": name, "deviceGroupName": "APP",
        "activationCode": uid, "deviceTypeId": "Android", "deviceEmailInit": False})["result"]
    cred = {k: res.get(k) for k in ("deviceUid", "clientRestEndpoint", "certificateUid", "certificatePem", "privateKey")}
    if not all(cred.values()):
        raise RuntimeError(f"unexpected registration response keys: {sorted(res)}")
    state.save(CRED_FILE, cred, private=True)
    return cred


def _connect(cred: dict, timeout: float = 15):
    import paho.mqtt.client as mqtt  # optional dependency (extra: monitor)

    ctx = ssl.create_default_context()
    ctx.set_alpn_protocols([ALPN])
    with tempfile.TemporaryDirectory() as d:  # load_cert_chain needs files; they vanish right after loading
        cert, key = Path(d, "c.pem"), Path(d, "k.pem")
        cert.write_text(cred["certificatePem"])
        key.write_text(cred["privateKey"])
        key.chmod(0o600)
        ctx.load_cert_chain(str(cert), str(key))
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{cred['deviceUid']}-{uuid.uuid4().hex[:8]}",
                    protocol=mqtt.MQTTv5)
    c.tls_set_context(ctx)
    connected = threading.Event()
    c.on_connect = lambda *_a: connected.set()
    c.connect(cred["clientRestEndpoint"], 443, keepalive=60)
    c.loop_start()
    if not connected.wait(timeout):  # publishing/subscribing before CONNACK silently loses messages
        c.loop_stop()
        raise RuntimeError("MQTT connect timed out")
    return c


def get_shadow(cred: dict, thing_uid: str, timeout: float = 20) -> dict | None:
    """Return the parsed shadow document, or None if the frame/AWS did not answer (unknown, NOT offline)."""
    c = _connect(cred)
    base = f"$aws/things/{thing_uid}/shadow/get"
    done, out = threading.Event(), {}
    subscribed = threading.Event()

    def on_msg(_c, _u, m):
        if m.topic.endswith("/accepted"):
            out["doc"] = json.loads(m.payload.decode())
        done.set()

    c.on_message = on_msg
    c.on_subscribe = lambda *_a: subscribed.set()
    c.subscribe([(base + "/accepted", 1), (base + "/rejected", 1)])
    subscribed.wait(timeout)  # reply topics must be active before we ask
    c.publish(base, "", qos=1)
    done.wait(timeout)
    c.loop_stop()
    c.disconnect()
    return out.get("doc")


def shadow_summary(doc: dict) -> dict:
    """Pick out the fields the monitor uses."""
    rep = doc.get("state", {}).get("reported", {})
    meta = doc.get("metadata", {}).get("reported", {})
    return {
        "connect_status": rep.get("connect_status"),
        "connect_changed": meta.get("connect_status", {}).get("timestamp"),
        "current_show": rep.get("current_show"),
        "show_changed": meta.get("current_show", {}).get("timestamp"),
    }


def debug_print(doc: dict, file=sys.stdout) -> None:
    print(json.dumps(redact(doc.get("state", {}).get("reported", {})), indent=1), file=file)
