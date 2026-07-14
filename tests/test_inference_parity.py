#!/usr/bin/env python3
"""Bit-exact selected Moon Below integer inference in Python and native C."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "native"
EXE = NATIVE / "moon-below-native.exe"
MODEL = ROOT / "adventure/game/experiments/d24-f32-v232/model_quant.json"
VOCAB = ROOT / "adventure/game/data/vocab.json"
VALIDATION = ROOT / "adventure/game/data/validation.jsonl"
sys.path.insert(0, str(ROOT / "train"))
from quant_infer import QuantModel  # noqa: E402


def build() -> None:
    compiler = shutil.which("clang") or shutil.which("gcc")
    if not compiler:
        raise RuntimeError("Moon Below native parity requires clang or gcc on PATH")
    sources = [
        "main.c", "transformer.c", "fixedpoint.c", "multiply_table.c",
        "weight_reader.c", "chunked_weight_reader.c", "model_weights.c",
        "model_storage.c", "vocab.c",
    ]
    command = [compiler, "-O2", "-std=c99", "-o", str(EXE), *sources]
    result = subprocess.run(command, cwd=NATIVE, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"native build failed:\n{result.stdout}\n{result.stderr}")


def native_trace(tokens: list[str]) -> tuple[list[int], list[int]]:
    result = subprocess.run([str(EXE), "--trace", " ".join(tokens)],
                            capture_output=True, text=True, check=True)
    logits = re.search(r"^logits:(.*)$", result.stdout, re.MULTILINE)
    attention = re.search(r"^attention probs \(last row\):(.*)$",
                          result.stdout, re.MULTILINE)
    if not logits or not attention:
        raise RuntimeError(f"native trace was incomplete:\n{result.stdout}")
    return ([int(value) for value in logits.group(1).split()],
            [int(value) for value in attention.group(1).split()])


def main() -> int:
    build()
    graph = json.loads(MODEL.read_text(encoding="utf-8"))
    model = QuantModel(graph)
    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))["tokens"]
    stoi = {token: index for index, token in enumerate(vocab)}
    rows = [json.loads(line) for line in VALIDATION.read_text(encoding="utf-8").splitlines()]
    contexts: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()
    stride = max(1, len(rows) // 32)
    for row in rows[::stride]:
        for visible in range(3):
            context = (row["prompt"] + row["narration"][:visible])[-20:]
            key = tuple(context)
            if key not in seen:
                seen.add(key); contexts.append(context)
        if len(contexts) >= 96:
            break
    for index, context in enumerate(contexts):
        ids = [stoi[token] for token in context]
        trace: dict = {}
        expected = model.forward(ids, trace=trace)
        actual, attention = native_trace(context)
        if actual != expected:
            raise AssertionError(f"native logits differ at context {index}: {context}")
        if attention != trace["probs"][-1][:len(ids)]:
            raise AssertionError(f"native attention differs at context {index}: {context}")
    selftest = subprocess.run([str(EXE), "--selftest"], capture_output=True,
                              text=True, check=True).stdout
    if "SELFTEST PASSED" not in selftest:
        raise AssertionError(selftest)
    print(f"test_inference_parity: PASSED ({len(contexts)} contexts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
