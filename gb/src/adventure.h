#ifndef ADVENTURE_H
#define ADVENTURE_H

#include <stdint.h>
#include <gb/gb.h>
#include "moon_engine.h"

#define ADVENTURE_ROOMS 14u
#define ADVENTURE_ACTIONS 54u
#define ADVENTURE_MAX_ACTIONS MOON_MAX_ACTIONS

/* Public byte offsets are the serialized 16-byte contract, not auxiliary
 * state.  UI reads are therefore views of the same truth used by transitions. */
#define MOON_BYTE_ROOM 0u
#define MOON_BYTE_INVENTORY 1u
#define MOON_BYTE_KNOWLEDGE 2u
#define MOON_BYTE_WARDEN_META 8u
#define MOON_BYTE_RESOURCE 9u
#define MOON_BYTE_TURN 11u
#define MOON_BYTE_ENDING 14u
#define MOON_BYTE_OUTCOME 15u

#define ADVENTURE_ITEM_LAMP 0x01u
#define ADVENTURE_ITEM_OIL 0x02u
#define ADVENTURE_ITEM_CRANK 0x04u
#define ADVENTURE_ITEM_KEY 0x08u
#define ADVENTURE_ITEM_FORK 0x10u
#define ADVENTURE_ITEM_MIRROR 0x20u
#define ADVENTURE_ITEM_PRISM 0x40u
#define ADVENTURE_ITEM_FEATHER 0x80u

#define ADVENTURE_KNOW_ECHO 0x01u
#define ADVENTURE_KNOW_CHART 0x02u
#define ADVENTURE_KNOW_BIND 0x04u
#define ADVENTURE_KNOW_TURN 0x08u
#define ADVENTURE_KNOW_BREAK 0x10u
#define ADVENTURE_KNOW_WARDEN 0x20u

extern MoonState adventure_state;
extern uint8_t adventure_prompt[MOON_PROMPT_TOKENS];

void adventure_reset(void) BANKED;
uint8_t adventure_available_actions(uint8_t *actions) BANKED;
uint8_t adventure_act(uint8_t action, uint8_t *prompt) BANKED;
uint8_t adventure_load_challenge(uint8_t index) BANKED;
uint8_t adventure_intro_prompt(uint8_t segment, uint8_t *prompt) BANKED;
uint8_t adventure_ending_prompt(uint8_t segment, uint8_t *prompt) BANKED;
uint8_t adventure_proof_prompt(uint8_t scenario, uint8_t *prompt) BANKED;

#endif
