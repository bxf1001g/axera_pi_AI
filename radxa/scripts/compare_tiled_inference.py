#!/usr/bin/env python3
"""Compare full-frame vs tiled NPU/ONNX detection on still images (bench only).

Does not modify thunder_server — standalone experiment.

Examples (on Cubie after sync):
  cd ~/radxa
  PYTHONPATH=$HOME/radxa python3 scripts/compare_tiled_inference.py \\
    --input ~/sample_photos --backend npu --conf 0.40

  # ONNX reference + NPU, first 5 images:
  PYTHONPATH=$HOME/radxa python3 scripts/compare_tiled_inference.py \\
    --input ~/sample_photos --backend npu,onnx --limit 5 --conf 0.40

PC (repo root, if ultralytics installed):
  set PYTHONPATH=radxa
  python radxa/scripts/compare_tiled_inference.py --input sample_photos --backend onnx
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2

RADXA_DIR = Path(__file__).resolve().parents[1]
if str(RADXA_DIR) not in sys.path:
    sys.path.insert(0, str(RADXA_DIR))

from inference.tiled_detect import (  # noqa: E402
    BIRD_LABEL,
    Detection,
    draw_detections,
    draw_tiles,
    iter_tiles,
    predict_full,
    predict_tiled,
    split_frame_tiles,
)

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SKIP_DIR_NAMES = {"_tiled_compare"}
# Skip annotated outputs from prior runs (do not treat as source photos).
SKIP_STEM_MARKERS = ("_grid", "_full_", "_tile2x2_", "_tile_local", "_full_boxes", "_tile2x2_boxes")


@dataclass
class StrategyResult:
    strategy: str
    backend: str
    bird_count: int
    infer_calls: int
    avg_conf: float
    max_conf: float
    ms: float
    imgsz: int

    def to_row(self) -> dict[str, str | int | float]:
        return {
            "strategy": self.strategy,
            "backend": self.backend,
            "birds": self.bird_count,
            "infer_calls": self.infer_calls,
            "avg_conf": round(self.avg_conf, 4),
            "max_conf": round(self.max_conf, 4),
            "ms": round(self.ms, 1),
            "imgsz": self.imgsz,
        }


def _stats(dets: list[Detection]) -> tuple[float, float]:
    if not dets:
        return 0.0, 0.0
    confs = [d.conf for d in dets]
    return sum(confs) / len(confs), max(confs)


def _resize_for_test(frame, target_w: int) -> tuple:
    h, w = frame.shape[:2]
    if w == target_w:
        return frame, 1.0
    scale = target_w / w
    nh = max(1, int(round(h * scale)))
    resized = cv2.resize(frame, (target_w, nh), interpolation=cv2.INTER_AREA)
    return resized, scale


def _parse_strategies(raw: str) -> list[tuple[str, int, int]]:
    """Return (name, rows, cols). 'full' uses rows=cols=0."""
    out: list[tuple[str, int, int]] = []
    for part in raw.split(","):
        key = part.strip().lower()
        if not key or key == "full":
            out.append(("full", 0, 0))
        elif key in ("tile_2x2", "2x2", "tile2x2"):
            out.append(("tile_2x2", 2, 2))
        elif key in ("tile_1x2", "1x2", "tile1x2"):
            out.append(("tile_1x2", 1, 2))
    return out or [("full", 0, 0), ("tile_2x2", 2, 2)]


def run_strategies(
    model,
    frame,
    *,
    backend: str,
    conf: float,
    imgsz_full: int,
    imgsz_tiled: int,
    overlap: float,
    strategies: list[tuple[str, int, int]],
) -> tuple[list[StrategyResult], dict[str, list[Detection]]]:
    results: list[StrategyResult] = []
    dets_by_name: dict[str, list[Detection]] = {}

    for name, rows, cols in strategies:
        if name == "full":
            t0 = time.perf_counter()
            dets = predict_full(model, frame, imgsz=imgsz_full, conf=conf)
            ms = (time.perf_counter() - t0) * 1000.0
            dets_by_name["full"] = dets
            avg_c, max_c = _stats(dets)
            results.append(
                StrategyResult(
                    f"full@{imgsz_full}",
                    backend,
                    len(dets),
                    1,
                    avg_c,
                    max_c,
                    ms,
                    imgsz_full,
                )
            )
        else:
            n_calls = rows * cols
            t0 = time.perf_counter()
            dets, _ = predict_tiled(
                model,
                frame,
                imgsz=imgsz_tiled,
                conf=conf,
                rows=rows,
                cols=cols,
                overlap=overlap,
            )
            ms = (time.perf_counter() - t0) * 1000.0
            dets_by_name[name] = dets
            avg_c, max_c = _stats(dets)
            results.append(
                StrategyResult(
                    f"{name}@{imgsz_tiled}",
                    backend,
                    len(dets),
                    n_calls,
                    avg_c,
                    max_c,
                    ms,
                    imgsz_tiled,
                )
            )

    return results, dets_by_name


def is_source_image(path: Path) -> bool:
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        return False
    if any(part in SKIP_DIR_NAMES for part in path.parts):
        return False
    stem = path.stem
    return not any(marker in stem for marker in SKIP_STEM_MARKERS)


def collect_images(path: Path, limit: int) -> list[Path]:
    if path.is_file():
        return [path] if is_source_image(path) else []
    files = sorted(p for p in path.iterdir() if p.is_file() and is_source_image(p))
    if limit > 0:
        files = files[:limit]
    return files


def _safe_stem(name: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in name)[:80]


def annotate_outputs(
    out_dir: Path,
    stem: str,
    backend: str,
    frame,
    dets_by_name: dict[str, list[Detection]],
    overlap: float,
) -> None:
    """Write boxed JPGs under {out}/{backend}/full/ and .../tile2x2/."""
    full_dir = out_dir / backend / "full"
    tile_dir = out_dir / backend / "tile2x2"
    grid_dir = out_dir / backend / "grid"
    full_dir.mkdir(parents=True, exist_ok=True)
    tile_dir.mkdir(parents=True, exist_ok=True)
    grid_dir.mkdir(parents=True, exist_ok=True)

    full = dets_by_name.get("full", [])
    tiled = dets_by_name.get("tile_2x2", [])

    cv2.imwrite(
        str(full_dir / f"{stem}_birds{len(full)}.jpg"),
        draw_detections(frame, full, color=(0, 220, 80)),
    )
    cv2.imwrite(
        str(tile_dir / f"{stem}_birds{len(tiled)}.jpg"),
        draw_detections(frame, tiled, color=(80, 180, 255)),
    )

    tile_specs = [spec for spec, _ in split_frame_tiles(frame, rows=2, cols=2, overlap=overlap)]
    cv2.imwrite(str(grid_dir / f"{stem}_tiles.jpg"), draw_tiles(frame, tile_specs))


def main() -> int:
    p = argparse.ArgumentParser(description="Compare full vs tiled bird detection on stills")
    p.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Image file or directory (e.g. sample_photos)",
    )
    p.add_argument("--output", type=Path, default=None, help="Output dir (default: input/_tiled_compare)")
    p.add_argument("--backend", default="npu", help="npu, onnx, or npu,onnx")
    p.add_argument("--conf", type=float, default=0.40)
    p.add_argument("--imgsz", type=int, default=640, help="imgsz for full + tiled strategies")
    p.add_argument("--overlap", type=float, default=0.15, help="Tile overlap fraction")
    p.add_argument("--resize-width", type=int, default=1920, help="Resize wide images to this width (0=off)")
    p.add_argument("--limit", type=int, default=0, help="Max images (0=all)")
    p.add_argument("--annotate", action="store_true", help="Write annotated JPGs per image")
    p.add_argument(
        "--strategies",
        default="full,tile_2x2",
        help="Comma list: full, tile_2x2, tile_1x2 (default: full,tile_2x2)",
    )
    args = p.parse_args()
    strategies = _parse_strategies(args.strategies)

    input_path = args.input.expanduser().resolve()
    images = collect_images(input_path, args.limit)
    if not images:
        print(f"No images under {input_path}", file=sys.stderr)
        return 1

    out_dir = args.output or (input_path if input_path.is_dir() else input_path.parent) / "_tiled_compare"
    out_dir.mkdir(parents=True, exist_ok=True)

    backends = [b.strip().lower() for b in args.backend.split(",") if b.strip()]
    all_rows: list[dict] = []
    summary: dict[str, dict[str, float]] = {}

    for backend in backends:
        from inference import load_detector  # noqa: WPS433

        print(f"\n=== Loading {backend} ===")
        try:
            model = load_detector(backend, None)
        except SystemExit as exc:
            print(f"Skip {backend}: {exc}", file=sys.stderr)
            continue
        model.predict  # noqa: B018 — ensure loaded

        # warmup
        stub = cv2.imread(str(images[0]))
        if stub is not None:
            model.predict(stub, imgsz=args.imgsz, conf=args.conf, verbose=False)

        for img_path in images:
            frame = cv2.imread(str(img_path))
            if frame is None:
                print(f"  skip unreadable: {img_path.name}")
                continue
            if args.resize_width > 0 and frame.shape[1] != args.resize_width:
                frame, _ = _resize_for_test(frame, args.resize_width)

            h, w = frame.shape[:2]
            print(f"\n--- {img_path.name} ({w}x{h}) backend={backend} conf={args.conf} ---")
            strats, dets_by_name = run_strategies(
                model,
                frame,
                backend=backend,
                conf=args.conf,
                imgsz_full=args.imgsz,
                imgsz_tiled=args.imgsz,
                overlap=args.overlap,
                strategies=strategies,
            )
            for sr in strats:
                row = {"image": img_path.name, **sr.to_row()}
                all_rows.append(row)
                key = f"{backend}:{sr.strategy}"
                bucket = summary.setdefault(key, {"birds": 0, "ms": 0.0, "n": 0})
                bucket["birds"] += sr.bird_count
                bucket["ms"] += sr.ms
                bucket["n"] += 1
                print(
                    f"  {sr.strategy:14s}  birds={sr.bird_count:3d}  "
                    f"calls={sr.infer_calls}  avg_conf={sr.avg_conf:.2f}  "
                    f"max={sr.max_conf:.2f}  {sr.ms:7.1f} ms"
                )

            if args.annotate:
                annotate_outputs(
                    out_dir,
                    _safe_stem(img_path.stem),
                    backend,
                    frame,
                    dets_by_name,
                    args.overlap,
                )

    if not all_rows:
        print("No results — check backends / models on this machine.", file=sys.stderr)
        return 1

    csv_path = out_dir / "comparison.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        writer.writeheader()
        writer.writerows(all_rows)

    summary_path = out_dir / "summary.json"
    summary_avg = {
        k: {
            "total_birds": v["birds"],
            "images": int(v["n"]),
            "avg_birds_per_image": round(v["birds"] / v["n"], 2),
            "avg_ms_per_image": round(v["ms"] / v["n"], 1),
        }
        for k, v in summary.items()
    }
    summary_path.write_text(json.dumps(summary_avg, indent=2) + "\n", encoding="utf-8")

    readme = out_dir / "README.txt"
    readme.write_text(
        "Axonyx tiled inference bench (standalone — not production thunder_server)\n\n"
        f"CSV:     {csv_path.name}\n"
        f"Summary: {summary_path.name}\n\n"
        "Annotated detection images (bounding boxes):\n"
        "  npu/full/      — single full-frame infer @ 640 (green boxes)\n"
        "  npu/tile2x2/   — 2x2 tiled infer merged (blue boxes)\n"
        "  npu/grid/      — tile split overlay (numbered quadrants)\n\n"
        "Open pairs with the same stem to compare full vs tiled.\n",
        encoding="utf-8",
    )

    print(f"\nWrote {csv_path}")
    print(f"Wrote {summary_path}")
    print(f"Wrote {readme}")
    if args.annotate:
        print(f"Boxed images: {out_dir}/<backend>/full/  and  .../tile2x2/")
    print("\n=== Aggregate (total birds detected across all images) ===")
    for k, v in sorted(summary_avg.items(), key=lambda x: -x[1]["total_birds"]):
        print(
            f"  {k:22s}  total_birds={v['total_birds']:4d}  "
            f"avg/img={v['avg_birds_per_image']:.1f}  avg_ms={v['avg_ms_per_image']:.0f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
