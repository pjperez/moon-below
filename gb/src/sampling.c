#ifdef __SDCC
#pragma bank 1
#endif
#include "sampling.h"

uint16_t sampling_prng_next(uint16_t *state) SAMPLING_BANKED {
    uint16_t value = *state ? *state : 1u;
    value ^= (uint16_t)(value << 7);
    value ^= (uint16_t)(value >> 9);
    value ^= (uint16_t)(value << 8);
    *state = value;
    return value;
}

uint8_t sampling_select(const int16_t *logits, uint8_t vocabulary_size,
                        const uint8_t *allowed, uint16_t *seed,
                        uint8_t k, uint8_t temperature,
                        uint8_t *top_tokens, int16_t *top_logits,
                        uint8_t *top_count) SAMPLING_BANKED {
    static uint8_t tokens[5];
    static int16_t scores[5];
    static const uint8_t cold[5] = {16, 4, 1, 1, 1};
    static const uint8_t balanced[5] = {8, 4, 2, 1, 1};
    static const uint8_t warm[5] = {5, 4, 3, 2, 1};
    const uint8_t *weights = temperature == 0u ? cold :
                             (temperature >= 2u ? warm : balanced);
    uint8_t count = 0, token, i;
    uint16_t total = 0, roll;
    if (k == 0u) k = 1u;
    if (k > 5u) k = 5u;
    for (token = 0; token < vocabulary_size; token++) {
        int16_t score;
        uint8_t position;
        if (!allowed[token]) continue;
        score = logits[token]; position = count;
        while (position != 0u &&
               (score > scores[position - 1u] ||
                (score == scores[position - 1u] && token < tokens[position - 1u])))
            position--;
        if (position >= k) continue;
        if (count < k) count++;
        for (i = (uint8_t)(count - 1u); i > position; i--) {
            tokens[i] = tokens[i - 1u]; scores[i] = scores[i - 1u];
        }
        tokens[position] = token; scores[position] = score;
    }
    for (i = 0; i < count; i++) {
        if (top_tokens) top_tokens[i] = tokens[i];
        if (top_logits) top_logits[i] = scores[i];
        total = (uint16_t)(total + weights[i]);
    }
    if (top_count) *top_count = count;
    if (count == 0u) return 0u;
    if (count == 1u) return tokens[0];
    roll = (uint16_t)(sampling_prng_next(seed) % total);
    for (i = 0; i < count; i++) {
        if (roll < weights[i]) return tokens[i];
        roll = (uint16_t)(roll - weights[i]);
    }
    return tokens[0];
}
