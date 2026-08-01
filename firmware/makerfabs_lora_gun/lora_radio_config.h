#ifndef LORA_RADIO_CONFIG_H
#define LORA_RADIO_CONFIG_H

/*
 * Makerfabs 4-Ch LoRa Relay radio variants (same PCB pins on V1/V2):
 *
 *   433 MHz board — RFM98W / SX1278
 *   868 MHz board — RFM95W / SX1276  (back label: "RFM95W 868MHz", V2)
 *
 * Pins match Makerfabs LoraReceiver.ino: CS=10, RST=9, DIO0=2.
 *
 * Override at compile time, e.g.:
 *   -DLORA_FREQ_MHZ_INT=433 -DLORA_USE_SX1276=0   // legacy 433 gun
 */

#ifndef LORA_FREQ_MHZ_INT
#define LORA_FREQ_MHZ_INT 868
#endif

#ifndef LORA_USE_SX1276
#if LORA_FREQ_MHZ_INT >= 800
#define LORA_USE_SX1276 1
#else
#define LORA_USE_SX1276 0
#endif
#endif

#define LORA_FREQ_MHZ ((float)LORA_FREQ_MHZ_INT)

#define LORA_CS   10
#define LORA_RST  9
#define LORA_DIO0 2
#define LORA_DIO1 RADIOLIB_NC

#define LORA_BW_KHZ   125.0f
#define LORA_SF       9
#define LORA_CR       7
#define LORA_TX_DBM   10
#define LORA_PREAMBLE 8

#endif
