#pragma bank 1
#include "ui_vocab.h"
#include "vocab.h"

void ui_vocab_copy(uint8_t token, char *destination) BANKED {
    const char *source = vocab[token];
    do { *destination++ = *source; } while (*source++);
}
