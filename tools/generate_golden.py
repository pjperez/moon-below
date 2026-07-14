#!/usr/bin/env python3
"""Emit deterministic Moon Below encoder vectors and transition version."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adventure.game.engine import reset_state, transition  # noqa: E402
from adventure.game.routes import ROUTES  # noqa: E402


def sha_files(paths):
    digest = hashlib.sha256()
    for path in paths:
        payload = path.read_bytes()
        digest.update(path.relative_to(ROOT).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(payload)
        digest.update(b"\0")
    return digest.hexdigest().upper()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "adventure" / "game" / "generated" / "encoder-golden.json")
    args = parser.parse_args()
    version_files = [
        ROOT / "adventure" / "world.json",
        ROOT / "adventure" / "game" / "engine.py",
        ROOT / "gb" / "src" / "moon_engine.c",
    ]
    vectors = []
    seen = set()
    for route_name, actions in ROUTES.items():
        state = reset_state()
        for index, action in enumerate(actions):
            step = transition(state, action)
            key = (step.after.serialize(), int(action))
            if key not in seen:
                seen.add(key)
                vectors.append({
                    "route": route_name,
                    "index": index,
                    "state_hex": step.after.serialize().hex().upper(),
                    "action": action.name,
                    "action_id": int(action),
                    "prompt": list(step.narration),
                })
            state = step.after
    report = {
        "schema": "moon-below-encoder-golden-v1",
        "world_transition_version": sha_files(version_files),
        "slot_count": 9,
        "vector_count": len(vectors),
        "vectors": vectors,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Moon Below encoder golden PASS: vectors={len(vectors)} version={report['world_transition_version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
