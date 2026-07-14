#!/usr/bin/env python3
"""Run curated Moon Below routes and emit deterministic balance evidence."""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
import sys
import hashlib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adventure.game.engine import Action, Ending, FlagA, Item, available_actions, reset_state, transition  # noqa: E402
from adventure.game.routes import ROUTES  # noqa: E402


def simulate(name, actions):
    state = reset_state()
    rooms = {state.room.name}
    outcomes = Counter()
    hides = 0
    wards = 0
    for action in actions:
        step = transition(state, action)
        if not step.valid:
            raise RuntimeError(f"{name}: invalid {action.name} in {state.room.name}")
        state = step.after
        rooms.add(state.room.name)
        outcomes[state.last_outcome.name] += 1
        hides += state.last_outcome.name == "HIDDEN"
        wards += state.last_outcome.name == "FEATHER_WARD"
    return {
        "route": name,
        "actions": len(actions),
        "turns": state.turn,
        "estimated_minutes_at_12s_per_action": round(len(actions) * 12 / 60, 1),
        "ending": state.ending.name,
        "rooms_visited": len(rooms),
        "room_ids": sorted(rooms),
        "corruption": state.corruption,
        "fuel": state.fuel,
        "lamp_on": state.lamp_on,
        "feather_intact": bool(state.inventory & Item.FEATHER),
        "rain_cleansed": bool(state.flags_a & FlagA.RAIN_CLEANSED),
        "hides": hides,
        "feather_wards": wards,
        "outcomes": dict(sorted(outcomes.items())),
    }


def canonical_state(state):
    payload = bytearray(state.serialize())
    payload[11] &= 1  # Only turn parity affects future truth.
    payload[12] = payload[13] = payload[15] = 0
    return bytes(payload)


def policy_simulation(episodes: int, guide_probability: float):
    rng = random.Random(0x4D4F4F4E)
    guides = [actions for name, actions in ROUTES.items() if not name.startswith("taken_")]
    ending_counts = Counter()
    outcome_counts = Counter()
    action_counts = Counter()
    room_counts = Counter()
    state_classes = set()
    transition_classes = set()
    prompt_classes = set()
    softlocks = 0
    action_budget_errors = 0
    total_actions = 0
    maximum_actions = 0

    for episode in range(episodes):
        guide = guides[episode % len(guides)]
        guide_index = 0
        state = reset_state(episode + 1)
        committed = 0
        for _ in range(100):
            state_classes.add(canonical_state(state))
            room_counts[state.room.name] += 1
            legal = available_actions(state)
            if state.ending != Ending.NONE:
                break
            if not legal:
                softlocks += 1
                break
            if not 3 <= len(legal) <= 6:
                action_budget_errors += 1

            planned = guide[guide_index] if guide_index < len(guide) else None
            if planned in legal and rng.random() < guide_probability:
                action = planned
                guide_index += 1
            else:
                weighted = []
                for candidate in legal:
                    weight = 1
                    if candidate == Action.HIDE:
                        weight = 7
                    elif candidate == planned:
                        weight = 5
                    elif candidate not in (Action.LOOK, Action.LISTEN, Action.WAIT, Action.TOGGLE_LAMP):
                        weight = 3
                    weighted.extend([candidate] * weight)
                action = rng.choice(weighted)
                if action == planned:
                    guide_index += 1
            step = transition(state, action)
            if not step.valid:
                raise AssertionError("policy selected an unavailable action")
            transition_classes.add((state.room.value, int(action), int(step.after.last_outcome)))
            prompt_classes.add(step.narration)
            action_counts[action.name] += 1
            outcome_counts[step.after.last_outcome.name] += 1
            state = step.after
            committed += 1
        total_actions += committed
        maximum_actions = max(maximum_actions, committed)
        ending_counts[state.ending.name] += 1

    return {
        "episodes": episodes,
        "guide_probability": guide_probability,
        "ending_distribution": dict(sorted(ending_counts.items())),
        "outcome_distribution": dict(sorted(outcome_counts.items())),
        "action_distribution": dict(sorted(action_counts.items())),
        "room_decisions": dict(sorted(room_counts.items())),
        "unique_reachable_state_classes": len(state_classes),
        "unique_transition_classes": len(transition_classes),
        "unique_narration_prompts": len(prompt_classes),
        "average_committed_actions": round(total_actions / episodes, 2),
        "maximum_committed_actions": maximum_actions,
        "nonterminal_softlocks": softlocks,
        "action_budget_errors": action_budget_errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "build" / "reports" / "simulation.json")
    parser.add_argument("--episodes", type=int, default=5000)
    args = parser.parse_args()
    rows = [simulate(name, actions) for name, actions in ROUTES.items()]
    endings = Counter(row["ending"] for row in rows)
    room_union = sorted({room for row in rows for room in row["room_ids"]})
    policies = policy_simulation(args.episodes, 0.99)
    exploration = policy_simulation(args.episodes, 0.82)
    report = {
        "schema": "moon-below-simulation-v1",
        "deterministic": True,
        "route_count": len(rows),
        "ending_coverage": dict(sorted(endings.items())),
        "rooms_covered": len(room_union),
        "room_ids": room_union,
        "policy_simulation": policies,
        "exploratory_simulation": exploration,
        "routes": rows,
    }
    fingerprint_source = json.dumps(report, sort_keys=True, separators=(",", ":")).encode("utf-8")
    report["report_sha256"] = hashlib.sha256(fingerprint_source).hexdigest().upper()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    csv_path = args.output.with_suffix(".csv")
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=[
        "route", "actions", "turns", "estimated_minutes_at_12s_per_action",
        "ending", "rooms_visited", "corruption", "fuel", "feather_intact", "hides", "feather_wards",
    ])
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row[key] for key in writer.fieldnames})
    csv_path.write_text(stream.getvalue(), encoding="utf-8", newline="")

    if (policies["nonterminal_softlocks"] or policies["action_budget_errors"] or
            exploration["nonterminal_softlocks"] or exploration["action_budget_errors"]):
        raise RuntimeError("policy simulation found a softlock or action-budget violation")
    print(
        f"Moon Below simulation PASS: routes={len(rows)} rooms={len(room_union)}/14 "
        f"endings={len(endings)} episodes={args.episodes} states={policies['unique_reachable_state_classes']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
