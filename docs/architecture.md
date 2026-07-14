# Repository and runtime architecture

Moon Below uses a game-owned subset of DMGFormer. It is intentionally
self-contained: DMGFormer is provenance, not a build dependency.

```text
adventure/game/        Python world, data, training, evaluation
train/                   integer graph and C export helpers
native/                  desktop C arithmetic reference
gb/src/                  Game Boy engine, inference, UI, generated artifacts
tools/                   build, audit, emulator verification, packaging
tests/                   deterministic and exact-parity gates
build/reports/           generated machine-readable evidence
screenshots/ + media/    production-ROM public media
releases/                generated public archive and checksums
```

## Ownership boundaries

| Component | Owns | Must not own |
| --- | --- | --- |
| Game engine | state, legal actions, Warden, outcomes, endings | prose wording |
| Prompt encoder | compact state/outcome representation | hidden world mutation |
| Transformer | next-token scores and contextual wording | game truth |
| Semantic mask | impossible-token removal | complete sentences |
| UI state machine | screens, navigation, dirty rendering | inference workspace |
| Release tools | fingerprints, evidence, packaging | silently retrained weights |

## Bank layout

Bank 0 holds entry points, interrupts, trampolines, and hot orchestration. Cold
game engine/world work is in bank 6; generated prefix projections use bank 7;
semantic masks use bank 5; UI and compute helpers use switchable banks. Model
storage spans dedicated banks selected through MBC5.

The final linker report is authoritative. Current Bank 0 use is 14,201 of
15,872 usable bytes, leaving 1,671 bytes. Every switchable bank is at or below
16,384 bytes.

## Build graph

`tools/generate_release_inputs.py` deletes and regenerates world tables, golden
encoder vectors, dataset records, model package, C model metadata, bank storage,
compute layout, exact prefix K/V projections, and masks. `tools/build_rom.py`
then compiles cold modules into explicit banks and links the final MBC5 ROM.

No path reaches into another checkout. GBDK, Python packages, a native C
compiler, and PyBoy are documented external tools.
