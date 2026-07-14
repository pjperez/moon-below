#include "weight_reader.h"
#include "profile.h"

uint16_t weight_open_span(const WeightReader *reader, uint32_t offset,
                          uint16_t requested, WeightSpan *span) {
    if (offset >= reader->size || requested == 0) {
        span->data = 0;
        span->length = 0;
        return 0;
    }
    if ((uint32_t)requested > reader->size - offset) {
        requested = (uint16_t)(reader->size - offset);
    }
    PROFILE_CYCLES(READER_DISPATCH, 84u);
    return reader->open_span(reader->context, offset, requested, span);
}

static void read_bytes(const WeightReader *reader, uint32_t offset,
                       uint8_t *output, uint8_t count) {
    uint8_t done = 0;
    PROFILE_STREAM_REQUEST(count);
    while (done < count) {
        WeightSpan span;
        uint16_t available = weight_open_span(reader, offset + done,
                                              (uint16_t)(count - done), &span);
        uint16_t i;
        if (available == 0) {
            while (done < count) output[done++] = 0;
            return;
        }
        if (available < (uint16_t)(count - done)) PROFILE_STREAM_CROSSING();
        PROFILE_WEIGHT_BYTES(available);
        for (i = 0; i < available; i++) output[done++] = span.data[i];
    }
}

uint8_t weight_read_u8(const WeightReader *reader, uint32_t offset) {
    uint8_t value;
    read_bytes(reader, offset, &value, 1);
    return value;
}

int8_t weight_read_i8(const WeightReader *reader, uint32_t offset) {
    return (int8_t)weight_read_u8(reader, offset);
}

int16_t weight_read_i16_le(const WeightReader *reader, uint32_t offset) {
    uint8_t bytes[2];
    read_bytes(reader, offset, bytes, 2);
    return (int16_t)((uint16_t)bytes[0] | ((uint16_t)bytes[1] << 8));
}

int32_t weight_read_i32_le(const WeightReader *reader, uint32_t offset) {
    uint8_t bytes[4];
    uint32_t value;
    read_bytes(reader, offset, bytes, 4);
    value = (uint32_t)bytes[0] | ((uint32_t)bytes[1] << 8) |
            ((uint32_t)bytes[2] << 16) | ((uint32_t)bytes[3] << 24);
    return (int32_t)value;
}

static LinearDescriptor read_linear(const WeightReader *reader, uint32_t offset) {
    LinearDescriptor result;
    result.rows_offset = (uint32_t)weight_read_i32_le(reader, offset);
    result.row_stride = (uint16_t)weight_read_i16_le(reader, offset + 4u);
    result.shift = weight_read_i8(reader, offset + 6u);
    return result;
}

void weight_read_layer(const WeightReader *reader, uint32_t offset,
                       TransformerLayerDescriptor *layer) {
    layer->wq = read_linear(reader, offset); offset += LINEAR_DESCRIPTOR_BYTES;
    layer->wk = read_linear(reader, offset); offset += LINEAR_DESCRIPTOR_BYTES;
    layer->wv = read_linear(reader, offset); offset += LINEAR_DESCRIPTOR_BYTES;
    layer->wo = read_linear(reader, offset); offset += LINEAR_DESCRIPTOR_BYTES;
    layer->w1 = read_linear(reader, offset); offset += LINEAR_DESCRIPTOR_BYTES;
    layer->w2 = read_linear(reader, offset); offset += LINEAR_DESCRIPTOR_BYTES;
    layer->lut_offset = (uint32_t)weight_read_i32_le(reader, offset);
}

static uint8_t cursor_refill(WeightCursor *cursor) {
    uint16_t requested;
    if (cursor->remaining == 0) return 0;
    requested = cursor->remaining > 65535ul ? 65535u : (uint16_t)cursor->remaining;
    if (weight_open_span(cursor->reader, cursor->offset, requested,
                         &cursor->span) == 0) return 0;
    cursor->index = 0;
    return 1;
}

void weight_cursor_open(WeightCursor *cursor, const WeightReader *reader,
                        uint32_t offset, uint32_t length) {
    cursor->reader = reader;
    cursor->offset = offset;
    cursor->remaining = length;
    cursor->span.data = 0;
    cursor->span.length = 0;
    cursor->index = 0;
    PROFILE_STREAM_REQUEST(length > 65535ul ? 65535u : (uint16_t)length);
    cursor_refill(cursor);
}

uint8_t weight_cursor_next_u8(WeightCursor *cursor) {
    uint8_t value;
    if (cursor->remaining == 0) return 0;
    if (cursor->index >= cursor->span.length) {
        PROFILE_STREAM_CROSSING();
        if (!cursor_refill(cursor)) return 0;
    }
    value = cursor->span.data[cursor->index++];
    cursor->offset++;
    cursor->remaining--;
    PROFILE_WEIGHT_BYTE();
    return value;
}

int8_t weight_cursor_next_i8(WeightCursor *cursor) {
    return (int8_t)weight_cursor_next_u8(cursor);
}
