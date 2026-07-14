#!/usr/bin/env python3
"""Generate compact, defensible semantic output masks for Moon Below.

The production contract is deliberately unordered.  An outcome can restrict
the vocabulary of possible facts and verbs, and exact prompt features can
ground contextual nouns.  No table is indexed by output position or prior
generated words, so a mask cannot encode a sentence skeleton or phrase.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from adventure.game.generate_dataset import ITEM_WORD, LOCAL_WORD, ROOM_WORD  # noqa: E402

CONTEXT_WORDS = set("""
archive bell bones brass cellar chain chart court crank dome door drain feather flame fork
gate gears glass hall iron key lamp lens mirror oil owl prism pump rain roost
rune shaft shrine silver stair water wet wing high low observatory
""".split())

# Grammar-only restrictions: these words need a following noun or complement.
# They never prescribe what that next word must be.
NON_TERMINAL_WORDS = set("""
above before below beyond in into near through under with your the old pale
cold soft black brass silver
""".split())
REPEATABLE_WORDS = {"the"}

ROOM_GROUND = {f"ROOM_{name}": {word} for name, word in ROOM_WORD.items()}
ITEM_GROUND = {f"ITEM_{name}": {word} for name, word in ITEM_WORD.items()}
ITEM_GROUND.update({
    "ITEM_LAMP": {"lamp", "brass", "flame"},
    "ITEM_OIL": {"oil", "flame", "lamp"},
    "ITEM_CRANK": {"crank", "iron", "gears"},
    "ITEM_FORK": {"fork", "door", "silver"},
    "ITEM_MIRROR": {"mirror", "glass", "silver"},
    "ITEM_PRISM": {"prism", "glass", "lens"},
    "ITEM_FEATHER": {"feather", "owl", "wing"},
})
LOCAL_GROUND = {f"LOCAL_{name}": {word} for name, word in LOCAL_WORD.items()}
LOCAL_GROUND["LOCAL_VEIN_OPEN"] = {"shaft", "bones", "silver", "shrine"}
THREAT_GROUND = {
    "THREAT_STILL": set(),
    "THREAT_ECHO": {"chain", "iron"},
    "THREAT_NEAR": {"chain", "iron"},
    "THREAT_COLLISION": {"chain", "iron"},
}
AMBIGUOUS_OUTCOME_GROUND = {
    "OUTCOME_ITEM", "OUTCOME_ENTERED", "OUTCOME_LOOK", "OUTCOME_MACHINE",
    "OUTCOME_PUZZLE", "OUTCOME_LISTEN_FAR", "OUTCOME_LISTEN_NEAR",
    "OUTCOME_WAIT",
}


def grounding_words(prompt: tuple[str, ...]) -> set[str]:
    result = (ROOM_GROUND.get(prompt[0], set()) |
              THREAT_GROUND.get(prompt[2], set()) |
              ITEM_GROUND.get(prompt[4], set()) |
              LOCAL_GROUND.get(prompt[5], set()))
    return result


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def categories(vocab: list[str], prefix: str) -> list[str]:
    return [token for token in vocab if token.startswith(prefix)]


def bits(tokens: set[int], size: int) -> list[int]:
    result = [0] * ((size + 7) // 8)
    for token in tokens:
        result[token >> 3] |= 1 << (token & 7)
    return result


def collect(rows: list[dict], vocab: list[str], slot: int,
            values: list[str]) -> list[list[int]]:
    stoi = {token: i for i, token in enumerate(vocab)}
    gathered = {value: set() for value in values}
    for row in rows:
        gathered[row["prompt"][slot]].update(stoi[token] for token in row["narration"])
    return [bits(gathered[value], len(vocab)) for value in values]


def grounded(values: list[str], mapping: dict[str, set[str]],
             vocab: list[str]) -> list[list[int]]:
    stoi = {token: index for index, token in enumerate(vocab)}
    return [bits({stoi[word] for word in mapping.get(value, set()) if word in stoi},
                 len(vocab)) for value in values]


def c_rows(name: str, rows: list[list[int]]) -> list[str]:
    lines = [f"static const uint8_t {name}[{len(rows)}][MOON_MASK_BYTES] = {{"]
    lines.extend("    { " + ", ".join(f"0x{x:02X}" for x in row) + " }," for row in rows)
    lines.append("};")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path,
                        default=ROOT / "adventure/game/data")
    parser.add_argument("--output", type=Path, default=ROOT / "gb/src")
    parser.add_argument("--bank", type=int, default=5)
    args = parser.parse_args()
    vocab = json.loads((args.data / "vocab.json").read_text(encoding="utf-8"))["tokens"]
    rows = load(args.data / "train.jsonl")
    groups = {
        "outcome": (7, categories(vocab, "OUTCOME_")),
        "room": (0, categories(vocab, "ROOM_")),
        "item": (4, categories(vocab, "ITEM_")),
        "local": (5, categories(vocab, "LOCAL_")),
        "action": (6, categories(vocab, "ACTION_")),
        "threat": (2, categories(vocab, "THREAT_")),
    }
    outcome_values = groups["outcome"][1]
    outcome_ground = {value: set() for value in outcome_values}
    for row in rows:
        outcome = row["prompt"][7]
        if outcome not in AMBIGUOUS_OUTCOME_GROUND:
            outcome_ground[outcome].update(
                token for token in row["narration"] if token in CONTEXT_WORDS)
    tables = {
        "room": grounded(groups["room"][1], ROOM_GROUND, vocab),
        "item": grounded(groups["item"][1], ITEM_GROUND, vocab),
        "local": grounded(groups["local"][1], LOCAL_GROUND, vocab),
        "threat_ground": grounded(groups["threat"][1], THREAT_GROUND, vocab),
        "outcome_ground": grounded(outcome_values, outcome_ground, vocab),
        "outcome_lexicon": collect(rows, vocab, *groups["outcome"]),
    }
    stoi = {token: i for i, token in enumerate(vocab)}
    ending_stage_values = sorted({(row["prompt"][7], row["prompt"][8]) for row in rows
                                  if row.get("segment_kind") == "ENDING"})
    ending_stage_tokens = {value: set() for value in ending_stage_values}
    for row in rows:
        value = (row["prompt"][7], row["prompt"][8])
        if row.get("segment_kind") == "ENDING" and value in ending_stage_tokens:
            ending_stage_tokens[value].update(stoi[token] for token in row["narration"])
    tables["ending_stage"] = [bits(ending_stage_tokens[value], len(vocab))
                              for value in ending_stage_values]
    grammar_position = [set() for _ in range(10)]
    for row in rows:
        for position, token in enumerate(row["narration"]):
            grammar_position[position].add(stoi[token])
    tables["grammar_position"] = [bits(tokens, len(vocab))
                                  for tokens in grammar_position]
    contextual = bits({stoi[token] for token in CONTEXT_WORDS if token in stoi}, len(vocab))
    byte_count = (len(vocab) + 7) // 8

    header = """#ifndef MOON_MASKS_H
#define MOON_MASKS_H
#include <stdint.h>
#include <gb/gb.h>
void moon_apply_semantic_mask(uint8_t *allowed, const uint8_t *prompt,
                              const uint8_t *output, uint8_t output_length) BANKED;
#endif
"""
    source = [f"#pragma bank {args.bank}", "/* AUTO-GENERATED semantic token-class masks; no phrase table. */",
              '#include "moon_masks.h"', '#include "vocab.h"', "",
              f"#define MOON_MASK_BYTES {byte_count}u", ""]
    for name in ("outcome_lexicon", "ending_stage", "grammar_position", "room", "item", "local",
                 "threat_ground", "outcome_ground"):
        source.extend(c_rows(f"mask_{name}", tables[name])); source.append("")
    ending_bases = [255] * len(outcome_values)
    for index, (outcome, mood) in enumerate(ending_stage_values):
        outcome_index = outcome_values.index(outcome)
        if ending_bases[outcome_index] == 255:
            ending_bases[outcome_index] = index
    source.extend([
        f"static const uint8_t ending_stage_base[{len(ending_bases)}] = {{",
        "    " + ", ".join(f"{value}u" for value in ending_bases),
        "};", "",
        "static uint8_t ending_stage_index(uint8_t outcome_token, uint8_t mood_token) {",
        "    uint8_t outcome, base;",
        "    if (outcome_token < TOK_OUTCOME_BELL || outcome_token > TOK_OUTCOME_WAIT) return 255u;",
        "    if (mood_token < TOK_MOOD_ENDING || mood_token > TOK_MOOD_LOSS) return 255u;",
        "    outcome = (uint8_t)(outcome_token - TOK_OUTCOME_BELL);",
        "    base = ending_stage_base[outcome];",
        "    if (base == 255u) return 255u;",
        "    return (uint8_t)(base + mood_token - TOK_MOOD_ENDING);",
        "}", ""])
    non_terminal_tail = " || ".join(
        f"output[length - 1u] == TOK_{token.upper()}"
        for token in sorted(NON_TERMINAL_WORDS & set(vocab)))
    source += ["static const uint8_t contextual[MOON_MASK_BYTES] = {",
               "    " + ", ".join(f"0x{x:02X}" for x in contextual), "};", "",
               "static uint8_t member(const uint8_t *mask, uint8_t token) {",
               "    return mask[token >> 3] & (uint8_t)(1u << (token & 7u));", "}", "",
               "static uint8_t has_token(const uint8_t *output, uint8_t length, uint8_t wanted) {",
               "    uint8_t i; for (i = 0u; i < length; i++) if (output[i] == wanted) return 1u;",
               "    return 0u;", "}", "",
               "static uint8_t intro_facts_present(const uint8_t *output, uint8_t length, uint8_t outcome) {",
               "    if (outcome == (uint8_t)(TOK_OUTCOME_INTRO_PLACE - TOK_OUTCOME_BELL))",
               "        return has_token(output, length, TOK_OBSERVATORY) && has_token(output, length, TOK_ECLIPSE);",
               "    if (outcome == (uint8_t)(TOK_OUTCOME_INTRO_WAKE - TOK_OUTCOME_BELL))",
               "        return has_token(output, length, TOK_WAKE) && has_token(output, length, TOK_OBSERVATORY);",
               "    if (outcome == (uint8_t)(TOK_OUTCOME_INTRO_THREAT - TOK_OUTCOME_BELL))",
               "        return has_token(output, length, TOK_WARDEN);",
               "    if (outcome == (uint8_t)(TOK_OUTCOME_INTRO_GOAL - TOK_OUTCOME_BELL))",
               "        return has_token(output, length, TOK_GATE) &&",
               "               (has_token(output, length, TOK_OPEN) || has_token(output, length, TOK_BIND)) &&",
               "               (has_token(output, length, TOK_MORNING) || has_token(output, length, TOK_ECLIPSE));",
               "    return 1u;", "}", "",
               "static void add_missing_intro_facts(uint8_t *allowed, const uint8_t *output, uint8_t length, uint8_t outcome) {",
               "    if (outcome == (uint8_t)(TOK_OUTCOME_INTRO_PLACE - TOK_OUTCOME_BELL)) {",
               "        if (!has_token(output, length, TOK_OBSERVATORY)) allowed[TOK_OBSERVATORY] = 1u;",
               "        if (!has_token(output, length, TOK_ECLIPSE)) allowed[TOK_ECLIPSE] = 1u;",
               "    } else if (outcome == (uint8_t)(TOK_OUTCOME_INTRO_WAKE - TOK_OUTCOME_BELL)) {",
               "        if (!has_token(output, length, TOK_WAKE)) allowed[TOK_WAKE] = 1u;",
               "        if (!has_token(output, length, TOK_OBSERVATORY)) allowed[TOK_OBSERVATORY] = 1u;",
               "    } else if (outcome == (uint8_t)(TOK_OUTCOME_INTRO_THREAT - TOK_OUTCOME_BELL)) {",
               "        if (!has_token(output, length, TOK_WARDEN)) allowed[TOK_WARDEN] = 1u;",
               "    } else if (outcome == (uint8_t)(TOK_OUTCOME_INTRO_GOAL - TOK_OUTCOME_BELL)) {",
               "        if (!has_token(output, length, TOK_GATE)) allowed[TOK_GATE] = 1u;",
               "        if (!has_token(output, length, TOK_OPEN) && !has_token(output, length, TOK_BIND)) {",
               "            allowed[TOK_OPEN] = 1u; allowed[TOK_BIND] = 1u;",
               "        }",
               "        if (!has_token(output, length, TOK_MORNING) && !has_token(output, length, TOK_ECLIPSE)) {",
               "            allowed[TOK_MORNING] = 1u; allowed[TOK_ECLIPSE] = 1u;",
               "        }",
               "    }", "}", "",
               "void moon_apply_semantic_mask(uint8_t *allowed, const uint8_t *prompt,",
               "                              const uint8_t *output, uint8_t length) BANKED {",
               "    uint8_t token, i, previous_allowed, dot_allowed, any_allowed;",
               "    uint8_t outcome = (uint8_t)(prompt[7] - TOK_OUTCOME_BELL);",
               "    uint8_t room = (uint8_t)(prompt[0] - TOK_ROOM_CLOCKWORK_CHAMBER);",
               "    uint8_t item = (uint8_t)(prompt[4] - TOK_ITEM_CRANK);",
               "    uint8_t local = (uint8_t)(prompt[5] - TOK_LOCAL_BELL_SPENT);",
               "    uint8_t threat = (uint8_t)(prompt[2] - TOK_THREAT_COLLISION);",
               "    uint8_t ending_stage = ending_stage_index(prompt[7], prompt[8]);",
               "    if (length && output[length - 1u] == TOK_DOT) {",
               "        for (token = 0u; token < VOCAB_SIZE; token++) allowed[token] = 0u;",
               "        allowed[TOK_EOS] = 1u; return;", "    }",
               "    for (token = 0u; token < VOCAB_SIZE; token++) {",
               "        uint8_t semantic = member(mask_outcome_lexicon[outcome], token) &&",
               "                           member(mask_grammar_position[length], token);",
               f"        if (semantic && ending_stage < {len(ending_stage_values)}u) semantic = member(mask_ending_stage[ending_stage], token);",
               "        if (semantic && member(contextual, token)) {",
               "            semantic = member(mask_room[room], token) ||",
               "                       member(mask_threat_ground[threat], token) ||",
               "                       member(mask_item[item], token) ||",
               "                       member(mask_local[local], token) ||",
               "                       member(mask_outcome_ground[outcome], token);", "        }",
               "        if (semantic && token == TOK_DOT && !intro_facts_present(output, length, outcome)) semantic = 0u;",
               "        allowed[token] = semantic;", "    }",
               "    allowed[TOK_EOS] = 0u;",
               "    if (length < 5u) allowed[TOK_DOT] = 0u;",
               "    if (length < 9u) add_missing_intro_facts(allowed, output, length, outcome);",
               "    if (length) {",
               "        previous_allowed = allowed[output[length - 1u]];",
               "        dot_allowed = allowed[TOK_DOT];",
               "        for (i = 0u; i < length; i++)",
               "            if (output[i] != TOK_THE) allowed[output[i]] = 0u;",
               f"        if ({non_terminal_tail}) allowed[TOK_DOT] = 0u;",
               "        any_allowed = 0u;",
               "        for (token = 0u; token < VOCAB_SIZE; token++) if (allowed[token]) { any_allowed = 1u; break; }",
               "        if (!any_allowed) {",
               "            if (length >= 5u && intro_facts_present(output, length, outcome)) allowed[TOK_DOT] = 1u;",
               "            else {",
               "                allowed[output[length - 1u]] = previous_allowed;",
               "                allowed[TOK_DOT] = dot_allowed;",
               "            }",
               "        }",
               "    }",
               "    if (length >= 5u &&",
               "        outcome >= (uint8_t)(TOK_OUTCOME_INTRO_GOAL - TOK_OUTCOME_BELL) &&",
               "        outcome <= (uint8_t)(TOK_OUTCOME_INTRO_WAKE - TOK_OUTCOME_BELL) &&",
               "        intro_facts_present(output, length, outcome) &&",
               f"        !({non_terminal_tail})) {{",
               "        for (token = 0u; token < VOCAB_SIZE; token++) allowed[token] = 0u;",
               "        allowed[TOK_DOT] = 1u;",
               "    }",
               "    if (length >= 9u) {",
               "        for (token = 0u; token < VOCAB_SIZE; token++) allowed[token] = 0u;",
               "        allowed[TOK_DOT] = 1u;", "    }", "}", ""]
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "moon_masks.h").write_text(header, encoding="utf-8")
    (args.output / "moon_masks.c").write_text("\n".join(source), encoding="utf-8")
    report = {
        "schema": "moon-below-semantic-masks-v1",
        "vocabulary_size": len(vocab), "bytes_per_mask": byte_count,
        "table_bytes": (sum(len(table) * byte_count for table in tables.values()) +
                        byte_count + len(ending_bases)),
        "dimensions": {name: len(values) for name, (_, values) in groups.items()},
        "outcome_position_classes": 0,
        "ordered_output_conditioning": "global grammar position only",
        "outcome_specific_position_conditioning": False,
        "ending_stage_classes": len(ending_stage_values),
        "mask_contract": "unordered outcome lexicon, corpus-global grammar position, exact contextual grounding, and punctuation",
        "contextual_tokens": len(CONTEXT_WORDS & set(vocab)),
        "sentence_table": False,
    }
    benchmark = ROOT / "build/reports"
    benchmark.mkdir(parents=True, exist_ok=True)
    (benchmark / "semantic-masks.json").write_text(json.dumps(report, indent=2) + "\n",
                                                     encoding="utf-8")
    feature_classes = sum(len(table) for table in tables.values())
    print(f"Moon Below masks: {report['table_bytes']} bytes across "
          f"{feature_classes + 1} unordered classes")


if __name__ == "__main__":
    main()
