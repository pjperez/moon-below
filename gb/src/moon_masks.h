#ifndef MOON_MASKS_H
#define MOON_MASKS_H
#include <stdint.h>
#include <gb/gb.h>
void moon_apply_semantic_mask(uint8_t *allowed, const uint8_t *prompt,
                              const uint8_t *output, uint8_t output_length) BANKED;
#endif
