#pragma bank 1
#include <stdint.h>
#include "generation.h"
#include "model_weights.h"
#include "sampling.h"
#include "transformer.h"

volatile uint16_t adventure_trace_seed_before[10];
volatile uint16_t adventure_trace_seed_after[10];
volatile uint8_t adventure_trace_candidate_count[10];
volatile uint8_t adventure_trace_candidate_tokens[40];
volatile int16_t adventure_trace_candidate_scores[40];
volatile uint8_t adventure_trace_selected[10];
volatile uint8_t adventure_trace_mask_count[10];
volatile uint16_t adventure_trace_mask_hash[10];

uint8_t generation_sample_masked(const uint8_t *allowed, uint16_t *seed,
                                 uint8_t k, uint8_t temperature,
                                 uint8_t *top_tokens, int16_t *top_scores,
                                 uint8_t *top_count,
                                 uint8_t token_index) BANKED {
    uint8_t i, base = (uint8_t)(token_index * 4u);
    uint16_t seed_before = *seed;
    uint8_t selected = sampling_select(tf_logits_data(), VOCAB, allowed, seed,
        k, temperature, top_tokens, top_scores, top_count);
    if (top_scores && top_count)
        for (i = 0; i < *top_count; i++) top_scores[i] = tf_score(top_tokens[i]);
    adventure_trace_seed_before[token_index] = seed_before;
    adventure_trace_seed_after[token_index] = *seed;
    adventure_trace_candidate_count[token_index] = *top_count;
    adventure_trace_selected[token_index] = selected;
    for (i = 0; i < *top_count; i++) {
        adventure_trace_candidate_tokens[base + i] = top_tokens[i];
        adventure_trace_candidate_scores[base + i] = top_scores[i];
    }
    return selected;
}

void generation_trace_reset(void) BANKED {
    uint8_t i;
    for (i = 0; i < 10u; i++) adventure_trace_candidate_count[i] = 0u;
}

void generation_trace_mask(uint8_t token_index, const uint8_t *allowed,
                           uint8_t vocabulary_size) BANKED {
    uint8_t i, count = 0u;
    uint16_t hash = 0x51A7u;
    for (i = 0; i < vocabulary_size; i++) {
        if (allowed[i]) {
            count++;
            hash = (uint16_t)((hash << 5) ^ (hash >> 2) ^ (i + 1u));
        }
    }
    adventure_trace_mask_count[token_index] = count;
    adventure_trace_mask_hash[token_index] = hash;
}

uint8_t generation_attention_buckets(uint8_t *buckets,
                                     uint8_t capacity) BANKED {
    uint8_t length = tf_seqlen() < capacity ? tf_seqlen() : capacity;
    uint8_t maximum = 0, i;
    for (i = 0; i < length; i++) {
        uint8_t value = tf_prob((uint8_t)(length - 1u), i);
        if (value > maximum) maximum = value;
    }
    for (i = 0; i < length; i++) {
        uint8_t value = tf_prob((uint8_t)(length - 1u), i);
        uint16_t scaled = (uint16_t)value * 4u;
        buckets[i] = value == 0u ? 0u :
                     (scaled < maximum ? 1u :
                     (scaled < (uint16_t)maximum * 3u ? 2u : 3u));
    }
    return length;
}

uint16_t generation_attention_checksum(void) BANKED {
    uint8_t length = tf_seqlen(), i;
    uint16_t checksum = 0;
    for (i = 0; i < length; i++) {
        uint8_t value = tf_prob((uint8_t)(length - 1u), i);
        checksum = (uint16_t)(checksum + value + (uint16_t)(i + 1u) * value);
    }
    return checksum;
}
