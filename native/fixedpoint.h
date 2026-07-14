/* Fixed-point / integer helpers shared by the native and Game Boy builds.
 * Mirrors train/quant_infer.py (rshift_round, clamp16, cdiv). */
#ifndef FIXEDPOINT_H
#define FIXEDPOINT_H
#include <stdint.h>

/* Rounding arithmetic right shift. s may be <= 0 (=> left shift).
 * For s > 0 this floors (acc + half) which matches Python's >> on negatives. */
int32_t rshift_round(int32_t x, int8_t s);

/* Saturate an int32 accumulator to int16. */
int16_t clamp16(int32_t x);

/* Integer division truncated toward zero (matches C '/' and Python cdiv). */
int32_t cdiv(int32_t a, int32_t b);

/* Signed widening multiply of an int8 weight by an int16 activation, giving
 * an int32 product. Uses shift-add over the (<=7) magnitude bits of w, which
 * is far cheaper on the Game Boy than SDCC's generic 32x32 __mullong. The
 * result is exactly w*x, so desktop (plain '*') and GB stay bit-identical. */
int32_t macmul(int8_t w, int16_t x);

/* Fixed seven-bit variant for LR35902 speed experiments. It removes the
 * data-dependent loop while preserving the portable reference above. */
int32_t macmul_fast(int8_t w, int16_t x);

#endif /* FIXEDPOINT_H */
