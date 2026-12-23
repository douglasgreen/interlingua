# Interlingua Design Plan

Status: Draft, design phase. This document defines the goals, constraints, provisional design, technical architecture, evaluation strategy, and roadmap for the project. Concrete linguistic choices marked **provisional** are starting points for specification work and remain open to revision.

## 1. Purpose and Scope

Interlingua (working name) is an engineered language (*engelang*) and toolchain intended primarily as a **semantic pivot for document translation by language models**, and secondarily as a language people can learn to read and speak.

A translation pipeline uses it as follows:

```
source document (any language)
        │  LLM or human translates
        ▼
Interlingua document
        │  deterministic parser
        ▼
semantic AST
        │  logic / consistency checker
        ▼
verified semantic representation
        │  LLM or human renders
        ▼
target document(s) (any language)
```

The language should be:

- **Expansive but not maximalist.** Broad enough for general documents, not an attempt to encode every philosophical distinction or every affix found in natural languages.
- **Unambiguous at the grammatical level.** One valid sentence yields exactly one parse and one semantic structure.
- **Explicit about unknowns.** Categories that natural languages force differently can be marked as unspecified instead of hallucinated.
- **Regular and compositional.** A small root inventory plus productive derivation covers a large vocabulary with no exceptions.
- **Human-readable and speakable.** ASCII spelling, Esperanto-like phonology, normal word lengths, and straightforward pronunciation.
- **Machine-friendly.** Designed with tokenizer efficiency, deterministic parsing, and solver-checkable semantics in mind.

### Non-goals

- Replacing natural languages for literature, poetry, or casual conversation.
- Encoding maximal detail (for example, Ithkuil-style density) at the cost of fluency.
- Mapping natural-language semantics with complete mathematical precision. The forbidden area is *avoidable* ambiguity; real-world vagueness is represented explicitly as `unspec` or as a stated assumption.
- Borrowing vocabulary from natural languages. Only proper names are borrowed, under a strict morphological tag.
- Building a general theorem prover for arbitrary prose. The logic checker verifies a bounded, well-defined semantic core.

## 2. Design Principles

1. **Syntax is formal; semantics is bounded.** The grammar guarantees a unique parse tree. A defined semantic layer translates the AST into event/predicate logic and checks structural and logical constraints.
2. **Explicit `unspec` everywhere a natural language varies.** Every optional grammatical category has an explicit unspecified value. Untranslated silence must stay silent rather than becoming a guessed default.
3. **Morphology has no exceptions.** Roots belong to regular classes; derivation and inflection are productive and predictable.
4. **Roots are arbitrary only at the bottom.** The mapping from sound to root is conventional, but all composition above the root level is rule-governed. Root selection is driven by cross-linguistic frequency and usability, not by European bias.
5. **Optimize for the whole loop, not just the spec.** Lexicon and grammar choices are tested against LLM tokenizers, round-trip translation fidelity, and human readability.
6. **Fixtures and tests precede corpus scale.** Every rule needs positive and negative conformance examples so parser and checker behavior is reproducible.

## 3. Background: Lessons from Prior Art

- **Esperanto** shows that regular, pronounceable morphology and familiar-looking words make a constructed language learnable, but its vocabulary is culturally weighted and its grammar tolerates ambiguity.
- **Lojban** demonstrates a formally parseable grammar, self-segregating morphology, predicate/place structures, and systematic loanword handling (*fu'ivla*), but its rigidity and low familiarity make it hard for humans and general-purpose LLMs.
- **Toaq** shows that modern formal semantics, compact phonology, and explicit argument structure can reduce verbosity, but greedy unambiguous parsing can conflict with how humans naturally produce speech.
- **Ithkuil / New Ithkuil** shows the upper bound of morphological precision and the usability cost of maximal density.
- **Formal interlinguas and semantic representations** (AMR, logic pipelines) are precise for machines but awkward for humans; this project deliberately targets the middle ground.

Key consequences carried into this plan:

- Grammatical unambiguity is achievable; word-sense fuzziness is a separate problem handled by explicit definitions and `unspec`.
- Borrowed roots trade systematicity and neutrality for familiarity. Here that trade is refused for common vocabulary and accepted only for proper names.
- Human working memory is a real constraint. The surface grammar should be predictable and locally parseable, avoiding deeply nested mandatory scope markers.
- Verb/root predicate design (which concepts are atomic, how many roles they take) is a design decision, not a purely objective one; it must be documented, versioned, and evaluated empirically.

## 4. Provisional Language Design

This section is a baseline for the first specification. Items marked **provisional** are expected to change during Phase 0–1.

### 4.1 Phonology and Orthography

- **Pure ASCII.** Every character is printable 7-bit ASCII; no diacritics.
- **Vowels:** `a e i o u`, with Esperanto-like qualities /a e i o u/.
- **Consonants:** Esperanto-like inventory mapped to ASCII. Provisional mapping:
  - `/tʃ/` → `ch`, `/ʃ/` → `sh`, `/ʒ/` → `zh`, `/dʒ/` → `jh` (alternative under consideration: `dj`), `/x/` → either omitted or `kh` (provisional recommendation: omit `/x/`).
  - `j` → `/j/` (as in Esperanto), `w` → `/w/` (replacing Esperanto `ŭ`).
  - Single letters are pronounced as in Esperanto: `c` never appears alone, only in digraphs; `h` is `/h/`.
- **Digraph integrity.** Digraphs must never be ambiguous across syllable or morpheme boundaries. The phonotactics will prohibit sequences such as `s` + `h` across a boundary unless they form the `sh` phoneme; alternatively, a separator rule will be specified and tested.
- **Stress.** Regular and predictable, probably penultimate syllable by default; exceptions, if any, will be marked with an explicit orthographic device rather than lexical knowledge.
- **Word shape.** Normal-length words using regular syllable templates (`CV`, `CVC`, `CVCV`, etc.). A word generator validates all candidate forms against phonotactics and the target LLM tokenizers.
- **Proper names.** Borrowed names receive a consistent ASCII transliteration and an explicit tag (for example a marker particle or prefix such as `na-`), so they can never collide with roots or grammatical words. Names are opaque to morphology.

### 4.2 Morphology

- **Root classes and word classes.** Every root has a lexical category and a regular surface form. Provisional baseline: word-class marking by suffix (Esperanto-style but exception-free) combined with a small set of uninflected grammatical particles.
- **Derivational system.** Productive affixes for common semantic operations: agent/actor, action, place, instrument, result, collective, opposite, diminutive/augmentative, resemblance, and so on. Derivation is compositional and type-checked: only valid combinations are accepted.
- **No grammatical gender.** No noun classes unless proven necessary; animacy and gender can be expressed lexically or optionally when a language requires them downstream.
- **Optional inflection with explicit `unspec`.** Number, tense, aspect, evidentiality, politeness, clusivity, and similar categories have explicit markers and an explicit unspecified value. Untagged forms are either a stated neutral value or `unspec` according to the spec; the default must be unambiguous.
- **Regularity guarantee.** The morphology engine generates every legal form and rejects every illegal one. There are no irregular paradigms.

### 4.3 Syntax and Semantics

- **Unambiguous grammar.** The full grammar will be written in a machine-readable formalism (Lark grammar for the reference implementation, with a Tree-sitter grammar for editor tooling). Every valid token stream has exactly one parse. Ambiguity is a language bug.
- **Semantic core.** Sentences represent events, entities, times, and propositions. A provisional predicate frame includes:
  - predicate/event type and arguments with thematic roles (agent, patient, recipient, experiencer, instrument, location, time, cause, purpose, etc.);
  - quantification and scope;
  - negation;
  - tense, aspect, and modality;
  - speakers, clause type (assertion, question, command), and explicit `unspec` values.
- **Explicit scope and anaphora.** Pronouns and anaphoric expressions must resolve to an accessible antecedent or be marked unresolvable; quantifier scope and negation scope have defined syntax and a deterministic reading. Optional explicit reference tags can handle hard discourse cases.
- **Discourse features.** Cross-linguistically variable categories—evidentiality, clusivity, honorifics/politeness, definiteness, countability—are represented in the AST when marked and set to `unspec` when not.
- **Default word order vs. role marking.** Provisional baseline: a neutral configurational order for readability, with explicit role markers available for flexible order and fronting. This is a major design choice to confirm (see Open Questions).

### 4.4 Lexicon and Vocabulary Growth

- **Two-tier root inventory.**
  - *Core tier:* roughly 500–1,200 high-frequency concepts, small enough to fit in a model prompt or cached context and to be learned quickly.
  - *Extended tier:* roughly 1,500–4,000 atomic roots total, chosen for broad cross-linguistic coverage and combined with derivation to cover tens of thousands of concepts.
- **Concept selection by cross-lingual mining.** Use multilingual sentence embeddings, WordNet, ConceptNet, and Universal Dependencies across typologically diverse languages (e.g., English, Mandarin, Arabic, Japanese, Swahili, Turkish, Indonesian, Russian) to find concepts frequent across language families and to avoid European overrepresentation.
- **Form assignment.** Shorter, simpler words are assigned to more frequent roots using frequency and tokenizer-cost optimization. Candidate forms are scored against the target LLM tokenizer, preferring roots that tokenize into few pieces.
- **No loanwords except names.** Common vocabulary is a priori. Proper names are tagged and may be transliterated; the tagging keeps them out of lexical and morphological processing.
- **Lexicon as data.** Roots, glosses, roles, derived forms, and examples live in versioned data files with a documented schema, not hard-coded in source.

### 4.5 Document Layer

Because the primary use is document translation, the language must represent more than isolated sentences:

- **Structure:** headings, paragraphs, lists, tables, captions, footnotes, quotations, and code or inline literals preserved with minimal markup.
- **Entities and data:** names, dates, times, numbers, units, and identifiers with unambiguous canonical forms.
- **Discourse:** document-level reference tracking, speaker/addressee context, register, and explicit markers for untranslatable or uncertain passages.
- **Interchange envelope (provisional):** plain Interlingua prose remains the readable source of truth; an optional JSON envelope carries metadata (source language, document structure, confidence/assumption annotations) and references the same AST schema used by the parser.

## 5. Technical Architecture

### 5.1 Components

| Component | Responsibility | Likely technology |
| :--- | :--- | :--- |
| Phonology/orthography engine | Validate and generate legal words; transliterate names | Python |
| Lexicon store | Versioned roots, affixes, glosses, examples, roles | YAML/JSON + JSON Schema |
| Morphology engine | Inflect, derive, validate morpheme combinations | Python |
| Parser | Deterministic parse of Interlingua text to syntax tree | Lark (reference), Tree-sitter (tooling) |
| Semantic compiler | Convert syntax tree to canonical semantic AST | Python + JSON Schema |
| Logic checker | Type/valency checks, consistency and constraint checking | Z3 (with Pyke/Prover9 if needed) |
| Tokenizer evaluator | Score lexicon forms against LLM tokenizers | Python + Hugging Face tokenizers |
| Corpus generator | Produce synthetic Interlingua and parallel training data | Python + LLMs |
| Round-trip harness | Run source → Interlingua → check → target benchmarks | Python |
| Model training | LoRA fine-tuning for translation into/out of Interlingua | PyTorch + Hugging Face/PEFT |
| Evaluation suite | Targeted linguistic probes and semantic fidelity metrics | Python + COMET/embeddings |

### 5.2 Semantic AST and Logic Checking

The semantic AST is the contract between parsing, checking, and translation. It is a JSON document with a versioned schema:

- typed nodes for events/predicates, entities, references, times, quantities, propositions, and discourse relations;
- explicit attachment of `unspec` values and assumptions;
- stable identifiers for resolvable references and names.

The checker runs deterministic validations:

1. Every sentence parses exactly once; parser ambiguity is a test failure.
2. Morphological and type/valency constraints pass (for example, an argument role not permitted by a predicate is rejected).
3. References resolve within scope, or are flagged as unresolved.
4. Logical constraints translate into a solver query; contradictions and impossible constraints are reported with the relevant AST nodes.
5. `unspec` markers survive compile/round-trip unchanged unless a downstream translation explicitly chooses a target-language default and records that choice.

The first solver target is **bounded first-order/event-semantics checking**, not open-ended theorem proving. The logic backend will be pluggable so Z3 is the default and stronger provers remain possible.

### 5.3 LLM and ML Loop

The project treats the language and the models as a co-designed system:

- **Synthetic corpus.** Generate large parallel corpora of documents ↔ Interlingua from multilingual sources, using deterministic grammar generation and LLM translation filtered by the parser and checker. Rejected or altered outputs become training/feedback signal.
- **Round-trip benchmark.** `source → LLM → Interlingua → parser/checker → LLM → target`. Score formal validity (parse/check pass rates) and semantic fidelity (COMET/embedding similarity against the source) plus targeted probes for pronouns, tense/aspect, modality, negation, quantification, evidentiality, clusivity, names, and numbers.
- **Cold-start strategy.** Two tracks: (a) prompt-sized core lexicon and compact grammar for off-the-shelf models; (b) fine-tuning an open-weight model (for example Qwen, Llama, or Gemma class) with LoRA on verified synthetic parallel data.
- **Tokenizer optimization.** Test candidate vocabulary against target LLM tokenizers during word generation; favor compact tokenization or extend embeddings with dedicated root tokens when fine-tuning.
- **Optimization loop.** Use prompt optimization (e.g., DSPy), evolutionary search over candidate grammar markers and root forms, and fine-tuning to reduce translation drift. Guard against overfitting by holding out languages, models, and document domains.

## 6. Proposed Repository Layout

```
README.md
LICENSE
docs/
  plan.md
  spec/            # language specification once drafted
grammar/
  interlingua.lark # reference grammar
  tree-sitter/     # editor/tooling grammar
src/interlingua/
  phonology.py
  morphology.py
  lexicon.py
  parser.py
  ast.py
  logic.py
  tokenizer.py
  corpus.py
  eval.py
data/
  lexicon/         # roots, affixes, names, glosses
  corpora/         # generated/benchmark data
tests/
  conformance/     # positive/negative grammar and morphology cases
  logic/
  roundtrip/
```

## 7. Evaluation Criteria

- **Formal validity:** unique-parse rate, checker pass rate, and zero unresolved type/scope errors on the conformance suite.
- **Semantic fidelity:** COMET or embedding similarity between source and back-translated text, plus per-feature probe accuracy (pronouns, tense/aspect, modality, negation, quantifiers, evidentiality, clusivity, politeness, names, numbers, dates, units).
- **Translation efficiency:** tokens per source sentence, tokenizer fertility of Interlingua words, and latency/cost of the pipeline.
- **Vocabulary coverage:** percentage of concepts in held-out documents expressible from the core and extended lexicons with derivation.
- **Human usability:** phonotactic legality, word length distribution, reading/pronunciation tests, and (where feasible) small learnability trials.
- **Robustness:** performance across diverse source and target languages, held-out domains, and multiple models.

## 8. Roadmap and Milestones

### Phase 0 — Decisions and Specification v0.1
Resolve the open questions below. Draft a short specification covering phonology, morphology, syntax, `unspec` policy, and name handling. Define AST schema v0.

*Exit criteria:* specification v0.1 published; major design options decided and recorded.

### Phase 1 — Phonology, Orthography, and Morphology Prototype
Implement the phonology/word validator, name transliteration rules, root/affix schema, and a morphology engine that generates and validates forms.

*Exit criteria:* 100% of conformance cases pass; sample lexicon and sample sentences are readable, ASCII-only, and valid.

### Phase 2 — Grammar and Parser
Write the Lark grammar, build the deterministic parser, and implement syntax-tree-to-AST compilation. Add positive/negative conformance tests including ambiguity checks.

*Exit criteria:* unique parse on all valid test sentences; parser rejects every malformed case; AST schema verified.

### Phase 3 — Logic Checker
Implement AST validation, reference/scope checking, and solver-backed consistency checks.

*Exit criteria:* targeted tests for contradictions, valency errors, dangling pronouns, scope, negation, and `unspec` preservation pass.

### Phase 4 — Core Lexicon and Derivation Coverage
Run cross-linguistic concept mining, assemble the tiered root inventory, assign forms with frequency and tokenizer optimization, and expand derived vocabulary.

*Exit criteria:* coverage target met on a held-out document sample; tokenizer and word-length reports generated.

### Phase 5 — Document Translation Pipeline and Benchmark
Build the document wrapper/envelope, synthetic corpus generation, and the round-trip harness with an off-the-shelf LLM baseline (prompt-sized core lexicon).

*Exit criteria:* reproducible baseline metrics for formal validity and semantic fidelity across several source/target languages.

### Phase 6 — Fine-Tuning and Optimization
Train LoRA adapters on verified synthetic data; run prompt/grammar/lexicon optimization loops; evaluate on held-out languages, domains, and models.

*Exit criteria:* measurable improvement over baseline with no loss of formal validity; tokenizer and drift reports; final lexicon and grammar revisions.

### Phase 7 — Spec Freeze and Release Preparation
Finalize reference grammar, dictionaries, tooling, and conformance suite. Human usability trial if possible.

*Exit criteria:* versioned specification, passing conformance suite, published models/tools, and release documentation.

## 9. Risks and Mitigations

| Risk | Mitigation |
| :--- | :--- |
| A priori vocabulary is hard for off-the-shelf LLMs (cold start) | Keep a prompt-sized core tier; generate synthetic parallel data; fine-tune an open model. |
| Invented words tokenize poorly | Evaluate candidate forms against target tokenizers during word generation; consider embedding extension/special tokens when fine-tuning. |
| Over-specification forces hallucinated details; under-specification loses meaning | Mandatory explicit `unspec` for variable categories; do not silently resolve `unspec` during translation. |
| Unambiguous grammar is hard for humans to speak | Prefer locally parseable, regular structures; explicit role markers only where needed; test human readability. |
| Predicate/root design is subjective and can drift | Version the lexicon; document selection criteria; validate against multilingual frequency data and empirical benchmarks. |
| Logic checking overpromises | Bound the semantic core; check structural/consistency constraints deterministically; make no claim of full natural-language theorem proving. |
| Proper names break parsing or morphology | Strict name tag/party marker, fixed ASCII transliteration, and conformance tests mixing names with roots and affixes. |
| Optimizing against one model overfits the language | Hold out models, languages, and domains; keep rules model-agnostic and grammar-first. |
| Scope creep toward maximalism | Define core and extended tiers; require evaluation justification for new mandatory categories or roots. |

## 10. Open Questions for Design Specificity

These decisions most affect the specification. Recommended defaults are given where a baseline is needed to start.

1. **Grammar architecture.** Should the language be predicate-centered with flexible order and explicit role markers (loglang style), configurational with a fixed neutral order (easier for humans/LLMs), or hybrid? *Provisional recommendation: hybrid—neutral configurational order, explicit roles available for flexibility.*
2. **Word-class marking.** Ending-based morphology (Esperanto-style but regular) or shape/particle-based markers? *Provisional recommendation: regular suffix classes plus a small particle set.*
3. **Vocabulary sizing.** Confirm the core/extended split, e.g. 500–1,200 core roots and 1,500–4,000 total. Should the first release target the core only?
4. **Root form strategy.** Should roots be frequency-optimized arbitrary forms, or should phonological shape encode semantic fields/systematic classes for human memorability?
5. **Formal logic depth.** Is a bounded event/predicate AST with consistency, valency, scope, and reference checks sufficient, or is stronger first-order reasoning/entailment required?
6. **Phonology details.** Is `jh` acceptable for `/dʒ/` (vs `dj`), and should `/x/` (`kh`) be dropped entirely? What capitalization convention should names and sentence starts use?
7. **Name marking.** Marker particle before names, dedicated prefix, or capitalization plus parser rule? How should non-Latin-script names be transliterated?
8. **Document envelope.** Should plain Interlingua prose be the only required format, with an optional JSON envelope for structure/metadata, or should documents always use a lightweight structured wrapper?
9. **Target models and languages.** Which open-weight models and which source/target language set define the first benchmark suite?
10. **Working name.** Keep "Interlingua" despite the existing IALA Interlingua, or choose a distinct repository/language name before public release?
