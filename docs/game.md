# Playing Moon Below

Moon Below is a compact horror adventure set beneath an abandoned observatory
during an eclipse. You have until morning to reach the Moon Gate and decide its
fate. The observatory is a deterministic world: objects stay taken, machinery
stays configured, water and lamp fuel change according to rules, and choices
lead to one of six endings.

## What to expect

- Fourteen connected locations with shortcuts and dangerous crossings.
- Ten important objects and several mechanisms that can be solved in different orders.
- Three broad approaches: escape quickly, understand and bind what is below, or
  turn/sever/claim the gate after deeper preparation.
- A Warden that moves in response to sound and target selection.
- Short narration generated from the current state rather than a transcript.

This is not a parser game. The action grid always shows the actions that are
currently legal. `LOOK`, `LISTEN`, and `WAIT` are useful information-gathering
choices, not filler. Loud machinery may solve a problem while also attracting
the Warden.

## Controls

- **D-pad:** select an action in the two-column grid.
- **A:** act or continue a generated story segment.
- **SELECT:** named inventory, condition, and learned clues.
- **START:** optional ML context proof.
- **B:** back; from gameplay, return to the title.

## The first few minutes

The generated prologue establishes the observatory, your position, the Warden,
and the Moon Gate. In the cellar, inspect the room and listen before choosing a
route. The status screen uses plain language: it does not expose engine flags or
numeric threat distance.

## Sound and the Warden

Actions produce deterministic noise levels. The Warden maintains a target,
alertness, and position on its own movement graph. A loud action can retarget it;
quiet turns still allow patrol behavior. `LISTEN` reports contextual evidence,
but does not reveal exact hidden coordinates.

## Replayability and spoilers

Six endings have materially different prerequisites and consequences. The main
guide deliberately omits their predicates. Detailed route and ending documents
remain in `docs/game-design.md` and `docs/endings.md`; both should be treated as
spoiler material.
