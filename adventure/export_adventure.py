#!/usr/bin/env python3
"""Compile the selected trained adventure model into Game Boy ROM banks."""
from __future__ import annotations

import glob
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "train")); sys.path.insert(0, str(ROOT / "tools"))
from export_c import (emit_gb_storage, emit_model_header, emit_model_metadata,
                      emit_native_storage)
from model_compiler import bank_heatmap, compile_model
from quant_infer import QuantModel


def symbol(token: str) -> str:
    if token == ".": return "TOK_DOT"
    value = re.sub(r"[^A-Za-z0-9]+", "_", token).strip("_").upper()
    return "TOK_" + value


def emit_vocab(vocab: list[str]) -> tuple[str, str]:
    enum = [f"    {symbol(token)} = {index}," for index, token in enumerate(vocab)]
    header = "\n".join(["/* AUTO-GENERATED adventure vocabulary. */",
        "#ifndef VOCAB_H", "#define VOCAB_H", "#include <stdint.h>", "",
        f"#define VOCAB_SIZE {len(vocab)}", "typedef enum {", *enum,
        "} AdventureToken;", "extern const char *const vocab[VOCAB_SIZE];",
        "#endif", ""])
    source = "\n".join(["#pragma bank 1", "/* AUTO-GENERATED adventure vocabulary. */", '#include "vocab.h"',
        "", "const char *const vocab[VOCAB_SIZE] = {",
        *(f"    {json.dumps(token)}," for token in vocab), "};", ""])
    return header, source


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path,
                        default=ROOT / "adventure/game/experiments/d24-f32-v232/model_quant.json")
    parser.add_argument("--vocab", type=Path, default=ROOT / "adventure/vocab.json")
    parser.add_argument("--validation", type=Path,
                        default=ROOT / "adventure/data/validation.jsonl")
    parser.add_argument("--report-dir", type=Path,
                        default=ROOT / "build/reports")
    args = parser.parse_args()
    q = json.loads(args.model.read_text(encoding="utf-8"))
    vocab = json.loads(args.vocab.read_text(encoding="utf-8"))["tokens"]
    if len(vocab) != q["dims"]["VOCAB"]:
        raise SystemExit(f"vocabulary has {len(vocab)} tokens but graph requires {q['dims']['VOCAB']}")
    compiled = compile_model(q, "bank-aware")
    quant = QuantModel(q); index = {token: i for i, token in enumerate(vocab)}
    validation = [json.loads(line) for line in
        args.validation.read_text(encoding="utf-8").splitlines()]
    golden = []
    for row in validation[::max(1, len(validation) // 3)][:3]:
        tokens = [index[token] for token in row["prompt"]]
        best, _ = quant.next_token(tokens)
        golden.append({"tokens": tokens, "expected_next_token": best})
    destination = ROOT / "gb" / "src"
    native = ROOT / "native"
    model_header = emit_model_header(q, compiled)
    model_source = emit_model_metadata(q, compiled, golden)
    for output in (destination, native):
        (output / "model_weights.h").write_text(model_header, encoding="utf-8")
        (output / "model_weights.c").write_text(model_source, encoding="utf-8")
    vocab_h, vocab_c = emit_vocab(vocab)
    for output in (destination, native):
        (output / "vocab.h").write_text(vocab_h, encoding="utf-8")
        (output / "vocab.c").write_text(
            vocab_c if output == destination else vocab_c.replace("#pragma bank 1\n", ""),
            encoding="utf-8")
    (native / "model_storage.c").write_text(emit_native_storage(compiled.blob),
                                               encoding="utf-8")
    storage, banks = emit_gb_storage(compiled.blob)
    (destination / "model_storage.c").write_text(storage, encoding="utf-8")
    for stale in glob.glob(str(destination / "model_bank_*.c")): Path(stale).unlink()
    for filename, source in banks.items(): (destination / filename).write_text(source, encoding="utf-8")
    report_dir = args.report_dir
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "rom-layout.txt").write_text(bank_heatmap(compiled.manifest), encoding="utf-8")
    (report_dir / "manifest.json").write_text(json.dumps(compiled.manifest, indent=2) + "\n", encoding="utf-8")
    print(f"adventure model: {compiled.metadata['parameter_count']} parameters, "
          f"{len(compiled.blob)} bytes, {compiled.manifest['banks']} ROM bank(s)")


if __name__ == "__main__": main()
