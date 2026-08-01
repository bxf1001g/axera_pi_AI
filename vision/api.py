from __future__ import annotations

import functools
import time
from typing import Any, Callable, Optional

from flask import Blueprint, jsonify, request

from lora_protocol import CMD_BIND, CMD_FIRE, CMD_PARAM, CMD_STOP, device_id_hash

from .discovery import LoRaDiscovery
from .event_log import EventLog
from .gun_store import GunStore
from .network_status import (
    get_network_status,
    wifi_connect_stub,
    wifi_forget_stub,
    wifi_scan_stub,
)
from .session_manager import SessionManager

SendLoRaFn = Callable[..., None]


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
        if services.session_manager.validate_pairing_code(code):
            return jsonify({"ok": True})
        return jsonify({"ok": False, "error": "invalid_code"}), 401

    @bp.post("/pair/complete")
    def pair_complete():
        body = request.get_json(silent=True) or {}
        vision_id = body.get("vision_id", "")
        operator = (body.get("operator_name") or "").strip() or "Operator"
        if vision_id and vision_id != services.vision_id:
            return jsonify({"error": "vision_id_mismatch"}), 400
        try:
            session = services.session_manager.create_session(operator)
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
        try:
            gun = services.gun_store.pair(gun_id, gun_hash)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 409
        try:
            services.send_lora(
                CMD_BIND,
                target_slot=gun.slot,
                gun_id=gun_id,
                vision_id=services.vision_id,
            )
        except Exception as exc:
            services.gun_store.unpair(gun_id)
            return jsonify({"error": f"lora_bind_failed: {exc}"}), 500
        services.gun_store.touch_discovery(gun_id, gun_hash=gun_hash)
        services.event_log.add(f"Paired gun {gun_id} slot {gun.slot}")
        return jsonify({"gun_id": gun_id, "slot": gun.slot})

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
        try:
            services.send_lora(
                CMD_PARAM,
                target_slot=gun.slot,
                params=gun.params,
            )
        except Exception as exc:
            return jsonify({"error": f"lora_param_failed: {exc}"}), 500
        services.event_log.add(f"Params updated {gun_id}")
        return jsonify({"ok": True, "params": gun.params})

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
            return jsonify({"error": f"lora_fire_failed: {exc}"}), 500
        services.gun_store.set_tested(gun_id, True)
        services.gun_store.touch_discovery(gun_id, gun_hash=gun.gun_hash)
        services.event_log.add(f"Test fire {gun_id}")
        return jsonify({"message": f"Sequence started on {gun_id}"})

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
        return jsonify(
            {
                "armed": services.get_armed(),
                "fps": det.get("fps", 0.0),
                "detections": det.get("confirmed_birds", 0),
                "camera_ok": det.get("camera_ok", False),
                "cooldown_ok": cooldown_ok,
                "last_fire_age_sec": round(last_fire_age, 1) if last_fire_age is not None else None,
                "network": get_network_status(),
            }
        )

    @bp.post("/arm")
    @require_auth
    def api_arm():
        body = request.get_json(silent=True) or {}
        if "v" in body:
            v = bool(body["v"])
        else:
            v = request.args.get("v", "true").lower() in ("1", "true", "yes")
        services.set_armed(v)
        services.event_log.add("ARMED" if v else "DISARMED")
        return jsonify({"armed": v})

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
    def wifi_scan():
        networks = wifi_scan_stub()
        return jsonify({"networks": networks})

    @bp.post("/wifi/connect")
    @require_auth
    def wifi_connect():
        body = request.get_json(silent=True) or {}
        ssid = body.get("ssid", "")
        password = body.get("password", "")
        try:
            result = wifi_connect_stub(ssid, password)
        except NotImplementedError as exc:
            return jsonify({"error": str(exc)}), 501
        services.event_log.add(f"WiFi connected {ssid}")
        return jsonify(result)

    @bp.get("/network/status")
    @require_auth
    def network_status_route():
        return jsonify(get_network_status())

    @bp.delete("/wifi/sta")
    @require_auth
    def wifi_forget():
        wifi_forget_stub()
        services.event_log.add("Farm WiFi forgotten")
        return jsonify({"ok": True})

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

    return bp
