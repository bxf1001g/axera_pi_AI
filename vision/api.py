from __future__ import annotations

import functools
import time
from typing import Any, Callable, Optional

from flask import Blueprint, Response, jsonify, request, send_file

from lora_protocol import (
    CMD_BIND,
    CMD_FIRE,
    CMD_STOP,
    CMD_TEST,
    TEST_CHANNELS,
    TEST_MS_DEFAULT,
    TEST_MS_MAX,
    TEST_MS_MIN,
    device_id_hash,
)

from .discovery import LoRaDiscovery
from .event_log import EventLog
from .gun_store import GunStore
from .network_status import (
    WifiAlreadyConnecting,
    WifiError,
    WifiScanBlocked,
    get_network_status,
    wifi_connect_start,
    wifi_forget,
    wifi_scan,
    wifi_status,
)
from .session_manager import SessionManager

SendLoRaFn = Callable[..., None]


def _sweep():
    from .camera_sweep import SWEEP

    return SWEEP


def _sweep_snapshot() -> dict:
    try:
        return _sweep().snapshot()
    except Exception:
        return {
            "dwell_sec": 20,
            "motion_track": True,
            "target_small_birds": False,
            "small_birds_sensitivity": "medium",
            "state": "off",
            "detection_held": False,
            "error": None,
        }


def _lease_snapshot() -> dict:
    try:
        from lease_guard import GUARD  # radxa/, on sys.path inside thunder

        return GUARD.snapshot()
    except ImportError:
        return {
            "enrolled": False,
            "status": "unenrolled",
            "paid_until": None,
            "grace_until": None,
            "allow_fire": True,
            "device_uid": None,
            "vision_id": None,
        }


def _lease_blocks_fire() -> tuple[bool, dict]:
    """True + lease snapshot when ARM/FIRE must be refused."""
    snap = _lease_snapshot()
    if snap.get("allow_fire", True):
        return False, snap
    return True, snap


class VisionServices:
    """Dependencies injected into the HTTP API blueprint."""

    def __init__(
        self,
        *,
        vision_id: str,
        model: str,
        camera_count: int,
        session_manager: SessionManager,
        gun_store: GunStore,
        discovery: LoRaDiscovery,
        event_log: EventLog,
        send_lora: SendLoRaFn,
        get_armed: Callable[[], bool],
        set_armed: Callable[[bool], None],
        get_detection_snapshot: Callable[[], dict[str, Any]],
        get_last_fire_at: Callable[[], float],
        get_census: Optional[Callable[[], Any]] = None,
    ) -> None:
        self.vision_id = vision_id
        self.model = model
        self.camera_count = camera_count
        self.session_manager = session_manager
        self.gun_store = gun_store
        self.discovery = discovery
        self.event_log = event_log
        self.send_lora = send_lora
        self.get_armed = get_armed
        self.set_armed = set_armed
        self.get_detection_snapshot = get_detection_snapshot
        self.get_last_fire_at = get_last_fire_at
        self.get_census = get_census


def create_api_blueprint(services: VisionServices) -> Blueprint:
    bp = Blueprint("vision_api", __name__, url_prefix="/api")

    def require_auth(f):
        @functools.wraps(f)
        def wrapped(*args, **kwargs):
            token = services.session_manager.require_token(request.headers.get("Authorization"))
            if not token:
                return jsonify({"error": "unauthorized"}), 401
            return f(*args, **kwargs)

        return wrapped

    @bp.post("/pair/validate")
    def pair_validate():
        body = request.get_json(silent=True) or {}
        code = body.get("pairing_code", "")
        vision_id = body.get("vision_id", "")
        if vision_id and vision_id != services.vision_id:
            return jsonify({"ok": False, "error": "vision_id_mismatch"}), 401
        ticket = services.session_manager.validate_pairing_code(code)
        if ticket:
            return jsonify({"ok": True, "pair_ticket": ticket})
        return jsonify({"ok": False, "error": "invalid_code"}), 401

    @bp.post("/pair/complete")
    def pair_complete():
        body = request.get_json(silent=True) or {}
        vision_id = body.get("vision_id", "")
        operator = (body.get("operator_name") or "").strip() or "Operator"
        ticket = str(body.get("pair_ticket") or "")
        if vision_id and vision_id != services.vision_id:
            return jsonify({"error": "vision_id_mismatch"}), 400
        try:
            session = services.session_manager.create_session(operator, ticket)
        except PermissionError:
            return jsonify({"error": "pairing_not_validated"}), 403
        services.event_log.add(f"Pairing complete — {operator}")
        return jsonify(
            {
                "session_token": session.token,
                "vision": {
                    "id": services.vision_id,
                    "model": services.model,
                    "camera_count": services.camera_count,
                },
            }
        )

    @bp.get("/guns/discovered")
    @require_auth
    def guns_discovered():
        now = time.time()
        bound_ids = {g.id for g in services.gun_store.list_bound()}
        entries = services.discovery.list_recent(now, bound_ids)
        guns = []
        for e in entries:
            guns.append(
                {
                    "id": e.gun_id,
                    "rssi": e.rssi,
                    "last_seen_sec": max(0, int(now - e.last_seen)),
                    "bound": False,
                }
            )
        return jsonify({"guns": guns})

    @bp.post("/guns/pair")
    @require_auth
    def guns_pair():
        body = request.get_json(silent=True) or {}
        gun_id = (body.get("gun_id") or "").strip().upper()
        if not gun_id.startswith("GN-"):
            return jsonify({"error": "invalid_gun_id"}), 400
        gun_hash = device_id_hash(gun_id)
        raw_slot = body.get("slot")
        slot = None
        if raw_slot is not None and raw_slot != "":
            try:
                slot = int(raw_slot)
            except (TypeError, ValueError):
                return jsonify({"error": "slot must be an integer 0–7"}), 400
        try:
            gun = services.gun_store.pair(gun_id, gun_hash, slot=slot)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 409
        manual = bool(body.get("manual"))
        bind_ack = True
        try:
            services.send_lora(
                CMD_BIND,
                target_slot=gun.slot,
                gun_id=gun_id,
                vision_id=services.vision_id,
            )
        except Exception as exc:
            # The gun's slot is compiled in, so a missing BIND reply is normal.
            # A manual add still keeps the gun when the Cubie radio itself
            # does not finish transmitting.
            message = str(exc)
            if "No LoRa ACK" not in message and not manual:
                services.gun_store.unpair(gun_id)
                return jsonify({"error": f"lora_bind_failed: {message}"}), 500
            bind_ack = False
        services.gun_store.touch_discovery(gun_id, gun_hash=gun_hash)
        note = "" if bind_ack else " (slot set at flash; gun did not ACK BIND)"
        services.event_log.add(f"Paired gun {gun_id} slot {gun.slot}{note}")
        return jsonify({"gun_id": gun_id, "slot": gun.slot, "bind_ack": bind_ack})

    @bp.delete("/guns/<gun_id>")
    @require_auth
    def guns_unpair(gun_id: str):
        gun_id = gun_id.strip().upper()
        if not services.gun_store.unpair(gun_id):
            return jsonify({"error": "not_found"}), 404
        services.event_log.add(f"Unpaired gun {gun_id}")
        return jsonify({"ok": True})

    @bp.get("/guns")
    @require_auth
    def guns_list():
        now = time.time()
        guns = [g.to_api_dict(now) for g in services.gun_store.list_bound()]
        return jsonify({"guns": guns})

    @bp.post("/guns/<gun_id>/params")
    @require_auth
    def guns_params(gun_id: str):
        gun_id = gun_id.strip().upper()
        gun = services.gun_store.get(gun_id)
        if not gun:
            return jsonify({"error": "not_found"}), 404
        body = request.get_json(silent=True) or {}
        try:
            gun = services.gun_store.update_params(gun_id, body)
        except PermissionError:
            return jsonify({"error": "locked"}), 403
        # The gun ignores CMD_PARAM. Timings are stored here and sent inside
        # the next FIRE packet, so a save must not transmit or wait for an ACK.
        services.event_log.add(f"Params saved {gun_id} (sent with the next FIRE)")
        return jsonify({"ok": True, "params": gun.params, "lora_ok": True})

    @bp.post("/guns/<gun_id>/lock")
    @require_auth
    def guns_lock(gun_id: str):
        gun_id = gun_id.strip().upper()
        if not services.gun_store.get(gun_id):
            return jsonify({"error": "not_found"}), 404
        gun = services.gun_store.set_locked(gun_id, True)
        services.event_log.add(f"Locked {gun_id}")
        return jsonify({"ok": True, "locked": gun.locked})

    @bp.post("/guns/<gun_id>/unlock")
    @require_auth
    def guns_unlock(gun_id: str):
        gun_id = gun_id.strip().upper()
        if not services.gun_store.get(gun_id):
            return jsonify({"error": "not_found"}), 404
        gun = services.gun_store.set_locked(gun_id, False)
        services.event_log.add(f"Unlocked {gun_id}")
        return jsonify({"ok": True, "locked": gun.locked})

    @bp.post("/guns/<gun_id>/test-fire")
    @require_auth
    def guns_test_fire(gun_id: str):
        blocked, lease = _lease_blocks_fire()
        if blocked:
            return jsonify({"error": "lease_expired", "lease": lease}), 403
        gun_id = gun_id.strip().upper()
        gun = services.gun_store.get(gun_id)
        if not gun:
            return jsonify({"error": "not_found"}), 404
        fire_params = {k: gun.params[k] for k in gun.params if k != "cd"}
        try:
            services.send_lora(
                CMD_FIRE,
                target_slot=gun.slot,
                params=fire_params,
            )
        except Exception as exc:
            msg = str(exc)
            code = 503 if "No LoRa ACK" in msg else 500
            return jsonify({"error": f"lora_fire_failed: {exc}"}), code
        services.gun_store.set_tested(gun_id, True)
        services.gun_store.touch_discovery(gun_id, gun_hash=gun.gun_hash)
        services.event_log.add(f"Test fire {gun_id}")
        return jsonify({"message": f"Sequence started on {gun_id}"})

    @bp.post("/guns/<gun_id>/test-actuator")
    @require_auth
    def guns_test_actuator(gun_id: str):
        gun_id = gun_id.strip().upper()
        gun = services.gun_store.get(gun_id)
        if not gun:
            return jsonify({"error": "not_found"}), 404
        body = request.get_json(silent=True) or {}
        channel = str(body.get("channel") or "").strip().lower()
        if channel not in TEST_CHANNELS:
            return jsonify({"error": "channel must be valve, spark, or pump"}), 400
        try:
            raw_ms = body.get("ms", TEST_MS_DEFAULT)
            ms = int(raw_ms)
        except (TypeError, ValueError):
            return jsonify({"error": "ms must be an integer"}), 400
        ms = max(TEST_MS_MIN, min(ms, TEST_MS_MAX))
        try:
            services.send_lora(
                CMD_TEST,
                target_slot=gun.slot,
                params={"ch": TEST_CHANNELS[channel], "ms": ms},
            )
        except Exception as exc:
            msg = str(exc)
            code = 503 if "No LoRa ACK" in msg else 500
            return jsonify({"error": f"lora_test_failed: {exc}"}), code
        services.event_log.add(f"Test {channel} {gun_id} {ms}ms")
        return jsonify({"message": f"{channel} pulse {ms}ms on {gun_id}", "channel": channel, "ms": ms})

    @bp.get("/status")
    @require_auth
    def api_status():
        det = services.get_detection_snapshot()
        last_fire = services.get_last_fire_at()
        last_fire_age = time.time() - last_fire if last_fire else None
        cooldown_ok = True
        guns = services.gun_store.list_bound()
        if guns and last_fire_age is not None:
            cd_ms = max(g.params.get("cd", 5000) for g in guns)
            cooldown_ok = last_fire_age * 1000 >= cd_ms
        try:
            from thermal_guard import GUARD  # radxa/, on sys.path inside thunder

            thermal = GUARD.snapshot()
        except ImportError:
            thermal = {"soc_temp_c": None, "thermal_state": None}
        lease = _lease_snapshot()
        armed = services.get_armed()
        # Drop arm when the local lease lapses so auto-fire cannot keep running.
        if armed and not lease.get("allow_fire", True):
            services.set_armed(False)
            armed = False
            services.event_log.add("DISARMED lease expired")
        return jsonify(
            {
                "armed": armed,
                "fps": det.get("fps", 0.0),
                "detections": det.get("confirmed_birds", 0),
                "camera_ok": det.get("camera_ok", False),
                "cooldown_ok": cooldown_ok,
                "last_fire_age_sec": round(last_fire_age, 1) if last_fire_age is not None else None,
                "network": get_network_status(),
                "birds_today": int(det.get("birds_today") or 0),
                "fires_today": int(det.get("fires_today") or 0),
                "snapshots_today": int(det.get("snapshots_today") or 0),
                "reacquired_today": int(det.get("reacquired_today") or 0),
                "count_day": det.get("count_day"),
                "birds_90d": int(det.get("birds_90d") or 0),
                "sweep": _sweep_snapshot(),
                "lease": lease,
                **thermal,
            }
        )

    @bp.get("/lease")
    @require_auth
    def api_lease_get():
        return jsonify({"lease": _lease_snapshot()})

    @bp.post("/lease")
    @require_auth
    def api_lease_set():
        body = request.get_json(silent=True) or {}
        try:
            from lease_guard import GUARD  # radxa/, on sys.path inside thunder
        except ImportError:
            return jsonify({"error": "lease_guard_unavailable"}), 501
        try:
            snap = GUARD.apply_update(body if isinstance(body, dict) else {})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if not snap.get("allow_fire", True) and services.get_armed():
            services.set_armed(False)
            services.event_log.add("DISARMED lease expired")
        elif snap.get("allow_fire"):
            services.event_log.add(
                f"Lease until {snap.get('paid_until') or '?'} ({snap.get('status')})"
            )
        return jsonify({"ok": True, "lease": snap})

    @bp.post("/arm")
    @require_auth
    def api_arm():
        body = request.get_json(silent=True) or {}
        if "v" in body:
            v = bool(body["v"])
        else:
            v = request.args.get("v", "true").lower() in ("1", "true", "yes")
        if v:
            blocked, lease = _lease_blocks_fire()
            if blocked:
                return jsonify({"error": "lease_expired", "armed": False, "lease": lease}), 403
        services.set_armed(v)
        services.event_log.add("ARMED" if v else "DISARMED")
        return jsonify({"armed": v, "lease": _lease_snapshot()})

    @bp.post("/stop")
    @require_auth
    def api_stop():
        try:
            services.send_lora(CMD_STOP)
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500
        services.event_log.add("Emergency STOP")
        return jsonify({"ok": True})

    @bp.get("/events")
    @require_auth
    def api_events():
        limit = min(100, int(request.args.get("limit", 50)))
        return jsonify({"events": services.event_log.list_events(limit)})

    @bp.get("/wifi/scan")
    @require_auth
    def wifi_scan_route():
        rescan = request.args.get("rescan", "1").lower() not in ("0", "false", "no")
        try:
            networks = wifi_scan(rescan=rescan)
        except WifiScanBlocked as exc:
            # Radio is in AP mode and refused to scan — app offers manual SSID.
            return jsonify({"error": str(exc), "manual_entry": True, "networks": []}), 503
        except WifiError as exc:
            code = 501 if "not installed" in str(exc) else 500
            return jsonify({"error": str(exc)}), code
        return jsonify({"networks": networks})

    @bp.post("/wifi/connect")
    @require_auth
    def wifi_connect_route():
        body = request.get_json(silent=True) or {}
        ssid = body.get("ssid", "")
        password = body.get("password", "")
        try:
            result = wifi_connect_start(ssid, password)
        except WifiAlreadyConnecting as exc:
            return jsonify({"error": str(exc)}), 409
        except WifiError as exc:
            msg = str(exc)
            code = 400 if ("ssid must be" in msg or "password must be" in msg) else 500
            if "not installed" in msg:
                code = 501
            return jsonify({"error": msg}), code
        services.event_log.add(f"Farm WiFi join started {result.get('ssid')}")
        return jsonify(result), 202

    @bp.get("/wifi/status")
    @require_auth
    def wifi_status_route():
        st = wifi_status()
        st["hostname"] = f"{services.vision_id}.local"
        return jsonify(st)

    @bp.get("/network/status")
    @require_auth
    def network_status_route():
        return jsonify(get_network_status())

    @bp.delete("/wifi/sta")
    @require_auth
    def wifi_forget_route():
        try:
            result = wifi_forget()
        except WifiError as exc:
            return jsonify({"error": str(exc)}), 500
        services.event_log.add("Farm WiFi forgotten")
        return jsonify({"ok": True, "ap_restored": bool(result.get("ap_restored"))})

    # Dev-only: simulate HELLO when no LoRa RX hardware
    @bp.post("/dev/simulate-hello")
    def dev_simulate_hello():
        if not request.args.get("dev") == "1":
            return jsonify({"error": "disabled"}), 404
        body = request.get_json(silent=True) or {}
        gun_id = (body.get("gun_id") or "GN-0001").strip().upper()
        rssi = int(body.get("rssi", -65))
        gun_hash = device_id_hash(gun_id)
        services.discovery.note_hello(gun_id, gun_hash, rssi=rssi)
        services.gun_store.register_hash(gun_id, gun_hash)
        return jsonify({"ok": True, "gun_id": gun_id})

    @bp.get("/counts")
    @require_auth
    def api_counts():
        det = services.get_detection_snapshot()
        census = services.get_census() if services.get_census else None
        recent = census.list_captures(limit=20) if census is not None else []
        disk = census.disk_snapshot() if census is not None else {}
        return jsonify(
            {
                "birds_today": int(det.get("birds_today") or 0),
                "fires_today": int(det.get("fires_today") or 0),
                "snapshots_today": int(det.get("snapshots_today") or 0),
                "reacquired_today": int(det.get("reacquired_today") or 0),
                "count_day": det.get("count_day"),
                "birds_90d": int(det.get("birds_90d") or 0),
                "fires_90d": int(det.get("fires_90d") or 0),
                "birds_year": int(det.get("birds_year") or det.get("birds_90d") or 0),
                "fires_year": int(det.get("fires_year") or det.get("fires_90d") or 0),
                "hourly_today": det.get("hourly_today") or [],
                "hourly_fires_today": det.get("hourly_fires_today") or [],
                "history": census.history_list() if census is not None else [],
                "recent": recent,
                "disk_total_bytes": int(disk.get("disk_total_bytes") or 0),
                "disk_free_bytes": int(disk.get("disk_free_bytes") or 0),
                "captures_bytes": int(disk.get("captures_bytes") or 0),
                "frame_keep_days": int(det.get("frame_keep_days") or disk.get("frame_keep_days") or 90),
                "history_days": int(det.get("history_days") or 1825),
            }
        )

    @bp.get("/captures")
    @require_auth
    def api_captures():
        census = services.get_census() if services.get_census else None
        if census is None:
            return jsonify({"captures": []})
        limit = min(80, int(request.args.get("limit", 40)))
        day = (request.args.get("day") or "").strip() or None
        return jsonify({"captures": census.list_captures(limit=limit, day=day)})

    @bp.get("/captures/<name>")
    @require_auth
    def api_capture_file(name: str):
        census = services.get_census() if services.get_census else None
        if census is None:
            return jsonify({"error": "not_found"}), 404
        path = census.capture_path(name, day=(request.args.get("day") or "").strip() or None)
        if path is None or not path.is_file():
            return jsonify({"error": "not_found"}), 404
        if path.suffix.lower() == ".json":
            return send_file(path, mimetype="application/json")
        if (request.args.get("boxes") or "").strip().lower() in ("1", "true", "yes"):
            raw = census.render_boxed_jpeg(path)
            if raw is not None:
                return Response(raw, mimetype="image/jpeg")
        return send_file(path, mimetype="image/jpeg")

    @bp.post("/camera/sweep")
    @require_auth
    def api_camera_sweep():
        body = request.get_json(silent=True) or {}
        try:
            dwell = int(body.get("dwell_sec", 20))
        except (TypeError, ValueError):
            return jsonify({"error": "dwell_sec must be 0, 10, 20, or 30"}), 400
        motion = body.get("motion_track")
        if motion is not None and not isinstance(motion, bool):
            return jsonify({"error": "motion_track must be true or false"}), 400
        small = body.get("target_small_birds")
        if small is not None and not isinstance(small, bool):
            return jsonify({"error": "target_small_birds must be true or false"}), 400
        sens = body.get("small_birds_sensitivity")
        if sens is not None and not isinstance(sens, str):
            return jsonify({"error": "small_birds_sensitivity must be low, medium, or high"}), 400
        try:
            snap = _sweep().configure(dwell, motion, small, sens)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(snap)

    @bp.post("/camera/ptz")
    @require_auth
    def api_camera_ptz():
        body = request.get_json(silent=True) or {}
        try:
            pan = float(body.get("pan", 0))
            tilt = float(body.get("tilt", 0))
        except (TypeError, ValueError):
            return jsonify({"error": "pan and tilt must be numbers"}), 400
        sweep = _sweep()
        if not sweep.has_camera():
            return jsonify({"error": "camera_ptz_unavailable"}), 409
        sweep.manual(pan, tilt)
        return jsonify(sweep.snapshot())

    @bp.get("/timer-fire")
    @require_auth
    def api_timer_fire_get():
        from pathlib import Path as _Path
        import sys as _sys

        scripts = _Path.home() / "radxa" / "scripts"
        if str(scripts) not in _sys.path:
            _sys.path.insert(0, str(scripts))
        import timer_fire

        return jsonify(timer_fire.public())

    @bp.post("/timer-fire")
    @require_auth
    def api_timer_fire_set():
        from pathlib import Path as _Path
        import sys as _sys

        scripts = _Path.home() / "radxa" / "scripts"
        if str(scripts) not in _sys.path:
            _sys.path.insert(0, str(scripts))
        import timer_fire

        body = request.get_json(silent=True) or {}
        try:
            state = timer_fire.configure(
                interval_min=body.get("interval_min") if "interval_min" in body else None,
                gun_id=body.get("gun_id") if "gun_id" in body else None,
                hold=body.get("hold") if "hold" in body else None,
            )
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400
        if state.get("enabled"):
            services.event_log.add(
                f"Timed fire every {state['interval_min']} min"
            )
        elif body.get("interval_min") == 0:
            services.event_log.add("Timed fire off")
        return jsonify(state)

    return bp
