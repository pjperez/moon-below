#include <gb/gb.h>
#include "rom_weight_reader.h"

void rom_weight_select_chunk(void *context, uint16_t physical_bank) NONBANKED {
    (void)context;
    SWITCH_ROM((uint8_t)physical_bank);
}
