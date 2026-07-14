#!/usr/bin/env python3
"""Locked-design and generated-table tests for Moon Below."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adventure.game.engine import PATROL, ROOM_TO_THREAT, THREAT_DISTANCE, THREAT_NEXT_HOP  # noqa: E402
from tools.generate_world import DesignError, validate_and_pack  # noqa: E402


def main() -> int:
    source = json.loads((ROOT / "adventure" / "world.json").read_text(encoding="utf-8"))
    packed = validate_and_pack(source)
    assert len(packed["room_ids"]) == 14
    assert len(packed["ending_ids"]) == 6
    assert tuple(packed["room_to_threat"]) == ROOM_TO_THREAT
    assert tuple(packed["patrol_cycle"]) == PATROL
    assert tuple(tuple(row) for row in packed["threat_distance"]) == THREAT_DISTANCE
    assert tuple(tuple(row) for row in packed["threat_next_hop"]) == THREAT_NEXT_HOP

    generated = json.loads((ROOT / "adventure" / "game" / "generated" / "world.json").read_text(encoding="utf-8"))
    assert generated == packed, "generated world tables are stale"

    broken = copy.deepcopy(source)
    broken["rooms"][0]["connections"][0]["to"] = "missing_room"
    try:
        validate_and_pack(broken)
    except DesignError:
        pass
    else:
        raise AssertionError("dangling room reference was accepted")

    broken = copy.deepcopy(source)
    broken["rooms"][1]["connections"] = [
        edge for edge in broken["rooms"][1]["connections"] if edge["to"] != "flooded_cellar"
    ]
    try:
        validate_and_pack(broken)
    except DesignError:
        pass
    else:
        raise AssertionError("non-reciprocal room edge was accepted")

    print("test_world: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
