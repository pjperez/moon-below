#ifndef GENERATION_MASK_H
#define GENERATION_MASK_H
#include <stdint.h>
#ifdef __SDCC
#include <gb/gb.h>
#define GENERATION_MASK_BANKED BANKED
#else
#define GENERATION_MASK_BANKED
#endif

typedef struct {
    uint8_t dot;
    uint8_t cold;
    uint8_t the;
    uint8_t shadows;
    uint8_t fill;
    uint8_t room;
    uint8_t waits;
    uint8_t in;
    uint8_t silence;
} GenerationMaskTokens;

void generation_mask_look(uint8_t *allowed, uint8_t vocabulary_size,
                          const uint8_t *output, uint8_t output_length,
                          uint8_t current_room_token,
                          const GenerationMaskTokens *tokens)
                          GENERATION_MASK_BANKED;
#endif
