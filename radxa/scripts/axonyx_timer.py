#!/usr/bin/env python3
"""Fire the paired gun on the saved timer. Runs on the device, not the phone.

Uses the local Thunder API, so it shares the radio with bird detection.
Does not log the pairing code.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import timer_fire  # noqa: E402

API = "http://127.0.0.1:8080"
DEVICE_JSON = Path("/home/radxa/.axonyx/device.json")
TICK_SEC = 5

_token = ""


def _log(msg: str) -> None:
    print(f"axonyx-timer: {msg}", flush=True)


def _http(method: str, path: str, body: dict | None, auth: bool, timeout: float) -> tuple[int, dict]:
    headers = {"Accept": "application/json"}
    data = None
    if method == "POST":
        data = json.dumps(body or {}).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if auth and _token:
        headers["Authorization"] = f"Bearer {_token}"
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            code = resp.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        code = exc.code
    except urllib.error.URLError:
        return 0, {"error": "local_api_down"}
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        parsed = {}
    if not isinstance(parsed, dict):
        parsed = {}
    return code, parsed


def _pairing_code() -> str:
    try:
        data = json.loads(DEVICE_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    return str(data.get("pairing_code") or "").strip()


def _ensure_token(vision_id: str) -> bool:
    global _token
    if _token:
        return True
    code = _pairing_code()
    if not code:
        return False
    status, validated = _http(
        "POST",
        "/api/pair/validate",
        {"vision_id": vision_id, "pairing_code": code},
        False,
        8,
    )
    if status != 200:
        return False
    status, body = _http(
        "POST",
        "/api/pair/complete",
        {
            "vision_id": vision_id,
            "operator_name": "timer",
            "pair_ticket": str(validated.get("pair_ticket") or ""),
        },
        False,
        8,
    )
    token = str(body.get("session_token") or "")
    if status != 200 or not token:
        return False
    _token = token
    return True


def _authed(method: str, path: str, body: dict | None, vision_id: str, timeout: float) -> tuple[int, dict]:
    global _token
    if not _ensure_token(vision_id):
        return 0, {"error": "not_paired"}
    status, parsed = _http(method, path, body, True, timeout)
    if status == 401:
        _token = ""
        if _ensure_token(vision_id):
            status, parsed = _http(method, path, body, True, timeout)
    return status, parsed


def _first_gun(vision_id: str) -> str:
    status, body = _authed("GET", "/api/guns", None, vision_id, 8)
    if status != 200:
        return ""
    guns = body.get("guns")
    if not isinstance(guns, list) or not guns:
        return ""
    gun = guns[0]
    if not isinstance(gun, dict):
        return ""
    ident = str(gun.get("id") or "").strip().upper()
    return ident if ident.startswith("GN-") else ""


def tick(vision_id: str) -> None:
    status, body = _authed("GET", "/api/status", None, vision_id, 8)
    if status != 200:
        return
    armed = bool(body.get("armed"))
    hot = str(body.get("thermal_state") or "") == "hot"
    gun_id = timer_fire.claim_due(time.time(), armed=armed, hot=hot)
    if gun_id is None:
        return
    if not gun_id:
        gun_id = _first_gun(vision_id)
    if not gun_id:
        timer_fire.mark_result("No gun is paired")
        _log("skip: no paired gun")
        return
    code, fired = _authed("POST", f"/api/guns/{gun_id}/test-fire", {}, vision_id, 30)
    if 200 <= code < 300:
        timer_fire.mark_result("")
        _log(f"fired {gun_id}")
        return
    err = str(fired.get("error") or "fire failed")
    timer_fire.mark_result(err)
    _log(f"fire failed {gun_id} status={code}")


def main() -> int:
    _log("started")
    vision_id = ""
    while True:
        try:
            if not vision_id:
                code, device = _http("GET", "/api/device", None, False, 8)
                if code == 200:
                    vision_id = str(device.get("vision_id") or "")
            if vision_id and timer_fire.load()["interval_min"] >= timer_fire.MIN_MINUTES:
                tick(vision_id)
        except Exception as exc:  # noqa: BLE001
            _log(f"tick error {exc.__class__.__name__}")
        time.sleep(TICK_SEC)


if __name__ == "__main__":
    raise SystemExit(main())
