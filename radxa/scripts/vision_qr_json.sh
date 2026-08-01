#!/bin/bash
# Print vision QR JSON for label printing (run on Cubie after thunder_server once).
set -euo pipefail
VID="${1:-$(python3 -c "
import zlib
from pathlib import Path
p=Path('/etc/machine-id')
mid=p.read_text().strip() if p.is_file() else 'cubie'
print(f'VN-{zlib.crc32(mid.encode()) & 0xFFFFFFFF:08X}')
")}"
echo "{\"v\":1,\"type\":\"vision\",\"id\":\"$VID\",\"model\":\"ThunderXe1\"}"
