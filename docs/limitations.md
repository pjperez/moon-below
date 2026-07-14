# Limitations

## Model scope

Moon Below uses a 15,840-parameter model with a 232-token specialized
vocabulary. It cannot chat, answer arbitrary questions, understand free-form
commands, or narrate worlds outside its training representation. Output is
short, sometimes repetitive, and occasionally grammatically compressed.

Semantic masks materially constrain vocabulary. They are not sentence tables,
but it would be misleading to describe generation as unconstrained. The model
chooses token order and wording within state-valid surfaces.

## Evaluation

Model semantics are evaluated against controlled valid families. That detects
known contradictions and malformed output but cannot measure all ambiguity or
literary quality. Automated route sessions are not a substitute for blind
human evaluation. No large external player study has been conducted.

## Hardware status

The ROM is built with GBDK for Game Boy-compatible hardware and tested in PyBoy
DMG mode. It has not yet been flashed and validated on an original Nintendo DMG
in an uninterrupted recorded run. Current 1.784-second average and 1.892-second
worst token timings are emulator measurements. The release is therefore
`v1.0.0-rc1`.

## Memory margin

Bank 0 has 1,671 bytes free. This passes the 1 KiB hard gate but is below the
2 KiB advisory preference. Static WRAM leaves 3,705 bytes between the end of
static allocation and the top of WRAM; actual stack depth is covered by the
accepted architecture but not exhaustively measured on physical hardware.

## Reproducibility

ROM linking is byte reproducible under the pinned toolchain in the automated
double-link test. Raw map files include host paths and are sanitized for public
packaging. Exact retrained PyTorch checkpoint bytes may differ across CPU,
library, or thread implementations even with fixed seeds; the committed
quantized graph is the release identity.

## Intellectual honesty

The project does not claim to be the first transformer or generative game on a
Game Boy. It does not claim original-hardware verification yet. It does not
claim that constraints are absent. It claims a complete local integer
transformer generates visible state-conditioned narration token by token, and
supports that claim with source, parity traces, ROM audits, and fingerprints.
