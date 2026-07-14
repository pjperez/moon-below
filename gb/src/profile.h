/* Optional deterministic DMG cost profiler. With DMGFORMER_PROFILE undefined,
 * every macro below expands to nothing and profile.c is not linked. */
#ifndef PROFILE_H
#define PROFILE_H

#include <stdint.h>

#ifdef DMGFORMER_PROFILE

typedef enum {
    PROFILE_TOTAL = 0,
    PROFILE_MATRIX,
    PROFILE_ROM_READ,
    PROFILE_BANK_SWITCH,
    PROFILE_MAC,
    PROFILE_ATTENTION,
    PROFILE_MLP,
    PROFILE_LAYERNORM,
    PROFILE_ACTIVATION,
    PROFILE_READER_DISPATCH,
    PROFILE_CACHE,
    PROFILE_OTHER,
    PROFILE_CATEGORY_COUNT
} ProfileCategory;

typedef struct {
    uint32_t cycles[PROFILE_CATEGORY_COUNT];
    uint32_t scope_start[PROFILE_CATEGORY_COUNT];
    uint32_t weight_bytes;
    uint32_t mac_operations;
    uint32_t bank_switches;
    uint32_t stream_requests;
    uint32_t crossing_requests;
    uint32_t cache_read_bytes;
    uint32_t cache_write_bytes;
    uint32_t inference_calls;
    uint32_t generated_tokens;
    uint32_t parameter_count;
    uint16_t peak_ram_bytes;
    uint8_t max_context;
} ProfileData;

/* Kept global so an emulator can read profiling output directly from WRAM. */
extern ProfileData dmg_profile_data;

void profile_reset(void);
void profile_begin(ProfileCategory category);
void profile_end(ProfileCategory category);
void profile_add_cycles(ProfileCategory category, uint32_t cycles);
void profile_weight_bytes(uint16_t count);
void profile_bank_switch(void);
void profile_stream_request(uint16_t bytes);
void profile_stream_crossing(void);
void profile_mac_i8(int8_t weight);
void profile_mac_i16(void);
void profile_cache_read(uint16_t bytes);
void profile_cache_write(uint16_t bytes);
void profile_inference(uint8_t context, uint32_t parameters, uint16_t peak_ram);

#define PROFILE_BEGIN(category) profile_begin(PROFILE_##category)
#define PROFILE_END(category) profile_end(PROFILE_##category)
#define PROFILE_CYCLES(category, cycles) \
    profile_add_cycles(PROFILE_##category, (uint32_t)(cycles))
#define PROFILE_WEIGHT_BYTE() profile_weight_bytes(1u)
#define PROFILE_WEIGHT_BYTES(count) profile_weight_bytes((uint16_t)(count))
#define PROFILE_BANK_SWITCH() profile_bank_switch()
#define PROFILE_STREAM_REQUEST(bytes) profile_stream_request((uint16_t)(bytes))
#define PROFILE_STREAM_CROSSING() profile_stream_crossing()
#define PROFILE_MAC_I8(weight) profile_mac_i8(weight)
#define PROFILE_MAC_I16() profile_mac_i16()
#define PROFILE_CACHE_READ(bytes) profile_cache_read((uint16_t)(bytes))
#define PROFILE_CACHE_WRITE(bytes) profile_cache_write((uint16_t)(bytes))
#define PROFILE_INFERENCE(context, parameters, peak_ram) \
    profile_inference((context), (parameters), (peak_ram))

#else

#define PROFILE_BEGIN(category) ((void)0)
#define PROFILE_END(category) ((void)0)
#define PROFILE_CYCLES(category, cycles) ((void)0)
#define PROFILE_WEIGHT_BYTE() ((void)0)
#define PROFILE_WEIGHT_BYTES(count) ((void)0)
#define PROFILE_BANK_SWITCH() ((void)0)
#define PROFILE_STREAM_REQUEST(bytes) ((void)0)
#define PROFILE_STREAM_CROSSING() ((void)0)
#define PROFILE_MAC_I8(weight) ((void)0)
#define PROFILE_MAC_I16() ((void)0)
#define PROFILE_CACHE_READ(bytes) ((void)0)
#define PROFILE_CACHE_WRITE(bytes) ((void)0)
#define PROFILE_INFERENCE(context, parameters, peak_ram) ((void)0)

#endif /* DMGFORMER_PROFILE */

#endif /* PROFILE_H */
