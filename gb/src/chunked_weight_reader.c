#include "chunked_weight_reader.h"
#include "profile.h"

uint16_t chunked_weight_open_span(void *context, uint32_t offset,
                                  uint16_t requested, WeightSpan *span) {
    ChunkedWeightContext *storage = (ChunkedWeightContext *)context;
    uint16_t chunk = (uint16_t)(offset >> WEIGHT_CHUNK_SHIFT);
    uint16_t within = (uint16_t)(offset & WEIGHT_CHUNK_MASK);
    uint16_t available;
    if (chunk >= storage->chunk_count) {
        span->data = 0;
        span->length = 0;
        return 0;
    }
    if (chunk != storage->active_chunk) {
        if (storage->select_chunk) {
            storage->select_chunk(storage->select_context,
                                  storage->chunks[chunk].physical_id);
        }
        storage->active_chunk = chunk;
        PROFILE_BANK_SWITCH();
    }
    available = (uint16_t)(WEIGHT_CHUNK_SIZE - within);
    if (available > requested) available = requested;
    span->data = storage->chunks[chunk].data + within;
    span->length = available;
    return available;
}
