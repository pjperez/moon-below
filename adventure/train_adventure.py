#!/usr/bin/env python3
"""Train, quantize, and compare three tiny adventure narration models."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import random
import shutil
import sys

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, TensorDataset

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "adventure" / "data"
OUT = ROOT / "adventure" / "experiments"
sys.path.insert(0, str(ROOT / "train"))
from quant_infer import QuantModel

CTX = 20
SHAPES = ((16, 24), (20, 32), (24, 32))
SEED = 20260712


def fake_weight(weight: torch.Tensor, bits: int = 8) -> torch.Tensor:
    maximum = weight.detach().abs().max().item()
    if maximum < 1e-9:
        return weight
    positive_limit = (1 << (bits - 1)) - 1
    negative_limit = -(1 << (bits - 1))
    frac = math.floor(math.log2(positive_limit / maximum))
    scale = 2.0 ** frac
    quantized = torch.clamp(torch.round(weight * scale), negative_limit,
                            positive_limit) / scale
    return weight + (quantized - weight).detach()


class Block(nn.Module):
    def __init__(self, dim: int, hidden: int):
        super().__init__()
        self.dim = dim
        self.weight_bits = 8
        self.wq = nn.Linear(dim, dim); self.wk = nn.Linear(dim, dim)
        self.wv = nn.Linear(dim, dim); self.wo = nn.Linear(dim, dim)
        self.w1 = nn.Linear(dim, hidden); self.w2 = nn.Linear(hidden, dim)

    def linear(self, x, layer, qat):
        return F.linear(x, fake_weight(layer.weight, self.weight_bits) if qat else layer.weight,
                        layer.bias)

    def forward(self, x, qat=False):
        q = self.linear(x, self.wq, qat); k = self.linear(x, self.wk, qat)
        v = self.linear(x, self.wv, qat)
        scores = q @ k.transpose(-2, -1) / math.sqrt(self.dim)
        length = x.shape[1]
        scores = scores.masked_fill(~torch.tril(torch.ones(length, length, device=x.device)).bool(), -1e9)
        x = x + self.linear(torch.softmax(scores, -1) @ v, self.wo, qat)
        return x + self.linear(F.relu(self.linear(x, self.w1, qat)), self.w2, qat)


class AdventureModel(nn.Module):
    def __init__(self, vocab: int, dim: int, hidden: int):
        super().__init__()
        self.tok_emb = nn.Embedding(vocab, dim)
        self.pos_emb = nn.Embedding(CTX, dim)
        self.block = Block(dim, hidden)
        self.head = nn.Linear(dim, vocab)

    def forward(self, tokens, qat=False):
        pos = torch.arange(tokens.shape[1], device=tokens.device)
        x = self.tok_emb(tokens) + self.pos_emb(pos)[None, :, :]
        x = self.block(x, qat)
        return F.linear(x, fake_weight(self.head.weight) if qat else self.head.weight,
                        self.head.bias)


def read_rows(split: str) -> list[dict]:
    return [json.loads(line) for line in (DATA / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()]


def tensors(rows: list[dict], stoi: dict[str, int]) -> tuple[torch.Tensor, torch.Tensor]:
    xs, ys = [], []
    for row in rows:
        prompt = [stoi[token] for token in row["prompt"]]
        output = [stoi[token] for token in row["narration"]] + [stoi["<eos>"]]
        sequence = prompt + output
        x, y = sequence[:-1], sequence[1:]
        # Only narration is supervised; the token at NARRATE predicts word 1.
        y = [-100] * (len(prompt) - 1) + y[len(prompt) - 1:]
        x += [stoi["<pad>"]] * (CTX - len(x)); y += [-100] * (CTX - len(y))
        xs.append(x[:CTX]); ys.append(y[:CTX])
    return torch.tensor(xs), torch.tensor(ys)


def frac_for(value: float, target: int) -> int:
    return 20 if value < 1e-9 else max(0, min(20, int(math.floor(math.log2(target / value)))))


def fw_for(weight: np.ndarray, bits: int = 8) -> int:
    maximum = float(np.abs(weight).max())
    limit = (1 << (bits - 1)) - 1
    return 0 if maximum < 1e-9 else int(math.floor(math.log2(limit / maximum)))


def quantize(model: AdventureModel, dim: int, hidden: int,
             calibration: list[list[int]], vocab_size: int,
             block_weight_bits: int = 8) -> dict:
    state = {key: value.detach().cpu().numpy().astype(np.float64)
             for key, value in model.state_dict().items()}
    stats = {key: 1e-9 for key in ("res", "q", "k", "v", "h", "logits")}

    def maximum(name, value): stats[name] = max(stats[name], float(np.abs(value).max()))
    for tokens in calibration:
        x = state["tok_emb.weight"][tokens] + state["pos_emb.weight"][:len(tokens)]
        maximum("res", x)
        q = x @ state["block.wq.weight"].T + state["block.wq.bias"]
        k = x @ state["block.wk.weight"].T + state["block.wk.bias"]
        v = x @ state["block.wv.weight"].T + state["block.wv.bias"]
        maximum("q", q); maximum("k", k); maximum("v", v)
        scores = q @ k.T / math.sqrt(dim)
        scores[np.triu_indices(len(tokens), 1)] = -1e9
        attention = np.exp(scores - scores.max(axis=1, keepdims=True))
        attention /= attention.sum(axis=1, keepdims=True)
        x = x + (attention @ v) @ state["block.wo.weight"].T + state["block.wo.bias"]
        maximum("res", x)
        h = np.maximum(0, x @ state["block.w1.weight"].T + state["block.w1.bias"])
        maximum("h", h)
        x = x + h @ state["block.w2.weight"].T + state["block.w2.bias"]
        maximum("res", x)
        maximum("logits", x @ state["head.weight"].T + state["head.bias"])

    fr = {"res": frac_for(stats["res"], 30000), "q": frac_for(stats["q"], 4000),
          "k": frac_for(stats["k"], 4000), "v": frac_for(stats["v"], 30000),
          "h": frac_for(stats["h"], 30000), "logits": frac_for(stats["logits"], 30000)}

    def qemb(value): return np.clip(np.round(value * 2 ** fr["res"]), -32768, 32767).astype(np.int64).tolist()
    def qlin(prefix: str, in_frac: int, out_frac: int, bits: int = 8) -> dict:
        weight, bias = state[prefix + ".weight"], state[prefix + ".bias"]
        fw = fw_for(weight, bits); acc_frac = in_frac + fw
        low, high = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
        return {"w": np.clip(np.round(weight * 2 ** fw), low, high).astype(np.int64).reshape(-1).tolist(),
                "b": np.round(bias * 2 ** acc_frac).astype(np.int64).tolist(),
                "fw": fw, "shift": acc_frac - out_frac}

    r, qf, kf, vf, hf, lf = (fr[k] for k in ("res", "q", "k", "v", "h", "logits"))
    graph = {"dims": {"CTX": CTX, "DIM": dim, "N_HEADS": 1,
                       "FFN_DIM": hidden, "VOCAB": vocab_size}, "fracs": fr,
             "emb": {"tok": qemb(state["tok_emb.weight"]), "pos": qemb(state["pos_emb.weight"])},
             "layers": [{"wq": qlin("block.wq", r, qf, block_weight_bits),
                         "wk": qlin("block.wk", r, kf, block_weight_bits),
                         "wv": qlin("block.wv", r, vf, block_weight_bits),
                         "wo": qlin("block.wo", vf, r, block_weight_bits),
                         "w1": qlin("block.w1", r, hf, block_weight_bits),
                         "w2": qlin("block.w2", hf, r, block_weight_bits)}],
             "head": qlin("head", r, lf),
             "attn": {"dshift": 0, "lut": [round(255 * math.exp(-i / 8)) for i in range(64)],
                      "lut_n": 64, "logit_shift": 0}}
    # Match the integer LUT to the float attention temperature.  The LUT stores
    # exp(-i / 8), while a score delta has q_frac + k_frac fractional bits and
    # float attention divides by sqrt(dim).  Scaling from the largest observed
    # score spread makes one outlier flatten every ordinary attention row; the
    # scale is a property of the graph and therefore must be derived from its
    # fixed-point contract instead.
    graph["attn"]["dshift"] = max(
        0, round(qf + kf - 3 + 0.5 * math.log2(dim))
    )
    graph["attn"]["contract"] = {
        "score_delta_scale": {"multiplier": 1,
                              "right_shift": graph["attn"]["dshift"],
                              "clamp_min": 0, "clamp_max": 63},
        "lut_size": 64, "probability_scale": 255,
        "probability_sum_bits": 16, "division": "truncate_toward_zero",
        "zero_sum_denominator": 1,
    }
    quant = QuantModel(graph)
    logmax = max(max(abs(value) for value in quant.forward(tokens)) for tokens in calibration)
    graph["attn"]["logit_shift"] = max(0, round(math.log2(logmax / 200))) if logmax > 200 else 0
    return graph


def greedy(quant: QuantModel, prompt: list[int], eos: int, steps=8) -> list[int]:
    sequence = list(prompt)
    output = []
    for _ in range(steps):
        token, _ = quant.next_token(sequence[-CTX:])
        if token == eos: break
        output.append(token); sequence.append(token)
    return output


def evaluate(graph: dict, rows: list[dict], stoi: dict[str, int], vocab: list[str]) -> dict:
    quant = QuantModel(graph); eos = stoi["<eos>"]
    grouped: dict[tuple[str, str], list[list[str]]] = {}
    for row in rows:
        grouped.setdefault((row["state_id"], row["action"]), []).append(row["narration"])
    correct = total = exact = consistent = 0
    unique = set()
    for (state_id, action), references in grouped.items():
        row = next(r for r in rows if r["state_id"] == state_id and r["action"] == action)
        prompt = [stoi[token] for token in row["prompt"]]
        target = [stoi[token] for token in references[0]] + [eos]
        context = list(prompt)
        for expected in target:
            predicted, _ = quant.next_token(context[-CTX:])
            correct += predicted == expected; total += 1; context.append(expected)
        output = [vocab[token] for token in greedy(quant, prompt, eos)]
        exact += output in references
        consistent += output in references  # strict: only a transition-valid reference passes
        unique.add(" ".join(output))
    count = len(grouped)
    return {"token_accuracy": correct / total, "exact_match": exact / count,
            "state_consistency": consistent / count, "contradiction_rate": 1 - consistent / count,
            "unique_responses": len(unique), "evaluated_transitions": count}


def parameter_count(vocab: int, dim: int, hidden: int) -> int:
    return (vocab + CTX) * dim + 4 * dim * dim + 2 * dim * hidden + 5 * dim + hidden + vocab * dim + vocab


def train_shape(dim: int, hidden: int, epochs: int, vocab: list[str],
                train_rows: list[dict], validation_rows: list[dict]) -> dict:
    torch.manual_seed(SEED + dim); random.seed(SEED + dim)
    stoi = {token: i for i, token in enumerate(vocab)}
    x, y = tensors(train_rows, stoi)
    model = AdventureModel(len(vocab), dim, hidden)
    optimizer = torch.optim.AdamW(model.parameters(), lr=3e-3, weight_decay=1e-4)
    loader = DataLoader(TensorDataset(x, y), batch_size=128, shuffle=True,
                        generator=torch.Generator().manual_seed(SEED + dim))
    model.train()
    for epoch in range(epochs):
        qat = epoch >= epochs - max(10, epochs // 3)
        for xb, yb in loader:
            logits = model(xb, qat=qat)
            loss = F.cross_entropy(logits.reshape(-1, len(vocab)), yb.reshape(-1), ignore_index=-100)
            optimizer.zero_grad(); loss.backward(); optimizer.step()
    model.eval()
    calibration = []
    for row in (train_rows[:192] + validation_rows[:64]):
        ids = [stoi[token] for token in row["prompt"] + row["narration"]]
        calibration.append(ids[:CTX])
    graph = quantize(model, dim, hidden, calibration, len(vocab))
    metrics = evaluate(graph, validation_rows, stoi, vocab)
    metrics.update({"dim": dim, "ffn_dim": hidden,
                    "parameters": parameter_count(len(vocab), dim, hidden), "context": CTX})
    directory = OUT / f"d{dim}-f{hidden}"
    directory.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), directory / "model.pt")
    (directory / "model_quant.json").write_text(json.dumps(graph) + "\n", encoding="utf-8")
    (directory / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics))
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=35)
    args = parser.parse_args()
    vocab = json.loads((DATA / "vocab.json").read_text(encoding="utf-8"))["tokens"]
    train_rows, validation_rows = read_rows("train"), read_rows("validation")
    OUT.mkdir(parents=True, exist_ok=True)
    metrics = [train_shape(dim, hidden, args.epochs, vocab, train_rows, validation_rows)
               for dim, hidden in SHAPES]
    # Latency proxy is parameter count. Require at least 8K parameters, then
    # choose the most accurate smallest candidate within 1 point of the best.
    eligible = [m for m in metrics if m["parameters"] >= 8000]
    best_accuracy = max(m["token_accuracy"] for m in eligible)
    selected = min((m for m in eligible if m["token_accuracy"] >= best_accuracy - 0.01),
                   key=lambda m: m["parameters"])
    source = OUT / f"d{selected['dim']}-f{selected['ffn_dim']}" / "model_quant.json"
    shutil.copy2(source, ROOT / "adventure" / "model_quant.json")
    shutil.copy2(DATA / "vocab.json", ROOT / "adventure" / "vocab.json")
    report = {"shapes": metrics, "selection": selected,
              "selection_rule": "best validation token accuracy within 1 point, then smallest >=8K"}
    (OUT / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"selected d{selected['dim']}-f{selected['ffn_dim']}")


if __name__ == "__main__":
    main()
