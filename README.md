# Interlingua

A human-speakable, machine-checkable interlingua for document translation in the LLM era.

Interlingua (working name) is a designed language and tooling project. A document in any natural language is translated into Interlingua as a semantic pivot; the Interlingua text is parsed and logically checked; the verified result is then rendered into target languages. The language is intentionally regular and explicit enough for deterministic parsing, while remaining phonetic, ASCII-only, and comfortable for people to read and speak.

## Goals

- **Unambiguous grammar.** Every valid sentence has exactly one parse, with a formal grammar that machines can check deterministically.
- **Regular morphology.** No irregular verbs, arbitrary genders, or unpredictable inflection. Meaning is built compositionally from roots and productive derivational affixes.
- **Expressive, not maximalist.** A compact core lexicon plus productive derivation covers general documents without trying to encode every conceivable distinction.
- **Human-readable and speakable.** Normal-length words, predictable spelling and pronunciation, pure ASCII, and an Esperanto-like phoneme inventory.
- **Almost entirely a priori vocabulary.** Only proper names are borrowed, and they are explicitly tagged and ASCII-transliterated. Everything else comes from a regular root system.
- **Explicit underspecification.** Grammatical categories that vary across languages—number, gender, tense, evidentiality, clusivity, politeness, and so on—can be marked `unspec` rather than guessed.
- **Machine-checkable meaning.** Sentences compile to a semantic AST representing predicates, roles, time, modality, quantification, negation, and scope, which is checked with a solver for contradictions, dangling references, and malformed claims.
- **Chatbot-friendly by design.** Vocabulary, grammar, and model training are evaluated against real LLM tokenizers and round-trip translation benchmarks.

## How it fits together

1. **Source → Interlingua.** An LLM (or a human) translates a source document into Interlingua, preserving structure and using explicit `unspec` where the source is silent.
2. **Check.** A deterministic parser produces a semantic AST; a logic checker validates well-formedness and consistency.
3. **Interlingua → target.** An LLM (or a human) renders the checked Interlingua into one or more target languages without inventing missing information.

## Status

Design phase. There is no stable language specification, lexicon, or implementation yet. The detailed design plan, architecture, roadmap, and open questions are in [docs/plan.md](docs/plan.md).

## License

CC0 1.0 Universal. See [LICENSE](LICENSE).
