/* Span-oriented model storage abstraction. Dispatch happens when a contiguous
 * span is acquired, never for each MAC in the inner loop. */
#ifndef WEIGHT_READER_H
#define WEIGHT_READER_H

#include <stdint.h>
#include "model.h"

typedef struct {
    const uint8_t *data;
    uint16_t length;
} WeightSpan;

typedef uint16_t (*WeightOpenSpanFn)(void *context, uint32_t offset,
                                     uint16_t requested, WeightSpan *span);

typedef struct {
    WeightOpenSpanFn open_span;
    void *context;
    uint32_t size;
} WeightReader;

typedef struct {
    const WeightReader *reader;
    uint32_t offset;
    uint32_t remaining;
    WeightSpan span;
    uint16_t index;
} WeightCursor;

uint16_t weight_open_span(const WeightReader *reader, uint32_t offset,
                          uint16_t requested, WeightSpan *span);
uint8_t weight_read_u8(const WeightReader *reader, uint32_t offset);
int8_t weight_read_i8(const WeightReader *reader, uint32_t offset);
int16_t weight_read_i16_le(const WeightReader *reader, uint32_t offset);
int32_t weight_read_i32_le(const WeightReader *reader, uint32_t offset);
void weight_read_layer(const WeightReader *reader, uint32_t offset,
                       TransformerLayerDescriptor *layer);
void weight_cursor_open(WeightCursor *cursor, const WeightReader *reader,
                        uint32_t offset, uint32_t length);
uint8_t weight_cursor_next_u8(WeightCursor *cursor);
int8_t weight_cursor_next_i8(WeightCursor *cursor);

#endif /* WEIGHT_READER_H */
