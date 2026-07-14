/* Portable fixed-point operator contract shared by host and cartridge. */
#ifndef QUANTIZED_OPS_H
#define QUANTIZED_OPS_H
#include <stdint.h>
#include "fixedpoint.h"
#include "model.h"

int16_t quantized_requantize(int32_t accumulator, int8_t right_shift);
int8_t quantized_clip_int8(int32_t value);
int32_t quantized_apply_scale(int32_t value, const QuantizedScale *scale);
uint8_t quantized_softmax_lut_index(
    int32_t score_delta, const QuantizedSoftmaxContract *contract);

/* These expand to the already-audited primitives, so the LR35902 hot loops
 * gain descriptive semantics without dispatch, new pointer loads, or calls. */
#define quantized_saturating_add_i16(a, b) \
    clamp16((int32_t)(a) + (int32_t)(b))
#define quantized_normalize_attention(accumulator, probability_sum) \
    clamp16(cdiv((accumulator), (int32_t)(probability_sum)))

#endif
