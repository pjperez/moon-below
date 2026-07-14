# The transformer on Game Boy

The original DMG CPU is an LR35902/SM83-class 8-bit processor at roughly 4.19
MHz. It has no floating-point unit, multiplication instruction, cache, or flat
large memory. Moon Below runs the complete visible inference path inside a
128 KiB MBC5 ROM while sharing 8 KiB WRAM with the game and UI.

## Numerical representation

- Token and positional embeddings: int16.
- Internal weights: signed values with six effective bits in int8 storage.
- Output head: int8.
- Activations and residuals: int16.
- Dot products and biases: int32.
- Attention probabilities: integer Q0.8 values whose row sum is bounded.
- Rounding, shifts, clamps, and division: specified in
  `docs/quantized-tensor-contract.md` and compared bit exactly.

There is no floating-point approximation in the ROM path.

## Banked model access

MBC5 exposes one 16 KiB switchable window. The model compiler packs tensors
into physical regions and emits bank metadata. Readers split cross-bank spans
without exposing cartridge details to transformer code. Hot small compute
weights are also emitted in column-major signed-magnitude form for the assembly
matrix kernel.

## KV cache and projected prefixes

Autoregressive generation caches K/V values so a new token does not recompute
the visible suffix. Eight of the nine structured prompt positions use generated
exact K/V projections indexed by position and token. These projected prefixes
are not approximate: parity tests compare them to the ordinary quantized
forward path.

## Multiplication and dot products

The LR35902 has no multiply instruction. Hot products use quarter-square
identities and a ROM lookup table; specialized assembly dot kernels reduce loop
and call overhead. Attention has a dedicated dot path, while exact C reference
implementations remain available for parity.

## Masked output head

The full head has 232 output rows, but a state/outcome mask supplies the valid
candidate IDs for each position. The runtime evaluates only those rows. This is
both a semantic safeguard and a major latency reduction; it does not predetermine
the winning token.

## Memory and timing

- Model parameters: 15,840.
- Model storage reported by the compiler: 23,344 bytes including layout.
- Static WRAM: 4,487 bytes.
- Minimum stack headroom: 3,705 bytes.
- Average inference: 106.55 frames / 1.784 seconds per token.
- Worst accepted token: 113 frames / 1.892 seconds.

Timing is counted by a VBlank interrupt in PyBoy DMG mode at 59.7275 frames per
second. Token inference and tile rendering are recorded separately.

## Accepted optimizations

- exact KV cache;
- exact projected prompt prefixes;
- semantic candidate output-head pruning;
- column-major fixed matrices;
- LR35902 dot kernels;
- quarter-square multiplication;
- bank-aware packing and streamed reads;
- dirty-tile UI updates.

## Rejected or deferred work

- Approximate K/V prefixes were rejected in favor of exact parity.
- A tied embedding/output head was not adopted because the selected runtime and
  quality evidence use an untied head.
- Larger candidates were rejected when their quality did not justify storage or
  latency.
- Physical-DMG timing is not claimed without a recorded hardware run.
