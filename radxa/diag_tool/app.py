#!/usr/bin/env python3
"""Axonyx Cubie field bench — live stream, gun params, arm/fire (Luckfox-style UI).

Requires thunder_server.py running on the Cubie at port 8080.

  py -3 radxa/diag_tool/app.py
  radxa/diag_tool/run_diag_tool.bat
"""
from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from camera_config import (
    CAMERA_CSI,
    CAMERA_LABELS,
    CAMERA_USB,
    DEFAULT_CUBIE_HOST,
    device_options,
    load_prefs,
    save_prefs,
    vision_summary,
)
from cubie_ssh import (
    DEFAULT_PASSWORD,
    DEFAULT_USER,
    CubieSSH,
    format_connect_error,
    log_connect,
    probe_http,
    resolve_cubie_host,
)
from vision_dialog import VisionSettingsDialog
from mjpeg_viewer import MjpegStreamWidget
from theme import APP_STYLE
from thunder_client import DEFAULT_PAIRING_CODE, ThunderClient

GUN_PARAM_FIELDS = [
    ("pf", "Purge (ms)", "CO₂ flush before gas"),
    ("gf", "Gas pulse (ms)", "Valve ON per pulse"),
    ("gp", "Gas pulses", "Pulse count"),
    ("gg", "Pulse gap (ms)", "Between gas pulses"),
    ("sd", "Settle (ms)", "Wait before spark"),
    ("sk", "Spark (ms)", "Spark ON time"),
    ("sr", "Spark retries", "Ignition attempts"),
    ("sg", "Spark gap (ms)", "Between retries"),
    ("ex", "Exhaust (ms)", "Pump after spark"),
    ("cd", "Cooldown (ms)", "Min between auto-fires"),
]

DEFAULT_GUN_ID = "GN-00000001"  # matches GUN_ID_HASH=0x00000001 in stock firmware

GUN_PAIRING_HELP = (
    "Pair the Makerfabs gun with the Cubie vision node:\n\n"
    "1. Power the gun (12V bench supply). Open Serial Monitor @ 115200.\n"
    "2. On boot you should see:  GUN ID (pair as): GN-00000001\n"
    "   (hash=0x1 is the same as GN-00000001)\n"
    "3. Click Connect in the diag tool.\n"
    "4. Gun / Fire tab → Quick pair GN-00000001 (or Pair by ID).\n"
    "5. Save params → Test FIRE (gun in LoRa range).\n\n"
    "Discover guns needs LoRa HELLO beacons (coming soon). "
    "Use Pair by ID for now."
)

DEFAULT_GUN_PARAMS = {
    "pf": 15000,
    "gf": 350,
    "gp": 6,
    "gg": 100,
    "sd": 0,
    "sk": 500,
    "sr": 3,
    "sg": 300,
    "ex": 15000,
    "cd": 5000,
}


class BackgroundTask(QThread):
    def __init__(self, work: Callable[[], None], parent=None) -> None:
        super().__init__(parent)
        self._work = work
        self.error: BaseException | None = None

    def run(self) -> None:
        try:
            self._work()
        except BaseException as exc:
            self.error = exc


class CubieDiagWindow(QMainWindow):
    _main_task = pyqtSignal(object)

    def __init__(self) -> None:
        super().__init__()
        self._main_task.connect(lambda fn: fn())
        self.setWindowTitle("Axonyx Cubie Field Bench")
        self.resize(1180, 780)
        self.setMinimumSize(960, 640)
        self.client = ThunderClient()
        self.gun_fields: dict[str, QLineEdit] = {}
        self._guns: list[dict] = []
        self._active_task: BackgroundTask | None = None
        self._ui_connected = False
        self._sync_armed_from_server = True
        prefs = load_prefs()
        self._camera_source = prefs["camera_source"]
        self._camera_device = prefs["camera_device"]
        self._vision = prefs["vision"]
        self._backend = prefs.get("backend", "npu")
        self._saved_host = prefs.get("host", DEFAULT_CUBIE_HOST)
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._refresh_status_quiet)
        self._build_ui()
        self._set_status("Ready — click Connect (prefer Host 192.168.137.64; Windows .local is unreliable)")

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_tabs())
        self.stream_panel = MjpegStreamWidget()
        self.stream_panel.setObjectName("streamPanel")
        self.stream_panel.setMinimumWidth(380)
        splitter.addWidget(self.stream_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([700, 420])
        root.addWidget(splitter, stretch=1)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self._set_status("Ready — Connect starts thunder_server on Cubie if needed")

    def _build_header(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("headerBar")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(16, 8, 16, 8)
        outer.setSpacing(6)

        row1 = QHBoxLayout()
        brand = QLabel("Axonyx Cubie Field Bench")
        brand.setObjectName("brandTitle")
        row1.addWidget(brand)
        row1.addSpacing(16)

        row1.addWidget(QLabel("Host"))
        self.host_input = QLineEdit(self._saved_host)
        self.host_input.setFixedWidth(200)
        self.host_input.setPlaceholderText("192.168.137.64")
        row1.addWidget(self.host_input)

        find_btn = QPushButton("Find")
        find_btn.setToolTip(
            "Auto-detect Cubie. Prefers USB Ethernet IPv4 192.168.137.64; "
            "Windows mDNS (.local) is tried last."
        )
        find_btn.clicked.connect(self._find_cubie)
        row1.addWidget(find_btn)

        row1.addWidget(QLabel("Pairing"))
        self.pair_input = QLineEdit(DEFAULT_PAIRING_CODE)
        self.pair_input.setFixedWidth(100)
        row1.addWidget(self.pair_input)

        connect_btn = QPushButton("Connect")
        connect_btn.setObjectName("primaryBtn")
        connect_btn.clicked.connect(self._connect)
        row1.addWidget(connect_btn)

        reconnect_btn = QPushButton("Reconnect")
        reconnect_btn.clicked.connect(self._reconnect)
        row1.addWidget(reconnect_btn)

        self.conn_badge = QLabel("● Disconnected")
        self.conn_badge.setObjectName("connBadge")
        self.conn_badge.setProperty("connected", False)
        row1.addWidget(self.conn_badge)
        row1.addStretch()
        outer.addLayout(row1)

        row2 = QHBoxLayout()
        self.auto_start = QCheckBox("Auto-start thunder_server on Cubie (SSH)")
        self.auto_start.setChecked(True)
        row2.addWidget(self.auto_start)
        row2.addWidget(QLabel("SSH user"))
        self.ssh_user = QLineEdit(DEFAULT_USER)
        self.ssh_user.setFixedWidth(70)
        row2.addWidget(self.ssh_user)
        row2.addWidget(QLabel("pass"))
        self.ssh_pass = QLineEdit(DEFAULT_PASSWORD)
        self.ssh_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.ssh_pass.setFixedWidth(70)
        row2.addWidget(self.ssh_pass)
        pair_help = QPushButton("How to pair gun")
        pair_help.clicked.connect(self._show_pairing_help)
        row2.addWidget(pair_help)
        row2.addStretch()
        outer.addLayout(row2)

        row3 = QHBoxLayout()
        row3.addWidget(QLabel("Camera"))
        self.camera_combo = QComboBox()
        for key, label in CAMERA_LABELS.items():
            self.camera_combo.addItem(label, key)
        self.camera_combo.setFixedWidth(120)
        self.camera_combo.currentIndexChanged.connect(self._on_camera_type_changed)
        row3.addWidget(self.camera_combo)

        row3.addWidget(QLabel("Device"))
        self.device_combo = QComboBox()
        self.device_combo.setEditable(True)
        self.device_combo.setFixedWidth(130)
        self.device_combo.setToolTip(
            "CSI IMX415: auto picks /dev/video5 (built-in camera).\n"
            "USB UVC: auto picks the USB webcam (/dev/video0 or video1)."
        )
        row3.addWidget(self.device_combo)

        apply_cam = QPushButton("Apply camera")
        apply_cam.setToolTip("Restart thunder_server on Cubie with selected camera")
        apply_cam.clicked.connect(self._apply_camera)
        row3.addWidget(apply_cam)

        vision_btn = QPushButton("Vision…")
        vision_btn.setToolTip("Model confidence, resolution, and inference cadence")
        vision_btn.clicked.connect(self._open_vision_dialog)
        row3.addWidget(vision_btn)

        flash_btn = QPushButton("Flash to Cubie")
        flash_btn.setObjectName("primaryBtn")
        flash_btn.setToolTip(
            "Save vision + camera + ARMED state for boot.\n"
            "Paired guns/params already live in ~/.axonyx/guns.json on the Cubie."
        )
        flash_btn.clicked.connect(self._flash_to_cubie)
        row3.addWidget(flash_btn)

        self._set_camera_controls(self._camera_source, self._camera_device)
        row3.addStretch()
        outer.addLayout(row3)
        return bar

    def _set_camera_controls(self, source: str, device: str) -> None:
        self.camera_combo.blockSignals(True)
        idx = self.camera_combo.findData(source)
        self.camera_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.camera_combo.blockSignals(False)

        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        for opt in device_options(source):
            self.device_combo.addItem(opt)
        dev_idx = self.device_combo.findText(device)
        if dev_idx >= 0:
            self.device_combo.setCurrentIndex(dev_idx)
        else:
            self.device_combo.setEditText(device)
        self.device_combo.blockSignals(False)

    def _current_camera(self) -> tuple[str, str]:
        source = str(self.camera_combo.currentData() or CAMERA_USB)
        device = self.device_combo.currentText().strip()
        return source, device

    def _persist_host(self, host: str) -> None:
        self._saved_host = host.strip() or DEFAULT_CUBIE_HOST
        save_prefs(host=self._saved_host)

    def _persist_camera_prefs(self) -> None:
        source, device = self._current_camera()
        self._camera_source = source
        self._camera_device = device
        save_prefs(camera_source=source, camera_device=device, vision=self._vision, backend=self._backend)

    def _persist_vision_prefs(self) -> None:
        save_prefs(vision=self._vision, backend=self._backend)

    def _open_vision_dialog(self) -> None:
        source, _ = self._current_camera()
        dlg = VisionSettingsDialog(
            self, camera_source=source, vision=self._vision, backend=self._backend
        )
        if dlg.exec() != dlg.DialogCode.Accepted:
            return
        self._vision = dlg.values()
        self._backend = dlg.backend()
        self._persist_vision_prefs()
        if not self._ui_connected:
            QMessageBox.information(
                self,
                "Vision settings saved",
                f"Saved locally:\n  {vision_summary(self._vision)}\n\n"
                "Connect or Apply camera to push settings to the Cubie.",
            )
            return
        self._restart_thunder(
            title="Apply vision settings",
            prompt=(
                f"Restart thunder_server with:\n\n"
                f"  {vision_summary(self._vision)}\n\n"
                "Stream will pause ~15–30s while the server restarts."
            ),
            status_prefix="Restarting server — vision",
        )

    def _flash_to_cubie(self) -> None:
        source, device = self._current_camera()
        cam = CAMERA_LABELS.get(source, source)
        armed = self.armed_check.isChecked()
        gun_n = len(self._guns)
        summary = (
            f"Camera: {cam} / {device}\n"
            f"Backend: {self._backend}\n"
            f"Vision: {vision_summary(self._vision)}\n"
            f"ARMED on boot: {'Yes' if armed else 'No'}\n"
            f"Paired guns on Cubie: {gun_n}\n\n"
            "This installs a systemd service so thunder_server starts "
            "automatically on every power-on.\n\n"
            "Gun IDs and fire params are already stored in "
            "~/.axonyx/guns.json when you Save to Cubie.\n\n"
            "Flash now?"
        )
        if QMessageBox.question(self, "Flash to Cubie", summary) != QMessageBox.StandardButton.Yes:
            return

        host = self.host_input.text().strip()
        config = {
            "camera_source": source,
            "camera_device": device,
            "backend": self._backend,
            "vision": dict(self._vision),
            "armed_on_boot": armed,
            "pairing_code": self.pair_input.text().strip().upper(),
        }
        self._persist_camera_prefs()

        def work() -> None:
            resolved = resolve_cubie_host(host)
            ssh = CubieSSH(resolved, self.ssh_user.text(), self.ssh_pass.text())
            ssh.connect()
            msg = ssh.flash_field_config(config)
            ssh.close()

            def ui() -> None:
                self.host_input.setText(resolved)
                self._persist_host(resolved)
                self.auto_start.setChecked(False)
                self.auto_start.setToolTip(
                    "Disabled after flash — boot service axonyx-thunder handles startup"
                )
                QMessageBox.information(
                    self,
                    "Flashed",
                    f"{msg}\n\n"
                    "Power-cycle test: unplug Cubie power, plug back in, "
                    "wait ~2 min for NPU warmup.\n"
                    "No diag tool needed for normal operation.",
                )
                self._set_status("Flashed — auto-start on boot enabled")

            self._main_task.emit(ui)

        self._set_status("Flashing field config to Cubie…")
        self._run_async(work)

    def _find_cubie(self) -> None:
        requested = self.host_input.text().strip()

        def work() -> None:
            host = resolve_cubie_host(requested)

            def ui() -> None:
                self.host_input.setText(host)
                self._persist_host(host)
                self._set_status(f"Found Cubie at {host} — click Connect")

            self._main_task.emit(ui)

        self._set_status("Searching for Cubie…")
        self._run_async(work)

    def _restart_thunder(self, *, title: str, prompt: str, status_prefix: str) -> None:
        requested = self.host_input.text().strip()
        source, device = self._current_camera()
        label = CAMERA_LABELS.get(source, source)

        def work() -> None:
            host = resolve_cubie_host(requested)
            ssh = CubieSSH(host, self.ssh_user.text(), self.ssh_pass.text())
            ssh.connect()
            msg = ssh.restart_thunder_server(
                source, device, self._vision, backend=self._backend
            )
            ssh.close()
            code = self.pair_input.text().strip()
            self.client.host = host
            self.client.connect(code, force_pair=True)

            def ui() -> None:
                self.host_input.setText(host)
                self._persist_host(host)
                if self._ui_connected:
                    self.stream_panel.start(self.client.stream_url(1))
                    self._refresh_all()
                self._set_status(f"{status_prefix} — {label} {device} ({msg})")

            self._main_task.emit(ui)

        if QMessageBox.question(self, title, prompt) != QMessageBox.StandardButton.Yes:
            return

        self._set_status(f"{status_prefix}…")
        self._run_async(work)

    def _on_camera_type_changed(self) -> None:
        source = str(self.camera_combo.currentData() or CAMERA_USB)
        if source == CAMERA_CSI:
            self.device_combo.setToolTip(
                "CSI IMX415 nodes: auto → /dev/video5 (normal).\n"
                "video1/4/5 are ISP nodes — not USB."
            )
        else:
            self.device_combo.setToolTip(
                "USB webcam nodes: auto, /dev/video0, /dev/video1.\n"
                "Unplug USB camera and use CSI IMX415 if no USB cam."
            )
        options = device_options(source)
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        for opt in options:
            self.device_combo.addItem(opt)
        self.device_combo.setCurrentIndex(0)
        self.device_combo.blockSignals(False)
        self._persist_camera_prefs()

    def _build_tabs(self) -> QTabWidget:
        tabs = QTabWidget()

        status_tab = QWidget()
        sl = QVBoxLayout(status_tab)
        self.status_text = QPlainTextEdit()
        self.status_text.setReadOnly(True)
        self.status_text.setFont(QFont("Consolas", 10))
        sl.addWidget(self.status_text)

        self.armed_check = QCheckBox("ARMED (auto-fire on bird detect) — applies immediately")
        self.armed_check.toggled.connect(self._on_armed_toggled)
        sl.addWidget(self.armed_check)

        self.auto_status = QCheckBox("Auto-refresh status (2s)")
        self.auto_status.setChecked(True)
        self.auto_status.toggled.connect(self._toggle_auto_status)
        sl.addWidget(self.auto_status)

        row = QHBoxLayout()
        for label, slot, danger in [
            ("Refresh", self._refresh_status, False),
            ("Apply ARM", self._apply_arm, False),
            ("Test FIRE", self._test_fire, True),
            ("STOP all", self._stop_gun, True),
            ("Discover guns", self._discover_guns, False),
        ]:
            btn = QPushButton(label)
            if label == "Test FIRE":
                btn.setObjectName("dangerBtn")
            elif label == "STOP all":
                btn.setObjectName("primaryBtn")
            btn.clicked.connect(slot)
            row.addWidget(btn)
        row.addStretch()
        sl.addLayout(row)
        tabs.addTab(status_tab, "Status")

        gun_tab = QWidget()
        gl = QVBoxLayout(gun_tab)
        gun_top = QHBoxLayout()
        gun_top.addWidget(QLabel("Gun"))
        self.gun_combo = QComboBox()
        self.gun_combo.currentIndexChanged.connect(self._on_gun_selected)
        gun_top.addWidget(self.gun_combo, stretch=1)
        pair_btn = QPushButton("Pair by ID")
        pair_btn.clicked.connect(self._pair_gun_manual)
        gun_top.addWidget(pair_btn)
        quick_pair = QPushButton(f"Quick pair {DEFAULT_GUN_ID}")
        quick_pair.clicked.connect(lambda: self._pair_gun_id(DEFAULT_GUN_ID))
        gun_top.addWidget(quick_pair)
        gl.addLayout(gun_top)
        gl.addWidget(self._build_form(GUN_PARAM_FIELDS, self.gun_fields))
        gun_btns = QHBoxLayout()
        reload = QPushButton("Reload")
        reload.clicked.connect(self._load_gun_params)
        defaults = QPushButton("Bench defaults")
        defaults.clicked.connect(self._load_default_params)
        save = QPushButton("Save to Cubie")
        save.setObjectName("primaryBtn")
        save.clicked.connect(self._save_gun_params)
        gun_btns.addWidget(reload)
        gun_btns.addWidget(defaults)
        gun_btns.addWidget(save)
        gun_btns.addStretch()
        gl.addLayout(gun_btns)
        tabs.addTab(gun_tab, "Gun / Fire")

        log_tab = QWidget()
        ll = QVBoxLayout(log_tab)
        log_row = QHBoxLayout()
        refresh_log = QPushButton("Refresh events")
        refresh_log.clicked.connect(self._refresh_events)
        log_row.addWidget(refresh_log)
        self.auto_events = QCheckBox("Auto-refresh events")
        log_row.addWidget(self.auto_events)
        log_row.addStretch()
        ll.addLayout(log_row)
        self.log_text = QPlainTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 9))
        ll.addWidget(self.log_text)
        tabs.addTab(log_tab, "Events")

        return tabs

    def _build_form(self, fields, field_map):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        form = QFormLayout(inner)
        form.setSpacing(10)
        for key, label, hint in fields:
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            entry = QLineEdit()
            entry.setFixedWidth(100)
            field_map[key] = entry
            rl.addWidget(entry)
            hint_lbl = QLabel(hint)
            hint_lbl.setObjectName("hintLabel")
            rl.addWidget(hint_lbl)
            key_lbl = QLabel(key)
            key_lbl.setObjectName("keyLabel")
            rl.addWidget(key_lbl)
            rl.addStretch()
            form.addRow(label, row)
        scroll.setWidget(inner)
        return scroll

    def _set_status(self, msg: str) -> None:
        self.status_bar.showMessage(msg)

    def _set_connected(self, ok: bool) -> None:
        self._ui_connected = ok
        self.conn_badge.setProperty("connected", ok)
        if ok:
            self.conn_badge.setText(f"● Connected ({self.client.host})")
            if self.auto_status.isChecked():
                self._status_timer.start(2000)
        else:
            self.conn_badge.setText("● Disconnected")
            self._status_timer.stop()
        self.conn_badge.style().unpolish(self.conn_badge)
        self.conn_badge.style().polish(self.conn_badge)

    def _toggle_auto_status(self, on: bool) -> None:
        if on and self._ui_connected:
            self._status_timer.start(2000)
        else:
            self._status_timer.stop()

    def _run_async(self, work: Callable[[], None], on_error: bool = True) -> None:
        if self._active_task and self._active_task.isRunning():
            return

        def wrapped() -> None:
            work()

        task = BackgroundTask(wrapped, self)
        self._active_task = task

        def finished() -> None:
            if task.error and on_error:
                err = task.error
                msg = format_connect_error(err, self.host_input.text().strip())
                if msg == str(err):
                    msg = str(err)
                log_connect(f"error: {err}")
                QMessageBox.warning(self, "Error", msg)
                if "running on the Cubie" in str(err) or "Timed out" in msg:
                    self._mark_disconnected()
            self._active_task = None

        task.finished.connect(finished)
        task.start()

    def _mark_disconnected(self) -> None:
        self.stream_panel.stop()
        self._set_connected(False)

    def _show_pairing_help(self) -> None:
        QMessageBox.information(self, "Pair gun", GUN_PAIRING_HELP)

    def _connect(self) -> None:
        requested = self.host_input.text().strip()
        code = self.pair_input.text().strip()
        auto_start = self.auto_start.isChecked()
        source, device = self._current_camera()
        self._persist_camera_prefs()

        def work() -> None:
            log_connect(f"connect requested={requested!r} auto_start={auto_start}")
            host = resolve_cubie_host(requested)
            boot_msg = ""
            if auto_start:
                ssh = CubieSSH(host, self.ssh_user.text(), self.ssh_pass.text())

                def ssh_status(msg: str) -> None:
                    self._main_task.emit(lambda m=msg: self._set_status(m))

                ssh_status("SSH to Cubie…")
                ssh.connect()
                usb_msg = ssh.ensure_usb_ipv4()
                if usb_msg and "192.168.137.64" in usb_msg:
                    host = "192.168.137.64"
                    log_connect(f"using restored IPv4 host={host}")
                if probe_http(host):
                    boot_msg = (
                        f"thunder_server already running ({self._backend}) "
                        "— use Apply camera to restart"
                    )
                else:
                    ssh_status(
                        "Starting thunder_server on Cubie "
                        "(CSI + NPU warmup may take up to 2 min)…"
                    )
                    boot_msg = ssh.ensure_thunder_server(
                        source=source,
                        device=device,
                        vision=self._vision,
                        backend=self._backend,
                    )
                try:
                    ssh.close()
                except Exception:
                    pass

            self._main_task.emit(lambda: self._set_status("Pairing with vision API…"))
            self.client = ThunderClient(host)
            info = self.client.connect(code)

            def ui() -> None:
                self.host_input.setText(host)
                self._persist_host(host)
                self._set_connected(True)
                self.stream_panel.start(self.client.stream_url(1))
                extra = f" — {boot_msg}" if boot_msg else ""
                cam = CAMERA_LABELS.get(source, source)
                self._set_status(
                    f"Vision {info.get('vision_id', '')} — {cam} {device}{extra}"
                )
                self._refresh_all()

            self._main_task.emit(ui)

        self._set_status("Connecting…")
        self._run_async(work)

    def _apply_camera(self) -> None:
        source, device = self._current_camera()
        self._persist_camera_prefs()
        label = CAMERA_LABELS.get(source, source)
        self._restart_thunder(
            title="Apply camera",
            prompt=(
                f"Restart thunder_server on Cubie with:\n\n"
                f"  {label}\n  {device}\n  {vision_summary(self._vision)}\n\n"
                "Stream will pause ~15–30s while the server restarts."
            ),
            status_prefix="Camera switched",
        )

    def _reconnect(self) -> None:
        self.stream_panel.stop()
        self._connect()

    def _refresh_all(self) -> None:
        self._refresh_status()
        self._refresh_guns()
        self._refresh_events()

    def _refresh_status_quiet(self) -> None:
        if not self._ui_connected:
            return
        self._refresh_status(quiet=True)

    def _refresh_status(self, quiet: bool = False) -> None:
        def work() -> None:
            st = self.client.status()

            def ui() -> None:
                lines = [
                    f"Vision: {self.client.vision_id}",
                    f"Backend: {self._backend} @ {self.client.host}:8080",
                    f"Camera: {CAMERA_LABELS.get(self._camera_source, self._camera_source)} "
                    f"({self._camera_device})",
                    f"Vision: {vision_summary(self._vision)}",
                    f"Armed: {st.get('armed')}",
                    f"FPS: {st.get('fps')}",
                    f"Detections: {st.get('detections')}",
                    f"Camera OK: {st.get('camera_ok')}",
                    f"Cooldown OK: {st.get('cooldown_ok')}",
                    f"Last fire age (s): {st.get('last_fire_age_sec')}",
                ]
                self.status_text.setPlainText("\n".join(lines))
                if self._sync_armed_from_server:
                    self.armed_check.blockSignals(True)
                    self.armed_check.setChecked(bool(st.get("armed")))
                    self.armed_check.blockSignals(False)

            self._main_task.emit(ui)

        self._run_async(work, on_error=not quiet)

    def _refresh_guns(self) -> None:
        def work() -> None:
            guns = self.client.list_guns()

            def ui() -> None:
                self._guns = guns
                self.gun_combo.blockSignals(True)
                self.gun_combo.clear()
                for g in guns:
                    rssi = g.get("rssi", "?")
                    self.gun_combo.addItem(
                        f"{g['id']}  slot {g.get('slot')}  RSSI {rssi}",
                        g["id"],
                    )
                self.gun_combo.blockSignals(False)
                self._load_gun_params()

            self._main_task.emit(ui)

        self._run_async(work)

    def _on_gun_selected(self) -> None:
        self._load_gun_params()

    def _load_gun_params(self) -> None:
        gun_id = self.gun_combo.currentData()
        gun = next((g for g in self._guns if g.get("id") == gun_id), None)
        params = (gun or {}).get("params") or {}
        if not params and not gun:
            params = DEFAULT_GUN_PARAMS
        for key, entry in self.gun_fields.items():
            entry.setText(str(params.get(key, DEFAULT_GUN_PARAMS.get(key, ""))))

    def _load_default_params(self) -> None:
        for key, entry in self.gun_fields.items():
            entry.setText(str(DEFAULT_GUN_PARAMS.get(key, "")))

    def _save_gun_params(self) -> None:
        gun_id = self.gun_combo.currentData()
        if not gun_id:
            QMessageBox.information(
                self, "Gun", "No gun paired — use Discover guns or Pair by ID."
            )
            return
        try:
            params = {k: int(v.text()) for k, v in self.gun_fields.items() if v.text().strip()}
        except ValueError:
            QMessageBox.warning(self, "Gun", "All params must be integers.")
            return

        def work() -> None:
            self.client.save_gun_params(str(gun_id), params)

            def ui() -> None:
                self._set_status(f"Saved params for {gun_id}")
                self._refresh_guns()
                self._refresh_events()

            self._main_task.emit(ui)

        self._run_async(work)

    def _on_armed_toggled(self, _checked: bool) -> None:
        if not self._ui_connected or not self._sync_armed_from_server:
            return
        self._apply_arm()

    def _apply_arm(self) -> None:
        if not self._ui_connected:
            return
        armed = self.armed_check.isChecked()
        self._sync_armed_from_server = False

        def work() -> None:
            self.client.set_armed(armed)

            def ui() -> None:
                self._sync_armed_from_server = True
                self._set_status("ARMED — auto-fire ON" if armed else "DISARMED — safe mode")
                self._refresh_status()

            self._main_task.emit(ui)

        if self._active_task and self._active_task.isRunning():
            return
        task = BackgroundTask(work, self)

        def finished() -> None:
            if task.error:
                self._sync_armed_from_server = True
                self.armed_check.blockSignals(True)
                self.armed_check.setChecked(not armed)
                self.armed_check.blockSignals(False)
                QMessageBox.warning(self, "ARM", str(task.error))
            self._active_task = None

        task.finished.connect(finished)
        self._active_task = task
        task.start()

    def _test_fire(self) -> None:
        if not self._ui_connected:
            QMessageBox.information(self, "Fire", "Click Connect first (top bar).")
            return
        gun_id = self.gun_combo.currentData()
        if not gun_id:
            QMessageBox.information(
                self,
                "Fire",
                "No gun paired yet.\n\n"
                "Gun / Fire tab → Pair by ID (see serial hash on gun)\n"
                "or Quick pair GN-00000001 for stock firmware.",
            )
            return
        if QMessageBox.question(self, "Test fire", f"Fire {gun_id}?") != QMessageBox.StandardButton.Yes:
            return

        def work() -> None:
            msg = self.client.test_fire(str(gun_id))

            def ui() -> None:
                self._set_status(msg)
                self._refresh_events()

            self._main_task.emit(ui)

        self._run_async(work)

    def _stop_gun(self) -> None:
        def work() -> None:
            self.client.stop()

            def ui() -> None:
                self._set_status("STOP sent to all guns")
                self._refresh_status()
                self._refresh_events()

            self._main_task.emit(ui)

        self._run_async(work)

    def _discover_guns(self) -> None:
        def work() -> None:
            found = self.client.discovered_guns()
            if not found:
                self._main_task.emit(
                    lambda: QMessageBox.information(
                        self,
                        "Discover",
                        "No guns heard on LoRa.\nEnsure gun is powered and in range.",
                    )
                )
                return

            def ui() -> None:
                labels = [
                    f"{g['id']}  RSSI {g.get('rssi')}  seen {g.get('last_seen_sec')}s ago"
                    for g in found
                ]
                choice, ok = QInputDialog.getItem(
                    self, "Pair gun", "Select discovered gun:", labels, 0, False
                )
                if not ok:
                    return
                idx = labels.index(choice)
                gun_id = str(found[idx]["id"])
                self._pair_gun_id(gun_id)

            self._main_task.emit(ui)

        self._run_async(work)

    def _pair_gun_manual(self) -> None:
        if not self._ui_connected:
            QMessageBox.information(self, "Pair gun", "Click Connect first (top bar).")
            return
        gun_id, ok = QInputDialog.getText(
            self,
            "Pair gun",
            "Gun ID from serial (hash=0x........ → GN-........):",
            text=DEFAULT_GUN_ID,
        )
        if ok and gun_id.strip():
            self._pair_gun_id(gun_id.strip().upper())

    def _pair_gun_id(self, gun_id: str) -> None:
        if not self._ui_connected:
            QMessageBox.information(self, "Pair gun", "Click Connect first (top bar).")
            return

        def work() -> None:
            self.client.pair_gun(gun_id)

            def ui() -> None:
                self._set_status(f"Paired {gun_id}")
                self._refresh_guns()
                self._refresh_events()

            self._main_task.emit(ui)

        self._run_async(work)

    def _refresh_events(self) -> None:
        def work() -> None:
            lines = self.client.events()

            def ui() -> None:
                self.log_text.setPlainText("\n".join(lines) if lines else "(no events)")

            self._main_task.emit(ui)

        self._run_async(work, on_error=False)

    def closeEvent(self, event) -> None:
        self._status_timer.stop()
        self.stream_panel.stop()
        super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyleSheet(APP_STYLE)
    win = CubieDiagWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
