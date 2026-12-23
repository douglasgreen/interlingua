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
- `schema/particles.schema.json`
- `schema/roots.schema.json`

The loader (`interlingua.lexicon.Lexicon`) enforces the schema invariants plus
phonological and cross-file constraints: one-syllable suffixes and particles,
unique forms, particle/suffix disjointness, disjoint complete suffix slots,
root shape limits (1–3 syllables and a final syllable that is not a bound
suffix), and valid predicate frames.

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
