#!/usr/bin/env python3
"""Deploy farm-WiFi STA backend to the bench Cubie (sealed or plaintext).

Overlays vision/api.py + vision/network_status.py (reseal via patch_sealed_app.py
when ~/.axonyx/app.enc exists, direct sftp to ~/vision/ otherwise), refreshes
~/radxa/scripts/setup_axonyx_hotspot.sh (STA-aware), restarts thunder, then
verifies end-to-end with the board's pairing code from factory_registry.json:
pair -> GET /api/wifi/status -> GET /api/wifi/scan.

Old backend fingerprints: POST /api/wifi/connect -> 501 "not implemented",
GET /api/wifi/scan -> 200 []. New: /api/wifi/status exists (401 unauth),
connect -> 202/400/409, scan -> 200 or 503 manual_entry.
"""
from __future__ import annotations

import json
import os
import posixpath
import sys
import time
from pathlib import Path

import paramiko

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HOSTS = ("192.168.137.64", "192.168.1.43", "radxa-cubie-a7s.local")
USER = "radxa"
PW = "radxa"
REMOTE_OVERLAY = "/tmp/axonyx_patch"
REMOTE_PATCHER = "/tmp/patch_sealed_app.py"

FILES = [
    "vision/api.py",
    "vision/network_status.py",
]
HOTSPOT = "radxa/scripts/setup_axonyx_hotspot.sh"


def sh(c: paramiko.SSHClient, cmd: str, timeout: int = 120) -> str:
    _, out, err = c.exec_command(cmd, timeout=timeout)
    return (out.read() + err.read()).decode("utf-8", "replace")


def connect() -> paramiko.SSHClient:
    last: Exception | None = None
    for host in HOSTS:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            client.connect(
                host,
                username=USER,
                password=PW,
                timeout=10,
                allow_agent=False,
                look_for_keys=False,
            )
            print("SSH", host, flush=True)
            return client
        except Exception as exc:
            last = exc
            print("fail", host, type(exc).__name__, flush=True)
            try:
                client.close()
            except Exception:
                pass
    raise SystemExit(last or "no ssh")


def load_pairing(vision_id: str) -> str | None:
    reg_path = Path(os.path.expandvars(r"%USERPROFILE%\.axonyx\factory_registry.json"))
    if not reg_path.is_file():
        return None
    try:
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    for dev in reg.get("devices", []) if isinstance(reg, dict) else []:
        if isinstance(dev, dict) and dev.get("vision_id") == vision_id:
            code = dev.get("pairing_code")
            return str(code) if code else None
    return None


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    for rel in [*FILES, HOTSPOT, "radxa/scripts/patch_sealed_app.py"]:
        if not (repo / rel).is_file():
            print(f"missing in repo: {rel}", flush=True)
            return 1
    c = connect()

    print("=== probe ===", flush=True)
    print(sh(c, "hostname; test -f ~/.axonyx/locked && echo LOCKED || echo unlocked"), flush=True)
    sealed = "app.enc" in sh(c, "ls ~/.axonyx/app.enc 2>/dev/null && echo app.enc || echo noenc")
    plaintext_vision = "hasvision" in sh(
        c, "[ -f ~/vision/api.py ] && echo hasvision || echo novision"
    )
    print(f"sealed={sealed} plaintext_vision={plaintext_vision}", flush=True)

    print("=== upload ===", flush=True)
    sftp = c.open_sftp()
    if sealed:
        print(
            sh(
                c,
                f"rm -rf {REMOTE_OVERLAY} && mkdir -p {REMOTE_OVERLAY}/vision "
                f"{REMOTE_OVERLAY}/radxa/scripts",
            ),
            flush=True,
        )
        sftp.put(str(repo / "radxa" / "scripts" / "patch_sealed_app.py"), REMOTE_PATCHER)
        for rel in FILES:
            local = repo / rel
            sftp.put(str(local), posixpath.join(REMOTE_OVERLAY, rel))
            print(f"  overlay {rel} ({local.stat().st_size} B)", flush=True)
    else:
        if not plaintext_vision:
            print("neither sealed app.enc nor ~/vision/api.py — aborting", flush=True)
            sftp.close()
            c.close()
            return 1
        for rel in FILES:
            local = repo / rel
            remote = posixpath.join("/home/radxa", rel)
            sftp.put(str(local), remote)
            print(f"  put {remote} ({local.stat().st_size} B)", flush=True)
    # Hotspot script always lives at the ExecStartPre plaintext path (it is not in
    # KEEP_AFTER_LOCK, so locked boards lost it at strip time).
    hotspot_remote = "/home/radxa/radxa/scripts/setup_axonyx_hotspot.sh"
    sh(c, "mkdir -p /home/radxa/radxa/scripts")
    sftp.put(str(repo / HOTSPOT), hotspot_remote)
    sftp.close()
    print(f"  put {hotspot_remote}", flush=True)
    print(
        sh(
            c,
            "sed -i 's/\\r$//' "
            f"{REMOTE_PATCHER} {REMOTE_OVERLAY}/vision/*.py "
            "~/vision/api.py ~/vision/network_status.py "
            f"{hotspot_remote} 2>/dev/null; "
            f"chmod +x {hotspot_remote}; "
            f"grep -c 'axonyx-sta' {hotspot_remote}",
        ),
        flush=True,
    )

    if sealed:
        print("=== stop thunder ===", flush=True)
        print(
            sh(
                c,
                f"echo {PW} | sudo -S systemctl stop axonyx-thunder; "
                "pkill -f '[t]hunder_server' 2>/dev/null; sleep 2; echo stopped",
            ),
            flush=True,
        )
        print("=== reseal ===", flush=True)
        reseal = sh(
            c,
            f"PYTHONPATH=$HOME/radxa:$HOME python3 {REMOTE_PATCHER} {REMOTE_OVERLAY}",
            timeout=60,
        )
        print(reseal, flush=True)
        if "resealed" not in reseal:
            print("RESEAL FAILED", flush=True)
            sh(c, f"echo {PW} | sudo -S systemctl start axonyx-thunder")
            c.close()
            return 1

    print("=== restart ===", flush=True)
    print(
        sh(
            c,
            f"echo {PW} | sudo -S systemctl restart axonyx-thunder; sleep 4; "
            "systemctl is-active axonyx-thunder",
        ),
        flush=True,
    )

    # Wait for HTTP, then prove the NEW routes (unauth status -> 401, not 404).
    token = ""
    vision_id = ""
    ok = False
    for i in range(24):
        time.sleep(5)
        health = sh(c, "curl -sS --max-time 4 http://127.0.0.1:8080/api/health || echo FAIL")
        unauth_status = sh(
            c,
            "curl -sS -o /dev/null -w '%{http_code}' --max-time 4 "
            "http://127.0.0.1:8080/api/wifi/status || echo FAIL",
        ).strip()
        print(f"--- {(i + 1) * 5}s unauth /api/wifi/status -> {unauth_status}", flush=True)
        if unauth_status == "401":
            ok = True
            break
        if unauth_status == "404":
            print("old backend still serving (no /api/wifi/status route)", flush=True)
        if i == 0:
            print(health.strip()[:300], flush=True)
    if not ok:
        print("TIMEOUT waiting for new backend", flush=True)
        print(
            sh(c, f"echo {PW} | sudo -S journalctl -u axonyx-thunder --no-pager -n 40"),
            flush=True,
        )
        c.close()
        return 1

    print("=== e2e: pair + scan + status ===", flush=True)
    device = sh(c, "curl -sS --max-time 4 http://127.0.0.1:8080/api/device")
    print(device.strip()[:300], flush=True)
    try:
        vision_id = json.loads(device).get("vision_id", "")
    except (json.JSONDecodeError, AttributeError):
        vision_id = ""
    code = load_pairing(vision_id) if vision_id else None
    if not code:
        print(f"no pairing code for {vision_id or '?'} in factory_registry.json", flush=True)
        print("new routes are live (401 above); pair from the phone to finish testing", flush=True)
        c.close()
        return 0
    pair = sh(
        c,
        "curl -sS --max-time 8 -X POST http://127.0.0.1:8080/api/pair/validate "
        "-H 'Content-Type: application/json' "
        f"-d '{{\"vision_id\":\"{vision_id}\",\"pairing_code\":\"{code}\"}}'",
    )
    print("validate:", pair.strip()[:200], flush=True)
    ticket = ""
    try:
        ticket = str(json.loads(pair).get("pair_ticket") or "")
    except (json.JSONDecodeError, TypeError):
        ticket = ""
    complete = sh(
        c,
        "curl -sS --max-time 8 -X POST http://127.0.0.1:8080/api/pair/complete "
        "-H 'Content-Type: application/json' "
        f"-d '{{\"vision_id\":\"{vision_id}\",\"operator_name\":\"DeployCheck\",\"pair_ticket\":\"{ticket}\"}}'",
    )
    print("complete:", complete.strip()[:200], flush=True)
    try:
        token = json.loads(complete).get("session_token", "")
    except (json.JSONDecodeError, AttributeError):
        token = ""
    if not token:
        print("pairing failed — routes are live but e2e needs the phone", flush=True)
        c.close()
        return 0
    status = sh(
        c,
        f"curl -sS --max-time 8 http://127.0.0.1:8080/api/wifi/status "
        f"-H 'Authorization: Bearer {token}'",
    )
    print("wifi/status:", status.strip()[:400], flush=True)
    scan = sh(
        c,
        f"curl -sS --max-time 25 http://127.0.0.1:8080/api/wifi/scan "
        f"-H 'Authorization: Bearer {token}'",
    )
    print("wifi/scan:", scan.strip()[:600], flush=True)
    if '"state"' in status and ("networks" in scan or "manual_entry" in scan):
        print("deployed — farm-WiFi backend is live", flush=True)
    else:
        print("unexpected e2e payloads — inspect above", flush=True)
        c.close()
        return 1
    c.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
