#!/usr/bin/env python3
"""Evaluate the selected Moon Below narrator with production semantic masks."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
import statistics
import sys

import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "train"))
from adventure.train_adventure import AdventureModel, CTX  # noqa: E402
from adventure.game.generate_masks import (AMBIGUOUS_OUTCOME_GROUND,
                                              CONTEXT_WORDS,
                                              NON_TERMINAL_WORDS,
                                              REPEATABLE_WORDS,
                                              grounding_words)  # noqa: E402
from quant_infer import QuantModel  # noqa: E402

DATA = ROOT / "adventure/game/data"
MODEL_DIR = ROOT / "adventure/game/experiments/d24-f32-v232"


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def profile(rows: list[dict], stoi: dict[str, int]) -> dict:
    outcome_lexicon: dict[str, set[int]] = defaultdict(set)
    grammar_position: dict[int, set[int]] = defaultdict(set)
    outcome_ground: dict[str, set[int]] = defaultdict(set)
    ending_stage: dict[tuple[str, str], set[int]] = defaultdict(set)
    for row in rows:
        for position, token in enumerate(row["narration"]):
            token_id = stoi[token]
            outcome_lexicon[row["prompt"][7]].add(token_id)
            grammar_position[position].add(token_id)
            if row.get("segment_kind") == "ENDING":
                ending_stage[(row["prompt"][7], row["prompt"][8])].add(token_id)
            if (row["prompt"][7] not in AMBIGUOUS_OUTCOME_GROUND and
                    token in CONTEXT_WORDS):
                outcome_ground[row["prompt"][7]].add(token_id)
    return {"outcome_lexicon": outcome_lexicon,
            "grammar_position": grammar_position,
            "ending_stage": ending_stage,
            "outcome_ground": outcome_ground,
            "contextual": {stoi[token] for token in CONTEXT_WORDS if token in stoi}}


def allowed_ids(prompt: tuple[str, ...], position: int, masks: dict,
                stoi: dict[str, int], output: list[int] | tuple[int, ...] | None = None) -> set[int]:
    if position >= 9:
        return {stoi["."]}
    allowed = (set(masks["outcome_lexicon"][prompt[7]]) &
               masks["grammar_position"][position])
    stage = masks["ending_stage"].get((prompt[7], prompt[8]))
    if stage:
        allowed &= stage
    context = ({stoi[token] for token in grounding_words(prompt) if token in stoi} |
               masks["outcome_ground"][prompt[7]])
    allowed -= {token for token in allowed
                if token in masks["contextual"] and token not in context}
    allowed.discard(stoi["<eos>"])
    if position < 5:
        allowed.discard(stoi["."])
    words = {token for token in (output or [])}
    required = {
        "OUTCOME_INTRO_PLACE": {stoi["observatory"], stoi["eclipse"]},
        "OUTCOME_INTRO_WAKE": {stoi["wake"], stoi["observatory"]},
        "OUTCOME_INTRO_THREAT": {stoi["warden"]},
        "OUTCOME_INTRO_GOAL": {stoi["gate"]},
    }.get(prompt[7], set())
    if required and not required.issubset(words):
        allowed.discard(stoi["."])
    if prompt[7] == "OUTCOME_INTRO_GOAL" and not ({stoi["open"], stoi["bind"]} & words):
        allowed.discard(stoi["."])
    if prompt[7] == "OUTCOME_INTRO_GOAL" and not ({stoi["morning"], stoi["eclipse"]} & words):
        allowed.discard(stoi["."])
    if position < 9:
        allowed.update(required - words)
        if prompt[7] == "OUTCOME_INTRO_GOAL" and not ({stoi["open"], stoi["bind"]} & words):
            allowed.update({stoi["open"], stoi["bind"]})
        if prompt[7] == "OUTCOME_INTRO_GOAL" and not ({stoi["morning"], stoi["eclipse"]} & words):
            allowed.update({stoi["morning"], stoi["eclipse"]})
    intro_complete = {
        "OUTCOME_INTRO_PLACE": {stoi["observatory"], stoi["eclipse"]}.issubset(words),
        "OUTCOME_INTRO_WAKE": {stoi["wake"], stoi["observatory"]}.issubset(words),
        "OUTCOME_INTRO_THREAT": stoi["warden"] in words,
        "OUTCOME_INTRO_GOAL": (
            stoi["gate"] in words and bool({stoi["open"], stoi["bind"]} & words) and
            bool({stoi["morning"], stoi["eclipse"]} & words)),
    }.get(prompt[7], False)
    if (position >= 5 and output and intro_complete and
            output[-1] not in {stoi[token] for token in NON_TERMINAL_WORDS if token in stoi}):
        return {stoi["."]}
    if output:
        unrestricted = set(allowed)
        repeatable = {stoi[word] for word in REPEATABLE_WORDS if word in stoi}
        allowed.difference_update(token for token in output if token not in repeatable)
        if output[-1] in {stoi[token] for token in NON_TERMINAL_WORDS if token in stoi}:
            allowed.discard(stoi["."])
        if not allowed:
            allowed = ({stoi["."]} if position >= 5 else unrestricted)
    return allowed


def references(rows: list[dict], stoi: dict[str, int], key: str) -> dict:
    result: dict[str | tuple[str, ...], set[tuple[int, ...]]] = defaultdict(set)
    for row in rows:
        index = tuple(row["prompt"]) if key == "prompt" else row[key]
        result[index].add(tuple(stoi[token] for token in row["narration"]))
    return result


def semantic_surface(output: tuple[int, ...], refs: set[tuple[int, ...]]) -> bool:
    """Recognize grounded novel wording without requiring template identity.

    Exact references are valid.  A recombination is also valid when each word
    remains in a witnessed position and every adjacent pair was observed for
    the same deterministic outcome.  This is evaluation-only and is never
    emitted into the ROM.
    """
    if output in refs:
        return True
    if not refs or not output:
        return False
    positions = [set() for _ in output]
    pairs: set[tuple[int, int]] = set()
    starts = set()
    for ref in refs:
        if ref:
            starts.add(ref[0])
        for position, token in enumerate(ref[:len(output)]):
            positions[position].add(token)
        pairs.update(zip(ref, ref[1:]))
    return (output[0] in starts and
            all(token in positions[position]
                for position, token in enumerate(output)) and
            all(pair in pairs for pair in zip(output, output[1:])))


@torch.no_grad()
def torch_generate(model: AdventureModel, prompt_names: list[tuple[str, ...]],
                   stoi: dict[str, int], masks: dict,
                   sample_seed: int | None = None) -> tuple[list[tuple[int, ...]], list[int]]:
    sequences = torch.tensor([[stoi[token] for token in prompt] for prompt in prompt_names])
    outputs = [[] for _ in prompt_names]
    active = torch.ones(len(prompt_names), dtype=torch.bool)
    counts: list[int] = []
    generator = torch.Generator().manual_seed(sample_seed) if sample_seed is not None else None
    for position in range(10):
        logits = model(sequences, qat=True)[:, -1, :]
        selected = torch.full((len(prompt_names),), stoi["<eos>"], dtype=torch.long)
        for i, prompt in enumerate(prompt_names):
            if not active[i]:
                continue
            allowed = sorted(allowed_ids(prompt, position, masks, stoi, outputs[i]))
            if not allowed:
                raise ValueError(f"empty mask for {prompt[7]} at position {position}")
            counts.append(len(allowed))
            values = logits[i, allowed]
            if generator is None:
                choice = int(values.argmax())
            else:
                # Production samples one of two model-selected sentence starts,
                # then follows the model's conditioned continuation greedily.
                k = min(2 if position == 0 else 1, len(allowed))
                top_values, top_positions = torch.topk(values, k)
                draw = int(torch.multinomial(torch.softmax(top_values / 0.85, 0), 1,
                                             generator=generator))
                choice = int(top_positions[draw])
            token = allowed[choice]
            selected[i] = token
            outputs[i].append(token)
            if token == stoi["."]:
                active[i] = False
        sequences = torch.cat((sequences, selected[:, None]), 1)
        if not bool(active.any()):
            break
    return [tuple(value) for value in outputs], counts


def score(outputs: list[tuple[int, ...]], prompts: list[tuple[str, ...]],
          prompt_rows: dict[tuple[str, ...], list[dict]], exact_refs: dict,
          outcome_refs: dict, negative_refs: dict, stoi: dict[str, int]) -> dict:
    exact = semantic = contradiction = malformed = ending_valid = ending_count = 0
    route_valid = route_count = 0
    outcomes_seen: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    unique = set(outputs)
    for prompt, output in zip(prompts, outputs):
        rows = prompt_rows[prompt]
        outcomes = {row["outcome"] for row in rows}
        valid = any(semantic_surface(output, outcome_refs[outcome])
                    for outcome in outcomes)
        exact += output in exact_refs[prompt]
        semantic += valid
        contradiction += output in negative_refs.get(prompt, set())
        malformed += not (6 <= len(output) <= 10 and output[-1] == stoi["."])
        for outcome in outcomes:
            outcomes_seen[outcome][0] += valid; outcomes_seen[outcome][1] += 1
        if any(outcome.startswith("ENDING_") for outcome in outcomes):
            ending_valid += valid; ending_count += 1
        if any(not row["route_group"].startswith("policy_") for row in rows):
            route_valid += valid; route_count += 1
    count = len(prompts)
    return {
        "prompts": count, "exact_match": exact / count,
        "semantic_consistency": semantic / count,
        "known_contradiction_rate": contradiction / count,
        "malformed_output_rate": malformed / count,
        "ending_transition_validity": ending_valid / ending_count if ending_count else None,
        "held_out_route_validity": route_valid / route_count if route_count else None,
        "macro_outcome_validity": statistics.mean(v[0] / v[1] for v in outcomes_seen.values()),
        "unique_responses": len(unique), "ending_prompts": ending_count,
        "route_holdout_prompts": route_count,
    }


def integer_generate(quant: QuantModel, prompts: list[tuple[str, ...]],
                     stoi: dict[str, int], masks: dict) -> list[tuple[int, ...]]:
    result = []
    for prompt in prompts:
        sequence = [stoi[token] for token in prompt]
        output = []
        for position in range(10):
            logits = quant.forward(sequence[-CTX:])
            allowed = allowed_ids(prompt, position, masks, stoi, output)
            token = max(allowed, key=lambda value: (logits[value], -value))
            output.append(token); sequence.append(token)
            if token == stoi["."]:
                break
        result.append(tuple(output))
    return result


def evaluate_split(name: str, rows: list[dict], model: AdventureModel,
                   quant: QuantModel, vocab: list[str], masks: dict,
                   all_rows: list[dict], negatives: list[dict], integer_limit: int) -> dict:
    stoi = {token: i for i, token in enumerate(vocab)}
    prompt_rows: dict[tuple[str, ...], list[dict]] = defaultdict(list)
    for row in rows:
        prompt_rows[tuple(row["prompt"])].append(row)
    prompts = list(prompt_rows)
    exact_refs = references(all_rows, stoi, "prompt")
    outcome_refs = references(all_rows, stoi, "outcome")
    negative_refs = references(negatives, stoi, "prompt")
    outputs, counts = torch_generate(model, prompts, stoi, masks)
    result = score(outputs, prompts, prompt_rows, exact_refs, outcome_refs,
                   negative_refs, stoi)
    result["output_rows_scored"] = {
        "unmasked": len(vocab), "mean": statistics.mean(counts),
        "median": statistics.median(counts), "maximum": max(counts),
        "head_mac_reduction_percent": 100 * (1 - statistics.mean(counts) / len(vocab)),
    }
    priority = [prompt for prompt in prompts
                if any(row["outcome"].startswith("ENDING_") or
                       not row["route_group"].startswith("policy_")
                       for row in prompt_rows[prompt])]
    others = [prompt for prompt in prompts if prompt not in set(priority)]
    random.Random(20260713).shuffle(others)
    probes = (priority + others)[:integer_limit]
    integer_outputs = integer_generate(quant, probes, stoi, masks)
    result["integer_probe"] = score(integer_outputs, probes, prompt_rows,
                                    exact_refs, outcome_refs, negative_refs, stoi)
    result["integer_probe"]["selection"] = "all ending/route prompts, then deterministic sample"
    # Sampling diversity on repeated states.
    sample_prompts = prompts[:128]
    variants = [set() for _ in sample_prompts]
    valid = total = 0
    for repeat in range(4):
        sampled, _ = torch_generate(model, sample_prompts, stoi, masks, 20260713 + repeat)
        for i, output in enumerate(sampled):
            variants[i].add(output); total += 1
            outcomes = {row["outcome"] for row in prompt_rows[sample_prompts[i]]}
            valid += any(semantic_surface(output, outcome_refs[outcome])
                         for outcome in outcomes)
    result["repeated_state_unique_mean"] = statistics.mean(map(len, variants))
    result["sampled_semantic_consistency"] = valid / total
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--integer-prompts", type=int, default=64)
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    args = parser.parse_args()
    torch.set_num_threads(1)
    vocab = json.loads((args.model_dir / "vocab.json").read_text(encoding="utf-8"))["tokens"]
    stoi = {token: i for i, token in enumerate(vocab)}
    splits = {name: load_jsonl(DATA / f"{name}.jsonl")
              for name in ("train", "validation", "test")}
    negatives = load_jsonl(DATA / "contradictions.jsonl")
    if len(vocab) < len(json.loads((DATA / "vocab.json").read_text(encoding="utf-8"))["tokens"]):
        from adventure.game.train_models import mapped_rows
        splits = {name: mapped_rows(rows, True) for name, rows in splits.items()}
        negatives = mapped_rows(negatives, True)
    all_rows = splits["train"] + splits["validation"] + splits["test"]
    masks = profile(splits["train"], stoi)
    graph = json.loads((args.model_dir / "model_quant.json").read_text(encoding="utf-8"))
    model = AdventureModel(len(vocab), graph["dims"]["DIM"],
                           graph["dims"]["FFN_DIM"])
    model.block.weight_bits = 6
    model.load_state_dict(torch.load(args.model_dir / "model.pt", weights_only=True))
    model.eval()
    quant = QuantModel(graph)
    report = {
        "schema": "moon-below-masked-evaluation-v1",
        "model_fingerprint": json.loads((ROOT / "adventure/game/model-package.json").read_text())["model_fingerprint"],
        "validation": evaluate_split("validation", splits["validation"], model, quant,
                                     vocab, masks, all_rows, negatives, args.integer_prompts),
        "test": evaluate_split("test", splits["test"], model, quant, vocab, masks,
                               all_rows, negatives, args.integer_prompts),
        "sentence_table": False,
    }
    destination = ROOT / "build/reports/masked-evaluation.json"
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
