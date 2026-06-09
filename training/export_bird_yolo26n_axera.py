"""Export bird_yolo26n for Axera Pulsar2 (ONNX + build config).

YOLO26 default export is end-to-end: output shape (1, 300, 6) per image —
[x1, y1, x2, y2, conf, class_id]. No NMS on device; simple postprocess.

Run on your PC (not on Axera Pi):
  py -3.14 training/export_bird_yolo26n_axera.py --imgsz 640

Then inside Pulsar2 Docker:
  pulsar2 build --input bird_yolo26n_e2e.onnx \\
    --config training/pulsar2/bird_yolo26n_e2e_build.json \\
    --output_dir training/pulsar2/output \\
    --output_name bird_yolo26n.axmodel \\
    --target_hardware AX620E
"""
from __future__ import annotations

import argparse
import json
import shutil
import tarfile
from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WEIGHTS = Path(r"D:\datasets\birds\runs\bird_yolo26n\weights\best.pt")
DEFAULT_CALIB_DIR = Path(r"D:\datasets\birds\combined_dataset_v5\val\images")
PULSAR2_DIR = ROOT / "training" / "pulsar2"


def _pack_calibration(images_dir: Path, out_tar: Path, max_images: int = 64) -> None:
    """Pack JPEG/PNG val images into a tar for Pulsar2 PTQ calibration."""
    exts = {".jpg", ".jpeg", ".png", ".bmp"}
    files = sorted(p for p in images_dir.rglob("*") if p.suffix.lower() in exts)
    if not files:
        raise FileNotFoundError(f"No calibration images under {images_dir}")
    files = files[:max_images]
    out_tar.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out_tar, "w") as tar:
        for p in files:
            tar.add(p, arcname=p.name)
    print(f"Calibration tar: {out_tar} ({len(files)} images)")


def _write_pulsar2_config(
    out_json: Path,
    calib_tar: Path,
    *,
    target_hardware: str,
    imgsz: int,
) -> None:
    cfg = {
        "model_type": "ONNX",
        "npu_mode": "NPU1",
        "target_hardware": target_hardware,
        "quant": {
            "input_configs": [
                {
                    "tensor_name": "images",
                    "calibration_dataset": "./training/pulsar2/bird_calib.tar",
                    "calibration_size": 32,
                    "calibration_mean": [0, 0, 0],
                    "calibration_std": [255.0, 255.0, 255.0],
                }
            ],
            "calibration_method": "MSE",
            "precision_analysis": True,
            "precision_analysis_method": "EndToEnd",
        },
        "input_processors": [
            {
                "tensor_name": "images",
                "tensor_format": "BGR",
                "src_format": "BGR",
                "src_dtype": "U8",
                "src_layout": "NHWC",
            }
        ],
        "output_processors": [
            {
                "tensor_name": "output0",
                "output_dtype": "FP32",
            }
        ],
        "compiler": {"check": 0},
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print(f"Pulsar2 config: {out_json} (input {imgsz}x{imgsz}, hardware={target_hardware})")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--imgsz", type=int, default=640, help="640 recommended for dual-camera on Pi")
    parser.add_argument("--calib-dir", type=Path, default=DEFAULT_CALIB_DIR)
    parser.add_argument(
        "--target-hardware",
        default="AX620E",
        choices=["AX620E", "AX630C", "AX650"],
        help="AX620E = Pi Zero / AX630C; AX650 = Pi Pro",
    )
    parser.add_argument("--end2end", action="store_true", default=True)
    parser.add_argument("--no-end2end", dest="end2end", action="store_false")
    args = parser.parse_args()

    assert args.weights.exists(), f"weights not found: {args.weights}"

    PULSAR2_DIR.mkdir(parents=True, exist_ok=True)
    calib_tar = PULSAR2_DIR / "bird_calib.tar"
    _pack_calibration(args.calib_dir, calib_tar)

    model = YOLO(str(args.weights))
    tag = "e2e" if args.end2end else "legacy"
    onnx_name = f"bird_yolo26n_{tag}_{args.imgsz}.onnx"
    onnx_path = PULSAR2_DIR / onnx_name

    exported = model.export(
        format="onnx",
        imgsz=args.imgsz,
        simplify=True,
        opset=11,
        end2end=args.end2end,
    )
    shutil.copy2(exported, onnx_path)
    print(f"ONNX copied to: {onnx_path}")

    config_name = f"bird_yolo26n_{tag}_build.json"
    _write_pulsar2_config(
        PULSAR2_DIR / config_name,
        calib_tar,
        target_hardware=args.target_hardware,
        imgsz=args.imgsz,
    )

    print("\n--- Next: Pulsar2 Docker on PC ---")
    print(
        "pulsar2 build "
        f"--input {onnx_path.as_posix()} "
        f"--config {(PULSAR2_DIR / config_name).as_posix()} "
        f"--output_dir {(PULSAR2_DIR / 'output').as_posix()} "
        f"--output_name bird_yolo26n.axmodel "
        f"--target_hardware {args.target_hardware} "
        "--onnx_opt.enable_onnxsim true"
    )


if __name__ == "__main__":
    main()
