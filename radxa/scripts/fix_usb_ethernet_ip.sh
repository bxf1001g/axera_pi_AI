#!/bin/bash
# Assign static USB-Ethernet IP on Cubie (PC ICS side is usually 192.168.137.1).
#
# Prefer onboard/PC link (eth0/end0/end1/usb0). Never steal Quectel EG800AK-CN
# ECM (cdc_ether, USB 2c7c:*) — that iface is cellular (often enx* / 192.168.43.x).
set -euo pipefail

TARGET_IP="${CUBIE_USB_IP:-192.168.137.64}"
TARGET_PREFIX="${CUBIE_USB_PREFIX:-24}"

is_quectel_ecm() {
  local iface="$1" path vendor driver
  path="$(readlink -f "/sys/class/net/${iface}/device" 2>/dev/null || true)"
  [ -n "$path" ] || return 1
  # Walk up a few parents for idVendor (USB device node).
  local cur="$path" i
  for i in 1 2 3 4 5 6; do
    if [ -f "${cur}/idVendor" ]; then
      vendor="$(tr '[:upper:]' '[:lower:]' < "${cur}/idVendor" | tr -d '[:space:]')"
      [ "$vendor" = "2c7c" ] && return 0
    fi
    cur="$(dirname "$cur")"
  done
  driver="$(basename "$(readlink -f "/sys/class/net/${iface}/device/driver" 2>/dev/null || true)" 2>/dev/null || true)"
  if [ "$driver" = "cdc_ether" ]; then
    # Quectel ECM commonly lands on enx*; do not treat as PC USB Ethernet.
    case "$iface" in
      enx*) return 0 ;;
    esac
  fi
  # Cellular bridge subnet used after AT+QNETDEVCTL.
  if ip addr show dev "$iface" 2>/dev/null | grep -q "inet 192.168.43."; then
    return 0
  fi
  return 1
}

iface_ok() {
  local iface="$1" state
  [ -d "/sys/class/net/$iface" ] || return 1
  case "$iface" in
    lo|wlan0|wlan1|wwan0|docker*|br-*|veth*) return 1 ;;
  esac
  state="$(cat "/sys/class/net/$iface/operstate" 2>/dev/null || echo down)"
  [ "$state" = "up" ] || return 1
  is_quectel_ecm "$iface" && return 1
  return 0
}

# Expand globs safely; prefer PC-link names before any remaining enx*.
list_candidates() {
  local iface
  for iface in eth0 end0 end1 usb0; do
    printf '%s\n' "$iface"
  done
  shopt -s nullglob
  for iface in /sys/class/net/enx*; do
    printf '%s\n' "$(basename "$iface")"
  done
  shopt -u nullglob
}

pick_iface() {
  local iface
  # Prefer an iface that already has the target IP.
  while IFS= read -r iface; do
    iface_ok "$iface" || continue
    if ip addr show dev "$iface" 2>/dev/null | grep -q "inet ${TARGET_IP}/"; then
      echo "$iface"
      return 0
    fi
  done < <(list_candidates)

  while IFS= read -r iface; do
    iface_ok "$iface" || continue
    echo "$iface"
    return 0
  done < <(list_candidates)
  return 1
}

IFACE="$(pick_iface)" || {
  echo "No PC USB Ethernet interface is UP (check cable to PC)."
  echo "Skipped Quectel ECM / cellular enx* if present."
  ip -br link || true
  exit 1
}

if ip addr show dev "$IFACE" 2>/dev/null | grep -q "inet ${TARGET_IP}/"; then
  echo "OK: ${TARGET_IP} already on ${IFACE}"
  ip -4 addr show dev "$IFACE"
  exit 0
fi

PW="${AXONYX_SUDO_PW:-radxa}"
echo "$PW" | sudo -S ip addr flush dev "$IFACE" 2>/dev/null || true
echo "$PW" | sudo -S ip addr add "${TARGET_IP}/${TARGET_PREFIX}" dev "$IFACE"
echo "$PW" | sudo -S ip link set "$IFACE" up
echo "Set ${TARGET_IP}/${TARGET_PREFIX} on ${IFACE}"
ip -4 addr show dev "$IFACE"
