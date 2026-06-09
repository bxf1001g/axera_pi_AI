"""RTSP + YOLO bird detection with motion filter and LoRa auto-fire callback."""
from __future__ import annotations

import logging
import math
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import cv2
from ultralytics import YOLO

log = logging.getLogger("bird_detector")


@dataclass
class DetectionState:
    armed: bool = True
    total_fires: int = 0
    last_fire_at: float = 0.0
    fps: float = 0.0
    confirmed_birds: int = 0
    consecutive_confirmed: int = 0
    model_loaded: bool = False
    camera_ok: bool = False
    last_error: str = ""
    last_frame_jpg: bytes = b""
    lock: threading.Lock = field(default_factory=threading.Lock)


def center_of(box):
    x1, y1, x2, y2 = box
    return ((x1 + x2) // 2, (y1 + y2) // 2)


def distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def clip_box(box, w, h):
    x1, y1, x2, y2 = box
    return (
        max(0, min(w - 1, x1)),
        max(0, min(h - 1, y1)),
        max(0, min(w, x2)),
        max(0, min(h, y2)),
    )


def motion_ratio(mask, box):
    x1, y1, x2, y2 = box
    if x2 <= x1 or y2 <= y1:
        return 0.0
    roi = mask[y1:y2, x1:x2]
    return cv2.countNonZero(roi) / float(roi.size) if roi.size else 0.0


def make_motion_mask(prev_gray, gray):
    diff = cv2.absdiff(prev_gray, gray)
    _, mask = cv2.threshold(diff, 20, 255, cv2.THRESH_BINARY)
    return cv2.dilate(mask, None, iterations=2)


class BirdDetectionLoop(threading.Thread):
    """Background thread: RTSP -> YOLO -> motion filter -> fire callback."""

    def __init__(
        self,
        cfg: dict,
        state: DetectionState,
        get_fire_params: Callable[[], dict],
        fire_fn: Callable[[dict], None],
    ):
        super().__init__(daemon=True, name="bird-detector")
        self.cfg = cfg
        self.state = state
        self.get_fire_params = get_fire_params
        self.fire_fn = fire_fn
        self.stop_event = threading.Event()
        self.tracks: dict = {}
        self.next_track_id = 1
        self.consecutive_confirmed = 0

    def stop(self):
        self.stop_event.set()

    def open_rtsp(self) -> cv2.VideoCapture:
        url = self.cfg["camera"]["rtsp_url"]
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        if not cap.isOpened():
            raise RuntimeError(f"Could not open RTSP stream: {url}")
        cap.set(cv2.CAP_PROP_BUFFERSIZE, int(self.cfg["camera"].get("buffer_size", 1)))
        ok, _ = cap.read()
        if not ok:
            cap.release()
            raise RuntimeError(f"Could not read first frame from RTSP: {url}")
        log.info("RTSP camera ready: %s", url.split("@")[-1])
        return cap

    def maybe_fire(self, confirmed_count: int):
        trigger = self.cfg["trigger"]
        with self.state.lock:
            armed = self.state.armed and trigger.get("enabled", True)
            cooldown_s = float(trigger["cooldown_s"])
            since_last = time.time() - self.state.last_fire_at

        if not armed:
            return
        if confirmed_count == 0:
            self.consecutive_confirmed = 0
            with self.state.lock:
                self.state.consecutive_confirmed = 0
            return

        self.consecutive_confirmed += 1
        with self.state.lock:
            self.state.consecutive_confirmed = self.consecutive_confirmed

        need = int(trigger["required_consecutive_frames"])
        if self.consecutive_confirmed < need:
            return
        if self.state.last_fire_at and since_last < cooldown_s:
            log.info(
                "[YOLO] bird confirmed but cooldown active (%.1fs / %.1fs)",
                since_last,
                cooldown_s,
            )
            return

        log.warning("[YOLO] BIRD CONFIRMED — auto-fire via secure LoRa")
        try:
            fire_params = self.get_fire_params()
            self.fire_fn(fire_params)
            with self.state.lock:
                self.state.total_fires += 1
                self.state.last_fire_at = time.time()
        except Exception as exc:
            log.error("[YOLO] LoRa TX failed: %s", exc)
            with self.state.lock:
                self.state.last_error = str(exc)
        self.consecutive_confirmed = 0
        with self.state.lock:
            self.state.consecutive_confirmed = 0

    def run(self):
        model_cfg = self.cfg["model"]
        weights = Path(model_cfg["path"])
        if not weights.exists():
            msg = f"Model weights not found: {weights}"
            log.error(msg)
            with self.state.lock:
                self.state.last_error = msg
            return

        try:
            model = YOLO(str(weights))
            with self.state.lock:
                self.state.model_loaded = True
            log.info("Loaded YOLO model: %s", weights)
        except Exception as exc:
            msg = f"Failed to load model: {exc}"
            log.error(msg)
            with self.state.lock:
                self.state.last_error = msg
            return

        target_cls = model_cfg["target_class"]
        imgsz = int(model_cfg["imgsz"])
        device = model_cfg.get("device", "cpu")

        cap = None
        retry_delay = 5.0
        while not self.stop_event.is_set() and cap is None:
            try:
                cap = self.open_rtsp()
                with self.state.lock:
                    self.state.camera_ok = True
                    self.state.last_error = ""
            except Exception as exc:
                msg = str(exc)
                log.warning("%s — retry in %.0fs", msg, retry_delay)
                with self.state.lock:
                    self.state.camera_ok = False
                    self.state.last_error = msg
                self.stop_event.wait(retry_delay)

        if cap is None:
            return

        prev_gray = None
        last_t = time.time()
        fps_smooth = 0.0
        jpeg_q = int(self.cfg.get("ui", {}).get("jpeg_quality", 70))

        while not self.stop_event.is_set():
            ok, frame = cap.read()
            if not ok:
                log.warning("RTSP frame read failed; reconnecting…")
                cap.release()
                cap = None
                with self.state.lock:
                    self.state.camera_ok = False
                while not self.stop_event.is_set() and cap is None:
                    try:
                        cap = self.open_rtsp()
                        with self.state.lock:
                            self.state.camera_ok = True
                    except Exception as exc:
                        with self.state.lock:
                            self.state.last_error = str(exc)
                        self.stop_event.wait(retry_delay)
                prev_gray = None
                continue

            det_cfg = self.cfg["detection"]
            conf_thr = float(det_cfg["conf_threshold"])
            min_motion = float(det_cfg["min_motion_ratio"])
            min_move_px = float(det_cfg["min_movement_px"])
            confirm_hits = int(det_cfg["confirm_moving_hits"])
            track_max_d = float(det_cfg["track_max_distance"])
            track_max_age = int(det_cfg["track_max_age"])
            trace_len = int(det_cfg["trace_length"])

            annotated = frame.copy()
            gray = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (5, 5), 0)
            mmask = make_motion_mask(prev_gray, gray) if prev_gray is not None else None
            prev_gray = gray

            results = model.predict(
                frame, conf=conf_thr, imgsz=imgsz, device=device, verbose=False
            )
            h, w = frame.shape[:2]

            detections = []
            for b in results[0].boxes:
                cls_name = model.names[int(b.cls[0])]
                if cls_name != target_cls:
                    continue
                xyxy = clip_box([int(v) for v in b.xyxy[0].tolist()], w, h)
                detections.append(
                    {
                        "box": xyxy,
                        "conf": float(b.conf[0]),
                        "center": center_of(xyxy),
                        "motion": motion_ratio(mmask, xyxy) if mmask is not None else 0.0,
                    }
                )

            used = set()
            active = set()
            for d in detections:
                best_id, best_d = None, track_max_d
                for tid, tr in self.tracks.items():
                    if tid in used or tr["age"] > track_max_age:
                        continue
                    dd = distance(tr["center"], d["center"])
                    if dd < best_d:
                        best_d, best_id = dd, tid

                is_moving = d["motion"] >= min_motion
                if best_id is None:
                    self.tracks[self.next_track_id] = {
                        "center": d["center"],
                        "box": d["box"],
                        "conf": d["conf"],
                        "age": 0,
                        "trace": deque([d["center"]], maxlen=trace_len),
                        "moving_hits": 1 if is_moving else 0,
                        "confirmed": False,
                    }
                    used.add(self.next_track_id)
                    active.add(self.next_track_id)
                    self.next_track_id += 1
                else:
                    tr = self.tracks[best_id]
                    disp = distance(tr["center"], d["center"])
                    is_moving = is_moving or disp >= min_move_px
                    tr["center"] = d["center"]
                    tr["box"] = d["box"]
                    tr["conf"] = d["conf"]
                    tr["age"] = 0
                    tr["trace"].append(d["center"])
                    tr["moving_hits"] = (
                        (tr["moving_hits"] + 1) if is_moving else max(0, tr["moving_hits"] - 1)
                    )
                    tr["confirmed"] = tr["moving_hits"] >= confirm_hits
                    used.add(best_id)
                    active.add(best_id)

            stale = []
            for tid, tr in self.tracks.items():
                if tid not in active:
                    tr["age"] += 1
                if tr["age"] > track_max_age:
                    stale.append(tid)
            for tid in stale:
                del self.tracks[tid]

            confirmed = [t for t in self.tracks.values() if t["confirmed"] and t["age"] == 0]

            if self.cfg["trigger"].get("daylight_only", False):
                if gray.mean() < float(self.cfg["trigger"]["brightness_threshold"]):
                    confirmed = []

            self.maybe_fire(len(confirmed))

            for tr in self.tracks.values():
                if tr["age"] > 0:
                    continue
                x1, y1, x2, y2 = tr["box"]
                color = (0, 255, 0) if tr["confirmed"] else (0, 200, 255)
                label = f"{'BIRD' if tr['confirmed'] else 'check'} {tr['conf']:.2f}"
                cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
                cv2.putText(
                    annotated,
                    label,
                    (x1, max(20, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    color,
                    2,
                )

            now = time.time()
            dt = now - last_t
            last_t = now
            inst_fps = 1.0 / dt if dt > 0 else 0.0
            fps_smooth = 0.9 * fps_smooth + 0.1 * inst_fps if fps_smooth else inst_fps

            with self.state.lock:
                self.state.fps = fps_smooth
                self.state.confirmed_birds = len(confirmed)

            hud = (
                f"FPS {fps_smooth:4.1f} | birds {len(confirmed)} | "
                f"armed {self.state.armed} | fires {self.state.total_fires}"
            )
            cv2.putText(
                annotated, hud, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 0), 2
            )

            ok2, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, jpeg_q])
            if ok2:
                with self.state.lock:
                    self.state.last_frame_jpg = buf.tobytes()

        if cap is not None:
            cap.release()
        log.info("Bird detection loop stopped")
