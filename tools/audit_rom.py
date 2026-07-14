#!/usr/bin/env python3
"""Audit a DMGFormer ROM for identity, model layout, strings, and phrase tables."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]


def ascii_strings(data: bytes, minimum: int = 4) -> list[str]:
    return [match.group().decode("ascii") for match in
            re.finditer(rb"[ -~]{%d,}" % minimum, data)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("rom", type=Path, nargs="?", default=ROOT / "gb/moon-below.gb")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--vocab", type=Path, default=ROOT / "adventure/vocab.json")
    parser.add_argument("--data", type=Path, default=ROOT / "adventure/data")
    parser.add_argument("--manifest", type=Path,
                        default=ROOT / "build/reports/manifest.json")
    args = parser.parse_args()
    data = args.rom.read_bytes(); strings = ascii_strings(data)
    vocab = json.loads(args.vocab.read_text())["tokens"]
    vocab_set = {token for token in vocab if len(token) >= 4}
    references = []
    for split in ("train", "validation", "test"):
        split_path = args.data / f"{split}.jsonl"
        if not split_path.exists():
            continue
        for line in split_path.read_text().splitlines():
            narration = " ".join(json.loads(line)["narration"])
            references.append(narration)
    references = sorted(set(references))
    demo_sentences = ["the cellar waits in silence .", "cold shadows fill the cellar .",
                      "the room waits in silence .", "cold shadows fill the room ."]
    found_references = [sentence for sentence in references if sentence.encode() in data]
    found_demos = [sentence for sentence in demo_sentences if sentence.encode() in data]
    map_path = args.rom.with_suffix(".map")
    suspicious_symbols = []
    if map_path.exists():
        for token in re.findall(r"_[A-Za-z0-9_]+", map_path.read_text(errors="ignore")):
            if any(word in token.lower() for word in ("sentence_table", "phrase_table",
                                                       "narration_table", "response_table")):
                suspicious_symbols.append(token)
    manifest = json.loads(args.manifest.read_text()) if args.manifest.exists() else {}
    header = (ROOT / "gb/src/model_weights.h").read_text()
    parameter_match = re.search(r"MODEL_PARAMETER_COUNT\s+(\d+)", header)
    vocab_match = re.search(r"#define VOCAB\s+(\d+)", header)
    acceptable_ui = sorted({value for value in strings if any(marker in value for marker in
        ("INSPECTION", "MODEL", "BUILD", "SEED", "ACTION", "SELECT", "CANDIDATES",
         "ATTN", "START", "LOOK", "LISTEN", "TAKE", "OPEN", "TOUCH", "WAKE"))})
    vocabulary_strings = sorted({value for value in strings if value in vocab_set})
    payload = {
        "schema": "dmgformer-rom-audit-v1",
        "rom": str(args.rom), "sha256": hashlib.sha256(data).hexdigest().upper(),
        "size_bytes": len(data), "allocated_banks": len(data) // 16384,
        "model": {"parameter_count": int(parameter_match.group(1)) if parameter_match else None,
                  "vocabulary_size": int(vocab_match.group(1)) if vocab_match else None,
                  "storage_bytes": manifest.get("storage_bytes"),
                  "regions": manifest.get("placements", [])},
        "sampling": {"strategy": "seeded constrained sentence-start sampling",
                     "k": 2,
                     "continuation": "greedy from the sampled first token",
                     "temperature": "balanced rank weights 8/4",
                     "prng": "xorshift16", "greedy_reference_available": True},
        "attention_display": {"normal_gameplay": False,
                              "inspection_heatmap": False,
                              "inspection_checksum": any("ATTN CHECK" in s for s in strings),
                              "source": "captured inference attention row; checksum shown in proof mode"},
        "strings": {"acceptable_ui": acceptable_ui,
                    "vocabulary_entries": vocabulary_strings,
                    "complete_reference_narrations_found": found_references,
                    "complete_demo_sentences_found": found_demos},
        "sentence_table_symbols": sorted(set(suspicious_symbols)),
        "pass": not found_references and not found_demos and not suspicious_symbols,
    }
    text = json.dumps(payload, indent=2)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text + "\n")
    print(text)
    if not payload["pass"]:
        raise SystemExit("ROM audit failed: complete narration or sentence-table marker found")


if __name__ == "__main__": main()
