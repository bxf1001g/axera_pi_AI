# Quick test — Vision local API (on Pi or dev PC with LORA_MOCK=1)

```bash
export LORA_MOCK=1
export AXONYX_PAIRING_CODE=TXE1-7K2M
python axera_pi_sample.py
```

## Pair (no auth)

```bash
curl -s -X POST http://127.0.0.1:8080/api/pair/validate \
  -H "Content-Type: application/json" \
  -d '{"vision_id":"VN-A3F29C10","pairing_code":"TXE1-7K2M"}'

# Copy pair_ticket from the validate response into complete.
curl -s -X POST http://127.0.0.1:8080/api/pair/complete \
  -H "Content-Type: application/json" \
  -d '{"vision_id":"VN-A3F29C10","operator_name":"Raj","pair_ticket":"<pair_ticket>"}'
```

Save `session_token` from the response.

## Simulate gun discovery (dev, no LoRa RX)

```bash
curl -s -X POST "http://127.0.0.1:8080/api/dev/simulate-hello?dev=1" \
  -H "Content-Type: application/json" \
  -d '{"gun_id":"GN-0042B1A2","rssi":-65}'
```

## Authenticated calls

```bash
TOKEN="<session_token>"

curl -s http://127.0.0.1:8080/api/guns/discovered \
  -H "Authorization: Bearer $TOKEN"

curl -s -X POST http://127.0.0.1:8080/api/guns/pair \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"gun_id":"GN-0042B1A2"}'

curl -s -X POST http://127.0.0.1:8080/api/guns/GN-0042B1A2/test-fire \
  -H "Authorization: Bearer $TOKEN"
```

On Windows dev without SPI, set `LORA_MOCK=1` — packets are built and logged but not transmitted.

Environment variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `AXONYX_VISION_ID` | `VN-A3F29C10` | Vision node id |
| `AXONYX_PAIRING_CODE` | `TXE1-7K2M` | Mobile setup secret |
| `AXONYX_DATA_DIR` | `./vision_data` | Gun store persistence |
| `LORA_MOCK` | off | Skip SPI TX (dev) |
