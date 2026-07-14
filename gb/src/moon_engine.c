/* Deterministic 16-byte Moon Below runtime. */
#pragma bank 6

#include "moon_engine.h"
#include "moon_world_generated.h"

#define B_ROOM 0u
#define B_INV 1u
#define B_KNOW 2u
#define B_FLAG_A 3u
#define B_FLAG_B 4u
#define B_MODES 5u
#define B_WARDEN 6u
#define B_TARGET 7u
#define B_WMETA 8u
#define B_RESOURCE 9u
#define B_VESPER 10u
#define B_TURN 11u
#define B_ENDING 14u
#define B_OUTCOME 15u

#define I_LAMP 0x01u
#define I_OIL 0x02u
#define I_CRANK 0x04u
#define I_KEY 0x08u
#define I_FORK 0x10u
#define I_MIRROR 0x20u
#define I_PRISM 0x40u
#define I_FEATHER 0x80u

#define K_ECHO 0x01u
#define K_CHART 0x02u
#define K_BIND 0x04u
#define K_TURN 0x08u
#define K_BREAK 0x10u
#define K_WARDEN 0x20u

#define FA_PUMP_PRIMED 0x01u
#define FA_PUMP_DRAINED 0x02u
#define FA_RELIQUARY_OPEN 0x04u
#define FA_VEIN_OPEN 0x08u
#define FA_HATCH_OPEN 0x10u
#define FA_LENS_ALIGNED 0x20u
#define FA_KEY_PURIFIED 0x40u
#define FA_RAIN_CLEANSED 0x80u

#define FB_BELL_SPENT 0x01u
#define FB_CLOCK_PRIMED 0x02u
#define FB_OIL_SPENT 0x04u
#define FB_HIDE_CELLAR 0x08u
#define FB_HIDE_STAIR 0x10u
#define FB_HIDE_HALL 0x20u
#define FB_HIDE_WORKSHOP 0x40u
#define FB_UNKNOWN 0x80u

#define CRANK_NONE 0u
#define CRANK_PUMP 1u
#define CRANK_CLOCK 2u
#define MIRROR_ROOM 0u
#define MIRROR_CARRIED 1u
#define MIRROR_INSTALLED 2u
#define MIRROR_SCARRED 3u
#define PRISM_ROOM 0u
#define PRISM_CARRIED 1u
#define PRISM_INSTALLED 2u

#define V_UNMET 0u
#define V_WARY 1u
#define V_ALLIED 2u
#define V_FLED 3u

#define O_NONE 0u
#define O_LOOKED 1u
#define O_LISTEN_FAR 2u
#define O_LISTEN_NEAR 3u
#define O_WAITED 4u
#define O_ITEM_TAKEN 5u
#define O_LAMP_LIT 6u
#define O_LAMP_OFF 7u
#define O_LAMP_EMPTY 8u
#define O_LAMP_REFILLED 9u
#define O_MACHINE_PRIMED 10u
#define O_MACHINE_COMMITTED 11u
#define O_ENTERED 12u
#define O_DARK_ENTRY 13u
#define O_FLOODED 14u
#define O_ECHO_LEARNED 15u
#define O_ECHO_OPENED 16u
#define O_ECHO_FAILED 17u
#define O_BELL 18u
#define O_CHART 19u
#define O_KEY 20u
#define O_BREAK 21u
#define O_VEIN 22u
#define O_PURIFIED 23u
#define O_VESPER_WARY 24u
#define O_VESPER_ALLIED 25u
#define O_VESPER_WARNED 26u
#define O_VESPER_FLED 27u
#define O_MOONWASH 28u
#define O_ALIGNED 29u
#define O_FORCED 30u
#define O_OPTIC 31u
#define O_UNKNOWN 32u
#define O_END_FLED 33u
#define O_END_BIND 34u
#define O_END_TURN 35u
#define O_END_SEVER 36u
#define O_END_CLAIM 37u
#define O_CAPTURED 38u
#define O_HIDDEN 39u
#define O_FEATHER 40u

typedef char moon_state_size_must_be_16[(sizeof(MoonState) == 16u) ? 1 : -1];

static uint8_t fuel(const MoonState *s) { return s->bytes[B_RESOURCE] & 7u; }
static uint8_t lit(const MoonState *s) { return (s->bytes[B_RESOURCE] >> 3) & 1u; }
static uint8_t phase(const MoonState *s) { return (s->bytes[B_RESOURCE] >> 4) & 3u; }
static uint8_t corruption(const MoonState *s) { return (s->bytes[B_RESOURCE] >> 6) & 3u; }
static uint8_t alert(const MoonState *s) { return s->bytes[B_WMETA] & 3u; }
static uint8_t quiet(const MoonState *s) { return (s->bytes[B_WMETA] >> 2) & 1u; }
static uint8_t cursor(const MoonState *s) { return (s->bytes[B_WMETA] >> 3) & 15u; }
static uint8_t crank(const MoonState *s) { return s->bytes[B_MODES] & 3u; }
static uint8_t mirror(const MoonState *s) { return (s->bytes[B_MODES] >> 2) & 3u; }
static uint8_t prism(const MoonState *s) { return (s->bytes[B_MODES] >> 4) & 3u; }
static uint8_t vesper(const MoonState *s) { return s->bytes[B_VESPER] & 7u; }

static void set_fuel(MoonState *s, uint8_t value) {
    if (value > 6u) value = 6u;
    s->bytes[B_RESOURCE] = (s->bytes[B_RESOURCE] & 0xF8u) | value;
}
static void set_lit(MoonState *s, uint8_t value) {
    if (value) s->bytes[B_RESOURCE] |= 8u; else s->bytes[B_RESOURCE] &= 0xF7u;
}
static void set_phase(MoonState *s, uint8_t value) {
    s->bytes[B_RESOURCE] = (s->bytes[B_RESOURCE] & 0xCFu) | ((value & 3u) << 4);
}
static void set_corruption(MoonState *s, uint8_t value) {
    if (value > 3u) value = 3u;
    s->bytes[B_RESOURCE] = (s->bytes[B_RESOURCE] & 0x3Fu) | (value << 6);
}
static void set_alert(MoonState *s, uint8_t value) {
    s->bytes[B_WMETA] = (s->bytes[B_WMETA] & 0xFCu) | (value & 3u);
}
static void set_quiet(MoonState *s, uint8_t value) {
    s->bytes[B_WMETA] = (s->bytes[B_WMETA] & 0xFBu) | ((value & 1u) << 2);
}
static void set_cursor(MoonState *s, uint8_t value) {
    while (value >= 14u) value -= 14u;
    s->bytes[B_WMETA] = (s->bytes[B_WMETA] & 0x87u) | (value << 3);
}
static void set_crank(MoonState *s, uint8_t value) {
    s->bytes[B_MODES] = (s->bytes[B_MODES] & 0xFCu) | (value & 3u);
}
static void set_mirror(MoonState *s, uint8_t value) {
    s->bytes[B_MODES] = (s->bytes[B_MODES] & 0xF3u) | ((value & 3u) << 2);
}
static void set_prism(MoonState *s, uint8_t value) {
    s->bytes[B_MODES] = (s->bytes[B_MODES] & 0xCFu) | ((value & 3u) << 4);
}
static void set_vesper(MoonState *s, uint8_t value) {
    s->bytes[B_VESPER] = (s->bytes[B_VESPER] & 0xF8u) | (value & 7u);
}
static void copy_state(MoonState *dst, const MoonState *src) {
    uint8_t i;
    for (i = 0u; i != 16u; ++i) dst->bytes[i] = src->bytes[i];
}
static void add_item(MoonState *s, uint8_t item) { s->bytes[B_INV] |= item; }
static void remove_item(MoonState *s, uint8_t item) { s->bytes[B_INV] &= (uint8_t)~item; }
static void gain_corruption(MoonState *s) {
    set_corruption(s, corruption(s) + 1u);
    if (corruption(s) == 3u) set_vesper(s, V_FLED);
}

static uint8_t player_node(const MoonState *s) { return moon_room_to_threat[s->bytes[B_ROOM]]; }
static uint8_t distance_to_player(const MoonState *s) {
    uint8_t node;
    if (s->bytes[B_WARDEN] == 15u) return 255u;
    node = player_node(s);
    if (node == 255u) node = s->bytes[B_TARGET];
    return moon_threat_distance[(uint8_t)(s->bytes[B_WARDEN] * 10u + node)];
}
static uint8_t hide_flag(uint8_t room) {
    if (room == 0u) return FB_HIDE_CELLAR;
    if (room == 3u) return FB_HIDE_STAIR;
    if (room == 4u) return FB_HIDE_HALL;
    if (room == 6u) return FB_HIDE_WORKSHOP;
    return 0u;
}
static uint8_t can_sever(const MoonState *s) {
    return ((s->bytes[B_INV] & (I_KEY | I_FEATHER)) == (I_KEY | I_FEATHER)) &&
           ((s->bytes[B_KNOW] & (K_BIND | K_TURN | K_BREAK)) == (K_BIND | K_TURN | K_BREAK)) &&
           (s->bytes[B_FLAG_A] & FA_LENS_ALIGNED) && mirror(s) == MIRROR_INSTALLED &&
           prism(s) == PRISM_INSTALLED && vesper(s) == V_ALLIED && corruption(s) <= 1u;
}
static void add_action(uint8_t *out, uint8_t *count, uint8_t action) {
    if (*count < 6u) out[(*count)++] = action;
}

static uint8_t exit_count(const MoonState *s) {
    switch (s->bytes[B_ROOM]) {
    case 0u: case 3u: case 6u: case 10u: return 2u;
    case 1u: return (s->bytes[B_FLAG_A] & FA_PUMP_DRAINED) ? 3u : 2u;
    case 2u: return (uint8_t)(1u + ((s->bytes[B_FLAG_A] & FA_PUMP_DRAINED) ? 1u : 0u) + ((s->bytes[B_FLAG_A] & FA_RELIQUARY_OPEN) ? 1u : 0u));
    case 4u: return 4u;
    case 5u: return 1u;
    case 7u: return (s->bytes[B_FLAG_A] & FA_VEIN_OPEN) ? 2u : 1u;
    case 8u: return 3u;
    case 9u: return (crank(s) == CRANK_CLOCK) ? 3u : 2u;
    case 11u: return (uint8_t)(1u + ((crank(s) == CRANK_CLOCK) ? 1u : 0u) + ((s->bytes[B_FLAG_A] & FA_HATCH_OPEN) ? 1u : 0u));
    case 12u: return (uint8_t)(((s->bytes[B_FLAG_A] & FA_HATCH_OPEN) ? 1u : 0u) + ((s->bytes[B_FLAG_A] & FA_VEIN_OPEN) ? 1u : 0u) + ((s->bytes[B_INV] & I_KEY) ? 1u : 0u));
    case 13u: return 1u;
    }
    return 0u;
}

static uint8_t actions_impl(const MoonState *s, uint8_t *out) {
    uint8_t count = 0u;
    uint8_t room = s->bytes[B_ROOM];
    uint8_t hflag = hide_flag(room);
    if (s->bytes[B_ENDING] != 0u) return 0u;
    if (hflag && !lit(s) && distance_to_player(s) == 1u && !(s->bytes[B_FLAG_B] & hflag))
        add_action(out, &count, MOON_ACT_HIDE);

    switch (room) {
    case 0u:
        if (!(s->bytes[B_INV] & I_LAMP)) add_action(out, &count, MOON_ACT_TAKE_LAMP);
        break;
    case 1u:
        if (!(s->bytes[B_INV] & I_OIL) && !(s->bytes[B_FLAG_B] & FB_OIL_SPENT)) add_action(out, &count, MOON_ACT_TAKE_OIL);
        if (crank(s) == CRANK_NONE && !(s->bytes[B_INV] & I_CRANK)) add_action(out, &count, MOON_ACT_TAKE_CRANK);
        if ((s->bytes[B_INV] & I_OIL) && lit(s) && !(s->bytes[B_FLAG_A] & FA_PUMP_PRIMED)) add_action(out, &count, MOON_ACT_PRIME_PUMP);
        if ((s->bytes[B_INV] & I_CRANK) && lit(s)) add_action(out, &count, MOON_ACT_INSTALL_PUMP);
        if ((s->bytes[B_INV] & I_OIL) && (s->bytes[B_INV] & I_LAMP) && fuel(s) < 6u) add_action(out, &count, MOON_ACT_REFILL_LAMP);
        break;
    case 2u:
        if ((s->bytes[B_INV] & I_FORK) && !(s->bytes[B_FLAG_A] & FA_RELIQUARY_OPEN) && lit(s)) add_action(out, &count, MOON_ACT_USE_FORK);
        if (!(s->bytes[B_FLAG_B] & FB_BELL_SPENT)) add_action(out, &count, MOON_ACT_RING_BELL);
        break;
    case 3u: add_action(out, &count, MOON_ACT_WAIT); break;
    case 5u:
        if (!(s->bytes[B_KNOW] & K_CHART) && lit(s)) add_action(out, &count, MOON_ACT_READ_CHART);
        if (!(s->bytes[B_INV] & I_KEY)) add_action(out, &count, MOON_ACT_TAKE_KEY);
        break;
    case 6u:
        if (!(s->bytes[B_INV] & I_FORK)) add_action(out, &count, MOON_ACT_TAKE_FORK);
        if (prism(s) == PRISM_ROOM) add_action(out, &count, MOON_ACT_TAKE_PRISM);
        break;
    case 7u:
        if (mirror(s) == MIRROR_ROOM) add_action(out, &count, MOON_ACT_TAKE_MIRROR);
        if (!(s->bytes[B_KNOW] & K_BREAK)) add_action(out, &count, MOON_ACT_LEARN_BREAK);
        else if (!(s->bytes[B_FLAG_A] & FA_VEIN_OPEN)) add_action(out, &count, MOON_ACT_OPEN_VEIN);
        if ((s->bytes[B_INV] & (I_MIRROR | I_KEY)) == (I_MIRROR | I_KEY) && mirror(s) == MIRROR_CARRIED && corruption(s)) add_action(out, &count, MOON_ACT_PURIFY_KEY);
        break;
    case 8u:
        if (vesper(s) == V_ALLIED && corruption(s) && !(s->bytes[B_FLAG_A] & FA_RAIN_CLEANSED)) add_action(out, &count, MOON_ACT_MOONWASH);
        break;
    case 9u:
        if ((s->bytes[B_INV] & I_OIL) && lit(s) && !(s->bytes[B_FLAG_B] & FB_CLOCK_PRIMED)) add_action(out, &count, MOON_ACT_PRIME_GEARS);
        if ((s->bytes[B_INV] & I_CRANK) && lit(s)) add_action(out, &count, MOON_ACT_INSTALL_GEARS);
        break;
    case 10u:
        if (vesper(s) != V_ALLIED && vesper(s) != V_FLED) {
            add_action(out, &count, MOON_ACT_SPEAK_VESPER);
            add_action(out, &count, MOON_ACT_TOUCH_VESPER);
        }
        break;
    case 11u:
        if (prism(s) == PRISM_CARRIED) add_action(out, &count, MOON_ACT_INSTALL_PRISM);
        if (mirror(s) == MIRROR_CARRIED) add_action(out, &count, MOON_ACT_INSTALL_MIRROR);
        if (!(s->bytes[B_FLAG_A] & FA_HATCH_OPEN)) {
            if (s->bytes[B_KNOW] & K_CHART) add_action(out, &count, MOON_ACT_ALIGN_ORRERY);
            add_action(out, &count, MOON_ACT_FORCE_ORRERY);
        } else add_action(out, &count, MOON_ACT_LEAVE_DAWN);
        break;
    case 13u:
        if ((s->bytes[B_INV] & I_KEY) && (s->bytes[B_KNOW] & K_BIND) && corruption(s) <= 2u) add_action(out, &count, MOON_ACT_TOUCH_BIND);
        if ((s->bytes[B_INV] & I_KEY) && (s->bytes[B_KNOW] & K_TURN)) add_action(out, &count, MOON_ACT_TOUCH_TURN);
        if (can_sever(s)) add_action(out, &count, MOON_ACT_TOUCH_SEVER);
        if ((s->bytes[B_INV] & I_KEY) && corruption(s) == 3u) add_action(out, &count, MOON_ACT_TOUCH_CLAIM);
        if (!(s->bytes[B_FLAG_B] & FB_UNKNOWN)) add_action(out, &count, MOON_ACT_TOUCH_UNKNOWN);
        break;
    }

    if ((s->bytes[B_INV] & I_LAMP) && (lit(s) || fuel(s)) &&
        (uint8_t)(count + exit_count(s)) < 6u) add_action(out, &count, MOON_ACT_TOGGLE_LAMP);
    switch (room) {
    case 0u: add_action(out, &count, MOON_ACT_ENTER_PUMP); add_action(out, &count, MOON_ACT_ENTER_SLUICE); break;
    case 1u:
        add_action(out, &count, MOON_ACT_ENTER_CELLAR); add_action(out, &count, MOON_ACT_ENTER_STAIR);
        if (s->bytes[B_FLAG_A] & FA_PUMP_DRAINED) add_action(out, &count, MOON_ACT_ENTER_DRAIN);
        break;
    case 2u:
        add_action(out, &count, MOON_ACT_ENTER_SLUICE);
        if (s->bytes[B_FLAG_A] & FA_PUMP_DRAINED) add_action(out, &count, MOON_ACT_ENTER_DRAIN);
        if (s->bytes[B_FLAG_A] & FA_RELIQUARY_OPEN) add_action(out, &count, MOON_ACT_ENTER_RELIQUARY);
        break;
    case 3u: add_action(out, &count, MOON_ACT_ENTER_PUMP); add_action(out, &count, MOON_ACT_ENTER_HALL); break;
    case 4u:
        add_action(out, &count, MOON_ACT_ENTER_STAIR); add_action(out, &count, MOON_ACT_ENTER_ARCHIVE);
        add_action(out, &count, MOON_ACT_ENTER_WORKSHOP); add_action(out, &count, MOON_ACT_ENTER_COURT); break;
    case 5u: add_action(out, &count, MOON_ACT_LEAVE_ARCHIVE); break;
    case 6u: add_action(out, &count, MOON_ACT_ENTER_HALL); add_action(out, &count, MOON_ACT_ENTER_GEARS); break;
    case 7u:
        add_action(out, &count, MOON_ACT_ENTER_OSSUARY);
        if (s->bytes[B_FLAG_A] & FA_VEIN_OPEN) add_action(out, &count, MOON_ACT_ENTER_SHAFT);
        break;
    case 8u:
        add_action(out, &count, MOON_ACT_ENTER_HALL); add_action(out, &count, MOON_ACT_ENTER_ROOST); add_action(out, &count, MOON_ACT_ENTER_GEARS); break;
    case 9u:
        add_action(out, &count, MOON_ACT_ENTER_WORKSHOP); add_action(out, &count, MOON_ACT_ENTER_COURT);
        if (crank(s) == CRANK_CLOCK) add_action(out, &count, MOON_ACT_ENTER_DOME);
        break;
    case 10u: add_action(out, &count, MOON_ACT_ENTER_COURT); add_action(out, &count, MOON_ACT_ENTER_DOME); break;
    case 11u:
        add_action(out, &count, MOON_ACT_ENTER_ROOST);
        if (crank(s) == CRANK_CLOCK) add_action(out, &count, MOON_ACT_ENTER_GEARS);
        if (s->bytes[B_FLAG_A] & FA_HATCH_OPEN) add_action(out, &count, MOON_ACT_ENTER_SHAFT);
        break;
    case 12u:
        if (s->bytes[B_FLAG_A] & FA_HATCH_OPEN) add_action(out, &count, MOON_ACT_ENTER_DOME);
        if (s->bytes[B_FLAG_A] & FA_VEIN_OPEN) add_action(out, &count, MOON_ACT_ENTER_RELIQUARY);
        if (s->bytes[B_INV] & I_KEY) add_action(out, &count, MOON_ACT_ENTER_GATE);
        break;
    case 13u: add_action(out, &count, MOON_ACT_LEAVE_GATE); break;
    }
    if (count < 6u) add_action(out, &count, MOON_ACT_LOOK);
    if (count < 6u) add_action(out, &count, MOON_ACT_LISTEN);
    if (count < 3u) add_action(out, &count, MOON_ACT_WAIT);
    if (count < 3u) add_action(out, &count, MOON_ACT_LOOK);
    if (count < 3u) add_action(out, &count, MOON_ACT_LISTEN);
    return count;
}

void moon_reset(MoonState *s, uint16_t seed) {
    uint8_t i;
    for (i = 0u; i != 16u; ++i) s->bytes[i] = 0u;
    s->bytes[B_WARDEN] = 8u;
    s->bytes[B_TARGET] = 8u;
    s->bytes[12] = (uint8_t)seed;
    s->bytes[13] = (uint8_t)(seed >> 8);
}

uint8_t moon_available_actions(const MoonState *s, uint8_t *actions) {
    return actions_impl(s, actions);
}

static uint8_t destination_for(uint8_t room, uint8_t action) {
    switch (room) {
    case 0u:
        if (action == MOON_ACT_ENTER_PUMP) return 1u;
        if (action == MOON_ACT_ENTER_SLUICE) return 2u;
        break;
    case 1u:
        if (action == MOON_ACT_ENTER_CELLAR) return 0u;
        if (action == MOON_ACT_ENTER_STAIR) return 3u;
        if (action == MOON_ACT_ENTER_DRAIN) return 2u;
        break;
    case 2u:
        if (action == MOON_ACT_ENTER_SLUICE) return 0u;
        if (action == MOON_ACT_ENTER_DRAIN) return 1u;
        if (action == MOON_ACT_ENTER_RELIQUARY) return 7u;
        break;
    case 3u:
        if (action == MOON_ACT_ENTER_PUMP) return 1u;
        if (action == MOON_ACT_ENTER_HALL) return 4u;
        break;
    case 4u:
        if (action == MOON_ACT_ENTER_STAIR) return 3u;
        if (action == MOON_ACT_ENTER_ARCHIVE) return 5u;
        if (action == MOON_ACT_ENTER_WORKSHOP) return 6u;
        if (action == MOON_ACT_ENTER_COURT) return 8u;
        break;
    case 5u: if (action == MOON_ACT_LEAVE_ARCHIVE) return 4u; break;
    case 6u:
        if (action == MOON_ACT_ENTER_HALL) return 4u;
        if (action == MOON_ACT_ENTER_GEARS) return 9u;
        break;
    case 7u:
        if (action == MOON_ACT_ENTER_OSSUARY) return 2u;
        if (action == MOON_ACT_ENTER_SHAFT) return 12u;
        break;
    case 8u:
        if (action == MOON_ACT_ENTER_HALL) return 4u;
        if (action == MOON_ACT_ENTER_ROOST) return 10u;
        if (action == MOON_ACT_ENTER_GEARS) return 9u;
        break;
    case 9u:
        if (action == MOON_ACT_ENTER_WORKSHOP) return 6u;
        if (action == MOON_ACT_ENTER_COURT) return 8u;
        if (action == MOON_ACT_ENTER_DOME) return 11u;
        break;
    case 10u:
        if (action == MOON_ACT_ENTER_COURT) return 8u;
        if (action == MOON_ACT_ENTER_DOME) return 11u;
        break;
    case 11u:
        if (action == MOON_ACT_ENTER_ROOST) return 10u;
        if (action == MOON_ACT_ENTER_GEARS) return 9u;
        if (action == MOON_ACT_ENTER_SHAFT) return 12u;
        break;
    case 12u:
        if (action == MOON_ACT_ENTER_DOME) return 11u;
        if (action == MOON_ACT_ENTER_RELIQUARY) return 7u;
        if (action == MOON_ACT_ENTER_GATE) return 13u;
        break;
    case 13u: if (action == MOON_ACT_LEAVE_GATE) return 12u; break;
    }
    return 255u;
}

static uint8_t lowest_patrol(uint8_t node) {
    uint8_t i;
    if (node == 9u) return 13u;
    for (i = 0u; i != 14u; ++i) if (moon_patrol_cycle[i] == node) return i;
    return 13u;
}

static void lamp_tick(MoonState *s) {
    uint8_t next;
    if (!lit(s)) return;
    next = (phase(s) + 1u) & 3u;
    set_phase(s, next);
    if (next == 0u) {
        set_fuel(s, fuel(s) - 1u);
        if (fuel(s) == 0u) set_lit(s, 0u);
    }
}

static void warden_step(MoonState *s) {
    uint8_t next;
    if (s->bytes[B_WARDEN] == 15u) return;
    if (alert(s) == 0u) {
        next = cursor(s) + 1u;
        if (next == 14u) next = 0u;
        set_cursor(s, next);
        s->bytes[B_WARDEN] = moon_patrol_cycle[next];
    } else {
        s->bytes[B_WARDEN] = moon_threat_next_hop[(uint8_t)(s->bytes[B_WARDEN] * 10u + s->bytes[B_TARGET])];
        set_cursor(s, lowest_patrol(s->bytes[B_WARDEN]));
    }
}

static uint8_t collision(MoonState *s, uint8_t hide_active) {
    uint8_t node = player_node(s);
    uint8_t hflag;
    uint8_t next;
    if (node == 255u || s->bytes[B_WARDEN] != node) return O_NONE;
    hflag = hide_flag(s->bytes[B_ROOM]);
    if (hide_active && hflag && !(s->bytes[B_FLAG_B] & hflag) && !lit(s)) {
        s->bytes[B_FLAG_B] |= hflag;
        next = cursor(s) + 1u;
        if (next == 14u) next = 0u;
        set_cursor(s, next);
        s->bytes[B_WARDEN] = moon_patrol_cycle[next];
        set_alert(s, 1u);
        return O_HIDDEN;
    }
    if (s->bytes[B_INV] & I_FEATHER) {
        remove_item(s, I_FEATHER);
        next = cursor(s);
        next = (next == 0u) ? 13u : (next - 1u);
        set_cursor(s, next);
        s->bytes[B_WARDEN] = moon_patrol_cycle[next];
        set_alert(s, 1u);
        return O_FEATHER;
    }
    s->bytes[B_ENDING] = MOON_END_TAKEN_BELOW;
    return O_CAPTURED;
}

static uint8_t advance_subturn(MoonState *s, uint8_t noise, uint8_t hide_active) {
    uint8_t node;
    uint8_t floor;
    uint8_t result;
    uint8_t protected = O_NONE;
    if (s->bytes[B_TURN] != 255u) ++s->bytes[B_TURN];
    lamp_tick(s);
    node = player_node(s);
    if (noise) {
        if (node != 255u) s->bytes[B_TARGET] = node;
        set_quiet(s, 0u);
        if (noise == 2u) set_alert(s, 3u);
        else if (alert(s) < 2u) set_alert(s, 2u);
    } else if (quiet(s)) {
        floor = (corruption(s) == 3u && node != 255u) ? 1u : 0u;
        if (alert(s) > floor) set_alert(s, alert(s) - 1u);
        set_quiet(s, 0u);
    } else set_quiet(s, 1u);

    if (alert(s) >= 2u || !(s->bytes[B_TURN] & 1u)) {
        warden_step(s);
        result = collision(s, hide_active);
        if (result) {
            if (result == O_CAPTURED) return result;
            protected = result;
            hide_active = 0u;
        }
    }
    if (noise == 2u && s->bytes[B_ENDING] == 0u) {
        warden_step(s);
        result = collision(s, hide_active);
        if (result) return result;
    }
    return protected;
}

static uint8_t movement_noise(const MoonState *s, uint8_t source, uint8_t destination, uint8_t action) {
    uint8_t noise = 0u;
    if ((action == MOON_ACT_ENTER_GEARS || action == MOON_ACT_ENTER_COURT) &&
        ((source == 8u && destination == 9u) || (source == 9u && destination == 8u))) noise = 1u;
    if (!moon_room_ambient[destination] && !lit(s)) {
        if (destination == 6u) noise = 2u;
        else if (noise < 1u) noise = 1u;
    }
    return noise;
}

void moon_transition(const MoonState *before, uint8_t action, MoonState *s,
                     MoonTransitionMeta *meta) {
    uint8_t actions[6];
    uint8_t count;
    uint8_t i;
    uint8_t found = 0u;
    uint8_t source;
    uint8_t destination;
    uint8_t outcome = O_WAITED;
    uint8_t noise = 0u;
    uint8_t subturns = 1u;
    uint8_t pending = 0u;
    uint8_t hide_active = (action == MOON_ACT_HIDE);
    uint8_t immediate;
    uint8_t turns = 0u;

    copy_state(s, before);
    meta->valid = 0u; meta->turns = 0u; meta->noise = 0u;
    count = actions_impl(before, actions);
    for (i = 0u; i != count; ++i) if (actions[i] == action) { found = 1u; break; }
    if (!found) return;
    meta->valid = 1u;
    source = s->bytes[B_ROOM];
    destination = destination_for(source, action);
    if (destination != 255u) {
        s->bytes[B_ROOM] = destination;
        outcome = O_ENTERED;
        if (moon_room_safe[destination] && moon_room_to_threat[source] != 255u)
            s->bytes[B_TARGET] = moon_room_to_threat[source];
        noise = movement_noise(s, source, destination, action);
        if (action == MOON_ACT_ENTER_SLUICE && !(s->bytes[B_FLAG_A] & FA_PUMP_DRAINED)) {
            if (noise < 1u) noise = 1u;
            gain_corruption(s);
            if (lit(s)) {
                set_fuel(s, fuel(s) - 1u);
                if (fuel(s) == 0u) set_lit(s, 0u);
            }
            outcome = O_FLOODED;
        } else if (noise) outcome = O_DARK_ENTRY;
        if (destination == 10u) {
            if (corruption(s) == 3u) { set_vesper(s, V_FLED); outcome = O_VESPER_FLED; }
            else if (lit(s) && vesper(s) == V_UNMET) { set_vesper(s, V_WARY); outcome = O_VESPER_WARY; }
        }
        immediate = collision(s, 0u);
        if (immediate) outcome = immediate;
    } else switch (action) {
    case MOON_ACT_LOOK: outcome = O_LOOKED; break;
    case MOON_ACT_LISTEN:
        outcome = (distance_to_player(s) <= 1u) ? O_LISTEN_NEAR : O_LISTEN_FAR;
        if (s->bytes[B_ROOM] == 1u && crank(s) == CRANK_NONE) { s->bytes[B_KNOW] |= K_ECHO; outcome = O_ECHO_LEARNED; }
        break;
    case MOON_ACT_WAIT: case MOON_ACT_HIDE: outcome = O_WAITED; break;
    case MOON_ACT_TAKE_LAMP: add_item(s, I_LAMP); set_fuel(s, 4u); outcome = O_ITEM_TAKEN; break;
    case MOON_ACT_TOGGLE_LAMP:
        if (lit(s)) { set_lit(s, 0u); outcome = O_LAMP_OFF; }
        else if (fuel(s)) { set_lit(s, 1u); outcome = O_LAMP_LIT; }
        else outcome = O_LAMP_EMPTY;
        break;
    case MOON_ACT_REFILL_LAMP:
        remove_item(s, I_OIL); s->bytes[B_FLAG_B] |= FB_OIL_SPENT; set_fuel(s, fuel(s) + 3u); outcome = O_LAMP_REFILLED; break;
    case MOON_ACT_TAKE_OIL: add_item(s, I_OIL); outcome = O_ITEM_TAKEN; break;
    case MOON_ACT_TAKE_CRANK: add_item(s, I_CRANK); outcome = O_ITEM_TAKEN; break;
    case MOON_ACT_PRIME_PUMP:
        remove_item(s, I_OIL); s->bytes[B_FLAG_A] |= FA_PUMP_PRIMED; s->bytes[B_FLAG_B] |= FB_OIL_SPENT; outcome = O_MACHINE_PRIMED; break;
    case MOON_ACT_INSTALL_PUMP:
        remove_item(s, I_CRANK); set_crank(s, CRANK_PUMP); s->bytes[B_FLAG_A] |= FA_PUMP_DRAINED;
        noise = (s->bytes[B_FLAG_A] & FA_PUMP_PRIMED) ? 0u : 2u; outcome = O_MACHINE_COMMITTED; break;
    case MOON_ACT_TAKE_FORK: add_item(s, I_FORK); outcome = O_ITEM_TAKEN; break;
    case MOON_ACT_TAKE_PRISM: add_item(s, I_PRISM); set_prism(s, PRISM_CARRIED); outcome = O_ITEM_TAKEN; break;
    case MOON_ACT_USE_FORK:
        if (s->bytes[B_KNOW] & K_ECHO) { s->bytes[B_FLAG_A] |= FA_RELIQUARY_OPEN; outcome = O_ECHO_OPENED; }
        else { noise = 2u; outcome = O_ECHO_FAILED; }
        break;
    case MOON_ACT_RING_BELL: s->bytes[B_FLAG_B] |= FB_BELL_SPENT; s->bytes[B_KNOW] |= K_WARDEN; noise = 2u; outcome = O_BELL; break;
    case MOON_ACT_READ_CHART: s->bytes[B_KNOW] |= K_CHART | K_BIND; outcome = O_CHART; break;
    case MOON_ACT_TAKE_KEY: add_item(s, I_KEY); gain_corruption(s); outcome = O_KEY; break;
    case MOON_ACT_TAKE_MIRROR: add_item(s, I_MIRROR); set_mirror(s, MIRROR_CARRIED); outcome = O_ITEM_TAKEN; break;
    case MOON_ACT_LEARN_BREAK: s->bytes[B_KNOW] |= K_BREAK; outcome = O_BREAK; break;
    case MOON_ACT_OPEN_VEIN: s->bytes[B_FLAG_A] |= FA_VEIN_OPEN; outcome = O_VEIN; break;
    case MOON_ACT_PURIFY_KEY:
        set_corruption(s, 0u); s->bytes[B_FLAG_A] |= FA_KEY_PURIFIED; set_mirror(s, MIRROR_SCARRED); outcome = O_PURIFIED; break;
    case MOON_ACT_MOONWASH: subturns = 3u; outcome = O_MOONWASH; break;
    case MOON_ACT_PRIME_GEARS:
        remove_item(s, I_OIL); s->bytes[B_FLAG_B] |= FB_CLOCK_PRIMED | FB_OIL_SPENT; outcome = O_MACHINE_PRIMED; break;
    case MOON_ACT_INSTALL_GEARS:
        remove_item(s, I_CRANK); set_crank(s, CRANK_CLOCK); noise = (s->bytes[B_FLAG_B] & FB_CLOCK_PRIMED) ? 0u : 2u; outcome = O_MACHINE_COMMITTED; break;
    case MOON_ACT_SPEAK_VESPER:
        noise = 1u;
        if (corruption(s) >= 3u) { set_vesper(s, V_FLED); outcome = O_VESPER_FLED; }
        else if (corruption(s) == 2u) { s->bytes[B_VESPER] |= 8u; outcome = O_VESPER_WARNED; }
        else if (!lit(s)) { set_vesper(s, V_ALLIED); s->bytes[B_KNOW] |= K_TURN | K_WARDEN; add_item(s, I_FEATHER); outcome = O_VESPER_ALLIED; }
        else { set_vesper(s, V_WARY); outcome = O_VESPER_WARY; }
        break;
    case MOON_ACT_TOUCH_VESPER: set_vesper(s, V_FLED); outcome = O_VESPER_FLED; break;
    case MOON_ACT_INSTALL_PRISM: remove_item(s, I_PRISM); set_prism(s, PRISM_INSTALLED); outcome = O_OPTIC; break;
    case MOON_ACT_INSTALL_MIRROR: remove_item(s, I_MIRROR); set_mirror(s, MIRROR_INSTALLED); outcome = O_OPTIC; break;
    case MOON_ACT_ALIGN_ORRERY: s->bytes[B_FLAG_A] |= FA_HATCH_OPEN | FA_LENS_ALIGNED; s->bytes[B_KNOW] |= K_TURN; outcome = O_ALIGNED; break;
    case MOON_ACT_FORCE_ORRERY: s->bytes[B_FLAG_A] |= FA_HATCH_OPEN; gain_corruption(s); noise = 2u; outcome = O_FORCED; break;
    case MOON_ACT_LEAVE_DAWN: pending = MOON_END_FLED_AT_DAWN; break;
    case MOON_ACT_TOUCH_UNKNOWN: s->bytes[B_FLAG_B] |= FB_UNKNOWN; gain_corruption(s); outcome = O_UNKNOWN; break;
    case MOON_ACT_TOUCH_BIND: pending = MOON_END_SEALED_MERCY; break;
    case MOON_ACT_TOUCH_TURN: pending = MOON_END_OPEN_SKY; break;
    case MOON_ACT_TOUCH_SEVER: pending = MOON_END_STARLESS_MORNING; break;
    case MOON_ACT_TOUCH_CLAIM: pending = MOON_END_NEW_WARDEN; break;
    }

    if (s->bytes[B_ENDING] == MOON_END_TAKEN_BELOW) {
        if (s->bytes[B_TURN] != 255u) ++s->bytes[B_TURN];
        lamp_tick(s);
        turns = 1u;
    } else {
        for (i = 0u; i != subturns; ++i) {
            immediate = advance_subturn(s, (i == 0u) ? noise : 0u, hide_active);
            ++turns;
            if (immediate) {
                outcome = immediate;
                if (immediate == O_CAPTURED) break;
                hide_active = 0u;
            }
        }
    }
    if (s->bytes[B_ENDING] == 0u && action == MOON_ACT_MOONWASH && turns == 3u) {
        set_corruption(s, corruption(s) - 1u); s->bytes[B_FLAG_A] |= FA_RAIN_CLEANSED; outcome = O_MOONWASH;
    }
    if (s->bytes[B_ENDING] == 0u && pending) {
        s->bytes[B_ENDING] = pending;
        if (pending == MOON_END_FLED_AT_DAWN) outcome = O_END_FLED;
        else if (pending == MOON_END_SEALED_MERCY) outcome = O_END_BIND;
        else if (pending == MOON_END_OPEN_SKY) outcome = O_END_TURN;
        else if (pending == MOON_END_STARLESS_MORNING) outcome = O_END_SEVER;
        else outcome = O_END_CLAIM;
        s->bytes[B_WARDEN] = 15u;
    }
    s->bytes[B_OUTCOME] = outcome;
    meta->turns = turns;
    meta->noise = noise;
}

static uint8_t threat_token(const MoonState *s) {
    uint8_t distance;
    if (s->bytes[B_ENDING] == MOON_END_TAKEN_BELOW) return 3u;
    distance = distance_to_player(s);
    if (player_node(s) != 255u && distance == 0u) return 3u;
    if (distance == 1u || (moon_room_safe[s->bytes[B_ROOM]] && s->bytes[B_WARDEN] == s->bytes[B_TARGET])) return 2u;
    if (distance == 2u || alert(s)) return 1u;
    return 0u;
}

static uint8_t salient_item(const MoonState *s, uint8_t action) {
    switch (action) {
    case MOON_ACT_TAKE_LAMP: case MOON_ACT_TOGGLE_LAMP: return 1u;
    case MOON_ACT_REFILL_LAMP: case MOON_ACT_TAKE_OIL: case MOON_ACT_PRIME_PUMP: case MOON_ACT_PRIME_GEARS: return 2u;
    case MOON_ACT_TAKE_CRANK: case MOON_ACT_INSTALL_PUMP: case MOON_ACT_INSTALL_GEARS: return 3u;
    case MOON_ACT_TAKE_KEY: case MOON_ACT_PURIFY_KEY: return 4u;
    case MOON_ACT_TAKE_FORK: case MOON_ACT_USE_FORK: return 5u;
    case MOON_ACT_TAKE_MIRROR: case MOON_ACT_INSTALL_MIRROR: return 6u;
    case MOON_ACT_TAKE_PRISM: case MOON_ACT_INSTALL_PRISM: return 7u;
    case MOON_ACT_TOUCH_SEVER: return 8u;
    }
    if (s->bytes[B_INV] & I_KEY) return 4u;
    if (s->bytes[B_INV] & I_FEATHER) return 8u;
    if (s->bytes[B_INV] & I_MIRROR) return 6u;
    if (s->bytes[B_INV] & I_PRISM) return 7u;
    if (s->bytes[B_INV] & I_CRANK) return 3u;
    if (s->bytes[B_INV] & I_OIL) return 2u;
    if (s->bytes[B_INV] & I_FORK) return 5u;
    if (s->bytes[B_INV] & I_LAMP) return 1u;
    return 0u;
}

static uint8_t local_object(const MoonState *s) {
    switch (s->bytes[B_ROOM]) {
    case 0u: return (s->bytes[B_FLAG_A] & FA_PUMP_DRAINED) ? 2u : 1u;
    case 1u:
        if (s->bytes[B_FLAG_A] & FA_PUMP_DRAINED) return 5u;
        return (s->bytes[B_FLAG_A] & FA_PUMP_PRIMED) ? 4u : 3u;
    case 2u:
        if (s->bytes[B_FLAG_A] & FA_RELIQUARY_OPEN) return 8u;
        return (s->bytes[B_FLAG_B] & FB_BELL_SPENT) ? 7u : 6u;
    case 5u: return (s->bytes[B_KNOW] & K_CHART) ? 10u : 9u;
    case 6u: return 11u;
    case 7u: return (s->bytes[B_FLAG_A] & FA_VEIN_OPEN) ? 13u : 12u;
    case 8u: return (s->bytes[B_FLAG_A] & FA_RAIN_CLEANSED) ? 15u : 14u;
    case 9u:
        if (crank(s) == CRANK_CLOCK) return 18u;
        return (s->bytes[B_FLAG_B] & FB_CLOCK_PRIMED) ? 17u : 16u;
    case 10u: return (uint8_t)(19u + vesper(s));
    case 11u:
        if (s->bytes[B_FLAG_A] & FA_LENS_ALIGNED) return 25u;
        return (s->bytes[B_FLAG_A] & FA_HATCH_OPEN) ? 24u : 23u;
    case 12u: return 26u;
    case 13u: return 27u;
    }
    return 0u;
}

static uint8_t verb_token(uint8_t action) {
    if (action == MOON_ACT_LOOK) return 0u;
    if (action == MOON_ACT_LISTEN) return 1u;
    if (action == MOON_ACT_HIDE) return 5u;
    if (action == MOON_ACT_WAIT || action == MOON_ACT_MOONWASH) return 6u;
    if (action == MOON_ACT_SPEAK_VESPER) return 7u;
    if (action == MOON_ACT_LEAVE_ARCHIVE || action == MOON_ACT_LEAVE_GATE || action == MOON_ACT_LEAVE_DAWN) return 9u;
    if ((action >= MOON_ACT_ENTER_CELLAR && action <= MOON_ACT_ENTER_GATE) &&
        action != MOON_ACT_TAKE_FORK && action != MOON_ACT_TAKE_PRISM &&
        action != MOON_ACT_USE_FORK && action != MOON_ACT_RING_BELL &&
        action != MOON_ACT_READ_CHART && action != MOON_ACT_TAKE_KEY &&
        action != MOON_ACT_TAKE_MIRROR && action != MOON_ACT_LEARN_BREAK &&
        action != MOON_ACT_OPEN_VEIN && action != MOON_ACT_PURIFY_KEY)
        return 4u;
    if (action == MOON_ACT_TAKE_LAMP || action == MOON_ACT_TAKE_OIL || action == MOON_ACT_TAKE_CRANK ||
        action == MOON_ACT_TAKE_FORK || action == MOON_ACT_TAKE_PRISM || action == MOON_ACT_TAKE_KEY || action == MOON_ACT_TAKE_MIRROR)
        return 2u;
    if (action == MOON_ACT_RING_BELL || action == MOON_ACT_READ_CHART || action == MOON_ACT_LEARN_BREAK ||
        action == MOON_ACT_OPEN_VEIN || action == MOON_ACT_TOUCH_VESPER || action == MOON_ACT_ALIGN_ORRERY ||
        action == MOON_ACT_FORCE_ORRERY || action >= MOON_ACT_TOUCH_UNKNOWN)
        return 8u;
    return 3u;
}

static uint8_t mood_token(const MoonState *s) {
    uint8_t outcome = s->bytes[B_OUTCOME];
    if (s->bytes[B_ENDING]) return 5u;
    if (outcome == O_CAPTURED || outcome == O_FEATHER || outcome == O_VESPER_FLED) return 3u;
    if (outcome == O_MACHINE_COMMITTED || outcome == O_KEY || outcome == O_PURIFIED ||
        outcome == O_FORCED || outcome == O_ALIGNED || outcome == O_VEIN || outcome == O_UNKNOWN) return 4u;
    if (outcome == O_ECHO_LEARNED || outcome == O_ECHO_OPENED || outcome == O_CHART ||
        outcome == O_BREAK || outcome == O_VESPER_ALLIED || outcome == O_OPTIC) return 2u;
    if (threat_token(s) >= 2u) return 1u;
    return 0u;
}

static uint8_t outcome_token(uint8_t outcome) {
    if (outcome == O_LOOKED) return 0u;
    if (outcome == O_LISTEN_FAR) return 1u;
    if (outcome == O_LISTEN_NEAR) return 2u;
    if (outcome == O_NONE || outcome == O_WAITED) return 3u;
    if (outcome == O_ITEM_TAKEN) return 4u;
    if (outcome == O_LAMP_LIT) return 5u;
    if (outcome == O_LAMP_OFF || outcome == O_LAMP_EMPTY) return 6u;
    if (outcome == O_LAMP_REFILLED) return 7u;
    if (outcome == O_MACHINE_PRIMED || outcome == O_MACHINE_COMMITTED) return 8u;
    if (outcome == O_ENTERED) return 9u;
    if (outcome == O_DARK_ENTRY) return 10u;
    if (outcome == O_FLOODED) return 11u;
    if (outcome == O_ECHO_LEARNED) return 12u;
    if (outcome == O_CHART) return 13u;
    if (outcome == O_BREAK) return 14u;
    if (outcome == O_ECHO_OPENED || outcome == O_ECHO_FAILED || outcome == O_VEIN) return 15u;
    if (outcome == O_BELL) return 16u;
    if (outcome == O_KEY) return 17u;
    if (outcome == O_PURIFIED) return 18u;
    if (outcome >= O_VESPER_WARY && outcome <= O_VESPER_FLED)
        return (uint8_t)(19u + outcome - O_VESPER_WARY);
    if (outcome == O_MOONWASH) return 23u;
    if (outcome == O_ALIGNED) return 24u;
    if (outcome == O_FORCED) return 25u;
    if (outcome == O_OPTIC) return 26u;
    if (outcome == O_UNKNOWN) return 27u;
    if (outcome >= O_END_FLED && outcome <= O_END_CLAIM) return (uint8_t)(28u + outcome - O_END_FLED);
    if (outcome == O_CAPTURED) return 33u;
    if (outcome == O_HIDDEN) return 34u;
    return 35u;
}

void moon_encode(const MoonState *s, uint8_t action, uint8_t *tokens) {
    tokens[0] = s->bytes[B_ROOM];
    tokens[1] = moon_room_ambient[s->bytes[B_ROOM]] ? 0u : (lit(s) ? 1u : 2u);
    tokens[2] = threat_token(s);
    tokens[3] = corruption(s);
    tokens[4] = salient_item(s, action);
    tokens[5] = local_object(s);
    tokens[6] = verb_token(action);
    tokens[7] = outcome_token(s->bytes[B_OUTCOME]);
    tokens[8] = mood_token(s);
}
