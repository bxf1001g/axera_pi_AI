#!/usr/bin/env python3
"""Probe /dev/video* — Radxa IMX415 CSI vs Arducam UVC (e.g. B0576 IMX662).

Usage:
  python3 camera_probe.py
  python3 camera_probe.py --snap-dir /tmp/cam_snaps
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import cv2


def list_video_nodes() -> list[Path]:
    return sorted(Path("/dev").glob("video*"), key=lambda p: int(p.name.replace("video", "") or 0))


def lsusb_arducam() -> list[str]:
    try:
        out = subprocess.check_output(["lsusb"], text=True, stderr=subprocess.STDOUT)
    except (FileNotFoundError, subprocess.CalledProcessError):
        return []
    hits = []
    for line in out.splitlines():
        low = line.lower()
        if "52cb:52cb" in low or "arducam" in low:
            hits.append(line.strip())
    return hits


def parse_v4l2_devices() -> dict[str, list[str]]:
    """Map friendly device name -> [/dev/videoN, ...]."""
    try:
        out = subprocess.check_output(["v4l2-ctl", "--list-devices"], text=True, stderr=subprocess.STDOUT)
    except (FileNotFoundError, subprocess.CalledProcessError):
        return {}
    mapping: dict[str, list[str]] = {}
    current = ""
    for line in out.splitlines():
        if not line.strip():
            continue
        if not line.startswith("\t"):
            current = line.rstrip(":")
            mapping[current] = []
        elif current:
            mapping[current].append(line.strip())
    return mapping


def classify_device(name: str, nodes: list[str]) -> str:
    n = name.lower()
    if "imx662" in n or "b0576" in n:
        return "arducam_imx662_uvc"
    if "imx415" in n or "radxa" in n or "csi" in n:
        return "imx415_csi"
    if "uvc" in n or "webcam" in n or "camera" in n:
        return "uvc"
    return "unknown"


def v4l2_devices() -> dict[str, list[str]]:
    mapping = parse_v4l2_devices()
    if mapping:
        print("=== v4l2-ctl --list-devices ===")
        for name, nodes in mapping.items():
            print(name + ":")
            for node in nodes:
                print(f"\t{node}")
    else:
        print("=== v4l2-ctl --list-devices ===")
        print("(no V4L2 cameras — IMX415 CSI may still work via GStreamer)")
    return mapping


def arducam_shield_note() -> None:
    shields = lsusb_arducam()
    if not shields:
        return
    print("\n=== Arducam USB Camera Shield (non-UVC) detected ===")
    for line in shields:
        print(line)
    print(
        "This is NOT a standard /dev/video UVC device (e.g. UC-391 shield).\n"
        "It needs Arducam's SDK + .cfg for your sensor — OpenCV V4L2 will not open it.\n"
        "See: https://github.com/ArduCAM/ArduCAM_USB_Camera_Shield\n"
        "UVC modules like B0576 (IMX662) do NOT use this driver."
    )


def probe_node(dev: Path, snap_dir: Path | None) -> dict:
    path = str(dev)
    info: dict = {"device": path, "opened": False, "resolution": None, "error": ""}
    cap = cv2.VideoCapture(path, cv2.CAP_V4L2)
    if not cap.isOpened():
        cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        info["error"] = "open failed"
        return info
    info["opened"] = True
    ok, frame = cap.read()
    if not ok or frame is None:
        info["error"] = "no frame"
        cap.release()
        return info
    h, w = frame.shape[:2]
    info["resolution"] = f"{w}x{h}"
    if snap_dir is not None:
        snap_dir.mkdir(parents=True, exist_ok=True)
        out = snap_dir / f"{dev.name}.jpg"
        cv2.imwrite(str(out), frame)
        info["snap"] = str(out)
    cap.release()
    return info


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe V4L2 cameras on Cubie")
    parser.add_argument("--snap-dir", type=Path, default=None, help="save test frame per device")
    args = parser.parse_args()

    device_map = v4l2_devices()
    arducam_shield_note()

    nodes = list_video_nodes()
    if not nodes:
        print("No /dev/video* — plug USB cam or enable IMX415 in rsetup")
        sys.exit(1)

    print("\n=== OpenCV probe ===")
    for dev in nodes:
        r = probe_node(dev, args.snap_dir)
        line = f"{r['device']}: "
        if r["opened"] and r["resolution"]:
            line += f"OK {r['resolution']}"
            if "snap" in r:
                line += f" -> {r['snap']}"
        else:
            line += r["error"] or "FAIL"
        print(line)

    print("\n=== Camera roles (typical on Cubie) ===")
    for name, devs in device_map.items():
        kind = classify_device(name, devs)
        hint = {
            "imx415_csi": "built-in MIPI → bird_lora_test --source imx415",
            "arducam_imx662_uvc": "B0576 low-light UVC → --source usb --usb-device <node>",
            "uvc": "Arducam UVC → --source usb --usb-device <node>",
            "unknown": "probe with --source usb --usb-device <node>",
        }[kind]
        print(f"  {name}: {devs} — {hint}")

    print("\n=== Suggested bird_lora_test commands ===")
    print("# IMX415 (Radxa CSI module on board, GStreamer):")
    print("PYTHONPATH=$HOME python3 ~/radxa/bird_lora_test.py --dry-run --debug --source imx415 --stream-port 8081")
    print("# Arducam UVC (B0576 IMX662 or other UVC — one USB cam at a time):")
    print("PYTHONPATH=$HOME python3 ~/radxa/bird_lora_test.py --dry-run --debug --source usb --usb-device auto --stream-port 8082")
    print("# Compare: same --imgsz 320 --infer-every 2 --conf 0.20 on both; watch cap/infer FPS on HUD")


if __name__ == "__main__":
    main()
