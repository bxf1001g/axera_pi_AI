"""Tiled (sliced) bird detection — used by NPU tile_2x2 infer mode."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import cv2
import numpy as np

BIRD_LABEL = "bird"


@dataclass(frozen=True)
class Detection:
    x1: float
    y1: float
    x2: float
    y2: float
    conf: float
    cls_id: int
    label: str = BIRD_LABEL

    @property
    def area(self) -> float:
        return max(0.0, self.x2 - self.x1) * max(0.0, self.y2 - self.y1)

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) * 0.5, (self.y1 + self.y2) * 0.5)


@dataclass(frozen=True)
class TileSpec:
    row: int
    col: int
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def width(self) -> int:
        return self.x1 - self.x0

    @property
    def height(self) -> int:
        return self.y1 - self.y0


def iter_tiles(
    width: int,
    height: int,
    *,
    rows: int = 2,
    cols: int = 2,
    overlap: float = 0.15,
) -> Iterable[TileSpec]:
    """Tile windows centered on a uniform grid with fractional overlap."""
    if rows < 1 or cols < 1:
        raise ValueError("rows and cols must be >= 1")
    overlap = max(0.0, min(0.45, overlap))
    step_x = width / cols
    step_y = height / rows
    tile_w = step_x * (1.0 + overlap) if cols > 1 else float(width)
    tile_h = step_y * (1.0 + overlap) if rows > 1 else float(height)
    for r in range(rows):
        for c in range(cols):
            cx = (c + 0.5) * step_x
            cy = (r + 0.5) * step_y
            x0 = int(max(0, round(cx - tile_w / 2)))
            y0 = int(max(0, round(cy - tile_h / 2)))
            x1 = int(min(width, round(cx + tile_w / 2)))
            y1 = int(min(height, round(cy + tile_h / 2)))
            if x1 <= x0 or y1 <= y0:
                continue
            yield TileSpec(r, c, x0, y0, x1, y1)


def split_frame_tiles(
    frame: np.ndarray,
    *,
    rows: int = 2,
    cols: int = 2,
    overlap: float = 0.15,
) -> list[tuple[TileSpec, np.ndarray]]:
    h, w = frame.shape[:2]
    out: list[tuple[TileSpec, np.ndarray]] = []
    for spec in iter_tiles(w, h, rows=rows, cols=cols, overlap=overlap):
        crop = frame[spec.y0 : spec.y1, spec.x0 : spec.x1]
        if crop.size:
            out.append((spec, crop))
    return out


def _iou(a: Detection, b: Detection) -> float:
    ix1 = max(a.x1, b.x1)
    iy1 = max(a.y1, b.y1)
    ix2 = min(a.x2, b.x2)
    iy2 = min(a.y2, b.y2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    union = a.area + b.area - inter
    return inter / union if union > 0 else 0.0


def nms_detections(dets: list[Detection], iou_thresh: float = 0.45) -> list[Detection]:
    if not dets:
        return []
    ordered = sorted(dets, key=lambda d: d.conf, reverse=True)
    kept: list[Detection] = []
    for det in ordered:
        if all(_iou(det, k) < iou_thresh for k in kept):
            kept.append(det)
    return kept


def merge_tile_detections(
    per_tile: list[tuple[TileSpec, list[Detection]]],
    *,
    iou_thresh: float = 0.45,
) -> list[Detection]:
    merged: list[Detection] = []
    for spec, dets in per_tile:
        for d in dets:
            merged.append(
                Detection(
                    x1=d.x1 + spec.x0,
                    y1=d.y1 + spec.y0,
                    x2=d.x2 + spec.x0,
                    y2=d.y2 + spec.y0,
                    conf=d.conf,
                    cls_id=d.cls_id,
                    label=d.label,
                )
            )
    return nms_detections(merged, iou_thresh=iou_thresh)


def detections_from_predict_result(
    result: Any,
    names: dict[int, str],
    *,
    target_class: str = BIRD_LABEL,
    conf_thr: float = 0.0,
) -> list[Detection]:
    boxes = getattr(result, "boxes", None)
    if boxes is None or len(boxes) == 0:
        return []
    out: list[Detection] = []
    for box in boxes:
        conf = float(box.conf[0])
        if conf < conf_thr:
            continue
        cls_id = int(box.cls[0])
        label = names.get(cls_id, str(cls_id))
        if label != target_class:
            continue
        x1, y1, x2, y2 = (float(v) for v in box.xyxy[0].tolist())
        if x2 <= x1 or y2 <= y1:
            continue
        out.append(Detection(x1, y1, x2, y2, conf, cls_id, label))
    return out


def predict_full(
    model: Any,
    frame: np.ndarray,
    *,
    imgsz: int,
    conf: float,
    target_class: str = BIRD_LABEL,
) -> list[Detection]:
    result = model.predict(frame, imgsz=imgsz, conf=conf, verbose=False)[0]
    names = getattr(model, "names", {})
    return detections_from_predict_result(result, names, target_class=target_class, conf_thr=conf)


def predict_tiled(
    model: Any,
    frame: np.ndarray,
    *,
    imgsz: int,
    conf: float,
    rows: int = 2,
    cols: int = 2,
    overlap: float = 0.15,
    target_class: str = BIRD_LABEL,
    iou_thresh: float = 0.45,
    predict_fn: Any | None = None,
) -> tuple[list[Detection], list[tuple[TileSpec, list[Detection]]]]:
    names = getattr(model, "names", {})
    per_tile: list[tuple[TileSpec, list[Detection]]] = []

    def _run(crop: np.ndarray):
        if predict_fn is not None:
            return predict_fn(crop)
        return model.predict(crop, imgsz=imgsz, conf=conf, verbose=False)[0]

    for spec, crop in split_frame_tiles(frame, rows=rows, cols=cols, overlap=overlap):
        result = _run(crop)
        local = detections_from_predict_result(
            result, names, target_class=target_class, conf_thr=conf
        )
        per_tile.append((spec, local))
    merged = merge_tile_detections(per_tile, iou_thresh=iou_thresh)
    return merged, per_tile


def draw_detections(
    frame: np.ndarray,
    dets: list[Detection],
    *,
    color: tuple[int, int, int] = (0, 220, 0),
    label_prefix: str = "bird",
) -> np.ndarray:
    out = frame.copy()
    for d in dets:
        cv2.rectangle(out, (int(d.x1), int(d.y1)), (int(d.x2), int(d.y2)), color, 2)
        cv2.putText(
            out,
            f"{label_prefix} {d.conf:.2f}",
            (int(d.x1), max(18, int(d.y1) - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            color,
            1,
            cv2.LINE_AA,
        )
    return out


def draw_tiles(frame: np.ndarray, tiles: Iterable[TileSpec]) -> np.ndarray:
    out = frame.copy()
    colors = (
        (80, 80, 255),
        (80, 255, 80),
        (255, 180, 80),
        (255, 80, 200),
        (80, 255, 255),
        (200, 80, 255),
    )
    for i, spec in enumerate(tiles):
        color = colors[i % len(colors)]
        cv2.rectangle(out, (spec.x0, spec.y0), (spec.x1, spec.y1), color, 2)
        cv2.putText(
            out,
            f"{spec.row * 10 + spec.col + 1}",
            (spec.x0 + 6, spec.y0 + 22),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            color,
            2,
            cv2.LINE_AA,
        )
    return out
