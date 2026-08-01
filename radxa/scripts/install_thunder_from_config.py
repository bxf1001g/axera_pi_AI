#!/usr/bin/env python3
"""Install systemd unit for thunder_server from ~/.axonyx/field_config.json."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

RADXA_DIR = Path(__file__).resolve().parents[1]
if str(RADXA_DIR) not in sys.path:
    sys.path.insert(0, str(RADXA_DIR))

from field_config import FIELD_CONFIG_PATH, build_thunder_argv, load_field_config  # noqa: E402

UNIT_PATH = Path("/etc/systemd/system/axonyx-thunder.service")
USER = os.environ.get("SUDO_USER") or os.environ.get("USER") or "radxa"
HOME = Path(f"/home/{USER}")
THUNDER = HOME / "radxa" / "thunder_server.py"
FIX_USB = HOME / "radxa" / "scripts" / "fix_usb_ethernet_ip.sh"


def sudo_run(args: list[str], *, stdin: bytes | None = None) -> None:
    pw = os.environ.get("AXONYX_SUDO_PW", "radxa")
    payload = (pw + "\n").encode()
    if stdin:
        payload += stdin
    proc = subprocess.run(["sudo", "-S", *args], input=payload, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed: sudo {' '.join(args)}")


def main() -> int:
    cfg = load_field_config()
    if not cfg:
        print(f"No config at {FIELD_CONFIG_PATH}", file=sys.stderr)
        print("Flash from Axonyx Cubie Field Bench first.", file=sys.stderr)
        return 1

    argv = build_thunder_argv(
        camera_source=str(cfg.get("camera_source", "csi")),
        camera_device=str(cfg.get("camera_device", "auto")),
        backend=str(cfg.get("backend", "npu")),
        vision=cfg.get("vision"),
    )
    args_line = " \\\n  ".join(argv)

    backend = str(cfg.get("backend", "npu")).lower()
    env_lines = [
        f"Environment=PYTHONPATH={HOME}/radxa:{HOME}",
        "Environment=AXONYX_SUDO_PW=radxa",
        f"Environment=AXONYX_DATA_DIR={HOME}/.axonyx",
    ]
    if backend == "npu":
        env_lines.append(f"Environment=LD_LIBRARY_PATH={HOME}/npu_demo/lib")

    pre = f"ExecStartPre=/bin/bash {FIX_USB}\n" if FIX_USB.is_file() else ""

    unit = f"""[Unit]
Description=Axonyx Thunder vision server (field config)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User={USER}
WorkingDirectory={HOME}/radxa
{chr(10).join(env_lines)}
{pre}ExecStart=/usr/bin/python3 {THUNDER} \\
  {args_line}
Restart=on-failure
RestartSec=15

[Install]
WantedBy=multi-user.target
"""

    sudo_run(["tee", str(UNIT_PATH)], stdin=unit.encode())
    sudo_run(["systemctl", "daemon-reload"])
    sudo_run(["systemctl", "enable", "axonyx-thunder.service"])
    print(f"Installed {UNIT_PATH}")
    print(f"  armed_on_boot={cfg.get('armed_on_boot', False)}")
    print("  sudo systemctl restart axonyx-thunder")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
