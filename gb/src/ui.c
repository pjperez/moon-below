#pragma bank 4
#include <gbdk/console.h>
#include <gbdk/font.h>
#include <stdio.h>
#include "adventure.h"
#include "model_weights.h"
#include "ui.h"
#include "ui_vocab.h"
#include "vocab.h"

#define DMGFORMER_BUILD_FP "E4757CDA"
#define DMGFORMER_MODEL_ID "D24F32-V232-I6"

/* The console's usable, non-scrolling area is 20x17.  ui_shadow is the
 * authoritative gameplay tile map; ui_dirty is a bounded one-bit-per-cell
 * change set.  Both live for the entire program and are never aliased with
 * inference buffers. */
#define UI_WIDTH 20u
#define UI_HEIGHT 17u
#define UI_CELLS (UI_WIDTH * UI_HEIGHT)
#define UI_DIRTY_BYTES ((UI_CELLS + 7u) >> 3)
#define NARRATION_FIRST_ROW 2u
#define NARRATION_LAST_ROW 6u
#define ACTION_FIRST_ROW 10u

static char ui_shadow[UI_CELLS];
static uint8_t ui_dirty[UI_DIRTY_BYTES];
static char token_text[16];
static uint8_t ui_font_first_tile;
volatile uint8_t ui_display_action_count;
volatile uint8_t ui_display_actions[ADVENTURE_MAX_ACTIONS];

extern volatile uint8_t adventure_menu_count;
extern volatile uint8_t adventure_menu_actions[ADVENTURE_MAX_ACTIONS];
extern UiProof adventure_proof;

volatile UiRuntimeState ui_runtime;
volatile uint16_t ui_total_tile_writes;
volatile uint16_t ui_last_flush_writes;
volatile uint16_t ui_last_cursor_writes;
volatile uint16_t ui_last_token_writes;
volatile uint16_t ui_last_state_writes;
volatile uint8_t ui_full_redraw_count;

static const char *room_name(uint8_t room) {
    switch (room) {
        case 0u: return "FLOODED CELLAR";
        case 1u: return "PUMP GALLERY";
        case 2u: return "OSSUARY";
        case 3u: return "SERVICE STAIR";
        case 4u: return "WEST HALL";
        case 5u: return "STAR ARCHIVE";
        case 6u: return "LENS WORKSHOP";
        case 7u: return "RELIQUARY";
        case 8u: return "RAIN COURT";
        case 9u: return "CLOCKWORK CHAMBER";
        case 10u: return "OWL ROOST";
        case 11u: return "OBSERVATORY DOME";
        case 12u: return "MOON SHAFT";
        default: return "MOON GATE";
    }
}

/* Labels are deliberately at most eight tiles: each action owns one half of
 * the 20-tile grid and can never clip into its neighbour. */
static const char *action_name(uint8_t action) {
    switch (action) {
        case 0u: return "LOOK"; case 1u: return "LISTEN";
        case 2u: return "HIDE"; case 3u: return "WAIT";
        case 4u: return "TAKE LMP"; case 5u: return "LAMP";
        case 6u: return "REFILL"; case 7u: return "TAKE OIL";
        case 8u: return "CRANK"; case 9u: return "PRIME PMP";
        case 10u: return "SET PUMP"; case 11u: return "CELLAR";
        case 12u: return "PUMP"; case 13u: return "SLUICE";
        case 14u: return "DRAIN"; case 15u: return "STAIR";
        case 16u: return "HALL"; case 17u: return "ARCHIVE";
        case 18u: return "LEAVE"; case 19u: return "WORKSHOP";
        case 20u: return "GEARS"; case 21u: return "COURT";
        case 22u: return "ROOST"; case 23u: return "DOME";
        case 24u: return "SHAFT"; case 25u: return "OSSUARY";
        case 26u: return "RELIQRY"; case 27u: return "GATE";
        case 28u: return "LEAVE"; case 29u: return "FORK";
        case 30u: return "PRISM"; case 31u: return "USE FORK";
        case 32u: return "BELL"; case 33u: return "CHART";
        case 34u: return "KEY"; case 35u: return "MIRROR";
        case 36u: return "LEARN"; case 37u: return "OPEN VEIN";
        case 38u: return "PURIFY"; case 39u: return "MOONWASH";
        case 40u: return "PRIME"; case 41u: return "SET GEAR";
        case 42u: return "SPEAK"; case 43u: return "TOUCH";
        case 44u: return "SET PRSM"; case 45u: return "SET MIRR";
        case 46u: return "ALIGN"; case 47u: return "FORCE";
        case 48u: return "LEAVE"; case 49u: return "UNKNOWN";
        case 50u: return "BIND"; case 51u: return "TURN";
        case 52u: return "SEVER"; default: return "CLAIM";
    }
}

static const char *ending_name(uint8_t ending) {
    switch (ending) {
        case MOON_END_FLED_AT_DAWN: return "FLED AT DAWN";
        case MOON_END_SEALED_MERCY: return "SEALED MERCY";
        case MOON_END_OPEN_SKY: return "OPEN SKY";
        case MOON_END_STARLESS_MORNING: return "STARLESS MORNING";
        case MOON_END_NEW_WARDEN: return "NEW WARDEN";
        default: return "TAKEN BELOW";
    }
}

static void copy_actions(const uint8_t *actions, uint8_t count) {
    uint8_t i;
    ui_display_action_count = count;
    for (i = 0u; i < ADVENTURE_MAX_ACTIONS; i++)
        ui_display_actions[i] = i < count ? actions[i] : 255u;
}

static uint8_t text_length(const char *text) {
    uint8_t length = 0u;
    while (text[length]) length++;
    return length;
}

static uint16_t cell_index(uint8_t x, uint8_t y) {
    return (uint16_t)y * UI_WIDTH + x;
}

static void mark_dirty(uint16_t index) {
    ui_dirty[index >> 3] |= (uint8_t)(1u << (index & 7u));
}

static uint8_t is_dirty(uint16_t index) {
    return (uint8_t)(ui_dirty[index >> 3] & (uint8_t)(1u << (index & 7u)));
}

static void clear_dirty(uint16_t index) {
    ui_dirty[index >> 3] &= (uint8_t)~(uint8_t)(1u << (index & 7u));
}

static void set_tile(uint8_t x, uint8_t y, char value) {
    uint16_t index;
    if (x >= UI_WIDTH || y >= UI_HEIGHT) return;
    index = cell_index(x, y);
    if (ui_shadow[index] != value) {
        ui_shadow[index] = value;
        mark_dirty(index);
    }
}

static void write_text(uint8_t x, uint8_t y, const char *text) {
    while (*text && x < UI_WIDTH) set_tile(x++, y, *text++);
}

static void clear_row(uint8_t row) {
    uint8_t x;
    for (x = 0u; x < UI_WIDTH; x++) set_tile(x, row, ' ');
}

static void clear_region(uint8_t first_row, uint8_t last_row) {
    uint8_t row;
    for (row = first_row; row <= last_row; row++) clear_row(row);
}

static void centered(uint8_t row, const char *text) {
    uint8_t length = text_length(text);
    clear_row(row);
    write_text(length < UI_WIDTH ? (uint8_t)((UI_WIDTH - length) >> 1) : 0u,
               row, text);
}

/* Flush contiguous runs so one gotoxy serves several changed cells.  All VRAM
 * writes happen after one VBlank wait and no gameplay path writes unchanged
 * cells. */
static uint16_t flush_dirty(void) {
    uint8_t y, x, chunk;
    uint16_t writes = 0u;
    for (y = 0u; y < UI_HEIGHT; y++) {
        x = 0u;
        while (x < UI_WIDTH) {
            uint16_t index = cell_index(x, y);
            if (!is_dirty(index)) { x++; continue; }
            /* Four direct font-tile writes are a conservative DMG VBlank
             * budget and avoid console cursor/scroll side effects. */
            wait_vbl_done();
            chunk = 0u;
            while (x < UI_WIDTH && chunk < 4u) {
                index = cell_index(x, y);
                if (!is_dirty(index)) break;
                set_bkg_tile_xy(x, (uint8_t)(y + 1u),
                                (uint8_t)(ui_font_first_tile +
                                          (uint8_t)(ui_shadow[index] - ' ')));
                clear_dirty(index);
                writes++;
                chunk++;
                x++;
            }
        }
    }
    ui_last_flush_writes = writes;
    ui_total_tile_writes = (uint16_t)(ui_total_tile_writes + writes);
    return writes;
}

static void begin_full_redraw(void) {
    uint16_t index;
    cls();
    /* cls() selects the console tile set but leaves LCDC bit 0 clear until
     * the console printer is used.  The gameplay UI writes font tiles
     * directly, so make the background layer visible explicitly. */
    SHOW_BKG;
    ui_full_redraw_count++;
    ui_total_tile_writes = (uint16_t)(ui_total_tile_writes + 360u);
    for (index = 0u; index < UI_CELLS; index++) ui_shadow[index] = ' ';
    for (index = 0u; index < UI_DIRTY_BYTES; index++) ui_dirty[index] = 0u;
}

static void draw_divider(uint8_t row) {
    uint8_t x;
    for (x = 0u; x < UI_WIDTH; x++) set_tile(x, row, '-');
}

static void draw_status(void) {
    uint8_t resource = adventure_state.bytes[MOON_BYTE_RESOURCE];
    uint8_t inventory = adventure_state.bytes[MOON_BYTE_INVENTORY];
    uint8_t threat = (uint8_t)(adventure_state.bytes[MOON_BYTE_WARDEN_META] & 3u);
    clear_row(8u);
    if (threat >= 2u) {
        centered(8u, "FOOTSTEPS NEAR");
    } else if (threat == 1u) {
        centered(8u, "FOOTSTEPS DISTANT");
    } else if (inventory & ADVENTURE_ITEM_LAMP) {
        write_text(3u, 8u, (resource & 8u) ? "LAMP LIT" : "LAMP COLD");
        write_text(13u, 8u, (resource & 7u) ? "FUEL " : "EMPTY");
        if (resource & 7u) set_tile(18u, 8u, (char)('0' + (resource & 7u)));
    } else {
        centered(8u, "NO LAMP");
    }
}

static void draw_action_grid(void) {
    uint8_t index;
    clear_region(ACTION_FIRST_ROW, 13u);
    for (index = 0u; index < ui_display_action_count; index++) {
        uint8_t x = (index & 1u) ? 12u : 2u;
        uint8_t y = (uint8_t)(ACTION_FIRST_ROW + (index >> 1));
        write_text(x, y, action_name(ui_display_actions[index]));
    }
    if (ui_runtime.selected_action < ui_display_action_count) {
        uint8_t x = (ui_runtime.selected_action & 1u) ? 10u : 0u;
        uint8_t y = (uint8_t)(ACTION_FIRST_ROW + (ui_runtime.selected_action >> 1));
        set_tile(x, y, '>');
    }
}

static void draw_frame(void) {
    centered(0u, room_name(adventure_state.bytes[MOON_BYTE_ROOM]));
    draw_divider(1u);
    draw_divider(7u);
    draw_status();
    centered(9u, "ACTIONS");
    draw_action_grid();
    centered(15u, "A:ACT SELECT:STATUS");
    centered(16u, "START:PROOF B:TITLE");
}

static void reset_narration_cursor(uint8_t first, uint8_t last) {
    ui_runtime.narration_first_row = first;
    ui_runtime.narration_last_row = last;
    ui_runtime.narration_row = first;
    ui_runtime.narration_column = 0u;
    ui_runtime.narration_overflow = 0u;
}

static void append_token(uint8_t token) {
    const char *word;
    uint8_t length, spacing, index;
    ui_vocab_copy(token, token_text);
    word = token_text;
    length = text_length(word);
    spacing = (uint8_t)(ui_runtime.narration_column != 0u && token != TOK_DOT && token != TOK_EOS);
    if ((uint8_t)(ui_runtime.narration_column + spacing + length) > UI_WIDTH) {
        ui_runtime.narration_row++;
        ui_runtime.narration_column = 0u;
        spacing = 0u;
    }
    if (ui_runtime.narration_row > ui_runtime.narration_last_row) {
        ui_runtime.narration_overflow = 1u;
        return;
    }
    if (spacing) set_tile(ui_runtime.narration_column++, ui_runtime.narration_row, ' ');
    for (index = 0u; index < length && ui_runtime.narration_column < UI_WIDTH; index++)
        set_tile(ui_runtime.narration_column++, ui_runtime.narration_row, word[index]);
}

static void render_existing_tokens(const uint8_t *output, uint8_t output_length) {
    uint8_t index;
    clear_region(NARRATION_FIRST_ROW, NARRATION_LAST_ROW);
    reset_narration_cursor(NARRATION_FIRST_ROW, NARRATION_LAST_ROW);
    if (!output_length) {
        centered(3u, "CHOOSE AN ACTION");
        return;
    }
    for (index = 0u; index < output_length; index++) append_token(output[index]);
}

static void enter_gameplay(const uint8_t *actions, uint8_t action_count,
                           uint8_t selected, const uint8_t *output,
                           uint8_t output_length) {
    copy_actions(actions, action_count);
    ui_runtime.selected_action = selected;
    ui_runtime.state = UI_STATE_ROOM_VIEW;
    begin_full_redraw();
    draw_frame();
    render_existing_tokens(output, output_length);
    ui_last_state_writes = flush_dirty();
    ui_runtime.state = adventure_state.bytes[MOON_BYTE_ENDING] != MOON_END_NONE ?
                       UI_STATE_ENDING : UI_STATE_ACTION_SELECT;
}

void ui_show_title(void) BANKED {
    begin_full_redraw();
    centered(0u, ".######.");
    centered(1u, "##########");
    centered(2u, "####  ####");
    centered(3u, "--'######'--");
    centered(4u, "##");
    centered(5u, "####");
    centered(6u, "######");
    centered(8u, "M O O N");
    centered(9u, "B E L O W");
    centered(12u, "A TRANSFORMER");
    centered(13u, "ADVENTURE");
    centered(15u, "PRESS START");
    centered(16u, "SELECT: ML PROOF");
    ui_runtime.state = UI_STATE_TITLE;
    ui_last_state_writes = flush_dirty();
}

void ui_start_gameplay(const uint8_t *actions, uint8_t action_count,
                       uint8_t selected) BANKED {
    enter_gameplay(actions, action_count, selected, 0, 0u);
}

void ui_init(const uint8_t *actions, uint8_t action_count,
             uint8_t selected, const uint8_t *output,
             uint8_t output_length) BANKED {
    font_t font;
    font_init();
    font = font_load(font_ibm);
    font_set(font);
    ui_font_first_tile = ((pmfont_handle)font)->first_tile;
    ui_total_tile_writes = 0u;
    ui_last_flush_writes = 0u;
    ui_last_cursor_writes = 0u;
    ui_last_token_writes = 0u;
    ui_last_state_writes = 0u;
    ui_full_redraw_count = 0u;
    ui_runtime.state = UI_STATE_BOOT;
    (void)actions; (void)action_count; (void)selected;
    (void)output; (void)output_length;
    ui_show_title();
}

static const char *condition_name(uint8_t condition) {
    switch (condition) {
        case 0u: return "CLEAR";
        case 1u: return "MOON-MARKED";
        case 2u: return "CORRUPTED";
        default: return "POSSESSED";
    }
}

void ui_show_status(void) BANKED {
    uint8_t inventory = adventure_state.bytes[MOON_BYTE_INVENTORY];
    uint8_t knowledge = adventure_state.bytes[MOON_BYTE_KNOWLEDGE];
    uint8_t resource = adventure_state.bytes[MOON_BYTE_RESOURCE];
    begin_full_redraw();
    centered(0u, "STATUS");
    draw_divider(1u);
    write_text(0u, 2u, "ITEMS");
    if (!inventory) write_text(2u, 3u, "NONE");
    if (inventory & ADVENTURE_ITEM_LAMP) write_text(2u, 3u, "LAMP");
    if (inventory & ADVENTURE_ITEM_OIL) write_text(11u, 3u, "OIL");
    if (inventory & ADVENTURE_ITEM_CRANK) write_text(2u, 4u, "CRANK");
    if (inventory & ADVENTURE_ITEM_KEY) write_text(11u, 4u, "MOON KEY");
    if (inventory & ADVENTURE_ITEM_FORK) write_text(2u, 5u, "ECHO FORK");
    if (inventory & ADVENTURE_ITEM_MIRROR) write_text(11u, 5u, "MIRROR");
    if (inventory & ADVENTURE_ITEM_PRISM) write_text(2u, 6u, "PRISM");
    if (inventory & ADVENTURE_ITEM_FEATHER) write_text(11u, 6u, "FEATHER");
    draw_divider(7u);
    write_text(0u, 8u, "CONDITION");
    write_text(2u, 9u, condition_name((uint8_t)(resource >> 6)));
    if (inventory & ADVENTURE_ITEM_LAMP) {
        write_text(2u, 10u, (resource & 8u) ? "LAMP LIT" : "LAMP COLD");
        if (!(resource & 7u)) write_text(12u, 10u, "EMPTY");
    }
    write_text(0u, 11u, "CLUES");
    if (!knowledge) write_text(2u, 12u, "NONE YET");
    if (knowledge & ADVENTURE_KNOW_ECHO) write_text(2u, 12u, "ECHO");
    if (knowledge & ADVENTURE_KNOW_CHART) write_text(9u, 12u, "CHART");
    if (knowledge & ADVENTURE_KNOW_BIND) write_text(2u, 13u, "BIND");
    if (knowledge & ADVENTURE_KNOW_TURN) write_text(9u, 13u, "TURN");
    if (knowledge & ADVENTURE_KNOW_BREAK) write_text(15u, 13u, "BREAK");
    if (knowledge & ADVENTURE_KNOW_WARDEN)
        centered(14u, "WARDEN FOLLOWS SOUND");
    centered(16u, "SELECT / B: BACK");
    ui_runtime.state = UI_STATE_STATUS;
    ui_last_state_writes = flush_dirty();
}

void ui_move_selection(uint8_t old_selection, uint8_t new_selection) BANKED {
    uint8_t old_x, old_y, new_x, new_y;
    if (old_selection == new_selection || new_selection >= ui_display_action_count) return;
    old_x = (old_selection & 1u) ? 10u : 0u;
    old_y = (uint8_t)(ACTION_FIRST_ROW + (old_selection >> 1));
    new_x = (new_selection & 1u) ? 10u : 0u;
    new_y = (uint8_t)(ACTION_FIRST_ROW + (new_selection >> 1));
    set_tile(old_x, old_y, ' ');
    set_tile(new_x, new_y, '>');
    ui_runtime.selected_action = new_selection;
    ui_runtime.state = UI_STATE_ACTION_SELECT;
    ui_last_cursor_writes = flush_dirty();
}

static const char *proof_scenario(uint8_t index) {
    switch (index & 3u) {
        case 0u: return "CELLAR / WARDEN FAR";
        case 1u: return "CELLAR / WARDEN NEAR";
        case 2u: return "ARCHIVE / WARDEN FAR";
        default: return "GEARS / WARDEN NEAR";
    }
}

void ui_generation_started(uint8_t action, uint8_t mode, uint8_t segment) BANKED {
    (void)action;
    if (mode == UI_NARRATION_INTRO) {
        if (segment == 0u) begin_full_redraw();
        else {
            clear_region(4u, 16u);
        }
        centered(0u, "MOON BELOW");
        draw_divider(1u);
        centered(2u, "GENERATED PROLOGUE");
        reset_narration_cursor(4u, 11u);
        centered(14u, "GENERATING...");
        ui_runtime.state = UI_STATE_INTRO;
    } else if (mode == UI_NARRATION_ENDING) {
        if (segment == 1u) begin_full_redraw();
        else clear_region(2u, 16u);
        centered(0u, ending_name(adventure_state.bytes[MOON_BYTE_ENDING]));
        draw_divider(1u);
        centered(2u, segment == 1u ? "CONSEQUENCE" : "FINAL IMAGE");
        reset_narration_cursor(4u, 11u);
        centered(14u, "GENERATING...");
        ui_runtime.state = UI_STATE_ENDING;
    } else if (mode == UI_NARRATION_PROOF) {
        if (ui_runtime.state == UI_STATE_PROOF_MENU) {
            clear_region(3u, 16u);
        } else {
            begin_full_redraw();
        }
        centered(0u, "ML CONTEXT PROOF");
        centered(1u, proof_scenario(segment));
        draw_divider(2u);
        centered(3u, "GENERATED, NOT STORED");
        reset_narration_cursor(4u, 8u);
        centered(14u, "GENERATING...");
        ui_runtime.state = UI_STATE_PROOF_MENU;
        adventure_proof.previous_challenge = segment;
    } else {
        ui_runtime.state = UI_STATE_GENERATING;
        clear_region(NARRATION_FIRST_ROW, NARRATION_LAST_ROW);
        reset_narration_cursor(NARRATION_FIRST_ROW, NARRATION_LAST_ROW);
        centered(14u, "GENERATING...");
        centered(0u, room_name(adventure_state.bytes[MOON_BYTE_ROOM]));
        draw_status();
    }
    ui_last_state_writes = flush_dirty();
}

void ui_token_selected(uint8_t token, const UiProof *proof) BANKED {
    (void)proof;
    append_token(token);
    ui_last_token_writes = flush_dirty();
}

static void write_u8(uint8_t x, uint8_t y, uint8_t value) {
    if (value >= 100u) set_tile(x++, y, (char)('0' + value / 100u));
    if (value >= 10u) set_tile(x++, y, (char)('0' + (value / 10u) % 10u));
    set_tile(x, y, (char)('0' + value % 10u));
}

static void write_u16(uint8_t x, uint8_t y, uint16_t value) {
    char digits[6];
    uint8_t length = 0u;
    do { digits[length++] = (char)('0' + value % 10u); value /= 10u; } while (value && length < 5u);
    while (length) set_tile(x++, y, digits[--length]);
}

void ui_generation_finished(uint8_t mode, uint8_t segment) BANKED {
    if (mode == UI_NARRATION_INTRO) {
        clear_row(14u);
        write_text(5u, 14u, "SEGMENT "); write_u8(13u, 14u, (uint8_t)(segment + 1u));
        write_text(15u, 14u, "OF 4");
        centered(16u, segment == 3u ? "A: ENTER THE CELLAR" : "A: CONTINUE");
        ui_runtime.state = UI_STATE_INTRO_COMPLETE;
        ui_last_state_writes = flush_dirty();
        return;
    }
    if (mode == UI_NARRATION_ENDING) {
        clear_row(14u);
        write_text(5u, 14u, "SEGMENT "); write_u8(13u, 14u, (uint8_t)(segment + 1u));
        write_text(15u, 14u, "OF 3");
        centered(16u, segment == 2u ? "START: PLAY AGAIN" : "A: CONTINUE");
        ui_runtime.state = segment == 2u ? UI_STATE_ENDING_COMPLETE : UI_STATE_ENDING;
        ui_last_state_writes = flush_dirty();
        return;
    }
    if (mode == UI_NARRATION_PROOF) {
        clear_region(9u, 16u);
        write_text(0u, 9u, "ACTIVE MASK "); write_u8(12u, 9u, adventure_proof.mask_count);
        write_text(0u, 10u, "SEED "); write_u16(5u, 10u, adventure_proof.seed);
        write_text(0u, 11u, "TOP ");
        if (adventure_proof.candidate_count) {
            ui_vocab_copy(adventure_proof.candidate_tokens[0], token_text);
            write_text(4u, 11u, token_text);
        }
        if (adventure_proof.candidate_count > 1u) {
            ui_vocab_copy(adventure_proof.candidate_tokens[1], token_text);
            write_text(12u, 11u, token_text);
        }
        centered(13u, "A: SAME / NEW SEED");
        centered(14u, "SELECT: CHANGE STATE");
        centered(15u, "START: TOKEN DATA");
        centered(16u, "B: BACK");
        ui_runtime.state = UI_STATE_PROOF_MENU;
        ui_last_state_writes = flush_dirty();
        return;
    }
    clear_row(14u);
    centered(0u, room_name(adventure_state.bytes[MOON_BYTE_ROOM]));
    draw_status();
    if (adventure_state.bytes[MOON_BYTE_ENDING] != MOON_END_NONE) {
        centered(0u, ending_name(adventure_state.bytes[MOON_BYTE_ENDING]));
        clear_region(7u, 16u);
        draw_divider(7u);
        centered(8u, "ENDING SEGMENT 1/3");
        centered(15u, "A: CONTINUE");
        ui_runtime.state = UI_STATE_ENDING;
    } else {
        copy_actions((const uint8_t *)adventure_menu_actions, adventure_menu_count);
        ui_runtime.selected_action = 0u;
        centered(9u, "ACTIONS");
        draw_action_grid();
        ui_runtime.state = UI_STATE_NARRATION_COMPLETE;
    }
    ui_last_state_writes = flush_dirty();
}

void ui_set_actions(void) BANKED {
    copy_actions((const uint8_t *)adventure_menu_actions, adventure_menu_count);
    ui_runtime.selected_action = 0u;
    if (adventure_state.bytes[MOON_BYTE_ENDING] != MOON_END_NONE) return;
    centered(9u, "ACTIONS");
    draw_action_grid();
    ui_runtime.state = UI_STATE_ACTION_SELECT;
    ui_last_state_writes = flush_dirty();
}

void ui_reset_gameplay(const uint8_t *actions, uint8_t action_count,
                       uint8_t selected) BANKED {
    copy_actions(actions, action_count);
    ui_runtime.selected_action = selected;
    centered(0u, room_name(adventure_state.bytes[MOON_BYTE_ROOM]));
    draw_status();
    render_existing_tokens(0, 0u);
    centered(9u, "ACTIONS");
    draw_action_grid();
    clear_row(14u);
    centered(15u, "A:ACT SELECT:STATUS");
    centered(16u, "START:PROOF B:TITLE");
    ui_runtime.state = UI_STATE_ACTION_SELECT;
    ui_last_state_writes = flush_dirty();
}

static void inspection_page(const UiProof *proof) {
    uint8_t i;
    begin_full_redraw();
    printf("ML TOKEN DATA\n");
    printf("MODEL %s\n", DMGFORMER_MODEL_ID);
    printf("FP %s\n", DMGFORMER_BUILD_FP);
    printf("SEED %u MASK %u\n", proof->seed, proof->mask_count);
    printf("PROMPT TOKEN IDS\n");
    for (i = 0u; i < MOON_PROMPT_TOKENS; i++) {
        printf("%u", adventure_prompt[i]);
        if (i == 2u || i == 5u || i == 8u) printf("\n");
        else printf(" ");
    }
    ui_vocab_copy(proof->selected_token, token_text);
    printf("SELECTED %s\n", token_text);
    printf("TOP MODEL SCORES\n");
    for (i = 0u; i < proof->candidate_count; i++) {
        ui_vocab_copy(proof->candidate_tokens[i], token_text);
        printf("%s %d\n", token_text, proof->candidate_scores[i]);
    }
    gotoxy(0u, 16u); printf("ATTN %u", proof->attention_checksum);
    gotoxy(0u, 17u); printf("START: CONTEXT");
}

void ui_show_proof(const UiProof *proof) BANKED {
    uint8_t i;
    begin_full_redraw();
    centered(0u, "ML CONTEXT PROOF");
    centered(1u, proof_scenario(proof->challenge_index));
    draw_divider(2u);
    centered(3u, "GENERATED, NOT STORED");
    reset_narration_cursor(4u, 8u);
    for (i = 0u; i < proof->output_length; i++) append_token(proof->output_tokens[i]);
    write_text(0u, 9u, "ACTIVE MASK "); write_u8(12u, 9u, proof->mask_count);
    write_text(0u, 10u, "SEED "); write_u16(5u, 10u, proof->seed);
    centered(13u, "A: SAME / NEW SEED");
    centered(14u, "SELECT: CHANGE STATE");
    centered(15u, "START: TOKEN DATA");
    centered(16u, "B: BACK");
    ui_runtime.state = UI_STATE_PROOF_MENU;
    ui_last_state_writes = flush_dirty();
}

void ui_show_proof_technical(const UiProof *proof) BANKED {
    inspection_page(proof);
    ui_runtime.state = UI_STATE_PROOF_TECH;
}

void ui_return_to_gameplay(const uint8_t *actions, uint8_t action_count,
                           uint8_t selected, const uint8_t *output,
                           uint8_t output_length) BANKED {
    enter_gameplay(actions, action_count, selected, output, output_length);
}
