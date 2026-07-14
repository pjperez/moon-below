#ifdef __SDCC
#pragma bank 1
#endif
#include "generation_mask.h"

static void allow(uint8_t *allowed, uint8_t vocabulary_size, uint8_t token) {
    if (token < vocabulary_size) allowed[token] = 1u;
}

void generation_mask_look(uint8_t *allowed, uint8_t vocabulary_size,
                          const uint8_t *output, uint8_t output_length,
                          uint8_t current_room_token,
                          const GenerationMaskTokens *tokens)
                          GENERATION_MASK_BANKED {
    uint8_t i;
    for (i = 0; i < vocabulary_size; i++) allowed[i] = 0u;
    if (output_length == 0u) {
        allow(allowed, vocabulary_size, tokens->cold);
        allow(allowed, vocabulary_size, tokens->the);
    } else if (output_length >= 5u) {
        allow(allowed, vocabulary_size, tokens->dot);
    } else {
        uint8_t previous = output[output_length - 1u];
        if (previous == tokens->cold) {
            allow(allowed, vocabulary_size, tokens->shadows);
        } else if (previous == tokens->the) {
            allow(allowed, vocabulary_size, tokens->room);
            allow(allowed, vocabulary_size, current_room_token);
        } else if (previous == tokens->shadows) {
            allow(allowed, vocabulary_size, tokens->fill);
        } else if ((previous == tokens->room || previous == current_room_token) &&
                   output_length == 2u) {
            allow(allowed, vocabulary_size, tokens->waits);
        } else if (previous == tokens->fill) {
            allow(allowed, vocabulary_size, tokens->the);
        } else if (previous == tokens->waits) {
            allow(allowed, vocabulary_size, tokens->in);
        } else if (previous == tokens->in) {
            allow(allowed, vocabulary_size, tokens->silence);
        } else {
            allow(allowed, vocabulary_size, tokens->dot);
        }
    }
}
