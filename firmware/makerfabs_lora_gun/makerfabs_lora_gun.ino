#include <RadioLib.h>
#include "lora_crypto.h"
#include "lora_radio_config.h"
#include "nonce_tracker.h"
#include "hmmd_safety.h"
#include "gun_identity.h"

// --- Relay Mapping (Makerfabs 4-Ch LoRa Relay) ---
#define VALVE_PIN   4  // RELAY 1 (Butane Gas)
#define SPARK_PIN   3  // RELAY 2 (Spark Plug)
#define EXHAUST_PIN A3 // RELAY 3 (Vacuum Pump)
// RELAY 4 = A2 (unused). HMMD OT2 -> A2 via 4.7k resistor — see hmmd_safety.h

#define RELAY_ON  HIGH
#define RELAY_OFF LOW

// --- Radio Setup (RadioLib 4.0.3) ---
#if LORA_USE_SX1276
SX1276 radio = new Module(LORA_CS, LORA_DIO0, LORA_RST, LORA_DIO1);
#else
SX1278 radio = new Module(LORA_CS, LORA_DIO0, LORA_RST, LORA_DIO1);
#endif

static void lora_hardware_reset() {
    pinMode(LORA_RST, OUTPUT);
    digitalWrite(LORA_RST, HIGH);
    delay(10);
    digitalWrite(LORA_RST, LOW);
    delay(10);
    digitalWrite(LORA_RST, HIGH);
    delay(10);
}

// --- Sequence Parameters (overwritten by LoRa) ---
int p_purge = 2000, p_gas = 350, p_pulses = 6, p_gas_gap = 100;
int p_settle = 0, p_spark = 500, p_retries = 3, p_spark_gap = 300, p_exhaust = 15000;

enum FireState { FS_IDLE, FS_PURGE, FS_GAS_ON, FS_GAS_OFF, FS_SETTLE, FS_SPARK_ON, FS_SPARK_OFF, FS_EXHAUST };
FireState fireState = FS_IDLE;
unsigned long stateStartedAt = 0;
int gasPulseIdx = 0;
int sparkRetryIdx = 0;

// 255 = SX127X_MAX_PACKET_LENGTH — auto-detect length like original String receive
static uint8_t rxBuf[255];
static uint8_t plainBuf[LORA_PLAINTEXT_LEN];
static uint8_t ackWire[LORA_WIRE_LEN];
volatile bool rxFlag = false;

static bool lastAckValid = false;
static uint32_t lastAckNonce = 0;
static uint8_t lastAckCommand = 0;
static uint8_t lastAckStatus = ACK_STATUS_ERROR;

void setRxFlag(void) {
    rxFlag = true;
}

static void send_command_ack(uint32_t nonce, uint8_t ackedCmd, uint8_t status) {
    lora_build_ack_wire(
        ackWire,
        nonce,
        GUN_SLOT,
        ackedCmd,
        status,
        GUN_ID_HASH
    );

    /*
     * Give the Luckfox transmitter time to leave TX and enter RX. Without a
     * turnaround guard the first bytes of a fast ACK can be missed.
     */
    radio.standby();
    delay(60);
    int state = radio.transmit(ackWire, LORA_WIRE_LEN);
    if (state == ERR_NONE) {
        Serial.print(F("ACK TX nonce="));
        Serial.print(nonce);
        Serial.print(F(" cmd=0x"));
        Serial.print(ackedCmd, HEX);
        Serial.print(F(" status="));
        Serial.println(status);
    } else {
        Serial.print(F("ACK TX FAIL code="));
        Serial.println(state);
    }
    rxFlag = false;
    radio.startReceive();
}

static uint8_t handle_fire_params(const int16_t* params) {
    if (fireState != FS_IDLE) {
        Serial.println(F("IGNORED: Gun is currently busy."));
        return ACK_STATUS_BUSY;
    }

#if SAFETY_ENABLE
    if (safety_human_present()) {
        Serial.println(F("BLOCKED: human in safety zone (HMMD)"));
        return ACK_STATUS_SAFETY_BLOCKED;
    }
#endif

    p_purge     = params[0];
    p_gas       = params[1];
    p_pulses    = params[2];
    p_gas_gap   = params[3];
    p_settle    = params[4];
    p_spark     = params[5];
    p_retries   = params[6];
    p_spark_gap = params[7];
    p_exhaust   = params[8];

    Serial.println(F("--- SEQUENCE STARTED ---"));

    gasPulseIdx = 0;
    sparkRetryIdx = 0;
    digitalWrite(EXHAUST_PIN, RELAY_ON);
    fireState = FS_PURGE;
    stateStartedAt = millis();
    return ACK_STATUS_ACCEPTED;
}

void emergency_stop() {
    fireState = FS_IDLE;
    digitalWrite(VALVE_PIN, RELAY_OFF);
    digitalWrite(SPARK_PIN, RELAY_OFF);
    digitalWrite(EXHAUST_PIN, RELAY_OFF);
    Serial.println(F("EMERGENCY STOP EXECUTED"));
}

void dispatch_packet(const ParsedPacket* pkt) {
    // Ignore packets for another gun before updating this gun's nonce floor.
    if (pkt->cmd == CMD_FIRE && pkt->target_slot != GUN_SLOT) {
        Serial.print(F("IGNORED: FIRE for slot "));
        Serial.print(pkt->target_slot);
        Serial.print(F(" (this gun is slot "));
        Serial.print(GUN_SLOT);
        Serial.println(F(")"));
        return;
    }
    if (pkt->cmd == CMD_STOP && pkt->target_slot != GUN_SLOT_BROADCAST &&
        pkt->target_slot != GUN_SLOT) {
        return;
    }

    NonceDecision nonceDecision = nonce_tracker_classify(pkt->nonce);
    if (nonceDecision == NONCE_REJECT_STALE) {
        return;
    }

    if (nonceDecision == NONCE_DUPLICATE) {
        if (pkt->cmd == CMD_FIRE && lastAckValid &&
            pkt->nonce == lastAckNonce && pkt->cmd == lastAckCommand) {
            Serial.println(F("DUPLICATE: ACK again, no re-fire"));
            send_command_ack(lastAckNonce, lastAckCommand, lastAckStatus);
        }
        return;
    }

    if (pkt->cmd == CMD_FIRE) {
        uint8_t status = handle_fire_params(pkt->params);
        lastAckValid = true;
        lastAckNonce = pkt->nonce;
        lastAckCommand = pkt->cmd;
        lastAckStatus = status;
        send_command_ack(pkt->nonce, pkt->cmd, status);
    } else if (pkt->cmd == CMD_STOP) {
        // Broadcast STOP is deliberately not ACKed: multiple simultaneous gun
        // replies would collide. Luckfox repeats the same idempotent packet.
        emergency_stop();
    }
}

void fireTick() {
    if (fireState == FS_IDLE) return;

#if SAFETY_ENABLE
    if (safety_human_present()) {
        emergency_stop();
        Serial.println(F("ABORT: human entered zone during sequence"));
        return;
    }
#endif

    unsigned long elapsed = millis() - stateStartedAt;

    switch (fireState) {
        case FS_PURGE:
            if (elapsed >= (unsigned long)p_purge) {
                digitalWrite(VALVE_PIN, RELAY_ON);
                fireState = FS_GAS_ON;
                stateStartedAt = millis();
            }
            break;
        case FS_GAS_ON:
            if (elapsed >= (unsigned long)p_gas) {
                digitalWrite(VALVE_PIN, RELAY_OFF);
                gasPulseIdx++;
                if (gasPulseIdx < p_pulses) {
                    fireState = FS_GAS_OFF;
                } else {
                    if (p_settle > 0) fireState = FS_SETTLE;
                    else {
                        digitalWrite(SPARK_PIN, RELAY_ON);
                        fireState = FS_SPARK_ON;
                    }
                }
                stateStartedAt = millis();
            }
            break;
        case FS_GAS_OFF:
            if (elapsed >= (unsigned long)p_gas_gap) {
                digitalWrite(VALVE_PIN, RELAY_ON);
                fireState = FS_GAS_ON;
                stateStartedAt = millis();
            }
            break;
        case FS_SETTLE:
            if (elapsed >= (unsigned long)p_settle) {
                digitalWrite(SPARK_PIN, RELAY_ON);
                fireState = FS_SPARK_ON;
                stateStartedAt = millis();
            }
            break;
        case FS_SPARK_ON:
            if (elapsed >= (unsigned long)p_spark) {
                digitalWrite(SPARK_PIN, RELAY_OFF);
                sparkRetryIdx++;
                if (sparkRetryIdx < p_retries) {
                    fireState = FS_SPARK_OFF;
                } else {
                    fireState = FS_EXHAUST;
                }
                stateStartedAt = millis();
            }
            break;
        case FS_SPARK_OFF:
            if (elapsed >= (unsigned long)p_spark_gap) {
                digitalWrite(SPARK_PIN, RELAY_ON);
                fireState = FS_SPARK_ON;
                stateStartedAt = millis();
            }
            break;
        case FS_EXHAUST:
            if (elapsed >= (unsigned long)p_exhaust) {
                digitalWrite(EXHAUST_PIN, RELAY_OFF);
                fireState = FS_IDLE;
                Serial.println(F("--- SEQUENCE COMPLETE ---"));
            }
            break;
        default:
            break;
    }
}

void setup() {
    // HMMD OT2: configure safety pin as INPUT before any other GPIO (5 V MCU, 3.3 V sensor).
    safety_init();

#if SERIAL_DEBUG
    Serial.begin(115200);
#endif
    pinMode(VALVE_PIN, OUTPUT);
    pinMode(SPARK_PIN, OUTPUT);
    pinMode(EXHAUST_PIN, OUTPUT);

    digitalWrite(VALVE_PIN, RELAY_OFF);
    digitalWrite(SPARK_PIN, RELAY_OFF);
    digitalWrite(EXHAUST_PIN, RELAY_OFF);

    nonce_tracker_init();
    Serial.print(F("GUN identity slot="));
    Serial.print(GUN_SLOT);
    Serial.print(F(" hash=0x"));
    Serial.println(GUN_ID_HASH, HEX);
    Serial.print(F("GUN ID (pair as): GN-"));
    for (int shift = 28; shift >= 0; shift -= 4) {
        Serial.print((GUN_ID_HASH >> shift) & 0xF, HEX);
    }
    Serial.println();

    lora_hardware_reset();

    Serial.print(F("[LoRa] "));
#if LORA_USE_SX1276
    Serial.print(F("RFM95W/SX1276 "));
#else
    Serial.print(F("RFM98W/SX1278 "));
#endif
    Serial.print(LORA_FREQ_MHZ, 1);
    Serial.print(F(" MHz init ... "));
    int state = radio.begin(
        LORA_FREQ_MHZ,
        LORA_BW_KHZ,
        LORA_SF,
        LORA_CR,
        SX127X_SYNC_WORD,
        LORA_TX_DBM,
        LORA_PREAMBLE,
        0
    );
    if (state == ERR_NONE) {
        Serial.println(F("SUCCESS"));
    } else {
        Serial.print(F("FAIL code="));
        Serial.println(state);
        Serial.println(F("Hint: -12=SPI fail. Try stock Makerfabs LoraReceiver.ino to test board."));
        while (true);
    }

    radio.setDio0Action(setRxFlag);
    state = radio.startReceive();
    if (state != ERR_NONE) {
        Serial.print(F("startReceive FAIL code="));
        Serial.println(state);
    }
#if SAFETY_ENABLE
    Serial.println(F("SAFETY: HMMD enabled (OT2 on SAFETY_PIN)"));
#else
    Serial.println(F("SAFETY: disabled — set SAFETY_ENABLE 1 when HMMD wired"));
#endif
}

void loop() {
    // Non-blocking RX so fireTick() runs during long purge/spark/exhaust timings.
    if (rxFlag) {
        rxFlag = false;
        int state = radio.readData(rxBuf, 255);
        if (state == ERR_NONE) {
            size_t pktLen = radio.getPacketLength();
            Serial.print(F("Received len="));
            Serial.println(pktLen);
            if (pktLen == LORA_WIRE_LEN) {
                ParsedPacket pkt;
                lora_decrypt_packet(rxBuf, plainBuf);
                if (lora_parse_plain(plainBuf, &pkt)) {
                    dispatch_packet(&pkt);
                } else {
                    Serial.println(F("BAD_PACKET"));
                }
            } else {
                Serial.println(F("IGNORED: not a secure packet"));
            }
        } else {
            Serial.print(F("RX error code="));
            Serial.println(state);
        }
        radio.startReceive();
    }

    fireTick();
    safety_log_periodic();
}
