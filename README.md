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

Phases 0–4 complete (2026-12-23); Phase 5 baseline tooling in progress (2026-12-24). The resolved design decisions are in [docs/plan.md](docs/plan.md); the internal specification v0.2 (interim, not stable for public release) is in [docs/spec/v0.2/spec.md](docs/spec/v0.2/spec.md) with AST schema v0.2 and the Phase 5 baseline [document-envelope schema](docs/spec/v0.2/envelope.schema.json), and the evaluated replacement-name shortlist is in [docs/naming.md](docs/naming.md). Phase 1 adds the reference phonology/orthography validator, structural name and foreign-literal parsing with Unicode preservation and transliteration mapping, versioned lexicon schemas and sample data under `data/lexicon/`, and the deterministic morphology engine under `src/interlingua/`. Phase 2 adds the Lark LALR(1) reference grammar in `grammar/interlingua.lark`, the deterministic parser and canonical AST compiler in `src/interlingua/parser.py`, AST schema validation in `src/interlingua/ast.py`, and positive/negative conformance tests including reordering normalization under `tests/`. Phase 3 adds the bounded logic checker in `src/interlingua/logic.py`, opt-in SMT-LIB 2 and Prolog export adapters in `src/interlingua/solvers.py`, and semantic/conformance tests under `tests/`, with checker and solver-export details in [docs/logic.md](docs/logic.md). Phase 4 adds the 700-concept v1.0 core lexicon in `data/lexicon/v1.0/` (707 roots including the closed grammatical set), the versioned namespace registry, class-N number/unit/time syntax and compilation, deterministic Zipf/edit-distance/tokenizer form-selection tooling and reports under `docs/reports/v1.0/`, and explicit out-of-scope documentation for embedded subclauses. Phase 5 adds the Markdown document wrapper, envelope schema/validator, smoke corpus and synthetic corpus generator, round-trip harness with prompt builders and OpenAI-compatible adapter, frozen [translation guide](docs/translation-guide.md), and baseline CLI (`tools/run_smoke_baseline.py`); the actual off-the-shelf LLM smoke baseline metrics run is still pending. There is no stable public language specification, released translation pipeline, or public package yet.

**Working name:** "Interlingua" is a placeholder. It collides with the 1951 IALA Interlingua (ISO 639-1 `ia`) and creates unwanted model priors. The project will be renamed and checked for package and naming collisions before any public release.

## Installation

Requires Python 3.11+ and `lark>=1.1` (the only required runtime dependency). Do **not**
publish packages under the working name `interlingua` (see the rename gate above); install
for local development or internal evaluation only.

```bash
# Editable development install from a source checkout
python3 -m pip install -e .

# Non-editable install / wheel build also works: grammar, lexicon data, and the
# AST schema are bundled into the wheel under interlingua/data/.
python3 -m pip install .

# Optional Z3 integration for solve_with_z3:
python3 -m pip install -e '.[solvers]'

# Development extras (Z3 + jsonschema schema-parity tests + Ruff):
python3 -m pip install -e '.[dev]'
```

Note for contributors: canonical grammar and data files live once in `grammar/`,
`data/lexicon/`, and `docs/spec/v0.2/ast.schema.json`. `setup.py` (a custom `build_py`
step) and `MANIFEST.in` copy/include them into distributions at build time, and the
runtime modules prefer the packaged copy inside `interlingua/data/` while falling
back to the repository checkout paths. Keep those build hooks and repo paths in sync
if moving data files.

## Quickstart

```python
from interlingua import Parser, LogicChecker, Lexicon, check_text, export_smtlib, export_prolog

parser = Parser()                      # loads the 700-concept v1.0 core lexicon by default
ast = parser.parse("zo Ana kasatope ju lubiso.")

result = LogicChecker().check(ast)     # non-mutating; returns a CheckResult
assert result.ok
checked_ast = result.resolved_ast      # checked deep copy

# Reordered licensed forms produce the identical canonical AST:
assert parser.parse("bo ju lubiso zo Ana kasatope.") == ast

# One-call parse + check helper:
assert check_text("no zo Ana kasatope ju lubiso.").ok   # 'no' = explicit unspec modality

# Class-N quantity/time phrases compile to quantity/time AST nodes:
quantity_ast = parser.parse("zo Ana palatope waliko dimeteko.")  # one meter
assert quantity_ast["sentences"][0]["event"]["roles"]["theme"]["node_type"] == "quantity"
assert Lexicon.load_default().version == "v1.0"
assert Lexicon.load_default().root("wali").numeric_value == "1"

# Opt-in external solver exports (require checker pass by default):
smtlib_script = export_smtlib(ast)     # SMT-LIB 2 (QF_UF)
prolog_facts = export_prolog(ast)      # Prolog facts

# Optional Z3 invocation (only when z3-solver is installed; otherwise raises SolverUnavailableError):
from interlingua import solve_with_z3, z3_available
if z3_available():
    outcome = solve_with_z3(ast)       # "sat" | "unsat" | "unknown"
```

See [docs/logic.md](docs/logic.md) for checker diagnostics, reference/tag semantics,
solver export details, and bounded limitations.

## Running tests

Tests use Python's standard `unittest` framework and do not require any third-party
test runner (Z3-dependent tests run when `z3-solver` is installed and skip cleanly
otherwise; optional `jsonschema` parity tests skip unless the `dev` extra is
installed):

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -t . -q
ruff check src tests setup.py tools   # with the dev extra installed
python tools/build_core_lexicon.py    # validate core lexicon and regenerate reports
```

CI (`.github/workflows/ci.yml`) runs the suite on Python 3.11–3.13 with and
without Z3, runs the dev-extras lint/parity suite, and smoke-tests wheels built
directly and from the sdist outside the checkout.

## License

CC0 1.0 Universal. See [LICENSE](LICENSE).
