#!/usr/bin/env python3
"""Outbound MQTT agent. Thunder does not start or depend on this process.

Reads /home/radxa/.axonyx/remote.env (never logs the password). Commands are
translated into the existing local REST API. Video is not carried here.
"""
from __future__ import annotations

import base64
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import capture_pack  # noqa: E402
import timer_fire  # noqa: E402

ENV_PATH = Path(os.environ.get("AXONYX_MQTT_ENV", "/home/radxa/.axonyx/remote.env"))
DEVICE_JSON = Path(os.environ.get("AXONYX_DEVICE_JSON", "/home/radxa/.axonyx/device.json"))
API = os.environ.get("AXONYX_LOCAL_API", "http://127.0.0.1:8080")
BILLING_URL = os.environ.get("AXONYX_BILLING_URL", "https://billing.axonyxquantum.com")
PREFIX = os.environ.get("AXONYX_MQTT_PREFIX", "axonyx/v1")
HEALTH_SEC = int(os.environ.get("AXONYX_MQTT_HEALTH_SEC", "30"))
LEASE_SYNC_SEC = int(os.environ.get("AXONYX_LEASE_SYNC_SEC", "21600"))
_CAPTURE_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
_CAPTURE_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CAPTURE_MAX_BYTES = 700_000

# Local routes only. Wi-Fi join is intentionally absent: that call carries a PSK.
COMMANDS = {
    "health": ("GET", "/api/health", False),
    "status": ("GET", "/api/status", True),
    "network": ("GET", "/api/network/status", True),
    "events": ("GET", "/api/events", True),
    "guns": ("GET", "/api/guns", True),
    "pair": ("POST", "/api/guns/pair", True),
    "counts": ("GET", "/api/counts", True),
    "device": ("GET", "/api/device", False),
    "arm": ("POST", "/api/arm", True),
    "stop": ("POST", "/api/stop", True),
    "ptz": ("POST", "/api/camera/ptz", True),
    "sweep": ("POST", "/api/camera/sweep", True),
    "lease": ("GET", "/api/lease", True),
    "lease_update": ("POST", "/api/lease", True),
}

_stop = False
_client = None
_token = ""
_token_lock = threading.Lock()


def _log(msg: str) -> None:
    print(f"axonyx-mqtt: {msg}", flush=True)


def load_env(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    out: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out


def _http(method: str, path: str, body: dict | None, auth: bool) -> tuple[int, dict]:
    headers = {"Accept": "application/json"}
    data = None
    if method == "POST":
        data = json.dumps(body or {}).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if auth:
        with _token_lock:
            token = _token
        if token:
            headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read().decode("utf-8", "replace")
            code = resp.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        code = exc.code
    except urllib.error.URLError as exc:
        return 0, {"error": "local_api_down", "detail": exc.__class__.__name__}
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        parsed = {"raw": raw[:300]}
    if not isinstance(parsed, dict):
        parsed = {"result": parsed}
    return code, parsed


def _device() -> dict:
    code, body = _http("GET", "/api/device", None, False)
    if code != 200:
        raise RuntimeError("device_unavailable")
    return body


def _pairing_code() -> str:
    if not DEVICE_JSON.is_file():
        return ""
    try:
        data = json.loads(DEVICE_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    return str(data.get("pairing_code") or "").strip()


def ensure_token(vision_id: str) -> bool:
    global _token
    with _token_lock:
        if _token:
            return True
    code = _pairing_code()
    if not code:
        _log("pairing code missing; authenticated commands will fail")
        return False
    status, validated = _http(
        "POST",
        "/api/pair/validate",
        {"vision_id": vision_id, "pairing_code": code},
        False,
    )
    if status != 200:
        _log("local pair validate failed")
        return False
    status, body = _http(
        "POST",
        "/api/pair/complete",
        {
            "vision_id": vision_id,
            "operator_name": "mqtt",
            "pair_ticket": str(validated.get("pair_ticket") or ""),
        },
        False,
    )
    token = str(body.get("session_token") or "")
    if status != 200 or not token:
        _log("local pair complete failed")
        return False
    with _token_lock:
        _token = token
    return True


def drop_token() -> None:
    global _token
    with _token_lock:
        _token = ""


def _http_raw(path: str, auth: bool) -> tuple[int, bytes]:
    headers = {"Accept": "*/*"}
    if auth:
        with _token_lock:
            token = _token
        if token:
            headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API + path, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except urllib.error.URLError:
        return 0, b""


def _capture_day(args: dict) -> str:
    day = str(args.get("day") or "").strip()
    return day if _CAPTURE_DAY.match(day) else ""


def _ack(req_id: str, cmd: str, ok: bool, **extra: object) -> dict:
    body = {"id": req_id, "cmd": cmd, "ok": ok}
    body.update(extra)
    return body


def _list_captures(vision_id: str, req_id: str, args: dict) -> dict:
    try:
        limit = int(args.get("limit") or 40)
    except (TypeError, ValueError):
        limit = 40
    limit = max(1, min(80, limit))
    path = f"/api/captures?limit={limit}"
    day = _capture_day(args)
    if day:
        path += f"&day={day}"
    if not ensure_token(vision_id):
        return _ack(req_id, "captures", False, error="not_paired")
    status, body = _http("GET", path, None, True)
    if status == 401:
        drop_token()
        if ensure_token(vision_id):
            status, body = _http("GET", path, None, True)
    ok = 200 <= status < 300
    extra: dict[str, object] = {"status": status, "result": body}
    if not ok:
        extra["error"] = body.get("error") or "failed"
    return _ack(req_id, "captures", ok, **extra)


def _fetch_capture(vision_id: str, req_id: str, args: dict) -> dict:
    name = str(args.get("file") or "").strip()
    if not _CAPTURE_NAME.match(name) or ".." in name:
        return _ack(req_id, "capture", False, error="invalid_name")
    path = f"/api/captures/{name}"
    day = _capture_day(args)
    if day:
        path += f"?day={day}"
    if not ensure_token(vision_id):
        return _ack(req_id, "capture", False, error="not_paired")
    status, raw = _http_raw(path, True)
    if status == 401:
        drop_token()
        if ensure_token(vision_id):
            status, raw = _http_raw(path, True)
    if status != 200 or not raw:
        return _ack(req_id, "capture", False, status=status, error="not_found")
    if len(raw) > _CAPTURE_MAX_BYTES:
        return _ack(req_id, "capture", False, error="too_large")
    return _ack(
        req_id,
        "capture",
        True,
        status=200,
        result={"file": name, "jpeg_b64": base64.b64encode(raw).decode("ascii")},
    )


def run_command(vision_id: str, payload: dict) -> dict:
    cmd = str(payload.get("cmd") or "").strip().lower()
    req_id = str(payload.get("id") or "")
    args = payload.get("args") if isinstance(payload.get("args"), dict) else {}
    if cmd == "cellular":
        fields: dict[str, str] = {}
        try:
            raw = Path("/run/axonyx-cellular.state").read_text(encoding="ascii")
        except OSError:
            raw = ""
        for line in raw.splitlines():
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            fields[key.strip()] = value.strip()
        return {"id": req_id, "cmd": cmd, "ok": True, "status": 200, "result": fields}
    if cmd == "timer":
        try:
            if any(key in args for key in ("interval_min", "gun_id", "hold")):
                state = timer_fire.configure(
                    interval_min=args.get("interval_min") if "interval_min" in args else None,
                    gun_id=args.get("gun_id") if "gun_id" in args else None,
                    hold=args.get("hold") if "hold" in args else None,
                )
            else:
                state = timer_fire.public()
        except (TypeError, ValueError) as exc:
            return {"id": req_id, "cmd": cmd, "ok": False, "error": str(exc)}
        return {"id": req_id, "cmd": cmd, "ok": True, "status": 200, "result": state}
    if cmd == "ota_status":
        rel: dict = {}
        ota_st: dict = {}
        try:
            rel = json.loads((DEVICE_JSON.parent / "release.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            rel = {}
        try:
            ota_st = json.loads((DEVICE_JSON.parent / "ota" / "status.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            ota_st = {}
        pending = (DEVICE_JSON.parent / "ota" / "pending.json").is_file()
        return {
            "id": req_id,
            "cmd": cmd,
            "ok": True,
            "status": 200,
            "result": {
                "release_version": str(rel.get("version") or ""),
                "ota": ota_st,
                "pending": pending,
            },
        }
    if cmd == "ota_update":
        import subprocess

        ota_script = Path(__file__).resolve().parent / "axonyx_ota.py"
        if not ota_script.is_file():
            return {"id": req_id, "cmd": cmd, "ok": False, "error": "ota_agent_missing"}
        version = str(args.get("version") or "").strip()
        force = bool(args.get("force"))
        ota_cmd = ["/usr/bin/python3", str(ota_script)]
        if version:
            ota_cmd += ["--version", version]
        if force:
            ota_cmd += ["--force"]
        # Launch in a separate systemd transient scope so restarting axonyx-mqtt
        # during OTA never terminates the updater mid-flight.
        unit_name = f"axonyx-ota-now-{int(time.time())}"
        try:
            proc = subprocess.run(
                [
                    "systemd-run",
                    f"--unit={unit_name}",
                    "--no-block",
                    "--collect",
                    *ota_cmd,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=10,
                check=False,
            )
            if proc.returncode != 0:
                return {
                    "id": req_id,
                    "cmd": cmd,
                    "ok": False,
                    "error": (proc.stdout or f"systemd-run rc={proc.returncode}")[:180],
                }
        except Exception as exc:
            return {"id": req_id, "cmd": cmd, "ok": False, "error": str(exc)[:180]}
        return {
            "id": req_id,
            "cmd": cmd,
            "ok": True,
            "status": 202,
            "result": {"started": True, "unit": unit_name, "version": version or "latest"},
        }
    if cmd == "captures":
        return _list_captures(vision_id, req_id, args)
    if cmd == "capture":
        return _fetch_capture(vision_id, req_id, args)
    if cmd == "capture_inventory":
        return _ack(
            req_id,
            cmd,
            True,
            status=200,
            result={"days": capture_pack.inventory()},
        )
    if cmd == "capture_export":
        try:
            result = capture_pack.start_export(args, billing_url=BILLING_URL)
        except ValueError as exc:
            return _ack(req_id, cmd, False, error=str(exc))
        return _ack(req_id, cmd, True, status=202, result=result)
    if cmd == "test_fire":
        gun = str(args.get("gun_id") or "").strip().upper()
        if not gun.startswith("GN-"):
            return {"id": req_id, "cmd": cmd, "ok": False, "error": "invalid_gun_id"}
        method, path, needs_auth = "POST", f"/api/guns/{gun}/test-fire", True
        args = {}
    elif cmd in ("gun_params", "gun_lock", "gun_unlock", "gun_remove"):
        gun = str(args.get("gun_id") or "").strip().upper()
        if not gun.startswith("GN-"):
            return {"id": req_id, "cmd": cmd, "ok": False, "error": "invalid_gun_id"}
        body = {k: v for k, v in args.items() if k != "gun_id"}
        if cmd == "gun_params":
            method, path, needs_auth = "POST", f"/api/guns/{gun}/params", True
        elif cmd == "gun_lock":
            method, path, needs_auth = "POST", f"/api/guns/{gun}/lock", True
            body = {}
        elif cmd == "gun_unlock":
            method, path, needs_auth = "POST", f"/api/guns/{gun}/unlock", True
            body = {}
        else:
            method, path, needs_auth = "DELETE", f"/api/guns/{gun}", True
            body = None
        args = body
    elif cmd not in COMMANDS:
        return {"id": req_id, "cmd": cmd, "ok": False, "error": "unknown_cmd"}
    else:
        method, path, needs_auth = COMMANDS[cmd]
    if needs_auth and not ensure_token(vision_id):
        return {"id": req_id, "cmd": cmd, "ok": False, "error": "not_paired"}
    status, body = _http(method, path, args, needs_auth)
    if status == 401 and needs_auth:
        drop_token()
        if ensure_token(vision_id):
            status, body = _http(method, path, args, True)
    ok = 200 <= status < 300
    ack = {"id": req_id, "cmd": cmd, "ok": ok, "status": status, "result": body}
    if not ok and "error" not in ack:
        ack["error"] = body.get("error") or "failed"
    return ack


def sync_lease_from_cloud(vision_id: str, uid: str) -> bool:
    """Pull signed lease state from cloud billing on boot / reconnect / 6h timer."""
    base = BILLING_URL.rstrip("/")
    if not base or not uid:
        return False
    url = f"{base}/billing/lease/{uid}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    ctx = ssl.create_default_context() if url.startswith("https://") else None
    try:
        with urllib.request.urlopen(req, timeout=12, context=ctx) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:
        _log(f"lease pull skipped: {exc.__class__.__name__}")
        return False
    if not isinstance(data, dict) or not data.get("enrolled"):
        return True
    lease = data.get("lease")
    if not isinstance(lease, dict):
        return False
    envelope = lease.get("cubie") if isinstance(lease.get("cubie"), dict) else lease
    if not envelope.get("paid_until"):
        return False
    if not ensure_token(vision_id):
        return False
    status, _ = _http("POST", "/api/lease", envelope, True)
    if status == 401:
        drop_token()
        if ensure_token(vision_id):
            status, _ = _http("POST", "/api/lease", envelope, True)
    ok = 200 <= status < 300
    _log(f"lease pull sync ok={ok} status={envelope.get('status')} until={envelope.get('paid_until')}")
    return ok


def make_client(client_id: str):
    import paho.mqtt.client as mqtt

    if hasattr(mqtt, "CallbackAPIVersion"):
        return mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION1,
            client_id=client_id,
            protocol=mqtt.MQTTv311,
        )
    return mqtt.Client(client_id=client_id, protocol=mqtt.MQTTv311)


def serve(cfg: dict[str, str]) -> None:
    host = cfg["AXONYX_MQTT_HOST"]
    port = int(cfg.get("AXONYX_MQTT_PORT") or "8883")
    username = cfg.get("AXONYX_MQTT_USERNAME") or ""
    password = cfg.get("AXONYX_MQTT_PASSWORD") or ""
    device = _device()
    uid = str(device.get("device_uid") or "").strip()
    vision_id = str(device.get("vision_id") or "").strip()
    if not uid:
        raise RuntimeError("device_uid missing")

    base = f"{PREFIX}/{uid}"
    status_topic = f"{base}/status"
    health_topic = f"{base}/health"
    cmd_topic = f"{base}/cmd"
    ack_topic = f"{base}/ack"
    global _client
    client = make_client(f"axonyx-{uid}")
    _client = client
    if username:
        client.username_pw_set(username, password)
    client.tls_set_context(ssl.create_default_context())
    client.reconnect_delay_set(min_delay=2, max_delay=60)
    client.will_set(
        status_topic,
        json.dumps({"online": False, "device_uid": uid, "vision_id": vision_id}),
        qos=1,
        retain=True,
    )

    def on_connect(client, _userdata, _flags, rc) -> None:  # noqa: ANN001
        if rc != 0:
            _log(f"connect rejected rc={rc}")
            return
        _log(f"connected {host}:{port} device_uid={uid}")
        client.subscribe(cmd_topic, qos=1)
        online = {"online": True, "device_uid": uid, "vision_id": vision_id, "ts": time.time()}
        client.publish(status_topic, json.dumps(online), qos=1, retain=True)
        _publish_health(client, health_topic)
        threading.Thread(
            target=sync_lease_from_cloud,
            args=(vision_id, uid),
            name="mqtt-lease-connect-sync",
            daemon=True,
        ).start()

    def on_message(_client, _userdata, msg) -> None:  # noqa: ANN001
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        ack = run_command(vision_id, payload)
        _log(f"cmd {ack.get('cmd') or '-'} ok={ack.get('ok')} status={ack.get('status')}")
        client.publish(ack_topic, json.dumps(ack), qos=1, retain=False)

    def _publish_health(mqtt_client, topic: str) -> None:  # noqa: ANN001
        status, body = _http("GET", "/api/health", None, False)
        body = dict(body)
        body["mqtt_online"] = True
        body["device_uid"] = uid
        try:
            rel = json.loads((DEVICE_JSON.parent / "release.json").read_text(encoding="utf-8"))
            if isinstance(rel, dict) and rel.get("version"):
                body["release_version"] = str(rel["version"])
        except (OSError, json.JSONDecodeError):
            pass
        try:
            ota_st = json.loads((DEVICE_JSON.parent / "ota" / "status.json").read_text(encoding="utf-8"))
            if isinstance(ota_st, dict) and ota_st.get("state"):
                body["ota_state"] = str(ota_st["state"])
            if isinstance(ota_st, dict) and ota_st.get("updated_at"):
                body["ota_updated_at"] = str(ota_st["updated_at"])
        except (OSError, json.JSONDecodeError):
            pass
        if status != 200 and "error" not in body:
            body["error"] = "health_unavailable"
        mqtt_client.publish(topic, json.dumps(body), qos=0, retain=False)

    client.on_connect = on_connect
    client.on_message = on_message

    def health_loop() -> None:
        while not _stop:
            time.sleep(HEALTH_SEC)
            if _stop or not client.is_connected():
                continue
            try:
                _publish_health(client, health_topic)
            except Exception as exc:
                _log(f"health publish failed {exc.__class__.__name__}")

    def lease_sync_loop() -> None:
        # Initial boot pull after 5s even if MQTT broker is slow, then every 6h.
        time.sleep(5)
        while not _stop:
            ok = False
            try:
                ok = sync_lease_from_cloud(vision_id, uid)
            except Exception as exc:
                _log(f"lease sync error {exc.__class__.__name__}")
            wait_sec = LEASE_SYNC_SEC if ok else min(300, LEASE_SYNC_SEC)
            slept = 0
            while slept < wait_sec and not _stop:
                time.sleep(min(15, wait_sec - slept))
                slept += 15

    threading.Thread(target=health_loop, name="mqtt-health", daemon=True).start()
    threading.Thread(target=lease_sync_loop, name="mqtt-lease-sync", daemon=True).start()
    _log(f"connecting {host}:{port}")
    client.connect(host, port, keepalive=30)
    try:
        client.loop_forever(retry_first_connection=True)
    finally:
        _client = None


def _service_extras() -> None:
    """Bring up the service tunnel and the rescue runner. Failures stay off MQTT."""
    try:
        import wg_client

        wg_client.ensure_started(allow_install=True)
    except Exception as exc:
        _log(f"wireguard skipped {exc.__class__.__name__}")
    try:
        import axonyx_ota_runner

        axonyx_ota_runner.install_stable_runner()
    except Exception as exc:
        _log(f"rescue runner skipped {exc.__class__.__name__}")


def main() -> int:
    global _stop
    import signal

    threading.Thread(target=_service_extras, name="mqtt-tunnel", daemon=True).start()

    def _handle(_signum: int, _frame: object) -> None:
        global _stop
        _stop = True
        client = _client
        if client is not None:
            try:
                client.disconnect()
            except Exception:
                pass

    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    backoff = 5
    while not _stop:
        cfg = load_env(ENV_PATH)
        if not cfg.get("AXONYX_MQTT_HOST") or not cfg.get("AXONYX_MQTT_PASSWORD"):
            _log("remote.env missing host or password")
            time.sleep(30)
            continue
        try:
            serve(cfg)
        except Exception as exc:
            text = str(exc)
            secret = cfg.get("AXONYX_MQTT_PASSWORD") or ""
            if secret and secret in text:
                text = "redacted"
            _log(f"session ended {exc.__class__.__name__}: {text[:200]}")
            time.sleep(backoff)
            backoff = min(60, backoff * 2)
        else:
            backoff = 5
    _log("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
