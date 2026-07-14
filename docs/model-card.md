# Moon Below narration model card

## Summary

This model is a narrow causal transformer trained only to narrate Moon Below
state transitions. It is not a conversational or general-purpose language
model. A deterministic game engine and semantic masks constrain its use.

## Architecture

| Field | Value |
| --- | ---: |
| Candidate | `d24-f32-v232` |
| Parameters | 15,840 |
| Layers / heads | 1 / 1 |
| Embedding dimension | 24 |
| FFN dimension | 32 |
| Context | 20 tokens |
| Vocabulary | 232 tokens |
| Prompt | 9 structured tokens |
| Visible output | 4–10 tokens, then EOS |
| Internal weight precision | 6 effective bits in int8 |
| Output head | int8 |
| Activations / accumulators | int16 / int32 |

Model fingerprint: `E4757CDAC4FD154C`
Graph SHA-256: `E4757CDAC4FD154CB510B56803B241EBCEAC3DAB096C40E1CDDF43C378193EA5`

## Training data

The generator enumerates reachable state/action cases from the deterministic
engine and renders them through project-authored controlled narration families.
It creates 15,000 valid records and 3,000 controlled contradiction records,
grouped by lineage across train/validation/test splits. The vocabulary contains
structured state tokens and a small visible lexicon. No web or book corpus is
used.

The selected schedule is 92 epochs followed by a four-epoch lower-learning-rate
fine-tune, for 96 total epochs. Training used one CPU thread and fixed random
seeds. The recorded final training/evaluation run took 18.98 seconds on the
development host; this is not a portable performance claim.

## Held-out quality

| Metric | Value |
| --- | ---: |
| Token accuracy | 88.14% |
| Exact match | 86.84% |
| Semantic consistency | 96.71% |
| Known contradiction rate | 0.00% |
| Malformed output rate | 0.00% |
| Held-out route validity | 88.24% |
| Ending transition validity | 93.55% |
| Macro outcome validity | 97.15% |
| Sampled semantic consistency | 91.02% |

Production masks and a separate integer-prompt audit apply stricter runtime
gates than the unconstrained quality graph.

## Intended use

- Generate short atmospheric English narration for Moon Below transitions.
- Demonstrate exact quantized inference on Game Boy-compatible hardware.
- Support education and research into small embedded language models.

## Out-of-scope use

- General text generation, chat, factual answering, translation, or safety-
  critical decisions.
- Narrating arbitrary games without retraining and regenerating masks.
- Treating output as authoritative world state.

## Known failure modes

- Repetition and awkward compact grammar can occur.
- A valid sentence may be less specific than a human-written alternative.
- Masks materially influence lexical validity, so the model should not be
  described as unconstrained generation.
- Automated semantic references cannot replace blind human quality evaluation.
- The small lexicon cannot express arbitrary player intent.

## Reproducibility

The quantized graph and PyTorch checkpoint are committed. `make rom` uses the
versioned graph without retraining. `make train-release-model` reproduces the
recorded schedule and intentionally replaces selected artifacts; run it in a
disposable clean checkout. Exact retraining bytes can still vary if PyTorch,
platform math, or thread behavior differs, so the public release identity is
the committed graph hash plus its parity results.
