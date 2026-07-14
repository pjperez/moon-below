# Normative quantized tensor and softmax contract

This document defines the quantized runtime arithmetic. Python, native C, and Game Boy use
the metadata emitted in `ModelMetadata` and `adventure/model-package.json`.

## Global rules

- Weights are signed int8, symmetric, zero-point 0.
- Activations and caches are signed int16, zero-point 0.
- Biases and dot products accumulate in signed int32.
- `rshift_round(x, s)` is `(x + 2^(s-1)) >> s` for positive `s`, using an
  arithmetic right shift; non-positive `s` is a left shift.
- Requantized and residual results saturate to `[-32768, 32767]`.
- Division truncates toward zero. There is no floor-division substitution.
- Runtime compatibility requires ranges proven safe before any int32 addition
  or shift that could overflow. The build fails outside that contract.

## Selected D24F32-I6 formats

| Tensor/operator | Storage | Fraction/scale | Accumulator | Layout and behavior |
|---|---|---|---|---|
| token embedding | int16 | 9 fractional bits | int32 add | `[VOCAB][DIM]`, row-major |
| position embedding | int16 | 9 fractional bits | int32 add | `[CTX][DIM]`, row-major |
| residual hidden | int16 | 9 fractional bits | int32 residual | `[DIM]` per token |
| Q projection | int16 | 9 fractional bits | int32 linear | fixed 24×24 output |
| K projection / KV key | int16 | 9 fractional bits | int32 linear | `[layer][CTX][DIM]` |
| V projection / KV value | int16 | 11 fractional bits | int32 linear | `[layer][CTX][DIM]` |
| attention score | int32 | Q×K product units | int32 dot | causal row, `sum(q[d]*k[d])` |
| attention probability | uint8 | 255 represents 1.0 | u16 sum | LUT output, `[CTX]` |
| attention output | int16 | V units | int32 weighted sum | truncate toward zero, saturate |
| output projection | int16 | residual units | int32 linear | 24×24 then saturating residual |
| FFN activation | int16 | 10 fractional bits | int32 linear | 32 elements, ReLU clamps negatives to 0 |
| FFN output | int16 | residual units | int32 linear | 24 elements then saturating residual |
| output logits | int16 | 8 fractional bits | int32 linear | 150 rows; masked rows use `-32768` |

Each linear descriptor exports its own signed right shift. Each row is
`[bias:i32 little-endian][weights:int8 × input]`; compute-layout copies use
the documented bank-local column-major/sign-magnitude representation but are
bit-exact with this row-major reference.

## Explicit attention scale

For the selected model the exported contract is:

```text
multiplier = 1
right_shift = 19
clamp = [0, 63]
lut_size = 64
```

For every causal score row:

```text
row_max = max(score[j])
delta[j] = row_max - score[j]
index[j] = clamp(rshift_round(delta[j] * multiplier, right_shift), 0, 63)
```

The LR35902 release kernel currently supports multiplier 1. The field is still
exported; a package with another multiplier is rejected clearly instead of
silently interpreting it as 1. Shape/retraining changes therefore carry an
explicit shift and clamp through the package and exporter.

## Quantized softmax

The normative operator uses the exported 64-byte exponential LUT. LUT outputs
are unsigned Q0.8 values with probability scale 255. For each row:

```text
p[j] = lut[index[j]]
probability_sum = sum_u16(p[j])
if probability_sum == 0: probability_sum = 1
out[d] = saturate_i16(truncate_toward_zero(
    sum_i32(p[j] * value[j][d]) / probability_sum))
```

The sum is u16, the weighted sum is int32, and only the final output saturates.
Argmax and linear masked selection keep the lowest token index on equal
scores. Sampling's top-k ordering also uses lower token id as the deterministic
tie-break.

Golden vectors cover equal/LUT-zero behavior, all 64 LUT indices, negative and
upper clamp edges, truncation with `±7/3`, int16 saturation, requantization,
KV/cache parity, logits, masks, and sampling. They run in Python, native C, and
a dedicated LR35902 verification ROM.

## Range and overflow contract

`tools/model_package.py` measures validation distributions and applies
synthetic bounds. Production Q/K absolute values are limited to 8,191; for
DIM=24 the synthetic dot bound is below int32 maximum. It also checks the
weighted-value and worst int8×int16 linear product bounds. Exact measured
ranges, percentiles, and saturation counts are in
`build/reports/range-analysis.{json,md}`. Exceeding a supported dimension,
tensor width, scale, bank budget, or accumulator bound stops packaging.
