#!/usr/bin/env python3
"""Generate the 18K-record Moon Below narration and contradiction corpus."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from adventure.game.engine import (  # noqa: E402
    Action, Ending, MoonState, ROOM_IDS, available_actions, reset_state, transition,
)
from adventure.game.routes import ROUTES, ROUTE_HOLDOUTS  # noqa: E402


HERE = Path(__file__).resolve().parent
AUTHORING = HERE / "paraphrases-controlled.json"
DEFAULT_OUT = HERE / "data"
VALID_TARGET = 15_000
CONTRADICTION_TARGET = 3_000
SEGMENT_TARGET = 600
NORMAL_TARGET = VALID_TARGET - SEGMENT_TARGET
CASE_TARGET = NORMAL_TARGET // 3

ROOM_WORD = {
    "FLOODED_CELLAR": "cellar", "PUMP_GALLERY": "pump", "OSSUARY": "bones",
    "SERVICE_STAIR": "stair", "WEST_HALL": "hall", "STAR_ARCHIVE": "archive",
    "LENS_WORKSHOP": "glass", "RELIQUARY": "shrine", "RAIN_COURT": "court",
    "CLOCKWORK_CHAMBER": "gears", "OWL_ROOST": "roost",
    "OBSERVATORY_DOME": "dome", "MOON_SHAFT": "shaft", "MOON_GATE": "gate",
}
ITEM_WORD = {
    "NONE": "shadow", "LAMP": "lamp", "OIL": "oil", "CRANK": "crank",
    "KEY": "key", "FORK": "fork", "MIRROR": "mirror", "PRISM": "prism",
    "FEATHER": "feather",
}
LOCAL_WORD = {
    "NONE": "shadow", "WATER_HIGH": "water", "WATER_DRAINED": "water",
    "PUMP_IDLE": "pump", "PUMP_PRIMED": "pump", "PUMP_DRAINED": "pump",
    "BONE_BELL": "bell", "BELL_SPENT": "bell", "SILVER_OPEN": "door",
    "STAR_CHART": "chart", "CHART_READ": "chart", "GLASS_TOOLS": "glass",
    "BREAK_RUNE": "rune", "VEIN_OPEN": "shaft", "MOON_RAIN": "rain",
    "RAIN_SPENT": "rain", "GEARS_IDLE": "gears", "GEARS_PRIMED": "gears",
    "GEARS_MOVING": "gears", "VESPER_UNMET": "owl", "VESPER_WARY": "owl",
    "VESPER_ALLIED": "owl", "VESPER_FLED": "shadow", "ORRERY_IDLE": "gears",
    "ORRERY_OPEN": "shaft", "ORRERY_TRUE": "lens", "WARDEN_CHAINS": "chain",
    "MOON_GATE": "gate",
}

CONTROLLED_VISIBLE = set("""
. a the you your in into through under above below beyond near from with without and but as
is are remains only no not still one three true cellar pump stair hall archive glass bones
shrine rain court roost dome shaft gate room door lamp brass oil flame crank key fork mirror
prism feather chart bell chain lens rune water drain gears iron silver owl wing hand note sound
cold dark pale blue black wet old empty soft low high deep thin moon morning shadow light silence
eclipse dead gone step steps hunts follows returns warden breath claws hidden take carry open opens
close closes turn turns bind break breaks wait leave answers refuses escapes ends wakes stains clears
falls rises moves
""".split())
CONTROLLED_VISIBLE.update({"answer", "before", "observatory", "or", "wake"})

# These prompts are narrative contracts rather than world transitions.  They
# reserve only four additional structured tokens: ending segment purpose is
# expressed with the existing mood slot, while the ending identity remains in
# the outcome slot.  Every generated segment still obeys 9 prompt + <=10
# visible + EOS = CTX20.
INTRO_SEGMENTS = {
    "INTRO_PLACE": {
        "prompt": [
            "ROOM_OBSERVATORY_DOME", "LIGHT_AMBIENT", "THREAT_STILL",
            "CONDITION_CLEAR", "ITEM_NONE", "LOCAL_ORRERY_IDLE",
            "ACTION_LOOK", "OUTCOME_INTRO_PLACE", "MOOD_DISCOVERY",
        ],
        "narrations": [
            "the eclipse rises above the old observatory .",
            "the old observatory remains under the eclipse .",
            "above the observatory the black eclipse remains .",
        ],
    },
    "INTRO_WAKE": {
        "prompt": [
            "ROOM_FLOODED_CELLAR", "LIGHT_DARK", "THREAT_STILL",
            "CONDITION_CLEAR", "ITEM_LAMP", "LOCAL_WATER_HIGH",
            "ACTION_LOOK", "OUTCOME_INTRO_WAKE", "MOOD_WATCHFUL",
        ],
        "narrations": [
            "you wake below the observatory with a cold lamp .",
            "under the observatory you wake near dark water .",
            "you wake under the dome with your lamp cold .",
        ],
    },
    "INTRO_THREAT": {
        "prompt": [
            "ROOM_MOON_SHAFT", "LIGHT_DARK", "THREAT_NEAR",
            "CONDITION_CLEAR", "ITEM_NONE", "LOCAL_WARDEN_CHAINS",
            "ACTION_LISTEN", "OUTCOME_INTRO_THREAT", "MOOD_DREAD",
        ],
        "narrations": [
            "the warden follows your sound under the observatory .",
            "the warden moves near with an iron chain .".replace("an ", ""),
            "the warden wakes under your breath in the shaft .",
        ],
    },
    "INTRO_GOAL": {
        "prompt": [
            "ROOM_MOON_GATE", "LIGHT_AMBIENT", "THREAT_STILL",
            "CONDITION_CLEAR", "ITEM_KEY", "LOCAL_MOON_GATE",
            "ACTION_TOUCH", "OUTCOME_INTRO_GOAL", "MOOD_IRREVERSIBLE",
        ],
        "narrations": [
            "before morning open or bind moon gate .",
            "before morning you open or bind moon gate .",
            "under eclipse open or bind moon gate .",
        ],
    },
}

ENDING_SEGMENTS = {
    "ENDING_FLED": [
        ["you leave the moon gate before morning .",
         "before morning you leave the warden below .",
         "you leave the old gate under the eclipse ."],
        ["the warden remains with the chain below .",
         "the warden remains with old iron below .",
         "the warden remains under the moon gate ."],
        ["the eclipse falls as morning rises .",
         "pale morning stains the observatory dome .",
         "morning rises above the old observatory ."],
    ],
    "ENDING_BIND": [
        ["you bind the warden under the moon gate .",
         "the moon gate closes near the warden .",
         "the gate closes above the warden ."],
        ["the iron chain closes under your hand .",
         "the warden remains under the old gate .",
         "cold iron binds the warden below ."],
        ["morning rises above the old observatory .",
         "pale light returns above the moon gate .",
         "the eclipse falls beyond the observatory ."],
    ],
    "ENDING_TURN": [
        ["you turn the moon gate under black light .",
         "black light opens the moon gate .",
         "the moon gate turns under black light ."],
        ["the old chain falls below the warden .",
         "the warden rises as the moon chain falls .",
         "iron falls as black light returns ."],
        ["black eclipse opens above the observatory .",
         "the moon rises beyond the open gate .",
         "dark morning stains the observatory ."],
    ],
    "ENDING_SEVER": [
        ["you break the silver chain under the gate .",
         "silver light breaks the living chain .",
         "the moon chain breaks under your hand ."],
        ["the warden rises under the silver light .",
         "the warden rises under the pale light .",
         "the warden rises under the cold light ."],
        ["morning returns above the empty observatory .",
         "an empty moon rises above the gate .".replace("an ", ""),
         "pale morning opens beyond the observatory ."],
    ],
    "ENDING_CLAIM": [
        ["you are the moon warden .",
         "the chain closes near your hand .",
         "you take the warden chain below ."],
        ["the moon gate closes under your hand .",
         "iron follows every step below .".replace("every", "your"),
         "the old warden leaves the chain ."],
        ["your shadow remains below the old observatory .",
         "black light stains the observatory dome .",
         "the eclipse waits above your gate ."],
    ],
    "CAPTURED": [
        ["the warden closes the chain near your hand .",
         "iron closes near your steps under the gate .",
         "the warden takes your lamp into shadow ."],
        ["your lamp falls and the moon gate opens .",
         "cold iron follows you under the gate .",
         "the warden takes your breath under the chain ."],
        ["your shadow remains under the observatory .",
         "dark steps move below the moon gate .",
         "the eclipse remains above an empty dome .".replace("an ", ""),
        ],
    ],
}

NORMALIZE = {
    "air": "breath", "align": "true", "another": "one", "answer": "answer",
    "around": "near", "aside": "beyond", "away": "beyond", "back": "beyond",
    "become": "are", "behind": "beyond", "bone": "bones", "breaths": "breath",
    "bright": "pale", "broken": "breaks", "calls": "wakes", "cannot": "not",
    "careful": "soft", "carries": "carry", "chains": "chain", "clear": "clears",
    "closed": "close", "coming": "near", "cracks": "breaks", "cross": "moves",
    "crosses": "moves", "dawn": "morning", "distant": "beyond", "drink": "takes",
    "dry": "empty", "enter": "moves", "enters": "moves", "escape": "escapes",
    "eyes": "light", "fades": "falls", "fails": "refuses", "far": "beyond",
    "feet": "steps", "fill": "moves", "fills": "moves", "final": "one",
    "finds": "follows", "fix": "turn", "fixed": "still", "flooded": "wet",
    "force": "break", "fresh": "pale", "gain": "take", "hears": "answers",
    "holds": "remains", "inside": "in", "joins": "turns", "keeps": "remains",
    "last": "one", "learn": "wakes", "leaves": "leave", "lifts": "clears",
    "lines": "chart", "living": "old", "loudly": "sound", "machine": "gears",
    "mark": "rune", "marks": "rune", "may": "is", "nameless": "old",
    "narrow": "thin", "new": "pale", "next": "near", "nothing": "no",
    "now": "still", "of": "from", "on": "in", "order": "true",
    "orrery": "gears", "parts": "breaks", "pass": "moves", "passes": "moves",
    "path": "room", "pour": "moves", "pulls": "moves", "pushes": "moves",
    "quiet": "soft", "reach": "near", "reaches": "near", "read": "chart",
    "refuse": "refuses", "remain": "remains", "rest": "remains", "rests": "remains",
    "return": "returns", "reveals": "wakes", "saves": "clears", "scars": "stains",
    "search": "follows", "sees": "follows", "settles": "remains", "shines": "wakes",
    "silver": "silver", "sky": "eclipse", "sluice": "drain", "small": "thin",
    "softly": "soft", "stain": "stains", "stained": "stains", "stars": "light",
    "stays": "remains", "steady": "still", "study": "follows", "take": "take",
    "takes": "take", "teach": "wakes", "teaches": "wakes", "trust": "follows",
    "trusts": "follows", "unknown": "old", "unlit": "dark", "unseen": "hidden",
    "vanish": "gone", "vein": "shaft", "vesper": "owl", "waiting": "wait",
    "waits": "wait", "wall": "door", "warns": "answers", "washes": "clears",
    "where": "near", "while": "and", "wings": "wing", "word": "rune",
    "wrong": "not", "yours": "your"
}

ROUTE_SPLITS = {
    "dawn_true": "validation", "dawn_forced": "test", "machine_bind": "validation",
    "lower_bind": "test", "alignment_turn": "test", "vesper_turn": "validation",
    "starless_morning": "test", "new_warden_three_sources": "validation",
    "taken_after_player_movement": "test", "taken_after_warden_movement": "validation",
    "scarred_mirror_near_miss": "test", "consumed_feather_near_miss": "validation",
}


def digest_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest().upper()


def canonical_state(state: MoonState) -> bytes:
    payload = bytearray(state.serialize())
    payload[11] &= 1
    payload[12] = payload[13] = payload[15] = 0
    return bytes(payload)


def state_summary(state: MoonState) -> dict:
    return {
        "room": ROOM_IDS[state.room], "inventory": state.data[1], "knowledge": state.data[2],
        "flags_a": state.data[3], "flags_b": state.data[4], "object_modes": state.data[5],
        "warden_room": state.warden_room, "warden_target": state.warden_target,
        "alertness": state.alertness, "fuel": state.fuel, "lamp_on": state.lamp_on,
        "corruption": state.corruption, "vesper_state": state.vesper_state.name.lower(),
        "turn": state.turn, "ending": state.ending.name.lower(),
    }


def add_case(cases: dict, state: MoonState, action: Action, route_group: str) -> None:
    step = transition(state, action)
    if not step.valid:
        return
    key = canonical_state(state).hex().upper() + f"|{int(action):02d}"
    cases.setdefault(key, {
        "key": key,
        "route_group": route_group,
        "pre": state.copy(),
        "post": step.after,
        "action": action,
        "outcome": step.after.last_outcome.name,
        "prompt": step.narration,
    })


def collect_cases(episodes: int) -> dict:
    cases: dict[str, dict] = {}
    for route_name, actions in ROUTE_HOLDOUTS.items():
        state = reset_state()
        for action in actions:
            add_case(cases, state, action, route_name)
            state = transition(state, action).after

    rng = random.Random(0xD47A5E7)
    guides = [actions for name, actions in ROUTES.items() if not name.startswith("taken_")]
    for episode in range(episodes):
        guide = guides[episode % len(guides)]
        guide_index = 0
        state = reset_state(episode + 101)
        adherence = 0.99 if episode & 1 else 0.82
        for _ in range(80):
            legal = available_actions(state)
            if state.ending != Ending.NONE or not legal:
                break
            for candidate in legal:
                add_case(cases, state, candidate, f"policy_{episode % len(guides):02d}")
            planned = guide[guide_index] if guide_index < len(guide) else None
            if planned in legal and rng.random() < adherence:
                action = planned
                guide_index += 1
            else:
                weighted = []
                for candidate in legal:
                    weight = 5 if candidate == planned else (3 if candidate not in (
                        Action.LOOK, Action.LISTEN, Action.WAIT, Action.TOGGLE_LAMP) else 1)
                    weighted.extend([candidate] * weight)
                action = rng.choice(weighted)
                if action == planned:
                    guide_index += 1
            state = transition(state, action).after
    return cases


def choose_cases(cases: dict[str, dict], target: int) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for case in cases.values():
        groups[case["outcome"]].append(case)
    for outcome, rows in groups.items():
        rows.sort(key=lambda row: digest_text(outcome + "|" + row["key"]))
    selected = []
    offsets = Counter()
    active = sorted(groups)
    while active and len(selected) < target:
        remaining = []
        for outcome in active:
            index = offsets[outcome]
            if index < len(groups[outcome]) and len(selected) < target:
                selected.append(groups[outcome][index])
                offsets[outcome] += 1
            if offsets[outcome] < len(groups[outcome]):
                remaining.append(outcome)
        active = remaining
    if len(selected) < target:
        raise RuntimeError(f"only {len(selected)} distinct reachable cases; need {target}")
    return selected


def render(template: str, prompt: tuple[str, ...]) -> list[str]:
    room = ROOM_WORD[prompt[0][5:]]
    item = ITEM_WORD[prompt[4][5:]]
    local = LOCAL_WORD[prompt[5][6:]]
    if prompt[6] == "ACTION_LISTEN" and local == "shadow":
        # LISTEN always carries an audible/environmental anchor.  A room with
        # no special local object uses its room identity rather than the old
        # universal "shadow" escape hatch.
        local = room
    raw = template.format(room=room, item=item, local=local).split()
    tokens = []
    for token in raw:
        normalized = token if token in CONTROLLED_VISIBLE else NORMALIZE.get(token)
        if normalized:
            tokens.append(normalized)
    if not tokens or tokens[-1] != ".":
        tokens.append(".")
    while len(tokens) < 4:
        tokens.insert(-1, "shadow")
    return tokens


def group_split(case: dict, family: str) -> str:
    route_group = case["route_group"]
    if route_group in ROUTE_SPLITS:
        return ROUTE_SPLITS[route_group]
    value = int(digest_text(case["key"] + "|" + family)[:8], 16) % 100
    return "train" if value < 70 else ("validation" if value < 85 else "test")


def make_records(selected: list[dict], families: dict[str, list[str]]) -> list[dict]:
    records = []
    for case_index, case in enumerate(selected):
        options = families[case["outcome"]]
        offset = int(digest_text(case["key"])[:8], 16) % len(options)
        for surface in range(3):
            family_index = (offset + surface) % len(options)
            family = f"{case['outcome'].lower()}_{family_index:02d}"
            narration = render(options[family_index], case["prompt"])
            split = group_split(case, family)
            record_id = f"{case['outcome'].lower()}|{case_index:05d}|{family}"
            records.append({
                "example_id": record_id,
                "split": split,
                "route_group": case["route_group"],
                "state_group": "|".join(case["prompt"]),
                "paraphrase_family": family,
                "claimed_outcome": case["outcome"],
                "pre_state_hex": case["pre"].serialize().hex().upper(),
                "post_state_hex": case["post"].serialize().hex().upper(),
                "pre_state": state_summary(case["pre"]),
                "post_state": state_summary(case["post"]),
                "action": case["action"].name,
                "action_id": int(case["action"]),
                "outcome": case["outcome"],
                "prompt": list(case["prompt"]),
                "narration": narration,
                "semantic_valid": True,
                "allowed_facts": [case["outcome"].lower()],
                "forbidden_facts": ["different_outcome", "wrong_ending", "wrong_room"],
                "length": len(narration),
            })
    assert len(records) == NORMAL_TARGET
    return records


def narrative_record(record_id: str, prompt: list[str], narration_text: str,
                     outcome: str, segment_kind: str, segment_index: int,
                     replica: int) -> dict:
    """Build an engine-authored narrative segment training row.

    The zero-delta state pair is deliberate: these records teach wording for a
    deterministic presentation purpose and never claim to be player actions.
    Runtime code constructs the same nine-token prompt without changing the
    MoonState.
    """
    state = reset_state(40)
    narration = render(narration_text, tuple(prompt))
    # Identical purpose/surface groups never cross splits even though replicas
    # provide enough training weight for these rare prompt classes.
    split_key = f"{outcome}|{segment_index}|{replica % 3}"
    split_bucket = int(digest_text(split_key)[:8], 16) % 100
    if replica % 3 < 2:
        # Both production-sampled sentence starts are supervised for every
        # rare intro/ending prompt class.  The third independent surface is a
        # grouped holdout, never a replica leaked across splits.
        split = "train"
    else:
        split = "validation" if split_bucket < 50 else "test"
    return {
        "example_id": record_id,
        "record_type": "narrative_segment",
        "segment_kind": segment_kind,
        "segment_index": segment_index,
        "segment_replica": replica,
        "split": split,
        "route_group": segment_kind.lower(),
        "state_group": "|".join(prompt),
        "paraphrase_family": f"{outcome.lower()}_{segment_index}_{replica % 3}",
        "claimed_outcome": outcome,
        "pre_state_hex": state.serialize().hex().upper(),
        "post_state_hex": state.serialize().hex().upper(),
        "pre_state": state_summary(state),
        "post_state": state_summary(state),
        "action": "NARRATIVE_SEGMENT",
        "action_id": 255,
        "outcome": outcome,
        "prompt": prompt,
        "narration": narration,
        "semantic_valid": True,
        "allowed_facts": [outcome.lower(), segment_kind.lower()],
        "forbidden_facts": ["wrong_segment", "wrong_ending", "wrong_room"],
        "length": len(narration),
    }


def make_segment_records() -> list[dict]:
    records: list[dict] = []
    for outcome, contract in INTRO_SEGMENTS.items():
        for replica in range(42):
            records.append(narrative_record(
                f"intro|{outcome.lower()}|{replica:03d}",
                list(contract["prompt"]),
                contract["narrations"][replica % len(contract["narrations"])],
                outcome, "INTRO", list(INTRO_SEGMENTS).index(outcome), replica,
            ))

    ending_prompt = {
        "ENDING_FLED": "OUTCOME_ENDING_FLED",
        "ENDING_BIND": "OUTCOME_ENDING_BIND",
        "ENDING_TURN": "OUTCOME_ENDING_TURN",
        "ENDING_SEVER": "OUTCOME_ENDING_SEVER",
        "ENDING_CLAIM": "OUTCOME_ENDING_CLAIM",
        "CAPTURED": "OUTCOME_CAPTURE",
    }
    moods = ("MOOD_ENDING", "MOOD_IRREVERSIBLE", "MOOD_LOSS")
    for outcome, segments in ENDING_SEGMENTS.items():
        for segment_index, narrations in enumerate(segments):
            prompt = [
                "ROOM_MOON_GATE", "LIGHT_AMBIENT",
                "THREAT_COLLISION" if outcome == "CAPTURED" else "THREAT_STILL",
                "CONDITION_CORRUPT" if outcome in {"ENDING_TURN", "ENDING_CLAIM"} else "CONDITION_CLEAR",
                "ITEM_KEY", "LOCAL_MOON_GATE",
                "ACTION_TOUCH" if outcome != "ENDING_FLED" else "ACTION_LEAVE",
                ending_prompt[outcome], moods[segment_index],
            ]
            for replica in range(24):
                records.append(narrative_record(
                    f"ending|{outcome.lower()}|{segment_index}|{replica:03d}",
                    prompt, narrations[replica % len(narrations)], outcome,
                    "ENDING", segment_index, replica,
                ))
    if len(records) != SEGMENT_TARGET:
        raise RuntimeError(f"narrative segment budget is {len(records)}, expected {SEGMENT_TARGET}")
    return records


def rebalance_rare_records(records: list[dict]) -> list[dict]:
    minimums = {outcome: 80 for outcome in {record["outcome"] for record in records}}
    for outcome in ("ENDING_FLED", "ENDING_BIND", "ENDING_TURN", "ENDING_SEVER", "ENDING_CLAIM"):
        minimums[outcome] = 120
    counts = Counter(record["outcome"] for record in records)
    additions = []
    for outcome in sorted(minimums):
        needed = max(0, minimums[outcome] - counts[outcome])
        sources = [record for record in records if record["outcome"] == outcome]
        if needed and not sources:
            raise RuntimeError(f"no reachable source for required outcome {outcome}")
        for index in range(needed):
            duplicate = dict(sources[index % len(sources)])
            duplicate["example_id"] = f"{outcome.lower()}|rare_balance|{index:03d}"
            duplicate["rare_balance_replica"] = index
            additions.append(duplicate)
            counts[outcome] += 1

    remove_count = len(additions)
    donors = sorted(
        (record for record in records
         if record["route_group"].startswith("policy_") and counts[record["outcome"]] > minimums[record["outcome"]] + 10),
        key=lambda record: digest_text("donor|" + record["example_id"]),
    )
    removed_ids = set()
    for record in donors:
        if len(removed_ids) == remove_count:
            break
        if counts[record["outcome"]] > minimums[record["outcome"]] + 10:
            removed_ids.add(record["example_id"])
            counts[record["outcome"]] -= 1
    if len(removed_ids) != remove_count:
        raise RuntimeError("unable to rebalance rare records without harming coverage")
    balanced = [record for record in records if record["example_id"] not in removed_ids] + additions
    balanced.sort(key=lambda record: record["example_id"])
    assert len(balanced) == len(records)
    return balanced


def contradiction_outcome(outcome: str, available: list[str]) -> str:
    pairs = {
        "LAMP_LIT": "LAMP_EXTINGUISHED", "LAMP_EXTINGUISHED": "LAMP_LIT",
        "ECHO_OPENED": "ECHO_FAILED", "ECHO_FAILED": "ECHO_OPENED",
        "VESPER_ALLIED": "VESPER_FLED", "VESPER_FLED": "VESPER_ALLIED",
        "ENDING_BIND": "ENDING_TURN", "ENDING_TURN": "ENDING_BIND",
        "ENDING_SEVER": "ENDING_CLAIM", "ENDING_CLAIM": "ENDING_SEVER",
        "CAPTURED": "HIDDEN", "HIDDEN": "CAPTURED", "FEATHER_WARD": "CAPTURED",
        "ORRERY_ALIGNED": "ORRERY_FORCED", "ORRERY_FORCED": "ORRERY_ALIGNED",
        "KEY_PURIFIED": "KEY_TAKEN", "KEY_TAKEN": "KEY_PURIFIED",
    }
    target = pairs.get(outcome, "CAPTURED")
    if target == outcome or target not in available:
        target = "ENTERED" if outcome != "ENTERED" else "CAPTURED"
    return target


def make_contradictions(valid: list[dict], families: dict[str, list[str]]) -> list[dict]:
    ordered = sorted(valid, key=lambda row: digest_text(row["example_id"] + "|negative"))[:CONTRADICTION_TARGET]
    negatives = []
    for index, source in enumerate(ordered):
        false_outcome = contradiction_outcome(source["outcome"], list(families))
        prompt = tuple(source["prompt"])
        narration = render(families[false_outcome][index % len(families[false_outcome])], prompt)
        record = dict(source)
        record.update({
            "example_id": f"contradiction|{index:04d}",
            "source_example_id": source["example_id"],
            "paraphrase_family": f"negative_{false_outcome.lower()}_{index % len(families[false_outcome]):02d}",
            "claimed_outcome": false_outcome,
            "narration": narration,
            "semantic_valid": False,
            "contradiction_type": "ending_swap" if outcome_is_ending(source["outcome"]) else "outcome_swap",
            "allowed_facts": [],
            "forbidden_facts": [false_outcome.lower()],
            "length": len(narration),
        })
        negatives.append(record)
    return negatives


def outcome_is_ending(outcome: str) -> bool:
    return outcome.startswith("ENDING_")


def validate_record(record: dict, vocabulary: set[str] | None = None) -> None:
    if record.get("record_type") == "narrative_segment":
        if record["pre_state_hex"] != record["post_state_hex"]:
            raise ValueError(f"narrative segment changed state in {record['example_id']}")
        if len(record["prompt"]) != 9 or record["action_id"] != 255:
            raise ValueError(f"invalid narrative segment contract in {record['example_id']}")
    else:
        pre = MoonState.deserialize(bytes.fromhex(record["pre_state_hex"]))
        step = transition(pre, Action(record["action_id"]))
        if not step.valid or step.after.serialize().hex().upper() != record["post_state_hex"]:
            raise ValueError(f"unreachable transition in {record['example_id']}")
        if list(step.narration) != record["prompt"] or step.after.last_outcome.name != record["outcome"]:
            raise ValueError(f"state encoder mismatch in {record['example_id']}")
    narration = record["narration"]
    if not 6 <= len(narration) <= 10 or narration[-1] != "." or narration.count(".") != 1:
        raise ValueError(f"invalid response length/punctuation in {record['example_id']}: {narration}")
    if record["semantic_valid"] != (record["claimed_outcome"] == record["outcome"]):
        raise ValueError(f"semantic label mismatch in {record['example_id']}")
    if vocabulary is not None and any(token not in vocabulary for token in record["prompt"] + narration):
        raise ValueError(f"unknown token in {record['example_id']}")


def write_jsonl(path: Path, records: list[dict]) -> str:
    payload = "".join(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n" for record in records)
    path.write_text(payload, encoding="utf-8", newline="\n")
    return hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--episodes", type=int, default=5000)
    args = parser.parse_args()
    authoring = json.loads(AUTHORING.read_text(encoding="utf-8"))
    families = authoring["families"]
    cases = collect_cases(args.episodes)
    selected = choose_cases(cases, CASE_TARGET)
    missing = sorted({case["outcome"] for case in selected} - set(families))
    if missing:
        raise RuntimeError(f"missing authored families: {missing}")
    normal_valid = rebalance_rare_records(make_records(selected, families))
    segment_records = make_segment_records()
    valid = sorted(normal_valid + segment_records, key=lambda row: row["example_id"])
    contradictions = make_contradictions(normal_valid, families)

    structured = sorted({token for record in valid for token in record["prompt"]})
    visible = sorted({token for record in valid + contradictions for token in record["narration"]})
    vocabulary = ["<pad>", "<bos>", "<eos>"] + structured + visible
    if len(vocabulary) > 232:
        raise RuntimeError(f"vocabulary {len(vocabulary)} exceeds the 232-token review ceiling")
    vocabulary_set = set(vocabulary)
    for record in valid + contradictions:
        validate_record(record, vocabulary_set)

    args.out.mkdir(parents=True, exist_ok=True)
    split_rows = {split: [record for record in valid if record["split"] == split]
                  for split in ("train", "validation", "test")}
    hashes = {split: write_jsonl(args.out / f"{split}.jsonl", rows) for split, rows in split_rows.items()}
    hashes["contradictions"] = write_jsonl(args.out / "contradictions.jsonl", contradictions)
    vocab_payload = {"schema": "moon-below-vocab-v1", "tokens": vocabulary}
    (args.out / "vocab.json").write_text(json.dumps(vocab_payload, indent=2) + "\n", encoding="utf-8", newline="\n")

    split_manifest = {
        "schema": "moon-below-split-manifest-v1",
        "policy": {"train": 70, "validation": 15, "test": 15, "unit": "state+action+outcome+lineage"},
        "route_holdouts": ROUTE_SPLITS,
        "counts": {split: len(rows) for split, rows in split_rows.items()},
        "sha256": hashes,
    }
    (args.out / "split-manifest.json").write_text(json.dumps(split_manifest, indent=2) + "\n", encoding="utf-8", newline="\n")

    outcome_counts = Counter(record["outcome"] for record in valid)
    action_counts = Counter(record["action"] for record in valid)
    prompt_counts = Counter(tuple(record["prompt"]) for record in valid)
    lengths = Counter(record["length"] for record in valid)
    coverage = {
        "reachable_cases_collected": len(cases), "selected_state_action_cases": len(selected),
        "transition_outcomes": len(outcome_counts), "outcome_records": dict(sorted(outcome_counts.items())),
        "action_records": dict(sorted(action_counts.items())), "unique_prompts": len(prompt_counts),
        "length_distribution": dict(sorted(lengths.items())),
    }
    (args.out / "coverage.json").write_text(json.dumps(coverage, indent=2) + "\n", encoding="utf-8", newline="\n")
    (args.out / "coverage.md").write_text(
        "# Moon Below dataset coverage\n\n"
        f"- Reachable cases collected: {len(cases)}\n"
        f"- Selected state/action cases: {len(selected)}\n"
        f"- Valid records: {len(valid)}\n"
        f"- Contradictions: {len(contradictions)}\n"
        f"- Transition outcomes: {len(outcome_counts)}\n"
        f"- Unique nine-token prompts: {len(prompt_counts)}\n"
        f"- Vocabulary: {len(vocabulary)}\n",
        encoding="utf-8", newline="\n",
    )
    frequencies = Counter(token for record in valid for token in record["prompt"] + record["narration"])
    vocab_report = {
        "vocabulary_size": len(vocabulary), "structured_tokens": len(structured),
        "visible_tokens": len(visible), "projected_d24_bytes_per_token": 76,
        "projected_vocab_bytes_d24": len(vocabulary) * 76,
        "frequency": {token: frequencies[token] for token in vocabulary},
        "tokens_under_25": [token for token in vocabulary if frequencies[token] < 25 and token not in {"<pad>", "<bos>", "<eos>"}],
    }
    (args.out / "vocab-report.json").write_text(json.dumps(vocab_report, indent=2) + "\n", encoding="utf-8", newline="\n")
    version = json.loads((HERE / "generated" / "encoder-golden.json").read_text(encoding="utf-8"))["world_transition_version"]
    card = {
        "schema": "moon-below-dataset-card-v1", "world_transition_version": version,
        "valid_records": len(valid), "contradiction_records": len(contradictions),
        "total_records": len(valid) + len(contradictions), "vocabulary_size": len(vocabulary),
        "context_contract": "9 prompt + up to 10 visible + EOS = CTX20",
        "hashes": hashes, "coverage": coverage,
    }
    (args.out / "dataset-card.json").write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(
        f"Moon Below dataset PASS: valid={len(valid)} contradictions={len(contradictions)} "
        f"cases={len(cases)} outcomes={len(outcome_counts)} vocab={len(vocabulary)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
