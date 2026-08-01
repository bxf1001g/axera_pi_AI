#ifndef GUN_IDENTITY_H
#define GUN_IDENTITY_H

/*
 * Provision a unique slot (0..7) and public ID hash for every gun.
 *
 * For the first gun keep slot 0. Before flashing another gun, assign the next
 * free slot. GUN_ID_HASH is diagnostic identity included in ACK packets; it is
 * not a secret.
 */
#ifndef GUN_SLOT
#define GUN_SLOT 0
#endif

#ifndef GUN_ID_HASH
#define GUN_ID_HASH 0x00000001UL
#endif

#if GUN_SLOT < 0 || GUN_SLOT > 7
#error "GUN_SLOT must be between 0 and 7"
#endif

#define GUN_SLOT_BROADCAST 0xFF

#endif
