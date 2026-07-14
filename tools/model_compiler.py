"""Compiler-driven transformer placement for DMGFormer model images."""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct

BANK_SIZE = 16 * 1024
FIRST_BANK = 2
LINEAR_DESCRIPTOR_BYTES = 7
LAYER_DESCRIPTOR_BYTES = 6 * LINEAR_DESCRIPTOR_BYTES + 4
LINEAR_NAMES = ("wq", "wk", "wv", "wo", "w1", "w2")


def align(value: int, boundary: int) -> int:
    return (value + boundary - 1) // boundary * boundary


@dataclass
class CompiledModel:
    blob: bytes
    metadata: dict
    manifest: dict


def _flatten(values):
    result = []
    for value in values:
        result.extend(value if isinstance(value, list) else [value])
    return result


def _tensor_bytes(values, dtype: str) -> bytes:
    flat = _flatten(values)
    code = {"u8": "B", "i8": "b", "i16": "h", "i32": "i"}[dtype]
    return struct.pack("<" + code * len(flat), *flat)


def compile_model(q: dict, strategy: str = "bank-aware") -> CompiledModel:
    """Compile a quantized transformer graph into one logical ROM image."""
    if strategy not in ("sequential", "bank-aware"):
        raise ValueError("strategy must be sequential or bank-aware")
    d, layers, head, att = q["dims"], q["layers"], q["head"], q["attn"]
    if not layers:
        raise ValueError("transformer graph must contain at least one layer")
    if len(att["lut"]) != att["lut_n"]:
        raise ValueError("attention LUT length does not match lut_n")
    contract = att.get("contract", {})
    score_scale = contract.get("score_delta_scale", {})
    multiplier = int(score_scale.get("multiplier", 1))
    right_shift = int(score_scale.get("right_shift", att["dshift"]))
    clamp_min = int(score_scale.get("clamp_min", 0))
    clamp_max = int(score_scale.get("clamp_max", att["lut_n"] - 1))
    probability_scale = int(contract.get("probability_scale", 255))
    probability_sum_bits = int(contract.get("probability_sum_bits", 16))
    division = contract.get("division", "truncate_toward_zero")
    zero_sum_denominator = int(contract.get("zero_sum_denominator", 1))
    if multiplier != 1:
        raise ValueError("LR35902 attention score scale currently requires multiplier=1")
    if right_shift < 0 or right_shift > 30:
        raise ValueError("attention score right_shift must be in [0, 30]")
    if (clamp_min != 0 or clamp_max != att["lut_n"] - 1 or
            att["lut_n"] > 255):
        raise ValueError("attention score clamp must cover exactly the exported LUT")
    if probability_scale != 255 or probability_sum_bits != 16:
        raise ValueError("runtime requires u8 Q0.8 probabilities and a u16 sum")
    if division != "truncate_toward_zero" or zero_sum_denominator != 1:
        raise ValueError("unsupported attention normalization contract")
    boundary = 16 if strategy == "bank-aware" else 1
    blob = bytearray()
    placements = []
    payload_bytes = 0

    def pad_to(target):
        if target > len(blob): blob.extend(b"\0" * (target - len(blob)))

    def place(name, data: bytes, kind="tensor", alignment=None):
        nonlocal payload_bytes
        use_alignment = boundary if alignment is None else alignment
        offset = align(len(blob), use_alignment)
        pad_to(offset)
        blob.extend(data)
        payload_bytes += len(data)
        placements.append({"name": name, "kind": kind, "offset": offset,
                           "size": len(data), "allocated": len(data)})
        return offset

    token_data = _tensor_bytes(q["emb"]["tok"], "i16")
    position_data = _tensor_bytes(q["emb"]["pos"], "i16")
    token_offset = place("embedding.token", token_data)
    position_offset = place("embedding.position", position_data)

    shapes = {
        "wq": (d["DIM"], d["DIM"]), "wk": (d["DIM"], d["DIM"]),
        "wv": (d["DIM"], d["DIM"]), "wo": (d["DIM"], d["DIM"]),
        "w1": (d["FFN_DIM"], d["DIM"]),
        "w2": (d["DIM"], d["FFN_DIM"]),
    }
    relative = {}
    cursor = LAYER_DESCRIPTOR_BYTES
    local_lut_relative = None
    if strategy == "bank-aware":
        local_lut_relative = cursor
        cursor += att["lut_n"]
    for name in LINEAR_NAMES:
        cursor = align(cursor, boundary)
        relative[name] = cursor
        rows, cols = shapes[name]
        cursor += rows * (4 + cols)
    layer_stride = align(cursor, boundary)
    layers_offset = align(len(blob), 256 if strategy == "bank-aware" else 1)
    pad_to(layers_offset + layer_stride * len(layers))

    for layer_index, layer in enumerate(layers):
        base = layers_offset + layer_index * layer_stride
        descriptors = bytearray()
        placements.append({"name": f"layer{layer_index}.descriptor", "kind": "metadata",
                           "offset": base, "size": LAYER_DESCRIPTOR_BYTES,
                           "allocated": LAYER_DESCRIPTOR_BYTES})
        payload_bytes += LAYER_DESCRIPTOR_BYTES
        if local_lut_relative is not None:
            local_lut_offset = base + local_lut_relative
            blob[local_lut_offset:local_lut_offset + att["lut_n"]] = bytes(att["lut"])
            payload_bytes += att["lut_n"]
            placements.append({"name": f"layer{layer_index}.exp_lut", "kind": "lut",
                               "offset": local_lut_offset, "size": att["lut_n"],
                               "allocated": att["lut_n"]})
        for name in LINEAR_NAMES:
            rows, cols = shapes[name]
            row_stride = 4 + cols
            rows_offset = base + relative[name]
            descriptors.extend(struct.pack("<IHb", rows_offset, row_stride,
                                           int(layer[name]["shift"])))
            row_data = bytearray()
            weights = layer[name]["w"]
            biases = layer[name]["b"]
            for row in range(rows):
                row_data.extend(struct.pack("<i", int(biases[row])))
                start = row * cols
                row_data.extend(struct.pack("<" + "b" * cols,
                                            *weights[start:start + cols]))
            blob[rows_offset:rows_offset + len(row_data)] = row_data
            payload_bytes += len(row_data)
            placements.append({"name": f"layer{layer_index}.{name}", "kind": "linear",
                               "offset": rows_offset, "size": len(row_data),
                               "allocated": len(row_data), "rows": rows,
                               "row_bytes": row_stride})
        if local_lut_relative is not None:
            descriptors.extend(struct.pack("<I", base + local_lut_relative))
        else:
            descriptors.extend(b"\0\0\0\0")
        blob[base:base + LAYER_DESCRIPTOR_BYTES] = descriptors

    # Head and LUT follow the uniform layer region.
    head_rows, head_cols = d["VOCAB"], d["DIM"]
    head_data = bytearray()
    for row in range(head_rows):
        head_data.extend(struct.pack("<i", int(head["b"][row])))
        start = row * head_cols
        head_data.extend(struct.pack("<" + "b" * head_cols,
                                     *head["w"][start:start + head_cols]))
    head_offset = place("head", bytes(head_data), kind="linear")
    placements[-1].update({"rows": head_rows, "row_bytes": 4 + head_cols})
    if local_lut_relative is None:
        lut_offset = place("attention.exp_lut", bytes(att["lut"]), alignment=1)
        for layer_index in range(len(layers)):
            descriptor_end = layers_offset + layer_index * layer_stride + 6 * LINEAR_DESCRIPTOR_BYTES
            blob[descriptor_end:descriptor_end + 4] = struct.pack("<I", lut_offset)
    else:
        lut_offset = layers_offset + local_lut_relative

    parameter_count = (
        len(token_data) // 2 + len(position_data) // 2 +
        sum(len(layer[name]["w"]) + len(layer[name]["b"])
            for layer in layers for name in LINEAR_NAMES) +
        len(head["w"]) + len(head["b"])
    )
    metadata = {
        "vocab": d["VOCAB"], "dim": d["DIM"], "context": d["CTX"],
        "ffn_dim": d["FFN_DIM"], "n_heads": d["N_HEADS"],
        "n_layers": len(layers),
        "token_offset": token_offset, "position_offset": position_offset,
        "layers_offset": layers_offset, "layer_stride": layer_stride,
        "head_offset": head_offset, "head_row_stride": 4 + head_cols,
        "head_shift": int(head["shift"]), "lut_offset": lut_offset,
        "lut_size": att["lut_n"], "dshift": right_shift,
        "attention_contract": {
            "score_delta_scale": {"multiplier": multiplier,
                                  "right_shift": right_shift,
                                  "clamp_min": clamp_min,
                                  "clamp_max": clamp_max},
            "lut_size": att["lut_n"],
            "probability_scale": probability_scale,
            "probability_sum_bits": probability_sum_bits,
            "division": division,
            "zero_sum_denominator": zero_sum_denominator,
        },
        "logit_shift": att["logit_shift"], "parameter_count": parameter_count,
        "storage_bytes": len(blob), "strategy": strategy,
    }
    bank_count = math.ceil(len(blob) / BANK_SIZE)
    crossing_rows = 0
    total_rows = 0
    for item in placements:
        if item.get("kind") != "linear": continue
        for row in range(item.get("rows", 1)):
            offset = item["offset"] + row * item.get("row_bytes", item["size"])
            size = item.get("row_bytes", item["size"])
            total_rows += 1
            crossing_rows += offset // BANK_SIZE != (offset + size - 1) // BANK_SIZE
    manifest = {
        "strategy": strategy, "bank_size": BANK_SIZE,
        "storage_bytes": len(blob), "parameter_count": parameter_count,
        "banks": bank_count, "payload_bytes": payload_bytes,
        "padding_bytes": len(blob) - payload_bytes,
        "fragmentation_percent": round(100 * (len(blob) - payload_bytes) / len(blob), 3),
        "row_reads": total_rows, "crossing_rows": crossing_rows,
        "crossing_percent": round(100 * crossing_rows / total_rows, 3) if total_rows else 0,
        "placements": placements,
    }
    return CompiledModel(bytes(blob), metadata, manifest)


def bank_heatmap(manifest: dict, width: int = 48) -> str:
    lines = [f"ROM layout ({manifest['strategy']})", ""]
    total_banks = manifest["banks"]
    for bank in range(total_banks):
        begin, end = bank * BANK_SIZE, (bank + 1) * BANK_SIZE
        used = max(0, min(manifest["storage_bytes"], end) - begin)
        lines.append(f"Bank {FIRST_BANK + bank}  used={used:5d}  free={BANK_SIZE-used:5d}")
        for item in manifest["placements"]:
            item_begin, item_end = item["offset"], item["offset"] + item["size"]
            overlap = max(0, min(end, item_end) - max(begin, item_begin))
            if not overlap: continue
            bar = "#" * max(1, round(width * overlap / BANK_SIZE))
            lines.append(f"  {item['name']:<28} {bar} {overlap} B")
        lines.append("")
    lines.extend([
        f"Storage: {manifest['storage_bytes']} bytes",
        f"Payload: {manifest['payload_bytes']} bytes",
        f"Padding/fragmentation: {manifest['padding_bytes']} bytes "
        f"({manifest['fragmentation_percent']:.3f}%)",
        f"Rows crossing banks: {manifest['crossing_rows']}/{manifest['row_reads']} "
        f"({manifest['crossing_percent']:.3f}%)",
    ])
    return "\n".join(lines) + "\n"
