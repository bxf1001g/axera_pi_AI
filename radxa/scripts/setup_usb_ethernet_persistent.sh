#!/bin/bash
# Make USB-Ethernet IP persistent across reboots (Debian on Cubie A7S).
# Run once after you regain SSH (HDMI keyboard or when link returns):
#   bash ~/radxa/scripts/setup_usb_ethernet_persistent.sh
#
# Same iface rules as fix_usb_ethernet_ip.sh — never pin Quectel ECM.
set -euo pipefail

TARGET_IP="${CUBIE_USB_IP:-192.168.137.64}"
TARGET_PREFIX="${CUBIE_USB_PREFIX:-24}"
PW="${AXONYX_SUDO_PW:-radxa}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

is_quectel_ecm() {
  local iface="$1" path vendor driver cur i
  path="$(readlink -f "/sys/class/net/${iface}/device" 2>/dev/null || true)"
  [ -n "$path" ] || return 1
  cur="$path"
  for i in 1 2 3 4 5 6; do
    if [ -f "${cur}/idVendor" ]; then
      vendor="$(tr '[:upper:]' '[:lower:]' < "${cur}/idVendor" | tr -d '[:space:]')"
      [ "$vendor" = "2c7c" ] && return 0
    fi
    cur="$(dirname "$cur")"
  done
  driver="$(basename "$(readlink -f "/sys/class/net/${iface}/device/driver" 2>/dev/null || true)" 2>/dev/null || true)"
  if [ "$driver" = "cdc_ether" ]; then
    case "$iface" in
      enx*) return 0 ;;
    esac
  fi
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

pick_iface() {
  local iface
  for iface in eth0 end0 end1 usb0; do
    iface_ok "$iface" || continue
    echo "$iface"
    return 0
  done
  shopt -s nullglob
  for iface in /sys/class/net/enx*; do
    iface="$(basename "$iface")"
    iface_ok "$iface" || continue
    echo "$iface"
    shopt -u nullglob
    return 0
  done
  shopt -u nullglob
  return 1
}

IFACE="$(pick_iface)" || {
  echo "No PC USB Ethernet UP. Plug PC cable, wait 10s, run:"
  echo "  bash ~/radxa/scripts/fix_usb_ethernet_ip.sh"
  exit 1
}

CONF="/etc/systemd/network/10-axonyx-usb.network"
TMP="/tmp/10-axonyx-usb.network"
cat >"$TMP" <<EOF
[Match]
Name=${IFACE}

[Network]
Address=${TARGET_IP}/${TARGET_PREFIX}
EOF

echo "$PW" | sudo -S cp "$TMP" "$CONF"
echo "$PW" | sudo -S chmod 644 "$CONF"
echo "$PW" | sudo -S systemctl enable systemd-networkd 2>/dev/null || true
echo "$PW" | sudo -S systemctl restart systemd-networkd 2>/dev/null || true
bash "${SCRIPT_DIR}/fix_usb_ethernet_ip.sh"
echo "Persistent USB IP configured on ${IFACE} -> ${TARGET_IP}/${TARGET_PREFIX}"
ip -4 addr show dev "$IFACE"
