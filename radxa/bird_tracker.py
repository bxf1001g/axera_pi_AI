"""Motion + centroid tracking filter for bird detections (Luckfox/Jetson parity)."""
from __future__ import annotations

import math
from collections import deque

import cv2

# Only confirmed MOVING tracks should trigger LoRa FIRE.
DEFAULT_TRACKER_CFG: dict = {
    "min_motion_ratio": 0.002,
    "min_movement_px": 5.0,
    "confirm_moving_hits": 2,
    "track_max_distance": 70.0,
    "track_max_age": 15,
    "trace_length": 6,
}


def center_of(box: tuple[int, int, int, int]) -> tuple[int, int]:
    x1, y1, x2, y2 = box
    return ((x1 + x2) // 2, (y1 + y2) // 2)


def distance(a: tuple[int, int], b: tuple[int, int]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def clip_box(box: tuple[int, int, int, int], w: int, h: int) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = box
    return (
        max(0, min(w - 1, x1)),
        max(0, min(h - 1, y1)),
        max(0, min(w, x2)),
        max(0, min(h, y2)),
    )


def motion_ratio(mask, box: tuple[int, int, int, int]) -> float:
    x1, y1, x2, y2 = box
    if x2 <= x1 or y2 <= y1:
        return 0.0
    roi = mask[y1:y2, x1:x2]
    return cv2.countNonZero(roi) / float(roi.size) if roi.size else 0.0


def make_motion_mask(prev_gray, gray):
    diff = cv2.absdiff(prev_gray, gray)
    _, mask = cv2.threshold(diff, 20, 255, cv2.THRESH_BINARY)
    return cv2.dilate(mask, None, iterations=2)


def detections_from_yolo(
    result,
    names: dict,
    target: str,
    conf_thr: float,
    frame_w: int,
    frame_h: int,
    motion_mask,
) -> list[dict]:
    out: list[dict] = []
    if result.boxes is None:
        return out
    for box in result.boxes:
        conf = float(box.conf[0])
        if conf < conf_thr:
            continue
        cls_id = int(box.cls[0])
        if names.get(cls_id, str(cls_id)) != target:
            continue
        xyxy = clip_box(tuple(int(v) for v in box.xyxy[0].tolist()), frame_w, frame_h)
        out.append(
            {
                "box": xyxy,
                "conf": conf,
                "center": center_of(xyxy),
                "motion": motion_ratio(motion_mask, xyxy) if motion_mask is not None else 0.0,
            }
        )
    return out


class BirdTracker:
    """Track-by-nearest-centroid; confirm only when motion + hits threshold met."""

    def __init__(self, det_cfg: dict | None = None) -> None:
        self.det_cfg = {**DEFAULT_TRACKER_CFG, **(det_cfg or {})}
        self.tracks: dict[int, dict] = {}
        self.next_track_id = 1

    def update(self, detections: list[dict], frame_w: int, frame_h: int) -> list[dict]:
        track_max_d = float(self.det_cfg["track_max_distance"])
        track_max_age = int(self.det_cfg["track_max_age"])
        confirm_hits = int(self.det_cfg["confirm_moving_hits"])
        min_move_px = float(self.det_cfg["min_movement_px"])

        used: set[int] = set()
        active: set[int] = set()
        for d in detections:
            best_id, best_d = None, track_max_d
            for tid, tr in self.tracks.items():
                if tid in used or tr["age"] > track_max_age:
                    continue
                dd = distance(tr["center"], d["center"])
                if dd < best_d:
                    best_d, best_id = dd, tid

            is_moving = d.get("motion", 0.0) >= float(self.det_cfg["min_motion_ratio"])
            trace_len = int(self.det_cfg["trace_length"])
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
                tr["box"] = clip_box(d["box"], frame_w, frame_h)
                tr["conf"] = d["conf"]
                tr["age"] = 0
                tr["trace"].append(d["center"])
                tr["moving_hits"] = (
                    (tr["moving_hits"] + 1) if is_moving else max(0, tr["moving_hits"] - 1)
                )
                tr["confirmed"] = tr["moving_hits"] >= confirm_hits
                used.add(best_id)
                active.add(best_id)

        stale: list[int] = []
        for tid, tr in self.tracks.items():
            if tid not in active:
                tr["age"] += 1
            if tr["age"] > track_max_age:
                stale.append(tid)
        for tid in stale:
            del self.tracks[tid]

        return [t for t in self.tracks.values() if t["confirmed"] and t["age"] == 0]

    def draw(self, frame, *, draw_traces: bool = True) -> int:
        """Draw tracks; return count of confirmed visible tracks."""
        confirmed_n = 0
        for tr in self.tracks.values():
            if tr["age"] > 0:
                continue
            x1, y1, x2, y2 = tr["box"]
            if tr["confirmed"]:
                color = (0, 255, 0)
                label = f"BIRD {tr['conf']:.2f}"
                confirmed_n += 1
            else:
                color = (0, 200, 255)
                label = f"check {tr['conf']:.2f}"
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                frame,
                label,
                (x1, max(20, y1 - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                2,
            )
            if draw_traces and len(tr["trace"]) > 1:
                pts = list(tr["trace"])
                for i in range(1, len(pts)):
                    cv2.line(frame, pts[i - 1], pts[i], color, 1)
        return confirmed_n


def tracker_cfg_from_args(args) -> dict:
    """Build tracker config from argparse namespace."""
    cfg = dict(DEFAULT_TRACKER_CFG)
    if hasattr(args, "confirm_hits"):
        cfg["confirm_moving_hits"] = int(args.confirm_hits)
    if hasattr(args, "min_motion_ratio"):
        cfg["min_motion_ratio"] = float(args.min_motion_ratio)
    if hasattr(args, "track_max_distance"):
        cfg["track_max_distance"] = float(args.track_max_distance)
    return cfg
