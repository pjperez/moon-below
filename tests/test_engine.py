#!/usr/bin/env python3
"""Packed-state and deterministic-system tests for Moon Below."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adventure.game.engine import (  # noqa: E402
    Action, CrankMode, Ending, FlagA, Item, Knowledge, MirrorMode, MoonState,
    Outcome, PrismMode, Room, VesperState, available_actions, encode_narration,
    reset_state, transition,
)


def do(state: MoonState, action: Action) -> MoonState:
    step = transition(state, action)
    assert step.valid, f"{action.name} unavailable in {state.room.name}"
    assert 1 <= step.turns <= 3
    assert len(step.narration) == 9
    return step.after


def prepared_gate(corruption: int = 0) -> MoonState:
    state = reset_state()
    state.room = Room.MOON_GATE
    state.inventory = Item.MOON_KEY | Item.FEATHER
    state.knowledge = Knowledge.BIND | Knowledge.TURN | Knowledge.BREAK | Knowledge.WARDEN_RULE
    state.flags_a = FlagA.HATCH_OPEN | FlagA.LENS_ALIGNED | FlagA.RELIQUARY_OPEN | FlagA.VEIN_OPEN
    state.mirror_mode = MirrorMode.INSTALLED
    state.prism_mode = PrismMode.INSTALLED
    state.vesper_state = VesperState.ALLIED
    state.corruption = corruption
    state.warden_room = 0
    state.warden_target = 9
    return state


def test_state_layout() -> None:
    state = reset_state(0xBEEF)
    assert len(state.serialize()) == 16
    state.room = Room.MOON_GATE
    state.inventory = Item.LAMP | Item.MOON_KEY | Item.FEATHER
    state.knowledge = Knowledge.CHART | Knowledge.BIND | Knowledge.WARDEN_RULE
    state.flags_a = FlagA.PUMP_DRAINED | FlagA.HATCH_OPEN
    state.crank_mode = CrankMode.CLOCKWORK
    state.mirror_mode = MirrorMode.SCARRED
    state.prism_mode = PrismMode.INSTALLED
    state.alertness = 3
    state.quiet_streak = 1
    state.patrol_cursor = 13
    state.fuel = 6
    state.lamp_on = True
    state.lamp_phase = 3
    state.corruption = 2
    state.vesper_state = VesperState.FLED
    state.vesper_warned = True
    state.turn = 255
    state.prng = 0x1234
    clone = MoonState.deserialize(state.serialize())
    assert clone.serialize() == state.serialize()


def test_action_contract_and_lamp() -> None:
    state = reset_state()
    assert 3 <= len(available_actions(state)) <= 6
    state = do(state, Action.TAKE_LAMP)
    assert state.fuel == 4 and not state.lamp_on
    state = do(state, Action.TOGGLE_LAMP)
    initial_fuel = state.fuel
    for _ in range(3):
        state = do(state, Action.LOOK)
    assert state.fuel == initial_fuel - 1, "fuel must burn on exactly the fourth lit turn"
    invalid = transition(state, Action.TAKE_KEY)
    assert not invalid.valid and invalid.turns == 0 and invalid.after.serialize() == state.serialize()


def test_seed_independence() -> None:
    left = reset_state(1)
    right = reset_state(65535)
    a = transition(left, Action.TAKE_LAMP).after
    b = transition(right, Action.TAKE_LAMP).after
    assert a.serialize()[:12] + a.serialize()[14:] == b.serialize()[:12] + b.serialize()[14:]
    assert a.prng == 1 and b.prng == 65535


def test_knowledge_and_relationship() -> None:
    state = reset_state()
    state.room = Room.PUMP_GALLERY
    state.warden_room = 8
    state = do(state, Action.LISTEN)
    assert state.knowledge & Knowledge.ECHO

    state.room = Room.OWL_ROOST
    state.lamp_on = False
    state.corruption = 1
    state.vesper_state = VesperState.UNMET
    state.warden_room = 0
    state.warden_target = 6
    state = do(state, Action.SPEAK_VESPER)
    assert state.vesper_state == VesperState.ALLIED
    assert state.inventory & Item.FEATHER
    assert state.knowledge & Knowledge.TURN
    assert state.knowledge & Knowledge.WARDEN_RULE

    warned = state.copy()
    warned.vesper_state = VesperState.WARY
    warned.inventory &= ~Item.FEATHER
    warned.corruption = 2
    warned = do(warned, Action.SPEAK_VESPER)
    assert warned.vesper_state == VesperState.WARY and warned.vesper_warned


def test_six_endings() -> None:
    dawn = reset_state()
    dawn.room = Room.OBSERVATORY_DOME
    dawn.flags_a |= FlagA.HATCH_OPEN
    dawn.warden_room = 0
    dawn.warden_target = 8
    dawn = do(dawn, Action.LEAVE_DAWN)
    assert dawn.ending == Ending.FLED_AT_DAWN and dawn.last_outcome == Outcome.ENDING_FLED

    bind = do(prepared_gate(), Action.TOUCH_BIND)
    assert bind.ending == Ending.SEALED_MERCY
    turn = do(prepared_gate(), Action.TOUCH_TURN)
    assert turn.ending == Ending.OPEN_SKY
    sever = do(prepared_gate(), Action.TOUCH_SEVER)
    assert sever.ending == Ending.STARLESS_MORNING
    claim = do(prepared_gate(3), Action.TOUCH_CLAIM)
    assert claim.ending == Ending.NEW_WARDEN

    captured = reset_state()
    captured.room = Room.PUMP_GALLERY
    captured.warden_room = 0
    captured.warden_target = 1
    captured.alertness = 3
    captured.turn = 0
    captured = do(captured, Action.LOOK)
    assert captured.ending == Ending.TAKEN_BELOW and captured.last_outcome == Outcome.CAPTURED


def test_negative_endings_and_encoder() -> None:
    state = prepared_gate(3)
    assert Action.TOUCH_BIND not in available_actions(state)
    state = prepared_gate(2)
    assert Action.TOUCH_SEVER not in available_actions(state)
    state.corruption = 1
    state.mirror_mode = MirrorMode.SCARRED
    assert Action.TOUCH_SEVER not in available_actions(state)
    state = prepared_gate()
    state.inventory &= ~Item.FEATHER
    assert Action.TOUCH_SEVER not in available_actions(state)
    assert len(encode_narration(state, Action.LOOK)) == 9


def main() -> int:
    test_state_layout()
    test_action_contract_and_lamp()
    test_seed_independence()
    test_knowledge_and_relationship()
    test_six_endings()
    test_negative_endings_and_encoder()
    print("test_engine: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
