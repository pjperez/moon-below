# Technical overview

Moon Below separates deterministic world truth from generated language.

```mermaid
flowchart LR
    S["Deterministic game state"] --> E["Nine structured prompt tokens"]
    E --> T["Quantized transformer"]
    T --> L["Next-token logits"]
    S --> M["Semantic candidate mask"]
    L --> P["Seeded constrained sampling"]
    M --> P
    P --> C["KV cache update"]
    C --> T
    P --> R["Dirty-tile text renderer"]
```

## Deterministic state

The engine owns 14 rooms, inventory, local mechanisms, water, lamp resources,
knowledge, corruption, the Warden, turn progression, legal actions, and six
ending predicates. The model cannot create an item, move the player, or change
an ending. A transition first computes the new authoritative state and a
semantic outcome class.

## Prompt encoding

The encoder emits exactly nine tokens:

1. room;
2. light;
3. threat relation;
4. player condition;
5. salient inventory item;
6. local object/mechanism state;
7. action family;
8. transition outcome;
9. narrative mood.

These tokens fit at the front of a 20-token context. Generation can expose at
most ten visible tokens and then EOS.

## Inference and generation

The production model is one causal transformer layer with dimension 24, one
head, and a 32-wide ReLU feed-forward block. Embeddings and activations are
fixed point; packed internal matrices use six effective weight bits in int8
storage, while the output head uses int8. Accumulators are int32.

The first sampled token uses rank weights over valid model candidates. Later
tokens continue autoregressively under the same state-aware lexical/grammar
surface. The cartridge keeps a persistent xorshift16 PRNG state so repeating an
action can vary wording without replacing the game state.

## Semantic masks

Masks are generated from outcome vocabulary, state grounding, ending stage,
and short grammatical constraints. They remove impossible tokens—such as an
item absent from the state—but do not store token order for a complete sentence.
If a filter would empty a model surface, a bounded fallback preserves progress.

## Rendering

The UI maintains a 20×17 shadow tile map and a bitset of changed cells. Up to
four direct font-tile writes are performed per VBlank. Cursor movement touches
only its old and new cells; screen transitions use bounded full redraws.

## Verification

- Python and native C compare every logit and final attention row on 98 contexts.
- Python and the Game Boy compare state, prompts, mask hashes, candidates,
  selected tokens, and PRNG state along a complete real-input route.
- 2,664 exhaustive engine vectors compare Python and native C transitions.
- ROM audit rejects complete reference narration and sentence-table symbols.
- Proof mode shows same-state variation and changed-state conditioning using the
  same production inference path.
