#!/usr/bin/env python3
"""Regenerate every committed Moon Below artifact derived from source data."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
MODEL = "adventure/game/experiments/d24-f32-v232/model_quant.json"
VOCAB = "adventure/game/data/vocab.json"
DATA = "adventure/game/data"

GENERATED = [
    "gb/src/moon_world_generated.c", "gb/src/moon_world_generated.h",
    "gb/src/model_weights.c", "gb/src/model_weights.h", "gb/src/model_storage.c",
    "gb/src/vocab.c", "gb/src/vocab.h", "gb/src/adventure_compute.c",
    "gb/src/adventure_compute.h", "gb/src/adventure_prefix_cache.c",
    "gb/src/adventure_prefix_cache.h", "gb/src/moon_masks.c", "gb/src/moon_masks.h",
    "native/model_weights.c", "native/model_weights.h", "native/model_storage.c",
    "native/vocab.c", "native/vocab.h",
]


def call(*arguments: str) -> None:
    command = [PYTHON, *arguments]
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def clean_generated() -> None:
    for relative in GENERATED:
        path = ROOT / relative
        if path.exists():
            path.unlink()
    for path in (ROOT / "gb/src").glob("model_bank_*.c"):
        path.unlink()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clean", action="store_true",
                        help="delete generated C artifacts before rebuilding them")
    args = parser.parse_args()
    if args.clean:
        clean_generated()
    call("tools/generate_world.py")
    call("tools/generate_golden.py")
    call("adventure/game/generate_dataset.py")
    call("adventure/game/validate_dataset.py")
    call("tools/model_package.py", "--model", MODEL,
         "--package", "adventure/game/model-package.json",
         "--range-json", "build/reports/range-analysis.json",
         "--range-md", "build/reports/range-analysis.md",
         "--vocab", VOCAB, "--validation", f"{DATA}/validation.jsonl",
         "--dataset-manifest", f"{DATA}/dataset-card.json")
    call("adventure/export_adventure.py", "--model", MODEL, "--vocab", VOCAB,
         "--validation", f"{DATA}/validation.jsonl", "--report-dir", "build/reports")
    call("adventure/generate_compute_layout.py", "--model", MODEL)
    call("adventure/generate_prefix_cache.py", "--model", MODEL,
         "--vocab", VOCAB, "--data", DATA, "--cached-slots", "8", "--bank", "7")
    call("adventure/game/generate_masks.py", "--data", DATA)
    print("Moon Below release inputs: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
