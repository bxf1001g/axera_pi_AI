# Deploy NPU .nb + verify demo libs on Cubie
param(
    [string]$CubieHost = "192.168.137.64",
    [string]$CubieUser = "radxa",
    [string]$Nb = "D:\Git\AI_bird_repellent\training\radxa\npu\bird_yolo26s_5_pcq_a733.nb"
)

$ErrorActionPreference = "Stop"
if (-not (Test-Path $Nb)) {
    Write-Error "NPU model not found: $Nb"
}

$remote = "${CubieUser}@${CubieHost}"
ssh $remote "mkdir -p ~/models ~/npu_demo/lib"
scp $Nb "${remote}:~/models/bird_yolo26s_5_pcq_a733.nb"
Write-Host "Deployed .nb. Ensure ~/npu_demo/yolo26_demo_a733 and lib/*.so exist (phase1 build)."
Write-Host "Sync code: .\radxa\scripts\sync_to_cubie.ps1"
Write-Host "Run on Cubie:"
Write-Host "  cd ~/radxa && PYTHONPATH=`$HOME/radxa python3 thunder_server.py --backend npu --source usb --usb-device auto --imgsz 640 --infer-every 1"
