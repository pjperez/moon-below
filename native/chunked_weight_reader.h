#ifndef CHUNKED_WEIGHT_READER_H
#define CHUNKED_WEIGHT_READER_H

#include <stdint.h>
#include "weight_reader.h"

#define WEIGHT_CHUNK_SHIFT 14u
#define WEIGHT_CHUNK_SIZE  16384u
#define WEIGHT_CHUNK_MASK  0x3FFFu

typedef struct {
    const uint8_t *data;
    uint16_t physical_id;
} WeightChunk;

typedef void (*WeightSelectChunkFn)(void *context, uint16_t physical_id);

typedef struct {
    const WeightChunk *chunks;
    uint16_t chunk_count;
    uint16_t active_chunk;
    WeightSelectChunkFn select_chunk;
    void *select_context;
} ChunkedWeightContext;

uint16_t chunked_weight_open_span(void *context, uint32_t offset,
                                  uint16_t requested, WeightSpan *span);

#endif /* CHUNKED_WEIGHT_READER_H */
