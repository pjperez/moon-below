#ifndef ADVENTURE_PREFIX_CACHE_H
#define ADVENTURE_PREFIX_CACHE_H
#include <stdint.h>
#include <gb/gb.h>
uint8_t adventure_prefix_kv(uint8_t position, uint8_t token,
                            int16_t *key, int16_t *value) BANKED;
#endif
