#!/usr/bin/env python3
"""Quectel EG800AK-CN USB ECM bring-up for Cubie.

Data path is USB ECM (cdc_ether → enx*), not QMI/MBIM/wwan0.
Bring-up: AT+QNETDEVCTL=3,1,1 on the modem AT port, then DHCP on the ECM iface.

When the AT stack hangs (ports open, empty replies → bridge=no-at), recover with
a parent USB *hub* authorized cycle — not modem-node alone (Protocol error risk).

State file: /run/axonyx-cellular.state (read by axonyx_mqtt cellular cmd).

Install:
  sudo cp radxa/scripts/axonyx-cellular.service /etc/systemd/system/
  sudo systemctl daemon-reload && sudo systemctl enable --now axonyx-cellular
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import sys
import time
from pathlib import Path

STATE_PATH = Path(os.environ.get("AXONYX_CELLULAR_STATE", "/run/axonyx-cellular.state"))
MSISDN = os.environ.get("AXONYX_MSISDN", "").strip()
AT_TIMEOUT_SEC = float(os.environ.get("AXONYX_AT_TIMEOUT", "3"))
POLL_SEC = float(os.environ.get("AXONYX_CELLULAR_POLL", "20"))
AT_FAILS_BEFORE_HUB = int(os.environ.get("AXONYX_AT_FAILS_BEFORE_HUB", "3"))
ROUTE_METRIC = int(os.environ.get("AXONYX_CELLULAR_METRIC", "50"))
QUECTEL_VENDOR = "2c7c"
QUECTEL_PRODUCT = "6002"


def _log(msg: str) -> None:
    print(f"axonyx-cellular: {msg}", flush=True)


def _run(cmd: list[str], timeout: float = 30) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, out.strip()


def write_state(**fields: str) -> None:
    lines = [f"{k}={v}" for k, v in fields.items() if v is not None]
    text = "\n".join(lines) + "\n"
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_PATH.with_suffix(".tmp")
        tmp.write_text(text, encoding="ascii")
        tmp.replace(STATE_PATH)
    except OSError as exc:
        _log(f"state write failed: {exc}")


def find_quectel_sysfs() -> Path | None:
    for raw in glob.glob("/sys/bus/usb/devices/*"):
        path = Path(raw)
        try:
            vendor = path.joinpath("idVendor").read_text(encoding="ascii").strip().lower()
            product = path.joinpath("idProduct").read_text(encoding="ascii").strip().lower()
        except OSError:
            continue
        if vendor == QUECTEL_VENDOR and product == QUECTEL_PRODUCT:
            return path
    return None


def hub_authorized_path(modem: Path) -> Path | None:
    hub = modem.parent
    auth = hub / "authorized"
    return auth if auth.is_file() else None


def hub_reset() -> bool:
    modem = find_quectel_sysfs()
    if modem is None:
        _log("hub reset: modem not on USB")
        return False
    auth = hub_authorized_path(modem)
    if auth is None:
        _log(f"hub reset: no authorized at {modem.parent}")
        return False
    _log(f"hub reset via {auth}")
    try:
        auth.write_text("0\n", encoding="ascii")
        time.sleep(2.0)
        auth.write_text("1\n", encoding="ascii")
    except OSError as exc:
        _log(f"hub reset failed: {exc}")
        return False
    time.sleep(6.0)
    return True


def list_at_ports() -> list[str]:
    ports = sorted(glob.glob("/dev/ttyUSB*"))
    # Prefer ttyUSB2 then ttyUSB1 (bench: USB0 often silent).
    preferred = [p for p in ("/dev/ttyUSB2", "/dev/ttyUSB1", "/dev/ttyUSB0") if p in ports]
    rest = [p for p in ports if p not in preferred]
    return preferred + rest


def at_exchange(port: str, command: str, settle: float = 0.3) -> str:
    """Send one AT command; return raw reply (may be empty on hang)."""
    import serial  # type: ignore

    ser = serial.Serial(port, 115200, timeout=AT_TIMEOUT_SEC)
    try:
        ser.reset_input_buffer()
        ser.write(f"{command}\r".encode("ascii"))
        ser.flush()
        time.sleep(settle)
        chunks: list[bytes] = []
        deadline = time.monotonic() + AT_TIMEOUT_SEC
        while time.monotonic() < deadline:
            waiting = ser.in_waiting
            if waiting:
                chunks.append(ser.read(waiting))
                time.sleep(0.05)
                continue
            if chunks:
                break
            time.sleep(0.05)
        return b"".join(chunks).decode("ascii", errors="replace")
    finally:
        ser.close()


def at_ok(reply: str) -> bool:
    return "OK" in reply.upper()


def probe_at() -> tuple[str | None, bool]:
    """Return (port, answered). answered False means hang/empty on all ports."""
    ports = list_at_ports()
    if not ports:
        return None, False
    any_open = False
    for port in ports:
        try:
            reply = at_exchange(port, "AT")
            any_open = True
        except Exception as exc:  # serial missing / busy
            _log(f"AT open {port}: {exc}")
            continue
        if at_ok(reply) or "AT" in reply.upper():
            return port, True
        if reply.strip():
            return port, True
    return (ports[0] if ports else None), False if any_open else False


def find_ecm_iface() -> str | None:
    modem = find_quectel_sysfs()
    for path in sorted(Path("/sys/class/net").glob("enx*")):
        iface = path.name
        try:
            driver = Path(os.path.realpath(path / "device" / "driver")).name
        except OSError:
            driver = ""
        if driver == "cdc_ether":
            return iface
        # Fallback: any enx* while Quectel is present.
        if modem is not None:
            return iface
    return None


def iface_ipv4(iface: str) -> str:
    code, out = _run(["ip", "-4", "-o", "addr", "show", "dev", iface])
    if code != 0:
        return ""
    m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", out)
    return m.group(1) if m else ""


def ensure_dhcp(iface: str) -> None:
    if iface_ipv4(iface):
        return
    # NetworkManager preferred when present; else dhclient.
    code, _ = _run(["nmcli", "dev", "connect", iface], timeout=45)
    if code == 0 and iface_ipv4(iface):
        return
    _run(["dhclient", "-v", iface], timeout=45)


def ensure_default_route(iface: str) -> None:
    _run(
        [
            "ip",
            "route",
            "replace",
            "default",
            "dev",
            iface,
            "metric",
            str(ROUTE_METRIC),
        ]
    )


def assert_bridge(port: str) -> str:
    """Ensure QNETDEVCTL USB ECM bridge; return bridge= tag."""
    reply = at_exchange(port, "AT+QNETDEVCTL?")
    if "QNETDEVCTL:" in reply.upper() and ",1,1,1" in reply.replace(" ", ""):
        return "auto"
    at_exchange(port, "AT+QNETDEVCTL=3,1,1", settle=0.5)
    reply2 = at_exchange(port, "AT+QNETDEVCTL?")
    if "QNETDEVCTL:" in reply2.upper():
        return "set"
    return "unknown"


def read_csq(port: str) -> tuple[str, str, str]:
    reply = at_exchange(port, "AT+CSQ")
    m = re.search(r"\+CSQ:\s*(\d+)", reply)
    if not m:
        return "", "", ""
    raw = int(m.group(1))
    if raw == 99:
        return "99", "", "unknown"
    dbm = -113 + 2 * raw
    if raw >= 20:
        bars = "good"
    elif raw >= 12:
        bars = "fair"
    else:
        bars = "weak"
    return str(raw), str(dbm), bars


def bring_up_once(at_fail_streak: int) -> tuple[dict[str, str], int]:
    fields: dict[str, str] = {
        "iface": "",
        "ipv4": "",
        "bridge": "down",
        "reach": "down",
        "metric": str(ROUTE_METRIC),
        "csq": "",
        "dbm": "",
        "bars": "",
        "msisdn": MSISDN,
        "pack_until": "",
    }

    if find_quectel_sysfs() is None:
        fields["bridge"] = "no-modem"
        write_state(**fields)
        return fields, 0

    port, answered = probe_at()
    if not answered:
        fields["bridge"] = "no-at"
        at_fail_streak += 1
        _log(f"AT silent (streak={at_fail_streak})")
        if at_fail_streak >= AT_FAILS_BEFORE_HUB:
            if hub_reset():
                at_fail_streak = 0
                port, answered = probe_at()
        write_state(**fields)
        if not answered:
            return fields, at_fail_streak

    assert port is not None
    fields["bridge"] = assert_bridge(port)
    csq, dbm, bars = read_csq(port)
    fields["csq"], fields["dbm"], fields["bars"] = csq, dbm, bars

    iface = find_ecm_iface()
    if not iface:
        fields["reach"] = "no-iface"
        write_state(**fields)
        return fields, 0

    fields["iface"] = iface
    ensure_dhcp(iface)
    ipv4 = iface_ipv4(iface)
    fields["ipv4"] = ipv4
    if ipv4:
        ensure_default_route(iface)
        code, _ = _run(
            ["ping", "-I", iface, "-c", "1", "-W", "5", "1.1.1.1"],
            timeout=15,
        )
        fields["reach"] = "ok" if code == 0 else "down"
    else:
        fields["reach"] = "no-ipv4"

    write_state(**fields)
    return fields, 0


def main() -> int:
    _log("starting")
    at_fail_streak = 0
    while True:
        try:
            fields, at_fail_streak = bring_up_once(at_fail_streak)
            _log(
                f"bridge={fields.get('bridge')} reach={fields.get('reach')} "
                f"iface={fields.get('iface')} ipv4={fields.get('ipv4')}"
            )
        except Exception as exc:  # keep service alive
            _log(f"loop error: {exc}")
            write_state(bridge="error", reach="down", msisdn=MSISDN)
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    try:
        import serial  # noqa: F401
    except ImportError:
        print("axonyx-cellular: needs pyserial (pip install pyserial)", file=sys.stderr)
        sys.exit(1)
    sys.exit(main())
