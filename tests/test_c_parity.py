#!/usr/bin/env python3
"""Byte-exact Python/native-C Moon Below transition and encoder parity."""

from __future__ import annotations

import subprocess
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adventure.game.engine import Action, Room, VesperState, available_actions, reset_state, transition  # noqa: E402
from adventure.game.routes import ROUTES  # noqa: E402


EXE = ROOT / "build" / "reports" / "moon_engine_harness.exe"


def numeric_prompt(tokens: tuple[str, ...]) -> list[int]:
    light = {"AMBIENT": 0, "LIT": 1, "DARK": 2}
    threat = {"STILL": 0, "ECHO": 1, "NEAR": 2, "COLLISION": 3}
    condition = {"CLEAR": 0, "TAINTED": 1, "CORRUPT": 2, "POSSESSED": 3}
    item = {"NONE": 0, "LAMP": 1, "OIL": 2, "CRANK": 3, "KEY": 4, "FORK": 5, "MIRROR": 6, "PRISM": 7, "FEATHER": 8}
    local = {
        "NONE": 0, "WATER_HIGH": 1, "WATER_DRAINED": 2, "PUMP_IDLE": 3,
        "PUMP_PRIMED": 4, "PUMP_DRAINED": 5, "BONE_BELL": 6, "BELL_SPENT": 7,
        "SILVER_OPEN": 8, "STAR_CHART": 9, "CHART_READ": 10, "GLASS_TOOLS": 11,
        "BREAK_RUNE": 12, "VEIN_OPEN": 13, "MOON_RAIN": 14, "RAIN_SPENT": 15,
        "GEARS_IDLE": 16, "GEARS_PRIMED": 17, "GEARS_MOVING": 18,
        "VESPER_UNMET": 19, "VESPER_WARY": 20, "VESPER_ALLIED": 21, "VESPER_FLED": 22,
        "ORRERY_IDLE": 23, "ORRERY_OPEN": 24, "ORRERY_TRUE": 25,
        "WARDEN_CHAINS": 26, "MOON_GATE": 27,
    }
    verb = {"LOOK": 0, "LISTEN": 1, "TAKE": 2, "USE": 3, "ENTER": 4, "HIDE": 5, "WAIT": 6, "SPEAK": 7, "TOUCH": 8, "LEAVE": 9}
    mood = {"WATCHFUL": 0, "DREAD": 1, "DISCOVERY": 2, "LOSS": 3, "IRREVERSIBLE": 4, "ENDING": 5}
    room_name = tokens[0][5:].lower()
    from adventure.game.engine import ROOM_IDS
    outcome = {
        "LOOK": 0, "LISTEN_FAR": 1, "LISTEN_NEAR": 2, "WAIT": 3, "ITEM": 4,
        "LAMP_LIT": 5, "LAMP_EXTINGUISHED": 6, "LAMP_REFILLED": 7,
        "MACHINE": 8, "ENTERED": 9, "DARK_ENTRY": 10,
        "FLOODED_CROSSING": 11, "ECHO_LEARNED": 12,
        "CHART_LEARNED": 13, "BREAK_LEARNED": 14, "PUZZLE": 15,
        "BELL": 16, "KEY_TAKEN": 17, "KEY_PURIFIED": 18,
        "VESPER_WARY": 19, "VESPER_ALLIED": 20, "VESPER_WARNED": 21,
        "VESPER_FLED": 22, "MOONWASH": 23, "ORRERY_ALIGNED": 24,
        "ORRERY_FORCED": 25, "OPTIC": 26, "UNKNOWN": 27,
        "ENDING_FLED": 28, "ENDING_BIND": 29, "ENDING_TURN": 30,
        "ENDING_SEVER": 31, "ENDING_CLAIM": 32, "CAPTURE": 33,
        "HIDDEN": 34, "FEATHER": 35,
    }
    return [
        ROOM_IDS.index(room_name), light[tokens[1][6:]], threat[tokens[2][7:]],
        condition[tokens[3][10:]], item[tokens[4][5:]], local[tokens[5][6:]],
        verb[tokens[6][7:]], outcome[tokens[7][8:]], mood[tokens[8][5:]],
    ]


def build_vectors():
    vectors = []
    for route_name, route in ROUTES.items():
        state = reset_state()
        for index, action in enumerate(route):
            step = transition(state, action)
            assert step.valid, (route_name, index, action)
            vectors.append((route_name, index, state, action, step))
            state = step.after
    # Invalid IDs must be inert in both runtimes.
    state = reset_state()
    vectors.append(("invalid", 0, state, Action.TAKE_KEY, transition(state, Action.TAKE_KEY)))
    # Exhaust every threat node/target/alertness/parity/noise combination.  The
    # selected actions produce exact noise 0, 1, and 2 without random state.
    vector_index = 0
    for node in range(10):
        for target in range(10):
            for alertness in range(4):
                for parity in range(2):
                    for noise, action in ((0, Action.LOOK), (1, Action.SPEAK_VESPER), (2, Action.FORCE_ORRERY)):
                        state = reset_state()
                        state.warden_room = node
                        state.warden_target = target
                        state.alertness = alertness
                        state.turn = parity
                        if noise == 1:
                            state.room = Room.OWL_ROOST
                            state.vesper_state = VesperState.UNMET
                        elif noise == 2:
                            state.room = Room.OBSERVATORY_DOME
                        step = transition(state, action)
                        assert step.valid and step.noise == noise
                        vectors.append(("threat", vector_index, state, action, step))
                        vector_index += 1
    return vectors


def main() -> int:
    compiler = shutil.which("clang") or shutil.which("gcc")
    if not compiler:
        raise RuntimeError("Moon Below engine parity requires clang or gcc on PATH")
    EXE.parent.mkdir(parents=True, exist_ok=True)
    command = [
        compiler, "-std=c99", "-O2", "-D_CRT_SECURE_NO_WARNINGS", "-Wno-unknown-pragmas", "-I", str(ROOT / "gb" / "src"),
        str(ROOT / "tests" / "moon_engine_harness.c"),
        str(ROOT / "gb" / "src" / "moon_engine.c"),
        str(ROOT / "gb" / "src" / "moon_world_generated.c"),
        "-o", str(EXE),
    ]
    subprocess.run(command, check=True)
    vectors = build_vectors()
    payload = "".join(f"{state.serialize().hex()} {int(action)}\n" for _, _, state, action, _ in vectors)
    output = subprocess.run([str(EXE)], input=payload, text=True, capture_output=True, check=True).stdout.splitlines()
    assert len(output) == len(vectors)
    for line, (route, index, _before, action, expected) in zip(output, vectors):
        fields = line.split()
        valid, turns, noise = map(int, fields[:3])
        after = bytes.fromhex(fields[3])
        count = int(fields[4])
        actions = tuple(map(int, fields[5:5 + count]))
        prompt = list(map(int, fields[5 + count:]))
        label = f"{route}[{index}] {action.name}"
        assert valid == expected.valid, label
        assert turns == expected.turns, label
        assert noise == expected.noise, label
        assert after == expected.after.serialize(), label
        assert actions == tuple(int(value) for value in available_actions(expected.after)), label
        if expected.valid:
            assert prompt == numeric_prompt(expected.narration), label
    print(f"test_c_parity: PASSED ({len(vectors)} vectors)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
