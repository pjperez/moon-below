#include "fixedpoint.h"

int32_t rshift_round(int32_t x, int8_t s) {
    if (s <= 0) {
        return x << (-s);
    }
    /* Add half an LSB then arithmetic-shift. Arithmetic right shift of a
     * negative value floors on both gcc and sdcc, matching the Python model. */
    return (x + ((int32_t)1 << (s - 1))) >> s;
}

int16_t clamp16(int32_t x) {
    if (x > 32767) return 32767;
    if (x < -32768) return -32768;
    return (int16_t)x;
}

int32_t cdiv(int32_t a, int32_t b) {
    return a / b; /* C division already truncates toward zero */
}

int32_t macmul(int8_t w, int16_t x) {
    uint8_t m;
    int32_t acc;
    int32_t xx;
    if (w == 0) return 0;
    m = (w < 0) ? (uint8_t)(-w) : (uint8_t)w; /* |w|, 1..127 (7 bits) */
    acc = 0;
    xx = x;                                   /* sign-extended running x<<k  */
    for (;;) {
        if (m & 1) acc += xx;
        m >>= 1;
        if (m == 0) break;
        xx += xx;                             /* xx <<= 1 without a shift lib */
    }
    return (w < 0) ? -acc : acc;
}

int32_t macmul_fast(int8_t w, int16_t x) {
    uint8_t m = (w < 0) ? (uint8_t)(-w) : (uint8_t)w;
    int32_t acc = 0;
    int32_t xx = x;
    if (m & 1u) acc += xx; xx += xx;
    if (m & 2u) acc += xx; xx += xx;
    if (m & 4u) acc += xx; xx += xx;
    if (m & 8u) acc += xx; xx += xx;
    if (m & 16u) acc += xx; xx += xx;
    if (m & 32u) acc += xx; xx += xx;
    if (m & 64u) acc += xx;
    return (w < 0) ? -acc : acc;
}
