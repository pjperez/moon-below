/* Compact, storage-independent transformer description. */
#ifndef MODEL_H
#define MODEL_H

#include <stdint.h>

#define LINEAR_DESCRIPTOR_BYTES 7u
#define LAYER_DESCRIPTOR_BYTES  46u

typedef enum {
    MODEL_DTYPE_U8 = 0,
    MODEL_DTYPE_I8,
    MODEL_DTYPE_I16_LE,
    MODEL_DTYPE_I32_LE
} ModelDType;

typedef struct {
    uint32_t offset;
    uint16_t rows;
    uint16_t cols;
    uint8_t dtype;
} TensorDescriptor;

/* A linear row is [little-endian int32 bias][row-major int8 weights]. */
typedef struct {
    uint32_t rows_offset;
    uint16_t row_stride;
    int8_t shift;
} LinearDescriptor;

typedef struct {
    LinearDescriptor wq, wk, wv, wo, w1, w2;
    uint32_t lut_offset;
} TransformerLayerDescriptor;

typedef enum {
    QUANT_DIVIDE_TRUNCATE_TOWARD_ZERO = 0
} QuantizedDivisionMode;

/* Normative score-delta -> softmax-LUT-index transform.  The current
 * LR35902 kernel supports multiplier=1; compatibility validation rejects
 * other values before ROM compilation instead of silently changing math. */
typedef struct {
    int16_t multiplier;
    int8_t right_shift;
    int16_t clamp_min;
    int16_t clamp_max;
} QuantizedScale;

typedef struct {
    QuantizedScale score_delta_scale;
    uint8_t lut_size;
    uint8_t probability_scale;
    uint8_t probability_sum_bits;
    uint8_t division_mode;
    uint8_t zero_sum_denominator;
} QuantizedSoftmaxContract;

typedef struct {
    uint16_t vocab;
    uint16_t dim;
    uint16_t context;
    uint16_t ffn_dim;
    uint8_t n_heads;
    uint16_t n_layers;
    TensorDescriptor token_embedding;
    TensorDescriptor position_embedding;
    uint32_t layers_offset;
    uint32_t layer_stride;
    LinearDescriptor head;
    TensorDescriptor exp_lut;
    int16_t attention_score_multiplier;
    int8_t attention_score_right_shift;
    int16_t attention_lut_index_min;
    int16_t attention_lut_index_max;
    uint8_t attention_lut_size;
    uint8_t attention_probability_scale;
    uint8_t attention_probability_sum_bits;
    uint8_t attention_division_mode;
    uint8_t attention_zero_sum_denominator;
    int8_t logit_shift;
    uint32_t parameter_count;
    uint32_t storage_bytes;
} ModelMetadata;

#endif /* MODEL_H */
