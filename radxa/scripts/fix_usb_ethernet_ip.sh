#!/bin/bash
# Assign static USB-Ethernet IP on Cubie (PC ICS side is usually 192.168.137.1).
set -euo pipefail

TARGET_IP="${CUBIE_USB_IP:-192.168.137.64}"
TARGET_PREFIX="${CUBIE_USB_PREFIX:-24}"

pick_iface() {
  local iface state
    for iface in eth0 end1 end0 usb0 enx*; do
    [ -d "/sys/class/net/$iface" ] || continue
    [ "$iface" = "lo" ] || [ "$iface" = "wlan0" ] && continue
    state="$(cat "/sys/class/net/$iface/operstate" 2>/dev/null || echo down)"
    [ "$state" = "up" ] || continue
    if ip addr show dev "$iface" 2>/dev/null | grep -q "inet ${TARGET_IP}/"; then
      echo "$iface"
      return 0
    fi
  done
    for iface in eth0 end1 end0 usb0 enx*; do
    [ -d "/sys/class/net/$iface" ] || continue
    [ "$iface" = "lo" ] || [ "$iface" = "wlan0" ] && continue
    state="$(cat "/sys/class/net/$iface/operstate" 2>/dev/null || echo down)"
    [ "$state" = "up" ] || continue
    echo "$iface"
    return 0
  done
  return 1
}

IFACE="$(pick_iface)" || {
  echo "No USB Ethernet interface is UP (check cable to PC)."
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
