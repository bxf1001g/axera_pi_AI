#!/usr/bin/env python3
"""Compare pt / onnx / npu inference on one image (run on Cubie).

Example:
  cd ~/radxa && PYTHONPATH=$HOME/radxa python3 scripts/compare_backends.py \\
    --image ~/npu_demo/model/dog.jpg --backends onnx,npu
"""
from __future__ import annotations

import argparse
import time

import cv2


def bench_one(backend: str, image_path: str, imgsz: int, conf: float, runs: int) -> None:
    from inference import load_detector

    model = load_detector(backend, None)
    frame = cv2.imread(image_path)
    if frame is None:
        raise SystemExit(f"cannot read image: {image_path}")

    # warmup
    model.predict(frame, imgsz=imgsz, conf=conf, verbose=False)

    times: list[float] = []
    det_count = 0
    for _ in range(runs):
        t0 = time.perf_counter()
        result = model.predict(frame, imgsz=imgsz, conf=conf, verbose=False)[0]
        times.append(time.perf_counter() - t0)
        if result.boxes is not None:
            det_count = len(result.boxes)

    avg_ms = sum(times) / len(times) * 1000.0
    labels = []
    if result.boxes is not None:
        names = getattr(model, "names", {})
        for box in result.boxes[:8]:
            cid = int(box.cls[0])
            labels.append(f"{names.get(cid, cid)}:{float(box.conf[0]):.2f}")
    label_str = ", ".join(labels) if labels else "(none)"
    print(
        f"{backend:4s}  avg {avg_ms:6.1f} ms  "
        f"min {min(times)*1000:6.1f} ms  dets@{conf}={det_count}  imgsz={imgsz}"
    )
    print(f"       top: {label_str}")


def main() -> None:
    p = argparse.ArgumentParser(description="Backend latency compare on one frame")
    p.add_argument("--image", required=True, help="BGR test image path")
    p.add_argument("--backends", default="onnx,npu", help="comma list: pt,onnx,npu")
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--conf", type=float, default=0.35)
    p.add_argument("--runs", type=int, default=5)
    args = p.parse_args()

    for b in args.backends.split(","):
        b = b.strip()
        if not b:
            continue
        print(f"--- {b} ---")
        bench_one(b, args.image, args.imgsz, args.conf, args.runs)


if __name__ == "__main__":
    main()
