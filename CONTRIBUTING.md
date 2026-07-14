# Contributing

Keep the deterministic engine authoritative and keep complete narration
sentences out of runtime tables. Changes to world rules, prompts, masks, model
artifacts, or Game Boy arithmetic must include the relevant parity and behavior
tests.

Before opening a pull request, run:

```sh
make test
make safety
```

Release-affecting changes must pass `make verify`. Do not update
`release-fingerprints.json` merely to silence a mismatch; explain and review the
identity change first. Generated C files should be produced by
`tools/generate_release_inputs.py`, not edited manually.

Please keep player-facing documentation spoiler-light. Tests may encode detailed
ending predicates when they are needed to protect deterministic game behavior.
