"""Curated real-action verification routes for Moon Below."""

from __future__ import annotations

from .engine import Action


DAWN_TRUE = (
    Action.TAKE_LAMP, Action.TOGGLE_LAMP, Action.ENTER_PUMP, Action.ENTER_STAIR,
    Action.ENTER_HALL, Action.ENTER_ARCHIVE, Action.READ_CHART, Action.LOOK,
    Action.LEAVE_ARCHIVE, Action.ENTER_COURT, Action.TOGGLE_LAMP, Action.ENTER_ROOST,
    Action.SPEAK_VESPER, Action.ENTER_DOME, Action.ALIGN_ORRERY, Action.LEAVE_DAWN,
)

DAWN_FORCED = (
    Action.TAKE_LAMP, Action.TOGGLE_LAMP, Action.ENTER_PUMP, Action.ENTER_STAIR,
    Action.ENTER_HALL, Action.ENTER_COURT, Action.ENTER_ROOST, Action.ENTER_DOME,
    Action.FORCE_ORRERY, Action.LEAVE_DAWN,
)

MACHINE_PREFIX = (
    Action.TAKE_LAMP, Action.TOGGLE_LAMP, Action.ENTER_PUMP, Action.TAKE_OIL,
    Action.TAKE_CRANK, Action.ENTER_STAIR, Action.TOGGLE_LAMP, Action.HIDE,
    Action.ENTER_HALL, Action.ENTER_ARCHIVE, Action.TOGGLE_LAMP, Action.READ_CHART,
    Action.TAKE_KEY, Action.LOOK, Action.LEAVE_ARCHIVE, Action.ENTER_WORKSHOP,
    Action.TAKE_PRISM, Action.TAKE_FORK, Action.ENTER_GEARS, Action.PRIME_GEARS,
    Action.INSTALL_GEARS, Action.ENTER_DOME, Action.INSTALL_PRISM,
)

MACHINE_BIND = MACHINE_PREFIX + (
    Action.ALIGN_ORRERY, Action.ENTER_SHAFT, Action.ENTER_GATE, Action.TOUCH_BIND,
)

ALIGNMENT_TURN = MACHINE_PREFIX + (
    Action.ALIGN_ORRERY, Action.ENTER_SHAFT, Action.ENTER_GATE, Action.TOUCH_TURN,
)

NEW_WARDEN_THREE_SOURCES = MACHINE_PREFIX + (
    Action.FORCE_ORRERY, Action.ENTER_SHAFT, Action.ENTER_GATE,
    Action.TOUCH_UNKNOWN, Action.TOUCH_CLAIM,
)

# TURN exists before the destructive orrery action because SPEAK to Vesper
# grants it; the chart itself grants CHART and BIND, never TURN.
VESPER_TURN = (
    Action.TAKE_LAMP, Action.TOGGLE_LAMP, Action.ENTER_PUMP, Action.TAKE_OIL,
    Action.REFILL_LAMP, Action.LISTEN, Action.TOGGLE_LAMP, Action.ENTER_CELLAR,
    Action.LOOK, Action.HIDE, Action.ENTER_PUMP, Action.ENTER_STAIR, Action.ENTER_HALL,
    Action.ENTER_ARCHIVE, Action.TAKE_KEY, Action.TOGGLE_LAMP, Action.READ_CHART,
    Action.LOOK, Action.LEAVE_ARCHIVE, Action.ENTER_WORKSHOP, Action.TAKE_FORK,
    Action.TAKE_PRISM, Action.TOGGLE_LAMP, Action.ENTER_HALL, Action.ENTER_COURT,
    Action.ENTER_ROOST, Action.SPEAK_VESPER, Action.ENTER_DOME, Action.FORCE_ORRERY,
    Action.ENTER_SHAFT, Action.ENTER_GATE, Action.TOUCH_TURN,
)

SILVER_PREFIX = (
    Action.TAKE_LAMP, Action.TOGGLE_LAMP, Action.ENTER_PUMP, Action.TAKE_OIL,
    Action.REFILL_LAMP, Action.LISTEN, Action.TOGGLE_LAMP, Action.ENTER_CELLAR,
    Action.LOOK, Action.HIDE, Action.ENTER_PUMP, Action.ENTER_STAIR, Action.ENTER_HALL,
    Action.ENTER_ARCHIVE, Action.TAKE_KEY, Action.TOGGLE_LAMP, Action.READ_CHART,
    Action.LOOK, Action.LEAVE_ARCHIVE, Action.ENTER_WORKSHOP, Action.TAKE_FORK,
    Action.TAKE_PRISM, Action.TOGGLE_LAMP, Action.ENTER_HALL, Action.ENTER_COURT,
    Action.ENTER_ROOST, Action.SPEAK_VESPER, Action.ENTER_DOME, Action.INSTALL_PRISM,
    Action.ALIGN_ORRERY, Action.TOGGLE_LAMP, Action.ENTER_ROOST, Action.ENTER_COURT,
    Action.ENTER_HALL, Action.ENTER_STAIR, Action.ENTER_PUMP, Action.TOGGLE_LAMP,
    Action.ENTER_CELLAR, Action.ENTER_SLUICE, Action.TOGGLE_LAMP, Action.USE_FORK,
    Action.ENTER_RELIQUARY, Action.TAKE_MIRROR, Action.LEARN_BREAK, Action.OPEN_VEIN,
)

LOWER_BIND = SILVER_PREFIX + (
    Action.ENTER_SHAFT, Action.ENTER_GATE, Action.TOUCH_BIND,
)

STARLESS_MORNING = SILVER_PREFIX + (
    Action.ENTER_SHAFT, Action.ENTER_DOME, Action.ENTER_ROOST, Action.ENTER_COURT,
    Action.MOONWASH, Action.ENTER_ROOST, Action.ENTER_DOME, Action.INSTALL_MIRROR,
    Action.ENTER_SHAFT, Action.ENTER_GATE, Action.TOUCH_SEVER,
)

SCARRED_MIRROR_NEAR_MISS = SILVER_PREFIX + (
    Action.PURIFY_KEY, Action.ENTER_SHAFT, Action.ENTER_GATE, Action.LOOK,
)

CONSUMED_FEATHER_NEAR_MISS = SILVER_PREFIX + (
    Action.ENTER_SHAFT, Action.ENTER_DOME, Action.ENTER_ROOST, Action.ENTER_COURT,
    Action.MOONWASH, Action.ENTER_ROOST, Action.ENTER_DOME, Action.INSTALL_MIRROR,
) + (Action.LOOK,) * 15 + (
    Action.ENTER_SHAFT, Action.ENTER_GATE, Action.LOOK,
)

TAKEN_AFTER_PLAYER_MOVEMENT = (
    Action.TAKE_LAMP, Action.TOGGLE_LAMP, Action.ENTER_PUMP, Action.TAKE_OIL,
    Action.TAKE_CRANK, Action.ENTER_STAIR, Action.ENTER_HALL,
)

TAKEN_AFTER_WARDEN_MOVEMENT = (Action.LOOK,) * 12


ROUTES = {
    "dawn_true": DAWN_TRUE,
    "dawn_forced": DAWN_FORCED,
    "machine_bind": MACHINE_BIND,
    "lower_bind": LOWER_BIND,
    "alignment_turn": ALIGNMENT_TURN,
    "vesper_turn": VESPER_TURN,
    "starless_morning": STARLESS_MORNING,
    "new_warden_three_sources": NEW_WARDEN_THREE_SOURCES,
    "taken_after_player_movement": TAKEN_AFTER_PLAYER_MOVEMENT,
    "taken_after_warden_movement": TAKEN_AFTER_WARDEN_MOVEMENT,
}

NEAR_MISS_ROUTES = {
    "scarred_mirror_near_miss": SCARRED_MIRROR_NEAR_MISS,
    "consumed_feather_near_miss": CONSUMED_FEATHER_NEAR_MISS,
}

ROUTE_HOLDOUTS = {**ROUTES, **NEAR_MISS_ROUTES}
