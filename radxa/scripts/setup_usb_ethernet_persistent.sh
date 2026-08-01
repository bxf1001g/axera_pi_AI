#!/bin/bash
# Make USB-Ethernet IP persistent across reboots (Debian on Cubie A7S).
# Run once after you regain SSH (HDMI keyboard or when link returns):
#   bash ~/radxa/scripts/setup_usb_ethernet_persistent.sh
set -euo pipefail

TARGET_IP="${CUBIE_USB_IP:-192.168.137.64}"
TARGET_PREFIX="${CUBIE_USB_PREFIX:-24}"
PW="${AXONYX_SUDO_PW:-radxa}"

pick_iface() {
  local iface state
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
  echo "No USB Ethernet UP. Plug PC cable, wait 10s, run:"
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
bash "$(dirname "$0")/fix_usb_ethernet_ip.sh"
echo "Persistent USB IP configured on ${IFACE} -> ${TARGET_IP}/${TARGET_PREFIX}"
ip -4 addr show dev "$IFACE"
