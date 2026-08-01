# File ownership (agents must not cross these lines)

Edit only your column. Shared docs require a note in `STATUS.md` when changed.

| Path | Owner | Notes |
|------|-------|-------|
| `radxa/**` | **Vision** | Cubie A7S — thunder_server, diag tool, LoRa, NPU |
| `training/radxa/**` | **Vision** | Cubie ONNX/NPU export artifacts |
| `firmware/makerfabs_lora_gun/**` | **Firmware** | Arduino/C++, EEPROM bind |
| `lora_protocol.py` | **Vision** | Python LoRa pack/encrypt; Firmware reads mirrored C headers |
| `vision/**` | **Vision** | REST API shared with `radxa/thunder_server.py` |
| `config.example.yaml`, `config.yaml` | **Vision** | gitignore secrets in config.yaml |
| `docs/VISION_API.md` | **Vision** proposes, **Mobile** reviews | API contract |
| `docs/LORA_PROTOCOL_V2.md` | **Firmware** + **Vision** | Protocol contract |
| `docs/agents/STATUS.md` | **Everyone** | Append-only progress |
| `_archive/**` | **Frozen** | Luckfox, Flutter app, old training — do not edit |

## Frozen (in `_archive/`)

Luckfox, `app/thunder/`, AgroSense, Axera/Pulsar2 training, root ONNX/PT blobs. Restore from `_archive/` only if explicitly asked.

## Forbidden cross-edits

- Mobile must **not** change `lora_protocol.py` or firmware.
- Firmware must **not** change Flutter or admin UI.
- Vision must **not** redesign mobile screens (only API).
- Admin must **not** embed LoRa or camera logic — metadata and QR only.

## Shared dependency files

If Vision changes `docs/VISION_API.md`, Mobile updates `HttpThunderApi` in a **separate commit** on its branch after merge.
