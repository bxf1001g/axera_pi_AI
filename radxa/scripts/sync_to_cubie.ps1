# Sync radxa + vision + lora to Cubie (LF line endings for bash).

param(

    [string]$CubieHost = "radxa-cubie-a7s.local",

    [string]$CubieUser = "radxa"

)



$ErrorActionPreference = "Stop"

$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent

$radxa = Join-Path $root "radxa"

$remote = "${CubieUser}@${CubieHost}"



ssh $remote "mkdir -p ~/radxa/scripts/npu ~/radxa/inference ~/radxa/lora"

scp "$radxa\scripts\phase0_baseline.sh" "${remote}:~/radxa/scripts/"

scp "$radxa\scripts\imx415_probe.sh" "${remote}:~/radxa/scripts/"

scp "$radxa\scripts\npu\download_toolchain.sh" "${remote}:~/radxa/scripts/npu/"

scp "$radxa\scripts\fix_usb_ethernet_ip.sh" "${remote}:~/radxa/scripts/"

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

scp "$radxa\scripts\setup_usb_ethernet_persistent.sh" "${remote}:~/radxa/scripts/"

scp -r "$radxa\lora" "${remote}:~/radxa/"

scp -r "$root\vision" "${remote}:~/"

scp "$root\lora_protocol.py" "${remote}:~/"

ssh $remote "sed -i 's/\r$//' ~/radxa/scripts/phase0_baseline.sh ~/radxa/scripts/imx415_probe.sh ~/radxa/scripts/npu/download_toolchain.sh ~/radxa/scripts/npu_sanity_check.sh ~/radxa/scripts/fix_usb_ethernet_ip.sh ~/radxa/scripts/setup_usb_ethernet_persistent.sh ~/radxa/scripts/flash_field_config.sh ~/radxa/field_config.py ~/radxa/scripts/install_thunder_from_config.py ~/radxa/inference/*.py ~/radxa/*.py ~/radxa/lora/*.py 2>/dev/null; chmod +x ~/radxa/scripts/phase0_baseline.sh ~/radxa/scripts/imx415_probe.sh ~/radxa/scripts/npu/download_toolchain.sh ~/radxa/scripts/npu_sanity_check.sh ~/radxa/scripts/fix_usb_ethernet_ip.sh ~/radxa/scripts/setup_usb_ethernet_persistent.sh ~/radxa/scripts/flash_field_config.sh ~/radxa/scripts/capture_stream_frame.py"

Write-Host "Synced radxa + vision + lora to Cubie."

Write-Host "NPU: run .\radxa\scripts\deploy_npu.ps1 if needed."

Write-Host "Verify: ssh $remote 'bash ~/radxa/scripts/phase0_baseline.sh'"


