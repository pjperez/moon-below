# Moon Below — Narration State Schema

The transformer is a short-form narrator after the deterministic engine has resolved an action. It receives only transition-relevant truth, never decides an outcome, and never supplies the only warning or clue.

## Context contract

The model context is 20 tokens. Moon Below uses a fixed nine-token prompt:

| Slot | Category | Example | Selection rule |
|---:|---|---|---|
| 0 | Room | `<ROOM_PUMP>` | Exact post-action room, or source room for an ending transition |
| 1 | Light | `<LIGHT_AMBIENT>` | Ambient, lamp-lit, or dark after the action |
| 2 | Threat | `<THREAT_NEAR>` | Still, echo, near, or collision from deterministic graph distance |
| 3 | Player condition | `<COND_TAINTED>` | Clear, tainted (1), corrupt (2), possessed (3) |
| 4 | Salient item | `<ITEM_MIRROR>` | One transition-relevant inventory/object item by fixed priority |
| 5 | Local object | `<OBJ_ORRERY_ALIGNED>` | The acted-on or most changed local object class |
| 6 | Action | `<ACTION_TOUCH>` | One of ten verb kinds |
| 7 | Outcome | `<OUTCOME_HATCH_ALIGNED>` | Exact resolved semantic outcome class |
| 8 | Mood | `<MOOD_DISCOVERY>` | Watchful, dread, discovery, loss, irreversible, or ending |

Training and runtime sequence:

```text
9 prompt tokens
+ 4–10 visible narration tokens, including punctuation
+ 1 EOS token
<= 20 total tokens
```

The hard visible maximum is ten tokens including the final period or comma. Most targets should contain five to eight. There is no free-form input and no long exposition.

## Compression of world state

The encoder does not serialize all 16 game-state bytes into the prompt. It derives the smallest facts necessary to describe the already-resolved transition:

- **Room** gives exact local identity.
- **Light** compresses ambient light, lamp state, and fuel exhaustion.
- **Threat** compresses Warden position, target, and alertness into player-relevant proximity.
- **Condition** compresses corruption and its tonal effect.
- **Salient item** is selected by priority: action target → item gained/lost → ending requirement changed → Moon Key → feather → none.
- **Local object** identifies the deterministic subject or resulting local state.
- **Action and outcome** preserve the exact semantic transition.
- **Mood** lets the same factual outcome use discovery, pressure, loss, or final tone.

Remote state is omitted unless it changes the current sentence's valid semantics. For example, crank placement is irrelevant when Vesper allies, and Vesper state is irrelevant when the pump drains. If an omitted fact would make a sentence contradictory, the dataset generator must either select it as salient/local or split the outcome class.

The nine-slot order never changes. Missing categories use explicit `NONE` tokens; prompt length never changes. This preserves projected-prefix optimization opportunities and Python/native/Game Boy parity.

Implementation note: lamp lit, lamp extinguished, and lamp refilled use three
separate slot-7 outcome tokens. They cannot be collapsed because ambient rooms
intentionally report `LIGHT_AMBIENT` regardless of lamp state; slot 7 must retain
the exact resolved transition there.

## Derivation rules

### Light

- `<LIGHT_AMBIENT>` in Rain Court, Owl Roost, and Dome.
- `<LIGHT_LIT>` in any other room with lamp on and fuel greater than zero.
- `<LIGHT_DARK>` otherwise.

### Threat

- `<THREAT_COLLISION>` only for the Taken Below transition or a prevented collision.
- `<THREAT_NEAR>` for graph distance one or a Warden camped at the current sanctuary threshold.
- `<THREAT_ECHO>` for distance two or nonzero alertness at greater distance.
- `<THREAT_STILL>` otherwise.

### Condition

- corruption 0 → `<COND_CLEAR>`;
- corruption 1 → `<COND_TAINTED>`;
- corruption 2 → `<COND_CORRUPT>`;
- corruption 3 → `<COND_POSSESSED>`.

The model may sound hostile at high corruption but may not assert false game state. “The key wants the gate” is valid atmosphere; “the door is open” when it is closed is a contradiction.

### Mood

Mood is deterministic transition metadata, not sentiment chosen by the model:

- `<MOOD_WATCHFUL>` for ordinary look, listen, and travel;
- `<MOOD_DREAD>` for nearby threat, corruption gain, and dangerous failures;
- `<MOOD_DISCOVERY>` for clues, items, and opened routes;
- `<MOOD_LOSS>` for resource use, spent protection, and capture approach;
- `<MOOD_IRREVERSIBLE>` for crank, mirror, Vesper, or forced-orrery commitments;
- `<MOOD_ENDING>` for ending transitions.

## Salient-item priority

To make encoder parity testable, the priority is fixed:

1. object explicitly targeted by TAKE/USE/TOUCH;
2. object consumed or installed by the outcome;
3. feather if it prevented capture;
4. Moon Key if corruption or a gate action changed;
5. mirror or prism if the lens-focus predicate changed;
6. crank if a route predicate changed;
7. lamp if light/fuel changed;
8. `<ITEM_NONE>`.

No implementation may choose a different item merely to improve a sentence.

## Outcome classes

Outcome tokens should describe semantic families, not every full sentence and not every room/action Cartesian product. Initial families include:

- room observed: calm, dark, tainted, threatened;
- threat heard: far, adjacent, exact threshold;
- travel: quiet, dark stumble, flooded crossing, noisy gear walk;
- item: taken, absent, already held, consumed, installed;
- lamp: lit, extinguished, refilled, fuel lost, empty;
- machine: primed, pump drained, clockwork opened, crank unavailable;
- knowledge: echo learned, chart learned, rune learned;
- puzzle: fork failed, Reliquary opened, vein opened, alignment true, alignment forced;
- relationship: Vesper wary, allied, warning, fled, feather granted;
- corruption: gained, cleansed, maximum;
- threat defense: hide waiting, hide evasion, feather ward, captured;
- gate: unknown refused, bind, turn, sever, claim;
- escape and each ending.

The expected first pass is 28–36 outcome tokens. Room identity, light, threat, item, object, and mood carry orthogonal distinctions that would otherwise multiply outcome count.

## Generation constraints

Runtime decoding may apply semantic token masks by outcome class, but it must not encode a sentence path or phrase trie.

Allowed:

- forbid “opens” for a locked/failed outcome;
- forbid another room's unique noun;
- require EOS by the context limit;
- prevent special prompt tokens from becoming visible;
- remove impossible ending words for ordinary transitions;
- apply broad grammatical classes such as valid sentence starts.

Not allowed:

- force `cold → shadows → fill → the → room`;
- store complete or nearly complete sentence alternatives in ROM;
- let a mask choose all content words for a transition;
- map seed values to sentence templates;
- use the model's word choice to grant knowledge or change state.

Repeated unchanged observations must vary at more than one word position and must also change semantically when light, threat, corruption, or an important carried item changes.

## 12. Narration examples

These examples are training-design references, not runtime strings. Each group gives several valid outputs for one deterministic transition. Periods count as tokens.

### 1. Take the lamp — clear, Warden still

- `you take the brass lamp .`
- `the cold lamp is your light .`
- `brass light wakes in your hand .`

### 2. Enter the Workshop in darkness — dark stumble

- `glass wakes under your step .`
- `your step wakes the thin glass .`
- `dark glass answers your step .`

### 3. Lamp burns one fuel — threat echo

- `the lamp light is low .`
- `your pale flame falls .`
- `light falls as the Warden answers .`

### 4. Refill the lamp with oil

- `oil wakes the pale flame .`
- `the lamp light rises .`
- `light rises in the glass .`

### 5. Prime the pump instead of refilling

- `oil ends the iron sound .`
- `the old pump remains in silence .`
- `oil is under the old gears .`

### 6. Install crank at the pump — irreversible

- `the crank wakes the deep pump .`
- `water drains below the bones .`
- `the drain opens under the bones .`

### 7. Install crank at clockwork — irreversible

- `old gears turn above you .`
- `the dome stair opens in silence .`
- `the crank opens the dome stair .`

### 8. Learn the echo pattern

- `low high low answers below .`
- `three notes and the pump wakes .`
- `the pump answers three notes .`

### 9. Strike the fork without knowledge — failed action

- `the silver door refuses you .`
- `one note wakes the bones .`
- `the fork wakes a near sound .`

### 10. Open the Reliquary with knowledge

- `three notes open the silver door .`
- `the door opens in silence .`
- `silver answers the fork .`

### 11. Ring the bell while threat is far

- `the bell wakes the Warden .`
- `one sound wakes the Warden .`
- `the Warden follows the bell .`

### 12. Ring the bell while threat is near

- `the near Warden answers the bell .`
- `the bell wakes the Warden near you .`
- `your bell is near the Warden .`

### 13. Take the Moon Key — corruption gained

- `the key stains your hand .`
- `cold silver is in your hand .`
- `the moon wakes in the key .`

### 14. Read the Chart — discovery

- `the chart opens the bind rune .`
- `the chart is the bind key .`
- `true turn is under the moon .`

### 15. Enter the Roost with lamp lit — Vesper wary

- `the owl turns from your flame .`
- `pale wings close above the owl .`
- `the owl remains behind the light .`

### 16. Ally with Vesper — lamp off, low corruption

- `the owl remains near you .`
- `one pale feather falls .`
- `the owl is still near you .`

### 17. Vesper refuses at corruption two

- `the owl refuses the black key .`
- `the owl remains but not near .`
- `pale wings turn from your hand .`

### 18. Vesper flees at corruption three

- `the pale wing is gone .`
- `the owl is gone under the moon .`
- `the empty roost refuses you .`

### 19. Purify the key with the mirror — resource trade-off

- `the mirror clears the black key .`
- `silver clears your hand .`
- `black stains are in the mirror .`

### 20. Install the unscarred mirror in the Dome

- `silver light wakes in the lens .`
- `pale light wakes in the lens .`
- `the lens opens with silver .`

### 21. Truly align the orrery — discovery

- `three gears turn under the true moon .`
- `the shaft door opens in silence .`
- `pale gears open the shaft .`

### 22. Force the orrery — corruption and danger

- `the Warden wakes with the gears .`
- `black light wakes in the gears .`
- `you break the old gears open .`

### 23. Warden becomes adjacent after a quiet action

- `the Warden is near the door .`
- `one step answers behind you .`
- `chain and breath are near .`

### 24. A hide prevents capture

- `chain turns from your dark breath .`
- `the Warden turns without you .`
- `you are hidden in the dark .`

### 25. The feather prevents capture — resource loss

- `the feather turns the Warden .`
- `the Warden returns below .`
- `pale wings turn the chain .`

### 26. Cross the Moon Shaft with the key

- `the key turns below .`
- `chain follows into the shaft .`
- `the gate wakes under your hand .`

### 27. Touch an unknown rune — failed action

- `the old rune stains you .`
- `black light refuses your hand .`
- `the gate remains still .`

### 28. Approach BIND — morally ambiguous

- `bind shuts the Warden under the gate .`
- `the Warden remains under the gate .`
- `the gate shuts with the Warden .`

### 29. Approach TURN — catastrophic warning

- `the gate turns above .`
- `the chain falls from the Warden .`
- `the moon gate opens above .`

### 30. SEVER succeeds — hidden ending

- `silver light and chain break .`
- `the Warden rises without shadow .`
- `morning rises without shadow .`

### 31. CLAIM succeeds — corruption ending

- `the chain is in your hand .`
- `you are the moon gate .`
- `the Warden is you .`

### 32. Captured after making noise

- `the Warden answers your sound .`
- `cold chain and Warden take you below .`
- `iron ends your steps .`

Examples 11–12 and 15–18 demonstrate that the same action or subject changes semantically with threat, light, corruption, and relationship state. Examples 1, 10, 20, and 21 retain multiple wording paths without changing truth.

## 13. Controlled vocabulary proposal

The production vocabulary is capped at **232 tokens**.

### Special and structured tokens: about 97

| Class | Count | Examples |
|---|---:|---|
| Infrastructure | 3 | `<pad>`, `<bos>`, `<eos>` |
| Rooms | 14 | one token per room |
| Light | 3 | ambient, lit, dark |
| Threat | 4 | still, echo, near, collision |
| Condition | 4 | clear, tainted, corrupt, possessed |
| Salient item | 9 | none plus eight inventory items |
| Local object | 16 | pump states, bell, Vesper, orrery, gate, water, door |
| Action | 10 | one per verb kind |
| Outcome | 28 target | semantic families listed above; split only when another slot cannot preserve truth |
| Mood | 6 | watchful, dread, discovery, loss, irreversible, ending |

### Visible tokens: about 129 plus two punctuation tokens

| Class | Proposed words |
|---|---|
| Common grammar | `a the you your it its in into through under above below behind near from with without and but as is are was remains only no not still one three true` |
| Room/location | `cellar pump stair hall archive glass bones shrine rain court roost dome shaft gate room door` |
| Objects | `lamp brass oil flame crank key fork mirror prism feather chart bell chain lens rune water drain gears iron silver owl wing wings hand note notes sound` |
| Actions | `take carry light burn open close turn turns bind break wait listen leave` |
| Atmosphere | `cold dark pale blue black wet old empty soft low high deep thin moon morning shadow light silence eclipse dead gone` |
| Threat | `step steps hunts follows returns Warden breath claws hidden` |
| Outcomes | `opens shuts falls rises drains cracks answers refuses escapes ends wakes stains clears` |
| Punctuation | `. ,` |

Exact tense and number forms must be audited because this tokenizer treats each form as a full token. Dataset writing should prefer one productive form rather than add `open`, `opens`, `opened`, and `opening` casually.

### Expensive or unnecessary words

- Use visible `dome`, not `observatory`, except the static room header.
- Use `shrine`, not visible `reliquary`.
- Use `stain`, not visible `corruption`.
- Avoid character backstory words such as `apprentice`, `astronomer`, and proper keeper names; fixed labels can carry them if needed.
- Avoid synonyms with identical function: choose `near` over adding `adjacent`, `close`, and `nearby` to generated text.
- Avoid subwords unless model experiments prove they improve quality without lengthening already slow sentences.
- Keep `Vesper` only if blind readability tests show the name matters; `owl` is sufficient for generated prose.

At D24, every added vocabulary row costs approximately 48 bytes of int16 token embedding plus 28 bytes of output-head storage: about **76 bytes per token**, before bank padding. Vocabulary growth must therefore be measured against model storage and output-head latency.

## Narration verification rules

- Zero contradictions on all curated critical transitions and endings.
- Under 1% contradiction rate on legal held-out state combinations before release consideration.
- At least three valid surface forms for each high-frequency transition family.
- No single five-token prefix in more than 20% of LOOK outputs across the release demo set.
- Same state/action across eight seeds produces at least three unique valid sentences when the semantic mask admits them.
- State changes in light, threat, corruption, or salient item produce a semantically appropriate change in at least 95% of paired tests.
- Malformed, overlength, or special-token-visible output rate is zero under the runtime decoder.
- A mediocre but valid sentence cannot obscure a fixed clue, item transfer, danger warning, or ending.
