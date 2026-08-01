#ifndef NONCE_TRACKER_H
#define NONCE_TRACKER_H

#include <Arduino.h>
#include <EEPROM.h>

#define NONCE_EEPROM_ADDR 0
#define NONCE_EEPROM_THRESHOLD 50

static uint32_t last_valid_nonce;
static uint32_t eeprom_saved_value;
static uint32_t eeprom_write_gate;

enum NonceDecision {
    NONCE_ACCEPT_NEW,
    NONCE_DUPLICATE,
    NONCE_REJECT_STALE
};

static uint32_t nonce_eeprom_read_u32(int addr) {
    uint32_t v = 0;
    for (uint8_t i = 0; i < 4; i++) {
        v |= ((uint32_t)EEPROM.read(addr + i)) << (8 * i);
    }
    if (v == 0xFFFFFFFFUL) {
        return 0;
    }
    return v;
}

static void nonce_eeprom_write_u32(int addr, uint32_t v) {
    for (uint8_t i = 0; i < 4; i++) {
        EEPROM.update(addr + i, (uint8_t)((v >> (8 * i)) & 0xFF));
    }
}

static void nonce_tracker_init() {
    eeprom_saved_value = nonce_eeprom_read_u32(NONCE_EEPROM_ADDR);
    last_valid_nonce = eeprom_saved_value;
    eeprom_write_gate = eeprom_saved_value + NONCE_EEPROM_THRESHOLD;
    Serial.print(F("NONCE boot floor="));
    Serial.print(eeprom_saved_value);
    Serial.print(F(" gate="));
    Serial.println(eeprom_write_gate);
}

static NonceDecision nonce_tracker_classify(uint32_t nonce) {
    if (nonce == last_valid_nonce) {
        Serial.println(F("NONCE DUPLICATE"));
        return NONCE_DUPLICATE;
    }
    if (nonce < last_valid_nonce) {
        Serial.println(F("REPLAY_REJECTED"));
        return NONCE_REJECT_STALE;
    }

    last_valid_nonce = nonce;

    /*
     * Sender nonces normally start from Unix time, so they can jump far past
     * the initial gate. Use >= rather than equality and persist the accepted
     * value (never a future value that would reject valid commands on reboot).
     */
    if (last_valid_nonce >= eeprom_write_gate) {
        eeprom_saved_value = last_valid_nonce;
        nonce_eeprom_write_u32(NONCE_EEPROM_ADDR, eeprom_saved_value);
        eeprom_write_gate = eeprom_saved_value + NONCE_EEPROM_THRESHOLD;
        Serial.print(F("EEPROM_CHKPT nonce="));
        Serial.print(last_valid_nonce);
        Serial.print(F(" saved="));
        Serial.println(eeprom_saved_value);
    }

    Serial.println(F("NONCE OK"));
    return NONCE_ACCEPT_NEW;
}

#endif
