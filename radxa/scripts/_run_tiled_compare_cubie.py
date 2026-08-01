#!/usr/bin/env python3
"""Quick tiled compare on Cubie (NPU all + ONNX subset)."""
import paramiko
from pathlib import Path

HOST = "192.168.137.64"
USER = "radxa"
PASSWORD = "radxa"
REPO = Path(__file__).resolve().parents[2]

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PASSWORD, timeout=20)
c.exec_command("pkill -f compare_tiled_inference.py || true")[1].read()

sftp = c.open_sftp()
for rel in (
    "radxa/inference/tiled_detect.py",
    "radxa/scripts/compare_tiled_inference.py",
):
    local = REPO / rel
    remote = f"/home/{USER}/{rel.replace(chr(92), '/')}"
    sftp.put(str(local), remote)
sftp.close()

def run_backend(backend: str, limit: int, annotate: bool) -> None:
    ann = "--annotate" if annotate else ""
    lim = f"--limit {limit}" if limit else ""
    cmd = (
        "export LD_LIBRARY_PATH=$HOME/npu_demo/lib:$LD_LIBRARY_PATH && "
        "cd ~/radxa && PYTHONPATH=$HOME/radxa python3 scripts/compare_tiled_inference.py "
        f"--input ~/sample_photos --backend {backend} --conf 0.40 --imgsz 640 "
        f"--resize-width 1920 --output ~/sample_photos/_tiled_compare {lim} {ann}"
    )
    print(f"\n>>> {backend} limit={limit or 'all'} annotate={annotate}")
    _, o, e = c.exec_command(cmd, timeout=7200)
    print(o.read().decode())
    err = e.read().decode()
    if err.strip():
        print("stderr:", err[:800])

run_backend("npu", 0, True)
run_backend("onnx", 10, False)

_, so, _ = c.exec_command("cat ~/sample_photos/_tiled_compare/summary.json")
print("\n=== summary.json ===\n", so.read().decode())
c.close()
