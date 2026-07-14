#!/usr/bin/env python3
"""Train and compare the feasible Moon Below narration models.

Candidate selection is performed with the fake-quantized PyTorch graph.  Every
candidate is also exported through the integer quantizer; the selected graph is
then evaluated separately by the native/Game Boy parity and latency gates.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
import sys
import time

import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, TensorDataset

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "adventure" / "game" / "data"
OUT = ROOT / "adventure" / "game" / "experiments"
sys.path.insert(0, str(ROOT))

from adventure.train_adventure import (  # noqa: E402
    AdventureModel, CTX, SEED, parameter_count, quantize, tensors,
)


# Seventeen low-value visible synonyms/location nouns collapse without touching
# the structured prompt vocabulary.  This is the planned 205-token experiment,
# not the release vocabulary unless its quality is competitive.
PRUNE_MAP = {
    "archive": "room", "bones": "room", "brass": "lamp",
    "breath": "sound", "cellar": "room", "court": "room",
    "dead": "old", "dome": "room", "drain": "water",
    "flame": "light", "glass": "lens", "hall": "room",
    "morning": "light", "roost": "room", "shrine": "room",
    "stair": "room", "wet": "water",
}

CANDIDATES = (
    ("d24-f32-v215", 24, 32, True),
    ("d24-f32-v232", 24, 32, False),
    ("d24-f40-v232", 24, 40, False),
    ("d28-f40-v232", 28, 40, False),
)


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def mapped_rows(rows: list[dict], pruned: bool) -> list[dict]:
    if not pruned:
        return rows
    result = []
    for row in rows:
        copy = dict(row)
        copy["narration"] = [PRUNE_MAP.get(token, token) for token in row["narration"]]
        result.append(copy)
    return result


def candidate_vocab(full_vocab: list[str], pruned: bool) -> list[str]:
    removed = set(PRUNE_MAP) if pruned else set()
    vocab = [token for token in full_vocab if token not in removed]
    expected = 215 if pruned else 232
    if len(vocab) != expected:
        raise ValueError(f"candidate vocabulary is {len(vocab)}, expected {expected}")
    return vocab


def packed_storage_bytes(vocab: int, dim: int, hidden: int) -> int:
    # int16 embeddings; int8 matrices; int32 biases; 64-entry uint8 exp LUT.
    embeddings = 2 * (vocab + CTX) * dim
    matrices = 4 * dim * dim + 2 * dim * hidden + vocab * dim
    biases = 4 * (4 * dim + hidden + dim + vocab)
    return embeddings + matrices + biases + 64


def workspace_bytes(vocab: int, dim: int, hidden: int) -> int:
    # Conservative live inference buffers: K/V cache, residual/Q/K/V/attention,
    # FFN activation, logits, token context, masks, and fixed bookkeeping.
    return (CTX * dim * 4 + dim * 12 + hidden * 2 + vocab * 3 + CTX + 128)


def vocabulary_fingerprint(vocab: list[str]) -> str:
    payload = "\n".join(vocab).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


def output_ids(vocab: list[str]) -> list[int]:
    return [i for i, token in enumerate(vocab)
            if not token.startswith(("ROOM_", "LIGHT_", "THREAT_", "CONDITION_",
                                     "ITEM_", "LOCAL_", "ACTION_", "OUTCOME_", "MOOD_"))
            and token not in ("<pad>", "<bos>")]


@torch.no_grad()
def generate_batch(model: AdventureModel, prompts: list[list[int]], vocab: list[str],
                   sample_seed: int | None = None) -> list[list[int]]:
    """Generate with only format/lexical constraints, never phrase tables."""
    device = next(model.parameters()).device
    sequences = torch.tensor(prompts, dtype=torch.long, device=device)
    eos = vocab.index("<eos>")
    period = vocab.index(".")
    allowed = torch.zeros(len(vocab), dtype=torch.bool, device=device)
    allowed[output_ids(vocab)] = True
    outputs: list[list[int]] = [[] for _ in prompts]
    ended = torch.zeros(len(prompts), dtype=torch.bool, device=device)
    generator = None
    if sample_seed is not None:
        generator = torch.Generator(device=device).manual_seed(sample_seed)

    # Ten visible tokens plus one final EOS prediction satisfies CTX=20.
    for step in range(11):
        logits = model(sequences, qat=True)[:, -1, :]
        mask = allowed[None, :].expand(len(prompts), -1).clone()
        mask[:, eos] = False
        if step < 4:
            mask[:, period] = False
        for i, words in enumerate(outputs):
            if ended[i]:
                mask[i, :] = False; mask[i, eos] = True
            elif words and words[-1] == period:
                mask[i, :] = False; mask[i, eos] = True
            elif step == 10:
                mask[i, :] = False; mask[i, eos] = True
            elif step == 9:
                mask[i, :] = False; mask[i, period] = True
        logits = logits.masked_fill(~mask, -1e9)
        if generator is None:
            selected = logits.argmax(dim=-1)
        else:
            top_values, top_ids = torch.topk(logits, k=4, dim=-1)
            probabilities = torch.softmax(top_values / 0.85, dim=-1)
            choices = torch.multinomial(probabilities, 1, generator=generator).squeeze(1)
            selected = top_ids.gather(1, choices[:, None]).squeeze(1)
        for i, token in enumerate(selected.tolist()):
            if not ended[i]:
                if token == eos:
                    ended[i] = True
                else:
                    outputs[i].append(token)
        sequences = torch.cat((sequences, selected[:, None]), dim=1)
        if bool(ended.all()):
            break
    return outputs


def build_semantic_refs(all_rows: list[dict], stoi: dict[str, int]) -> tuple[dict, dict]:
    by_prompt: dict[tuple[str, ...], set[tuple[int, ...]]] = defaultdict(set)
    by_outcome: dict[str, set[tuple[int, ...]]] = defaultdict(set)
    for row in all_rows:
        narration = tuple(stoi[token] for token in row["narration"])
        by_prompt[tuple(row["prompt"])].add(narration)
        by_outcome[row["outcome"]].add(narration)
    return by_prompt, by_outcome


@torch.no_grad()
def evaluate_model(model: AdventureModel, rows: list[dict], all_valid: list[dict],
                   contradictions: list[dict], vocab: list[str]) -> dict:
    stoi = {token: i for i, token in enumerate(vocab)}
    x, y = tensors(rows, stoi)
    loader = DataLoader(TensorDataset(x, y), batch_size=256)
    correct = total = 0
    for xb, yb in loader:
        prediction = model(xb, qat=True).argmax(-1)
        supervised = yb != -100
        correct += int(((prediction == yb) & supervised).sum())
        total += int(supervised.sum())

    prompt_rows: dict[tuple[str, ...], dict] = {}
    for row in rows:
        prompt_rows.setdefault(tuple(row["prompt"]), row)
    prompts = list(prompt_rows)
    prompt_ids = [[stoi[token] for token in prompt] for prompt in prompts]
    generated: list[list[int]] = []
    for offset in range(0, len(prompts), 256):
        generated.extend(generate_batch(model, prompt_ids[offset:offset + 256], vocab))

    exact_refs, outcome_refs = build_semantic_refs(all_valid, stoi)
    contradiction_refs: dict[tuple[str, ...], set[tuple[int, ...]]] = defaultdict(set)
    for row in contradictions:
        try:
            value = tuple(stoi[token] for token in row["narration"])
        except KeyError:
            continue
        contradiction_refs[tuple(row["prompt"])].add(value)

    exact = semantic = contradicted = malformed = ending_semantic = ending_count = 0
    route_semantic = route_count = 0
    per_outcome: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    unique = set()
    for prompt, output in zip(prompts, generated):
        row = prompt_rows[prompt]
        value = tuple(output)
        outcomes = {r["outcome"] for r in rows if tuple(r["prompt"]) == prompt}
        is_exact = value in exact_refs[prompt]
        is_semantic = any(value in outcome_refs[outcome] for outcome in outcomes)
        exact += is_exact; semantic += is_semantic
        contradicted += value in contradiction_refs.get(prompt, set())
        malformed += not (4 <= len(output) <= 10 and output[-1] == stoi["."])
        unique.add(value)
        for outcome in outcomes:
            per_outcome[outcome][0] += is_semantic
            per_outcome[outcome][1] += 1
        if any(outcome.startswith("ENDING_") for outcome in outcomes):
            ending_semantic += is_semantic; ending_count += 1
        if not row["route_group"].startswith("policy_"):
            route_semantic += is_semantic; route_count += 1

    # Repeated-state sampling checks that masks leave wording choices to the model.
    diversity_prompts = prompt_ids[:128]
    sample_sets = [set() for _ in diversity_prompts]
    sample_valid = sample_total = 0
    for repeat in range(4):
        sampled = generate_batch(model, diversity_prompts, vocab, SEED + repeat)
        for i, output in enumerate(sampled):
            value = tuple(output); sample_sets[i].add(value); sample_total += 1
            outcomes = {r["outcome"] for r in rows
                        if tuple(r["prompt"]) == prompts[i]}
            sample_valid += any(value in outcome_refs[outcome] for outcome in outcomes)

    count = len(prompts)
    macro = sum(values[0] / values[1] for values in per_outcome.values()) / len(per_outcome)
    return {
        "token_accuracy": correct / total,
        "exact_match": exact / count,
        "semantic_consistency": semantic / count,
        "state_inconsistency_rate": 1 - semantic / count,
        "known_contradiction_rate": contradicted / count,
        "malformed_output_rate": malformed / count,
        "held_out_state_validity": semantic / count,
        "held_out_route_validity": route_semantic / route_count if route_count else None,
        "ending_transition_validity": ending_semantic / ending_count if ending_count else None,
        "macro_outcome_validity": macro,
        "unique_greedy_responses": len(unique),
        "repeated_state_unique_mean": sum(map(len, sample_sets)) / len(sample_sets),
        "sampled_semantic_consistency": sample_valid / sample_total,
        "evaluated_prompts": count,
        "evaluated_outcomes": len(per_outcome),
        "ending_prompts": ending_count,
        "route_holdout_prompts": route_count,
    }


def train_candidate(name: str, dim: int, hidden: int, pruned: bool, epochs: int,
                    resume: bool,
                    full_vocab: list[str], base_rows: dict[str, list[dict]],
                    base_contradictions: list[dict]) -> dict:
    vocab = candidate_vocab(full_vocab, pruned)
    rows = {key: mapped_rows(value, pruned) for key, value in base_rows.items()}
    contradictions = mapped_rows(base_contradictions, pruned)
    stoi = {token: i for i, token in enumerate(vocab)}
    x, y = tensors(rows["train"], stoi)
    seed = SEED + dim * 100 + hidden + len(vocab)
    torch.manual_seed(seed); random.seed(seed)
    model = AdventureModel(len(vocab), dim, hidden)
    # The production column-major LR35902 kernel uses exact signed-magnitude
    # six-bit internal weights; only the vocabulary head remains int8.
    model.block.weight_bits = 6
    directory = OUT / name
    prior_epochs = 0
    if resume:
        model.load_state_dict(torch.load(directory / "model.pt", map_location="cpu",
                                         weights_only=True))
        metrics_path = directory / "metrics.json"
        if metrics_path.exists():
            prior_epochs = json.loads(metrics_path.read_text(encoding="utf-8")).get("epochs", 0)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3 if resume else 3e-3,
                                  weight_decay=1e-4)
    loader = DataLoader(TensorDataset(x, y), batch_size=128, shuffle=True,
                        generator=torch.Generator().manual_seed(seed))
    started = time.perf_counter()
    model.train()
    final_loss = 0.0
    for epoch in range(epochs):
        qat = epoch >= epochs - max(10, epochs // 3)
        for xb, yb in loader:
            logits = model(xb, qat=qat)
            loss = F.cross_entropy(logits.reshape(-1, len(vocab)), yb.reshape(-1),
                                   ignore_index=-100)
            optimizer.zero_grad(); loss.backward(); optimizer.step()
            final_loss = float(loss.detach())
    model.eval()
    all_valid = rows["train"] + rows["validation"] + rows["test"]
    metrics = evaluate_model(model, rows["validation"], all_valid, contradictions, vocab)

    calibration = []
    for row in rows["train"][:192] + rows["validation"][:64]:
        calibration.append([stoi[token] for token in row["prompt"] + row["narration"]][:CTX])
    graph = quantize(model, dim, hidden, calibration, len(vocab), block_weight_bits=6)
    elapsed = time.perf_counter() - started
    metrics.update({
        "candidate": name, "dim": dim, "ffn_dim": hidden,
        "vocabulary_size": len(vocab), "context": CTX,
        "parameters": parameter_count(len(vocab), dim, hidden),
        "packed_model_bytes": packed_storage_bytes(len(vocab), dim, hidden),
        "conservative_workspace_bytes": workspace_bytes(len(vocab), dim, hidden),
        "vocabulary_fingerprint": vocabulary_fingerprint(vocab),
        "epochs": prior_epochs + epochs, "fine_tune_epochs": epochs if resume else 0,
        "final_batch_loss": final_loss,
        "host_training_and_evaluation_seconds": elapsed,
        "output_rows_without_masks": len(vocab),
        "internal_weight_bits": 6, "head_weight_bits": 8,
    })
    directory.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), directory / "model.pt")
    (directory / "model_quant.json").write_text(json.dumps(graph) + "\n", encoding="utf-8")
    (directory / "vocab.json").write_text(json.dumps({"tokens": vocab}, indent=2) + "\n",
                                           encoding="utf-8")
    (directory / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n",
                                             encoding="utf-8")
    print(json.dumps(metrics), flush=True)
    return metrics


def requantize_candidate(name: str, dim: int, hidden: int, pruned: bool,
                         full_vocab: list[str],
                         base_rows: dict[str, list[dict]]) -> None:
    """Rebuild an integer graph from a saved candidate without retraining it."""
    vocab = candidate_vocab(full_vocab, pruned)
    rows = {key: mapped_rows(value, pruned) for key, value in base_rows.items()}
    stoi = {token: i for i, token in enumerate(vocab)}
    model = AdventureModel(len(vocab), dim, hidden)
    model.block.weight_bits = 6
    directory = OUT / name
    model.load_state_dict(torch.load(directory / "model.pt", map_location="cpu",
                                     weights_only=True))
    model.eval()
    calibration = [
        [stoi[token] for token in row["prompt"] + row["narration"]][:CTX]
        for row in rows["train"][:192] + rows["validation"][:64]
    ]
    graph = quantize(model, dim, hidden, calibration, len(vocab),
                     block_weight_bits=6)
    (directory / "model_quant.json").write_text(json.dumps(graph) + "\n",
                                                  encoding="utf-8")
    print(json.dumps({"requantized": name, "attention_dshift":
                      graph["attn"]["dshift"]}), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=35)
    parser.add_argument("--threads", type=int, default=1,
                        help="small matrices are faster without CPU thread oversubscription")
    parser.add_argument("--candidate", action="append", choices=[c[0] for c in CANDIDATES])
    parser.add_argument("--resume", action="store_true",
                        help="fine-tune an existing candidate with a lower learning rate")
    parser.add_argument("--select-only", action="store_true",
                        help="rebuild the comparison summary from saved metrics")
    parser.add_argument("--requantize-only", action="store_true",
                        help="rebuild saved integer graphs without retraining")
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    full_vocab = json.loads((DATA / "vocab.json").read_text(encoding="utf-8"))["tokens"]
    rows = {split: load_jsonl(DATA / f"{split}.jsonl")
            for split in ("train", "validation", "test")}
    contradictions = load_jsonl(DATA / "contradictions.jsonl")
    OUT.mkdir(parents=True, exist_ok=True)
    selected_names = set(args.candidate or [c[0] for c in CANDIDATES])
    if args.select_only and args.requantize_only:
        parser.error("--select-only and --requantize-only are mutually exclusive")
    if args.requantize_only:
        for candidate in CANDIDATES:
            if candidate[0] in selected_names:
                requantize_candidate(*candidate, full_vocab, rows)
        metrics = [json.loads((OUT / candidate[0] / "metrics.json").read_text(encoding="utf-8"))
                   for candidate in CANDIDATES if candidate[0] in selected_names]
    elif args.select_only:
        metrics = [json.loads((OUT / candidate[0] / "metrics.json").read_text(encoding="utf-8"))
                   for candidate in CANDIDATES if candidate[0] in selected_names]
    else:
        metrics = [train_candidate(*candidate, args.epochs, args.resume,
                                   full_vocab, rows, contradictions)
                   for candidate in CANDIDATES if candidate[0] in selected_names]
    # Prefer semantics first.  Within two points of the best semantic score,
    # balance deterministic and sampled validity, exactness, and ending
    # behavior.  Final release validity is measured again with the required
    # semantic candidate masks and the integer graph.
    best_semantic = max(item["semantic_consistency"] for item in metrics)
    eligible = [item for item in metrics
                if item["semantic_consistency"] >= best_semantic - 0.02
                and item["ending_transition_validity"] >= 0.80
                and item["held_out_route_validity"] >= 0.70
                and item["macro_outcome_validity"] >= 0.89]
    if not eligible:
        raise RuntimeError("no candidate satisfies the ending and route validity gates")
    for item in metrics:
        item["quality_score"] = sum((item["semantic_consistency"], item["exact_match"],
                                     item["sampled_semantic_consistency"],
                                     item["ending_transition_validity"])) / 4
    best_quality = max(item["quality_score"] for item in eligible)
    selected = min((item for item in eligible
                    if item["quality_score"] >= best_quality - 0.01),
                   key=lambda item: item["packed_model_bytes"])
    report = {
        "schema": "moon-below-model-experiments-v1",
        "dataset_fingerprint": hashlib.sha256((DATA / "split-manifest.json").read_bytes()).hexdigest().upper(),
        "candidates": metrics,
        "selection_rule": "within 2 points of best raw semantics; >=80% raw ending, >=70% raw held-out route, and >=89% macro-outcome validity; within 1 point of best composite quality, then smallest package; production masked integer, specificity, diversity, and counterfactual gates follow",
        "selection": selected,
        "notes": {
            "quality_graph": "fake-quantized PyTorch; selected integer graph is checked separately",
            "tied_head": "not evaluated because the cartridge runtime requires an untied int8 output matrix",
            "constraints": "format/lexical masks only; no sentence or phrase table",
        },
    }
    (OUT / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"selected {selected['candidate']}", flush=True)


if __name__ == "__main__":
    main()
