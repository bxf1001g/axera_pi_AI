#!/usr/bin/env python3
"""Bird detect (YOLO26s) + LoRa FIRE on Radxa Cubie — bench / field test.

Default weights: bird_yolo26s_v7 (replaces bird_yolov8s_v6).

Prerequisites (Cubie):
  sudo apt install python3-libgpiod python3-pip
  pip3 install ultralytics opencv-python-headless spidev pycryptodome

  Copy weights from PC:
    ~/models/bird_yolo26s_v7_best.pt
    (see radxa/scripts/deploy_yolo26s.ps1)
  scp lora_protocol.py to ~/

Usage:
  cd ~/radxa
  PYTHONPATH=$HOME python3 bird_lora_test.py --dry-run --source imx415
  # Arducam UVC e.g. B0576 IMX662 (plug one USB cam at a time for A/B test):
  PYTHONPATH=$HOME python3 bird_lora_test.py --dry-run --source usb --usb-device /dev/video0
  python3 scripts/camera_probe.py   # list /dev/video* and UVC vs Arducam shield
  # Browser: http://192.168.137.64:8081/

Keys: q = quit (only with --show)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
LORA_DIR = Path(__file__).resolve().parent / "lora"
for p in (REPO_ROOT, LORA_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from lora_protocol import CMD_FIRE, WIRE_LEN, build_wire_packet  # noqa: E402
from sx1262_modem import open_modem  # noqa: E402

DEFAULT_WEIGHTS = Path.home() / "models" / "bird_yolo26s_v7_best.pt"
LEGACY_WEIGHTS = Path.home() / "models" / "bird_yolov8s_v6_best.pt"
# PC training output (run deploy_yolo26s.ps1 to copy to Cubie).
PC_WEIGHTS = Path(r"D:\datasets\birds\runs\bird_yolo26s_v7\weights\best.pt")
PC_WEIGHTS_ALT = Path(r"D:\datasets\birds\runs\bird_yolo26s\weights\best.pt")
PC_LEGACY_WEIGHTS = Path(r"D:\datasets\birds\runs\bird_yolov8s_v6\weights\best.pt")

NONCE_FILE = Path.home() / ".axonyx_lora_nonce.json"

DEFAULT_FIRE_PARAMS = {
    "pf": 2000,
    "gf": 450,
    "gp": 6,
    "gg": 100,
    "sd": 2500,
    "sk": 500,
    "sr": 3,
    "sg": 250,
    "ex": 15000,
}


def resolve_weights(path: Path | None) -> Path:
    if path is not None:
        return path.expanduser()
    for candidate in (
        DEFAULT_WEIGHTS,
        LEGACY_WEIGHTS,
        PC_WEIGHTS,
        PC_WEIGHTS_ALT,
        PC_LEGACY_WEIGHTS,
    ):
        if candidate.is_file():
            return candidate
    return DEFAULT_WEIGHTS


def load_nonce() -> int:
    if NONCE_FILE.is_file():
        try:
            return int(json.loads(NONCE_FILE.read_text(encoding="utf-8")).get("nonce", 0))
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    return 0


def save_nonce(value: int) -> None:
    NONCE_FILE.write_text(json.dumps({"nonce": value}, indent=2) + "\n", encoding="utf-8")


def next_nonce() -> int:
    n = load_nonce() + 1
    save_nonce(n)
    return n


def parse_source(raw: str) -> str | int:
    if raw.isdigit():
        return int(raw)
    return raw


def gst_prefix() -> list[str]:
    """IMX415 ISP needs root for /mnt calibration — same as mjpeg_server.py."""
    if os.geteuid() == 0:
        return ["gst-launch-1.0"]
    # Non-interactive: avoid hanging the server on a password prompt.
    return ["sudo", "-n", "gst-launch-1.0"]


def ensure_gst_sudo() -> None:
    """Verify passwordless sudo for gst-launch (run radxa/scripts/setup_gst_sudo.sh once)."""
    if os.geteuid() == 0:
        return
    import shutil
    import subprocess

    if shutil.which("gst-launch-1.0") is None:
        raise SystemExit("gst-launch-1.0 not found — install gstreamer1.0-tools")
    r = subprocess.run(
        ["sudo", "-n", "gst-launch-1.0", "--version"],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise SystemExit(
            "IMX415 needs passwordless sudo for gst-launch-1.0.\n"
            "Run once on the Cubie:\n"
            "  bash ~/radxa/scripts/setup_gst_sudo.sh\n"
            "Or: sudo -v   (then restart thunder_server in the same shell)\n"
            "Or: sudo env PYTHONPATH=$HOME python3 ~/radxa/thunder_server.py ..."
        )


def build_imx415_gst_pipeline(
    device: str,
    cap_width: int,
    cap_height: int,
    fps: int,
    large_mode: bool,
    out_width: int,
    out_height: int,
) -> str:
    """GStreamer pipeline for Radxa IMX415 (matches radxa/scripts/mjpeg_server.py)."""
    lm = 1 if large_mode else 0
    scale = ""
    if out_width != cap_width or out_height != cap_height:
        scale = f" ! videoscale ! video/x-raw,width={out_width},height={out_height}"
    return (
        f"v4l2src device={device} en-awisp=1 en-largemode={lm} ! "
        f"video/x-raw,format=NV12,width={cap_width},height={cap_height},framerate={fps}/1 ! "
        f"identity drop-allocation=true{scale} ! "
        "videoconvert ! video/x-raw,format=BGR ! appsink drop=1 max-buffers=1"
    )


def build_imx415_gst_argv(
    device: str,
    cap_width: int,
    cap_height: int,
    fps: int,
    large_mode: bool,
    out_width: int,
    out_height: int,
) -> list[str]:
    lm = 1 if large_mode else 0
    argv = [
        *gst_prefix(),
        "-q",
        "v4l2src",
        f"device={device}",
        "en-awisp=1",
        f"en-largemode={lm}",
        "!",
        f"video/x-raw,format=NV12,width={cap_width},height={cap_height},framerate={fps}/1",
        "!",
        "identity",
        "drop-allocation=true",
    ]
    if out_width != cap_width or out_height != cap_height:
        argv.extend(["!", "videoscale", "!", f"video/x-raw,width={out_width},height={out_height}"])
    argv.extend(
        [
            "!",
            "videoconvert",
            "!",
            "jpegenc",
            "quality=90",
            "!",
            "fdsink",
            "fd=1",
            "sync=false",
        ]
    )
    return argv


def release_imx415_device(device: str) -> None:
    """Kill stale gst-launch processes that keep the CSI node busy (incl. sudo orphans)."""
    import subprocess

    patterns = (
        f"gst-launch.*{device}",
        f"device={device}",
        "gst-launch",
    )
    for pat in patterns:
        subprocess.run(["pkill", "-9", "-f", pat], capture_output=True, text=True)
        subprocess.run(["sudo", "-n", "pkill", "-9", "-f", pat], capture_output=True, text=True)
    pw = os.environ.get("AXONYX_SUDO_PW", "radxa")
    subprocess.run(
        f"echo {pw} | sudo -S pkill -9 -f gst-launch",
        shell=True,
        capture_output=True,
        text=True,
    )
    time.sleep(0.8)


def _read_jpeg_from_stream(stream, timeout: float = 90.0) -> bytes | None:
    """Read one JPEG image from gst jpegenc stdout (concatenated JPEG bitstream)."""
    import select

    buf = bytearray()
    deadline = time.time() + timeout
    while time.time() < deadline:
        soi = buf.find(b"\xff\xd8")
        if soi >= 0:
            eoi = buf.find(b"\xff\xd9", soi + 2)
            if eoi >= 0:
                return bytes(buf[soi : eoi + 2])
            buf = buf[soi:]
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        ready, _, _ = select.select([stream], [], [], min(remaining, 2.0))
        if not ready:
            if stream.closed if hasattr(stream, "closed") else False:
                break
            continue
        chunk = stream.read(65536)
        if not chunk:
            break
        buf.extend(chunk)
    return None


def warmup_isp(
    device: str,
    cap_width: int,
    cap_height: int,
    fps: int,
    large_mode: bool,
    frames: int,
) -> None:
    """Discard frames so IMX415 ISP AWB/AE stabilizes (fixes green/purple bands)."""
    if frames <= 0:
        return
    lm = 1 if large_mode else 0
    print(f"ISP warm-up: {frames} frames at {cap_width}x{cap_height} on {device} …")
    argv = [
        *gst_prefix(),
        "-q",
        "v4l2src",
        f"device={device}",
        "en-awisp=1",
        f"en-largemode={lm}",
        f"num-buffers={frames}",
        "!",
        f"video/x-raw,format=NV12,width={cap_width},height={cap_height},framerate={fps}/1",
        "!",
        "identity",
        "drop-allocation=true",
        "!",
        "fakesink",
    ]
    timeout = max(60, int(frames * 4))
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"ISP warm-up timed out after {timeout}s — releasing {device}")
        release_imx415_device(device)
        return
    if result.returncode != 0:
        if result.stderr:
            sys.stderr.write(result.stderr)
        print("Warm-up finished with warnings (colors may still improve after ~10 s).")
        release_imx415_device(device)
    else:
        print("ISP warm-up done.")


def _read_exact(stream, nbytes: int, timeout: float = 45.0) -> bytes | None:
    import select

    buf = bytearray()
    deadline = time.time() + timeout
    while len(buf) < nbytes:
        remaining = deadline - time.time()
        if remaining <= 0:
            return None
        ready, _, _ = select.select([stream], [], [], min(remaining, 2.0))
        if not ready:
            continue
        chunk = stream.read(nbytes - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


class GstRawCapture:
    """Frames from gst-launch-1.0 stdout (JPEG → BGR; no OpenCV GStreamer build required)."""

    def __init__(self, argv: list[str], width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.isp_warmup_discard = 0
        self._buf = bytearray()
        self.proc = subprocess.Popen(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        if self.proc.stdout is None:
            raise SystemExit("gst-launch stdout pipe failed")

    def read(self) -> tuple[bool, np.ndarray | None]:
        jpg = _read_jpeg_from_stream(self.proc.stdout, timeout=90.0)
        if jpg is None:
            err = ""
            if self.proc.stderr is not None:
                err = self.proc.stderr.read().decode(errors="replace")
            if err.strip():
                print(err.strip()[:400])
            return False, None
        frame = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            return False, None
        return True, frame

    def release(self) -> None:
        if self.proc.poll() is None:
            import os
            import signal

            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            except (OSError, ProcessLookupError):
                self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
                except (OSError, ProcessLookupError):
                    self.proc.kill()

    def isOpened(self) -> bool:
        return self.proc.poll() is None


def resolve_csi_device(
    preferred: str,
    cap_width: int,
    cap_height: int,
    fps: int,
    large_mode: bool,
) -> str:
    """Find working sunxi-vin IMX415 node (device numbers shift when USB is plugged/unplugged)."""
    import subprocess

    def is_csi_candidate(device: str) -> bool:
        r = subprocess.run(
            ["v4l2-ctl", "-d", device, "--info"],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            return False
        return "Driver name      : sunxi-vin" in (r.stdout or "")

    def probe_order() -> list[str]:
        """Prefer higher videoN first; IMX415 node shifts when USB is unplugged."""
        nodes = [n for n in list_video_nodes() if is_csi_candidate(n)]
        return sorted(nodes, key=lambda p: int(p.replace("/dev/video", "") or "0"), reverse=True)

    def probe(device: str) -> bool:
        release_imx415_device(device)
        lm = 1 if large_mode else 0
        argv = [
            *gst_prefix(),
            "-q",
            "v4l2src",
            f"device={device}",
            "en-awisp=1",
            f"en-largemode={lm}",
            "num-buffers=1",
            "!",
            f"video/x-raw,format=NV12,width={cap_width},height={cap_height},framerate={fps}/1",
            "!",
            "identity",
            "drop-allocation=true",
            "!",
            "fakesink",
        ]
        try:
            result = subprocess.run(argv, capture_output=True, text=True, timeout=20)
            ok = result.returncode == 0
            if not ok and result.stderr:
                print(result.stderr.strip()[:200], flush=True)
        except subprocess.TimeoutExpired:
            print(f"CSI probe timeout on {device}", flush=True)
            ok = False
        release_imx415_device(device)
        return ok

    pref = (preferred or "auto").strip().lower()
    if os.environ.get("AXONYX_SKIP_CSI_PROBE", "").strip().lower() in ("1", "true", "yes"):
        if pref not in ("", "auto"):
            dev = preferred.strip()
            print(f"CSI probe skipped (AXONYX_SKIP_CSI_PROBE): {dev}", flush=True)
            return dev

    if pref not in ("", "auto"):
        if probe(preferred.strip()):
            return preferred.strip()
        print(
            f"CSI device {preferred} failed probe — scanning sunxi-vin nodes …",
            flush=True,
        )

    nodes = probe_order()
    for node in nodes:
        if probe(node):
            print(f"CSI auto-select: {node}", flush=True)
            return node

    raise SystemExit(
        "No working CSI IMX415 node found.\n"
        f"Checked sunxi-vin nodes: {nodes or '(none)'}\n"
        "Run: bash ~/radxa/scripts/imx415_probe.sh\n"
        "Ensure camera overlay enabled: sudo rsetup → Radxa Camera 4K on CAM1"
    )


def open_imx415(
    device: str,
    cap_width: int,
    cap_height: int,
    fps: int,
    large_mode: bool,
    out_width: int,
    out_height: int,
    warmup_frames: int,
) -> cv2.VideoCapture | GstRawCapture:
    device = resolve_csi_device(device, cap_width, cap_height, fps, large_mode)
    release_imx415_device(device)

    # Prime ISP at 4K (color calibration) then stream at capture resolution.
    if os.environ.get("AXONYX_ISP_WARMUP_4K", "0") == "1" and not large_mode:
        warmup_isp(device, 3840, 2160, min(fps, 10), True, min(20, max(10, warmup_frames)))
        release_imx415_device(device)

    argv = build_imx415_gst_argv(
        device, cap_width, cap_height, fps, large_mode, out_width, out_height
    )
    print("GStreamer (subprocess):", " ".join(argv), flush=True)
    cap = GstRawCapture(argv, out_width, out_height)
    cap.isp_warmup_discard = max(0, warmup_frames)
    return cap


def list_video_nodes() -> list[str]:
    nodes = sorted(Path("/dev").glob("video*"), key=lambda p: int(p.name.replace("video", "") or "0"))
    return [str(n) for n in nodes]


def _open_v4l2_device(device: str) -> cv2.VideoCapture | None:
    """Open V4L2 by path, plain path, or numeric index."""
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    if cap.isOpened():
        return cap
    cap.release()

    cap = cv2.VideoCapture(device)
    if cap.isOpened():
        return cap
    cap.release()

    if device.startswith("/dev/video"):
        idx = int(device.replace("/dev/video", "") or "0")
        cap = cv2.VideoCapture(idx, cv2.CAP_V4L2)
        if cap.isOpened():
            return cap
        cap.release()
        cap = cv2.VideoCapture(idx)
        if cap.isOpened():
            return cap
        cap.release()

    return None


def _probe_usb_node(device: str, width: int = 0, height: int = 0) -> tuple[int, str]:
    """Return consecutive good frames (0 = bad) and resolution string."""
    cap = _open_v4l2_device(device)
    if cap is None:
        return 0, ""
    if width > 0 and height > 0:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    streak = 0
    best = 0
    res = ""
    for _ in range(40):
        ok, frame = cap.read()
        if ok and frame is not None:
            streak += 1
            h, w = frame.shape[:2]
            res = f"{w}x{h}"
            best = max(best, streak)
            if streak >= 8:
                break
        else:
            streak = 0
        time.sleep(0.03)
    cap.release()
    return best, res


def resolve_usb_device(preferred: str, width: int = 0, height: int = 0) -> str:
    """Pick best UVC node. On Cubie+CSI, USB is often video1 not video0."""
    pref = (preferred or "auto").strip().lower()
    if pref not in ("", "auto"):
        score, res = _probe_usb_node(preferred.strip(), width, height)
        if score >= 3:
            return preferred.strip()
        print(
            f"USB device {preferred} failed probe ({score} frames) — scanning all nodes …",
            flush=True,
        )

    ranked: list[tuple[int, str, str]] = []
    for node in list_video_nodes():
        score, res = _probe_usb_node(node, width, height)
        if score >= 3:
            ranked.append((score, node, res))
    if not ranked:
        raise SystemExit(
            "No working USB camera found. Run: python3 scripts/camera_probe.py\n"
            "Typical Cubie: --usb-device auto"
        )
    ranked.sort(key=lambda x: x[0], reverse=True)
    score, node, res = ranked[0]
    print(f"USB auto-select: {node} ({res}, {score} stable frames)")
    return node


def open_usb_v4l2(device: str, width: int = 0, height: int = 0) -> "LatestFrameCapture":
    """Standard UVC / USB webcam via V4L2 (no IMX415 GStreamer)."""
    node = resolve_usb_device(device, width, height)
    print(f"USB/V4L2 camera: {node}")
    cap = _open_v4l2_device(node)
    if cap is None:
        raise SystemExit(f"Could not open USB camera: {node}")
    if width > 0 and height > 0:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    warmed = False
    for _ in range(15):
        ok, frame = cap.read()
        if ok and frame is not None:
            warmed = True
            h, w = frame.shape[:2]
            print(f"USB camera OK: {w}x{h}")
            break
        time.sleep(0.05)
    if not warmed:
        cap.release()
        raise SystemExit(f"USB camera opened but no frames from {node}")

    reader = LatestFrameCapture(cap, label=node)
    if not reader.wait_for_frame(8.0):
        reader.release()
        raise SystemExit(f"USB camera {node} — background capture produced no frames")
    return reader


class LatestFrameCapture:
    """Background reader — UVC drops out if inference blocks the main thread."""

    def __init__(self, cap: cv2.VideoCapture, *, label: str = "usb") -> None:
        self._cap = cap
        self._label = label
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._reader_loop, name=f"uvc-{label}", daemon=True
        )
        self._thread.start()

    def wait_for_frame(self, timeout: float = 5.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                if self._frame is not None:
                    return True
            time.sleep(0.03)
        return False

    def _reader_loop(self) -> None:
        fails = 0
        while not self._stop.is_set():
            ok, frame = self._cap.read()
            if ok and frame is not None:
                with self._lock:
                    self._frame = frame
                fails = 0
                continue
            fails += 1
            if fails % 50 == 0:
                print(f"USB capture stall on {self._label} ({fails} fails)")
            time.sleep(0.01)

    def read(self) -> tuple[bool, np.ndarray | None]:
        with self._lock:
            if self._frame is None:
                return False, None
            return True, self._frame.copy()

    def release(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)
        self._cap.release()

    def isOpened(self) -> bool:  # noqa: N802 — OpenCV API parity
        return not self._stop.is_set()


def open_capture(
    source: str | int,
    *,
    capture_device: str = "/dev/video2",
    capture_width: int = 3840,
    capture_height: int = 2160,
    capture_fps: int = 15,
    large_mode: bool = True,
    out_width: int = 1280,
    out_height: int = 720,
    warmup_frames: int = 60,
    usb_device: str = "auto",
) -> cv2.VideoCapture | GstRawCapture:
    if isinstance(source, str) and source.lower() in ("usb", "uvc", "webcam"):
        return open_usb_v4l2(usb_device, out_width, out_height)

    if isinstance(source, str) and source.lower().startswith("usb:"):
        return open_usb_v4l2(source.split(":", 1)[1], out_width, out_height)

    if isinstance(source, str) and source.lower() in ("imx415", "radxa", "csi"):
        return open_imx415(
            capture_device,
            capture_width,
            capture_height,
            capture_fps,
            large_mode,
            out_width,
            out_height,
            warmup_frames,
        )

    if isinstance(source, str) and source.lower().startswith("imx415:"):
        dev = source.split(":", 1)[1]
        return open_imx415(
            dev,
            capture_width,
            capture_height,
            capture_fps,
            large_mode,
            out_width,
            out_height,
            warmup_frames,
        )

    if isinstance(source, str) and source.startswith("/dev/video"):
        # Plain V4L2 (Cubie A7S: USB UVC is usually video0/1; CSI sunxi-vin is video2+).
        return open_usb_v4l2(source, out_width, out_height)

    if isinstance(source, int):
        cap = cv2.VideoCapture(source)
    elif isinstance(source, str) and source.lower().startswith(("rtsp://", "http://", "https://")):
        cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG)
    else:
        cap = cv2.VideoCapture(source)

    if not cap.isOpened():
        raise SystemExit(f"Could not open camera: {source}")
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def count_birds(result, names: dict[int, str], target: str, conf_thr: float) -> list[tuple[float, str]]:
    hits: list[tuple[float, str]] = []
    if result.boxes is None:
        return hits
    for box in result.boxes:
        conf = float(box.conf[0])
        if conf < conf_thr:
            continue
        cls_id = int(box.cls[0])
        label = names.get(cls_id, str(cls_id))
        if label == target:
            hits.append((conf, label))
    return hits


def draw_hits(frame, result, names: dict[int, str], target: str, conf_thr: float, *, draw_min: float = 0.15) -> int:
    n = 0
    if result.boxes is None:
        return 0
    h, w = frame.shape[:2]
    for box in result.boxes:
        conf = float(box.conf[0])
        if conf < draw_min:
            continue
        cls_id = int(box.cls[0])
        label = names.get(cls_id, str(cls_id))
        is_target = label == target and conf >= conf_thr
        color = (0, 220, 0) if is_target else (0, 180, 255)
        thickness = 2 if is_target else 1
        x1, y1, x2, y2 = [int(v) for v in box.xyxy[0].tolist()]
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w - 1, x2), min(h - 1, y2)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, thickness)
        cv2.putText(
            frame,
            f"{label} {conf:.2f}",
            (x1, max(20, y1 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            color,
            2,
        )
        if is_target:
            n += 1
    return n


class FrameBuffer:
    """Latest annotated JPEG for MJPEG clients."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jpg = b""

    def set_jpeg(self, data: bytes) -> None:
        with self._lock:
            self._jpg = data

    def get_jpeg(self) -> bytes:
        with self._lock:
            return self._jpg


def make_stream_handler(frame_buffer: FrameBuffer):
    class BirdStreamHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

        def do_GET(self) -> None:
            if self.path in ("/", "/index.html"):
                body = (
                    b"<!DOCTYPE html><html><head><title>Bird detect</title></head>"
                    b"<body style='margin:0;background:#111'>"
                    b"<img src='/stream' style='width:100%;max-width:1280px'/>"
                    b"</body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if self.path not in ("/stream", "/stream.mjpg") and not self.path.startswith(
                "/stream?"
            ):
                self.send_error(404)
                return

            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Connection", "close")
            self.end_headers()

            try:
                while True:
                    jpg = frame_buffer.get_jpeg()
                    if jpg:
                        self.wfile.write(b"--frame\r\n")
                        self.wfile.write(b"Content-Type: image/jpeg\r\n\r\n")
                        self.wfile.write(jpg)
                        self.wfile.write(b"\r\n")
                    time.sleep(0.05)
            except (BrokenPipeError, ConnectionResetError):
                pass

    return BirdStreamHandler


def start_mjpeg_server(frame_buffer: FrameBuffer, host: str, port: int) -> ThreadingHTTPServer:
    handler = make_stream_handler(frame_buffer)
    server = ThreadingHTTPServer((host, port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="mjpeg-stream")
    thread.start()
    print(f"MJPEG stream: http://{host}:{port}/  (use Cubie IP from your PC)")
    return server


def parse_stream_boost(raw: str) -> tuple[float, float] | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != 2:
        return None
    try:
        return float(parts[0]), float(parts[1])
    except ValueError:
        return None


class AsyncInferenceWorker:
    """Run YOLO on a background thread so capture/stream are not blocked."""

    def __init__(self, model, args) -> None:
        self._model = model
        self._args = args
        self._lock = threading.Lock()
        self._work_lock = threading.Lock()
        self._pending: np.ndarray | None = None
        self._result = None
        self._infer_fps = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="onnx-infer", daemon=True)
        self._thread.start()

    def submit(self, frame: np.ndarray) -> None:
        with self._work_lock:
            self._pending = frame.copy()

    def poll(self) -> tuple[object | None, float]:
        with self._lock:
            return self._result, self._infer_fps

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=3.0)

    def _loop(self) -> None:
        while not self._stop.is_set():
            with self._work_lock:
                frame = self._pending
                self._pending = None
            if frame is None:
                time.sleep(0.005)
                continue
            t0 = time.time()
            try:
                kw = dict(
                    conf=self._args.conf,
                    imgsz=self._args.imgsz,
                    verbose=False,
                )
                if type(self._model).__name__ != "NpuBirdDetector":
                    kw["device"] = "cpu"
                result = self._model.predict(frame, **kw)[0]
            except Exception as exc:
                print(f"inference error: {exc}", flush=True)
                time.sleep(0.05)
                continue
            dt = time.time() - t0
            with self._lock:
                self._result = result
                if dt > 0:
                    inst = 1.0 / dt
                    self._infer_fps = (
                        0.9 * self._infer_fps + 0.1 * inst if self._infer_fps else inst
                    )


def run_detection_loop(
    *,
    cap,
    model,
    names: dict,
    args,
    frame_buffer: FrameBuffer | None,
    tx_fire,
    armed_getter=None,
    status_out: dict | None = None,
) -> int:
    from bird_tracker import BirdTracker, DEFAULT_TRACKER_CFG, detections_from_yolo, make_motion_mask

    streak = 0
    last_fire = 0.0
    total_fires = 0
    cap_fps = 0.0
    infer_fps = 0.0
    last_cap_t = time.time()
    last_infer_t = last_cap_t
    frame_idx = 0
    last_result = None
    cap_misses = 0
    use_motion = not getattr(args, "no_motion_filter", False)
    tracker = (
        BirdTracker(getattr(args, "tracker_cfg", None) or DEFAULT_TRACKER_CFG)
        if use_motion
        else None
    )
    prev_gray = None
    warmup_left = int(getattr(cap, "isp_warmup_discard", 0) or 0)
    warmup_misses = 0
    async_infer = not getattr(args, "sync_infer", False)
    infer_worker = AsyncInferenceWorker(model, args) if async_infer else None
    if warmup_left > 0:
        print(f"ISP warm-up: discarding first {warmup_left} frames in capture loop …")

    def _publish_preview(frame) -> None:
        if frame_buffer is None:
            return
        preview = frame
        if (
            args.stream_width > 0
            and args.stream_height > 0
            and (frame.shape[1], frame.shape[0]) != (args.stream_width, args.stream_height)
        ):
            preview = cv2.resize(
                frame, (args.stream_width, args.stream_height), interpolation=cv2.INTER_AREA
            )
        boost = getattr(args, "stream_boost", None)
        if boost:
            alpha, beta = boost
            preview = cv2.convertScaleAbs(preview, alpha=alpha, beta=beta)
        ok_jpg, buf = cv2.imencode(".jpg", preview, [cv2.IMWRITE_JPEG_QUALITY, args.jpeg_quality])
        if ok_jpg:
            frame_buffer.set_jpeg(buf.tobytes())

    while True:
        ok, frame = cap.read()
        if warmup_left > 0:
            if ok and frame is not None:
                warmup_misses = 0
                _publish_preview(frame)
                warmup_left -= 1
                if warmup_left == 0:
                    print("ISP warm-up done.")
            else:
                warmup_misses += 1
                if warmup_misses >= 20:
                    print("ISP warm-up aborted — no frames from camera.")
                    warmup_left = 0
            continue
        if not ok or frame is None:
            cap_misses += 1
            if cap_misses % 25 == 1:
                print("Frame read failed; retrying …")
            time.sleep(0.05)
            continue
        cap_misses = 0

        frame_idx += 1
        now = time.time()
        dt_cap = now - last_cap_t
        last_cap_t = now
        if dt_cap > 0:
            inst = 1.0 / dt_cap
            cap_fps = 0.9 * cap_fps + 0.1 * inst if cap_fps else inst

        gray = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        motion_mask = make_motion_mask(prev_gray, gray) if prev_gray is not None else None
        prev_gray = gray
        fh, fw = frame.shape[:2]

        run_infer = last_result is None or (frame_idx % args.infer_every == 0)
        if infer_worker is not None:
            if run_infer:
                infer_worker.submit(frame)
            last_result, infer_fps = infer_worker.poll()
        elif run_infer:
            kw = dict(conf=args.conf, imgsz=args.imgsz, verbose=False)
            if type(model).__name__ != "NpuBirdDetector":
                kw["device"] = "cpu"
            last_result = model.predict(frame, **kw)[0]
            dt_inf = now - last_infer_t
            last_infer_t = now
            if dt_inf > 0:
                infer_fps = 0.9 * infer_fps + 0.1 * (1.0 / dt_inf) if infer_fps else (1.0 / dt_inf)

            if args.debug and last_result.boxes is not None and len(last_result.boxes):
                tops = []
                for box in last_result.boxes[:5]:
                    lbl = names.get(int(box.cls[0]), "?")
                    tops.append(f"{lbl}:{float(box.conf[0]):.2f}")
                print("detections:", ", ".join(tops))

        if last_result is None:
            _publish_preview(frame)
            continue

        result = last_result
        annotated = frame.copy()

        if tracker is not None:
            raw_dets = detections_from_yolo(
                result, names, args.target_class, args.conf, fw, fh, motion_mask
            )
            confirmed = tracker.update(raw_dets, fw, fh)
            bird_count = tracker.draw(annotated)
            if confirmed:
                streak += 1
                best = max(confirmed, key=lambda t: t["conf"])
                print(
                    f"moving bird conf={best['conf']:.2f} streak={streak}/{args.frames} "
                    f"tracks={len(tracker.tracks)}"
                )
            else:
                streak = 0
        else:
            bird_hits = count_birds(result, names, args.target_class, args.conf)
            bird_count = draw_hits(annotated, result, names, args.target_class, args.conf)
            if bird_hits:
                streak += 1
                best = max(bird_hits, key=lambda x: x[0])
                print(f"bird detected conf={best[0]:.2f} streak={streak}/{args.frames}")
            else:
                streak = 0

        if streak >= args.frames and (now - last_fire) >= args.cooldown:
            if armed_getter is None or armed_getter():
                tx_fire()
                last_fire = now
                total_fires += 1
                streak = 0

        is_armed = armed_getter() if armed_getter else not getattr(args, "dry_run", False)
        mode_label = "DRY" if getattr(args, "dry_run", False) else ("ARMED" if is_armed else "SAFE")
        track_label = f" | trk {len(tracker.tracks)}" if tracker is not None else ""
        hud = (
            f"cap {cap_fps:4.1f} infer {infer_fps:4.1f} | bird {bird_count} | "
            f"streak {streak}/{args.frames}{track_label} | fires {total_fires} | "
            f"{mode_label}"
        )
        cv2.putText(annotated, hud, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

        stream_frame = annotated
        if (
            args.stream_width > 0
            and args.stream_height > 0
            and (annotated.shape[1], annotated.shape[0]) != (args.stream_width, args.stream_height)
        ):
            stream_frame = cv2.resize(
                annotated, (args.stream_width, args.stream_height), interpolation=cv2.INTER_AREA
            )

        if frame_buffer is not None:
            boost = getattr(args, "stream_boost", None)
            if boost:
                alpha, beta = boost
                stream_frame = cv2.convertScaleAbs(stream_frame, alpha=alpha, beta=beta)
            ok_jpg, buf = cv2.imencode(
                ".jpg", stream_frame, [cv2.IMWRITE_JPEG_QUALITY, args.jpeg_quality]
            )
            if ok_jpg:
                frame_buffer.set_jpeg(buf.tobytes())

        if status_out is not None:
            status_out["cap_fps"] = cap_fps
            status_out["infer_fps"] = infer_fps
            status_out["detections"] = bird_count
            status_out["camera_ok"] = True

        if args.show:
            cv2.imshow("bird_lora_test", stream_frame)
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                break

    if infer_worker is not None:
        infer_worker.stop()
    return total_fires


def main() -> None:
    parser = argparse.ArgumentParser(description="YOLOv8s bird detect → LoRa FIRE (Cubie)")
    parser.add_argument("--weights", type=Path, default=None, help="model path (.pt or .onnx)")
    parser.add_argument(
        "--backend",
        default="pt",
        choices=["pt", "onnx", "npu"],
        help="pt=PyTorch, onnx=ONNX Runtime on CPU, npu=VIPLite .nb (yolo26_demo)",
    )
    parser.add_argument(
        "--source",
        default="imx415",
        help="imx415|csi (Radxa MIPI), usb|/dev/videoN (Arducam UVC e.g. B0576), file, RTSP",
    )
    parser.add_argument(
        "--usb-device",
        default="auto",
        help="V4L2 node for UVC (auto|/dev/video1). Cubie+CSI: USB is often video1",
    )
    parser.add_argument(
        "--capture-device",
        default="/dev/video4",
        help="IMX415 sunxi-vin ISP node (Cubie+USB: try video4; no USB: video0=1080p video1=4K)",
    )
    parser.add_argument("--capture-width", type=int, default=3840)
    parser.add_argument("--capture-height", type=int, default=2160)
    parser.add_argument("--capture-fps", type=int, default=15)
    parser.add_argument(
        "--large-mode",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="IMX415 en-largemode (required for correct colors on A733)",
    )
    parser.add_argument("--warmup-frames", type=int, default=30, help="ISP discard frames before stream")
    parser.add_argument("--imgsz", type=int, default=320, help="YOLO letterbox size (320=faster on CPU)")
    parser.add_argument("--infer-every", type=int, default=2, help="run YOLO every N capture frames")
    parser.add_argument("--conf", type=float, default=0.25, help="min confidence for class bird")
    parser.add_argument("--debug", action="store_true", help="print top detections to console")
    parser.add_argument("--class", dest="target_class", default="bird")
    parser.add_argument("--frames", type=int, default=3, help="consecutive frames with confirmed moving bird before FIRE")
    parser.add_argument("--cooldown", type=float, default=30.0, help="seconds between FIRE commands")
    parser.add_argument(
        "--no-motion-filter",
        action="store_true",
        help="disable motion+track filter (fire on raw YOLO bird class)",
    )
    parser.add_argument(
        "--confirm-hits",
        type=int,
        default=2,
        help="moving frames required to confirm a track",
    )
    parser.add_argument(
        "--min-motion-ratio",
        type=float,
        default=0.002,
        help="min fraction of changed pixels inside box",
    )
    parser.add_argument(
        "--track-max-distance",
        type=float,
        default=70.0,
        help="max px between frames to keep same track",
    )
    parser.add_argument("--slot", type=int, default=0, help="gun slot 0..7")
    parser.add_argument("--dry-run", action="store_true", help="detect only; do not TX LoRa")
    parser.add_argument("--no-lora-init", action="store_true", help="skip SX1262 init (detect-only)")
    parser.add_argument("--show", action="store_true", help="OpenCV window (needs display)")
    parser.add_argument("--stream-port", type=int, default=8081, help="MJPEG HTTP port (0=off)")
    parser.add_argument("--stream-host", default="0.0.0.0")
    parser.add_argument("--stream-width", type=int, default=960, help="capture + stream width (GStreamer scale)")
    parser.add_argument("--stream-height", type=int, default=540, help="capture + stream height")
    parser.add_argument("--jpeg-quality", type=int, default=80)
    parser.add_argument(
        "--stream-boost",
        default="",
        help="Optional alpha,beta for MJPEG brightness (e.g. 1.15,20 for dim CSI)",
    )
    parser.add_argument("--spi", default="/dev/spidev1.0")
    args = parser.parse_args()
    args.stream_boost = parse_stream_boost(args.stream_boost)
    from bird_tracker import tracker_cfg_from_args

    args.tracker_cfg = tracker_cfg_from_args(args)

    from inference import load_detector

    model = load_detector(args.backend, args.weights)
    names = model.names
    print(f"Classes: {names}")
    print(
        f"Inference ({args.backend}): imgsz={args.imgsz} conf>={args.conf} "
        f"every {args.infer_every} frame(s)"
    )

    source = parse_source(args.source)
    print(f"Opening camera: {source}")
    cap = open_capture(
        source,
        capture_device=args.capture_device,
        capture_width=args.capture_width,
        capture_height=args.capture_height,
        capture_fps=args.capture_fps,
        large_mode=args.large_mode,
        out_width=args.stream_width if args.stream_width > 0 else args.capture_width,
        out_height=args.stream_height if args.stream_height > 0 else args.capture_height,
        warmup_frames=args.warmup_frames,
        usb_device=args.usb_device,
    )

    modem = None
    spi = busy = reset = None
    if not args.dry_run and not args.no_lora_init:
        print("Initializing SX1262 LoRa …")
        modem, spi, busy, reset = open_modem(spi_dev=args.spi)
        modem.init_lora()
        print("SX1262 ready")

    def tx_fire() -> None:
        nonce = next_nonce()
        wire = build_wire_packet(CMD_FIRE, nonce, DEFAULT_FIRE_PARAMS, target_slot=args.slot)
        assert len(wire) == WIRE_LEN
        if args.dry_run or modem is None:
            print(f"[dry-run] FIRE nonce={nonce} slot={args.slot} ({len(wire)} bytes)")
            return
        print(f"TX FIRE nonce={nonce} slot={args.slot}")
        modem.transmit(wire)

    frame_buffer: FrameBuffer | None = None
    http_server = None
    if args.stream_port > 0:
        frame_buffer = FrameBuffer()
        http_server = start_mjpeg_server(frame_buffer, args.stream_host, args.stream_port)

    print("Running — Ctrl+C to quit")
    try:
        total_fires = run_detection_loop(
            cap=cap,
            model=model,
            names=names,
            args=args,
            frame_buffer=frame_buffer,
            tx_fire=tx_fire,
        )
    except KeyboardInterrupt:
        print("\nInterrupted")
        total_fires = 0
    finally:
        cap.release()
        if args.show:
            cv2.destroyAllWindows()
        if http_server is not None:
            http_server.shutdown()
        if spi is not None:
            spi.close()
        if busy is not None:
            busy.close()
        if reset is not None:
            reset.close()
        print(f"Done. total FIRE commands: {total_fires}")


if __name__ == "__main__":
    main()
