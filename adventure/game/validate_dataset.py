#!/usr/bin/env python3
"""Validate reachability, split hygiene, vocabulary, and contradiction labels."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from adventure.game.generate_dataset import validate_record  # noqa: E402


DEFAULT_DATA = Path(__file__).resolve().parent / "data"


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def validate(data: Path) -> dict:
    vocab = json.loads((data / "vocab.json").read_text(encoding="utf-8"))["tokens"]
    vocab_set = set(vocab)
    if len(vocab) != len(vocab_set) or len(vocab) > 232:
        raise ValueError("vocabulary is duplicate or above review ceiling")
    splits = {name: load_jsonl(data / f"{name}.jsonl") for name in ("train", "validation", "test")}
    valid = [record for rows in splits.values() for record in rows]
    negatives = load_jsonl(data / "contradictions.jsonl")
    if len(valid) != 15_000 or len(negatives) != 3_000:
        raise ValueError("dataset size contract failed")
    ids = [record["example_id"] for record in valid + negatives]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate example ID")

    group_splits = defaultdict(set)
    family_by_outcome = defaultdict(set)
    outcome_counts = Counter()
    for split, rows in splits.items():
        for record in rows:
            validate_record(record, vocab_set)
            if not record["semantic_valid"] or record["claimed_outcome"] != record["outcome"]:
                raise ValueError("valid record failed semantic validator")
            group = (record["pre_state_hex"], record["action"], record["outcome"], record["paraphrase_family"])
            group_splits[group].add(split)
            family_by_outcome[record["outcome"]].add(record["paraphrase_family"])
            outcome_counts[record["outcome"]] += 1
    leaking = [group for group, names in group_splits.items() if len(names) != 1]
    if leaking:
        raise ValueError(f"{len(leaking)} state/paraphrase groups leak across splits")
    if any(len(families) < 3 for families in family_by_outcome.values()):
        raise ValueError("an outcome has fewer than three paraphrase lineages")
    for outcome in ("ENDING_FLED", "ENDING_BIND", "ENDING_TURN", "ENDING_SEVER", "ENDING_CLAIM"):
        if outcome_counts[outcome] < 120:
            raise ValueError(f"ending coverage below 120: {outcome}")

    rejected = 0
    for record in negatives:
        validate_record(record, vocab_set)
        if record["semantic_valid"] or record["claimed_outcome"] == record["outcome"]:
            raise ValueError("controlled contradiction was accepted")
        rejected += 1

    manifest = json.loads((data / "split-manifest.json").read_text(encoding="utf-8"))
    for name in ("train", "validation", "test", "contradictions"):
        path = data / (f"{name}.jsonl" if name != "contradictions" else "contradictions.jsonl")
        if sha256(path) != manifest["sha256"][name]:
            raise ValueError(f"hash mismatch: {name}")
    if len(manifest["route_holdouts"]) < 12:
        raise ValueError("fewer than twelve route-level holdouts")
    return {
        "valid_records": len(valid), "contradictions_rejected": rejected,
        "vocabulary_size": len(vocab), "outcomes": len(outcome_counts),
        "split_counts": {name: len(rows) for name, rows in splits.items()},
        "route_holdouts": len(manifest["route_holdouts"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    args = parser.parse_args()
    report = validate(args.data)
    print("Moon Below dataset validation PASS: " + json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
