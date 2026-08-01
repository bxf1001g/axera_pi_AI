"""VIPLite NPU bird detector — Phase 2b-a persistent worker + 2×2 tiling.

Default: load .nb once via yolo26_demo --server (falls back to per-frame subprocess).
Set AXONYX_NPU_LEGACY=1 to force Phase 2a subprocess per infer.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

from inference.tiled_detect import predict_tiled

CLASS_NAMES: tuple[str, ...] = (
    "bird",
    "flocks",
    "unwanted_birds",
    "crows",
    "idle_bird",
)

DEFAULT_NB = Path.home() / "models" / "bird_yolo26s_5_pcq_a733.nb"
DEFAULT_DEMO = Path.home() / "npu_demo" / "yolo26_demo_a733"
DEFAULT_LIB = Path.home() / "npu_demo" / "lib"
NPU_IMGSZ = 640

_DET_LINE = re.compile(
    r"^\s*(\d+):\s*([\d.]+)%.*?"
    r"\[\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)\],\s*(.+?)\s*$"
)


class _Val:
    def __init__(self, v):
        self._v = v

    def tolist(self):
        return list(self._v)

    def __getitem__(self, i):
        return self._v[i]

    def __float__(self):
        return float(self._v)

    def __int__(self):
        return int(self._v)


class _Box:
    def __init__(self, xyxy: tuple[float, float, float, float], conf: float, cls_id: int):
        self.xyxy = [_Val(xyxy)]
        self.conf = [_Val(conf)]
        self.cls = [_Val(cls_id)]


class _Boxes:
    def __init__(self, items: list[_Box]):
        self._items = items

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, i):
        return self._items[i]


class _Result:
    def __init__(self, boxes: list[_Box]):
        self.boxes = _Boxes(boxes) if boxes else None


class NpuBirdDetector:
    """Ultralytics-compatible surface: .names, .predict(frame, conf=..., imgsz=...)."""

    def __init__(
        self,
        nb_path: Path,
        *,
        demo_bin: Path | None = None,
        lib_dir: Path | None = None,
        infer_mode: str = "tile_2x2",
        tile_overlap: float = 0.15,
        target_class: str = "bird",
    ) -> None:
        self.nb_path = Path(nb_path).expanduser().resolve()
        self.demo_bin = Path(demo_bin or os.environ.get("NPU_DEMO_BIN", DEFAULT_DEMO)).expanduser()
        self.lib_dir = Path(lib_dir or os.environ.get("NPU_LIB_DIR", DEFAULT_LIB)).expanduser()
        self.names = {i: n for i, n in enumerate(CLASS_NAMES)}
        self.infer_mode = (infer_mode or "full").strip().lower()
        self.tile_overlap = float(tile_overlap)
        self.target_class = target_class
        self._frame_path = Path("/dev/shm/axonyx_npu_frame.jpg")
        self._last_ms = 0.0
        self._runs = 0
        self._worker = None
        self._use_legacy = os.environ.get("AXONYX_NPU_LEGACY", "").strip() in ("1", "true", "yes")

        if not self.nb_path.is_file():
            raise FileNotFoundError(f"NPU model not found: {self.nb_path}")
        if not self.demo_bin.is_file():
            raise FileNotFoundError(
                f"NPU demo binary not found: {self.demo_bin}\n"
                "Deploy ~/npu_demo/yolo26_demo_a733 from phase1_build_demo.sh"
            )

        if not self._use_legacy:
            try:
                from inference.npu_persistent import get_worker

                self._worker = get_worker(self.nb_path, self.demo_bin, self.lib_dir)
                if self._worker:
                    print("NPU: persistent --server worker active (Phase 2b-a)", flush=True)
                else:
                    print("NPU: --server unavailable; using subprocess per infer (Phase 2a)", flush=True)
            except Exception as exc:
                print(f"NPU: persistent worker init failed ({exc}); using Phase 2a", flush=True)

    def predict(self, source, conf: float = 0.25, imgsz: int = NPU_IMGSZ, device=None, verbose=False, **kwargs):
        del device, verbose, kwargs
        if imgsz != NPU_IMGSZ:
            print(f"NPU: imgsz {imgsz} ignored — .nb is fixed at {NPU_IMGSZ}", flush=True)

        frame = self._as_frame(source)
        t0 = time.perf_counter()

        if self.infer_mode in ("tile_2x2", "2x2", "tile2x2"):
            dets, _ = predict_tiled(
                self,
                frame,
                imgsz=NPU_IMGSZ,
                conf=conf,
                rows=2,
                cols=2,
                overlap=self.tile_overlap,
                target_class=self.target_class,
                predict_fn=lambda crop: self._predict_single(crop, conf=conf)[0],
            )
            boxes = [
                _Box((d.x1, d.y1, d.x2, d.y2), d.conf, d.cls_id)
                for d in dets
            ]
            result = [_Result(boxes)]
        else:
            result = self._predict_single(frame, conf=conf)

        self._last_ms = (time.perf_counter() - t0) * 1000.0
        self._runs += 1
        return result

    def _predict_single(self, frame: np.ndarray, *, conf: float) -> list[_Result]:
        frame_path = self._write_frame(frame)
        boxes = self._run_infer(frame_path, conf_thr=conf)
        return [_Result(boxes)]

    @property
    def last_infer_ms(self) -> float:
        return self._last_ms

    def _as_frame(self, source) -> np.ndarray:
        if isinstance(source, (str, Path)):
            frame = cv2.imread(str(source))
            if frame is None:
                raise FileNotFoundError(f"cannot read image: {source}")
            return frame
        frame = np.asarray(source)
        if frame.dtype != np.uint8 or frame.ndim != 3:
            raise ValueError("NPU predict expects BGR uint8 HxWx3 frame or image path")
        return frame

    def _write_frame(self, frame: np.ndarray) -> Path:
        try:
            ok = cv2.imwrite(str(self._frame_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
            if ok:
                return self._frame_path
        except OSError:
            pass

        tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False, dir="/tmp")
        tmp.close()
        path = Path(tmp.name)
        if not cv2.imwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 92]):
            raise RuntimeError("failed to write temp frame for NPU infer")
        return path

    def _run_infer(self, image_path: Path, conf_thr: float) -> list[_Box]:
        if self._worker is not None:
            try:
                log = self._worker.infer_path(image_path)
                return _parse_detections(log, conf_thr)
            except Exception as exc:
                print(f"NPU persistent infer failed ({exc}); retry legacy", flush=True)
                self._worker = None

        return self._run_demo_legacy(image_path, conf_thr)

    def _run_demo_legacy(self, image_path: Path, conf_thr: float) -> list[_Box]:
        env = os.environ.copy()
        lib = str(self.lib_dir)
        env["LD_LIBRARY_PATH"] = f"{lib}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")

        cmd = [
            str(self.demo_bin),
            "-nb",
            str(self.nb_path),
            "-i",
            str(image_path),
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
        log = (proc.stdout or "") + "\n" + (proc.stderr or "")
        if proc.returncode != 0 and "detection num" not in log:
            raise RuntimeError(
                f"NPU demo failed (exit {proc.returncode}):\n{log[-2000:]}"
            )
        return _parse_detections(log, conf_thr)

    def warmup(self) -> None:
        """Touch vipcore; start persistent worker if available."""
        vip = Path("/dev/vipcore")
        if vip.exists() and not os.access(vip, os.R_OK | os.W_OK):
            print("NPU: chmod 666 /dev/vipcore may be required", flush=True)
        if self._worker is None and not self._use_legacy:
            try:
                from inference.npu_persistent import get_worker

                self._worker = get_worker(self.nb_path, self.demo_bin, self.lib_dir)
            except Exception:
                pass


def _parse_detections(text: str, conf_thr: float) -> list[_Box]:
    name_to_id = {n: i for i, n in enumerate(CLASS_NAMES)}
    boxes: list[_Box] = []
    for line in text.splitlines():
        m = _DET_LINE.match(line)
        if not m:
            continue
        cls_id = int(m.group(1))
        conf = float(m.group(2)) / 100.0
        if conf < conf_thr:
            continue
        x1, y1, x2, y2 = (int(m.group(3)), int(m.group(4)), int(m.group(5)), int(m.group(6)))
        label = m.group(7).strip()
        if label in name_to_id:
            cls_id = name_to_id[label]
        if x2 <= x1 or y2 <= y1:
            continue
        boxes.append(_Box((float(x1), float(y1), float(x2), float(y2)), conf, cls_id))
    return boxes
