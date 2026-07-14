/* Fixed-bank entry point; cold gameplay/generation orchestration is Bank 5. */
#include <gb/gb.h>
#include <stdint.h>
#include "gameplay_runtime.h"
#include "transformer.h"

static void vblank_counter(void) { adventure_frames++; }

uint8_t gameplay_tf_cache_push_masked(uint8_t token,
                                      const uint8_t *allowed) NONBANKED {
    uint8_t caller_bank = CURRENT_BANK;
    uint8_t result = tf_cache_push_masked(token, allowed);
    SWITCH_ROM(caller_bank);
    return result;
}

void main(void) {
    adventure_frames = 0;
    add_VBL(vblank_counter);
    set_interrupts(VBL_IFLAG);
    DISPLAY_ON;
    gameplay_runtime_init();

    for (;;) {
        uint8_t keys = waitpad(J_UP | J_DOWN | J_LEFT | J_RIGHT |
                               J_A | J_B | J_START | J_SELECT);
        gameplay_runtime_handle_input(keys);
        waitpadup();
    }
}
