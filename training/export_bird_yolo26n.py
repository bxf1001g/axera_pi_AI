"""Export trained bird_yolo26n to ONNX for later Axera / CPU inference tests."""
from __future__ import annotations

import argparse
from pathlib import Path

from ultralytics import YOLO

DEFAULT_WEIGHTS = Path(r"D:\datasets\birds\runs\bird_yolo26n\weights\best.pt")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--imgsz", type=int, default=1280)
    args = parser.parse_args()

    assert args.weights.exists(), f"weights not found: {args.weights}"

    model = YOLO(str(args.weights))
    out = model.export(format="onnx", imgsz=args.imgsz, simplify=True)
    print(f"Exported: {out}")


if __name__ == "__main__":
    main()
