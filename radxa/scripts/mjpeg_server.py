#!/usr/bin/env python3
"""MJPEG HTTP server for Radxa Cubie IMX415 — view in laptop browser.

IMX415 on A733 needs 4K + en-largemode=1 for correct ISP colors.

Usage on board:
  sudo python3 mjpeg_server.py
  sudo python3 mjpeg_server.py --stream-width 1280 --stream-height 720 --fps 10
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GST = "gst-launch-1.0"
_warmup_on_connect = None


def gst_prefix() -> list[str]:
    if os.geteuid() == 0:
        return [GST]
    return ["sudo", GST]


def build_capture_pipeline(
    device: str,
    width: int,
    height: int,
    fps: int,
    large_mode: bool,
    num_buffers: int | None = None,
    sink: list[str] | None = None,
) -> list[str]:
    pipe: list[str] = [
        *gst_prefix(),
        "-e",
        "v4l2src",
        f"device={device}",
        "en-awisp=1",
        f"en-largemode={1 if large_mode else 0}",
    ]
    if num_buffers is not None:
        pipe.append(f"num-buffers={num_buffers}")
    pipe.extend(
        [
            "!",
            f"video/x-raw,format=NV12,width={width},height={height},framerate={fps}/1",
            "!",
            "identity",
            "drop-allocation=true",
        ]
    )
    if sink:
        pipe.extend(sink)
    return pipe


def build_stream_pipeline(
    device: str,
    capture_width: int,
    capture_height: int,
    stream_width: int,
    stream_height: int,
    fps: int,
    large_mode: bool,
    jpeg_quality: int,
) -> list[str]:
    pipe = build_capture_pipeline(
        device=device,
        width=capture_width,
        height=capture_height,
        fps=fps,
        large_mode=large_mode,
    )
    if stream_width != capture_width or stream_height != capture_height:
        pipe.extend(
            [
                "!",
                "videoscale",
                "!",
                f"video/x-raw,width={stream_width},height={stream_height}",
            ]
        )
    pipe.extend(
        [
            "!",
            "videoconvert",
            "!",
            "jpegenc",
            f"quality={jpeg_quality}",
            "!",
            "multipartmux",
            "boundary=frame",
            "!",
            "fdsink",
            "fd=1",
            "sync=false",
        ]
    )
    return pipe


def warmup_isp(
    device: str,
    width: int,
    height: int,
    fps: int,
    large_mode: bool,
    frames: int,
) -> None:
    print(f"ISP warm-up: {frames} frames at {width}x{height} on {device} ...")
    pipe = build_capture_pipeline(
        device=device,
        width=width,
        height=height,
        fps=fps,
        large_mode=large_mode,
        num_buffers=frames,
        sink=["!", "fakesink"],
    )
    result = subprocess.run(pipe, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        print("Warm-up finished with warnings (stream may still work).")
    else:
        print("Warm-up done.")


class MjpegHandler(BaseHTTPRequestHandler):
    pipeline: list[str] = []

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def do_GET(self) -> None:
        if self.path not in ("/", "/stream", "/stream.mjpg"):
            self.send_error(404)
            return

        global _warmup_on_connect
        if _warmup_on_connect is not None:
            _warmup_on_connect()

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "multipart/x-mixed-replace; boundary=frame",
        )
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Connection", "close")
        self.end_headers()

        proc = subprocess.Popen(
            self.pipeline,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert proc.stdout is not None
        try:
            while True:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    err = proc.stderr.read().decode() if proc.stderr else ""
                    if err:
                        sys.stderr.write(err)
                    break
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def main() -> None:
    parser = argparse.ArgumentParser(description="Radxa Cubie IMX415 MJPEG server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--device", default="/dev/video1")
    parser.add_argument("--width", type=int, default=3840, help="ISP capture width")
    parser.add_argument("--height", type=int, default=2160, help="ISP capture height")
    parser.add_argument("--stream-width", type=int, default=1280, help="MJPEG output width")
    parser.add_argument("--stream-height", type=int, default=720, help="MJPEG output height")
    parser.add_argument("--fps", type=int, default=10)
    parser.add_argument(
        "--large-mode",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Required for 4K IMX415 ISP (default: on)",
    )
    parser.add_argument("--jpeg-quality", type=int, default=85)
    parser.add_argument("--warmup-frames", type=int, default=60)
    parser.add_argument(
        "--no-warmup-on-connect",
        action="store_true",
        help="Skip per-client warm-up (use if server already warmed up)",
    )
    args = parser.parse_args()

    if shutil.which("gst-launch-1.0") is None:
        raise SystemExit("gst-launch-1.0 not found — install gstreamer1.0-tools on the Cubie")

    if os.geteuid() != 0:
        print("Tip: run with sudo so ISP can read/write /mnt calibration.", file=sys.stderr)

    warmup_isp(
        device=args.device,
        width=args.width,
        height=args.height,
        fps=30,
        large_mode=args.large_mode,
        frames=args.warmup_frames,
    )

    pipeline = build_stream_pipeline(
        device=args.device,
        capture_width=args.width,
        capture_height=args.height,
        stream_width=args.stream_width,
        stream_height=args.stream_height,
        fps=args.fps,
        large_mode=args.large_mode,
        jpeg_quality=args.jpeg_quality,
    )

    global _warmup_on_connect
    _warmup_on_connect = None
    if not args.no_warmup_on_connect:
        _warmup_on_connect = lambda: warmup_isp(
            device=args.device,
            width=args.width,
            height=args.height,
            fps=30,
            large_mode=args.large_mode,
            frames=min(30, args.warmup_frames),
        )

    MjpegHandler.pipeline = pipeline
    server = ThreadingHTTPServer((args.host, args.port), MjpegHandler)
    print(f"MJPEG: http://{args.host}:{args.port}/")
    print("Capture:", f"{args.width}x{args.height}", "large_mode=", args.large_mode)
    print("Stream:", f"{args.stream_width}x{args.stream_height}", f"@{args.fps}fps")
    print("Pipeline:", " ".join(pipeline))
    print("Press Ctrl+C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped")


if __name__ == "__main__":
    main()
