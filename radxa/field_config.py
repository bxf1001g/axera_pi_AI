"""Field deployment config — written by diag tool, read on Cubie boot."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIELD_CONFIG_PATH = Path.home() / ".axonyx" / "field_config.json"
FIELD_CONFIG_VERSION = 1

CAMERA_USB = "usb"
CAMERA_CSI = "csi"

DEFAULT_VISION: dict[str, int | float] = {
    "conf": 0.35,
    "imgsz": 320,
    "infer_every": 2,
    "frames": 2,
    "confirm_hits": 2,
    "track_max_distance": 70.0,
    "stream_width": 960,
    "stream_height": 540,
    "capture_width": 1920,
    "capture_height": 1080,
    "capture_fps": 15,
}

NPU_VISION: dict[str, int | float | str] = {
    **DEFAULT_VISION,
    "imgsz": 640,
    "infer_every": 1,
    "confirm_hits": 2,
    "conf": 0.40,
    "capture_fps": 25,
    "stream_width": 1920,
    "stream_height": 1080,
    "infer_mode": "tile_2x2",
    "tile_overlap": 0.15,
}


def _vision_from_data(data: dict[str, Any] | None) -> dict[str, int | float | str]:
    out: dict[str, int | float | str] = dict(DEFAULT_VISION)
    if not data:
        return out
    for key in list(out.keys()) + ["infer_mode", "tile_overlap"]:
        if key in data:
            base = out.get(key, data[key])
            if isinstance(base, str):
                out[key] = str(data[key])
            elif isinstance(base, float):
                out[key] = float(data[key])
            else:
                out[key] = type(base)(data[key])  # type: ignore[call-overload]
    return out


def build_thunder_argv(
    *,
    camera_source: str,
    camera_device: str,
    backend: str,
    vision: dict[str, int | float] | None = None,
) -> list[str]:
    """CLI args for thunder_server.py (without program name)."""
    v = _vision_from_data(vision)
    backend = backend.strip().lower()
    if backend == "npu":
        for k, val in NPU_VISION.items():
            if k not in (vision or {}):
                v[k] = val

    argv = [
        f"--backend={backend}",
        f"--imgsz={int(v['imgsz'])}",
        f"--infer-every={int(v['infer_every'])}",
        f"--conf={float(v['conf']):.2f}",
        f"--frames={int(v['frames'])}",
        f"--confirm-hits={int(v['confirm_hits'])}",
        f"--track-max-distance={float(v.get('track_max_distance', 70.0)):.0f}",
    ]
    infer_mode = str(v.get("infer_mode", "full")).strip()
    if infer_mode:
        argv.append(f"--infer-mode={infer_mode}")
    if "tile_overlap" in v:
        argv.append(f"--tile-overlap={float(v['tile_overlap']):.2f}")

    source = camera_source.strip().lower()
    device = (camera_device or "auto").strip() or "auto"
    sw, sh = int(v["stream_width"]), int(v["stream_height"])

    if source == CAMERA_USB:
        argv += [
            "--source=usb",
            f"--usb-device={device}",
            f"--stream-width={sw}",
            f"--stream-height={sh}",
        ]
    elif source == CAMERA_CSI:
        cw, ch = int(v["capture_width"]), int(v["capture_height"])
        fps = int(v.get("capture_fps", 15))
        argv += [
            "--source=imx415",
            f"--capture-device={device}",
            f"--capture-width={cw}",
            f"--capture-height={ch}",
            "--no-large-mode",
            f"--capture-fps={fps}",
            "--warmup-frames=10",
            f"--stream-width={sw}",
            f"--stream-height={sh}",
            "--jpeg-quality=88",
        ]
    else:
        raise ValueError(f"unknown camera source: {source}")
    return argv


def load_field_config(path: Path | None = None) -> dict[str, Any]:
    p = path or FIELD_CONFIG_PATH
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def armed_on_boot(path: Path | None = None) -> bool:
    return bool(load_field_config(path).get("armed_on_boot", False))


def save_field_config(config: dict[str, Any], path: Path | None = None) -> Path:
    p = path or FIELD_CONFIG_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(config)
    payload["version"] = FIELD_CONFIG_VERSION
    p.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return p
