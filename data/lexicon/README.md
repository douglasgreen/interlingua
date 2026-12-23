# Interlingua lexicon data

Versioned lexicon data lives under `v<major>.<minor>/`. Language
specification v0.1 uses the sample registry in `v0.1/`:

- `v0.1/affixes.json` — the closed bound-suffix inventory (word class,
  number, tense, aspect, and derivation suffixes). These forms are normative
  for spec v0.1.
- `v0.1/particles.json` — the closed free-particle inventory (clause
  operators, role markers, NP prefix particles, connectives, and the `zo`
  name marker).
- `v0.1/roots.json` — root records. Content roots in this sample file are
  illustrative and non-normative; the closed set of reserved grammatical
  roots (`mira`, `selu`, `tavi`, `zalu`, `ziru`, `kave`, `vesa`) is
  normative for spec v0.1.

## Schemas

Machine-readable JSON Schemas (draft 2020-12) are in `schema/`:

- `schema/affixes.schema.json`
- `schema/particles.schema.json` (per-category `value` enums matching spec §4.1–§4.5)
- `schema/roots.schema.json`

They can be checked with any draft 2020-12 validator or with the bundled stdlib-only
validator: `interlingua.validate_json_schema(data, schema)`.

The loader (`interlingua.lexicon.Lexicon`) enforces the schema invariants plus
phonological and cross-file constraints: one-syllable suffixes and particles,
unique forms, particle/suffix disjointness, complete and disjoint suffix slots
and particle `(category, value)` slots with spec v0.1 values, root shape limits
(1–3 syllables and a final syllable that is not a bound suffix), valid predicate
frames, and the closed reserved-root rule: all seven reserved roots `mira`,
`selu`, `tavi`, `zalu`, `ziru`, `kave`, `vesa` must be present with
`kind: "grammatical"`, `lexical_class: "E"`, and no `predicate_frame`, and no
other root may use `kind: "grammatical"`. Every predicate-frame role must also
be surface-realizable: it is either `subject_role`, `object_role`, or one of
the roles with a dedicated role particle (v0.1 therefore rejects oblique
`agent`, `patient`, or `theme` roles); `predicate_frame.role_rank` must follow
canonical scope order (`[subject_role, object_role]` followed by the frame's
remaining roles in `ROLE_NAMES` order `agent, patient, theme, recipient,
experiencer, instrument, location, time, cause, purpose, comitative, source,
goal, manner`, omitting the two core roles). The same checks apply whether a
`Lexicon` is built from JSON records/files or constructed directly from
`RootEntry`/`AffixEntry`/`ParticleEntry` objects.

## Versioning and namespaces

`lexicon_version` uses `vMAJOR.MINOR`. Every file in a lexicon release records
the same version and namespace. The concrete namespace registry rules are
scheduled for Phase 4; the Phase 1 sample uses namespace `sample`.

## Loading

```python
from interlingua import Lexicon, MorphologyEngine

lexicon = Lexicon.load_default()       # data/lexicon/v0.1
engine = MorphologyEngine(lexicon)
assert engine.generate("kasa", derivations=["actor"]) == "kasadeso"
assert engine.analyze("lubisoni").number == "plural"
```
