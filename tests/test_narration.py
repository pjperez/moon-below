#!/usr/bin/env python3
"""Dataset and controlled-contradiction verification."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adventure.game.validate_dataset import validate  # noqa: E402


def main() -> int:
    report = validate(ROOT / "adventure" / "game" / "data")
    assert report["valid_records"] == 15_000
    assert report["contradictions_rejected"] == 3_000
    assert report["vocabulary_size"] <= 232
    assert report["route_holdouts"] >= 12
    print("test_narration: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
