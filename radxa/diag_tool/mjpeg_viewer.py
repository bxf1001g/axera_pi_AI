"""Embedded MJPEG viewer for Cubie thunder_server stream."""
from __future__ import annotations

import threading
import time
import urllib.error
import urllib.request

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

_JPEG_SOI = b"\xff\xd8"
_JPEG_EOI = b"\xff\xd9"


def _iter_jpeg_frames(read_fn, stop: threading.Event):
    buffer = b""
    while not stop.is_set():
        chunk = read_fn(8192)
        if not chunk:
            return
        buffer += chunk
        while True:
            start = buffer.find(_JPEG_SOI)
            if start == -1:
                if len(buffer) > 1_048_576:
                    buffer = buffer[-4096:]
                break
            end = buffer.find(_JPEG_EOI, start + 2)
            if end == -1:
                if start > 0:
                    buffer = buffer[start:]
                break
            yield buffer[start : end + 2]
            buffer = buffer[end + 2 :]


class MjpegReader(QThread):
    frame_ready = pyqtSignal(QImage)
    status_changed = pyqtSignal(str)

    def __init__(self, url: str) -> None:
        super().__init__()
        self.url = url
        self._stop = threading.Event()
        self._response = None

    def stop(self) -> None:
        self._stop.set()
        if self._response is not None:
            try:
                self._response.close()
            except Exception:
                pass
            self._response = None

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                self.status_changed.emit("Connecting…")
                self._stream_loop()
            except Exception as exc:
                if not self._stop.is_set():
                    self.status_changed.emit(f"Reconnecting… ({exc})")
                    time.sleep(2)
            finally:
                self._response = None

    def _stream_loop(self) -> None:
        req = urllib.request.Request(
            self.url,
            headers={
                "User-Agent": "AxonyxCubieDiag/1.0",
                "Accept": "multipart/x-mixed-replace, image/jpeg, */*",
            },
        )
        response = urllib.request.urlopen(req, timeout=20)
        self._response = response
        try:
            self.status_changed.emit("Live")

            def read_chunk(size: int) -> bytes:
                if self._stop.is_set():
                    return b""
                return response.read(size)

            for jpg in _iter_jpeg_frames(read_chunk, self._stop):
                if self._stop.is_set():
                    break
                image = QImage.fromData(jpg)
                if not image.isNull():
                    self.frame_ready.emit(image)
        finally:
            response.close()


class MjpegStreamWidget(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._reader: MjpegReader | None = None
        self._stream_url = ""

        title = QLabel("Live camera")
        title.setObjectName("streamTitle")
        self._status = QLabel("Connect to Cubie to start stream")
        self._status.setObjectName("streamStatus")
        self._status.setWordWrap(True)
        self._view = QLabel("No signal")
        self._view.setObjectName("streamView")
        self._view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._view.setMinimumSize(360, 270)

        self._restart_btn = QPushButton("Restart stream")
        self._restart_btn.clicked.connect(self._restart_stream)
        self._open_btn = QPushButton("Open in browser")
        self._open_btn.clicked.connect(self._open_browser)
        btn_row = QHBoxLayout()
        btn_row.addWidget(self._restart_btn)
        btn_row.addWidget(self._open_btn)
        btn_row.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(title)
        layout.addWidget(self._status)
        layout.addWidget(self._view, stretch=1)
        layout.addLayout(btn_row)

    def start(self, stream_url: str) -> None:
        self.stop()
        self._stream_url = stream_url
        self._reader = MjpegReader(stream_url)
        self._reader.frame_ready.connect(self._on_frame)
        self._reader.status_changed.connect(self._status.setText)
        self._reader.start()

    def stop(self) -> None:
        if self._reader is not None:
            self._reader.stop()
            self._reader.wait(2500)
            self._reader = None
        self._view.setText("No signal")
        self._view.setPixmap(QPixmap())

    def _on_frame(self, image: QImage) -> None:
        self._view.setText("")
        pixmap = QPixmap.fromImage(image).scaled(
            self._view.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._view.setPixmap(pixmap)

    def _restart_stream(self) -> None:
        if self._stream_url:
            self.start(self._stream_url)

    def _open_browser(self) -> None:
        if not self._stream_url:
            return
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl(self._stream_url))
