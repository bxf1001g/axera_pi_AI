#ifndef LORA_CRYPTO_H
#define LORA_CRYPTO_H

#include <Arduino.h>
#include <AESLib.h>

#define LORA_PLAINTEXT_LEN 32
#define LORA_WIRE_LEN 48
#define LORA_IV_LEN 16
#define LORA_CIPHER_LEN 32

#define CMD_FIRE 0x01
#define CMD_STOP 0x02
#define CMD_ACK  0x13

#define ACK_STATUS_ACCEPTED       0x00
#define ACK_STATUS_BUSY           0x01
#define ACK_STATUS_ERROR          0x02
#define ACK_STATUS_SAFETY_BLOCKED 0x03

// Must match lora_protocol.py LORA_AES_KEY
static const uint8_t LORA_AES_KEY[16] PROGMEM = {
    0x41, 0x78, 0x6F, 0x6E, 0x79, 0x78, 0x42, 0x69,
    0x72, 0x64, 0x52, 0x65, 0x70, 0x65, 0x6C, 0x31
};

struct ParsedPacket {
    uint8_t cmd;
    uint32_t nonce;
    uint8_t target_slot;
    int16_t params[9];
};

static AESLib aesLib;

static bool lora_decrypt_packet(const uint8_t* wire48, uint8_t* plain32) {
    uint8_t key[16];
    memcpy_P(key, LORA_AES_KEY, 16);

    uint8_t iv[LORA_IV_LEN];
    memcpy(iv, wire48, LORA_IV_LEN);

    uint8_t cipher[LORA_CIPHER_LEN];
    memcpy(cipher, wire48 + LORA_IV_LEN, LORA_CIPHER_LEN);

    memcpy(plain32, cipher, LORA_CIPHER_LEN);
    aesLib.decrypt(plain32, LORA_CIPHER_LEN, plain32, key, 128, iv);
    return true;
}

static void lora_write_u32_le(uint8_t* dst, uint32_t value) {
    dst[0] = (uint8_t)(value & 0xFF);
    dst[1] = (uint8_t)((value >> 8) & 0xFF);
    dst[2] = (uint8_t)((value >> 16) & 0xFF);
    dst[3] = (uint8_t)((value >> 24) & 0xFF);
}

static void lora_fill_ack_iv(uint8_t* iv, uint32_t nonce) {
    // ACK IV must be different for every transmission. A small xorshift PRNG
    // seeded from timer jitter is sufficient for IV uniqueness on this MCU.
    uint32_t x = micros() ^ nonce ^ 0xA5C39E71UL;
    for (uint8_t i = 0; i < LORA_IV_LEN; i++) {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        iv[i] = (uint8_t)(x & 0xFF);
    }
}

static bool lora_build_ack_wire(
    uint8_t* wire48,
    uint32_t command_nonce,
    uint8_t gun_slot,
    uint8_t acked_cmd,
    uint8_t status,
    uint32_t gun_id_hash
) {
    uint8_t key[16];
    memcpy_P(key, LORA_AES_KEY, 16);

    uint8_t plain[LORA_PLAINTEXT_LEN];
    memset(plain, 0, sizeof(plain));
    plain[0] = CMD_ACK;
    lora_write_u32_le(plain + 1, command_nonce);
    plain[5] = gun_slot;
    plain[6] = acked_cmd;
    plain[7] = status;
    lora_write_u32_le(plain + 8, gun_id_hash);

    uint8_t iv[LORA_IV_LEN];
    lora_fill_ack_iv(iv, command_nonce);
    memcpy(wire48, iv, LORA_IV_LEN);
    aesLib.encrypt(
        plain,
        LORA_PLAINTEXT_LEN,
        wire48 + LORA_IV_LEN,
        key,
        128,
        iv
    );
    return true;
}

static bool lora_parse_plain(const uint8_t* plain32, ParsedPacket* out) {
    out->cmd = plain32[0];
    out->nonce = (uint32_t)plain32[1]
               | ((uint32_t)plain32[2] << 8)
               | ((uint32_t)plain32[3] << 16)
               | ((uint32_t)plain32[4] << 24);
    out->target_slot = plain32[5];

    for (uint8_t i = 0; i < 9; i++) {
        uint8_t off = 6 + (i * 2);
        out->params[i] = (int16_t)((uint16_t)plain32[off] | ((uint16_t)plain32[off + 1] << 8));
    }
    return (out->cmd == CMD_FIRE || out->cmd == CMD_STOP);
}

#endif
