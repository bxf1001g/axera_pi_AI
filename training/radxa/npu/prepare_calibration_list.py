"""Pick calibration images for Radxa PCQ quantize (12 paths, one per line)."""
from __future__ import annotations

import argparse
import random
from pathlib import Path

DEFAULT_VAL = Path(r"D:\datasets\birds\combined_dataset_v5\val\images")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--val-dir", type=Path, default=DEFAULT_VAL)
    parser.add_argument("--count", type=int, default=80, help="calibration images (Radxa uses ~12 iters; use 50-100 images)")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "bird_calib_80.txt")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    if not args.val_dir.is_dir():
        raise SystemExit(f"val dir not found: {args.val_dir}")

    images = sorted(
        p for p in args.val_dir.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    if len(images) < args.count:
        raise SystemExit(f"need {args.count} images, found {len(images)} in {args.val_dir}")

    random.seed(args.seed)
    picked = random.sample(images, args.count)
    lines = [str(p.resolve()) for p in picked]
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(lines)} paths to {args.out}")


if __name__ == "__main__":
    main()
