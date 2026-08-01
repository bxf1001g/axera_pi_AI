# LoRa protocol v2 (contract)

**Owner:** Firmware agent implements RX/TX · Vision agent implements Python side in `lora_protocol.py`  
**Wire format unchanged:** 48 bytes = IV(16) + AES-128-CBC ciphertext(32)

---

## Plaintext layout (32 bytes, little-endian)

```
Offset  Size  Field
0       1     cmd
1       4     nonce (uint32)
5       1     target_slot (0–7 bound gun, 0xFF = broadcast/all)
6       18    payload (cmd-specific)
24      8     padding (zeros)
```

### FIRE (0x01) — Vision → Gun

- `target_slot`: gun slot index
- Bytes 6–23: nine int16 params `(pf, gf, gp, gg, sd, sk, sr, sg, ex)` — same order as v1

Gun ignores FIRE unless `target_slot == my_slot`. Broadcast FIRE is forbidden;
`0xFF` is reserved for STOP.

### STOP (0x02) — Vision → All

- `target_slot`: `0xFF`
- All guns execute emergency stop.

### HELLO (0x10) — Gun → Vision (beacon every ~3s when powered)

Payload bytes 6–23:

```
4 bytes  gun_id hash (CRC32 of "GN-xxxxxxxx" string, uint32)
1 byte   firmware major
1 byte   firmware minor
1 byte   state: 0=unbound, 1=bound
1 byte   slot (if bound, else 0xFF)
2 bytes  reserved
```

Vision maps hash → full `GN-` string via discovered table + admin preload.

### BIND (0x11) — Vision → Gun

- `target_slot`: assigned slot 0–7
- Bytes 6–9: gun_id hash (must match receiving gun)
- Bytes 10–13: vision_id hash (CRC32 of VN- string)
- Gun stores slot + vision_id in EEPROM, sets state=bound, sends ACK.

### PARAM (0x12) — Vision → Gun

- `target_slot`: target gun
- Bytes 6–23: nine int16 params (same as FIRE, no fire)

### ACK (0x13) — Gun → Vision

- Header nonce (bytes 1–4): original command nonce / transaction ID
- Header target_slot (byte 5): responding gun slot
- Byte 6: acknowledged command
- Byte 7: status (0=accepted, 1=busy, 2=error, 3=safety_blocked)
- Bytes 8–11: gun_id hash

### Reliable delivery and duplicate safety

- Targeted FIRE requires an encrypted ACK from the addressed gun.
- Luckfox builds one encrypted command packet and retransmits that **same packet
  with the same nonce** when an ACK is not received.
- Default policy is three total attempts with a short randomized backoff.
- A gun executes a new nonce once, caches the result, and ACKs immediately.
- If it receives the same nonce/command again, it must **not execute again**;
  it only retransmits the cached ACK.
- Older nonces are rejected as replay attacks without ACK.
- Broadcast STOP is idempotent and is transmitted three times; guns do not ACK
  broadcast STOP because simultaneous replies from multiple guns would collide.
- A FIRE packet for another slot is ignored before nonce tracking.

### Multi-gun addressing

- One Vision/Luckfox radio can control slots 0–7 on the same LoRa channel.
- Every actuator must have a unique slot within its vision-node deployment.
- Only the actuator whose slot matches `target_slot` executes FIRE and sends ACK.
- `target_slot=0xFF` is reserved for broadcast STOP.
- The initial implementation provisions `GUN_SLOT` and `GUN_ID_HASH` in each
  gun firmware build. Dynamic HELLO/BIND provisioning remains the next phase.

---

## Command codes

| Code | Name | Direction |
|------|------|-----------|
| 0x01 | FIRE | Vision → Gun |
| 0x02 | STOP | Vision → All |
| 0x10 | HELLO | Gun → Vision |
| 0x11 | BIND | Vision → Gun |
| 0x12 | PARAM | Vision → Gun |
| 0x13 | ACK | Gun → Vision |
| 0x14 | SAFETY_STATUS | Gun → Vision (optional, future) |

### ACK status byte (byte 11)

| Value | Meaning |
|-------|---------|
| 0 | ok |
| 1 | busy |
| 2 | error |
| 3 | safety_blocked — human in HMMD zone (proposed) |

### Actuator human safety (HMMD mmWave)

Each gun may mount a **Waveshare HMMD** sensor (OT2 → MCU GPIO). Firmware blocks FIRE and aborts active sequences when a person is in the muzzle danger zone. See `docs/ACTUATOR_SAFETY.md`. Vision does not gate FIRE on human detect — safety is local on the gun.


Existing FIRE without slot byte is deprecated. Vision must send v2 layout; firmware v2 required for multi-gun.

Python constants to add in `lora_protocol.py`:

```python
CMD_HELLO = 0x10
CMD_BIND = 0x11
CMD_PARAM = 0x12
CMD_ACK = 0x13
SLOT_BROADCAST = 0xFF
```

---

## Change process

1. Edit this file first.
2. Firmware + Vision agents implement in same PR wave or Vision stubs until hardware ready.
3. Log in `docs/agents/STATUS.md`.
