"""Shared configuration and vocabulary utilities for DMGFormer.

Keep these dimensions tiny and in sync with the C code (transformer.h).
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS_PATH = os.path.join(HERE, "corpus.txt")
VOCAB_PATH = os.path.join(HERE, "vocab.json")
MODEL_PATH = os.path.join(HERE, "model.pt")
QUANT_PATH = os.path.join(HERE, "model_quant.json")

# --- Model dimensions (must match gb/src/transformer.h and native/transformer.h) ---
CTX = 8        # context length (tokens)
DIM = 16       # embedding / hidden dimension
N_HEADS = 1    # attention heads
N_LAYERS = 1   # transformer blocks
FFN_DIM = 32   # feed-forward hidden dimension

SPECIALS = ["<pad>", "<bos>", "<eos>"]


def read_corpus():
    with open(CORPUS_PATH, "r", encoding="utf-8") as f:
        lines = [ln.strip() for ln in f if ln.strip()]
    return lines


def build_vocab():
    """Build a deterministic word-level vocabulary: specials first, then sorted words."""
    lines = read_corpus()
    words = set()
    for ln in lines:
        for tok in ln.split():
            words.add(tok)
    ordered = list(SPECIALS) + sorted(words)
    stoi = {w: i for i, w in enumerate(ordered)}
    itos = {i: w for i, w in enumerate(ordered)}
    return ordered, stoi, itos


def save_vocab(ordered):
    with open(VOCAB_PATH, "w", encoding="utf-8") as f:
        json.dump({"tokens": ordered}, f, indent=2)


def load_vocab():
    with open(VOCAB_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    ordered = data["tokens"]
    stoi = {w: i for i, w in enumerate(ordered)}
    itos = {i: w for i, w in enumerate(ordered)}
    return ordered, stoi, itos


def encode(text, stoi):
    ids = []
    for tok in text.split():
        if tok not in stoi:
            raise ValueError(f"unknown token: {tok!r}")
        ids.append(stoi[tok])
    return ids


def decode(ids, itos):
    return " ".join(itos[i] for i in ids)
