#!/usr/bin/env python3
"""Audit Moon Below narration, data, masks, counterfactuals, and ablations."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from difflib import SequenceMatcher
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import sys

import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "train"))

from adventure.train_adventure import AdventureModel  # noqa: E402
from adventure.game.evaluate_masks import (  # noqa: E402
    allowed_ids, load_jsonl, profile, references, semantic_surface,
)
from adventure.game.generate_dataset import (  # noqa: E402
    ITEM_WORD, LOCAL_WORD, ROOM_WORD,
)

DATA = ROOT / "adventure/game/data"
MODEL = ROOT / "adventure/game/experiments/d24-f32-v232"
REPORTS = ROOT / "build/reports"

ROOM_NOUNS = set(ROOM_WORD.values()) | {"observatory"}
LOCAL_NOUNS = set(LOCAL_WORD.values()) - {"shadow"}
ITEM_NOUNS = set(ITEM_WORD.values()) - {"shadow"}
THREAT_NOUNS = {"warden", "chain", "iron", "steps"}
CONTEXT_NOUNS = ROOM_NOUNS | LOCAL_NOUNS | ITEM_NOUNS | THREAT_NOUNS
GENERIC = {"shadow", "room", "sound", "silence", "no"}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def xorshift16(value: int) -> int:
    value = value or 1
    value ^= (value << 7) & 0xFFFF
    value ^= value >> 9
    value ^= (value << 8) & 0xFFFF
    return value & 0xFFFF


def normalize(tokens: tuple[str, ...] | list[str]) -> str:
    return " ".join("<context>" if token in CONTEXT_NOUNS else token
                    for token in tokens)


def specificity(prompt: tuple[str, ...], words: tuple[str, ...]) -> dict:
    room = ROOM_WORD[prompt[0][5:]]
    local = LOCAL_WORD[prompt[5][6:]]
    item = ITEM_WORD[prompt[4][5:]]
    near = prompt[2] in {"THREAT_NEAR", "THREAT_COLLISION", "THREAT_ECHO"}
    room_hit = room in words or (prompt[0] == "ROOM_OBSERVATORY_DOME" and "observatory" in words)
    local_hit = local != "shadow" and local in words
    item_hit = item != "shadow" and item in words
    threat_hit = near and bool(set(words) & THREAT_NOUNS)
    relevant = [room_hit]
    if local != "shadow": relevant.append(local_hit)
    if item != "shadow": relevant.append(item_hit)
    if near: relevant.append(threat_hit)
    hits = sum(relevant)
    return {
        "room_specificity": float(room_hit),
        "local_object_specificity": float(local_hit),
        "item_specificity": float(item_hit),
        "threat_specificity": float(threat_hit),
        "context_feature_recall": hits / len(relevant),
        "state_bearing": bool(set(words) & CONTEXT_NOUNS),
        "generic_only": not bool((set(words) & CONTEXT_NOUNS) - GENERIC),
    }


def entropy(scores: list[float]) -> float:
    values = torch.tensor(scores, dtype=torch.float64)
    probabilities = torch.softmax(values, 0)
    return float(-(probabilities * torch.log2(probabilities.clamp_min(1e-30))).sum())


@torch.no_grad()
def generate(model: AdventureModel, prompt: tuple[str, ...], seed: int,
             stoi: dict[str, int], vocab: list[str], masks: dict) -> dict:
    sequence = torch.tensor([[stoi[token] for token in prompt]], dtype=torch.long)
    output: list[int] = []
    trace = []
    initial_seed = seed
    for position in range(10):
        logits = model(sequence, qat=True)[0, -1]
        allowed = sorted(allowed_ids(prompt, position, masks, stoi, output))
        ranked = sorted(allowed, key=lambda token: (-float(logits[token]), token))
        k = min(2 if position == 0 else 1, len(ranked))
        candidates = ranked[:k]
        selected = candidates[0]
        before = seed
        if len(candidates) > 1:
            seed = xorshift16(seed)
            selected = candidates[0] if seed % 12 < 8 else candidates[1]
        trace.append({
            "position": position,
            "active_mask": [vocab[token] for token in allowed],
            "candidate_count": len(allowed),
            "candidate_entropy_bits": entropy([float(logits[token]) for token in allowed]),
            "ranked_candidates": [
                {"token": vocab[token], "score": float(logits[token])}
                for token in ranked[:4]
            ],
            "seed_before": before,
            "seed_after": seed,
            "sampled_token": vocab[selected],
        })
        output.append(selected)
        sequence = torch.cat((sequence, torch.tensor([[selected]])), 1)
        if selected == stoi["."]:
            break
    words = tuple(vocab[token] for token in output)
    return {
        "prompt": list(prompt),
        "prompt_ids": [stoi[token] for token in prompt],
        "seed": initial_seed,
        "final_seed": seed,
        "trace": trace,
        "narration_tokens": list(words),
        "narration": " ".join(words),
        "specificity": specificity(prompt, words),
    }


def diverse_prompts(rows: list[dict], per_action: int = 10) -> dict[str, list[tuple[str, ...]]]:
    by_action: dict[str, list[tuple[str, ...]]] = defaultdict(list)
    seen = set()
    for row in sorted(rows, key=lambda item: hashlib.sha256(item["example_id"].encode()).hexdigest()):
        if row.get("record_type") == "narrative_segment":
            continue
        prompt = tuple(row["prompt"])
        key = (row["action"], prompt)
        if key not in seen:
            seen.add(key); by_action[row["action"]].append(prompt)
    result = {}
    for action, prompts in by_action.items():
        chosen = []
        coverage = set()
        for prompt in prompts:
            features = {prompt[0], prompt[1], prompt[2], prompt[3], prompt[5], prompt[7]}
            if len(chosen) < per_action and (not chosen or features - coverage):
                chosen.append(prompt); coverage.update(features)
        result[action] = chosen[:per_action]
    return result


def duplicate_metrics(values: list[tuple[str, ...]]) -> dict:
    normalized = [normalize(value) for value in values]
    exact_counts = Counter(values)
    norm_counts = Counter(normalized)
    rng = random.Random(0x7B1)
    pairs = []
    if len(values) > 1:
        for _ in range(min(5000, len(values) * 8)):
            left, right = rng.sample(range(len(values)), 2)
            pairs.append(SequenceMatcher(None, normalized[left], normalized[right]).ratio())
    return {
        "samples": len(values),
        "unique": len(exact_counts),
        "exact_duplicate_rate": 1 - len(exact_counts) / max(1, len(values)),
        "normalized_duplicate_rate": 1 - len(norm_counts) / max(1, len(values)),
        "near_duplicate_pair_rate": (sum(value >= 0.86 for value in pairs) / len(pairs)) if pairs else 0.0,
        "dominant_template_frequency": max(norm_counts.values(), default=0) / max(1, len(values)),
        "dominant_templates": norm_counts.most_common(5),
    }


def mean_metric(records: list[dict], key: str) -> float:
    values = [record["specificity"][key] for record in records]
    return statistics.mean(values) if values else 0.0


def changed_fraction(pairs: list[tuple[tuple[str, ...], tuple[str, ...]]], model,
                     stoi, vocab, masks) -> dict:
    changed = normalized_changed = 0
    examples = []
    for index, (left, right) in enumerate(pairs[:80]):
        a = generate(model, left, 0x7100 + index, stoi, vocab, masks)
        b = generate(model, right, 0x7100 + index, stoi, vocab, masks)
        va, vb = tuple(a["narration_tokens"]), tuple(b["narration_tokens"])
        changed += va != vb
        normalized_changed += normalize(va) != normalize(vb)
        if len(examples) < 8:
            examples.append({"left": a, "right": b})
    count = min(80, len(pairs))
    return {
        "pairs": count,
        "different_state_divergence": changed / count if count else None,
        "cross_state_distinguishability": normalized_changed / count if count else None,
        "examples": examples,
    }


def counterfactual_pairs(prompts: list[tuple[str, ...]], slot: int) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    grouped: dict[tuple[str, ...], list[tuple[str, ...]]] = defaultdict(list)
    for prompt in prompts:
        key = prompt[:slot] + ("<changed>",) + prompt[slot + 1:]
        grouped[key].append(prompt)
    result = []
    for group in grouped.values():
        unique = list(dict.fromkeys(group))
        if len(unique) > 1:
            result.append((unique[0], unique[-1]))
    return result


def dataset_audit(rows: list[dict]) -> dict:
    normal = [row for row in rows if row.get("record_type") != "narrative_segment"]
    report = {
        "records": len(rows),
        "normal_transition_records": len(normal),
        "narrative_segment_records": len(rows) - len(normal),
        "exact_duplicate_rate": 1 - len({tuple(row["narration"]) for row in rows}) / len(rows),
        "by_action": {},
        "by_room": dict(Counter(row["prompt"][0] for row in normal)),
        "by_outcome": dict(Counter(row["outcome"] for row in rows)),
        "by_threat": dict(Counter(row["prompt"][2] for row in normal)),
        "by_local": dict(Counter(row["prompt"][5] for row in normal)),
        "first_tokens": dict(Counter(row["narration"][0] for row in rows).most_common()),
        "generic_negative_rate": statistics.mean(
            any(token in {"no", "silence", "shadow"} for token in row["narration"])
            for row in normal),
    }
    for action in sorted({row["action"] for row in normal}):
        subset = [tuple(row["narration"]) for row in normal if row["action"] == action]
        report["by_action"][action] = duplicate_metrics(subset)
    return report


def write_reports(report: dict) -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "model-audit.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", type=Path, default=MODEL)
    args = parser.parse_args()
    torch.set_num_threads(1)
    vocab = json.loads((args.model_dir / "vocab.json").read_text(encoding="utf-8"))["tokens"]
    stoi = {token: index for index, token in enumerate(vocab)}
    splits = {name: load_jsonl(DATA / f"{name}.jsonl") for name in ("train", "validation", "test")}
    rows = splits["train"] + splits["validation"] + splits["test"]
    negatives = load_jsonl(DATA / "contradictions.jsonl")
    masks = profile(splits["train"], stoi)
    graph = json.loads((args.model_dir / "model_quant.json").read_text(encoding="utf-8"))
    model = AdventureModel(len(vocab), graph["dims"]["DIM"], graph["dims"]["FFN_DIM"])
    model.block.weight_bits = 6
    model.load_state_dict(torch.load(args.model_dir / "model.pt", weights_only=True))
    model.eval()

    prompts_by_action = diverse_prompts(rows)
    detailed = []
    same_state = []
    per_action = {}
    outcome_refs = references(rows, stoi, "outcome")
    negative_refs = references(negatives, stoi, "prompt")
    contradiction_count = 0
    for action, prompts in sorted(prompts_by_action.items()):
        action_records = []
        uniques = []
        for prompt_index, prompt in enumerate(prompts):
            variants = []
            for repeat in range(4):
                record = generate(model, prompt, 0x7B10 + prompt_index * 17 + repeat,
                                  stoi, vocab, masks)
                action_records.append(record); detailed.append(record)
                variants.append(tuple(record["narration_tokens"]))
                contradiction_count += variants[-1] in negative_refs.get(prompt, set())
            uniques.append(len(set(variants)))
        same_state.extend(uniques)
        values = [tuple(record["narration_tokens"]) for record in action_records]
        per_action[action] = {
            **duplicate_metrics(values),
            "same_state_unique_mean": statistics.mean(uniques),
            "context_feature_recall": mean_metric(action_records, "context_feature_recall"),
        }

    all_prompt_list = list(dict.fromkeys(prompt for prompts in prompts_by_action.values() for prompt in prompts))
    counterfactual = {
        "room": changed_fraction(counterfactual_pairs(all_prompt_list, 0), model, stoi, vocab, masks),
        "light": changed_fraction(counterfactual_pairs(all_prompt_list, 1), model, stoi, vocab, masks),
        "threat": changed_fraction(counterfactual_pairs(all_prompt_list, 2), model, stoi, vocab, masks),
        "condition": changed_fraction(counterfactual_pairs(all_prompt_list, 3), model, stoi, vocab, masks),
        "local": changed_fraction(counterfactual_pairs(all_prompt_list, 5), model, stoi, vocab, masks),
    }

    listen_prompts = list(dict.fromkeys(
        tuple(row["prompt"]) for row in rows if row["action"] == "LISTEN"))
    listen_records = []
    listen_unique = []
    for index, prompt in enumerate(listen_prompts):
        variants = [generate(model, prompt, 0x5100 + index * 5 + repeat,
                             stoi, vocab, masks) for repeat in range(4)]
        listen_records.extend(variants)
        listen_unique.append(len({tuple(record["narration_tokens"]) for record in variants}))
    listen_values = [tuple(record["narration_tokens"]) for record in listen_records]
    far_near_pairs = []
    far_groups = {}
    for prompt in listen_prompts:
        key = (prompt[0], prompt[1], prompt[3], prompt[4], prompt[5])
        if prompt[7] == "OUTCOME_LISTEN_FAR": far_groups[key] = prompt
        elif prompt[7] == "OUTCOME_LISTEN_NEAR" and key in far_groups:
            far_near_pairs.append((far_groups[key], prompt))
    listen_report = {
        "unique_prompts": len(listen_prompts),
        "samples": len(listen_records),
        "rooms": len({prompt[0] for prompt in listen_prompts}),
        "same_state_unique_mean": statistics.mean(listen_unique),
        "room_specificity": mean_metric(listen_records, "room_specificity"),
        "local_object_specificity": mean_metric(listen_records, "local_object_specificity"),
        "threat_specificity": mean_metric(
            [record for record in listen_records if record["prompt"][2] in {"THREAT_NEAR", "THREAT_ECHO", "THREAT_COLLISION"}],
            "threat_specificity"),
        "generic_only_rate": statistics.mean(record["specificity"]["generic_only"] for record in listen_records),
        "duplicates": duplicate_metrics(listen_values),
        "far_near": changed_fraction(far_near_pairs, model, stoi, vocab, masks),
        "matrix": listen_records,
    }

    counts = [step["candidate_count"] for record in detailed for step in record["trace"]]
    entropies = [step["candidate_entropy_bits"] for record in detailed for step in record["trace"]]
    determined = [all(step["candidate_count"] == 1 for step in record["trace"]) for record in detailed]
    semantic_masks = json.loads((ROOT / "build/reports/semantic-masks.json").read_text(encoding="utf-8"))
    mask_report = {
        "contract": semantic_masks["mask_contract"],
        "table_bytes": semantic_masks["table_bytes"],
        "candidate_count": {
            "minimum": min(counts), "median": statistics.median(counts), "maximum": max(counts),
            "single_percent": 100 * sum(value == 1 for value in counts) / len(counts),
            "two_percent": 100 * sum(value == 2 for value in counts) / len(counts),
            "four_plus_percent": 100 * sum(value >= 4 for value in counts) / len(counts),
        },
        "mean_candidate_entropy_bits": statistics.mean(entropies),
        "mask_only_determined_sentence_rate": statistics.mean(determined),
        "outcome_specific_position_conditioning": False,
    }

    baseline = (
        "ROOM_FLOODED_CELLAR", "LIGHT_DARK", "THREAT_STILL", "CONDITION_CLEAR",
        "ITEM_NONE", "LOCAL_NONE", "ACTION_LOOK", "OUTCOME_LOOK", "MOOD_WATCHFUL",
    )
    ablation_prompts = all_prompt_list[:64]
    ablations = defaultdict(list)
    for index, original in enumerate(ablation_prompts):
        variants = {
            "full": original,
            "without_room": baseline[:1] + original[1:],
            "without_threat": original[:2] + ("THREAT_STILL",) + original[3:],
            "without_local": original[:5] + ("LOCAL_NONE",) + original[6:],
            "action_only": baseline[:6] + (original[6],) + baseline[7:],
            "room_only": (original[0],) + baseline[1:],
        }
        for name, prompt in variants.items():
            record = generate(model, prompt, 0xAB10 + index, stoi, vocab, masks)
            ablations[name].append(specificity(original, tuple(record["narration_tokens"]))["context_feature_recall"])
    ablation_report = {name: {"context_specificity": statistics.mean(values)}
                       for name, values in ablations.items()}

    intro_prompts = []
    for outcome in ("INTRO_PLACE", "INTRO_WAKE", "INTRO_THREAT", "INTRO_GOAL"):
        intro_prompts.append(tuple(next(row["prompt"] for row in rows
                                        if row.get("segment_kind") == "INTRO" and row["outcome"] == outcome)))
    introductions = []
    for sample in range(100):
        segments = [generate(model, prompt, 0x1A00 + sample * 13 + index,
                             stoi, vocab, masks) for index, prompt in enumerate(intro_prompts)]
        texts = tuple(segment["narration"] for segment in segments)
        words = [set(segment["narration_tokens"]) for segment in segments]
        valid = ((words[0] & {"observatory", "dome"}) and (words[0] & {"eclipse", "moon"}) and
                 "wake" in words[1] and (words[1] & {"below", "under"}) and
                 "warden" in words[2] and "gate" in words[3] and
                 (words[3] & {"open", "bind"}) and (words[3] & {"morning", "eclipse"}))
        introductions.append({"segments": segments, "complete": texts, "required_facts": bool(valid)})
    complete_counts = Counter(item["complete"] for item in introductions)
    intro_report = {
        "sample_count": 100,
        "unique_complete": len(complete_counts),
        "dominant_complete_frequency": max(complete_counts.values()) / 100,
        "required_fact_pass_rate": statistics.mean(item["required_facts"] for item in introductions),
        "samples": introductions,
    }

    ending_rows = [row for row in rows if row.get("segment_kind") == "ENDING"]
    ending_prompts = {}
    for row in ending_rows:
        ending_prompts.setdefault(row["outcome"], {})[row["segment_index"]] = tuple(row["prompt"])
    endings = {
        outcome: [generate(model, segments[index], 0xE000 + number * 17 + index,
                           stoi, vocab, masks)
                  for index in range(3)]
        for number, (outcome, segments) in enumerate(sorted(ending_prompts.items()))
    }

    generation_report = {
        "samples": len(detailed),
        "same_state_unique_mean": statistics.mean(same_state),
        "context_feature_recall": mean_metric(detailed, "context_feature_recall"),
        "room_specificity": mean_metric(detailed, "room_specificity"),
        "threat_specificity": mean_metric(detailed, "threat_specificity"),
        "local_object_specificity": mean_metric(detailed, "local_object_specificity"),
        "generic_only_rate": statistics.mean(record["specificity"]["generic_only"] for record in detailed),
        "known_contradiction_rate": contradiction_count / len(detailed),
        "per_action": per_action,
        "records": detailed,
    }
    report = {
        "schema": "moon-below-model-audit-v1",
        "model": {
            "architecture": "D24/F32/CTX20/int6-internal/int8-head",
            "parameters": 15840,
            "vocabulary": len(vocab),
            "model_graph_sha256": digest(args.model_dir / "model_quant.json"),
            "vocabulary_sha256": digest(DATA / "vocab.json"),
            "dataset_card_sha256": digest(DATA / "dataset-card.json"),
        },
        "dataset": dataset_audit(rows),
        "mask": mask_report,
        "generation": generation_report,
        "listen": listen_report,
        "counterfactual": counterfactual,
        "ablations": ablation_report,
        "intro": intro_report,
        "endings": endings,
        "gates": {
            "listen_all_14_rooms": listen_report["rooms"] == 14,
            "listen_same_state_varies": listen_report["same_state_unique_mean"] >= 1.25,
            "listen_not_universal": listen_report["duplicates"]["dominant_template_frequency"] < 0.35,
            "mask_not_sentence_table": mask_report["mask_only_determined_sentence_rate"] < 0.10,
            "mask_choice": mask_report["candidate_count"]["four_plus_percent"] >= 50.0,
            "intro_facts": intro_report["required_fact_pass_rate"] == 1.0,
            "intro_not_dominated": intro_report["dominant_complete_frequency"] < 0.80,
            "no_known_contradictions": contradiction_count == 0,
            "full_beats_action_only": ablation_report["full"]["context_specificity"] > ablation_report["action_only"]["context_specificity"],
        },
    }
    report["pass"] = all(report["gates"].values())
    write_reports(report)
    print(json.dumps({"pass": report["pass"], "gates": report["gates"],
                      "listen": {key: listen_report[key] for key in
                                 ("unique_prompts", "rooms", "same_state_unique_mean")},
                      "mask": mask_report["candidate_count"],
                      "intro_unique": intro_report["unique_complete"]}, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
