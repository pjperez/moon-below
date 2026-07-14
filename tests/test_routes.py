#!/usr/bin/env python3
"""Full reset-to-ending routes using only offered actions."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adventure.game.engine import (  # noqa: E402
    Action, Ending, FlagA, FlagB, Item, Knowledge, MirrorMode, Outcome,
    PrismMode, VesperState, available_actions, reset_state, transition,
)
from adventure.game.routes import (  # noqa: E402
    ALIGNMENT_TURN, DAWN_FORCED, DAWN_TRUE, LOWER_BIND, MACHINE_BIND,
    CONSUMED_FEATHER_NEAR_MISS, NEW_WARDEN_THREE_SOURCES, SCARRED_MIRROR_NEAR_MISS,
    STARLESS_MORNING, TAKEN_AFTER_PLAYER_MOVEMENT, TAKEN_AFTER_WARDEN_MOVEMENT,
    VESPER_TURN,
)


def run(route: tuple[Action, ...]):
    state = reset_state()
    trace = []
    for index, action in enumerate(route):
        assert state.ending == Ending.NONE, f"route ended before action {index}"
        assert action in available_actions(state), f"{action.name} unavailable at action {index} in {state.room.name}"
        step = transition(state, action)
        assert step.valid
        trace.append(step)
        state = step.after
    return state, trace


def main() -> int:
    dawn, _ = run(DAWN_TRUE)
    assert dawn.ending == Ending.FLED_AT_DAWN
    assert dawn.flags_a & FlagA.LENS_ALIGNED
    forced, _ = run(DAWN_FORCED)
    assert forced.ending == Ending.FLED_AT_DAWN
    assert not (forced.flags_a & FlagA.LENS_ALIGNED) and forced.corruption == 1

    machine, _ = run(MACHINE_BIND)
    assert machine.ending == Ending.SEALED_MERCY
    lower, _ = run(LOWER_BIND)
    assert lower.ending == Ending.SEALED_MERCY and lower.flags_a & FlagA.VEIN_OPEN

    aligned, _ = run(ALIGNMENT_TURN)
    assert aligned.ending == Ending.OPEN_SKY and aligned.flags_a & FlagA.LENS_ALIGNED
    vesper, vesper_trace = run(VESPER_TURN)
    speak = next(step for step in vesper_trace if step.action == Action.SPEAK_VESPER)
    assert speak.after.knowledge & Knowledge.TURN
    assert not (vesper.flags_a & FlagA.LENS_ALIGNED)
    assert vesper.ending == Ending.OPEN_SKY

    proof, proof_trace = run(STARLESS_MORNING)
    assert proof.ending == Ending.STARLESS_MORNING
    assert proof.corruption == 1
    assert proof.flags_a & FlagA.LENS_ALIGNED
    assert proof.mirror_mode == MirrorMode.INSTALLED
    assert proof.prism_mode == PrismMode.INSTALLED
    assert proof.vesper_state == VesperState.ALLIED
    assert proof.inventory & Item.FEATHER
    assert len(STARLESS_MORNING) == 56 and proof.turn == 58
    assert all(len(step.narration) == 9 for step in proof_trace)

    corrupt, corrupt_trace = run(NEW_WARDEN_THREE_SOURCES)
    assert corrupt.ending == Ending.NEW_WARDEN and corrupt.corruption == 3
    gains = {step.action for step in corrupt_trace if step.action in (
        Action.TAKE_KEY, Action.FORCE_ORRERY, Action.TOUCH_UNKNOWN,
    )}
    assert len(gains) == 3

    moved, moved_trace = run(TAKEN_AFTER_PLAYER_MOVEMENT)
    assert moved.ending == Ending.TAKEN_BELOW
    assert moved_trace[-1].action == Action.ENTER_HALL
    assert moved_trace[-1].after.last_outcome == Outcome.CAPTURED
    hunted, hunted_trace = run(TAKEN_AFTER_WARDEN_MOVEMENT)
    assert hunted.ending == Ending.TAKEN_BELOW
    assert hunted_trace[-1].action == Action.LOOK

    gate_before = next(step.before for step in proof_trace if step.action == Action.TOUCH_SEVER)
    scarred = gate_before.copy()
    scarred.mirror_mode = MirrorMode.SCARRED
    assert Action.TOUCH_SEVER not in available_actions(scarred)
    featherless = gate_before.copy()
    featherless.inventory &= ~Item.FEATHER
    assert Action.TOUCH_SEVER not in available_actions(featherless)
    forced_near_miss = gate_before.copy()
    forced_near_miss.flags_a &= ~FlagA.LENS_ALIGNED
    assert Action.TOUCH_SEVER not in available_actions(forced_near_miss)
    forbidden_bind = gate_before.copy()
    forbidden_bind.corruption = 3
    forbidden_bind.vesper_state = VesperState.FLED
    assert Action.TOUCH_BIND not in available_actions(forbidden_bind)
    assert not (forbidden_bind.flags_b & FlagB.UNKNOWN_RUNE_TOUCHED)

    scarred_route, _ = run(SCARRED_MIRROR_NEAR_MISS)
    assert scarred_route.ending == Ending.NONE and scarred_route.mirror_mode == MirrorMode.SCARRED
    assert Action.TOUCH_SEVER not in available_actions(scarred_route)
    feather_route, feather_trace = run(CONSUMED_FEATHER_NEAR_MISS)
    assert feather_route.ending == Ending.NONE and not (feather_route.inventory & Item.FEATHER)
    assert any(step.after.last_outcome == Outcome.FEATHER_WARD for step in feather_trace)
    assert Action.TOUCH_SEVER not in available_actions(feather_route)

    print("test_routes: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
