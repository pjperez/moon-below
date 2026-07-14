#!/usr/bin/env python3
"""Validate and package a compile-time DMGFormer cartridge model."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "train"))
sys.path.insert(0, str(ROOT / "tools"))
from model_compiler import BANK_SIZE, compile_model
from quant_infer import QuantModel

INT32_MAX = 2_147_483_647
PRODUCTION_DIMS = {"CTX": 20, "DIM": 24, "FFN_DIM": 32,
                   "VOCAB": 150, "N_HEADS": 1}
QK_ABS_LIMIT = 8191


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def flatten(value):
    if isinstance(value, list):
        for item in value:
            yield from flatten(item)
    else:
        yield int(value)


def percentile(values: list[int], fraction: float) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round((len(ordered) - 1) * fraction))]


def summarize(values: list[int], width: str) -> dict:
    return {
        "format": width,
        "observations": len(values),
        "minimum": min(values),
        "maximum": max(values),
        "p001": percentile(values, 0.001),
        "p999": percentile(values, 0.999),
        "absolute_peak": max(abs(min(values)), abs(max(values))),
        "saturation_count": sum(value in (-32768, 32767) for value in values)
                         if width == "int16" else 0,
    }


def explicit_contract(attention: dict) -> dict:
    contract = attention.get("contract", {})
    scale = contract.get("score_delta_scale", {})
    return {
        "score_delta_scale": {
            "multiplier": int(scale.get("multiplier", 1)),
            "right_shift": int(scale.get("right_shift", attention["dshift"])),
            "clamp_min": int(scale.get("clamp_min", 0)),
            "clamp_max": int(scale.get("clamp_max", attention["lut_n"] - 1)),
        },
        "lut_size": int(contract.get("lut_size", attention["lut_n"])),
        "probability_scale": int(contract.get("probability_scale", 255)),
        "probability_sum_bits": int(contract.get("probability_sum_bits", 16)),
        "division": contract.get("division", "truncate_toward_zero"),
        "zero_sum_denominator": int(contract.get("zero_sum_denominator", 1)),
    }


def validate(q: dict, compiled, expected_dims: dict | None = None) -> list[str]:
    errors = []
    dims = q.get("dims", {})
    for name, expected in (expected_dims or PRODUCTION_DIMS).items():
        if dims.get(name) != expected:
            errors.append(f"{name}={dims.get(name)!r}; production kernel requires {expected}")
    if len(q.get("layers", [])) != 1:
        errors.append("production exact-KV runtime requires exactly one transformer layer")
    for section in q.get("layers", []) + [q.get("head", {})]:
        weights = section.get("w", [])
        if any(value < -128 or value > 127 for value in weights):
            errors.append("weight outside signed int8 range")
            break
    contract = explicit_contract(q["attn"])
    expected_contract = {
        "score_delta_scale": {"multiplier": 1,
                              "right_shift": q["attn"]["dshift"],
                              "clamp_min": 0,
                              "clamp_max": q["attn"]["lut_n"] - 1},
        "lut_size": 64, "probability_scale": 255,
        "probability_sum_bits": 16, "division": "truncate_toward_zero",
        "zero_sum_denominator": 1,
    }
    if contract != expected_contract:
        errors.append(f"unsupported attention contract: {contract}")
    if compiled.metadata["storage_bytes"] > 4 * 1024 * 1024:
        errors.append("compiled model exceeds the 4 MiB MBC5 cartridge limit")
    if compiled.metadata["storage_bytes"] > 2 * BANK_SIZE:
        errors.append("production bank budget exceeded (currently two model banks)")
    return errors


def analyze_ranges(q: dict, validation_path: Path, vocab_path: Path | None = None,
                   limit: int = 240) -> tuple[dict, dict[str, list[int]]]:
    model = QuantModel(q)
    vocab = json.loads((vocab_path or ROOT / "adventure/vocab.json").read_text())['tokens']
    token_index = {token: index for index, token in enumerate(vocab)}
    observations: dict[str, list[int]] = {}
    rows = [json.loads(line) for line in validation_path.read_text().splitlines() if line]
    if limit and len(rows) > limit:
        stride = max(1, len(rows) // limit)
        rows = rows[::stride][:limit]
    for row in rows:
        trace = {}
        model.forward([token_index[token] for token in row["prompt"]], trace=trace)
        for name, value in trace.items():
            observations.setdefault(name, []).extend(flatten(value))
    formats = {
        "embed": "int16", "query": "int16", "key": "int16", "value": "int16",
        "scores": "int32", "probs": "uint8_q0.8", "attention_output": "int16",
        "post_attention": "int16", "ffn_activation": "int16",
        "ffn_output": "int16", "hidden": "int16", "logits": "int16",
    }
    tensors = {name: summarize(values, formats[name])
               for name, values in observations.items()}
    q_peak = tensors["query"]["absolute_peak"]
    k_peak = tensors["key"]["absolute_peak"]
    dim = q["dims"]["DIM"]
    observed_dot_bound = q_peak * k_peak * dim
    synthetic_dot_bound = QK_ABS_LIMIT * QK_ABS_LIMIT * dim
    weighted_value_bound = 255 * 32768 * q["dims"]["CTX"]
    linear_bound = 127 * 32768 * max(dim, q["dims"]["FFN_DIM"])
    safety = {
        "qk_runtime_absolute_limit": QK_ABS_LIMIT,
        "observed_q_peak": q_peak,
        "observed_k_peak": k_peak,
        "observed_qk_dot_bound": observed_dot_bound,
        "synthetic_qk_dot_bound": synthetic_dot_bound,
        "weighted_value_accumulator_bound": weighted_value_bound,
        "linear_accumulator_product_bound_before_bias": linear_bound,
        "int32_max": INT32_MAX,
        "synthetic_qk_safe": synthetic_dot_bound <= INT32_MAX,
        "next_power_of_two_qk_unsafe": (QK_ABS_LIMIT + 1) ** 2 * dim > INT32_MAX,
        "observed_within_runtime_limit": q_peak <= QK_ABS_LIMIT and k_peak <= QK_ABS_LIMIT,
        "weighted_value_safe": weighted_value_bound <= INT32_MAX,
        "linear_products_safe": linear_bound <= INT32_MAX,
    }
    # 8192 is still safe for DIM=24; record the exact mathematical limit too.
    safety["maximum_equal_qk_for_int32"] = math.isqrt(INT32_MAX // dim)
    safety["next_power_of_two_qk_unsafe"] = (
        16384 * 16384 * dim > INT32_MAX)
    return {"schema": "dmgformer-range-analysis-v1", "validation_rows": len(rows),
            "tensors": tensors, "accumulator_safety": safety}, observations


def render_markdown(report: dict) -> str:
    lines = ["# Quantized runtime range analysis", "",
             f"Validation prompts: {report['validation_rows']}", "",
             "| Tensor | Format | Min | Max | P0.1 | P99.9 | Saturations |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for name, values in report["tensors"].items():
        lines.append(f"| {name} | {values['format']} | {values['minimum']} | "
                     f"{values['maximum']} | {values['p001']} | {values['p999']} | "
                     f"{values['saturation_count']} |")
    safety = report["accumulator_safety"]
    lines.extend(["", "## Accumulator gates", "",
                  f"- Observed Q/K peaks: {safety['observed_q_peak']} / {safety['observed_k_peak']}.",
                  f"- Synthetic QK bound at ±{safety['qk_runtime_absolute_limit']}: "
                  f"{safety['synthetic_qk_dot_bound']:,} < INT32_MAX.",
                  f"- Exact equal-component int32 limit: ±{safety['maximum_equal_qk_for_int32']}.",
                  f"- Weighted-value bound: {safety['weighted_value_accumulator_bound']:,}.", ""])
    return "\n".join(lines)


def build_package(model_path: Path, q: dict, compiled, ranges: dict,
                  vocab_path: Path | None = None,
                  dataset_manifest: Path | None = None) -> dict:
    model_path = model_path.resolve()
    vocab_path = (vocab_path or ROOT / "adventure/vocab.json").resolve()
    if dataset_manifest:
        dataset_manifest = dataset_manifest.resolve()
    metrics_path = model_path.with_name("metrics.json")
    contract = explicit_contract(q["attn"])
    workspace_bytes = (2 * q["dims"]["CTX"] * q["dims"]["DIM"] * 2 +
                       5 * q["dims"]["DIM"] * 2 +
                       q["dims"]["FFN_DIM"] * 2 + q["dims"]["DIM"] * 2 +
                       q["dims"]["VOCAB"] * 2 + q["dims"]["CTX"] + 8)
    vocab = json.loads(vocab_path.read_text(encoding="utf-8"))["tokens"]
    prefixes = ("ROOM_", "LIGHT_", "THREAT_", "CONDITION_", "ITEM_",
                "LOCAL_", "ACTION_", "OUTCOME_", "MOOD_")
    token_classes = {
        prefix[:-1].lower(): [index for index, token in enumerate(vocab)
                              if token.startswith(prefix)]
        for prefix in prefixes
    }
    token_classes["visible"] = [
        index for index, token in enumerate(vocab)
        if not token.startswith(prefixes) and token not in ("<pad>", "<bos>", "<eos>")
    ]
    scales = {"activations": q["fracs"], "linears": {}}
    for name, linear in {**q["layers"][0], "head": q["head"]}.items():
        scales["linears"][name] = {"weight_fraction": linear["fw"],
                                    "requantize_shift": linear["shift"]}
    return {
        "schema": "dmgformer-model-package-v1",
        "graph": {**q["dims"], "N_LAYERS": len(q["layers"])},
        "quantization": {"weights": "int8", "activations": "int16",
                         "accumulators": "int32", "zero_point": 0},
        "attention_contract": contract,
        "fixed_point_scales": scales,
        "vocabulary": {"path": str(vocab_path.relative_to(ROOT)).replace('\\', '/'),
                       "tokens": q["dims"]["VOCAB"], "sha256": sha256(vocab_path)},
        "token_classes": token_classes,
        "tensors": {"graph_path": str(model_path.relative_to(ROOT)).replace('\\', '/'),
                    "graph_sha256": sha256(model_path),
                    "layout": compiled.manifest["placements"]},
        "model_fingerprint": sha256(model_path)[:16].upper(),
        "training_export_version": "moon-below-release-v1" if q["dims"]["VOCAB"] != 150 else "dmgformer-runtime-v1",
        "quality_metrics": json.loads(metrics_path.read_text()) if metrics_path.exists() else {},
        "expected_memory": {"model_storage_bytes": compiled.metadata["storage_bytes"],
                            "model_rom_banks": compiled.manifest["banks"],
                            "inference_workspace_bytes": workspace_bytes,
                            "wram_limit_bytes": 8192,
                            "rom_limit_bytes": 4 * 1024 * 1024},
        "latency_expectations": {
            "preferred_average_seconds_per_token": 2.0,
            "hard_ceiling_seconds_per_token": 2.5,
            "measured_production_rom": None,
        },
        "range_analysis": ranges,
        "dataset_fingerprint": sha256(dataset_manifest).upper() if dataset_manifest else None,
        "compatible": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path,
                        default=ROOT / "adventure/game/experiments/d24-f32-v232/model_quant.json")
    parser.add_argument("--package", type=Path,
                        default=ROOT / "adventure/model-package.json")
    parser.add_argument("--range-json", type=Path,
                        default=ROOT / "build/reports/range-analysis.json")
    parser.add_argument("--range-md", type=Path,
                        default=ROOT / "build/reports/range-analysis.md")
    parser.add_argument("--vocab", type=Path, default=ROOT / "adventure/vocab.json")
    parser.add_argument("--validation", type=Path,
                        default=ROOT / "adventure/data/validation.jsonl")
    parser.add_argument("--dataset-manifest", type=Path)
    parser.add_argument("--range-limit", type=int, default=240)
    args = parser.parse_args()
    q = json.loads(args.model.read_text())
    compiled = compile_model(q, "bank-aware")
    expected = {"CTX": 20, "DIM": q["dims"]["DIM"],
                "FFN_DIM": q["dims"]["FFN_DIM"],
                "VOCAB": len(json.loads(args.vocab.read_text(encoding="utf-8"))["tokens"]),
                "N_HEADS": 1}
    errors = validate(q, compiled, expected)
    ranges, _ = analyze_ranges(q, args.validation, args.vocab, args.range_limit)
    safety = ranges["accumulator_safety"]
    if not all(safety[name] for name in ("synthetic_qk_safe",
                                         "observed_within_runtime_limit",
                                         "weighted_value_safe",
                                         "linear_products_safe")):
        errors.append(f"accumulator safety gate failed: {safety}")
    if errors:
        raise SystemExit("incompatible model:\n- " + "\n- ".join(errors))
    package = build_package(args.model, q, compiled, ranges, args.vocab,
                            args.dataset_manifest)
    for path in (args.package, args.range_json, args.range_md):
        path.parent.mkdir(parents=True, exist_ok=True)
    args.package.write_text(json.dumps(package, indent=2) + "\n")
    args.range_json.write_text(json.dumps(ranges, indent=2) + "\n")
    args.range_md.write_text(render_markdown(ranges))
    print(f"compatible model {package['model_fingerprint']}: "
          f"{compiled.metadata['storage_bytes']} bytes, "
          f"workspace {package['expected_memory']['inference_workspace_bytes']} bytes")


if __name__ == "__main__":
    main()
