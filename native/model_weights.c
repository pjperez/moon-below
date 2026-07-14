/* AUTO-GENERATED storage-independent model root. */
#include "model_weights.h"

const ModelMetadata model_metadata = {
    232, 24, 20, 32,
    1, 1,
    { 0ul, 232, 24, MODEL_DTYPE_I16_LE },
    { 11136ul, 20, 24, MODEL_DTYPE_I16_LE },
    12288ul, 4560ul,
    { 16848ul, 28, 7 },
    { 12334ul, 1, 64, MODEL_DTYPE_U8 },
    1, 17, 0, 63,
    64, 255, 16, QUANT_DIVIDE_TRUNCATE_TOWARD_ZERO, 1,
    7,
    15840ul, 23344ul
};

const uint8_t golden_len[N_GOLDEN] = { 9, 9, 9 };
const uint8_t golden_tok[N_GOLDEN][GOLDEN_MAXLEN] = {
    { 109, 28, 119, 16, 21, 29, 10, 63, 58, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 },
    { 107, 27, 118, 14, 20, 54, 7, 75, 61, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 },
    { 115, 28, 119, 13, 17, 32, 6, 89, 58, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 },
};
const uint8_t golden_next[N_GOLDEN] = { 216, 191, 182 };
