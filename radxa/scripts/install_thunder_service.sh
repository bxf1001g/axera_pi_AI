#!/bin/bash
# Install systemd unit for thunder_server — run after Flash to Cubie in diag tool.
set -euo pipefail
exec bash "$(dirname "$0")/flash_field_config.sh"
