#include <RadioLib.h>
#include "lora_crypto.h"
#include "nonce_tracker.h"

// --- Relay Mapping (Makerfabs 4-Ch LoRa Relay) ---
#define VALVE_PIN   4  // RELAY 1 (Butane Gas)
#define SPARK_PIN   3  // RELAY 2 (Spark Plug)
#define EXHAUST_PIN A3 // RELAY 3 (Vacuum Pump)

#define RELAY_ON  HIGH
#define RELAY_OFF LOW

// --- Radio Setup (RadioLib 4.0.3) ---
#define DIO0 2
#define DIO1 6
#define LORA_RST 9
#define LORA_CS 10
SX1278 radio = new Module(LORA_CS, DIO0, LORA_RST, DIO1);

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

void handle_fire_params(const int16_t* params) {
    if (fireState != FS_IDLE) {
        Serial.println(F("IGNORED: Gun is currently busy."));
        return;
    }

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
}

void emergency_stop() {
    fireState = FS_IDLE;
    digitalWrite(VALVE_PIN, RELAY_OFF);
    digitalWrite(SPARK_PIN, RELAY_OFF);
    digitalWrite(EXHAUST_PIN, RELAY_OFF);
    Serial.println(F("EMERGENCY STOP EXECUTED"));
}

void dispatch_packet(const ParsedPacket* pkt) {
    if (!nonce_tracker_on_accept(pkt->nonce)) {
        return;
    }

    if (pkt->cmd == CMD_FIRE) {
        handle_fire_params(pkt->params);
    } else if (pkt->cmd == CMD_STOP) {
        emergency_stop();
    }
}

void fireTick() {
    if (fireState == FS_IDLE) return;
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
    Serial.begin(115200);
    pinMode(VALVE_PIN, OUTPUT);
    pinMode(SPARK_PIN, OUTPUT);
    pinMode(EXHAUST_PIN, OUTPUT);

    digitalWrite(VALVE_PIN, RELAY_OFF);
    digitalWrite(SPARK_PIN, RELAY_OFF);
    digitalWrite(EXHAUST_PIN, RELAY_OFF);

    nonce_tracker_init();

    Serial.print(F("[SX1278] Initializing ... "));
    int state = radio.begin(433.0, 125.0, 9, 7, SX127X_SYNC_WORD, 10, 8, 0);
    if (state == ERR_NONE) Serial.println(F("SUCCESS"));
    else while (true);
}

void loop() {
    // Same blocking pattern as original: radio.receive(str) with ERR_NONE check.
    // Use max length so RadioLib reads actual packet size from LoRa header (like String).
    int state = radio.receive(rxBuf, 255);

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
    }

    fireTick();
}
