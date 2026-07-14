#ifndef GENERATION_H
#define GENERATION_H
#include <gb/gb.h>
#include <stdint.h>

uint8_t generation_sample_masked(const uint8_t *allowed, uint16_t *seed,
                                 uint8_t k, uint8_t temperature,
                                 uint8_t *top_tokens, int16_t *top_scores,
                                 uint8_t *top_count, uint8_t token_index) BANKED;
uint8_t generation_attention_buckets(uint8_t *buckets,
                                     uint8_t capacity) BANKED;
uint16_t generation_attention_checksum(void) BANKED;
void generation_trace_reset(void) BANKED;
void generation_trace_mask(uint8_t token_index, const uint8_t *allowed,
                           uint8_t vocabulary_size) BANKED;

extern volatile uint16_t adventure_trace_seed_before[10];
extern volatile uint16_t adventure_trace_seed_after[10];
extern volatile uint8_t adventure_trace_candidate_count[10];
extern volatile uint8_t adventure_trace_candidate_tokens[40];
extern volatile int16_t adventure_trace_candidate_scores[40];
extern volatile uint8_t adventure_trace_selected[10];
extern volatile uint8_t adventure_trace_mask_count[10];
extern volatile uint16_t adventure_trace_mask_hash[10];
#endif
