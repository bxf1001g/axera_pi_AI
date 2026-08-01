"""Export bird_yolo26s for Radxa A733 NPU (Vivante ACUITY pipeline).

FP32 ONNX: negligible accuracy loss vs .pt (same weights, different runtime).
INT8/PCQ .nb for NPU: small mAP drop (~1–3%) — validate on your val set after quantize.

Radxa official YOLO26 flow:
  https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/yolo26

Usage:
  py -3 training/export_bird_yolo26s_radxa.py
  py -3 training/export_bird_yolo26s_radxa.py --weights D:\\datasets\\birds\\runs\\bird_yolo26s_v7\\weights\\best.pt --imgsz 640
"""
from __future__ import annotations

import argparse
from pathlib import Path

from ultralytics import YOLO

DEFAULT_WEIGHTS = Path(r"D:\datasets\birds\runs\bird_yolo26s_v7\weights\best.pt")
OUT_DIR = Path(__file__).resolve().parent / "radxa"


def main() -> None:
    parser = argparse.ArgumentParser(description="Export YOLO26s ONNX for Radxa A733 NPU")
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--imgsz", type=int, default=640, help="640 recommended for A733 YOLO26 demo")
    parser.add_argument("--opset", type=int, default=16, help="Radxa Model Zoo uses opset 16")
    args = parser.parse_args()

    if not args.weights.is_file():
        raise SystemExit(f"Weights not found: {args.weights}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    model = YOLO(str(args.weights))
    out = model.export(
        format="onnx",
        imgsz=args.imgsz,
        simplify=True,
        dynamic=False,
        opset=args.opset,
        end2end=False,
    )
    out_path = Path(out)
    dest = OUT_DIR / f"bird_yolo26s_v7_{args.imgsz}.onnx"
    if out_path.resolve() != dest.resolve():
        dest.write_bytes(out_path.read_bytes())
    print(f"Exported: {dest}")
    print()
    print("Next (on Linux PC with Radxa Model Zoo Docker):")
    print("  1. onnx_extract.py prune unsupported nodes")
    print("  2. pegasus_import.sh → pegasus_quantize.sh (PCQ) → pegasus_export_ovx_nbg.sh a733")
    print("  3. Deploy .nb to Cubie + adapt yolov26 postprocess for 5 bird classes")
    print("See docs/radxa/NPU_DEPLOY.md")


if __name__ == "__main__":
    main()
