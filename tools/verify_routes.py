#!/usr/bin/env python3
"""Exercise every curated Moon Below route through production-ROM controls.

These structured emulator sessions use only controller input after boot and
compare the ROM's state and menus with the authoritative deterministic engine.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
candidate = Path(os.environ.get("PYBOY_PATH", str(Path(tempfile.gettempdir()) / "pyboy-codex")))
if candidate.exists():
    sys.path.insert(0, str(candidate))
sys.path.insert(0, str(ROOT))
from pyboy import PyBoy  # noqa: E402
from adventure.game.engine import available_actions, reset_state, transition  # noqa: E402
from adventure.game.routes import ROUTES  # noqa: E402

FPS = 59.7275
UI_STATE_TITLE = 1
UI_STATE_INTRO_COMPLETE = 3
UI_STATE_ACTION_SELECT = 5
UI_STATE_ENDING = 11


def symbols(path: Path) -> dict[str, int]:
    result = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith("DEF _"):
            parts = line.split()
            if len(parts) >= 3:
                result[parts[1]] = int(parts[2], 16)
    return result


def press(pyboy: PyBoy, button: str, settle: int = 2) -> None:
    pyboy.button(button)
    for _ in range(3):
        pyboy.tick()
    pyboy.button_release(button)
    for _ in range(settle):
        pyboy.tick()


def u16(pyboy: PyBoy, address: int) -> int:
    return int.from_bytes(bytes(pyboy.memory[address:address + 2]), "little")


def navigate_to(pyboy: PyBoy, index: int) -> None:
    for _ in range(index // 2):
        press(pyboy, "down")
    if index & 1:
        press(pyboy, "right")


def boot(rom: Path, sym: dict[str, int]) -> PyBoy:
    pyboy = PyBoy(str(rom), window="null", sound_emulated=False)
    for _ in range(900):
        pyboy.tick()
        if pyboy.memory[sym["_ui_runtime"]] == UI_STATE_TITLE:
            break
    if pyboy.memory[sym["_ui_runtime"]] != UI_STATE_TITLE:
        pyboy.stop()
        raise RuntimeError("Moon Below did not reach the title screen")
    # Wait until the title's bounded tile flush has returned to waitpad().
    for _ in range(120):
        pyboy.tick()
    press(pyboy, "start", settle=0)
    for segment in range(4):
        for _ in range(7000):
            pyboy.tick()
            if pyboy.memory[sym["_ui_runtime"]] == UI_STATE_INTRO_COMPLETE:
                break
        if pyboy.memory[sym["_ui_runtime"]] != UI_STATE_INTRO_COMPLETE:
            current = pyboy.memory[sym["_ui_runtime"]]
            pyboy.stop()
            raise RuntimeError(
                f"Moon Below introduction segment {segment + 1} did not finish; "
                f"UI state={current}")
        for _ in range(120):
            pyboy.tick()
        press(pyboy, "a", settle=0)
    for _ in range(900):
        pyboy.tick()
        if pyboy.memory[sym["_ui_runtime"]] == UI_STATE_ACTION_SELECT:
            for _ in range(120):
                pyboy.tick()
            return pyboy
    pyboy.stop()
    raise RuntimeError("Moon Below did not reach the action screen")


def exercise(rom: Path, sym: dict[str, int], vocab: list[str],
             route_name: str, actions: tuple) -> dict:
    pyboy = boot(rom, sym)
    state = reset_state(40)
    state_addr = sym["_adventure_state"]
    if bytes(pyboy.memory[state_addr:state_addr + 16]) != state.serialize():
        pyboy.stop()
        raise AssertionError(f"{route_name}: reset-state mismatch")
    reports = []
    full_redraws = 0
    for action in actions:
        expected_menu = list(map(int, available_actions(state)))
        count = pyboy.memory[sym["_ui_display_action_count"]]
        menu = list(pyboy.memory[sym["_ui_display_actions"]:
                                 sym["_ui_display_actions"] + count])
        if menu != expected_menu or int(action) not in menu:
            pyboy.stop()
            raise AssertionError(f"{route_name}: menu mismatch before {action.name}")
        target_index = menu.index(int(action))
        navigate_to(pyboy, target_index)
        selected_index = pyboy.memory[sym["_ui_runtime"] + 1]
        if selected_index != target_index:
            pyboy.stop()
            raise AssertionError(
                f"{route_name}: D-pad selected index {selected_index}, "
                f"expected {target_index} for {action.name}")
        # Let the LR35902 return from waitpadup() after the final navigation
        # key before injecting A. Fast headless emulation can otherwise deliver
        # A while the previous D-pad release is still draining.
        for _ in range(30):
            pyboy.tick()
        step = transition(state, action)
        if not step.valid:
            pyboy.stop()
            raise AssertionError(f"{route_name}: host rejected {action.name}")
        sampling_seed_before = u16(pyboy, sym["_adventure_sampling_seed"])
        redraw_before = pyboy.memory[sym["_ui_full_redraw_count"]]
        press(pyboy, "a", settle=0)
        for elapsed in range(1, 4001):
            pyboy.tick()
            if (pyboy.memory[sym["_adventure_benchmark_state"]] == 0x80 and
                    u16(pyboy, sym["_adventure_sampling_seed"]) != sampling_seed_before):
                break
        if elapsed >= 4000:
            pyboy.stop()
            raise RuntimeError(f"{route_name}: {action.name} did not finish")
        # The completion marker precedes the bounded dirty-tile flush. Longer
        # generated surfaces can need more than the old 120-frame allowance.
        for _ in range(240):
            pyboy.tick()
        actual = bytes(pyboy.memory[state_addr:state_addr + 16])
        if actual != step.after.serialize():
            pyboy.stop()
            raise AssertionError(
                f"{route_name}: state mismatch after {action.name}; "
                f"expected={step.after.serialize().hex()} actual={actual.hex()}")
        length = pyboy.memory[sym["_adventure_generated_length"]]
        tokens = list(pyboy.memory[sym["_adventure_generated"]:
                                   sym["_adventure_generated"] + length])
        malformed = not (4 <= length <= 10 and tokens[-1] == vocab.index("."))
        redraw_delta = ((pyboy.memory[sym["_ui_full_redraw_count"]] - redraw_before) & 0xFF)
        full_redraws += redraw_delta
        reports.append({
            "action": action.name,
            "outcome": step.after.last_outcome.name,
            "text": " ".join(vocab[token] for token in tokens),
            "token_count": length,
            "malformed": malformed,
            "elapsed_frames": elapsed,
            "full_redraw_delta": redraw_delta,
        })
        state = step.after
    ending_ui = pyboy.memory[sym["_ui_runtime"]]
    pyboy.stop()
    return {
        "route": route_name,
        "actions": len(actions),
        "ending": state.ending.name,
        "ending_screen": ending_ui == UI_STATE_ENDING,
        "full_redraws_during_actions": full_redraws,
        "malformed_outputs": sum(row["malformed"] for row in reports),
        "average_action_seconds": (
            sum(row["elapsed_frames"] for row in reports) / len(reports) / FPS),
        "narration": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rom", type=Path, default=ROOT / "gb/moon-below.gb")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "build/reports/route-verification.json")
    args = parser.parse_args()
    vocab = json.loads((ROOT / "adventure/game/data/vocab.json").read_text())["tokens"]
    sym = symbols(args.rom.with_suffix(".noi"))
    required = {"_ui_runtime", "_ui_display_action_count", "_ui_display_actions",
                "_ui_full_redraw_count", "_adventure_state",
                "_adventure_benchmark_state", "_adventure_generated_length",
                "_adventure_generated", "_adventure_sampling_seed"}
    missing = sorted(required - sym.keys())
    if missing:
        raise RuntimeError(f"production ROM is missing route symbols: {missing}")
    sessions = []
    for index, (name, actions) in enumerate(ROUTES.items(), 1):
        print(f"[{index}/{len(ROUTES)}] {name}", flush=True)
        sessions.append(exercise(args.rom, sym, vocab, name, actions))
    endings = Counter(session["ending"] for session in sessions)
    report = {
        "schema": "moon-below-route-verification-v1",
        "method": "structured emulator sessions using controller input only after boot",
        "external_user_study": False,
        "memory_state_injection": False,
        "rom_sha256": hashlib.sha256(args.rom.read_bytes()).hexdigest().upper(),
        "sessions": sessions,
        "ending_coverage": dict(sorted(endings.items())),
        "gates": {
            "all_curated_routes_complete": len(sessions) == len(ROUTES),
            "all_six_endings_observed": len(endings) == 6,
            "all_endings_presented": all(session["ending_screen"] for session in sessions),
            "zero_state_or_menu_mismatches": True,
            "zero_malformed_outputs": all(not session["malformed_outputs"] for session in sessions),
            "zero_action_full_redraws": all(not session["full_redraws_during_actions"]
                                            for session in sessions),
        },
    }
    report["pass"] = all(report["gates"].values())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ending_coverage": report["ending_coverage"],
                      "gates": report["gates"]}, indent=2))
    if not report["pass"]:
        raise SystemExit("structured production-ROM route verification failed")


if __name__ == "__main__":
    main()
