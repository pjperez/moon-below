#include <stdio.h>
#include <stdint.h>
#include "moon_engine.h"

static uint8_t nibble(char value) {
    if (value >= '0' && value <= '9') return (uint8_t)(value - '0');
    if (value >= 'a' && value <= 'f') return (uint8_t)(value - 'a' + 10);
    return (uint8_t)(value - 'A' + 10);
}

int main(void) {
    char hex[33];
    unsigned action;
    MoonState before;
    MoonState after;
    MoonTransitionMeta meta;
    uint8_t actions[MOON_MAX_ACTIONS];
    uint8_t tokens[MOON_PROMPT_TOKENS];
    uint8_t count;
    uint8_t i;
    while (scanf("%32s %u", hex, &action) == 2) {
        for (i = 0u; i != MOON_STATE_BYTES; ++i)
            before.bytes[i] = (uint8_t)((nibble(hex[i * 2u]) << 4) | nibble(hex[i * 2u + 1u]));
        moon_transition(&before, (uint8_t)action, &after, &meta);
        count = moon_available_actions(&after, actions);
        moon_encode(&after, (uint8_t)action, tokens);
        printf("%u %u %u ", meta.valid, meta.turns, meta.noise);
        for (i = 0u; i != MOON_STATE_BYTES; ++i) printf("%02X", after.bytes[i]);
        printf(" %u", count);
        for (i = 0u; i != count; ++i) printf(" %u", actions[i]);
        for (i = 0u; i != MOON_PROMPT_TOKENS; ++i) printf(" %u", tokens[i]);
        putchar('\n');
    }
    return 0;
}
