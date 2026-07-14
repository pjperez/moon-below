#pragma bank 6
/* Moon Below adapter: deterministic Bank-6 truth -> vocabulary token IDs. */
#include "adventure.h"
#include "vocab.h"

MoonState adventure_state;
uint8_t adventure_prompt[MOON_PROMPT_TOKENS];

static const uint8_t room_tokens[14] = {
    TOK_ROOM_FLOODED_CELLAR, TOK_ROOM_PUMP_GALLERY, TOK_ROOM_OSSUARY,
    TOK_ROOM_SERVICE_STAIR, TOK_ROOM_WEST_HALL, TOK_ROOM_STAR_ARCHIVE,
    TOK_ROOM_LENS_WORKSHOP, TOK_ROOM_RELIQUARY, TOK_ROOM_RAIN_COURT,
    TOK_ROOM_CLOCKWORK_CHAMBER, TOK_ROOM_OWL_ROOST,
    TOK_ROOM_OBSERVATORY_DOME, TOK_ROOM_MOON_SHAFT, TOK_ROOM_MOON_GATE
};
static const uint8_t light_tokens[3] = {
    TOK_LIGHT_AMBIENT, TOK_LIGHT_LIT, TOK_LIGHT_DARK
};
static const uint8_t threat_tokens[4] = {
    TOK_THREAT_STILL, TOK_THREAT_ECHO, TOK_THREAT_NEAR, TOK_THREAT_COLLISION
};
static const uint8_t condition_tokens[4] = {
    TOK_CONDITION_CLEAR, TOK_CONDITION_TAINTED,
    TOK_CONDITION_CORRUPT, TOK_CONDITION_POSSESSED
};
static const uint8_t item_tokens[9] = {
    TOK_ITEM_NONE, TOK_ITEM_LAMP, TOK_ITEM_OIL, TOK_ITEM_CRANK, TOK_ITEM_KEY,
    TOK_ITEM_FORK, TOK_ITEM_MIRROR, TOK_ITEM_PRISM, TOK_ITEM_FEATHER
};
static const uint8_t local_tokens[28] = {
    TOK_LOCAL_NONE, TOK_LOCAL_WATER_HIGH, TOK_LOCAL_WATER_DRAINED,
    TOK_LOCAL_PUMP_IDLE, TOK_LOCAL_PUMP_PRIMED, TOK_LOCAL_PUMP_DRAINED,
    TOK_LOCAL_BONE_BELL, TOK_LOCAL_BELL_SPENT, TOK_LOCAL_SILVER_OPEN,
    TOK_LOCAL_STAR_CHART, TOK_LOCAL_CHART_READ, TOK_LOCAL_GLASS_TOOLS,
    TOK_LOCAL_BREAK_RUNE, TOK_LOCAL_VEIN_OPEN, TOK_LOCAL_MOON_RAIN,
    TOK_LOCAL_RAIN_SPENT, TOK_LOCAL_GEARS_IDLE, TOK_LOCAL_GEARS_PRIMED,
    TOK_LOCAL_GEARS_MOVING, TOK_LOCAL_VESPER_UNMET, TOK_LOCAL_VESPER_WARY,
    TOK_LOCAL_VESPER_ALLIED, TOK_LOCAL_VESPER_FLED, TOK_LOCAL_ORRERY_IDLE,
    TOK_LOCAL_ORRERY_OPEN, TOK_LOCAL_ORRERY_TRUE,
    TOK_LOCAL_WARDEN_CHAINS, TOK_LOCAL_MOON_GATE
};
static const uint8_t action_tokens[10] = {
    TOK_ACTION_LOOK, TOK_ACTION_LISTEN, TOK_ACTION_TAKE, TOK_ACTION_USE,
    TOK_ACTION_ENTER, TOK_ACTION_HIDE, TOK_ACTION_WAIT, TOK_ACTION_SPEAK,
    TOK_ACTION_TOUCH, TOK_ACTION_LEAVE
};
static const uint8_t outcome_tokens[36] = {
    TOK_OUTCOME_LOOK, TOK_OUTCOME_LISTEN_FAR, TOK_OUTCOME_LISTEN_NEAR,
    TOK_OUTCOME_WAIT, TOK_OUTCOME_ITEM, TOK_OUTCOME_LAMP_LIT,
    TOK_OUTCOME_LAMP_EXTINGUISHED, TOK_OUTCOME_LAMP_REFILLED,
    TOK_OUTCOME_MACHINE, TOK_OUTCOME_ENTERED, TOK_OUTCOME_DARK_ENTRY,
    TOK_OUTCOME_FLOODED_CROSSING, TOK_OUTCOME_ECHO_LEARNED,
    TOK_OUTCOME_CHART_LEARNED, TOK_OUTCOME_BREAK_LEARNED,
    TOK_OUTCOME_PUZZLE, TOK_OUTCOME_BELL, TOK_OUTCOME_KEY_TAKEN,
    TOK_OUTCOME_KEY_PURIFIED, TOK_OUTCOME_VESPER_WARY,
    TOK_OUTCOME_VESPER_ALLIED, TOK_OUTCOME_VESPER_WARNED,
    TOK_OUTCOME_VESPER_FLED, TOK_OUTCOME_MOONWASH,
    TOK_OUTCOME_ORRERY_ALIGNED, TOK_OUTCOME_ORRERY_FORCED,
    TOK_OUTCOME_OPTIC, TOK_OUTCOME_UNKNOWN,
    TOK_OUTCOME_ENDING_FLED, TOK_OUTCOME_ENDING_BIND,
    TOK_OUTCOME_ENDING_TURN, TOK_OUTCOME_ENDING_SEVER,
    TOK_OUTCOME_ENDING_CLAIM, TOK_OUTCOME_CAPTURE, TOK_OUTCOME_HIDDEN,
    TOK_OUTCOME_FEATHER
};
static const uint8_t mood_tokens[6] = {
    TOK_MOOD_WATCHFUL, TOK_MOOD_DREAD, TOK_MOOD_DISCOVERY,
    TOK_MOOD_LOSS, TOK_MOOD_IRREVERSIBLE, TOK_MOOD_ENDING
};

void adventure_reset(void) BANKED {
    moon_reset(&adventure_state, 40u);
}

uint8_t adventure_available_actions(uint8_t *actions) BANKED {
    return moon_available_actions(&adventure_state, actions);
}

uint8_t adventure_act(uint8_t action, uint8_t *prompt) BANKED {
    MoonState after;
    MoonTransitionMeta meta;
    uint8_t slots[MOON_PROMPT_TOKENS];
    uint8_t i;
    moon_transition(&adventure_state, action, &after, &meta);
    if (!meta.valid) return 0u;
    adventure_state = after;
    moon_encode(&adventure_state, action, slots);
    prompt[0] = room_tokens[slots[0]];
    prompt[1] = light_tokens[slots[1]];
    prompt[2] = threat_tokens[slots[2]];
    prompt[3] = condition_tokens[slots[3]];
    prompt[4] = item_tokens[slots[4]];
    prompt[5] = local_tokens[slots[5]];
    prompt[6] = action_tokens[slots[6]];
    prompt[7] = outcome_tokens[slots[7]];
    prompt[8] = mood_tokens[slots[8]];
    for (i = 0u; i < MOON_PROMPT_TOKENS; i++) adventure_prompt[i] = prompt[i];
    return MOON_PROMPT_TOKENS;
}

uint8_t adventure_load_challenge(uint8_t index) BANKED {
    /* Inspection changes only the deterministic reset seed.  It never injects
     * progress flags or bypasses a route predicate. */
    moon_reset(&adventure_state, (uint16_t)(40u + index));
    return (uint8_t)(index % 3u);
}

static uint8_t publish_prompt(const uint8_t *source, uint8_t *prompt) {
    uint8_t i;
    for (i = 0u; i < MOON_PROMPT_TOKENS; i++) {
        prompt[i] = source[i];
        adventure_prompt[i] = source[i];
    }
    return MOON_PROMPT_TOKENS;
}

uint8_t adventure_intro_prompt(uint8_t segment, uint8_t *prompt) BANKED {
    static const uint8_t intro[4][MOON_PROMPT_TOKENS] = {
        { TOK_ROOM_OBSERVATORY_DOME, TOK_LIGHT_AMBIENT, TOK_THREAT_STILL,
          TOK_CONDITION_CLEAR, TOK_ITEM_NONE, TOK_LOCAL_ORRERY_IDLE,
          TOK_ACTION_LOOK, TOK_OUTCOME_INTRO_PLACE, TOK_MOOD_DISCOVERY },
        { TOK_ROOM_FLOODED_CELLAR, TOK_LIGHT_DARK, TOK_THREAT_STILL,
          TOK_CONDITION_CLEAR, TOK_ITEM_LAMP, TOK_LOCAL_WATER_HIGH,
          TOK_ACTION_LOOK, TOK_OUTCOME_INTRO_WAKE, TOK_MOOD_WATCHFUL },
        { TOK_ROOM_MOON_SHAFT, TOK_LIGHT_DARK, TOK_THREAT_NEAR,
          TOK_CONDITION_CLEAR, TOK_ITEM_NONE, TOK_LOCAL_WARDEN_CHAINS,
          TOK_ACTION_LISTEN, TOK_OUTCOME_INTRO_THREAT, TOK_MOOD_DREAD },
        { TOK_ROOM_MOON_GATE, TOK_LIGHT_AMBIENT, TOK_THREAT_STILL,
          TOK_CONDITION_CLEAR, TOK_ITEM_KEY, TOK_LOCAL_MOON_GATE,
          TOK_ACTION_TOUCH, TOK_OUTCOME_INTRO_GOAL, TOK_MOOD_IRREVERSIBLE },
    };
    return publish_prompt(intro[segment & 3u], prompt);
}

uint8_t adventure_ending_prompt(uint8_t segment, uint8_t *prompt) BANKED {
    uint8_t copy[MOON_PROMPT_TOKENS];
    uint8_t i;
    for (i = 0u; i < MOON_PROMPT_TOKENS; i++) copy[i] = adventure_prompt[i];
    copy[8] = segment == 1u ? TOK_MOOD_IRREVERSIBLE : TOK_MOOD_LOSS;
    return publish_prompt(copy, prompt);
}

uint8_t adventure_proof_prompt(uint8_t scenario, uint8_t *prompt) BANKED {
    static const uint8_t proof[4][MOON_PROMPT_TOKENS] = {
        { TOK_ROOM_FLOODED_CELLAR, TOK_LIGHT_DARK, TOK_THREAT_STILL,
          TOK_CONDITION_CLEAR, TOK_ITEM_LAMP, TOK_LOCAL_WATER_HIGH,
          TOK_ACTION_LISTEN, TOK_OUTCOME_LISTEN_FAR, TOK_MOOD_WATCHFUL },
        { TOK_ROOM_FLOODED_CELLAR, TOK_LIGHT_DARK, TOK_THREAT_NEAR,
          TOK_CONDITION_CLEAR, TOK_ITEM_LAMP, TOK_LOCAL_WATER_HIGH,
          TOK_ACTION_LISTEN, TOK_OUTCOME_LISTEN_NEAR, TOK_MOOD_DREAD },
        { TOK_ROOM_STAR_ARCHIVE, TOK_LIGHT_DARK, TOK_THREAT_STILL,
          TOK_CONDITION_CLEAR, TOK_ITEM_LAMP, TOK_LOCAL_STAR_CHART,
          TOK_ACTION_LISTEN, TOK_OUTCOME_LISTEN_FAR, TOK_MOOD_WATCHFUL },
        { TOK_ROOM_CLOCKWORK_CHAMBER, TOK_LIGHT_DARK, TOK_THREAT_NEAR,
          TOK_CONDITION_CLEAR, TOK_ITEM_LAMP, TOK_LOCAL_GEARS_MOVING,
          TOK_ACTION_LISTEN, TOK_OUTCOME_LISTEN_NEAR, TOK_MOOD_DREAD },
    };
    return publish_prompt(proof[scenario & 3u], prompt);
}
