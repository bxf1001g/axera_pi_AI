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

// Must match lora_protocol.py LORA_AES_KEY
static const uint8_t LORA_AES_KEY[16] PROGMEM = {
    0x41, 0x78, 0x6F, 0x6E, 0x79, 0x78, 0x42, 0x69,
    0x72, 0x64, 0x52, 0x65, 0x70, 0x65, 0x6C, 0x31
};

struct ParsedPacket {
    uint8_t cmd;
    uint32_t nonce;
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

static bool lora_parse_plain(const uint8_t* plain32, ParsedPacket* out) {
    out->cmd = plain32[0];
    out->nonce = (uint32_t)plain32[1]
               | ((uint32_t)plain32[2] << 8)
               | ((uint32_t)plain32[3] << 16)
               | ((uint32_t)plain32[4] << 24);

    for (uint8_t i = 0; i < 9; i++) {
        uint8_t off = 5 + (i * 2);
        out->params[i] = (int16_t)((uint16_t)plain32[off] | ((uint16_t)plain32[off + 1] << 8));
    }
    return (out->cmd == CMD_FIRE || out->cmd == CMD_STOP);
}

#endif
