"""Persistent yolo26_demo worker — Phase 2b-a (load .nb once, many inferences).

Protocol (stdout after each request):
  ... detection lines (same format as yolo26_demo) ...
  AXONYX_OK

stdin:
  INFER <absolute-image-path>\\n
  QUIT\\n

Falls back to per-frame subprocess if demo lacks --server (Phase 2a).
"""
from __future__ import annotations

import atexit
import os
import subprocess
import threading
import time
from pathlib import Path

_END_MARKER = "AXONYX_OK"
_LOCK = threading.Lock()
_WORKER: "NpuDemoWorker | None" = None


class NpuDemoWorker:
    def __init__(
        self,
        nb_path: Path,
        demo_bin: Path,
        lib_dir: Path,
    ) -> None:
        self.nb_path = nb_path
        self.demo_bin = demo_bin
        self.lib_dir = lib_dir
        self._proc: subprocess.Popen[str] | None = None
        self._server_mode = False
        self._infer_count = 0
        self._total_ms = 0.0

    def start(self) -> bool:
        """Return True if persistent --server mode is active."""
        if self._proc is not None and self._proc.poll() is None:
            return self._server_mode

        env = os.environ.copy()
        lib = str(self.lib_dir)
        env["LD_LIBRARY_PATH"] = f"{lib}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")

        cmd = [
            str(self.demo_bin),
            "--server",
            "-nb",
            str(self.nb_path),
        ]
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env=env,
                start_new_session=True,
            )
        except OSError:
            self._proc = None
            self._server_mode = False
            return False

        # Wait for ready marker or early exit (unknown --server).
        deadline = time.time() + 45.0
        lines: list[str] = []
        while time.time() < deadline:
            if self._proc.poll() is not None:
                self._proc = None
                self._server_mode = False
                return False
            line = self._proc.stdout.readline() if self._proc.stdout else ""
            if not line:
                time.sleep(0.05)
                continue
            lines.append(line.rstrip("\n"))
            if "AXONYX_READY" in line:
                self._server_mode = True
                return True
            if "detection num" in line or "VIPLite driver" in line:
                # Old demo without ready marker but still running — treat as ready.
                self._server_mode = True
                return True

        self.close()
        self._server_mode = False
        return False

    def infer_path(self, image_path: Path, *, timeout: float = 30.0) -> str:
        if not self._server_mode or self._proc is None or self._proc.poll() is not None:
            raise RuntimeError("NPU worker not running")
        if self._proc.stdin is None or self._proc.stdout is None:
            raise RuntimeError("NPU worker pipes missing")

        t0 = time.perf_counter()
        self._proc.stdin.write(f"INFER {image_path}\n")
        self._proc.stdin.flush()

        buf: list[str] = []
        deadline = time.time() + timeout
        while time.time() < deadline:
            line = self._proc.stdout.readline()
            if not line:
                if self._proc.poll() is not None:
                    raise RuntimeError("NPU worker exited during infer")
                continue
            s = line.rstrip("\n")
            if s == _END_MARKER:
                dt = (time.perf_counter() - t0) * 1000.0
                self._infer_count += 1
                self._total_ms += dt
                return "\n".join(buf)
            buf.append(s)

        raise TimeoutError(f"NPU infer timed out after {timeout}s")

    @property
    def avg_ms(self) -> float:
        return self._total_ms / self._infer_count if self._infer_count else 0.0

    def close(self) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.stdin and self._proc.poll() is None:
                self._proc.stdin.write("QUIT\n")
                self._proc.stdin.flush()
        except OSError:
            pass
        try:
            self._proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self._proc.kill()
        self._proc = None
        self._server_mode = False


def get_worker(nb_path: Path, demo_bin: Path, lib_dir: Path) -> NpuDemoWorker | None:
    global _WORKER
    with _LOCK:
        if _WORKER is not None:
            return _WORKER if _WORKER._server_mode else None
        w = NpuDemoWorker(nb_path, demo_bin, lib_dir)
        if w.start():
            _WORKER = w
            atexit.register(w.close)
            return w
        w.close()
        return None
