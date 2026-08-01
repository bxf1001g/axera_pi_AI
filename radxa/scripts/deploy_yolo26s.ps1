# Deploy bird_yolo26s_v7 best.pt to Cubie ~/models/
param(
    [string]$CubieHost = "192.168.137.64",
    [string]$CubieUser = "radxa",
    [string]$Weights = "D:\datasets\birds\runs\bird_yolo26s_v7\weights\best.pt"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $Weights)) {
    $alt = "D:\datasets\birds\runs\bird_yolo26s\weights\best.pt"
    if (Test-Path $alt) {
        $Weights = $alt
        Write-Host "Using $Weights"
    } else {
        Write-Error "Weights not found. Set -Weights to your best.pt path."
    }
}

$remote = "${CubieUser}@${CubieHost}"
Write-Host "Copying $Weights -> ${remote}:~/models/bird_yolo26s_v7_best.pt"
ssh $remote "mkdir -p ~/models"
scp $Weights "${remote}:~/models/bird_yolo26s_v7_best.pt"

Write-Host ""
Write-Host "Restart thunder_server on Cubie:"
Write-Host "  ssh $remote"
Write-Host "  cd ~/radxa && PYTHONPATH=`$HOME python3 thunder_server.py --source imx415 --capture-device /dev/video4 --capture-width 1920 --capture-height 1080 --no-large-mode --stream-width 1920 --stream-height 1080"
