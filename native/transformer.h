/* Tiny quantized transformer forward pass (int8 weights, int16 activations,
 * int32 accumulators, shift-only requantization, exp-LUT softmax).
 *
 * This is an exact C port of train/quant_infer.py. Identical arithmetic runs
 * here (desktop) and on the Game Boy, so both agree with the Python reference
 * token-for-token. No dynamic allocation: all buffers are file-scope static.
 */
#ifndef TRANSFORMER_H
#define TRANSFORMER_H
#include <stdint.h>
#include "model_weights.h"
#include "model.h"
#include "weight_reader.h"

typedef struct {
    const ModelMetadata *metadata;
    const WeightReader *weights;
} ModelContext;

/* One statically allocated workspace owns every mutable inference buffer.
 * KV cache arrays persist between token pushes; vectors, FFN storage, scores,
 * and logits are scratch/last-result storage.  No member aliases game or UI
 * memory, and no workspace member is placed on the LR35902 stack. */
typedef struct {
#ifdef DMGFORMER_KV_CACHE
    int16_t key_cache[N_LAYERS][CTX][DIM];
    int16_t value_cache[N_LAYERS][CTX][DIM];
    int16_t hidden_state[DIM];
    int16_t query_vector[DIM];
    int16_t projected_key[DIM];
    int16_t projected_value[DIM];
    int16_t attention_output[DIM];
    uint8_t attention_probabilities[CTX];
    uint8_t cache_length;
#else
    int16_t sequence_hidden[CTX][DIM];
    int16_t query_vectors[CTX][DIM];
    int16_t key_vectors[CTX][DIM];
    int16_t value_vectors[CTX][DIM];
    int16_t attention_outputs[CTX][DIM];
    uint8_t attention_probabilities[CTX][CTX];
    uint8_t compatibility_tokens[CTX];
    uint8_t compatibility_length;
#endif
    int16_t ffn_intermediate[FFN_DIM];
    int16_t residual_projection[DIM];
    int16_t output_logits[VOCAB];
    uint8_t sequence_length;
    uint8_t masked_best_token;
    ModelContext model;
} InferenceWorkspace;

/* Run the model over `tokens[0..T-1]` (T <= CTX). Fills the result buffers
 * below for the LAST position. Returns the greedy next-token id. */
uint8_t tf_forward(const uint8_t *tokens, uint8_t T);

/* Storage-injected entry point used by research backends and tests. The model
 * description and its physical bytes are deliberately independent. */
uint8_t tf_forward_with_model(const ModelMetadata *metadata,
                              const WeightReader *reader,
                              const uint8_t *tokens, uint8_t T);

/* Incremental autoregressive interface. The cache stores projected K/V for
 * earlier positions; one push computes only the newly appended token. */
void tf_cache_reset(void);
uint8_t tf_cache_prefill(const uint8_t *tokens, uint8_t T);
uint8_t tf_cache_prefill_masked(const uint8_t *tokens, uint8_t T,
                                const uint8_t *allowed);
uint8_t tf_cache_push(uint8_t token);
uint8_t tf_cache_push_masked(uint8_t token, const uint8_t *allowed);
uint8_t tf_cache_seed_projected(const int16_t *key, const int16_t *value);
uint8_t tf_cache_length(void);
uint16_t tf_cache_ram_bytes(void);
uint16_t tf_workspace_bytes(void);

/* Results from the most recent tf_forward call. */
int16_t tf_logit(uint8_t i);              /* raw logit for token i          */
const int16_t *tf_logits_data(void);
int16_t tf_score(uint8_t i);              /* display score (logit >> shift)  */
uint8_t tf_argmax(void);                  /* greedy next token               */
uint8_t tf_argmax_masked(const uint8_t *allowed); /* nonzero = allowed        */
uint8_t tf_ranked_masked(const uint8_t *allowed, uint8_t rank);
uint16_t tf_prng_next(uint16_t *state);
uint8_t tf_sample_masked(const uint8_t *allowed, uint16_t *seed,
                         uint8_t k, uint8_t temperature,
                         uint8_t *top_tokens, int16_t *top_scores,
                         uint8_t *top_count);
uint8_t tf_prob(uint8_t i, uint8_t j);    /* attention prob row i, col j (u8)*/
uint8_t tf_attention_buckets(uint8_t *buckets, uint8_t capacity);
uint16_t tf_attention_checksum(void);
uint8_t tf_seqlen(void);                  /* T of the last forward           */

#ifdef DMGFORMER_BENCHMARK_API
uint8_t tf_benchmark_head(const uint8_t *allowed);
#endif

#ifdef DMGFORMER_STAGE_MARKERS
extern volatile uint8_t dmg_stage_marker;
#endif

#endif /* TRANSFORMER_H */
