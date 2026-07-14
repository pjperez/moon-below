#!/usr/bin/env python3
"""Generate exact layer-0 K/V projections for fixed adventure prompt slots."""
from __future__ import annotations
import argparse

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "train"))
from quant_infer import QuantModel, clamp16


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path,
                        default=ROOT / "adventure/game/experiments/d24-f32-v232/model_quant.json")
    parser.add_argument("--vocab", type=Path, default=ROOT / "adventure/vocab.json")
    parser.add_argument("--data", type=Path, default=ROOT / "adventure/data")
    parser.add_argument("--cached-slots", type=int, default=8)
    parser.add_argument("--bank", type=int, default=1)
    args = parser.parse_args()
    graph = json.loads(args.model.read_text())
    vocab = json.loads(args.vocab.read_text())["tokens"]
    stoi = {token: i for i, token in enumerate(vocab)}
    rows = []
    for split in ("train", "validation", "test"):
        rows += [json.loads(line) for line in
                 (args.data / f"{split}.jsonl").read_text().splitlines()]
    pairs = sorted({(position, stoi[token]) for row in rows
                    for position, token in enumerate(row["prompt"][:-1])
                    if position < args.cached_slots})
    model = QuantModel(graph); layer = graph["layers"][0]; dim = graph["dims"]["DIM"]
    entries = []
    for position, token in pairs:
        hidden = [clamp16(model.tok[token][d] + model.pos[position][d]) for d in range(dim)]
        key = model.linear(layer["wk"]["w"], layer["wk"]["b"], layer["wk"]["shift"], hidden, dim, dim)
        value = model.linear(layer["wv"]["w"], layer["wv"]["b"], layer["wv"]["shift"], hidden, dim, dim)
        entries.append((position, token, key, value))
    header = """#ifndef ADVENTURE_PREFIX_CACHE_H
#define ADVENTURE_PREFIX_CACHE_H
#include <stdint.h>
#include <gb/gb.h>
uint8_t adventure_prefix_kv(uint8_t position, uint8_t token,
                            int16_t *key, int16_t *value) BANKED;
#endif
"""
    lines = [f"#pragma bank {args.bank}", "/* AUTO-GENERATED exact quantized prefix K/V. */",
             '#include "adventure_prefix_cache.h"', '#include "model_weights.h"', "",
             "typedef struct { uint8_t position, token; int16_t key[DIM], value[DIM]; } PrefixKV;",
             f"static const PrefixKV entries[{len(entries)}] = {{"]
    for position, token, key, value in entries:
        lines += [f"    {{ {position}, {token},", "      { " + ", ".join(map(str, key)) + " },",
                  "      { " + ", ".join(map(str, value)) + " } },"]
    lines += ["};", "", "uint8_t adventure_prefix_kv(uint8_t position, uint8_t token,",
              "                            int16_t *key, int16_t *value) BANKED {",
              "    uint8_t i; uint16_t d;", f"    for (i = 0; i < {len(entries)}u; i++) {{",
              "        if (entries[i].position == position && entries[i].token == token) {",
              "            for (d = 0; d < DIM; d++) { key[d] = entries[i].key[d]; value[d] = entries[i].value[d]; }",
              "            return 1;", "        }", "    }", "    return 0;", "}", ""]
    dst = ROOT / "gb" / "src"
    (dst / "adventure_prefix_cache.h").write_text(header, encoding="utf-8")
    (dst / "adventure_prefix_cache.c").write_text("\n".join(lines), encoding="utf-8")
    print(f"generated {len(entries)} sparse prefix K/V entries ({len(entries)*dim*4} payload bytes)")


if __name__ == "__main__": main()
