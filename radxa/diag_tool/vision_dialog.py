"""Vision / detection settings dialog for Cubie field bench."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from camera_config import (
    BACKEND_OPTIONS,
    CAMERA_CSI,
    CSI_CAPTURE_FPS_OPTIONS,
    CSI_CAPTURE_PRESETS,
    DEFAULT_VISION,
    IMGSZ_OPTIONS,
    NPU_VISION,
    stream_presets,
)


class VisionSettingsDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None,
        *,
        camera_source: str,
        vision: dict[str, int | float],
        backend: str = "npu",
    ) -> None:
        super().__init__(parent)
        self._camera_source = camera_source
        self._backend = backend.strip().lower()
        self.setWindowTitle("Vision settings")
        self.setMinimumWidth(380)

        root = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.backend_combo = QComboBox()
        for b in BACKEND_OPTIONS:
            self.backend_combo.addItem(b.upper(), b)
        self.backend_combo.setToolTip("npu = VIPLite .nb (fast). onnx/pt = CPU.")
        self.backend_combo.currentIndexChanged.connect(self._on_backend_changed)
        form.addRow("Backend", self.backend_combo)

        self.conf_spin = QDoubleSpinBox()
        self.conf_spin.setRange(0.05, 0.95)
        self.conf_spin.setSingleStep(0.05)
        self.conf_spin.setDecimals(2)
        self.conf_spin.setToolTip("Minimum YOLO score for a bird box (lower = more sensitive)")
        form.addRow("Confidence", self.conf_spin)

        self.imgsz_combo = QComboBox()
        for size in IMGSZ_OPTIONS:
            self.imgsz_combo.addItem(str(size), size)
        self.imgsz_combo.setToolTip(
            "YOLO letterbox size. 320 is faster on CPU; 640 is more accurate."
        )
        form.addRow("Model size (imgsz)", self.imgsz_combo)

        self.infer_spin = QSpinBox()
        self.infer_spin.setRange(1, 6)
        self.infer_spin.setToolTip("Run YOLO every N frames (higher = faster, less responsive)")
        form.addRow("Infer every N frames", self.infer_spin)

        self.frames_spin = QSpinBox()
        self.frames_spin.setRange(1, 10)
        self.frames_spin.setToolTip("Consecutive confirmed-moving frames before LoRa fire")
        form.addRow("Fire after frames", self.frames_spin)

        self.confirm_spin = QSpinBox()
        self.confirm_spin.setRange(1, 6)
        self.confirm_spin.setToolTip(
            "Moving frames before yellow check → green BIRD. Lower = faster confirm (more false fires)."
        )
        form.addRow("Confirm hits", self.confirm_spin)

        self.stream_combo = QComboBox()
        for label, w, h in stream_presets(camera_source):
            self.stream_combo.addItem(label, (w, h))
        self.stream_combo.setToolTip("MJPEG preview / stream resolution sent to the diag tool")
        form.addRow("Stream resolution", self.stream_combo)

        self.capture_combo = QComboBox()
        for label, w, h in CSI_CAPTURE_PRESETS:
            self.capture_combo.addItem(label, (w, h))
        self.capture_combo.setToolTip("CSI sensor capture resolution (ISP). 1080p is recommended.")
        form.addRow("CSI capture", self.capture_combo)
        self.capture_combo.setEnabled(camera_source == CAMERA_CSI)

        self.capture_fps_combo = QComboBox()
        for fps in CSI_CAPTURE_FPS_OPTIONS:
            self.capture_fps_combo.addItem(f"{fps} fps", fps)
        self.capture_fps_combo.setToolTip(
            "GStreamer framerate for IMX415 (CSI only). Higher = smoother motion mask;\n"
            "NPU infer rate is separate (watch HUD cap vs infer). Try 25 for Jetson-like capture."
        )
        form.addRow("Capture FPS", self.capture_fps_combo)
        self.capture_fps_combo.setEnabled(camera_source == CAMERA_CSI)

        root.addLayout(form)

        note = QLabel(
            "Yellow check = detected, not confirmed yet. Green BIRD = confirmed moving track.\n"
            "NPU: imgsz 640 fixed; conf 0.50 recommended (you can lower to 0.25).\n"
            "Capture FPS ≠ infer FPS — boxes update on infer frames only (infer every N).\n"
            "Fast crossing birds: set Confirm hits = 1–2, Fire after frames = 1."
        )
        note.setWordWrap(True)
        note.setObjectName("visionNote")
        root.addWidget(note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.set_values(vision, backend)

    def _on_backend_changed(self) -> None:
        backend = str(self.backend_combo.currentData() or "npu")
        is_npu = backend == "npu"
        idx = self.imgsz_combo.findData(640)
        if idx >= 0 and is_npu:
            self.imgsz_combo.setCurrentIndex(idx)
        self.imgsz_combo.setEnabled(not is_npu)
        if is_npu:
            self.infer_spin.setValue(int(NPU_VISION["infer_every"]))
        # conf is user-controlled — do not force 0.50 on NPU

    def set_values(self, vision: dict[str, int | float], backend: str = "npu") -> None:
        v = dict(DEFAULT_VISION)
        v.update(vision)
        idx_b = self.backend_combo.findData(backend.strip().lower())
        if idx_b >= 0:
            self.backend_combo.setCurrentIndex(idx_b)
        if backend == "npu":
            for k, val in NPU_VISION.items():
                if k not in vision:
                    v[k] = val
        self.conf_spin.setValue(float(v["conf"]))
        idx = self.imgsz_combo.findData(int(v["imgsz"]))
        self.imgsz_combo.setCurrentIndex(idx if idx >= 0 else self.imgsz_combo.count() - 1)
        self.infer_spin.setValue(int(v["infer_every"]))
        self.frames_spin.setValue(int(v["frames"]))
        self.confirm_spin.setValue(int(v.get("confirm_hits", 2)))
        self._select_resolution_combo(
            self.stream_combo, int(v["stream_width"]), int(v["stream_height"])
        )
        self._select_resolution_combo(
            self.capture_combo, int(v["capture_width"]), int(v["capture_height"])
        )
        fps = int(v.get("capture_fps", 15))
        idx_fps = self.capture_fps_combo.findData(fps)
        if idx_fps >= 0:
            self.capture_fps_combo.setCurrentIndex(idx_fps)
        else:
            self.capture_fps_combo.addItem(f"{fps} fps", fps)
            self.capture_fps_combo.setCurrentIndex(self.capture_fps_combo.count() - 1)
        self._on_backend_changed()

    @staticmethod
    def _select_resolution_combo(combo: QComboBox, width: int, height: int) -> None:
        idx = combo.findData((width, height))
        if idx >= 0:
            combo.setCurrentIndex(idx)
        else:
            combo.addItem(f"{width}×{height}", (width, height))
            combo.setCurrentIndex(combo.count() - 1)

    def values(self) -> dict[str, int | float]:
        sw, sh = self.stream_combo.currentData()
        cw, ch = self.capture_combo.currentData()
        return {
            "conf": round(self.conf_spin.value(), 2),
            "imgsz": int(self.imgsz_combo.currentData()),
            "infer_every": self.infer_spin.value(),
            "frames": self.frames_spin.value(),
            "confirm_hits": self.confirm_spin.value(),
            "stream_width": int(sw),
            "stream_height": int(sh),
            "capture_width": int(cw),
            "capture_height": int(ch),
            "capture_fps": int(self.capture_fps_combo.currentData()),
        }

    def backend(self) -> str:
        return str(self.backend_combo.currentData() or "npu")
