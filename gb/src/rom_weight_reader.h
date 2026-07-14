#ifndef ROM_WEIGHT_READER_H
#define ROM_WEIGHT_READER_H

#include <stdint.h>

/* Platform hook used by the shared chunked reader. */
void rom_weight_select_chunk(void *context, uint16_t physical_bank);

#endif /* ROM_WEIGHT_READER_H */
