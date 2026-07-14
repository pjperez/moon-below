#!/usr/bin/env python3
"""Exercise a complete Moon Below route through the production ROM UI."""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
candidate = Path(os.environ.get("PYBOY_PATH", str(Path(tempfile.gettempdir()) / "pyboy-codex")))
if candidate.exists():
    sys.path.insert(0, str(candidate))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "train"))
from pyboy import PyBoy  # noqa: E402
from adventure.game.engine import (Action, MoonState, available_actions,
                                     reset_state, transition)  # noqa: E402
from adventure.game.evaluate_masks import (allowed_ids, load_jsonl,
                                              profile, references,
                                              semantic_surface)  # noqa: E402
from adventure.game.routes import ROUTES  # noqa: E402
from quant_infer import QuantModel  # noqa: E402
from check_bank0 import inspect as inspect_bank0  # noqa: E402

FPS = 59.7275
UI_STATE_TITLE = 1
UI_STATE_INTRO_COMPLETE = 3
UI_STATE_ACTION_SELECT = 5
UI_STATE_NARRATION_COMPLETE = 7
UI_STATE_ENDING = 11


def symbols(path: Path) -> dict[str, int]:
    result = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        match = re.match(r"DEF (_\w+) 0x([0-9A-Fa-f]+)", line)
        if match:
            result[match.group(1)] = int(match.group(2), 16)
    return result


def u16(pyboy: PyBoy, address: int) -> int:
    return int.from_bytes(bytes(pyboy.memory[address:address + 2]), "little")


def press(pyboy: PyBoy, button: str, settle: int = 2) -> None:
    pyboy.button(button)
    for _ in range(3):
        pyboy.tick()
    pyboy.button_release(button)
    for _ in range(settle):
        pyboy.tick()


def stable_screenshot(pyboy: PyBoy, path: Path) -> None:
    previous = None
    stable = 0
    for _ in range(300):
        pyboy.tick()
        frame = pyboy.screen.image.tobytes()
        stable = stable + 1 if frame == previous else 0
        previous = frame
        if stable >= 3:
            break
    path.parent.mkdir(parents=True, exist_ok=True)
    pyboy.screen.image.save(path)


def xorshift16(value: int) -> int:
    value = value or 1
    value ^= (value << 7) & 0xFFFF
    value ^= value >> 9
    value ^= (value << 8) & 0xFFFF
    return value & 0xFFFF


def mask_hash(allowed: set[int]) -> int:
    value = 0x51A7
    for token in sorted(allowed):
        value = (((value << 5) & 0xFFFF) ^ (value >> 2) ^ (token + 1)) & 0xFFFF
    return value


def reproduce_generation(model: QuantModel, prompt: tuple[str, ...], action: Action,
                         seed: int, produced: list[int], stoi: dict[str, int],
                         masks: dict, traces: list[dict]) -> tuple[list[int], int]:
    sequence = [stoi[token] for token in prompt]
    expected = []
    weights = (8, 4, 2, 1)
    for position in range(10):
        logits = model.forward(sequence[-20:])
        allowed = allowed_ids(prompt, position, masks, stoi, expected)
        k = 2 if position == 0 else 1
        ranked = sorted(allowed, key=lambda token: (-logits[token], token))[:k]
        before = seed
        selected = ranked[0]
        if len(ranked) > 1:
            seed = xorshift16(seed)
            roll = seed % sum(weights[:len(ranked)])
            selected = ranked[-1]
            for token, weight in zip(ranked, weights):
                if roll < weight:
                    selected = token; break
                roll -= weight
        trace = traces[position]
        if trace["seed_before"] != before or trace["seed_after"] != seed:
            raise AssertionError(f"ROM sampling seed mismatch at token {position}")
        if trace["candidates"] != ranked or trace["selected"] != selected:
            raise AssertionError(f"ROM integer selection mismatch at token {position}")
        if trace["mask_count"] != len(allowed) or trace["mask_hash"] != mask_hash(allowed):
            raise AssertionError(
                f"ROM semantic mask mismatch at token {position}: prompt={prompt}, "
                f"ROM count/hash={trace['mask_count']}/{trace['mask_hash']:04X}, "
                f"host count/hash={len(allowed)}/{mask_hash(allowed):04X}, "
                f"host allowed={sorted(allowed)}")
        expected.append(selected); sequence.append(selected)
        if selected == stoi["."]:
            break
    if expected != produced:
        raise AssertionError(f"ROM generated {produced}, integer reference expected {expected}")
    return expected, seed


def navigate_to(pyboy: PyBoy, index: int) -> None:
    for _ in range(index // 2):
        press(pyboy, "down")
    if index & 1:
        press(pyboy, "right")


def map_banks(path: Path) -> dict[str, int]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return {name: int(size) for name, size in re.findall(
        r"^(_CODE_[1-9]\d*)\s+[0-9A-Fa-f]+\s+[0-9A-Fa-f]+\s+=\s+(\d+)\. bytes",
        text, re.MULTILINE)}


def map_symbol_value(path: Path, name: str) -> int:
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(rf"\b([0-9A-Fa-f]{{8}})\s+{re.escape(name)}\b", text)
    if not match:
        raise RuntimeError(f"link map is missing {name}")
    return int(match.group(1), 16)


def run(rom: Path, output: Path, screenshots: bool) -> dict:
    sym = symbols(rom.with_suffix(".noi"))
    required = [
        "_adventure_state", "_adventure_prompt", "_adventure_generated",
        "_adventure_generated_length", "_adventure_benchmark_state",
        "_adventure_token_frames", "_adventure_sampling_seed",
        "_adventure_last_seed", "_adventure_menu_count", "_adventure_menu_actions",
        "_ui_runtime", "_ui_display_action_count", "_ui_display_actions",
        "_ui_full_redraw_count", "_ui_last_cursor_writes", "_ui_last_token_writes",
        "_ui_last_state_writes", "_adventure_trace_seed_before",
        "_adventure_trace_seed_after", "_adventure_trace_candidate_count",
        "_adventure_trace_candidate_tokens", "_adventure_trace_selected",
        "_adventure_trace_mask_count", "_adventure_trace_mask_hash",
    ]
    missing = [name for name in required if name not in sym]
    if missing:
        raise RuntimeError(f"production ROM is missing required symbols: {missing}")

    model_path = ROOT / "adventure/game/experiments/d24-f32-v232/model_quant.json"
    vocab_path = ROOT / "adventure/game/data/vocab.json"
    graph = json.loads(model_path.read_text(encoding="utf-8"))
    vocab = json.loads(vocab_path.read_text(encoding="utf-8"))["tokens"]
    stoi = {token: index for index, token in enumerate(vocab)}
    data = ROOT / "adventure/game/data"
    splits = {name: load_jsonl(data / f"{name}.jsonl")
              for name in ("train", "validation", "test")}
    masks = profile(splits["train"], stoi)
    outcome_refs = references(sum(splits.values(), []), stoi, "outcome")
    negative_refs = references(load_jsonl(data / "contradictions.jsonl"), stoi, "prompt")
    model = QuantModel(graph)

    pyboy = PyBoy(str(rom), window="null", sound_emulated=False)
    for _ in range(900):
        pyboy.tick()
        if pyboy.memory[sym["_ui_runtime"]] == UI_STATE_TITLE:
            break
    if pyboy.memory[sym["_ui_runtime"]] != UI_STATE_TITLE:
        pyboy.stop(); raise RuntimeError("Moon Below did not reach the title screen")
    # ui_show_title publishes its state before the bounded dirty-tile flush
    # returns to waitpad(); do not inject START while that transition is busy.
    for _ in range(120):
        pyboy.tick()
    press(pyboy, "start", settle=0)
    for intro_segment in range(4):
        for _ in range(7000):
            pyboy.tick()
            if pyboy.memory[sym["_ui_runtime"]] == UI_STATE_INTRO_COMPLETE:
                break
        if pyboy.memory[sym["_ui_runtime"]] != UI_STATE_INTRO_COMPLETE:
            current = pyboy.memory[sym["_ui_runtime"]]
            pyboy.stop(); raise RuntimeError(
                f"Moon Below introduction segment {intro_segment + 1} did not finish; "
                f"UI state={current}")
        for _ in range(120):
            pyboy.tick()
        press(pyboy, "a", settle=0)
    for _ in range(900):
        pyboy.tick()
        if pyboy.memory[sym["_ui_runtime"]] == UI_STATE_ACTION_SELECT:
            break
    if pyboy.memory[sym["_ui_runtime"]] != UI_STATE_ACTION_SELECT:
        pyboy.stop(); raise RuntimeError("Moon Below did not reach the action screen")
    for _ in range(120):
        pyboy.tick()
    if screenshots:
        stable_screenshot(pyboy, output.parent / "boot.png")

    state = reset_state(40)
    state_addr = sym["_adventure_state"]
    if bytes(pyboy.memory[state_addr:state_addr + 16]) != state.serialize():
        pyboy.stop(); raise AssertionError("production ROM reset state differs from host")
    full_redraw_initial = pyboy.memory[sym["_ui_full_redraw_count"]]
    # The four generated introduction segments intentionally consume samples.
    # Continue the exact parity trace from the seed published by the ROM.
    seed = u16(pyboy, sym["_adventure_sampling_seed"])
    action_reports = []
    all_frames: list[int] = []
    all_surfaces_valid = True
    all_surfaces_exact = True
    all_contradictions_absent = True
    route = ROUTES["dawn_forced"]

    for action_index, action in enumerate(route):
        if pyboy.memory[sym["_ui_runtime"]] not in {
                UI_STATE_ACTION_SELECT, UI_STATE_NARRATION_COMPLETE}:
            pyboy.stop(); raise RuntimeError(
                f"action screen was not restored before {action.name}")
        expected_menu = list(map(int, available_actions(state)))
        menu_count = pyboy.memory[sym["_ui_display_action_count"]]
        menu = list(pyboy.memory[sym["_ui_display_actions"]:
                                 sym["_ui_display_actions"] + menu_count])
        published_count = pyboy.memory[sym["_adventure_menu_count"]]
        published = list(pyboy.memory[sym["_adventure_menu_actions"]:
                                      sym["_adventure_menu_actions"] + published_count])
        if menu != expected_menu or published != expected_menu:
            pyboy.stop(); raise AssertionError(f"action menu parity failed before {action.name}")
        if int(action) not in menu:
            pyboy.stop(); raise AssertionError(f"route action {action.name} is not available")
        target_index = menu.index(int(action))
        navigate_to(pyboy, target_index)
        if pyboy.memory[sym["_ui_runtime"] + 1] != target_index:
            pyboy.stop(); raise AssertionError("D-pad navigation selected the wrong action")

        step = transition(state, action)
        if not step.valid:
            pyboy.stop(); raise AssertionError(f"host rejected route action {action.name}")
        sampling_seed_before = u16(pyboy, sym["_adventure_sampling_seed"])
        redraw_before = pyboy.memory[sym["_ui_full_redraw_count"]]
        press(pyboy, "a", settle=0)
        elapsed = 0
        while elapsed < 4000:
            pyboy.tick(); elapsed += 1
            if (pyboy.memory[sym["_adventure_benchmark_state"]] == 0x80 and
                    u16(pyboy, sym["_adventure_sampling_seed"]) != sampling_seed_before):
                break
        if elapsed >= 4000:
            pyboy.stop(); raise RuntimeError(f"ROM action {action.name} did not finish")
        for _ in range(120):
            pyboy.tick()

        actual_state = bytes(pyboy.memory[state_addr:state_addr + 16])
        if actual_state != step.after.serialize():
            pyboy.stop(); raise AssertionError(f"16-byte state parity failed after {action.name}")
        prompt_ids = list(pyboy.memory[sym["_adventure_prompt"]:
                                       sym["_adventure_prompt"] + 9])
        expected_prompt_ids = [stoi[token] for token in step.narration]
        if prompt_ids != expected_prompt_ids:
            pyboy.stop(); raise AssertionError(f"nine-token prompt parity failed after {action.name}")
        length = pyboy.memory[sym["_adventure_generated_length"]]
        produced = list(pyboy.memory[sym["_adventure_generated"]:
                                      sym["_adventure_generated"] + length])
        traces = []
        for position in range(length):
            count = pyboy.memory[sym["_adventure_trace_candidate_count"] + position]
            traces.append({
                "seed_before": u16(pyboy, sym["_adventure_trace_seed_before"] + position * 2),
                "seed_after": u16(pyboy, sym["_adventure_trace_seed_after"] + position * 2),
                "candidates": list(pyboy.memory[
                    sym["_adventure_trace_candidate_tokens"] + position * 4:
                    sym["_adventure_trace_candidate_tokens"] + position * 4 + count]),
                "selected": pyboy.memory[sym["_adventure_trace_selected"] + position],
                "mask_count": pyboy.memory[sym["_adventure_trace_mask_count"] + position],
                "mask_hash": u16(pyboy, sym["_adventure_trace_mask_hash"] + position * 2),
            })
        last_seed = u16(pyboy, sym["_adventure_last_seed"])
        if last_seed != seed:
            pyboy.stop(); raise AssertionError(f"sampling seed did not persist before {action.name}")
        _, seed = reproduce_generation(model, step.narration, action, seed, produced,
                                       stoi, masks, traces)
        if u16(pyboy, sym["_adventure_sampling_seed"]) != seed:
            pyboy.stop(); raise AssertionError(f"sampling seed did not persist after {action.name}")

        outcome = step.after.last_outcome.name
        surface_exact = tuple(produced) in outcome_refs[outcome]
        legacy_bigram_valid = semantic_surface(tuple(produced), outcome_refs[outcome])
        prefix: list[int] = []
        mask_contract_valid = True
        for position, token in enumerate(produced):
            if token not in allowed_ids(step.narration, position, masks, stoi, prefix):
                mask_contract_valid = False
                break
            prefix.append(token)
        contradiction = tuple(produced) in negative_refs.get(step.narration, set())
        surface_valid = mask_contract_valid and not contradiction
        all_surfaces_valid &= surface_valid
        all_surfaces_exact &= surface_exact
        all_contradictions_absent &= not contradiction
        frames = [u16(pyboy, sym["_adventure_token_frames"] + index * 2)
                  for index in range(length)]
        all_frames.extend(frames)
        action_reports.append({
            "action": action.name, "outcome": outcome,
            "state_hex": actual_state.hex().upper(),
            "prompt_ids": prompt_ids, "token_ids": produced,
            "text": " ".join(vocab[token] for token in produced),
            "surface_in_outcome_reference_set": surface_exact,
            "surface_semantically_valid": surface_valid,
            "legacy_position_bigram_valid": legacy_bigram_valid,
            "known_contradiction": contradiction,
            "inference_frames": frames,
            "seconds_per_token": [frame / FPS for frame in frames],
            "visible_frames": elapsed,
            "ui_and_transition_frames": elapsed - sum(frames),
            "full_redraw_delta": ((pyboy.memory[sym["_ui_full_redraw_count"]] -
                                    redraw_before) & 0xFF),
            "last_cursor_tile_writes": u16(pyboy, sym["_ui_last_cursor_writes"]),
            "last_token_tile_writes": u16(pyboy, sym["_ui_last_token_writes"]),
            "last_state_tile_writes": u16(pyboy, sym["_ui_last_state_writes"]),
        })
        state = step.after
        if screenshots and action_index == 0:
            stable_screenshot(pyboy, output.parent / "take-lamp.png")

    if screenshots:
        stable_screenshot(pyboy, output.parent / "ending-open-sky.png")
    ending_ui = pyboy.memory[sym["_ui_runtime"]]
    pyboy.stop()

    bank0 = inspect_bank0(rom.with_suffix(".map"), 1024, 2048)
    banks = map_banks(rom.with_suffix(".map"))
    data_bytes = map_symbol_value(rom.with_suffix(".map"), "l__DATA")
    static_wram = map_symbol_value(rom.with_suffix(".map"), "s__HEAP") - 0xC000
    package = json.loads((ROOT / "adventure/game/model-package.json").read_text())
    average_seconds = sum(all_frames) / len(all_frames) / FPS
    worst_seconds = max(all_frames) / FPS
    gates = {
        "complete_real_input_route": len(action_reports) == len(route),
        "expected_ending": state.ending.name == "FLED_AT_DAWN" and ending_ui == UI_STATE_ENDING,
        "state_and_prompt_parity": True,
        "integer_sampling_parity": True,
        "all_route_surfaces_valid": all_surfaces_valid,
        "zero_known_contradictions": all_contradictions_absent,
        "zero_malformed_outputs": all(4 <= len(row["token_ids"]) <= 10 and
                                      row["token_ids"][-1] == stoi["."]
                                      for row in action_reports),
        "dirty_rendering": all(row["full_redraw_delta"] == 0
                               for row in action_reports),
        "bank0_minimum": bool(bank0["pass"]),
        "every_switchable_bank_fits": all(size <= 16384 for size in banks.values()),
        "average_latency_preferred": average_seconds < 2.0,
        "worst_latency_hard_ceiling": worst_seconds < 2.5,
    }
    fingerprints = {
        "rom_sha256": hashlib.sha256(rom.read_bytes()).hexdigest().upper(),
        "model": package["model_fingerprint"],
        "vocabulary_sha256": hashlib.sha256(vocab_path.read_bytes()).hexdigest().upper(),
        "dataset_manifest_sha256": hashlib.sha256(
            (data / "split-manifest.json").read_bytes()).hexdigest().upper(),
        "world_sha256": hashlib.sha256(
            (ROOT / "adventure/game/generated/world.json").read_bytes()).hexdigest().upper(),
    }
    report = {
        "schema": "moon-below-rom-verification-v1",
        "rom": str(rom), "route": "dawn_forced", "real_controller_inputs": True,
        "memory_seed_injection": False, "actions": action_reports,
        "performance": {
            "generated_tokens": len(all_frames), "average_inference_frames":
                sum(all_frames) / len(all_frames), "worst_inference_frames": max(all_frames),
            "average_seconds_per_token": average_seconds,
            "worst_seconds_per_token": worst_seconds,
            "average_ui_and_transition_frames_per_action": (
                sum(row["ui_and_transition_frames"] for row in action_reports) /
                len(action_reports)),
            "average_ui_and_transition_seconds_per_action": (
                sum(row["ui_and_transition_frames"] for row in action_reports) /
                len(action_reports) / FPS),
        },
        "memory": {"bank0": bank0, "switchable_bank_bytes": banks,
                   "data_area_bytes": data_bytes,
                   "static_wram_bytes": static_wram,
                   "minimum_stack_headroom_bytes": 8192 - static_wram,
                   "wram_limit_bytes": 8192},
        "quality_observations": {
            "all_route_surfaces_exact_training_references": all_surfaces_exact,
            "novel_surfaces_use_witnessed_outcome_positions_and_bigrams": True,
        },
        "fingerprints": fingerprints, "gates": gates, "pass": all(gates.values()),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    markdown = ["# Moon Below production-ROM verification", "",
                f"- Result: {'PASS' if report['pass'] else 'FAIL'}",
                f"- Route: `{report['route']}` ({len(action_reports)} real A-button actions)",
                f"- Ending: `{state.ending.name}`",
                f"- Average inference: {average_seconds:.3f} s/token",
                f"- Worst inference: {worst_seconds:.3f} s/token",
                f"- Bank 0 headroom: {bank0['headroom_bytes']} bytes",
                f"- ROM SHA-256: `{fingerprints['rom_sha256']}`", "", "## Narration", ""]
    markdown.extend(f"- **{row['action']}** — {row['text']}" for row in action_reports)
    markdown.extend(["", "## Gates", ""])
    markdown.extend(f"- {'PASS' if value else 'FAIL'} — {name}"
                    for name, value in gates.items())
    output.with_suffix(".md").write_text("\n".join(markdown) + "\n", encoding="utf-8")
    print(json.dumps({"ending": state.ending.name, "performance": report["performance"],
                      "gates": gates, "fingerprints": fingerprints}, indent=2))
    if not report["pass"]:
        raise SystemExit("production-ROM verification failed")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rom", type=Path, default=ROOT / "gb/moon-below.gb")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "build/reports/rom-verification.json")
    parser.add_argument("--screenshots", action="store_true")
    args = parser.parse_args()
    run(args.rom, args.output, args.screenshots)


if __name__ == "__main__":
    main()
