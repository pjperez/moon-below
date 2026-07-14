#ifndef UI_H
#define UI_H
#include <stdint.h>
#include <gb/gb.h>
#include "adventure.h"

#define UI_TOP_K 4
#define UI_ATTENTION_MAX 20

/* UI state is explicit: main.c owns input dispatch and these transitions own
 * presentation.  Inference never clears or lays out the screen. */
typedef enum {
    UI_STATE_BOOT,
    UI_STATE_TITLE,
    UI_STATE_INTRO,
    UI_STATE_INTRO_COMPLETE,
    UI_STATE_ROOM_VIEW,
    UI_STATE_ACTION_SELECT,
    UI_STATE_GENERATING,
    UI_STATE_NARRATION_COMPLETE,
    UI_STATE_STATUS,
    UI_STATE_PROOF_MENU,
    UI_STATE_PROOF_TECH,
    UI_STATE_ENDING,
    UI_STATE_ENDING_COMPLETE
} UiScreenState;

typedef enum {
    UI_NARRATION_GAMEPLAY,
    UI_NARRATION_INTRO,
    UI_NARRATION_ENDING,
    UI_NARRATION_PROOF
} UiNarrationMode;

typedef struct {
    uint16_t seed;
    uint16_t attention_checksum;
    uint8_t action;
    uint8_t selected_token;
    uint8_t candidate_count;
    uint8_t candidate_tokens[UI_TOP_K];
    int16_t candidate_scores[UI_TOP_K];
    uint8_t attention_length;
    uint8_t attention_buckets[UI_ATTENTION_MAX];
    uint8_t challenge_index;
    uint8_t mask_count;
    uint8_t output_length;
    uint8_t output_tokens[10];
    uint8_t previous_challenge;
    uint8_t previous_length;
    uint8_t previous_tokens[10];
} UiProof;

typedef struct {
    uint8_t state;
    uint8_t selected_action;
    uint8_t narration_row;
    uint8_t narration_column;
    uint8_t narration_overflow;
    uint8_t narration_first_row;
    uint8_t narration_last_row;
} UiRuntimeState;

extern volatile UiRuntimeState ui_runtime;

/* Exported instrumentation is consumed by the production-ROM UI verification
 * test.  A "tile write" is one character sent to the background tile map. */
extern volatile uint16_t ui_total_tile_writes;
extern volatile uint16_t ui_last_flush_writes;
extern volatile uint16_t ui_last_cursor_writes;
extern volatile uint16_t ui_last_token_writes;
extern volatile uint16_t ui_last_state_writes;
extern volatile uint8_t ui_full_redraw_count;
extern volatile uint8_t ui_display_action_count;
extern volatile uint8_t ui_display_actions[ADVENTURE_MAX_ACTIONS];

void ui_init(const uint8_t *actions, uint8_t action_count,
             uint8_t selected, const uint8_t *output,
             uint8_t output_length) BANKED;
void ui_show_title(void) BANKED;
void ui_start_gameplay(const uint8_t *actions, uint8_t action_count,
                       uint8_t selected) BANKED;
void ui_show_status(void) BANKED;
void ui_move_selection(uint8_t old_selection, uint8_t new_selection) BANKED;
void ui_generation_started(uint8_t action, uint8_t mode, uint8_t segment) BANKED;
void ui_token_selected(uint8_t token, const UiProof *proof) BANKED;
void ui_generation_finished(uint8_t mode, uint8_t segment) BANKED;
void ui_set_actions(void) BANKED;
void ui_reset_gameplay(const uint8_t *actions, uint8_t action_count,
                       uint8_t selected) BANKED;
void ui_show_proof(const UiProof *proof) BANKED;
void ui_show_proof_technical(const UiProof *proof) BANKED;
void ui_return_to_gameplay(const uint8_t *actions, uint8_t action_count,
                           uint8_t selected, const uint8_t *output,
                           uint8_t output_length) BANKED;

#endif
