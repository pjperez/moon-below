#!/usr/bin/env python3
"""Create lossless public screenshots and composites from production-ROM captures."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "build/reports/screenshots"
RAW = ROOT / "screenshots/raw"
SCALED = ROOT / "screenshots/4x"
COMPOSITES = ROOT / "screenshots/composites"
ROM = ROOT / "gb/moon-below.gb"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def main() -> int:
    for directory in (RAW, SCALED, COMPOSITES):
        directory.mkdir(parents=True, exist_ok=True)
    screenshots = {}
    for source in sorted(SOURCE.glob("*.png")):
        image = Image.open(source).convert("RGB")
        if image.size != (160, 144):
            raise RuntimeError(f"{source.name} is {image.size}, expected raw DMG 160x144")
        raw = RAW / source.name
        shutil.copy2(source, raw)
        scaled = SCALED / source.name
        image.resize((640, 576), Image.Resampling.NEAREST).save(scaled, optimize=True)
        screenshots[source.name] = {"raw_sha256": sha256(raw), "scaled_sha256": sha256(scaled)}

    names = ["title.png", "gameplay.png", "proof-same-state-a.png"]
    panels = [Image.open(SCALED / name).convert("RGB") for name in names]
    strip = Image.new("RGB", (1960, 616), "#101818")
    for index, panel in enumerate(panels):
        strip.paste(panel, (10 + index * 650, 20))
    strip.save(COMPOSITES / "moon-below-showcase.png", optimize=True)

    hero = Image.new("RGB", (1280, 640), "#101818")
    title = Image.open(SCALED / "title.png").convert("RGB")
    hero.paste(title, (0, 32))
    draw = ImageDraw.Draw(hero)
    draw.text((690, 100), "MOON BELOW", fill="#d9f7c4", font=font(52))
    draw.text((690, 190), "A generative horror adventure", fill="white", font=font(30))
    draw.text((690, 235), "running locally on Game Boy.", fill="white", font=font(30))
    draw.text((690, 340), "No server. No API.", fill="#d9f7c4", font=font(28))
    draw.text((690, 382), "No runtime sentence table.", fill="#d9f7c4", font=font(28))
    draw.text((690, 500), "Game Boy-compatible ROM", fill="white", font=font(24))
    hero.save(COMPOSITES / "social-preview.png", optimize=True)

    metadata = {
        "schema": "moon-below-screenshot-provenance-v1",
        "rom": "gb/moon-below.gb",
        "rom_sha256": sha256(ROM),
        "emulator": "PyBoy 2.7.0, DMG mode, null window, sound disabled",
        "capture": "raw 160x144; 4x nearest-neighbour; no image filters",
        "screenshots": screenshots,
    }
    (ROOT / "screenshots/metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Moon Below media assets: PASS ({len(screenshots)} raw screenshots)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
