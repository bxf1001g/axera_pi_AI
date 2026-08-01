#!/usr/bin/env python3
"""Upload LoRa bench scripts to Cubie and run probe + modem init."""
from __future__ import annotations

import sys
from pathlib import Path

import paramiko

HOST = "192.168.137.64"
USER = "radxa"
PASSWORD = "radxa"
REPO = Path(__file__).resolve().parents[2]

UPLOADS = [
    (REPO / "radxa" / "lora" / "spi_sx1262_probe.py", "~/radxa/lora/spi_sx1262_probe.py"),
    (REPO / "radxa" / "lora" / "gpio_radxa.py", "~/radxa/lora/gpio_radxa.py"),
    (REPO / "radxa" / "lora" / "sx1262_modem.py", "~/radxa/lora/sx1262_modem.py"),
    (REPO / "radxa" / "lora" / "lora_fire_test.py", "~/radxa/lora/lora_fire_test.py"),
    (REPO / "lora_protocol.py", "~/lora_protocol.py"),
]


def run(client: paramiko.SSHClient, cmd: str, timeout: int = 120) -> tuple[int, str]:
    print(f"\n=== {cmd} ===")
    _, stdout, stderr = client.exec_command(cmd, timeout=timeout, get_pty=True)
    out = stdout.read().decode(errors="replace")
    err = stderr.read().decode(errors="replace")
    code = stdout.channel.recv_exit_status()
    combined = (out + err).strip()
    if combined:
        sys.stdout.buffer.write((combined + "\n").encode("utf-8", errors="replace"))
    print(f"exit={code}")
    return code, combined


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username=USER, password=PASSWORD, timeout=15)

    sftp = client.open_sftp()
    run(client, "mkdir -p ~/radxa/lora")
    for local, remote in UPLOADS:
        remote_path = remote.replace("~", f"/home/{USER}")
        print(f"Upload {local.name} -> {remote_path}")
        sftp.put(str(local), remote_path)
    sftp.close()

    run(client, "python3 -m py_compile ~/radxa/lora/sx1262_modem.py ~/radxa/lora/lora_fire_test.py")

    # spidev for root (sudo scripts)
    run(client, "sudo -S pip3 install spidev pycryptodome <<< radxa", timeout=180)

    code_probe, out_probe = run(
        client,
        "cd ~/radxa/lora && python3 spi_sx1262_probe.py --verbose 2>&1",
        timeout=90,
    )
    code_modem, out_modem = run(
        client,
        "cd ~/radxa/lora && PYTHONPATH=$HOME python3 lora_fire_test.py --probe 2>&1",
        timeout=90,
    )
    code_stop, out_stop = run(
        client,
        "cd ~/radxa/lora && PYTHONPATH=$HOME python3 lora_fire_test.py --stop 2>&1",
        timeout=90,
    )

    client.close()

    print("\n======== SUMMARY ========")
    print(f"spi_sx1262_probe: {'PASS' if code_probe == 0 and 'OK' in out_probe else 'FAIL'}")
    print(f"lora_fire_test --probe: {'PASS' if code_modem == 0 and 'init OK' in out_modem else 'FAIL'}")
    print(f"lora_fire_test --stop: {'PASS' if code_stop == 0 and 'TX STOP' in out_stop else 'FAIL'}")
    print("(Gun RX must be checked on Serial Monitor @ 115200 — not visible from PC SSH)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
