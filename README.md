# Interlingua (working name)

A human-speakable, machine-checkable interlingua for document translation in the LLM era.

Interlingua (working name) is a designed language and tooling project. A document in any natural language is translated into Interlingua as a semantic pivot; the Interlingua text is parsed into a canonical semantic AST and checked; the verified result is then rendered into target languages. The language is intentionally regular and explicit enough for deterministic parsing, while remaining phonetic and comfortable for people to read and speak. Its native vocabulary is ASCII; structurally marked proper names and quoted foreign literals may retain their original Unicode spelling.

## Goals

- **Unambiguous grammar.** Every valid sentence has exactly one parse, with a formal grammar that machines can check deterministically. Flexible surface order is accepted only with explicit role marking and is normalized to one canonical SVO semantic AST.
- **Regular morphology.** No irregular verbs, arbitrary genders, or unpredictable inflection. Meaning is built compositionally from roots and productive derivational affixes, with a hard boundary between bound suffixes and free grammatical particles.
- **Expressive, not maximalist.** A compact v1 core lexicon of roughly 600–800 roots, plus productive derivation, covers general documents without trying to encode every conceivable distinction. The extended tier is added later under a versioned, namespaced registry.
- **Human-readable and speakable.** Normal-length words, predictable spelling and pronunciation, ASCII native vocabulary, an Esperanto-like phoneme inventory without `/x/`, and names that preserve their original script.
- **Almost entirely a priori vocabulary.** Only proper names are borrowed, and they are structurally tagged and opaque to morphology. Quoted foreign literal words are explicitly delimited; native vocabulary remains ASCII and a priori.
- **Explicit underspecification.** Grammatical categories that vary across languages—number, gender, tense, evidentiality, clusivity, politeness, and so on—can be marked `unspec` rather than guessed.
- **Machine-checkable meaning.** Sentences compile to a canonical event/predicate AST. A bounded checker validates parse uniqueness, predicate valency, reference resolution, scope and polarity, and document-local contradictions, with optional export to external solvers when a domain needs stronger rules.
- **Chatbot-friendly by design.** Vocabulary, grammar, and model training are evaluated against real LLM tokenizers and round-trip translation benchmarks.

## How it fits together

1. **Source → Interlingua.** An LLM (or a human) translates a source document into plain Interlingua prose (Markdown by preference, with an optional JSON/YAML metadata sidecar). The translator preserves structure and uses explicit `unspec` where the source is silent.
2. **Check.** A deterministic parser produces a canonical semantic AST; a bounded logic checker validates well-formedness, reference and scope consistency, and document-local contradictions.
3. **Interlingua → target.** An LLM (or a human) renders the checked Interlingua into one or more target languages without inventing missing information.

## Status

Phases 0–3 complete (2026-12-23). The resolved design decisions are in [docs/plan.md](docs/plan.md); the internal specification v0.1 (interim, not stable for public release) is in [docs/spec/v0.1/spec.md](docs/spec/v0.1/spec.md) with AST schema v0, and the evaluated replacement-name shortlist is in [docs/naming.md](docs/naming.md). Phase 1 adds the reference phonology/orthography validator, structural name and foreign-literal parsing with Unicode preservation and transliteration mapping, versioned lexicon schemas and sample data under `data/lexicon/`, and the deterministic morphology engine under `src/interlingua/`. Phase 2 adds the Lark LALR(1) reference grammar in `grammar/interlingua.lark`, the deterministic parser and canonical AST compiler in `src/interlingua/parser.py`, AST schema validation in `src/interlingua/ast.py`, and positive/negative conformance tests including reordering normalization under `tests/`. Phase 3 adds the bounded logic checker in `src/interlingua/logic.py`, opt-in SMT-LIB 2 and Prolog export adapters in `src/interlingua/solvers.py`, and semantic/conformance tests under `tests/`, with checker and solver-export details in [docs/logic.md](docs/logic.md). There is no stable public language specification, released lexicon, or translation pipeline yet.

**Working name:** "Interlingua" is a placeholder. It collides with the 1951 IALA Interlingua (ISO 639-1 `ia`) and creates unwanted model priors. The project will be renamed and checked for package and naming collisions before any public release.

## License

CC0 1.0 Universal. See [LICENSE](LICENSE).
