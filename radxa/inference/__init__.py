"""Bird detection backends for Cubie thunder_server.



Backends:

  pt   — Ultralytics PyTorch .pt (default)

  onnx — Ultralytics loads .onnx via onnxruntime (same predict API)

  npu  — Radxa VIPLite .nb via yolo26_demo_a733 (see docs/radxa/PHASE2_STATUS.md)

"""

from __future__ import annotations



from pathlib import Path



DEFAULT_PT = Path.home() / "models" / "bird_yolo26s_v7_best.pt"

DEFAULT_ONNX = Path.home() / "models" / "bird_yolo26s_v7_640.onnx"

DEFAULT_NB = Path.home() / "models" / "bird_yolo26s_5_pcq_a733.nb"





def resolve_model_path(backend: str, weights: Path | None) -> Path:

    backend = backend.lower().strip()

    if weights is not None:

        return weights.expanduser()



    if backend == "npu":

        candidates = [

            DEFAULT_NB,

            Path(__file__).resolve().parents[2]

            / "training"

            / "radxa"

            / "npu"

            / "bird_yolo26s_5_pcq_a733.nb",

        ]

        for c in candidates:

            if c.is_file():

                return c

        return DEFAULT_NB



    if backend == "onnx":

        candidates = [

            DEFAULT_ONNX,

            Path(__file__).resolve().parents[2]

            / "training"

            / "radxa"

            / "bird_yolo26s_v7_640.onnx",

        ]

        for c in candidates:

            if c.is_file():

                return c

        return DEFAULT_ONNX



    candidates = [

        DEFAULT_PT,

        Path(r"D:\datasets\birds\runs\bird_yolo26s_v7\weights\best.pt"),

    ]

    for c in candidates:

        if c.is_file():

            return c

    return DEFAULT_PT





def load_detector(
    backend: str,
    weights: Path | None,
    *,
    infer_mode: str = "full",
    tile_overlap: float = 0.15,
    target_class: str = "bird",
):

    """Return detector with .names and .predict() (YOLO or NpuBirdDetector)."""

    backend = backend.lower().strip()

    path = resolve_model_path(backend, weights)



    if backend == "npu":

        if not path.is_file():

            raise SystemExit(

                f"NPU model not found: {path}\n"

                "Deploy: scp training/radxa/npu/bird_yolo26s_5_pcq_a733.nb radxa@HOST:~/models/"

            )

        from inference.npu_detector import NpuBirdDetector



        mode = infer_mode or "tile_2x2"

        print(f"Loading detector (npu): {path} infer_mode={mode}")

        det = NpuBirdDetector(
            path,
            infer_mode=mode,
            tile_overlap=tile_overlap,
            target_class=target_class,
        )

        det.warmup()

        return det



    if not path.is_file():

        raise SystemExit(

            f"Model not found: {path}\n"

            f"Deploy with radxa/scripts/deploy_yolo26s.ps1 or deploy_onnx.ps1"

        )



    if backend == "onnx" and path.suffix.lower() != ".onnx":

        raise SystemExit(f"--backend onnx requires .onnx file, got {path}")



    try:

        from ultralytics import YOLO

    except ImportError as exc:

        raise SystemExit("pip3 install ultralytics opencv-python-headless onnxruntime") from exc



    if backend == "onnx":

        try:

            import onnxruntime  # noqa: F401

        except ImportError as exc:

            raise SystemExit("pip3 install onnxruntime for --backend onnx") from exc



    print(f"Loading detector ({backend}): {path}")

    return YOLO(str(path), task="detect")


