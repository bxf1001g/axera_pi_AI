#!/usr/bin/env python3
"""Grab one JPEG frame from thunder_server MJPEG stream (for backend compare)."""
from __future__ import annotations

import argparse
import sys
import urllib.request


def extract_jpeg(data: bytes) -> bytes | None:
    start = data.find(b"\xff\xd8")
    if start < 0:
        return None
    end = data.find(b"\xff\xd9", start + 2)
    if end < 0:
        return None
    return data[start : end + 2]


def main() -> None:
    p = argparse.ArgumentParser(description="Save one frame from /stream?cam=1")
    p.add_argument("--url", default="http://127.0.0.1:8080/stream?cam=1")
    p.add_argument("-o", "--output", default="/tmp/stream_frame.jpg")
    p.add_argument("--timeout", type=float, default=8.0)
    args = p.parse_args()

    try:
        with urllib.request.urlopen(args.url, timeout=args.timeout) as resp:
            chunk = resp.read(2_000_000)
    except Exception as exc:
        raise SystemExit(f"stream read failed: {exc}") from exc

    jpeg = extract_jpeg(chunk)
    if not jpeg:
        raise SystemExit("no JPEG found in stream — is thunder_server running?")

    with open(args.output, "wb") as f:
        f.write(jpeg)
    print(f"wrote {len(jpeg)} bytes -> {args.output}")


if __name__ == "__main__":
    main()
