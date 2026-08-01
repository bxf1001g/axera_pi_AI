from __future__ import annotations

import os
from pathlib import Path

from flask import Flask

from .api import VisionServices, create_api_blueprint
from .discovery import LoRaDiscovery
from .event_log import EventLog
from .gun_store import GunStore
from .session_manager import SessionManager


def default_data_dir() -> Path:
    env = os.environ.get("AXONYX_DATA_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent / "vision_data"


def register_vision_api(
    app: Flask,
    *,
    send_lora,
    get_armed,
    set_armed,
    get_detection_snapshot,
    get_last_fire_at,
    data_dir: Path | None = None,
) -> VisionServices:
    """Attach Thunder mobile API blueprint to Flask app."""
    data_dir = data_dir or default_data_dir()
    vision_id = os.environ.get("AXONYX_VISION_ID", "VN-A3F29C10")
    pairing_code = os.environ.get("AXONYX_PAIRING_CODE", "TXE1-7K2M")
    model = os.environ.get("AXONYX_VISION_MODEL", "ThunderXe1")
    camera_count = int(os.environ.get("AXONYX_CAMERA_COUNT", "2"))

    gun_store = GunStore(data_dir)
    discovery = LoRaDiscovery()
    session_manager = SessionManager(pairing_code)
    event_log = EventLog()

    services = VisionServices(
        vision_id=vision_id,
        model=model,
        camera_count=camera_count,
        session_manager=session_manager,
        gun_store=gun_store,
        discovery=discovery,
        event_log=event_log,
        send_lora=send_lora,
        get_armed=get_armed,
        set_armed=set_armed,
        get_detection_snapshot=get_detection_snapshot,
        get_last_fire_at=get_last_fire_at,
    )
    app.register_blueprint(create_api_blueprint(services))
    return services
