#ifndef ADVENTURE_COMPUTE_H
#define ADVENTURE_COMPUTE_H
#include <stdint.h>
#include <gb/gb.h>
typedef enum { FIX_WQ, FIX_WK, FIX_WV, FIX_WO, FIX_W1, FIX_W2 } FixedLinear;
void adventure_fixed_linear(uint8_t operation, const int16_t *input,
                            int16_t *output) BANKED;
#endif
