"""Train bird_yolo26n on combined_dataset_v5 (bird + idle_bird only).

Prerequisites:
  pip install -r training/requirements-train.txt
  Dataset: D:/datasets/birds/combined_dataset_v5/dataset.yaml

Usage:
  python training/train_bird_yolo26n.py
  python training/train_bird_yolo26n.py --epochs 80 --imgsz 1280 --batch 4

Outputs:
  D:/datasets/birds/runs/bird_yolo26n/weights/best.pt
"""
from __future__ import annotations

import argparse
from pathlib import Path

import torch
from ultralytics import YOLO

DEFAULT_DATA = Path(r"D:\datasets\birds\combined_dataset_v5\dataset.yaml")
DEFAULT_PROJECT = Path(r"D:\datasets\birds\runs")
DEFAULT_NAME = "bird_yolo26n"
DEFAULT_BASE = "yolo26n.pt"


def pick_batch(vram_gb: float, imgsz: int, requested: int | None) -> int:
    if requested is not None:
        return requested
    if vram_gb < 8:
        return 2 if imgsz >= 1280 else 4
    if vram_gb < 12:
        return 4 if imgsz >= 1280 else 8
    return 8 if imgsz >= 1280 else 16


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tune YOLO26n for Axonyx bird detection")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--project", type=Path, default=DEFAULT_PROJECT)
    parser.add_argument("--name", default=DEFAULT_NAME)
    parser.add_argument("--base", default=DEFAULT_BASE, help="yolo26n.pt or path to prior best.pt")
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--imgsz", type=int, default=1280)
    parser.add_argument("--batch", type=int, default=None)
    parser.add_argument("--device", default="0")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    assert args.data.exists(), f"dataset not found: {args.data}"

    if not torch.cuda.is_available():
        raise SystemExit("CUDA GPU required for training on this machine.")

    vram = torch.cuda.get_device_properties(0).total_memory / 1024**3
    batch = pick_batch(vram, args.imgsz, args.batch)
    print(f"GPU  : {torch.cuda.get_device_name(0)}  VRAM {vram:.1f} GB")
    print(f"Data : {args.data}")
    print(f"Base : {args.base}")
    print(f"Train: imgsz={args.imgsz} batch={batch} epochs={args.epochs}")

    model = YOLO(args.base)
    model.train(
        data=str(args.data),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=batch,
        device=args.device,
        workers=args.workers,
        project=str(args.project),
        name=args.name,
        exist_ok=True,
        amp=True,
        patience=20,
        optimizer="AdamW",
        lr0=0.001,
        lrf=0.01,
        warmup_epochs=3,
        hsv_h=0.015,
        hsv_s=0.5,
        hsv_v=0.4,
        flipud=0.2,
        fliplr=0.5,
        mosaic=1.0,
        mixup=0.10,
        copy_paste=0.05,
        close_mosaic=10,
    )

    best = args.project / args.name / "weights" / "best.pt"
    print(f"\nDone. Best weights: {best}")
    print("Next: python training/export_bird_yolo26n.py")


if __name__ == "__main__":
    main()
