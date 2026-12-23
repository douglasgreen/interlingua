# Interlingua lexicon data

Versioned lexicon data lives under `v<major>.<minor>/`. Spec v0.2 uses the
v1.0 core lexicon in `v1.0/` as the default (`Lexicon.load_default()`); the
frozen v0.1 sample remains available via `Lexicon.load_version("v0.1")` or
`Lexicon.load(...)`.

- `v0.1/` — frozen Phase 1–3 sample registry (`namespace: sample`).
- `v1.0/affixes.json` — the closed bound-suffix inventory (word class,
  number, tense, aspect, and derivation suffixes), inherited from spec v0.1.
- `v1.0/particles.json` — the closed free-particle inventory (clause
  operators, role markers, NP prefix particles, connectives, and the `zo`
  name marker), inherited from spec v0.1.
- `v1.0/roots.json` — the normative **700 content roots + 7 reserved
  grammatical roots** of the v1 core lexicon (namespace `core`). Every
  content predicate root has a complete surface-realizable predicate frame;
  class-N roots carry `numeric_value`, `unit`, or `time_kind`/`time_value`
  metadata for v0.2 quantity/time compilation.
- `v1.0/concepts.json` — the auditable concept inventory with glosses,
  lexical classes, domains, separation groups, frequency ranks, Concepticon
  mappings, and deterministic form assignments.
- `registry.json` — the versioned namespace registry (see below).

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

The v1.0 class-N roots are validated by the loader: metadata is permitted only on
content class-N roots, `numeric_value` is a canonical signed decimal string,
`unit` is a normalized symbol, and duration roots require a unit while concrete
time words require `time_value`. Existing v0.1 files without N metadata continue
to load and validate.

## Versioning and namespaces

`lexicon_version` uses `vMAJOR.MINOR`. Every file in a lexicon release records
the same version and namespace. The machine-readable namespace registry is
`registry.json`; its rules are normative in spec v0.2 §8.1:

- namespace slugs match `^[a-z][a-z0-9-]*$` and are registered to one tier;
- every file in a release agrees on `lexicon_version` and `namespace`;
- root forms are globally reserved across versions and cannot be reassigned to
  a different gloss/class/frame;
- new roots require a new lexicon version and must not collide with existing
  roots, affixes, particles, reserved roots, or derived content words;
- `sample` (v0.1) is frozen, `core` (v1.0) is active; future namespaces use new
  registered slugs (for example `extended` is reserved for the later tier).

## Phase 4 reports

Generated reports live in `docs/reports/v1.0/`:

- `word-lengths.json` — root/base-word syllable distribution and frequency
  quartiles (Zipf-weighted length);
- `edit-distance.json` — separation-group pairwise distances and near-collision
  audit (frozen v0.1 seed pairs are the only distance-1 legacy pairs);
- `tokenizers.json` — Qwen3.5-4B and Gemma-4-E4B tokenizer compactness metrics;
- `concepts.json` — concept inventory, semantic domains, Concepticon coverage;
- `derived-vocabulary.json` — productive derivation-chain counts and round-trip
  checks;
- `coverage.json` — held-out English content-concept coverage sample.

Re-run the generator with `python tools/build_core_lexicon.py` (form
recomputation additionally needs `tokenizers` and `--tokenizer-json NAME=PATH`).

## Loading

```python
from interlingua import Lexicon, MorphologyEngine

lexicon = Lexicon.load_default()       # data/lexicon/v1.0 (core)
engine = MorphologyEngine(lexicon)
assert engine.generate("kasa", derivations=["actor"]) == "kasadeso"
assert engine.analyze("lubisoni").number == "plural"
assert lexicon.root("wali").numeric_value == "1"
assert Lexicon.load_version("v0.1").namespace == "sample"
```
