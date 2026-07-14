# ML context proof

Proof mode is an optional player-facing demonstration of the same inference
path used by normal narration. It is not a prerecorded animation and does not
load demonstration sentences.

Press **START** during gameplay. The screen shows:

- a named held-out challenge state;
- `GENERATED, NOT STORED` narration;
- active mask size;
- current sampling seed;
- leading model candidates;
- controls to resample or change state.

Press **A** to keep the state fixed and advance the seed. Press **SELECT** to
change the challenge state. Press **START** for token data: model dimensions,
short model fingerprint, exact nine prompt IDs, selected token, model scores,
and an attention checksum.

## What it demonstrates

1. **Production inference is live.** The benchmark marker, token frames,
   candidates, selected token, and output all come from the ROM generator.
2. **Same-state variation exists.** A release run generated both
   `soft sound remains under the cellar .` and
   `in the cellar your breath answers water .` for the same challenge state.
3. **State conditions output.** Changing the Warden state produced
   `iron steps answer in the cellar .`.
4. **The model is identifiable.** The release fingerprint is
   `E4757CDAC4FD154C`.

## What it does not prove by itself

Two varying sentences do not independently rule out every possible lookup
scheme. The stronger evidence is combined:

- source-level absence of sentence/phrase tables;
- generated unordered mask structures;
- exact next-token candidate and PRNG traces;
- different valid continuations across held-out prompts;
- ROM binary scans against every known reference narration;
- absence of suspicious table symbols in the linker map.

Proof mode is isolated from ordinary play so model IDs and numeric state do not
damage the game's atmosphere.
