"""Camera and vision presets for thunder_server on Cubie."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PREFS_FILE = Path.home() / ".axonyx_thunder_diag.json"

# Prefer USB Ethernet IPv4 — Windows mDNS (.local) is unreliable for Field Bench.
DEFAULT_CUBIE_HOST = "192.168.137.64"
CUBIE_HOST_CANDIDATES = (
    "192.168.137.64",
    "radxa-cubie-a7s.local",  # last-resort; resolve_cubie_host deprioritizes .local
)

CAMERA_USB = "usb"
CAMERA_CSI = "csi"

CAMERA_LABELS = {
    CAMERA_USB: "USB UVC",
    CAMERA_CSI: "CSI IMX415",
}

USB_DEVICES = ("auto", "/dev/video0", "/dev/video1")
CSI_DEVICES = ("auto", "/dev/video1", "/dev/video4", "/dev/video5")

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

# NPU .nb is fixed 640; infer can run every frame when NPU is fast enough
NPU_VISION: dict[str, int | float] = {
    **DEFAULT_VISION,
    "imgsz": 640,
    "infer_every": 1,
    "confirm_hits": 2,
    "conf": 0.50,
}

BACKEND_OPTIONS = ("npu", "onnx", "pt")

USB_STREAM_PRESETS: tuple[tuple[str, int, int], ...] = (
    ("640×480", 640, 480),
    ("1280×720", 1280, 720),
)

CSI_STREAM_PRESETS: tuple[tuple[str, int, int], ...] = (
    ("960×540", 960, 540),
    ("1280×720", 1280, 720),
    ("1920×1080", 1920, 1080),
)

CSI_CAPTURE_PRESETS: tuple[tuple[str, int, int], ...] = (
    ("1920×1080", 1920, 1080),
    ("1280×720", 1280, 720),
)

CSI_CAPTURE_FPS_OPTIONS: tuple[int, ...] = (10, 15, 20, 25, 30)

IMGSZ_OPTIONS = (320, 416, 640)


def stream_presets(source: str) -> tuple[tuple[str, int, int], ...]:
    return CSI_STREAM_PRESETS if source == CAMERA_CSI else USB_STREAM_PRESETS


def _vision_from_data(data: dict[str, Any]) -> dict[str, int | float]:
    out = dict(DEFAULT_VISION)
    for key in DEFAULT_VISION:
        if key in data:
            out[key] = type(DEFAULT_VISION[key])(data[key])  # type: ignore[call-overload]
    return out


def build_thunder_args(
    source: str,
    device: str,
    vision: dict[str, int | float] | None = None,
    backend: str = "onnx",
) -> str:
    v = _vision_from_data(vision or {})
    if backend == "npu":
        for k, val in NPU_VISION.items():
            if k not in (vision or {}):
                v[k] = val
    backend = backend.strip().lower()
    common = (
        f"--backend {backend} --imgsz {int(v['imgsz'])} "
        f"--infer-every {int(v['infer_every'])} "
        f"--conf {float(v['conf']):.2f} "
        f"--frames {int(v['frames'])} "
        f"--confirm-hits {int(v['confirm_hits'])} "
        f"--track-max-distance {float(v.get('track_max_distance', 70.0)):.0f}"
    )
    source = source.strip().lower()
    device = device.strip() or default_device(source)
    sw, sh = int(v["stream_width"]), int(v["stream_height"])
    if source == CAMERA_USB:
        device = normalize_usb_device(device)
        return (
            f"{common} --source usb --usb-device {device} "
            f"--stream-width {sw} --stream-height {sh}"
        )
    if source == CAMERA_CSI:
        device = normalize_csi_device(device)
        cw, ch = int(v["capture_width"]), int(v["capture_height"])
        fps = int(v.get("capture_fps", 15))
        return (
            f"{common} --source imx415 --capture-device {device} "
            f"--capture-width {cw} --capture-height {ch} --no-large-mode "
            f"--capture-fps {fps} --warmup-frames 10 "
            f"--stream-width {sw} --stream-height {sh} --jpeg-quality 88"
        )
    raise ValueError(f"unknown camera source: {source}")


def default_device(source: str) -> str:
    return "auto"


def normalize_csi_device(device: str) -> str:
    d = (device or "auto").strip()
    if d in ("", "auto"):
        return "auto"
    return d


def normalize_usb_device(device: str) -> str:
    """After reboot the UVC node may move (e.g. video1 → video0). Prefer auto."""
    d = (device or "auto").strip()
    if d in ("", "auto"):
        return "auto"
    return d


def device_options(source: str) -> tuple[str, ...]:
    return CSI_DEVICES if source == CAMERA_CSI else USB_DEVICES


def load_prefs() -> dict[str, Any]:
    if not PREFS_FILE.is_file():
        return {
            "host": DEFAULT_CUBIE_HOST,
            "camera_source": CAMERA_USB,
            "camera_device": default_device(CAMERA_USB),
            "vision": dict(DEFAULT_VISION),
            "backend": "npu",
        }
    try:
        data = json.loads(PREFS_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {
            "host": DEFAULT_CUBIE_HOST,
            "camera_source": CAMERA_USB,
            "camera_device": default_device(CAMERA_USB),
            "vision": dict(DEFAULT_VISION),
            "backend": "npu",
        }
    source = str(data.get("camera_source", CAMERA_USB)).lower()
    if source not in CAMERA_LABELS:
        source = CAMERA_USB
    device = str(data.get("camera_device", default_device(source)))
    vision = _vision_from_data(data.get("vision", {}))
    backend = str(data.get("backend", "npu")).strip().lower()
    if backend not in ("npu", "onnx", "pt"):
        backend = "npu"
    host = str(data.get("host", DEFAULT_CUBIE_HOST)).strip() or DEFAULT_CUBIE_HOST
    return {
        "host": host,
        "camera_source": source,
        "camera_device": device,
        "vision": vision,
        "backend": backend,
    }


def save_prefs(
    *,
    host: str | None = None,
    camera_source: str | None = None,
    camera_device: str | None = None,
    vision: dict[str, int | float] | None = None,
    backend: str | None = None,
) -> None:
    data: dict[str, Any] = {}
    if PREFS_FILE.is_file():
        try:
            data = json.loads(PREFS_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = {}
    if host is not None:
        data["host"] = host.strip() or DEFAULT_CUBIE_HOST
    if camera_source is not None:
        data["camera_source"] = camera_source
    if camera_device is not None:
        data["camera_device"] = camera_device
    if vision is not None:
        data["vision"] = _vision_from_data(vision)
    if backend is not None:
        data["backend"] = backend.strip().lower()
    PREFS_FILE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def vision_summary(vision: dict[str, int | float]) -> str:
    v = _vision_from_data(vision)
    return (
        f"conf {float(v['conf']):.2f}, imgsz {int(v['imgsz'])}, "
        f"infer/{int(v['infer_every'])}, confirm {int(v['confirm_hits'])}, "
        f"stream {int(v['stream_width'])}×{int(v['stream_height'])}, "
        f"capture {int(v.get('capture_fps', 15))} fps"
    )
