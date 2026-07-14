/* AUTO-GENERATED MBC5 model storage map. */
#include "model_weights.h"
#include "chunked_weight_reader.h"
#include "rom_weight_reader.h"

extern const uint8_t model_blob_bank_002[16384];
extern const uint8_t model_blob_bank_003[6960];

static const WeightChunk model_chunks[MODEL_ROM_CHUNKS] = {
    { model_blob_bank_002, 2 },
    { model_blob_bank_003, 3 },
};

static ChunkedWeightContext model_context = {
    model_chunks, MODEL_ROM_CHUNKS, 0xFFFF, rom_weight_select_chunk, 0
};
static const WeightReader model_reader = {
    chunked_weight_open_span, &model_context, MODEL_STORAGE_BYTES
};

const WeightReader *model_default_reader(void) { return &model_reader; }
