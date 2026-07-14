#!/usr/bin/env python3
"""Exercise the Moon Below title, intro, status, proof, and ending flow."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
candidate = Path(os.environ.get("PYBOY_PATH", str(Path(tempfile.gettempdir()) / "pyboy-codex")))
if candidate.exists():
    sys.path.insert(0, str(candidate))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from pyboy import PyBoy  # noqa: E402
from adventure.game.routes import ROUTES  # noqa: E402
from check_bank0 import inspect as inspect_bank0  # noqa: E402
from verify_rom import map_banks, map_symbol_value  # noqa: E402

UI_TITLE = 1
UI_INTRO_COMPLETE = 3
UI_ACTION_SELECT = 5
UI_NARRATION_COMPLETE = 7
UI_STATUS = 8
UI_PROOF = 9
UI_PROOF_TECH = 10
UI_ENDING = 11
UI_ENDING_COMPLETE = 12


def symbols(path: Path) -> dict[str, int]:
    result = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        match = re.match(r"DEF (_\w+) 0x([0-9A-Fa-f]+)", line)
        if match:
            result[match.group(1)] = int(match.group(2), 16)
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


def wait_generation(pyboy: PyBoy, sym: dict[str, int], seed_before: int,
                    limit: int = 7000) -> int:
    """Wait for a generation started by the preceding real button press."""
    for elapsed in range(limit):
        pyboy.tick()
        if (pyboy.memory[sym["_adventure_benchmark_state"]] == 0x80 and
                u16(pyboy, sym["_adventure_sampling_seed"]) != seed_before and
                pyboy.memory[sym["_adventure_generated_length"]] > 0):
            for _ in range(30):
                pyboy.tick()
            return elapsed
    raise RuntimeError("generation did not reach the ROM completion marker")


def wait_state(pyboy: PyBoy, address: int, wanted: set[int], limit: int = 7000) -> int:
    for elapsed in range(limit):
        pyboy.tick()
        if pyboy.memory[address] in wanted:
            # Screen transitions may publish their state before the conservative
            # four-tiles-per-VBlank flush returns to the input loop.
            for _ in range(120):
                pyboy.tick()
            return elapsed
    raise RuntimeError(f"UI did not reach {sorted(wanted)}; current={pyboy.memory[address]}")


def screenshot(pyboy: PyBoy, path: Path) -> None:
    # Hold a completed page for two real-time seconds. This catches delayed or
    # unstable tile-map updates instead of preserving a transient LCD scan.
    for _ in range(120):
        pyboy.tick()
    path.parent.mkdir(parents=True, exist_ok=True)
    pyboy.screen.image.save(path)


def generated(pyboy: PyBoy, sym: dict[str, int], vocab: list[str]) -> dict:
    length = pyboy.memory[sym["_adventure_generated_length"]]
    ids = list(pyboy.memory[sym["_adventure_generated"]:
                            sym["_adventure_generated"] + length])
    return {"token_ids": ids, "tokens": [vocab[token] for token in ids],
            "text": " ".join(vocab[token] for token in ids)}


def audit_screenshots(screen_dir: Path) -> dict:
    required = [
        "title.png", "intro-1.png", "intro-2.png", "intro-3.png", "intro-4.png",
        "gameplay.png", "status.png", "proof-same-state-a.png",
        "proof-same-state-b.png", "proof-changed-state.png",
        "proof-token-data.png", "ending-1.png", "ending-2.png", "ending-3.png",
    ]
    images = {name: Image.open(screen_dir / name).convert("1") for name in required}
    black_pixels = {name: image.histogram()[0] for name, image in images.items()}
    first = images["proof-same-state-a.png"]
    second = images["proof-same-state-b.png"]
    fixed_boxes = [(0, 8, 160, 40), (0, 112, 160, 144)]
    proof_chrome_stable = all(
        first.crop(box).tobytes() == second.crop(box).tobytes()
        for box in fixed_boxes
    )
    proof_narration_varies = (
        first.crop((0, 40, 160, 104)).tobytes() !=
        second.crop((0, 40, 160, 104)).tobytes()
    )
    all_nonblank = all(value >= 500 for value in black_pixels.values())
    return {
        "black_pixels": black_pixels,
        "all_nonblank": all_nonblank,
        "proof_fixed_chrome_stable": proof_chrome_stable,
        "proof_narration_visibly_varies": proof_narration_varies,
        "pass": all_nonblank and proof_chrome_stable and proof_narration_varies,
    }


def navigate_to(pyboy: PyBoy, index: int) -> None:
    for _ in range(index // 2):
        press(pyboy, "down")
    if index & 1:
        press(pyboy, "right")


def run(rom: Path, output: Path, capture: bool) -> dict:
    sym = symbols(rom.with_suffix(".noi"))
    required = {
        "_ui_runtime", "_ui_full_redraw_count", "_ui_last_cursor_writes",
        "_ui_display_action_count", "_ui_display_actions", "_adventure_prompt",
        "_adventure_generated", "_adventure_generated_length", "_adventure_benchmark_state",
        "_adventure_token_frames", "_adventure_render_frames", "_adventure_state",
        "_adventure_sampling_seed",
    }
    missing = sorted(required - sym.keys())
    if missing:
        raise RuntimeError(f"ROM is missing required UI symbols: {missing}")
    vocab = json.loads((ROOT / "adventure/game/data/vocab.json").read_text(encoding="utf-8"))["tokens"]
    screens = output.parent / "screenshots"
    ui_addr = sym["_ui_runtime"]
    pyboy = PyBoy(str(rom), window="null", sound_emulated=False)
    report: dict = {"title": {}, "intro": [], "proof": {}, "route": [], "ending": []}
    try:
        wait_state(pyboy, ui_addr, {UI_TITLE}, 900)
        if capture: screenshot(pyboy, screens / "title.png")
        report["title"] = {"state": pyboy.memory[ui_addr], "no_inference": pyboy.memory[sym["_adventure_generated_length"]] == 0}

        press(pyboy, "start", 0)
        for segment in range(4):
            wait_state(pyboy, ui_addr, {UI_INTRO_COMPLETE})
            item = generated(pyboy, sym, vocab)
            item["prompt_ids"] = list(pyboy.memory[sym["_adventure_prompt"]:
                                                   sym["_adventure_prompt"] + 9])
            report["intro"].append(item)
            if capture: screenshot(pyboy, screens / f"intro-{segment + 1}.png")
            if segment < 3:
                press(pyboy, "a", 0)
        press(pyboy, "a", 0)
        wait_state(pyboy, ui_addr, {UI_ACTION_SELECT})
        if capture: screenshot(pyboy, screens / "gameplay.png")

        redraw_before = pyboy.memory[sym["_ui_full_redraw_count"]]
        press(pyboy, "right")
        cursor_writes = int.from_bytes(bytes(pyboy.memory[sym["_ui_last_cursor_writes"]:
                                                        sym["_ui_last_cursor_writes"] + 2]), "little")
        redraw_after = pyboy.memory[sym["_ui_full_redraw_count"]]
        press(pyboy, "left")
        report["cursor"] = {"tile_writes": cursor_writes,
                            "full_redraw_delta": (redraw_after - redraw_before) & 0xFF}

        press(pyboy, "select", 0)
        wait_state(pyboy, ui_addr, {UI_STATUS})
        if capture: screenshot(pyboy, screens / "status.png")
        report["status"] = {"state": pyboy.memory[ui_addr]}
        press(pyboy, "b", 0)
        wait_state(pyboy, ui_addr, {UI_ACTION_SELECT})

        seed_before = u16(pyboy, sym["_adventure_sampling_seed"])
        press(pyboy, "start", 0)
        wait_generation(pyboy, sym, seed_before)
        wait_state(pyboy, ui_addr, {UI_PROOF})
        first = generated(pyboy, sym, vocab)
        if capture: screenshot(pyboy, screens / "proof-same-state-a.png")
        variants = [first]
        for attempt in range(8):
            seed_before = u16(pyboy, sym["_adventure_sampling_seed"])
            press(pyboy, "a", 0)
            wait_generation(pyboy, sym, seed_before)
            wait_state(pyboy, ui_addr, {UI_PROOF})
            value = generated(pyboy, sym, vocab)
            variants.append(value)
            if value["token_ids"] != first["token_ids"]:
                break
        if capture: screenshot(pyboy, screens / "proof-same-state-b.png")
        seed_before = u16(pyboy, sym["_adventure_sampling_seed"])
        press(pyboy, "select", 0)
        wait_generation(pyboy, sym, seed_before)
        wait_state(pyboy, ui_addr, {UI_PROOF})
        changed = generated(pyboy, sym, vocab)
        if capture: screenshot(pyboy, screens / "proof-changed-state.png")
        press(pyboy, "start", 0)
        wait_state(pyboy, ui_addr, {UI_PROOF_TECH})
        if capture: screenshot(pyboy, screens / "proof-token-data.png")
        report["proof"] = {
            "same_state_outputs": variants,
            "same_state_varies": len({tuple(value["token_ids"]) for value in variants}) > 1,
            "changed_state_output": changed,
            "changed_state_differs": changed["token_ids"] != variants[-1]["token_ids"],
            "technical_prompt_ids": list(pyboy.memory[sym["_adventure_prompt"]:
                                                       sym["_adventure_prompt"] + 9]),
        }
        press(pyboy, "b", 0)
        wait_state(pyboy, ui_addr, {UI_ACTION_SELECT})

        # Return to title and start from a pristine state for a complete ending route.
        press(pyboy, "b", 0)
        wait_state(pyboy, ui_addr, {UI_TITLE})
        press(pyboy, "start", 0)
        for segment in range(4):
            wait_state(pyboy, ui_addr, {UI_INTRO_COMPLETE})
            press(pyboy, "a", 0)
        wait_state(pyboy, ui_addr, {UI_ACTION_SELECT})

        all_token_frames = []
        all_render_frames = []
        for action in ROUTES["dawn_forced"]:
            count = pyboy.memory[sym["_ui_display_action_count"]]
            menu = list(pyboy.memory[sym["_ui_display_actions"]:
                                     sym["_ui_display_actions"] + count])
            if int(action) not in menu:
                raise AssertionError(f"route action {action.name} absent from {menu}")
            navigate_to(pyboy, menu.index(int(action)))
            seed_before = u16(pyboy, sym["_adventure_sampling_seed"])
            press(pyboy, "a", 0)
            wait_generation(pyboy, sym, seed_before)
            wait_state(pyboy, ui_addr, {UI_NARRATION_COMPLETE, UI_ENDING})
            value = generated(pyboy, sym, vocab)
            length = len(value["token_ids"])
            token_frames = [int.from_bytes(bytes(pyboy.memory[sym["_adventure_token_frames"] + i * 2:
                                                              sym["_adventure_token_frames"] + i * 2 + 2]), "little")
                            for i in range(length)]
            render_frames = [int.from_bytes(bytes(pyboy.memory[sym["_adventure_render_frames"] + i * 2:
                                                               sym["_adventure_render_frames"] + i * 2 + 2]), "little")
                             for i in range(length)]
            all_token_frames.extend(token_frames); all_render_frames.extend(render_frames)
            report["route"].append({"action": action.name, "narration": value,
                                    "token_frames": token_frames, "render_frames": render_frames})

        if pyboy.memory[ui_addr] != UI_ENDING:
            raise AssertionError("dawn route did not reach ending segment 1")
        report["ending"].append(generated(pyboy, sym, vocab))
        if capture: screenshot(pyboy, screens / "ending-1.png")
        seed_before = u16(pyboy, sym["_adventure_sampling_seed"])
        press(pyboy, "a", 0); wait_generation(pyboy, sym, seed_before)
        wait_state(pyboy, ui_addr, {UI_ENDING})
        report["ending"].append(generated(pyboy, sym, vocab))
        if capture: screenshot(pyboy, screens / "ending-2.png")
        seed_before = u16(pyboy, sym["_adventure_sampling_seed"])
        press(pyboy, "a", 0); wait_generation(pyboy, sym, seed_before)
        wait_state(pyboy, ui_addr, {UI_ENDING_COMPLETE})
        report["ending"].append(generated(pyboy, sym, vocab))
        if capture: screenshot(pyboy, screens / "ending-3.png")
        report["timing"] = {
            "tokens": len(all_token_frames),
            "average_inference_frames": sum(all_token_frames) / len(all_token_frames),
            "worst_inference_frames": max(all_token_frames),
            "average_render_frames": sum(all_render_frames) / len(all_render_frames),
        }
    finally:
        pyboy.stop()

    rom_bytes = rom.read_bytes()
    bank0 = inspect_bank0(rom.with_suffix(".map"), 1024, 2048)
    banks = map_banks(rom.with_suffix(".map"))
    report.update({
        "schema": "moon-below-ui-verification-v1",
        "rom": str(rom),
        "rom_sha256": hashlib.sha256(rom_bytes).hexdigest().upper(),
        "rom_bytes": len(rom_bytes),
        "bank0": bank0,
        "banks": banks,
        "static_wram_bytes": map_symbol_value(rom.with_suffix(".map"), "s__HEAP") - 0xC000,
    })
    report["screenshot_audit"] = audit_screenshots(screens) if capture else {
        "captured": False, "pass": True,
    }
    report["gates"] = {
        "title": report["title"]["state"] == UI_TITLE and report["title"]["no_inference"],
        "four_generated_intro_segments": len(report["intro"]) == 4 and all(item["token_ids"] for item in report["intro"]),
        "status_screen": report["status"]["state"] == UI_STATUS,
        "cursor_dirty_only": report["cursor"]["full_redraw_delta"] == 0 and report["cursor"]["tile_writes"] <= 2,
        "proof_same_state_variation": report["proof"]["same_state_varies"],
        "proof_changed_state": report["proof"]["changed_state_differs"],
        "three_generated_ending_segments": len(report["ending"]) == 3 and len({tuple(item["token_ids"]) for item in report["ending"]}) == 3,
        "screenshot_integrity": report["screenshot_audit"]["pass"],
        "bank0": bank0["pass"],
        "static_wram": report["static_wram_bytes"] < 5000,
    }
    report["pass"] = all(report["gates"].values())
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pass": report["pass"], "gates": report["gates"],
                      "rom_sha256": report["rom_sha256"], "timing": report["timing"]}, indent=2))
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rom", type=Path, default=ROOT / "gb/moon-below.gb")
    parser.add_argument("--output", type=Path, default=ROOT / "build/reports/ui-verification.json")
    parser.add_argument("--screenshots", action="store_true")
    args = parser.parse_args()
    report = run(args.rom, args.output, args.screenshots)
    if not report["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
