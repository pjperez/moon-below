#ifndef SAMPLING_H
#define SAMPLING_H
#include <stdint.h>
#ifdef __SDCC
#include <gb/gb.h>
#define SAMPLING_BANKED BANKED
#else
#define SAMPLING_BANKED
#endif

uint16_t sampling_prng_next(uint16_t *state) SAMPLING_BANKED;
uint8_t sampling_select(const int16_t *logits, uint8_t vocabulary_size,
                        const uint8_t *allowed, uint16_t *seed,
                        uint8_t k, uint8_t temperature,
                        uint8_t *top_tokens, int16_t *top_logits,
                        uint8_t *top_count) SAMPLING_BANKED;
#endif
