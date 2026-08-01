# Deploy bird_yolo26s ONNX to Cubie ~/models/
param(
    [string]$CubieHost = "192.168.137.64",
    [string]$CubieUser = "radxa",
    [string]$Onnx = "D:\Git\AI_bird_repellent\training\radxa\bird_yolo26s_v7_640.onnx"
)

$ErrorActionPreference = "Stop"
if (-not (Test-Path $Onnx)) {
    $Onnx = "D:\datasets\birds\runs\bird_yolo26s_v7\weights\best.onnx"
}
if (-not (Test-Path $Onnx)) {
    Write-Error "ONNX not found. Run: py -3 training/export_bird_yolo26s_radxa.py"
}

$remote = "${CubieUser}@${CubieHost}"
ssh $remote "mkdir -p ~/models"
scp $Onnx "${remote}:~/models/bird_yolo26s_v7_640.onnx"
Write-Host "Deployed ONNX. On Cubie run thunder_server.py --backend onnx"
