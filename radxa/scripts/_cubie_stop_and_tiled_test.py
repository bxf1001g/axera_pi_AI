#!/usr/bin/env python3
"""Stop production thunder on Cubie, run tiled inference benchmark on sample_photos."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import paramiko

HOST = "192.168.137.64"
USER = "radxa"
PASSWORD = "radxa"
REPO = Path(__file__).resolve().parents[2]


def run(ssh: paramiko.SSHClient, cmd: str, timeout: int = 60) -> tuple[int, str, str]:
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode(errors="replace")
    err = stderr.read().decode(errors="replace")
    code = stdout.channel.recv_exit_status()
    return code, out, err


def main() -> int:
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=20)

    print("=== 1. Check what is running ===\n")
    _, out, _ = run(
        ssh,
        "systemctl is-active axonyx-thunder 2>/dev/null || echo inactive; "
        "pgrep -af 'thunder_server|compare_tiled|gst-launch|yolo26_demo' || echo '(no matching processes)'",
    )
    print(out)

    print("=== 2. Stop production / bench processes ===\n")
    stop_cmds = [
        "echo radxa | sudo -S systemctl stop axonyx-thunder.service 2>/dev/null || true",
        "pkill -f compare_tiled_inference.py 2>/dev/null || true",
        "pkill -f thunder_server.py 2>/dev/null || true",
        "echo radxa | sudo -S pkill -f gst-launch 2>/dev/null || true",
        "sleep 1",
        "pgrep -af 'thunder_server|compare_tiled|gst-launch' || echo 'All clear'",
    ]
    for cmd in stop_cmds:
        _, out, err = run(ssh, cmd)
        if out.strip():
            print(out.strip())
        if err.strip() and "password" not in err.lower():
            print(err.strip(), file=sys.stderr)

    print("\n=== 3. Upload tiled compare scripts ===\n")
    sftp = ssh.open_sftp()
    run(ssh, f"mkdir -p /home/{USER}/radxa/inference /home/{USER}/sample_photos/_tiled_compare")
    uploads = [
        (REPO / "radxa" / "inference" / "tiled_detect.py", f"/home/{USER}/radxa/inference/tiled_detect.py"),
        (
            REPO / "radxa" / "scripts" / "compare_tiled_inference.py",
            f"/home/{USER}/radxa/scripts/compare_tiled_inference.py",
        ),
    ]
    for local, remote in uploads:
        sftp.put(str(local), remote)
        print(f"  uploaded {local.name}")

    samples = REPO / "sample_photos"
    n = 0
    for img in sorted(samples.iterdir()):
        if img.suffix.lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
            continue
        sftp.put(str(img), f"/home/{USER}/sample_photos/{img.name}")
        n += 1
    sftp.close()
    print(f"  uploaded {n} sample images")

    print("\n=== 4. Run NPU tiled compare (all sample photos) ===\n")
    npu_cmd = (
        "export LD_LIBRARY_PATH=$HOME/npu_demo/lib:$LD_LIBRARY_PATH && "
        "cd ~/radxa && PYTHONPATH=$HOME/radxa python3 scripts/compare_tiled_inference.py "
        "--input ~/sample_photos --backend npu --conf 0.40 --imgsz 640 "
        "--resize-width 1920 --output ~/sample_photos/_tiled_compare --annotate --limit 10"
    )
    code, out, err = run(ssh, npu_cmd, timeout=1800)
    print(out)
    if err.strip():
        print("stderr:", err[:1000], file=sys.stderr)

    print("\n=== 5. Run ONNX tiled compare (first 10 images — CPU slow) ===\n")
    onnx_cmd = (
        "cd ~/radxa && PYTHONPATH=$HOME/radxa python3 scripts/compare_tiled_inference.py "
        "--input ~/sample_photos --backend onnx --conf 0.40 --imgsz 640 "
        "--resize-width 1920 --output ~/sample_photos/_tiled_compare --limit 10"
    )
    code2, out2, err2 = run(ssh, onnx_cmd, timeout=3600)
    print(out2)
    if err2.strip():
        print("stderr:", err2[:1000], file=sys.stderr)

    print("\n=== 6. Summary ===\n")
    _, summary, _ = run(ssh, "cat ~/sample_photos/_tiled_compare/summary.json 2>/dev/null")
    print(summary or "(no summary yet)")

    _, tail, _ = run(ssh, "tail -20 ~/sample_photos/_tiled_compare/comparison.csv 2>/dev/null")
    if tail.strip():
        print("\n--- last CSV rows ---\n", tail)

    ssh.close()
    return 0 if code == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
