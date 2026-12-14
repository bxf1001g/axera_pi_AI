"""TP-Link sweep: watch, short pan, watch again.

The phone picks 10, 20, or 30 seconds. That is how long the camera sits still.
The pan itself is a short step. Detection is held for the step and for two
seconds after it stops, and the motion tracks are cleared so the turn cannot
become a false bird. A confirmed bird keeps the camera on that stop until the
bird has been gone for a few seconds.

Runs inside thunder_server. Manual pan/tilt uses the same ONVIF session.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlparse

DWELL_CHOICES = (0, 10, 20, 30)
DEFAULT_DWELL_SEC = 20
SMALL_BIRDS_SENSITIVITY_CHOICES = ("low", "medium", "high")
DEFAULT_SMALL_BIRDS_SENSITIVITY = "medium"
# Minimum seconds between auto-fires when only small birds (class 2) are in frame.
SMALL_BIRDS_COOLDOWN_SEC = {
    "low": 10 * 60,
    "medium": 5 * 60,
    "high": 2 * 60,
}
SETTLE_SEC = 2.0
STEP_SEC = 0.8
STEP_SPEED = 0.22
BIRD_CLEAR_SEC = 3.0
MANUAL_PAUSE_SEC = 8.0

_CONFIG = Path.home() / ".axonyx" / "sweep.json"
log = logging.getLogger("camera_sweep")


class CameraSweep:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._move_lock = threading.Lock()
        self._dwell = DEFAULT_DWELL_SEC
        self._motion = True
        self._small_birds = False
        self._small_birds_sensitivity = DEFAULT_SMALL_BIRDS_SENSITIVITY
        self._state = "off"
        self._hold_until = 0.0
        self._was_held = False
        self._reset = False
        self._confirmed = 0
        self._clear_since: float | None = None
        self._manual_until = 0.0
        self._error = ""
        self._host = ""
        self._user = "admin"
        self._password = ""
        self._rtsp_url = ""
        self._onvif = None  # (opener, ptz_url, token)
        self._stop = False
        self._thread: threading.Thread | None = None
        self._load()

    def bind(self, rtsp_url: str) -> None:
        parsed = urlparse((rtsp_url or "").strip())
        host = parsed.hostname or ""
        user = unquote(parsed.username or "admin")
        password = unquote(parsed.password or "")
        with self._lock:
            self._host = host
            self._user = user or "admin"
            self._password = password
            self._rtsp_url = (rtsp_url or "").strip()
            self._onvif = None
            self._error = ""

    def _onvif_port_candidates(self) -> tuple[int, ...]:
        """Guess ONVIF HTTP port from the RTSP URL shape."""
        url = (self._rtsp_url or "").lower()
        if "streaming/channels" in url:
            # Hikvision DS-2DE… — device_service on :80
            return (80, 8000, 2020)
        if ":5543" in url or "/live/" in url:
            # CP-Z43Q-style
            return (8000, 80, 2020)
        # TP-Link VIGI default
        return (2020, 80, 8000)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop = False
        self._thread = threading.Thread(target=self._loop, name="camera-sweep", daemon=True)
        self._thread.start()

    def configure(
        self,
        dwell_sec: int,
        motion_track: bool | None = None,
        target_small_birds: bool | None = None,
        small_birds_sensitivity: str | None = None,
    ) -> dict:
        if dwell_sec not in DWELL_CHOICES:
            raise ValueError("dwell_sec must be 0, 10, 20, or 30")
        if small_birds_sensitivity is not None:
            level = str(small_birds_sensitivity).strip().lower()
            if level not in SMALL_BIRDS_SENSITIVITY_CHOICES:
                raise ValueError("small_birds_sensitivity must be low, medium, or high")
        else:
            level = None
        with self._lock:
            self._dwell = dwell_sec
            # Movement is how a detection is confirmed as a bird. The phone
            # no longer has a switch for it, and a stored false must not win.
            self._motion = True
            if target_small_birds is not None:
                self._small_birds = bool(target_small_birds)
            if level is not None:
                self._small_birds_sensitivity = level
            snap = self._snap_locked()
        self._save()
        return snap

    def manual(self, pan: float, tilt: float) -> None:
        pan = max(-1.0, min(1.0, float(pan)))
        tilt = max(-1.0, min(1.0, float(tilt)))
        with self._lock:
            self._manual_until = time.time() + MANUAL_PAUSE_SEC
            self._state = "manual"
        self._begin_turn(0.35 + SETTLE_SEC)
        threading.Thread(
            target=self._move,
            args=(pan, tilt, 0.35),
            name="camera-ptz",
            daemon=True,
        ).start()

    def note_birds(self, confirmed: int) -> None:
        with self._lock:
            self._confirmed = max(0, int(confirmed))

    def detection_held(self) -> bool:
        now = time.time()
        with self._lock:
            held = now < self._hold_until
            if self._was_held and not held:
                self._reset = True
            self._was_held = held
            return held

    def consume_reset(self) -> bool:
        with self._lock:
            reset = self._reset
            self._reset = False
            return reset

    def motion_enabled(self, fallback: bool) -> bool:
        """Always on. A still shape is not confirmed as a bird."""
        return True

    def small_birds_enabled(self) -> bool:
        """When true, class 2 unwanted_birds is a fire target as well as class 0."""
        with self._lock:
            return bool(self._small_birds)

    def small_birds_sensitivity(self) -> str:
        """low / medium / high — how often the gun may fire at small birds only."""
        with self._lock:
            return str(self._small_birds_sensitivity)

    def small_birds_cooldown_sec(self) -> float:
        """Minimum seconds between fires when the frame has only small birds."""
        with self._lock:
            return float(
                SMALL_BIRDS_COOLDOWN_SEC.get(
                    self._small_birds_sensitivity,
                    SMALL_BIRDS_COOLDOWN_SEC[DEFAULT_SMALL_BIRDS_SENSITIVITY],
                )
            )

    def has_camera(self) -> bool:
        return self._ready()

    def _snap_locked(self) -> dict:
        return {
            "dwell_sec": self._dwell,
            "motion_track": self._motion,
            "target_small_birds": bool(self._small_birds),
            "small_birds_sensitivity": str(self._small_birds_sensitivity),
            "state": self._state,
            "detection_held": time.time() < self._hold_until,
            "error": self._error or None,
        }

    def snapshot(self) -> dict:
        with self._lock:
            return self._snap_locked()

    def _begin_turn(self, seconds: float) -> None:
        with self._lock:
            self._hold_until = max(self._hold_until, time.time() + seconds)
            self._reset = True

    def _ready(self) -> bool:
        with self._lock:
            return bool(self._host and self._password)

    def _should_leave_watch(self) -> bool:
        now = time.time()
        with self._lock:
            if self._dwell not in (10, 20, 30):
                return True
            if self._confirmed > 0:
                return True
            if now < self._manual_until:
                return True
            return not self._host or not self._password

    def _loop(self) -> None:
        direction = 1
        steps_remaining = 2
        while not self._stop:
            time.sleep(0.25)
            with self._lock:
                dwell = self._dwell
            if dwell not in (10, 20, 30) or not self._ready():
                with self._lock:
                    if self._state != "manual":
                        self._state = "off"
                continue
            if time.time() < self._manual_until:
                with self._lock:
                    self._state = "manual"
                continue
            with self._lock:
                birds = self._confirmed
            if birds > 0:
                with self._lock:
                    self._state = "holding"
                    self._clear_since = None
                continue
            with self._lock:
                was_holding = self._state == "holding"
                clear_since = self._clear_since
            if was_holding:
                if clear_since is None:
                    with self._lock:
                        self._clear_since = time.time()
                    continue
                if time.time() - clear_since < BIRD_CLEAR_SEC:
                    continue
            with self._lock:
                self._state = "watching"
                self._clear_since = None
            end = time.time() + dwell
            left = False
            while time.time() < end:
                if self._should_leave_watch():
                    left = True
                    break
                time.sleep(0.2)
            if left:
                continue
            with self._lock:
                self._state = "turning"
            self._begin_turn(STEP_SEC + SETTLE_SEC)
            self._move(STEP_SPEED * direction, 0.0, STEP_SEC)
            self._begin_turn(SETTLE_SEC)
            steps_remaining -= 1
            if steps_remaining <= 0:
                direction *= -1
                steps_remaining = 4

    def _ensure_onvif(self):
        if self._onvif is not None:
            return self._onvif
        from vigi_ptz import _opener, discover

        with self._lock:
            host, user, password = self._host, self._user, self._password
            ports = self._onvif_port_candidates()
        last_err: BaseException | None = None
        for port in ports:
            try:
                opener = _opener(user, password, f"http://{host}:{port}/")
                _media, ptz, token = discover(host, port, user, password, opener)
                self._onvif = (opener, ptz, token, user, password)
                return self._onvif
            except (Exception, SystemExit) as exc:
                last_err = exc
        raise RuntimeError(
            f"ONVIF failed on {host} ports {ports}: {last_err}"
        ) from last_err

    def _is_hikvision(self) -> bool:
        return "streaming/channels" in (self._rtsp_url or "").lower()

    def _hikvision_isapi_put(self, pan_speed: int, tilt_speed: int) -> None:
        with self._lock:
            host, user, password = self._host, self._user, self._password
        url = f"http://{host}/ISAPI/PTZCtrl/channels/1/continuous"
        mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        mgr.add_password(None, f"http://{host}/", user, password)
        opener = urllib.request.build_opener(
            urllib.request.HTTPDigestAuthHandler(mgr),
            urllib.request.HTTPBasicAuthHandler(mgr),
        )
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            f"<PTZData><pan>{pan_speed}</pan><tilt>{tilt_speed}</tilt></PTZData>"
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/xml"},
            method="PUT",
        )
        with opener.open(req, timeout=4.0) as resp:
            resp.read(256)

    def _move_hikvision_isapi(self, pan: float, tilt: float, seconds: float) -> None:
        def _scale(val: float) -> int:
            if abs(val) < 0.02:
                return 0
            scaled = int(round(val * 60.0))
            if abs(scaled) < 15:
                scaled = 15 if val > 0 else -15
            return max(-100, min(100, scaled))

        pan_s = _scale(pan)
        tilt_s = _scale(tilt)
        self._hikvision_isapi_put(pan_s, tilt_s)
        try:
            time.sleep(max(0.1, seconds))
        finally:
            try:
                self._hikvision_isapi_put(0, 0)
            except Exception:
                pass

    def _move_onvif(self, pan: float, tilt: float, seconds: float) -> None:
        opener, ptz, token, user, password = self._ensure_onvif()
        from vigi_ptz import move, stop

        move(ptz, user, password, token, pan, tilt, opener)
        try:
            time.sleep(max(0.1, seconds))
        finally:
            try:
                stop(ptz, user, password, token, opener)
            except Exception:
                pass

    def _move(self, pan: float, tilt: float, seconds: float) -> None:
        with self._move_lock:
            # Hikvision cameras ship with ONVIF disabled by default, while
            # native ISAPI PTZ works out of the box with the camera password.
            methods = (
                (self._move_hikvision_isapi, self._move_onvif)
                if self._is_hikvision()
                else (self._move_onvif, self._move_hikvision_isapi)
            )
            last_exc: BaseException | None = None
            for fn in methods:
                try:
                    fn(pan, tilt, seconds)
                    with self._lock:
                        self._error = ""
                    return
                except (Exception, SystemExit) as exc:
                    last_exc = exc
                    if fn is self._move_onvif:
                        with self._lock:
                            self._onvif = None
            with self._lock:
                # The picture can be fine while pan/tilt is off. Keeping error
                # text made the phone say the camera was unplugged.
                self._error = ""
            log.warning("camera move failed: %s", last_exc)

    def _load(self) -> None:
        try:
            data = json.loads(_CONFIG.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        dwell = int(data.get("dwell_sec", DEFAULT_DWELL_SEC))
        if dwell not in DWELL_CHOICES:
            dwell = DEFAULT_DWELL_SEC
        stored_motion = bool(data.get("motion_track", True))
        sens = str(data.get("small_birds_sensitivity", DEFAULT_SMALL_BIRDS_SENSITIVITY)).strip().lower()
        if sens not in SMALL_BIRDS_SENSITIVITY_CHOICES:
            sens = DEFAULT_SMALL_BIRDS_SENSITIVITY
        with self._lock:
            self._dwell = dwell
            self._motion = True
            self._small_birds = bool(data.get("target_small_birds", False))
            self._small_birds_sensitivity = sens
        if not stored_motion:
            self._save()

    def _save(self) -> None:
        with self._lock:
            payload = {
                "dwell_sec": self._dwell,
                "motion_track": self._motion,
                "target_small_birds": bool(self._small_birds),
                "small_birds_sensitivity": str(self._small_birds_sensitivity),
            }
        try:
            _CONFIG.parent.mkdir(parents=True, exist_ok=True)
            _CONFIG.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass


SWEEP = CameraSweep()
