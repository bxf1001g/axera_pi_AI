#!/usr/bin/env python3
"""One-off SSH probe for Cubie LoRa bench (run from dev PC)."""
from __future__ import annotations

import sys

import paramiko

HOST = "192.168.137.64"
USER = "radxa"
PASSWORD = "radxa"


def run(client: paramiko.SSHClient, cmd: str, timeout: int = 60) -> tuple[int, str, str]:
    print(f"\n=== {cmd} ===")
    _, stdout, stderr = client.exec_command(cmd, timeout=timeout, get_pty=True)
    out = stdout.read().decode(errors="replace")
    err = stderr.read().decode(errors="replace")
    code = stdout.channel.recv_exit_status()
    if out:
        print(out, end="" if out.endswith("\n") else "\n")
    if err.strip():
        print("STDERR:", err, end="" if err.endswith("\n") else "\n")
    print(f"exit={code}")
    return code, out, err


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(HOST, username=USER, password=PASSWORD, timeout=15)
    except Exception as exc:
        print(f"SSH connect failed: {exc}")
        return 1

    run(client, "hostname && uname -m")
    run(client, "ls -la ~/radxa/lora/ 2>/dev/null || echo 'NO ~/radxa/lora'")
    run(client, "ls -la ~/lora_protocol.py 2>/dev/null || echo 'NO lora_protocol.py'")
    run(client, "ls -l /dev/spidev* 2>/dev/null || echo 'NO spidev'")
    run(client, "python3 -c 'import spidev' 2>&1 || echo 'spidev missing'")
    run(client, "python3 -c 'import gpiod' 2>&1 || echo 'gpiod missing'")
    run(client, "python3 -c 'from Crypto.Cipher import AES' 2>&1 || echo 'pycryptodome missing'")

    # Try probe if files exist
    run(
        client,
        "test -f ~/radxa/lora/spi_sx1262_probe.py && "
        "sudo -S python3 ~/radxa/lora/spi_sx1262_probe.py <<< radxa 2>&1 || "
        "echo 'probe script not on board'",
        timeout=90,
    )
    run(
        client,
        "test -f ~/radxa/lora/lora_fire_test.py && "
        "cd ~/radxa/lora && sudo -S PYTHONPATH=$HOME python3 lora_fire_test.py --probe <<< radxa 2>&1 || "
        "echo 'fire test script not on board'",
        timeout=90,
    )

    client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
