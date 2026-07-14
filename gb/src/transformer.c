#include "transformer.h"
#include "fixedpoint.h"
#include "multiply_table.h"
#include "profile.h"
#include "quantized_ops.h"
#ifdef DMGFORMER_COMPUTE_LAYOUT
#include "adventure_compute.h"
#endif

#ifdef DMGFORMER_STAGE_MARKERS
volatile uint8_t dmg_stage_marker;
#define STAGE(value) (dmg_stage_marker = (value))
#else
#define STAGE(value) ((void)0)
#endif

static InferenceWorkspace inference_workspace;

/* Hot-path aliases preserve the simple fixed-address expressions used by the
 * shared kernels while the storage itself has explicit ownership and names. */
#ifndef DMGFORMER_KV_CACHE
#define hid inference_workspace.sequence_hidden
#define qbuf inference_workspace.query_vectors
#define kbuf inference_workspace.key_vectors
#define vbuf inference_workspace.value_vectors
#define abuf inference_workspace.attention_outputs
#define probs inference_workspace.attention_probabilities
#define compatibility_tokens inference_workspace.compatibility_tokens
#define compatibility_length inference_workspace.compatibility_length
#else
#define cache_k inference_workspace.key_cache
#define cache_v inference_workspace.value_cache
#define cache_h inference_workspace.hidden_state
#define cache_q inference_workspace.query_vector
#define cache_new_k inference_workspace.projected_key
#define cache_new_v inference_workspace.projected_value
#define cache_attention inference_workspace.attention_output
#define probs inference_workspace.attention_probabilities
#define cache_len inference_workspace.cache_length
#define cache_metadata inference_workspace.model.metadata
#define cache_reader inference_workspace.model.weights
#endif
#define ffn inference_workspace.ffn_intermediate
#define tmp inference_workspace.residual_projection
#define logits inference_workspace.output_logits
#define seqlen inference_workspace.sequence_length
#define linear_masked_best inference_workspace.masked_best_token

#ifdef DMGFORMER_LR35902_QUARTER
#define DMG_MACMUL(weight, value) macmul_lr35902_quarter((weight), (value))
#elif defined(DMGFORMER_LR35902_KERNEL)
#define DMG_MACMUL(weight, value) macmul_lr35902((weight), (value))
#elif defined(DMGFORMER_QUARTER_SQUARE)
#define DMG_MACMUL(weight, value) macmul_quarter((weight), (value))
#elif defined(DMGFORMER_FAST_KERNEL)
#define DMG_MACMUL(weight, value) macmul_fast((weight), (value))
#else
#define DMG_MACMUL(weight, value) macmul((weight), (value))
#endif

/* Rows are stored as [bias:i32-le][weights:n_in*i8]. The release path opens
 * one contiguous span per row (or per bank fragment), moving backend dispatch
 * outside the MAC loop. The bytewise variant exists only for benchmarks. */
static void linear(const WeightReader *reader, const LinearDescriptor *layer,
                   const int16_t *x, int16_t *y,
                   uint16_t n_out, uint16_t n_in) {
    uint16_t o;
    PROFILE_BEGIN(MATRIX);
    for (o = 0; o < n_out; o++) {
        uint32_t row_offset = layer->rows_offset + (uint32_t)o * layer->row_stride;
        int32_t acc;
#ifdef DMGFORMER_DOT_ASM
        if (n_in == 24u || n_in == 32u) {
            WeightSpan fixed_span;
            uint16_t row_bytes = (uint16_t)(4u + n_in);
            uint16_t available = weight_open_span(reader, row_offset, row_bytes, &fixed_span);
            if (available == row_bytes) {
                PROFILE_STREAM_REQUEST(row_bytes);
                PROFILE_WEIGHT_BYTES(row_bytes);
                acc = n_in == 24u ?
                    dot24_lr35902((const int8_t *)(fixed_span.data + 4u), x, fixed_span.data) :
                    dot32_lr35902((const int8_t *)(fixed_span.data + 4u), x, fixed_span.data);
                goto fixed_row_done;
            }
        }
#endif
#ifdef DMGFORMER_BENCH_BYTE_READER
        uint16_t i;
        acc = weight_read_i32_le(reader, row_offset);
        for (i = 0; i < n_in; i++) {
            int8_t weight = weight_read_i8(reader, row_offset + 4u + i);
            PROFILE_MAC_I8(weight);
            acc += DMG_MACMUL(weight, x[i]);
            PROFILE_CYCLES(OTHER, 20u);
        }
#elif defined(DMGFORMER_BENCH_CURSOR)
        {
            WeightCursor cursor;
            uint16_t i;
            uint32_t bias_bits;
            weight_cursor_open(&cursor, reader, row_offset, (uint32_t)(4u + n_in));
            bias_bits = (uint32_t)weight_cursor_next_u8(&cursor);
            bias_bits |= (uint32_t)weight_cursor_next_u8(&cursor) << 8;
            bias_bits |= (uint32_t)weight_cursor_next_u8(&cursor) << 16;
            bias_bits |= (uint32_t)weight_cursor_next_u8(&cursor) << 24;
            acc = (int32_t)bias_bits;
            for (i = 0; i < n_in; i++) {
                int8_t weight = weight_cursor_next_i8(&cursor);
                PROFILE_MAC_I8(weight);
                acc += DMG_MACMUL(weight, x[i]);
                PROFILE_CYCLES(OTHER, 20u);
            }
        }
#else
        uint16_t consumed = 0;
        uint16_t remaining = (uint16_t)(4u + n_in);
        uint16_t input_index = 0;
        uint32_t bias_bits = 0;
        acc = 0;
        PROFILE_STREAM_REQUEST(remaining);
        while (remaining != 0) {
            WeightSpan span;
            uint16_t available = weight_open_span(reader, row_offset + consumed,
                                                  remaining, &span);
            uint16_t k;
            if (available == 0) break;
            if (available < remaining) PROFILE_STREAM_CROSSING();
            PROFILE_WEIGHT_BYTES(available);
            for (k = 0; k < available; k++, consumed++) {
                uint8_t byte = span.data[k];
                if (consumed < 4u) {
                    bias_bits |= (uint32_t)byte << (consumed * 8u);
                    if (consumed == 3u) acc = (int32_t)bias_bits;
                } else {
                    int8_t weight = (int8_t)byte;
                    PROFILE_MAC_I8(weight);
                    acc += DMG_MACMUL(weight, x[input_index++]);
                    PROFILE_CYCLES(OTHER, 20u);
                }
            }
            remaining = (uint16_t)(remaining - available);
        }
#endif
#ifdef DMGFORMER_DOT_ASM
fixed_row_done:
#endif
        PROFILE_CYCLES(OTHER, 28u);
        y[o] = clamp16(rshift_round(acc, layer->shift));
        PROFILE_CYCLES(OTHER, 96u);
    }
    PROFILE_END(MATRIX);
}

static void linear_masked(const WeightReader *reader,
                          const LinearDescriptor *layer, const int16_t *x,
                          int16_t *y, uint16_t n_out, uint16_t n_in,
                          const uint8_t *allowed) {
    uint16_t o;
    uint8_t found = 0;
#define SCORE_MASKED_ROW() do { \
        if (allowed[o]) { \
            LinearDescriptor row = *layer; \
            row.rows_offset += (uint32_t)o * row.row_stride; \
            linear(reader, &row, x, &y[o], 1u, n_in); \
            if (!found || y[o] > y[linear_masked_best]) { \
                linear_masked_best = (uint8_t)o; \
                found = 1; \
            } \
        } else { \
            y[o] = -32768; \
        } \
    } while (0)
#ifdef DMGFORMER_ADVENTURE_CANDIDATES
    /* Audited vocabulary layout: narration candidates are EOS/DOT (2..3)
     * and lexical tokens (60..149). Control/prompt tokens 0..1 and 4..59
     * are never permitted by adventure_decode_mask. */
    for (o = 2u; o < 4u; o++) SCORE_MASKED_ROW();
    for (o = 60u; o < n_out; o++) SCORE_MASKED_ROW();
#else
    for (o = 0; o < n_out; o++) {
        SCORE_MASKED_ROW();
    }
#endif
#undef SCORE_MASKED_ROW
    if (!found) linear_masked_best = 0;
}

#ifndef DMGFORMER_KV_CACHE

static void attention_block(const ModelMetadata *metadata,
                            const WeightReader *reader,
                            const TransformerLayerDescriptor *layer,
                            uint8_t T) {
    uint8_t t, i, j;
    uint16_t d;
    PROFILE_BEGIN(ATTENTION);
    for (t = 0; t < T; t++) {
        linear(reader, &layer->wq, hid[t], qbuf[t], DIM, DIM);
        linear(reader, &layer->wk, hid[t], kbuf[t], DIM, DIM);
        linear(reader, &layer->wv, hid[t], vbuf[t], DIM, DIM);
    }
    for (i = 0; i < T; i++) {
        int32_t rowmax = 0;
        int32_t scores[CTX];
        uint16_t psum = 0;
        for (j = 0; j <= i; j++) {
            int32_t acc = 0;
            for (d = 0; d < DIM; d++) {
                PROFILE_MAC_I16();
                acc += (int32_t)qbuf[i][d] * (int32_t)kbuf[j][d];
            }
            scores[j] = acc;
            if (j == 0 || acc > rowmax) rowmax = acc;
            PROFILE_CYCLES(OTHER, 36u);
        }
        for (j = 0; j <= i; j++) {
            int32_t delta = rowmax - scores[j];
            int32_t idx = rshift_round(delta,
                metadata->attention_score_right_shift);
            uint8_t probability;
            if (idx < 0) idx = 0;
            if (idx >= metadata->attention_lut_size)
                idx = metadata->attention_lut_size - 1;
            probability = weight_read_u8(reader, layer->lut_offset + (uint8_t)idx);
            probs[i][j] = probability;
            psum += probability;
            PROFILE_CYCLES(OTHER, 72u);
        }
        if (psum == 0) psum = 1;
        for (d = 0; d < DIM; d++) {
            int32_t acc = 0;
            for (j = 0; j <= i; j++) {
                PROFILE_MAC_I16();
                acc += (int32_t)probs[i][j] * (int32_t)vbuf[j][d];
            }
            abuf[i][d] = quantized_normalize_attention(acc, psum);
            PROFILE_CYCLES(OTHER, 120u);
        }
    }
    for (t = 0; t < T; t++) {
        linear(reader, &layer->wo, abuf[t], tmp, DIM, DIM);
        for (d = 0; d < DIM; d++) {
            hid[t][d] = quantized_saturating_add_i16(hid[t][d], tmp[d]);
            PROFILE_CYCLES(OTHER, 32u);
        }
    }
    PROFILE_END(ATTENTION);
}

static void mlp_block(const WeightReader *reader,
                      const TransformerLayerDescriptor *layer, uint8_t T) {
    uint8_t t;
    uint16_t j, d;
    PROFILE_BEGIN(MLP);
    for (t = 0; t < T; t++) {
        linear(reader, &layer->w1, hid[t], ffn, FFN_DIM, DIM);
        for (j = 0; j < FFN_DIM; j++) {
            if (ffn[j] < 0) ffn[j] = 0;
            PROFILE_CYCLES(ACTIVATION, 20u);
        }
        linear(reader, &layer->w2, ffn, tmp, DIM, FFN_DIM);
        for (d = 0; d < DIM; d++) {
            hid[t][d] = quantized_saturating_add_i16(hid[t][d], tmp[d]);
            PROFILE_CYCLES(OTHER, 32u);
        }
    }
    PROFILE_END(MLP);
}

uint8_t tf_forward_with_model(const ModelMetadata *metadata,
                              const WeightReader *reader,
                              const uint8_t *tokens, uint8_t T) {
    uint8_t t;
    uint16_t d;
    uint16_t layer_index;
    if (T == 0 || T > CTX) return 0;
    seqlen = T;
    PROFILE_INFERENCE(T, metadata->parameter_count,
        (uint16_t)(sizeof(hid) + sizeof(qbuf) + sizeof(kbuf) + sizeof(vbuf) +
        sizeof(abuf) + sizeof(probs) + sizeof(ffn) + sizeof(tmp) +
        sizeof(logits) + sizeof(seqlen) + sizeof(int32_t) * CTX +
        sizeof(TransformerLayerDescriptor) + 48u));

    for (t = 0; t < T; t++) {
        for (d = 0; d < DIM; d++) {
            uint32_t token_index = (uint32_t)tokens[t] * DIM + d;
            uint32_t position_index = (uint32_t)t * DIM + d;
            int16_t token_value = weight_read_i16_le(reader,
                metadata->token_embedding.offset + token_index * 2u);
            int16_t position_value = weight_read_i16_le(reader,
                metadata->position_embedding.offset + position_index * 2u);
            hid[t][d] = clamp16((int32_t)token_value + position_value);
            PROFILE_CYCLES(OTHER, 36u);
        }
    }

    for (layer_index = 0; layer_index < metadata->n_layers; layer_index++) {
        TransformerLayerDescriptor layer;
        weight_read_layer(reader, metadata->layers_offset +
                          (uint32_t)layer_index * metadata->layer_stride, &layer);
        attention_block(metadata, reader, &layer, T);
        mlp_block(reader, &layer, T);
    }

    linear(reader, &metadata->head, hid[T - 1], logits, VOCAB, DIM);
    PROFILE_CYCLES(OTHER, (uint16_t)((VOCAB - 1u) * 20u));
    return tf_argmax();
}

#else /* DMGFORMER_KV_CACHE */

static uint16_t cache_storage_bytes(void) {
    uint32_t bytes = (uint32_t)sizeof(cache_k) + sizeof(cache_v) +
        sizeof(cache_h) + sizeof(cache_q) + sizeof(cache_new_k) +
        sizeof(cache_new_v) + sizeof(cache_attention) + sizeof(probs) +
        sizeof(ffn) + sizeof(tmp) + sizeof(logits) + sizeof(cache_len) +
        sizeof(seqlen) + sizeof(TransformerLayerDescriptor) +
        sizeof(int32_t) * CTX + 48u;
    return bytes > 65535ul ? 65535u : (uint16_t)bytes;
}

static void cache_reset_with_model(const ModelMetadata *metadata,
                                   const WeightReader *reader) {
    cache_metadata = metadata;
    cache_reader = reader;
    cache_len = 0;
    seqlen = 0;
}

static uint8_t cache_push_with_model(uint8_t token, uint8_t score_output,
                                     const uint8_t *allowed) {
    uint8_t position = cache_len;
    uint16_t d;
    uint16_t layer_index;
    if (cache_metadata == 0 || cache_reader == 0 || position >= CTX) {
        return tf_argmax();
    }
    PROFILE_INFERENCE(1, cache_metadata->parameter_count, cache_storage_bytes());

    STAGE(1); /* token + position embedding */
    for (d = 0; d < DIM; d++) {
        uint32_t token_index = (uint32_t)token * DIM + d;
        uint32_t position_index = (uint32_t)position * DIM + d;
        int16_t token_value = weight_read_i16_le(cache_reader,
            cache_metadata->token_embedding.offset + token_index * 2u);
        int16_t position_value = weight_read_i16_le(cache_reader,
            cache_metadata->position_embedding.offset + position_index * 2u);
        cache_h[d] = clamp16((int32_t)token_value + position_value);
        PROFILE_CYCLES(OTHER, 36u);
    }

    for (layer_index = 0; layer_index < cache_metadata->n_layers &&
                           layer_index < N_LAYERS; layer_index++) {
        TransformerLayerDescriptor layer;
        int32_t scores[CTX];
        int32_t rowmax = 0;
        uint16_t psum = 0;
        uint8_t j;
        STAGE(2); /* streamed layer metadata */
        weight_read_layer(cache_reader, cache_metadata->layers_offset +
            (uint32_t)layer_index * cache_metadata->layer_stride, &layer);

        PROFILE_BEGIN(ATTENTION);
#ifdef DMGFORMER_COMPUTE_LAYOUT
        STAGE(3); adventure_fixed_linear(FIX_WQ, cache_h, cache_q);
        STAGE(4); adventure_fixed_linear(FIX_WK, cache_h, cache_new_k);
        STAGE(5); adventure_fixed_linear(FIX_WV, cache_h, cache_new_v);
#else
        STAGE(3); linear(cache_reader, &layer.wq, cache_h, cache_q, DIM, DIM);
        STAGE(4); linear(cache_reader, &layer.wk, cache_h, cache_new_k, DIM, DIM);
        STAGE(5); linear(cache_reader, &layer.wv, cache_h, cache_new_v, DIM, DIM);
#endif
        STAGE(6); /* K/V cache write */
        for (d = 0; d < DIM; d++) {
            cache_k[layer_index][position][d] = cache_new_k[d];
            cache_v[layer_index][position][d] = cache_new_v[d];
        }
        PROFILE_CACHE_WRITE((uint16_t)(4u * DIM));

        STAGE(7); /* attention scores */
        for (j = 0; j <= position; j++) {
#ifdef DMGFORMER_ATTENTION_DOT
            int32_t acc = dot24_i16_lr35902(
                cache_q, cache_k[layer_index][j]);
            PROFILE_CYCLES(MAC_I16, (uint16_t)(DIM * 180u));
#else
            int32_t acc = 0;
            for (d = 0; d < DIM; d++) {
                PROFILE_MAC_I16();
                acc += (int32_t)cache_q[d] *
                       (int32_t)cache_k[layer_index][j][d];
            }
#endif
            PROFILE_CACHE_READ((uint16_t)(2u * DIM));
            scores[j] = acc;
            if (j == 0 || acc > rowmax) rowmax = acc;
            PROFILE_CYCLES(OTHER, 36u);
        }
        STAGE(8); /* attention normalization */
        for (j = 0; j <= position; j++) {
            int32_t delta = rowmax - scores[j];
            int32_t idx = rshift_round(delta,
                cache_metadata->attention_score_right_shift);
            uint8_t probability;
            if (idx < 0) idx = 0;
            if (idx >= cache_metadata->attention_lut_size)
                idx = cache_metadata->attention_lut_size - 1;
            probability = weight_read_u8(cache_reader,
                layer.lut_offset + (uint8_t)idx);
            probs[j] = probability;
            psum += probability;
            PROFILE_CYCLES(OTHER, 72u);
        }
        if (psum == 0) psum = 1;
        STAGE(9); /* weighted value accumulation */
        for (d = 0; d < DIM; d++) {
            int32_t acc = 0;
            for (j = 0; j <= position; j++) {
                PROFILE_MAC_I16();
#ifdef DMGFORMER_ATTENTION_KERNEL
                acc += macmul_u8_i16_lr35902_quarter(
                    probs[j], cache_v[layer_index][j][d]);
#else
                acc += (int32_t)probs[j] *
                       (int32_t)cache_v[layer_index][j][d];
#endif
            }
            cache_attention[d] = quantized_normalize_attention(acc, psum);
            PROFILE_CYCLES(OTHER, 120u);
        }
        PROFILE_CACHE_READ((uint16_t)(2u * DIM * (position + 1u)));
#ifdef DMGFORMER_COMPUTE_LAYOUT
        STAGE(10); adventure_fixed_linear(FIX_WO, cache_attention, tmp);
#else
        STAGE(10); linear(cache_reader, &layer.wo, cache_attention, tmp, DIM, DIM);
#endif
        STAGE(11); /* attention residual */
        for (d = 0; d < DIM; d++) {
            cache_h[d] = quantized_saturating_add_i16(cache_h[d], tmp[d]);
            PROFILE_CYCLES(OTHER, 32u);
        }
        PROFILE_END(ATTENTION);

        PROFILE_BEGIN(MLP);
        STAGE(12);
#ifdef DMGFORMER_COMPUTE_LAYOUT
        adventure_fixed_linear(FIX_W1, cache_h, ffn);
#else
        linear(cache_reader, &layer.w1, cache_h, ffn, FFN_DIM, DIM);
#endif
        STAGE(13); /* ReLU */
#ifndef DMGFORMER_COMPUTE_LAYOUT
        for (d = 0; d < FFN_DIM; d++) {
            if (ffn[d] < 0) ffn[d] = 0;
            PROFILE_CYCLES(ACTIVATION, 20u);
        }
#endif
        STAGE(14);
#ifdef DMGFORMER_COMPUTE_LAYOUT
        adventure_fixed_linear(FIX_W2, ffn, tmp);
#else
        linear(cache_reader, &layer.w2, ffn, tmp, DIM, FFN_DIM);
#endif
        STAGE(15); /* FFN residual */
        for (d = 0; d < DIM; d++) {
            cache_h[d] = quantized_saturating_add_i16(cache_h[d], tmp[d]);
            PROFILE_CYCLES(OTHER, 32u);
        }
        PROFILE_END(MLP);
    }

    if (score_output) {
        STAGE(16); /* masked output head */
        if (allowed) {
            linear_masked(cache_reader, &cache_metadata->head, cache_h, logits,
                          VOCAB, DIM, allowed);
        } else {
            linear(cache_reader, &cache_metadata->head, cache_h, logits, VOCAB, DIM);
        }
        PROFILE_CYCLES(OTHER, (uint16_t)((VOCAB - 1u) * 20u));
    }
    cache_len++;
    seqlen = cache_len;
    return allowed ? linear_masked_best : tf_argmax();
}

uint8_t tf_forward_with_model(const ModelMetadata *metadata,
                              const WeightReader *reader,
                              const uint8_t *tokens, uint8_t T) {
    uint8_t t;
    uint8_t result = 0;
    if (T == 0 || T > CTX) return 0;
    cache_reset_with_model(metadata, reader);
    for (t = 0; t < T; t++) {
        result = cache_push_with_model(tokens[t], (uint8_t)(t + 1u == T), 0);
    }
    return result;
}

#endif /* DMGFORMER_KV_CACHE */

uint8_t tf_forward(const uint8_t *tokens, uint8_t T) {
    return tf_forward_with_model(&model_metadata, model_default_reader(), tokens, T);
}

#ifdef DMGFORMER_KV_CACHE
void tf_cache_reset(void) {
    cache_reset_with_model(&model_metadata, model_default_reader());
}

uint8_t tf_cache_push(uint8_t token) {
    return cache_push_with_model(token, 1u, 0);
}

uint8_t tf_cache_push_masked(uint8_t token, const uint8_t *allowed) {
    return cache_push_with_model(token, 1u, allowed);
}

uint8_t tf_cache_seed_projected(const int16_t *key, const int16_t *value) {
    uint16_t d;
    if (cache_metadata == 0 || cache_reader == 0) tf_cache_reset();
    if (cache_metadata->n_layers != 1u || cache_len >= CTX) return 0;
    for (d = 0; d < DIM; d++) {
        cache_k[0][cache_len][d] = key[d];
        cache_v[0][cache_len][d] = value[d];
    }
    PROFILE_CACHE_WRITE((uint16_t)(4u * DIM));
    cache_len++;
    seqlen = cache_len;
    return 1;
}

uint8_t tf_cache_prefill(const uint8_t *tokens, uint8_t T) {
    uint8_t t;
    uint8_t result = 0;
    tf_cache_reset();
    if (T == 0 || T > CTX) return 0;
    for (t = 0; t < T; t++) {
        result = cache_push_with_model(tokens[t], (uint8_t)(t + 1u == T), 0);
    }
    return result;
}

uint8_t tf_cache_prefill_masked(const uint8_t *tokens, uint8_t T,
                                const uint8_t *allowed) {
    uint8_t t;
    uint8_t result = 0;
    tf_cache_reset();
    if (T == 0 || T > CTX) return 0;
    for (t = 0; t < T; t++) {
        result = cache_push_with_model(tokens[t], (uint8_t)(t + 1u == T),
                                       (t + 1u == T) ? allowed : 0);
    }
    return result;
}

uint8_t tf_cache_length(void) { return cache_len; }
uint16_t tf_cache_ram_bytes(void) { return cache_storage_bytes(); }
#else
void tf_cache_reset(void) { compatibility_length = 0; }
uint8_t tf_cache_prefill(const uint8_t *tokens, uint8_t T) {
    uint8_t i;
    tf_cache_reset();
    if (T > CTX) T = CTX;
    for (i = 0; i < T; i++) compatibility_tokens[i] = tokens[i];
    compatibility_length = T;
    return T ? tf_forward(compatibility_tokens, T) : 0;
}
uint8_t tf_cache_prefill_masked(const uint8_t *tokens, uint8_t T,
                                const uint8_t *allowed) {
    tf_cache_prefill(tokens, T);
    return tf_argmax_masked(allowed);
}
uint8_t tf_cache_push(uint8_t token) {
    if (compatibility_length < CTX) {
        compatibility_tokens[compatibility_length++] = token;
    }
    return tf_forward(compatibility_tokens, compatibility_length);
}
uint8_t tf_cache_push_masked(uint8_t token, const uint8_t *allowed) {
    tf_cache_push(token);
    return tf_argmax_masked(allowed);
}
uint8_t tf_cache_seed_projected(const int16_t *key, const int16_t *value) {
    (void)key; (void)value; return 0;
}
uint8_t tf_cache_length(void) { return compatibility_length; }
uint16_t tf_cache_ram_bytes(void) { return sizeof(compatibility_tokens); }
#endif

int16_t tf_logit(uint8_t i) { return logits[i]; }
const int16_t *tf_logits_data(void) { return logits; }
int16_t tf_score(uint8_t i) {
    return (int16_t)rshift_round(logits[i], model_metadata.logit_shift);
}
uint8_t tf_argmax(void) {
    uint8_t i, best = 0;
    for (i = 1; i < VOCAB; i++) if (logits[i] > logits[best]) best = i;
    return best;
}
uint8_t tf_argmax_masked(const uint8_t *allowed) {
    uint8_t i;
    uint8_t best = 0;
    uint8_t found = 0;
    for (i = 0; i < VOCAB; i++) {
        if (allowed[i] && (!found || logits[i] > logits[best])) {
            best = i;
            found = 1;
        }
    }
    return found ? best : tf_argmax();
}
#ifndef DMGFORMER_EXTERNAL_GENERATION
uint8_t tf_ranked_masked(const uint8_t *allowed, uint8_t rank) {
    uint8_t selected = tf_argmax_masked(allowed);
    uint8_t r;
    for (r = 0; r < rank; r++) {
        uint8_t i;
        uint8_t next = selected;
        uint8_t found = 0;
        for (i = 0; i < VOCAB; i++) {
            if (allowed[i] && logits[i] < logits[selected] &&
                (!found || logits[i] > logits[next])) {
                next = i;
                found = 1;
            }
        }
        if (!found) break;
        selected = next;
    }
    return selected;
}
uint16_t tf_prng_next(uint16_t *state) {
    uint16_t value = *state ? *state : 1u;
    value ^= (uint16_t)(value << 7);
    value ^= (uint16_t)(value >> 9);
    value ^= (uint16_t)(value << 8);
    *state = value;
    return value;
}
uint8_t tf_sample_masked(const uint8_t *allowed, uint16_t *seed,
                         uint8_t k, uint8_t temperature,
                         uint8_t *top_tokens, int16_t *top_scores,
                         uint8_t *top_count) {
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
    for (token = 0; token < VOCAB; token++) {
        int16_t score;
        uint8_t position;
        if (!allowed[token]) continue;
        score = logits[token];
        position = count;
        while (position != 0u &&
               (score > scores[position - 1u] ||
                (score == scores[position - 1u] && token < tokens[position - 1u]))) {
            position--;
        }
        if (position >= k) continue;
        if (count < k) count++;
        for (i = (uint8_t)(count - 1u); i > position; i--) {
            tokens[i] = tokens[i - 1u]; scores[i] = scores[i - 1u];
        }
        tokens[position] = token; scores[position] = score;
    }
    for (i = 0; i < count; i++) {
        if (top_tokens) top_tokens[i] = tokens[i];
        if (top_scores) top_scores[i] = (int16_t)rshift_round(scores[i], model_metadata.logit_shift);
        total = (uint16_t)(total + weights[i]);
    }
    if (top_count) *top_count = count;
    if (count == 0u) return tf_argmax_masked(allowed);
    if (count == 1u) return tokens[0];
    roll = (uint16_t)(tf_prng_next(seed) % total);
    for (i = 0; i < count; i++) {
        if (roll < weights[i]) return tokens[i];
        roll = (uint16_t)(roll - weights[i]);
    }
    return tokens[0];
}
#endif
#ifdef DMGFORMER_KV_CACHE
uint8_t tf_prob(uint8_t i, uint8_t j) {
    return (i + 1u == seqlen && j < seqlen) ? probs[j] : 0;
}
#else
uint8_t tf_prob(uint8_t i, uint8_t j) { return probs[i][j]; }
#endif
#ifndef DMGFORMER_EXTERNAL_GENERATION
uint8_t tf_attention_buckets(uint8_t *buckets, uint8_t capacity) {
    uint8_t length = seqlen < capacity ? seqlen : capacity;
    uint8_t maximum = 0, i;
    for (i = 0; i < length; i++) {
        uint8_t value = tf_prob((uint8_t)(seqlen - 1u), i);
        if (value > maximum) maximum = value;
    }
    for (i = 0; i < length; i++) {
        uint8_t value = tf_prob((uint8_t)(seqlen - 1u), i);
        uint16_t scaled = (uint16_t)value * 4u;
        buckets[i] = value == 0u ? 0u :
                     (scaled < maximum ? 1u :
                     (scaled < (uint16_t)maximum * 3u ? 2u : 3u));
    }
    return length;
}
uint16_t tf_attention_checksum(void) {
    uint8_t i;
    uint16_t checksum = 0;
    for (i = 0; i < seqlen; i++)
        checksum = (uint16_t)(checksum + tf_prob((uint8_t)(seqlen - 1u), i) +
            (uint16_t)(i + 1u) * tf_prob((uint8_t)(seqlen - 1u), i));
    return checksum;
}
#endif
uint8_t tf_seqlen(void) { return seqlen; }
uint16_t tf_workspace_bytes(void) { return (uint16_t)sizeof(inference_workspace); }

#ifdef DMGFORMER_BENCHMARK_API
uint8_t tf_benchmark_head(const uint8_t *allowed) {
    uint16_t d;
    for (d = 0; d < DIM; d++) tmp[d] = (int16_t)(d * 17u - 100u);
    if (allowed) {
        linear_masked(model_default_reader(), &model_metadata.head, tmp, logits,
                      VOCAB, DIM, allowed);
    } else {
        linear(model_default_reader(), &model_metadata.head, tmp, logits, VOCAB, DIM);
    }
    return tf_argmax();
}
#endif
