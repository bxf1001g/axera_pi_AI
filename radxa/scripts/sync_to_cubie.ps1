# Sync radxa + vision + lora to Cubie (LF line endings for bash).
# Refreshes ownership first so root-owned leftovers do not fail mid-SCP (Errno 13).

param(
    [string]$CubieHost = "192.168.137.64",
    [string]$CubieUser = "radxa"
)

$ErrorActionPreference = "Stop"
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$radxa = Join-Path $root "radxa"
$remote = "${CubieUser}@${CubieHost}"

Write-Host "Prefer IPv4 Host (Windows mDNS .local is unreliable). Using $CubieHost"

# Fix Permission denied mid-upload (e.g. ~/radxa/inference/__init__.py owned by root).
ssh $remote "echo radxa | sudo -S chown -R ${CubieUser}:${CubieUser} /home/${CubieUser}/radxa /home/${CubieUser}/vision /home/${CubieUser}/lora_protocol.py 2>/dev/null; mkdir -p ~/radxa/scripts/npu ~/radxa/inference ~/radxa/lora ~/vision; echo radxa | sudo -S chown -R ${CubieUser}:${CubieUser} /home/${CubieUser}/radxa /home/${CubieUser}/vision 2>/dev/null; true"

scp "$radxa\scripts\phase0_baseline.sh" "${remote}:~/radxa/scripts/"
scp "$radxa\scripts\imx415_probe.sh" "${remote}:~/radxa/scripts/"
scp "$radxa\scripts\npu\download_toolchain.sh" "${remote}:~/radxa/scripts/npu/"
scp "$radxa\scripts\fix_usb_ethernet_ip.sh" "${remote}:~/radxa/scripts/"
scp "$radxa\scripts\setup_usb_ethernet_persistent.sh" "${remote}:~/radxa/scripts/"
scp "$radxa\scripts\recover_quectel_ecm.sh" "${remote}:~/radxa/scripts/"
scp "$radxa\scripts\axonyx_cellular.py" "${remote}:~/radxa/scripts/"
scp "$radxa\scripts\axonyx-cellular.service" "${remote}:~/radxa/scripts/"
scp "$radxa\inference\__init__.py" "${remote}:~/radxa/inference/"
scp "$radxa\inference\npu_detector.py" "${remote}:~/radxa/inference/"
scp "$radxa\inference\npu_persistent.py" "${remote}:~/radxa/inference/"
scp "$radxa\inference\tiled_detect.py" "${remote}:~/radxa/inference/"
scp "$radxa\bird_lora_test.py" "${remote}:~/radxa/"
scp "$radxa\thunder_server.py" "${remote}:~/radxa/"
scp "$radxa\bird_tracker.py" "${remote}:~/radxa/"
scp "$radxa\field_config.py" "${remote}:~/radxa/"
scp "$radxa\scripts\compare_backends.py" "${remote}:~/radxa/scripts/"
scp "$radxa\scripts\capture_stream_frame.py" "${remote}:~/radxa/scripts/"
scp "$radxa\scripts\npu_sanity_check.sh" "${remote}:~/radxa/scripts/"
scp "$radxa\scripts\install_thunder_from_config.py" "${remote}:~/radxa/scripts/"
scp "$radxa\scripts\flash_field_config.sh" "${remote}:~/radxa/scripts/"
scp -r "$radxa\lora" "${remote}:~/radxa/"
scp -r "$root\vision" "${remote}:~/"
scp "$root\lora_protocol.py" "${remote}:~/"

ssh $remote "sed -i 's/\r$//' ~/radxa/scripts/*.sh ~/radxa/scripts/npu/*.sh ~/radxa/scripts/*.py ~/radxa/field_config.py ~/radxa/inference/*.py ~/radxa/*.py ~/radxa/lora/*.py 2>/dev/null; chmod +x ~/radxa/scripts/*.sh ~/radxa/scripts/npu/*.sh ~/radxa/scripts/axonyx_cellular.py ~/radxa/scripts/capture_stream_frame.py 2>/dev/null; true"

Write-Host "Synced radxa + vision + lora to Cubie."
Write-Host "NPU: run .\radxa\scripts\deploy_npu.ps1 if needed."
Write-Host "4G recover: ssh $remote 'sudo bash ~/radxa/scripts/recover_quectel_ecm.sh'"
Write-Host "Verify: ssh $remote 'bash ~/radxa/scripts/phase0_baseline.sh'"
