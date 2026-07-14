#ifndef GAMEPLAY_RUNTIME_H
#define GAMEPLAY_RUNTIME_H

#include <gb/gb.h>
#include <stdint.h>
#include "adventure.h"

extern volatile uint16_t adventure_frames;
extern volatile uint8_t adventure_menu_count;
extern volatile uint8_t adventure_menu_actions[ADVENTURE_MAX_ACTIONS];

/*
 * Inference reads switchable ROM banks.  Banked gameplay code must enter it
 * through this fixed-bank bridge so execution resumes in the caller's bank.
 */
uint8_t gameplay_tf_cache_push_masked(uint8_t token,
                                      const uint8_t *allowed) NONBANKED;

void gameplay_runtime_init(void) BANKED;
void gameplay_runtime_handle_input(uint8_t keys) BANKED;

#endif /* GAMEPLAY_RUNTIME_H */
