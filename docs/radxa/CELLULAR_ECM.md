# Quectel EG800AK-CN — USB ECM cellular (Cubie)

## Model

- USB id `2c7c:6002`, driver `cdc_ether`
- Data iface is `enx*` (ECM), **not** `wwan0` / QMI / MBIM / ModemManager
- Bring-up: `AT+QNETDEVCTL=3,1,1` on the AT port (prefer `/dev/ttyUSB2`), then DHCP (~`192.168.43.100`)

## In-tree scripts

| Path | Role |
|------|------|
| `radxa/scripts/axonyx_cellular.py` | Loop: AT bridge, DHCP, `/run/axonyx-cellular.state`, hub reset after sustained `bridge=no-at` |
| `radxa/scripts/axonyx-cellular.service` | systemd unit (install on board) |
| `radxa/scripts/recover_quectel_ecm.sh` | One-shot parent **hub** authorized cycle + restart cellular |

Board-only copies of `axonyx-cellular` that pre-date this tree should be replaced from these files.

## AT hang → `bridge=no-at`

Ports can stay open while AT replies are empty. Prefer hub reset over modem-node `authorized` toggle (re-auth can fail with Protocol error and leave no `ttyUSB` / `enx*`).

```bash
sudo bash ~/radxa/scripts/recover_quectel_ecm.sh
# or let axonyx_cellular.py auto-hub-reset after AXONYX_AT_FAILS_BEFORE_HUB silent polls
```

## Do not steal ECM for PC USB Ethernet

`fix_usb_ethernet_ip.sh` assigns `192.168.137.64` for Field Bench ICS. It must **not** pick Quectel `enx*` / `2c7c:*` / `192.168.43.x`. Prefer `eth0` / `end0` / `end1` / `usb0`.

## Install on a board

```bash
scp radxa/scripts/axonyx_cellular.py radxa/scripts/recover_quectel_ecm.sh \
    radxa/scripts/axonyx-cellular.service radxa@192.168.137.64:~/radxa/scripts/
ssh radxa@192.168.137.64 'echo radxa | sudo -S cp ~/radxa/scripts/axonyx-cellular.service /etc/systemd/system/ && echo radxa | sudo -S systemctl daemon-reload && echo radxa | sudo -S systemctl enable --now axonyx-cellular'
```

Requires `pyserial` on the board (`pip install pyserial` or offline wheel during factory flash when that script is present on the PC).
