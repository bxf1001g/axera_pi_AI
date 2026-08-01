#!/usr/bin/env python3
"""Axonyx Thunder Phase 1 — Vision REST API + bird detect + LoRa on Radxa Cubie A7S.

Serves mobile app (`docs/VISION_API.md`):
  - REST on port 8080 (pairing, guns, arm, status)
  - MJPEG on GET /stream?cam=1

Deploy on Cubie:
  pip3 install flask ultralytics opencv-python-headless spidev pycryptodome
  scp -r vision/ lora_protocol.py radxa/ ~/ 
  PYTHONPATH=$HOME python3 ~/radxa/thunder_server.py

Bench (USB tether, no hotspot):
  PYTHONPATH=$HOME python3 ~/radxa/thunder_server.py \\
    --source usb --usb-device /dev/video0 --no-lora

Phone app: set base URL http://192.168.137.64:8080, pairing code TXE1-7K2M (or env).
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
import zlib
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from flask import Flask, Response, jsonify, request

REPO_ROOT = Path(__file__).resolve().parents[1]
RADXA_DIR = Path(__file__).resolve().parent
LORA_DIR = RADXA_DIR / "lora"
for p in (REPO_ROOT, RADXA_DIR, LORA_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from lora_protocol import (  # noqa: E402
    CMD_BIND,
    CMD_FIRE,
    CMD_PARAM,
    CMD_STOP,
    PersistentNonceManager,
    SLOT_BROADCAST,
    WIRE_LEN,
    build_wire_packet,
)
from vision.bootstrap import register_vision_api  # noqa: E402

log = logging.getLogger("thunder.server")

DEFAULT_DATA = Path.home() / ".axonyx"
LORA_MOCK = os.environ.get("LORA_MOCK", "").lower() in ("1", "true", "yes")


def placeholder_jpeg(text: str) -> bytes:
    img = np.zeros((540, 960, 3), dtype=np.uint8)
    img[:] = (32, 36, 40)
    cv2.putText(
        img,
        text,
        (40, 260),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (180, 200, 180),
        2,
        cv2.LINE_AA,
    )
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 75])
    return buf.tobytes() if ok else b""


def vision_id_from_machine() -> str:
    env = os.environ.get("AXONYX_VISION_ID", "").strip().upper()
    if env:
        return env
    mid_path = Path("/etc/machine-id")
    if mid_path.is_file():
        mid = mid_path.read_text(encoding="utf-8").strip()
        h = zlib.crc32(mid.encode("utf-8")) & 0xFFFFFFFF
        return f"VN-{h:08X}"
    return "VN-A3F29C10"


def pairing_code() -> str:
    return os.environ.get("AXONYX_PAIRING_CODE", "TXE1-7K2M").strip().upper()


class LoRaBridge:
    def __init__(self, spi_dev: str = "/dev/spidev1.0") -> None:
        self._lock = threading.Lock()
        self._nonce = PersistentNonceManager()
        log.info("LoRa nonce floor=%s (next=%s)", self._nonce.peek(), self._nonce.peek() + 1)
        self._modem = None
        self._spi = self._busy = self._reset = None
        self._spi_dev = spi_dev
        self.last_fire_at = 0.0

    def init(self) -> None:
        if LORA_MOCK:
            log.warning("LORA_MOCK=1 — packets logged only")
            return
        from sx1262_modem import open_modem  # noqa: E402

        self._modem, self._spi, self._busy, self._reset = open_modem(spi_dev=self._spi_dev)
        self._modem.init_lora()
        log.info("SX1262 LoRa ready")

    def close(self) -> None:
        if self._spi is not None:
            self._spi.close()
        if self._busy is not None:
            self._busy.close()
        if self._reset is not None:
            self._reset.close()

    def send(
        self,
        cmd: int,
        params=None,
        *,
        target_slot: int = SLOT_BROADCAST,
        gun_id: str | None = None,
        vision_id: str | None = None,
    ) -> None:
        with self._lock:
            nonce = self._nonce.next()
            wire = build_wire_packet(
                cmd,
                nonce,
                params,
                target_slot=target_slot,
                gun_id=gun_id,
                vision_id=vision_id,
            )
            if len(wire) != WIRE_LEN:
                raise ValueError(f"wire len {len(wire)}")
            log.info("LoRa TX cmd=0x%02x nonce=%s slot=%s", cmd, nonce, target_slot)
            if LORA_MOCK or self._modem is None:
                return
            attempts = 3 if cmd in (CMD_FIRE, CMD_PARAM, CMD_BIND) else 1
            for attempt in range(attempts):
                self._modem.transmit(wire)
                if attempt < attempts - 1:
                    time.sleep(0.08)
            if cmd == CMD_FIRE:
                self.last_fire_at = time.time()


def build_app(
    *,
    vision_id: str,
    pairing: str,
    lora: LoRaBridge,
    detection_status: dict,
    armed_flag: dict,
    frame_buffer,
    vision_services_holder: dict,
) -> Flask:
    app = Flask(__name__)

    def send_lora(cmd, params=None, *, target_slot=SLOT_BROADCAST, gun_id=None, vision_id=None):
        lora.send(cmd, params, target_slot=target_slot, gun_id=gun_id, vision_id=vision_id)

    def get_armed() -> bool:
        return bool(armed_flag.get("v", False))

    def set_armed(value: bool) -> None:
        armed_flag["v"] = value

    def get_detection_snapshot() -> dict:
        return {
            "fps": float(detection_status.get("infer_fps") or detection_status.get("cap_fps") or 0),
            "confirmed_birds": int(detection_status.get("detections", 0)),
            "camera_ok": bool(detection_status.get("camera_ok", False)),
        }

    services = register_vision_api(
        app,
        send_lora=send_lora,
        get_armed=get_armed,
        set_armed=set_armed,
        get_detection_snapshot=get_detection_snapshot,
        get_last_fire_at=lambda: lora.last_fire_at,
        data_dir=Path(os.environ.get("AXONYX_DATA_DIR", str(DEFAULT_DATA))),
    )
    vision_services_holder["services"] = services

    @app.get("/")
    def index():
        return jsonify(
            {
                "name": "Axonyx Thunder Vision",
                "vision_id": vision_id,
                "api": "/api/status",
                "stream": "/stream?cam=1",
                "docs": "docs/VISION_API.md",
            }
        )

    @app.get("/api/device")
    def device_info():
        return jsonify(
            {
                "vision_id": vision_id,
                "model": services.model,
                "camera_count": services.camera_count,
                "pairing_required": True,
            }
        )

    @app.get("/stream")
    def mjpeg_stream():
        boundary = "frame"
        waiting = placeholder_jpeg(
            "Camera starting — USB warm-up…"
            if str(detection_status.get("camera_source", "")).lower()
            in ("usb", "uvc", "webcam")
            else "Camera starting — ISP warm-up…"
        )
        error_img = placeholder_jpeg("Camera error — check journal / sudo gst")

        def generate():
            started = time.time()
            while True:
                jpg = frame_buffer.get_jpeg() if frame_buffer else b""
                if not jpg:
                    if detection_status.get("camera_error"):
                        jpg = error_img
                    elif time.time() - started < 180:
                        jpg = waiting
                if jpg:
                    yield (
                        f"--{boundary}\r\n"
                        "Content-Type: image/jpeg\r\n\r\n"
                    ).encode() + jpg + b"\r\n"
                time.sleep(0.05)

        return Response(
            generate(),
            mimetype=f"multipart/x-mixed-replace; boundary={boundary}",
        )

    return app


def detection_thread(
    args: argparse.Namespace,
    lora: LoRaBridge,
    armed_flag: dict,
    detection_status: dict,
    frame_buffer,
    vision_services_holder: dict,
) -> None:
    from bird_lora_test import (  # noqa: E402
        FrameBuffer,
        open_capture,
        parse_source,
        parse_stream_boost,
        run_detection_loop,
    )
    from bird_tracker import tracker_cfg_from_args  # noqa: E402
    from inference import load_detector  # noqa: E402

    cap = None
    src = str(args.source).lower()
    if src in ("imx415", "csi", "radxa") or src.startswith("imx415:"):
        from bird_lora_test import release_imx415_device  # noqa: E402

        release_imx415_device(args.capture_device)
    try:
        cap = open_capture(
            parse_source(args.source),
            capture_device=args.capture_device,
            capture_width=args.capture_width,
            capture_height=args.capture_height,
            capture_fps=args.capture_fps,
            large_mode=args.large_mode,
            out_width=args.stream_width,
            out_height=args.stream_height,
            warmup_frames=args.warmup_frames,
            usb_device=args.usb_device,
        )
    except SystemExit as exc:
        log.error("Camera open failed: %s", exc)
        detection_status["camera_ok"] = False
        detection_status["camera_error"] = True
        return
    detection_status["camera_error"] = False

    try:
        model = load_detector(
            args.backend,
            args.weights,
            infer_mode=getattr(args, "infer_mode", "full"),
            tile_overlap=getattr(args, "tile_overlap", 0.15),
            target_class=args.target_class,
        )
    except SystemExit as exc:
        log.error("%s", exc)
        detection_status["camera_ok"] = False
        cap.release()
        return
    names = model.names

    if args.backend == "onnx":
        import numpy as np

        log.info("Warming up ONNX Runtime session (first infer is slow)…")
        stub = np.zeros((max(args.stream_height, 480), max(args.stream_width, 640), 3), np.uint8)
        model.predict(stub, imgsz=args.imgsz, conf=args.conf, verbose=False)
    elif args.backend == "npu":
        import numpy as np

        log.info("NPU warmup (loads .nb + VIPLite — first infer is slow)…")
        stub = np.zeros((max(args.stream_height, 480), max(args.stream_width, 640), 3), np.uint8)
        model.predict(stub, imgsz=args.imgsz, conf=args.conf, verbose=False)

    det_args = SimpleNamespace(
        imgsz=args.imgsz,
        infer_every=args.infer_every,
        conf=args.conf,
        target_class=args.target_class,
        frames=args.frames,
        cooldown=args.cooldown,
        stream_width=args.stream_width,
        stream_height=args.stream_height,
        jpeg_quality=args.jpeg_quality,
        stream_boost=parse_stream_boost(args.stream_boost),
        show=False,
        debug=args.debug,
        dry_run=False,
        no_motion_filter=args.no_motion_filter,
        confirm_hits=args.confirm_hits,
        min_motion_ratio=args.min_motion_ratio,
        tracker_cfg=tracker_cfg_from_args(args),
    )

    def tx_fire() -> None:
        svc = vision_services_holder.get("services")
        params = None
        slot = 0
        if svc is not None:
            guns = svc.gun_store.list_bound()
            if guns:
                gun = guns[0]
                slot = gun.slot
                params = {k: int(gun.params[k]) for k in gun.params if k != "cd"}
        if params is None:
            from bird_lora_test import DEFAULT_FIRE_PARAMS  # noqa: E402

            params = dict(DEFAULT_FIRE_PARAMS)
        try:
            lora.send(CMD_FIRE, params, target_slot=slot)
            svc.event_log.add(f"Auto FIRE slot {slot}") if svc else None
        except Exception as exc:
            log.error("Auto FIRE failed: %s", exc)

    try:
        run_detection_loop(
            cap=cap,
            model=model,
            names=names,
            args=det_args,
            frame_buffer=frame_buffer,
            tx_fire=tx_fire,
            armed_getter=lambda: bool(armed_flag.get("v", False)),
            status_out=detection_status,
        )
    except Exception:
        log.exception("Detection thread stopped")
        detection_status["camera_error"] = True
    finally:
        cap.release()
        detection_status["camera_ok"] = False


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    parser = argparse.ArgumentParser(description="Axonyx Thunder vision server (Cubie)")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--vision-id", default=None, help="VN-xxxxxxxx (default: from machine-id)")
    parser.add_argument("--pairing-code", default=None)
    parser.add_argument("--weights", type=Path, default=None)
    parser.add_argument(
        "--backend",
        default="pt",
        choices=["pt", "onnx", "npu"],
        help="pt | onnx (CPU ORT) | npu (VIPLite .nb via yolo26_demo)",
    )
    parser.add_argument("--source", default="imx415")
    parser.add_argument("--usb-device", default="auto")
    parser.add_argument("--capture-device", default="/dev/video4")
    parser.add_argument("--capture-width", type=int, default=1920)
    parser.add_argument("--capture-height", type=int, default=1080)
    parser.add_argument("--capture-fps", type=int, default=15)
    parser.add_argument("--large-mode", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--warmup-frames", type=int, default=30)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--infer-every", type=int, default=3)
    parser.add_argument("--conf", type=float, default=0.20)
    parser.add_argument("--frames", type=int, default=4, help="consecutive frames with confirmed moving bird")
    parser.add_argument("--cooldown", type=float, default=30.0)
    parser.add_argument(
        "--no-motion-filter",
        action="store_true",
        help="fire on raw YOLO detections (no motion/track gate)",
    )
    parser.add_argument("--confirm-hits", type=int, default=2, help="frames of motion to confirm track")
    parser.add_argument("--min-motion-ratio", type=float, default=0.002)
    parser.add_argument(
        "--track-max-distance",
        type=float,
        default=70.0,
        help="max px between frames to keep same track (raise for fast crossers)",
    )
    parser.add_argument("--stream-width", type=int, default=1920)
    parser.add_argument("--stream-height", type=int, default=1080)
    parser.add_argument("--jpeg-quality", type=int, default=80)
    parser.add_argument(
        "--stream-boost",
        default="",
        help="Optional alpha,beta MJPEG brightness boost (CSI: 1.18,22)",
    )
    parser.add_argument("--target-class", default="bird")
    parser.add_argument(
        "--infer-mode",
        default="tile_2x2",
        choices=["full", "tile_2x2"],
        help="NPU tiling: full@640 or 2x2 scan (recommended for pond)",
    )
    parser.add_argument("--tile-overlap", type=float, default=0.15, help="fractional overlap for tile_2x2")
    parser.add_argument("--spi", default="/dev/spidev1.0")
    parser.add_argument("--no-lora", action="store_true", help="detect/stream only; no SX1262 TX")
    parser.add_argument("--no-detect", action="store_true", help="API only (dev)")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    vid = (args.vision_id or vision_id_from_machine()).upper()
    code = (args.pairing_code or pairing_code()).upper()

    os.environ.setdefault("AXONYX_VISION_ID", vid)
    os.environ.setdefault("AXONYX_PAIRING_CODE", code)
    os.environ.setdefault("AXONYX_DATA_DIR", str(DEFAULT_DATA))
    os.environ.setdefault("AXONYX_CAMERA_COUNT", "1")
    os.environ.setdefault("AXONYX_SUDO_PW", "radxa")

    from bird_lora_test import FrameBuffer  # noqa: E402

    frame_buffer = FrameBuffer()
    detection_status: dict = {"camera_ok": False, "detections": 0, "cap_fps": 0, "infer_fps": 0}
    detection_status["camera_source"] = args.source
    armed_flag: dict = {"v": False}
    try:
        from field_config import armed_on_boot  # noqa: WPS433

        armed_flag["v"] = armed_on_boot()
        if armed_flag["v"]:
            log.info("field_config: armed_on_boot=true")
    except Exception:
        pass
    vision_services_holder: dict = {}
    lora = LoRaBridge(spi_dev=args.spi)

    if not args.no_lora:
        try:
            lora.init()
        except Exception as exc:
            log.error("LoRa init failed: %s (use --no-lora or LORA_MOCK=1)", exc)

    app = build_app(
        vision_id=vid,
        pairing=code,
        lora=lora,
        detection_status=detection_status,
        armed_flag=armed_flag,
        frame_buffer=frame_buffer,
        vision_services_holder=vision_services_holder,
    )

    if not args.no_detect:
        if args.source.lower() in ("imx415", "csi", "radxa") or str(args.source).startswith(
            "imx415:"
        ):
            from bird_lora_test import ensure_gst_sudo  # noqa: E402

            try:
                ensure_gst_sudo()
            except SystemExit as exc:
                log.error("%s", exc)
                detection_status["camera_error"] = True
                args.no_detect = True

    if not args.no_detect:
        t = threading.Thread(
            target=detection_thread,
            args=(args, lora, armed_flag, detection_status, frame_buffer, vision_services_holder),
            name="detection",
            daemon=True,
        )
        t.start()

    print(f"Thunder vision server  vision_id={vid}  pairing={code}")
    print(f"REST + stream  http://{args.host}:{args.port}/")
    print(f"Device info     http://{args.host}:{args.port}/api/device")
    print("Pairing: scan QR with id above, secret from AXONYX_PAIRING_CODE")

    try:
        app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)
    finally:
        lora.close()


if __name__ == "__main__":
    main()
