#!/usr/bin/env python3
"""Record a short, honest GIF directly from the production Moon Below ROM."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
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
from verify_ui import (  # noqa: E402
    UI_ACTION_SELECT, UI_ENDING, UI_ENDING_COMPLETE, UI_INTRO_COMPLETE,
    UI_NARRATION_COMPLETE, UI_PROOF, navigate_to, press, symbols, u16,
    wait_generation, wait_state,
)

ROM = ROOT / "gb/moon-below.gb"
OUT = ROOT / "media/moon-below-demo.gif"
FPS = 6
TICKS_PER_CAPTURE = 10


def main() -> int:
    sym = symbols(ROM.with_suffix(".noi"))
    ui = sym["_ui_runtime"]
    frames: list[Image.Image] = []
    pyboy = PyBoy(str(ROM), window="null", sound_emulated=False)

    def add_frame() -> None:
        frames.append(pyboy.screen.image.convert("RGB").resize(
            (320, 288), Image.Resampling.NEAREST))

    def record_ticks(count: int) -> None:
        for tick in range(count):
            pyboy.tick()
            if tick % TICKS_PER_CAPTURE == 0:
                add_frame()

    def record_until(predicate, limit: int) -> None:
        for tick in range(limit):
            pyboy.tick()
            if tick % TICKS_PER_CAPTURE == 0:
                add_frame()
            if predicate():
                record_ticks(60)
                return
        raise RuntimeError("demo capture timed out")

    try:
        wait_state(pyboy, ui, {1}, 900)
        record_ticks(60)

        press(pyboy, "start", 0)
        record_until(lambda: pyboy.memory[ui] == UI_INTRO_COMPLETE, 7000)

        for _ in range(3):
            press(pyboy, "a", 0)
            wait_state(pyboy, ui, {UI_INTRO_COMPLETE})
        press(pyboy, "a", 0)
        wait_state(pyboy, ui, {UI_ACTION_SELECT})
        record_ticks(90)

        seed = u16(pyboy, sym["_adventure_sampling_seed"])
        press(pyboy, "start", 0)
        wait_generation(pyboy, sym, seed)
        wait_state(pyboy, ui, {UI_PROOF})
        record_ticks(90)

        seed = u16(pyboy, sym["_adventure_sampling_seed"])
        press(pyboy, "a", 0)
        wait_generation(pyboy, sym, seed)
        wait_state(pyboy, ui, {UI_PROOF})
        record_ticks(90)

        seed = u16(pyboy, sym["_adventure_sampling_seed"])
        press(pyboy, "select", 0)
        wait_generation(pyboy, sym, seed)
        wait_state(pyboy, ui, {UI_PROOF})
        record_ticks(90)

        press(pyboy, "b", 0)
        wait_state(pyboy, ui, {UI_ACTION_SELECT})
        for action in ROUTES["dawn_forced"]:
            count = pyboy.memory[sym["_ui_display_action_count"]]
            menu = list(pyboy.memory[sym["_ui_display_actions"]:
                                     sym["_ui_display_actions"] + count])
            navigate_to(pyboy, menu.index(int(action)))
            seed = u16(pyboy, sym["_adventure_sampling_seed"])
            press(pyboy, "a", 0)
            wait_generation(pyboy, sym, seed)
            wait_state(pyboy, ui, {UI_NARRATION_COMPLETE, UI_ENDING})

        seed = u16(pyboy, sym["_adventure_sampling_seed"])
        press(pyboy, "a", 0)
        wait_generation(pyboy, sym, seed)
        wait_state(pyboy, ui, {UI_ENDING})

        seed = u16(pyboy, sym["_adventure_sampling_seed"])
        press(pyboy, "a", 0)
        record_until(
            lambda: (pyboy.memory[ui] == UI_ENDING_COMPLETE and
                     u16(pyboy, sym["_adventure_sampling_seed"]) != seed),
            7000,
        )
        record_ticks(90)
    finally:
        pyboy.stop()

    if not frames:
        raise RuntimeError("demo capture produced no frames")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(OUT, save_all=True, append_images=frames[1:], optimize=True,
                   duration=round(1000 / FPS), loop=0, disposal=2)
    rom_hash = hashlib.sha256(ROM.read_bytes()).hexdigest().upper()
    metadata = {
        "schema": "moon-below-demo-provenance-v1",
        "file": OUT.relative_to(ROOT).as_posix(),
        "rom_sha256": rom_hash,
        "emulator": "PyBoy 2.7.0, DMG mode",
        "frames": len(frames),
        "fps": FPS,
        "duration_seconds": len(frames) / FPS,
        "processing": "2x nearest-neighbour only; no interpolation; all game frames from the ROM",
    }
    (ROOT / "media/demo-metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(metadata, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
