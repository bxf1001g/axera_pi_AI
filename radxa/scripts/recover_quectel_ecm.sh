#!/bin/bash
# Recover Quectel EG800AK-CN when AT stack hangs (bridge=no-at / empty AT replies).
#
# Prefer parent USB *hub* authorized cycle over modem-node alone — device-level
# authorized=0 then 1 can fail with "Protocol error" and leave no ttyUSB/enx*.
#
# Usage (on Cubie):
#   sudo bash ~/radxa/scripts/recover_quectel_ecm.sh
#   # or:
#   AXONYX_SUDO_PW=radxa bash ~/radxa/scripts/recover_quectel_ecm.sh
set -euo pipefail

PW="${AXONYX_SUDO_PW:-}"
SUDO=(sudo -n)
if [ -n "$PW" ]; then
  SUDO=(sudo -S)
fi

run_root() {
  if [ -n "$PW" ]; then
    printf '%s\n' "$PW" | "${SUDO[@]}" "$@"
  else
    "${SUDO[@]}" "$@"
  fi
}

find_quectel_usb() {
  local d vendor product
  for d in /sys/bus/usb/devices/*; do
    [ -f "$d/idVendor" ] || continue
    vendor="$(tr '[:upper:]' '[:lower:]' < "$d/idVendor" | tr -d '[:space:]')"
    product="$(tr '[:upper:]' '[:lower:]' < "$d/idProduct" | tr -d '[:space:]')"
    if [ "$vendor" = "2c7c" ] && [ "$product" = "6002" ]; then
      echo "$d"
      return 0
    fi
  done
  return 1
}

hub_of() {
  # Parent of the modem USB device (hub port).
  dirname "$1"
}

MODEM="$(find_quectel_usb || true)"
if [ -z "${MODEM}" ]; then
  echo "Quectel EG800AK-CN (2c7c:6002) not present on USB."
  exit 1
fi

HUB="$(hub_of "$MODEM")"
if [ ! -f "${HUB}/authorized" ]; then
  echo "No hub authorized node at ${HUB}; refusing modem-only toggle."
  exit 1
fi

echo "Modem: ${MODEM}"
echo "Hub:   ${HUB}"
echo "Cycling hub authorized 0 → 1 …"

run_root tee "${HUB}/authorized" >/dev/null <<<"0"
sleep 2
run_root tee "${HUB}/authorized" >/dev/null <<<"1"
echo "Waiting for ttyUSB / ECM re-enumerate…"
sleep 6

ls -1 /dev/ttyUSB* 2>/dev/null || echo "(no ttyUSB yet)"
ip -br link | grep -E 'enx|usb' || true

if systemctl list-unit-files axonyx-cellular.service >/dev/null 2>&1; then
  run_root systemctl restart axonyx-cellular.service || true
  echo "Restarted axonyx-cellular.service"
fi

echo "Done. Check: cat /run/axonyx-cellular.state"
