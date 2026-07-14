#!/usr/bin/env python3
"""Emit bank-4 column-major weights for a narrow one-layer adventure model."""
from __future__ import annotations
import argparse

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("wq", "wk", "wv", "wo", "w1", "w2")


def rows(values, width=16):
    return ["    " + ", ".join(map(str, values[i:i + width])) + ","
            for i in range(0, len(values), width)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path,
                        default=ROOT / "adventure/game/experiments/d24-f32-v232/model_quant.json")
    args = parser.parse_args()
    graph = json.loads(args.model.read_text())
    dim, hidden = graph["dims"]["DIM"], graph["dims"]["FFN_DIM"]
    maximum_width = max(dim, hidden)
    if maximum_width > 40:
        raise SystemExit("fixed narrow kernel supports at most 40 rows")
    layer = graph["layers"][0]
    if any(weight < -32 or weight > 31 for name in NAMES for weight in layer[name]["w"]):
        raise SystemExit("fixed narrow kernel requires internal weights in [-32, 31]")
    shapes = {"wq": (dim, dim), "wk": (dim, dim), "wv": (dim, dim),
              "wo": (dim, dim), "w1": (hidden, dim), "w2": (dim, hidden)}
    header = "\n".join([
        "#ifndef ADVENTURE_COMPUTE_H", "#define ADVENTURE_COMPUTE_H",
        "#include <stdint.h>", "#include <gb/gb.h>",
        "typedef enum { FIX_WQ, FIX_WK, FIX_WV, FIX_WO, FIX_W1, FIX_W2 } FixedLinear;",
        "void adventure_fixed_linear(uint8_t operation, const int16_t *input,",
        "                            int16_t *output) BANKED;", "#endif", ""])
    source = ["#pragma bank 4", '#include "adventure_compute.h"',
              '#include "fixedpoint.h"', ""]
    for name in NAMES:
        n_out, n_in = shapes[name]; original = layer[name]["w"]
        # Compute-only signed-magnitude encoding: bit 7 is the sign and bits
        # 0..4 hold the exact magnitude (the selected tensors are 6-bit).
        transposed = []
        for i in range(n_in):
            for o in range(n_out):
                value = original[o * n_in + i]
                transposed.append(abs(value) | (0x80 if value < 0 else 0))
        source += [f"static const uint8_t weights_{name}[{len(transposed)}] = {{",
                   *rows(transposed), "};", f"static const int32_t biases_{name}[{n_out}] = {{",
                   *rows(layer[name]["b"], 8), "};", ""]
    source += ["extern const uint8_t *fixed_weights;",
               "extern const int32_t *fixed_biases;",
               "extern const int16_t *fixed_input;",
               f"extern int32_t fixed_accumulators[{maximum_width}];",
               "extern uint8_t fixed_n_out, fixed_n_in;",
               "void fixed_matrix_lr35902(void);", "",
               "void adventure_fixed_linear(uint8_t operation, const int16_t *input,",
               "                            int16_t *output) BANKED {",
               "    const uint8_t *weights; const int32_t *biases;",
               "    uint8_t n_out, n_in, shift, o;", "    switch (operation) {"]
    for index, name in enumerate(NAMES):
        n_out, n_in = shapes[name]
        source += [f"        case {index}: weights=weights_{name}; biases=biases_{name}; "
                   f"n_out={n_out}; n_in={n_in}; shift={layer[name]['shift']}; break;"]
    source += ["        default: return;", "    }",
               "    fixed_weights=weights; fixed_biases=biases; fixed_input=input;",
               "    fixed_n_out=n_out; fixed_n_in=n_in; fixed_matrix_lr35902();",
               "    for(o=0;o<n_out;o++) {",
               "        int16_t value=clamp16(rshift_round(fixed_accumulators[o],(int8_t)shift));",
               "        output[o]=(operation==FIX_W1 && value<0) ? 0 : value;", "    }", "}", ""]
    dst = ROOT / "gb/src"
    (dst / "adventure_compute.h").write_text(header, encoding="utf-8")
    (dst / "adventure_compute.c").write_text("\n".join(source), encoding="utf-8")
    test_input = [i * 257 - 3000 for i in range(maximum_width)]
    expected = []
    for name in NAMES:
        n_out, n_in = shapes[name]
        tensor = layer[name]
        values = []
        for o in range(n_out):
            acc = tensor["b"][o]
            acc += sum(tensor["w"][o * n_in + i] * test_input[i]
                       for i in range(n_in))
            shift = tensor["shift"]
            value = (acc + (1 << (shift - 1))) >> shift if shift > 0 else acc << -shift
            value = max(-32768, min(32767, value))
            if name == "w1" and value < 0:
                value = 0
            values.append(value)
        expected.append(values + [0] * (maximum_width - len(values)))
    verify = ['#include <gb/gb.h>', '#include <stdint.h>',
              '#include "adventure_compute.h"', '',
              'volatile uint8_t fixed_matrix_verify_result;',
              f'static const int16_t input[{maximum_width}] = {{', *rows(test_input, 8), '};',
              f'static const int16_t expected[6][{maximum_width}] = {{']
    for values in expected:
        verify += ['    {', *rows(values, 8), '    },']
    verify += ['};', f'static int16_t actual[{maximum_width}];', '', 'void main(void) {',
               '    uint8_t operation, i; fixed_matrix_verify_result = 0;',
               '    for (operation = 0; operation < 6u; operation++) {',
               f'        uint8_t count = operation == FIX_W1 ? {hidden}u : {dim}u;',
               '        adventure_fixed_linear(operation, input, actual);',
               '        for (i = 0; i < count; i++) {',
               '            if (actual[i] != expected[operation][i]) {',
               '                fixed_matrix_verify_result = (uint8_t)(operation + 1u);',
               '                for (;;) wait_vbl_done();', '            }', '        }', '    }',
               '    fixed_matrix_verify_result = 0x42u;',
               '    for (;;) wait_vbl_done();', '}', '']
    (dst / "fixed_matrix_verify_main.c").write_text("\n".join(verify), encoding="utf-8")
    print("generated fixed column-major compute bank")


if __name__ == "__main__": main()
