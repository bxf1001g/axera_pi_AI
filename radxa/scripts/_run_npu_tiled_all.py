#!/usr/bin/env python3
"""NPU-only tiled compare on all sample_photos; pull boxed JPGs to PC."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import paramiko

HOST = "192.168.137.64"
USER = "radxa"
PASSWORD = "radxa"
REPO = Path(__file__).resolve().parents[2]
OUT_LOCAL = REPO / "sample_photos" / "_tiled_compare"


def run(ssh: paramiko.SSHClient, cmd: str, timeout: int = 7200) -> tuple[int, str, str]:
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode(errors="replace")
    err = stderr.read().decode(errors="replace")
    return stdout.channel.recv_exit_status(), out, err


def main() -> int:
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=20)

    print("Stopping production processes…")
    for cmd in (
        "echo radxa | sudo -S systemctl stop axonyx-thunder.service 2>/dev/null || true",
        "pkill -f compare_tiled_inference.py 2>/dev/null || true",
        "pkill -f thunder_server.py 2>/dev/null || true",
        "echo radxa | sudo -S pkill -f gst-launch 2>/dev/null || true",
    ):
        run(ssh, cmd)

    sftp = ssh.open_sftp()
    run(ssh, f"mkdir -p /home/{USER}/radxa/inference /home/{USER}/sample_photos/_tiled_compare/npu")
    for rel in ("radxa/inference/tiled_detect.py", "radxa/scripts/compare_tiled_inference.py"):
        sftp.put(str(REPO / rel), f"/home/{USER}/{rel.replace(chr(92), '/')}")

    n = 0
    for img in sorted((REPO / "sample_photos").iterdir()):
        if img.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            continue
        if img.name.startswith(".") or "_tiled_compare" in img.parts:
            continue
        sftp.put(str(img), f"/home/{USER}/sample_photos/{img.name}")
        n += 1
    sftp.close()
    print(f"Uploaded {n} source images + scripts")

    cmd = (
        "export LD_LIBRARY_PATH=$HOME/npu_demo/lib:$LD_LIBRARY_PATH && "
        "cd ~/radxa && PYTHONPATH=$HOME/radxa python3 scripts/compare_tiled_inference.py "
        "--input ~/sample_photos --backend npu --conf 0.40 --imgsz 640 "
        "--resize-width 1920 --strategies full,tile_2x2 "
        "--output ~/sample_photos/_tiled_compare --annotate"
    )
    print("\nRunning NPU full + 2x2 on ALL sample photos (boxed JPGs)…\n")
    code, out, err = run(ssh, cmd, timeout=7200)
    print(out)
    if err.strip():
        print(err[:2000], file=sys.stderr)

    _, summary, _ = run(ssh, "cat ~/sample_photos/_tiled_compare/summary.json")
    print("\n=== NPU summary ===\n", summary)

    ssh.close()

    OUT_LOCAL.mkdir(parents=True, exist_ok=True)
    remote = f"{USER}@{HOST}:~/sample_photos/_tiled_compare/"
    print(f"\nPulling results to {OUT_LOCAL} …")
    subprocess.run(
        ["scp", "-r", f"{remote}*", str(OUT_LOCAL)],
        check=False,
    )
    print(f"\nDone. Open boxed images:\n  {OUT_LOCAL / 'npu' / 'full'}\n  {OUT_LOCAL / 'npu' / 'tile2x2'}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
