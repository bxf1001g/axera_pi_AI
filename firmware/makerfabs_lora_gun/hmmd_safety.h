#pragma once

#include <Arduino.h>

// Waveshare HMMD mmWave — OT2: HIGH = human present, LOW = clear (3.3 V logic ONLY)
// https://www.waveshare.com/wiki/HMMD_mmWave_Sensor
//
// === Makerfabs 4-Ch LoRa Relay — CRITICAL (read before wiring) ===
//
// 1. HMMD power: ONLY the "3U3" pad on the programming header (measure 3.0–3.6 V).
//    NEVER 5 V / 12 V relay supply, NEVER "5V" anywhere on the board.
//
// 2. Do NOT use USB-TTL RX / TX / DTR for the sensor after flashing.
//    Those pins are for Serial upload/debug. Production uses OT2 only.
//
// 3. Makerfabs MCU runs at 5 V. OT2 is 3.3 V max — use a 4.7 kΩ series resistor:
//      HMMD OT2 ----[4.7k]---- SAFETY_PIN (MCU side)
//    Never drive SAFETY_PIN as OUTPUT while HMMD is connected.
//
// 4. Do NOT use D5 (STATUS LED) unless you remove the LED and keep pin INPUT-only.
//    Default SAFETY_PIN is A2 (relay CH4 unused). Solder near Q4, MCU side of Q4.
//
// 5. Silkscreen "D5" by relays = flyback diode part label, NOT a GPIO pad.
//
#ifndef SAFETY_PIN
#define SAFETY_PIN A2
#endif

#ifndef SERIAL_DEBUG
#define SERIAL_DEBUG 1
#endif

#ifndef SAFETY_ENABLE
#define SAFETY_ENABLE 0
#endif

#ifndef SAFETY_DEBOUNCE_MS
#define SAFETY_DEBOUNCE_MS 150
#endif

inline void safety_init() {
#if SAFETY_ENABLE
    // INPUT only — never OUTPUT on this pin when HMMD OT2 is wired (3.3 V IO).
    pinMode(SAFETY_PIN, INPUT);
#if SERIAL_DEBUG
    delay(5);
    Serial.print(F("SAFETY: OT2 boot="));
    Serial.println(digitalRead(SAFETY_PIN) == HIGH
        ? F("HIGH (human or floating)")
        : F("LOW (clear)"));
#endif
#endif
}

inline bool safety_human_present() {
#if !SAFETY_ENABLE
    return false;
#else
    static bool stable = false;
    static bool last_raw = false;
    static unsigned long changed_at = 0;

    bool raw = digitalRead(SAFETY_PIN) == HIGH;
    if (raw != last_raw) {
        last_raw = raw;
        changed_at = millis();
    }
    if ((unsigned long)(millis() - changed_at) >= SAFETY_DEBOUNCE_MS) {
        stable = raw;
    }
    return stable;
#endif
}

inline void safety_log_periodic() {
#if SAFETY_ENABLE
    static unsigned long last_log = 0;
    unsigned long now = millis();
    if ((unsigned long)(now - last_log) < 2000) {
        return;
    }
    last_log = now;
    Serial.println(safety_human_present() ? F("SAFETY: HUMAN") : F("SAFETY: CLEAR"));
#endif
}
