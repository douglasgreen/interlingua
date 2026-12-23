# Interlingua Design Plan (working name)

Status: Phases 0–4 complete (2026-12-23). This document defines the goals, constraints, resolved design baseline, technical architecture, evaluation strategy, and roadmap for the project. The ten open design questions have been reviewed and resolved; internal specification v0.2 is in `docs/spec/v0.2/spec.md` (v0.1 is archived). Concrete markers, words, and forms used as examples in this plan are illustrative unless adopted by the specification. **"Interlingua" is a working name only; it must be replaced before public release (see Section 10.1).**

## 1. Purpose and Scope

Interlingua (working name) is an engineered language (*engelang*) and toolchain intended primarily as a **semantic pivot for document translation by language models**, and secondarily as a language people can learn to read and speak.

A translation pipeline uses it as follows:

```
source document (any language)
        │  LLM or human translates
        ▼
Interlingua document (plain Markdown prose + optional metadata sidecar)
        │  deterministic parser and canonicalizer
        ▼
canonical semantic AST
        │  bounded logic / consistency checker
        ▼
verified semantic representation
        │  LLM or human renders
        ▼
target document(s) (any language)
```

The language should be:

- **Expansive but not maximalist.** Broad enough for general documents, not an attempt to encode every philosophical distinction or every affix found in natural languages.
- **Unambiguous at the grammatical level.** Every valid sentence yields exactly one parse, and every licensed reordering yields the same canonical semantic structure as its neutral-order counterpart.
- **Explicit about unknowns.** Categories that natural languages force differently can be marked as unspecified instead of hallucinated.
- **Regular and compositional.** A small root inventory plus productive derivation covers a large vocabulary with no exceptions.
- **Human-readable and speakable.** Native vocabulary uses ASCII spelling, an Esperanto-like phonology, normal word lengths, and straightforward pronunciation. Proper names and quoted foreign literals may preserve original Unicode.
- **Machine-friendly.** Designed with tokenizer efficiency, deterministic parsing, canonical AST normalization, and bounded solver-checkable semantics in mind.

### Non-goals

- Replacing natural languages for literature, poetry, or casual conversation.
- Encoding maximal detail (for example, Ithkuil-style density) at the cost of fluency.
- Mapping natural-language semantics with complete mathematical precision. The forbidden area is *avoidable* ambiguity; real-world vagueness is represented explicitly as `unspec` or as a stated assumption.
- Borrowing common vocabulary from natural languages as native roots. Only proper names are borrowed, and they are structurally delimited; quoted foreign literal words are explicitly marked as non-native.
- Building a general theorem prover for arbitrary prose or encoding commonsense axioms in the language specification. The logic checker verifies a bounded, well-defined semantic core; stronger domain rules are an optional external layer.

## 2. Design Principles

1. **Canonical grammar; bounded semantics.** The neutral clause order is SVO. Any argument or adjunct outside its canonical slot requires explicit role/attachment marking. The parser normalizes every licensed surface order to one canonical AST, and semantics is a bounded event/predicate representation.
2. **Explicit `unspec` everywhere a natural language varies.** Every optional grammatical category has an explicit unspecified value. Untranslated silence must stay silent rather than becoming a guessed default.
3. **Morphology has no exceptions, and affixes stay bounded.** Roots belong to regular classes; derivation and inflection are productive and predictable. Bound suffixes handle only word class, tense/aspect, number, and derivation; clause-level operators and structural markers are free particles.
4. **Roots are arbitrary only at the bottom.** The mapping from sound to root is conventional, but all composition above the root level is rule-governed. Root forms are optimized for frequency, length, separation, and tokenizer cost—not for encoding semantic taxonomies.
5. **Optimize for the whole loop, not just the spec.** Lexicon and grammar choices are tested against LLM tokenizers, round-trip translation fidelity, and human readability.
6. **Fixtures and tests precede corpus scale.** Every rule needs positive and negative conformance examples so parser and checker behavior is reproducible.
7. **Plain prose first; metadata optional.** Plain Interlingua prose in Markdown is the official preference and remains the source of truth. Structured metadata belongs in an optional JSON/YAML sidecar envelope, never as required JSON braces in spoken-like prose.
8. **Names are structural data, not casing.** Proper names carry an explicit structural marker, may retain original Unicode spelling, and are opaque to morphology. Capitalization never carries grammatical meaning in native text.

## 3. Background: Lessons from Prior Art

- **Esperanto** shows that regular, pronounceable morphology and familiar-looking words make a constructed language learnable, but its vocabulary is culturally weighted and its grammar tolerates ambiguity.
- **Lojban** demonstrates a formally parseable grammar, self-segregating morphology, predicate/place structures, and systematic loanword handling (*fu'ivla*), but its rigidity and low familiarity make it hard for humans and general-purpose LLMs.
- **Toaq** shows that modern formal semantics, compact phonology, and explicit argument structure can reduce verbosity, but greedy unambiguous parsing can conflict with how humans naturally produce speech.
- **Ithkuil / New Ithkuil** shows the upper bound of morphological precision and the usability cost of maximal density.
- **Formal interlinguas and semantic representations** (AMR, logic pipelines) are precise for machines but awkward for humans; this project deliberately targets the middle ground.

Key consequences carried into this plan:

- Grammatical unambiguity is achievable; word-sense fuzziness is a separate problem handled by explicit definitions and `unspec`.
- Borrowed roots trade systematicity and neutrality for familiarity. Here that trade is refused for common vocabulary and accepted only for structurally marked proper names and quoted foreign literals.
- Human working memory is a real constraint. The surface grammar should be predictable and locally parseable, with a canonical order rather than deeply nested mandatory scope markers.
- Verb/root predicate design (which concepts are atomic, how many roles they take) is a design decision, not a purely objective one; it must be documented, versioned, and evaluated empirically.
- Flattening non-Latin-script names into ASCII is lossy for round-trip translation. Original spelling must be preserved for proper names and foreign literal words rather than discarded.

## 4. Language Design Baseline

This section records the adopted baseline after the ten-question design review. Concrete marker spellings, word examples, suffixes, and glosses below are illustrative unless explicitly adopted; they do not reserve lexicon entries or select grammatical markers. Remaining specification choices are listed in Section 10.2.

### 4.1 Phonology and Orthography

- **Native vocabulary is ASCII.** Every native word, affix, and particle uses printable 7-bit ASCII with no diacritics. UTF-8 is permitted only inside structurally delimited proper-name spans and explicitly quoted foreign literal spans, whose contents are preserved opaquely by the parser.
- **Vowels:** `a e i o u`, with Esperanto-like qualities /a e i o u/.
- **Consonants and digraphs:**
  - `/tʃ/` → `ch`, `/ʃ/` → `sh`, `/ʒ/` → `zh`, `/dʒ/` → `j`, `/j/` → `y`, `/ts/` → `ts`, and `/w/` → `w` (replacing Esperanto `ŭ`).
  - `/x/` (`kh`) is dropped entirely from the language.
  - Single consonants other than the remapped letters follow Esperanto-like values. The letter `c` does not stand alone; `/ts/` is spelled `ts` for transparency to readers and tokenizers.
- **Digraph integrity.** Digraphs (`ch`, `sh`, `zh`, `ts`) must never be ambiguous across syllable or morpheme boundaries. Phonotactics or an explicit separator rule will prohibit conflicting consonant sequences; the rule must be specified and tested.
- **Stress.** Regular and predictable, probably penultimate syllable by default; exceptions, if any, will be marked with an explicit orthographic device rather than lexical knowledge.
- **Word shape.** Normal-length words using regular syllable templates (`CV`, `CVC`, `CVCV`, etc.). A word generator validates all candidate forms against phonotactics and the target LLM tokenizers.
- **Case.** Native vocabulary is logically lowercase, and capitalization is never grammatical. Sentence-initial capitalization in user input is accepted as cosmetic typography and stripped or normalized by the parser. Case is preserved only inside structurally delimited proper-name and quoted-literal spans.
- **Proper names and foreign literals.** Proper names are introduced by a dedicated structural marker—a prefix or particle, never capitalization alone—so they cannot collide with roots or grammatical words. Multiword names use a chained-hyphen convention after the marker; the exact marker spelling and hyphen grammar are specification choices. Names are opaque to morphology and may retain original Unicode spelling. If a name is rendered in an ASCII transliteration, its original spelling must be preserved in a footnote or envelope entity mapping so round-trip rendering is lossless. Literal words quoted from a foreign language likewise use an explicit quotation/delimiter syntax and may retain UTF-8; quoted literals are never parsed as native vocabulary.

### 4.2 Morphology

- **Root classes and word classes.** Every root belongs to a small set of regular word classes marked by bound suffixes, paired with a closed class of free grammatical particles. The core suffix inventory is minimal: noun/entity, verb/predicate, modifier, and adverbial/adjunct, with a numeric/unit class as the optional fifth.
- **Hard suffix/particle boundary.**
  - **Bound suffixes** are limited to word class, tense/aspect, number, and derivation.
  - **Free particles** (including pre-phrase particles) handle clause structure, negation, mood, evidentiality, role markers, logical connectives, quantifier scope, and comparable operator-level categories.
- **Derivational system.** Productive affixes for common semantic operations: agent/actor, action, place, instrument, result, collective, opposite, diminutive/augmentative, resemblance, and so on. Derivation is compositional and type-checked: only valid combinations are accepted.
- **No grammatical gender.** No noun classes unless proven necessary; animacy and gender can be expressed lexically or optionally when a language requires them downstream.
- **Optional inflection with explicit `unspec`.** Number and tense/aspect, as bound suffixes, and clause-level categories such as evidentiality, politeness, and clusivity, as free particles, have explicit markers and an explicit unspecified value. Untagged forms are either a stated neutral value or `unspec` according to the spec; the default must be unambiguous.
- **Regularity guarantee.** The morphology engine generates every legal form and rejects every illegal one. There are no irregular paradigms, and the suffix/particle boundary is enforced mechanically.

### 4.3 Syntax and Semantics

- **Canonical order and role marking.** The neutral clause order is **SVO**, and SVO is the canonical input order rather than merely a preference. Whenever an argument moves out of its canonical slot (for example, a fronted topic) or an adjunct attachment is otherwise ambiguous, explicit role/attachment markers are required. The parser accepts licensed reorderings and normalizes every one into the exact same canonical AST as the neutral-order form.
- **Unambiguous grammar.** The full grammar will be written in a machine-readable formalism (Lark grammar for the reference implementation, with a Tree-sitter grammar for editor tooling). Every valid token stream has exactly one parse, and parsing plus semantic compilation produces exactly one canonical AST per sentence. Ambiguity is a language bug.
- **Semantic core.** Sentences represent events, entities, times, and propositions. A provisional predicate frame includes:
  - predicate/event type and arguments with thematic roles (agent, patient, recipient, experiencer, instrument, location, time, cause, purpose, etc.);
  - quantification and scope;
  - negation;
  - tense, aspect, and modality;
  - speakers, clause type (assertion, question, command), and explicit `unspec` values.
  Every frame role must be surface-realizable by a core `subject_role`/`object_role` slot or a dedicated role particle; v0.2 therefore excludes oblique `agent`/`patient`/`theme` roles unless a future revision adds role particles.
- **Explicit scope and anaphora.** Pronouns and anaphoric expressions must resolve to exactly one accessible antecedent, or carry an explicit reference tag or unresolved/deictic marker recognized by the checker. Dangling or ambiguous references are errors. Quantifier scope and negation scope have defined syntax and a deterministic reading; optional explicit reference tags handle difficult discourse cases.
- **Document-local consistency.** Declared facts and attributes within a document are checked for explicit contradictions. Open-world inference and commonsense entailment are outside the core semantic contract.
- **Discourse features.** Cross-linguistically variable categories—evidentiality, clusivity, honorifics/politeness, definiteness, countability—are represented in the AST when marked and set to `unspec` when not.

### 4.4 Lexicon and Vocabulary Growth

- **Two-tier root inventory; v1 ships Core only.**
  - *Core tier (v1):* roughly **600–800** high-frequency concepts, small enough to fit in a single LLM system prompt or cacheable context and to prove compounding and derivation before lexical expansion.
  - *Extended tier (later):* growing toward roughly **1,500–4,000** atomic roots total, added only after the core grammar and derivation rules have been validated.
- **Versioned, namespaced registry.** The lexicon is a versioned registry (`v0.1`, `v1.0`, and future versions) with explicit namespace rules defined before extended roots are added, so new roots cannot collide with existing roots or derived compounds. Every document or envelope records the lexicon version it expects.
- **Concept selection by cross-lingual mining.** Use multilingual sentence embeddings, WordNet, ConceptNet, and Universal Dependencies across typologically diverse languages (including the benchmark languages in Section 5.4) to find concepts frequent across language families and to avoid European overrepresentation.
- **Form assignment with light constraints.** Optimize roots primarily for:
  1. **Zipf-weighted length:** shortest roots for the most frequent concepts.
  2. **Minimum edit-distance separation:** antonyms and co-hyponyms (for example *buy/sell*, *left/right*, *hot/cold*, *increase/decrease*) must be maximally distinct in spelling and sound so a typo or token slip cannot silently flip meaning.
  3. **Tokenizer compactness:** score candidate strings against the target model tokenizers in Section 5.4 and prefer roots that tokenize into few pieces.
  At most, reserve one subtle phonological cue for broad meta-classes (for example, grammatical particles versus content roots). Do **not** encode biological taxonomies or semantic fields into root shapes.
- **No loanwords except names.** Common vocabulary is a priori and ASCII. Proper names are structurally tagged, opaque to morphology, and may retain original Unicode spelling; quoted foreign literal words are explicitly delimited and do not enter the native lexicon.
- **Lexicon as data.** Roots, affixes, glosses, roles, derived forms, namespaces, versions, and examples live in versioned data files with a documented schema, not hard-coded in source.

### 4.5 Document Layer

Because the primary use is document translation, the language must represent more than isolated sentences:

- **Required format.** Plain Interlingua prose is the required, human-facing source of truth; **Markdown is the official preference for plain-prose documents**. Prose contains no required JSON braces, so it remains readable, speakable, and standalone.
- **Structure:** headings, paragraphs, lists, tables, captions, footnotes, quotations, and code or inline literals preserved with minimal markup. Quoted words or foreign literal strings use an explicit delimiter so they cannot be confused with native vocabulary.
- **Entities and data:** structurally marked names, dates, times, numbers, units, and identifiers with unambiguous canonical forms. Names may retain original Unicode; transliterated names keep a link to their original spelling.
- **Discourse:** document-level reference tracking, speaker/addressee context, register, and explicit markers for untranslatable or uncertain passages.
- **Optional interchange envelope:** an optional **JSON or YAML sidecar envelope** accompanies the prose for automated pipelines. It never replaces the plain prose and is not required for standalone prose or speech. The envelope records:
  - language specification version (`lang_version`) and lexicon version (`lexicon_version`);
  - source language code and document-level defaults (register/politeness, domain);
  - an **entity table** mapping each structural name alias to its original Unicode spelling/script, type, stated gender, or `unspec`;
  - parser/AST warnings and explicit `unspec` flags surfaced during translation and checking;
  - references to the shared canonical AST schema and document identifiers.

## 5. Technical Architecture

### 5.1 Components

| Component | Responsibility | Likely technology |
| :--- | :--- | :--- |
| Phonology/orthography engine | Validate and generate native ASCII words; validate structural name and quoted-literal spans without corrupting Unicode | Python |
| Lexicon store | Versioned, namespaced roots, affixes, glosses, examples, roles | YAML/JSON + JSON Schema |
| Morphology engine | Inflect, derive, validate morpheme combinations and suffix/particle boundaries | Python |
| Parser | Deterministic parse of Interlingua text to syntax tree and canonicalized order | Lark (reference), Tree-sitter (tooling) |
| Semantic compiler | Convert syntax tree to canonical semantic AST | Python + JSON Schema |
| Logic checker | Mandatory bounded validations; optional export to external solvers | Python validators; optional Z3/SMT/Prolog adapters |
| Tokenizer evaluator | Score lexicon forms against target LLM tokenizers | Python + Hugging Face tokenizers |
| Corpus generator | Produce synthetic Interlingua and parallel training data | Python + LLMs |
| Round-trip harness | Run source → Interlingua → check → target benchmarks | Python |
| Model training | LoRA fine-tuning for translation into/out of Interlingua | PyTorch + Hugging Face/PEFT |
| Evaluation suite | Targeted linguistic probes and semantic fidelity metrics | Python + COMET/embeddings |

### 5.2 Semantic AST and Logic Checking

The semantic AST is the contract between parsing, checking, and translation. It is a JSON document with a versioned schema:

- typed nodes for events/predicates, entities, references, times, quantities, propositions, and discourse relations;
- explicit attachment of `unspec` values and assumptions;
- stable identifiers for resolvable references and names;
- canonical ordering and role labels, independent of surface word order.

The **v1 ceiling is a bounded event/predicate AST** with deterministic consistency checks, not full first-order entailment. The mandatory checker gate validates:

1. **Syntax and parse uniqueness.** Every sentence parses exactly once, and every licensed reordering normalizes to the exact same canonical AST as its canonical SVO counterpart.
2. **Predicate valency.** Required and optional roles are filled or explicitly marked `unspec`; argument roles not permitted by a predicate are rejected.
3. **Referent and anaphora resolution.** Every pronoun or anaphor resolves to one accessible antecedent or an explicit unresolved/deictic marker; dangling or ambiguous entities fail.
4. **Scope and polarity consistency.** Negation, quantifiers, modality, and time/tense ordering have a deterministic reading and do not contradict one another.
5. **Document-local contradiction checks.** Explicitly declared facts and attributes within the document are checked for conflicts.
6. **`unspec` preservation.** `unspec` markers survive compile/round-trip unchanged unless a downstream translation explicitly chooses a target-language default and records that choice.

The checker does not attempt open-world theorem proving: proving "Bill is in Paris, therefore Bill is in France" would require external world knowledge that does not belong in the language spec. An **optional export layer to Z3 / SMT / Prolog** lets domain-specific applications (for example legal contracts or technical specifications) supply their own rules when stronger entailment or consistency checking is needed. External rules and their results are annotated separately from the core AST.

The exported languages remain intentionally bounded: `possible`/`necessary` are uninterpreted functions by default, and `quantifier` values are not lowered into SMT quantifiers. The Prolog `prove/1` reference interpreter and `extra_clauses` domain rules are documented in `docs/logic.md`; still planned as opt-in enhancements (preserving the safe defaults) are named modal-axiom presets (for example serial/axiom-T instances) for Z3 and optional quantifier lowering with an explicit `UF` mode and deterministic `role_rank` binding order.

### 5.3 LLM and ML Loop

The project treats the language and the models as a co-designed system:

- **Synthetic corpus.** Generate large parallel corpora of documents ↔ Interlingua from multilingual sources, using deterministic grammar generation and LLM translation filtered by the parser and checker. Rejected or altered outputs become training/feedback signal.
- **Round-trip benchmark.** `source → LLM → Interlingua → parser/checker → LLM → target`. Score formal validity (parse/check pass rates) and semantic fidelity (COMET/embedding similarity against the source) plus targeted probes for pronouns, tense/aspect, modality, negation, quantification, evidentiality, clusivity, names, numbers, and foreign literals.
- **Cold-start strategy.** Two tracks: (a) a prompt-sized 600–800-root core lexicon and compact grammar for off-the-shelf models; (b) LoRA fine-tuning of the primary open-weight models in Section 5.4 on verified synthetic parallel data.
- **Tokenizer optimization.** Test candidate vocabulary against target model tokenizers during word generation; favor compact tokenization or extend embeddings with dedicated root tokens when fine-tuning.
- **Optimization loop.** Use prompt optimization (e.g., DSPy), evolutionary search over candidate grammar markers and root forms, and fine-tuning to reduce translation drift. Guard against overfitting by holding out languages, models, and document domains.

### 5.4 Target Models and Benchmark Languages

The initial model suite is chosen for single-GPU-friendly fine-tuning and strong multilingual structured-output behavior (late 2026 baseline; exact checkpoints, revisions, and licenses are verified when experiments are pinned):

- **Primary fine-tuning targets:** **Qwen3.5 (4B or 9B)** and **Gemma 4 (E4B or 12B)**.
- **Lead stronger open-weight teacher / zero-shot baseline:** **Qwen3.6-27B** (Apache 2.0).
- **Additional stronger baseline:** **Gemma 4 27B**.
- **Optional European-weighted cross-check:** **Ministral 3 8B** (Apache 2.0).

The first benchmark language set consists of eight typologically diverse source/target languages chosen to expose different grammatical blind spots:

| # | Language | Primary stress tests |
| :--- | :--- | :--- |
| 1 | English | Analytic SVO baseline; lacks grammatical gender, clusivity, evidentiality |
| 2 | Spanish (French may substitute) | Romance; grammatical gender, T/V formality |
| 3 | Russian (Polish may substitute) | Slavic; rich case system, verbal aspect, flexible order |
| 4 | Arabic (Modern Standard) | Semitic, right-to-left non-Latin script; dual number, gender, morphology |
| 5 | Mandarin Chinese | Logographic script, isolating and topic-prominent syntax, classifiers, tenseless aspect |
| 6 | Japanese | SOV, heavy pro-drop, politeness/honorifics, unmarked number |
| 7 | Turkish | Agglutinative SOV; explicit evidentiality (witnessed vs. hearsay) |
| 8 | Swahili | Bantu noun classes; mid/low-resource representation |

An extra clusivity stress test—**Tagalog** or **Indonesian**—is planned for v1.5.

### 5.5 Tooling, CI, and Translation-Guide Readiness

- **CI matrix.** `.github/workflows/ci.yml` runs the test suite on Python 3.11–3.13 both with and without the optional `z3-solver` extra (exercising the live Z3 path and the clean skip path), runs lint and `jsonschema` parity checks with the `dev` extra, and smoke-tests wheels built both directly and from the sdist outside the checkout.
- **Optional schema parity.** `[project.optional-dependencies] dev` includes `jsonschema`, `z3-solver`, and `ruff`; `tests/test_schema_parity.py` cross-checks the bundled validator against Draft 2020-12 when `jsonschema` is installed (and skips cleanly otherwise). The shipped v0.1 affix/particle mappings also have a golden inventory test so accidental form/value swaps fail loudly.
- **Packaging hardening.** Packaged-first data lookup with repository fallback is verified for wheels, sdists, and editable installs. `importlib.resources` can replace filesystem paths later if non-filesystem loaders become a target.
- **Translation-guide constraints (Phase 5 prompt specification).** Document for translators: (1) `vesaso` is a per-occurrence unspecified argument, never a shared constant; `re{unresolved}` explicitly declines anaphoric resolution; `re{tag}` on a pronoun resolves to a bound tag while on a non-pronoun head it binds one; (2) distinct tagged referents are identified by tag (same-tag mentions share identity even when definiteness/quantifier differ; distinct tags stay distinct), while untagged description-identical mentions share the bounded checker signature—tag distinct referents with `re{...}` when they must be distinguished and prefer one canonical tag per entity; (3) `reference` nodes carry only `number` and `clusivity`, so quantified/definite pronoun meanings ("everyone", "them") must use full NPs or be recorded as assumptions, not invented prefix features on pronouns; (4) `vesaso`/`unspec` and explicit unresolved markers must survive round-trip translation unchanged.
- **Document wrapper and tooling.** The Phase 5 Markdown wrapper must strip/route non-prose structures (headings, code spans, footnote definition lines, etc.) before calling `Parser`; `Parser` itself expects native prose lines and takes footnote definitions separately. The Tree-sitter grammar for editor tooling is scheduled in `grammar/tree-sitter/README.md` as a separate Phase 5 tooling deliverable (deferred from Phase 4; the Lark LALR(1) reference grammar is authoritative).
- **Phase 4 artifacts.** `tools/build_core_lexicon.py` validates the concept inventory, writes `data/lexicon/v1.0/roots.json`, and generates the word-length, edit-distance, tokenizer, concept, derivation, and held-out coverage reports under `docs/reports/v1.0/`. Form assignment is deterministic given the target tokenizer JSON files; the checked-in `concepts.json` records the selected forms and audited token counts. `data/lexicon/registry.json` freezes the `sample` namespace (v0.1) and registers the active `core` namespace (v1.0).

## 6. Proposed Repository Layout

Paths use the working name and will be renamed at the release gate.

```
README.md
LICENSE
docs/
  plan.md
  spec/            # language specification once drafted
grammar/
  interlingua.lark # reference grammar (working-name path)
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
  lexicon/         # versioned, namespaced roots, affixes, names, glosses
  corpora/         # generated/benchmark data
tests/
  conformance/     # positive/negative grammar and morphology cases
  logic/
  roundtrip/
```

## 7. Evaluation Criteria

- **Formal validity:** unique-parse rate, canonical AST equivalence under licensed reordering, checker pass rate, and zero unresolved type/scope errors on the conformance suite.
- **Semantic fidelity:** COMET or embedding similarity between source and back-translated text, plus per-feature probe accuracy (pronouns, tense/aspect, modality, negation, quantifiers, evidentiality, clusivity, politeness, names, numbers, dates, units, quoted literals).
- **Translation efficiency:** tokens per source sentence, tokenizer fertility of Interlingua words, and latency/cost of the pipeline.
- **Vocabulary coverage:** percentage of concepts in held-out documents expressible from the v1 core lexicon and derivation; later, coverage with the extended tier.
- **Human usability:** phonotactic legality, word length distribution, reading/pronunciation tests, and (where feasible) small learnability trials.
- **Robustness:** performance across the benchmark languages in Section 5.4, held-out domains, and the target model suite.

## 8. Roadmap and Milestones

### Phase 0 — Decisions and Specification v0.1
Record the resolved design decisions (this document), draft a short specification covering phonology, morphology, canonical SVO grammar and role marking, `unspec` policy, structural name/literal handling, AST schema v0, and draft a shortlist of candidate replacement names with availability checks.

*Exit criteria:* decisions recorded; specification v0.1 completed and versioned internally; naming candidates evaluated under Section 10.1.

*Status:* **Complete (2026-12-23).** Decisions are recorded in this document; specification v0.1 is in [`docs/spec/v0.1/spec.md`](spec/v0.1/spec.md) with AST schema v0 at [`docs/spec/v0.1/ast.schema.json`](spec/v0.1/ast.schema.json) and version index at [`docs/spec/README.md`](spec/README.md); the evaluated replacement-name shortlist is in [`docs/naming.md`](naming.md). Final name selection and target-LLM leakage probes remain release-gate work under Section 10.1.

### Phase 1 — Phonology, Orthography, and Morphology Prototype
Implement the native ASCII phonology/word validator, `y`/`j` consonant mapping and dropped `/x/`, structural name and quoted-literal parsing with Unicode preservation, transliteration-to-original mapping, root/affix schema, and a morphology engine that generates and validates forms and enforces the suffix/particle boundary.

*Exit criteria:* 100% of conformance cases pass; sample lexicon and sample sentences are readable and valid; native words are ASCII; Unicode names and quoted literals round-trip without loss.

*Status:* **Complete (2026-12-23).** Reference implementation in `src/interlingua/` (`phonology.py`, `structures.py`, `lexer.py`, `lexicon.py`, `morphology.py`); versioned sample lexicon and JSON Schemas in `data/lexicon/`; sample sentences in `data/corpora/samples/v0.1/`; conformance fixtures in `tests/conformance/` and tests under `tests/` (run with `PYTHONPATH=src python3 -m unittest discover -s tests -t . -v`).

### Phase 2 — Grammar and Parser
Write the Lark grammar with canonical SVO order and explicit role marking for reordered arguments and ambiguous adjuncts, build the deterministic parser, and implement syntax-tree-to-canonical-AST compilation. Add positive/negative conformance tests including ambiguity and reordering-normalization checks.

*Exit criteria:* unique parse on all valid test sentences; parser rejects every malformed case; licensed reorderings compile to the same canonical AST as neutral order; AST schema verified.

*Status:* **Complete (2026-12-23).** Token-level Lark LALR(1) reference grammar in `grammar/interlingua.lark`; deterministic parser and canonical AST compiler in `src/interlingua/parser.py`; JSON Schema validation helper in `src/interlingua/ast.py`; conformance fixtures in `tests/conformance/phase2_parser.json` and tests in `tests/test_parser.py`. The parser supports canonical SVO, all licensed role-marked reorderings, clause/NP coordination with precedence and flattening, operators and scope order, pronoun/reference compilation, name/footnote/entity-table resolution, Unicode literals, valency checks with optional `unspec` roles, and deterministic AST ids. The AST schema adds the optional `tag` property on literal nodes required by spec §4.4.

### Phase 3 — Logic Checker
Implement canonical AST validation, valency checks, reference/scope checking, document-local contradiction checks, and optional solver export adapters.

*Exit criteria:* targeted tests for parse uniqueness, contradictions, valency errors, dangling/ambiguous references, scope, negation, and `unspec` preservation pass; external solver export is opt-in and documented.

*Status:* **Complete (2026-12-23).** Bounded logic checker in `src/interlingua/logic.py` (`LogicChecker`, `check_ast`, `check_text`, diagnostics, resolved AST copy) validates canonical AST structure, lexeme derivation classes and predicate-frame valency, reference/tag/anaphora resolution, operator scope/polarity consistency, document-local contradictions, and `unspec` preservation. Opt-in deterministic solver export adapters in `src/interlingua/solvers.py` emit SMT-LIB 2 (`QF_UF`) and Prolog facts, with optional Z3 invocation when `z3-solver` is installed. Contract and diagnostic codes are documented in `docs/logic.md` and spec v0.1 §6.4–6.5; conformance fixtures are in `tests/conformance/phase3_logic.json` and tests in `tests/test_logic.py`.

### Phase 4 — Core Lexicon and Derivation Coverage
Run cross-linguistic concept mining, assemble the 600–800-root v1 core lexicon, establish the versioned namespace registry, assign forms with Zipf length, minimum edit-distance separation, and target-tokenizer optimization, and expand derived vocabulary.

Phase 4 also closes the surface-expressibility gaps before root scale-up:

- keep the lexicon loader's frame-role reachability invariant (every role is `subject_role`, `object_role`, or a role with a dedicated role particle; otherwise add a spec'd role particle in a versioned revision);
- define canonical number/unit (`-ko` class `N`) syntax and compilation into `time`/`quantity` AST nodes, and decide whether `N` roots belong in the 600–800 core root count;
- decide how embedded propositions (`proposition` clauses, e.g. "Ana says that ...") and communicative predicates are represented in surface grammar or envelope/tooling extensions;
- preserve the golden inventory integrity test for normative affix/particle mappings and the closed reserved-root set (all seven reserved roots present and validated);
- schedule the Tree-sitter grammar for editor tooling.

*Exit criteria:* coverage target met on a held-out document sample; v1 is core-only; tokenizer, word-length, and edit-distance reports generated; no root-form collisions; number/unit and embedded-clause decisions recorded in a versioned spec revision or explicit out-of-scope note.

*Status:* **Complete (2026-12-23).** Specification v0.2 (`docs/spec/v0.2/spec.md`, AST schema v0.2) records the resolved Phase 4 decisions. `data/lexicon/v1.0/` contains the normative core lexicon: 700 content roots (270 E, 240 P, 120 M, 20 A, 50 N including 31 cardinals, 15 units, and 4 time words) plus 7 reserved grammatical roots. Class-N roots count toward the 600–800 target. Predicate frames are complete and surface-realizable; all non-seed predicate frames permit optional common adjunct roles (instrument, location, time, cause, purpose, comitative, manner) while the frozen seed frames remain unchanged. `data/lexicon/registry.json` implements the v1.0 namespace registry (`sample` frozen, `core` active, `extended` reserved). The 570/700 concepts mapped to Concepticon used cross-linguistic List-2018 ranks plus English frequency fallback and benchmark-language semantic coverage; `tools/build_core_lexicon.py` and `docs/reports/v1.0/` provide word-length, edit-distance, Qwen3.5-4B/Gemma-4-E4B tokenizer, concept, derivation-coverage (19,930 legal depth≤2 forms; 3,270 single-step round-trip checks), and 100% held-out-sample coverage reports. Embedded subclauses are explicitly out of scope for v0.2 surface syntax (§4.9); `proposition` remains an envelope/tooling node. The Tree-sitter grammar is deferred to Phase 5 tooling.

### Phase 5 — Document Translation Pipeline and Benchmark
Build the plain-Markdown document wrapper with optional JSON/YAML metadata sidecar, synthetic corpus generation, and the round-trip harness with an off-the-shelf LLM baseline (prompt-sized core lexicon) across the eight benchmark languages in Section 5.4. The wrapper routes headings, code spans, and footnote definitions separately so they are never passed to `Parser` as native prose sentences. Write the translation prompt guide covering `vesaso`/`unspec` per-occurrence identity, explicit `re{unresolved}`, pronoun-vs-head `re{tag}` binding, one canonical tag per entity, tagged-vs-untagged contradiction signatures, and the absence of quantified/definite pronoun prefixes (Section 5.5). Evaluate whether structured `proposition` links for `assumptions` and semantic use of `discourse_relations` are needed for the baseline (v0.2 currently checks them structurally only); record any target-language default choices as translation assumptions rather than overwriting `unspec`.

*Exit criteria:* reproducible baseline metrics for formal validity and semantic fidelity across English, Spanish, Russian, Arabic (MSA), Mandarin Chinese, Japanese, Turkish, and Swahili; sidecar validates against its schema; Markdown wrapper handles footnotes/code/headings without parser workarounds; translation guide frozen for the baseline.

### Phase 6 — Fine-Tuning and Optimization
Train LoRA adapters on verified synthetic data for Qwen3.5 4B/9B and Gemma 4 E4B/12B; evaluate Qwen3.6-27B and Gemma 4 27B as teachers/baselines and Ministral 3 8B as an optional cross-check; run prompt/grammar/lexicon optimization loops on held-out languages, domains, and models.

*Exit criteria:* measurable improvement over baseline with no loss of formal validity; tokenizer and drift reports; v1.5 grammar/lexicon revision proposals including Tagalog or Indonesian clusivity coverage.

### Phase 7 — Spec Freeze and Release Preparation
Select the final project name and complete the Section 10.1 rename gate before any public release. Finalize reference grammar, dictionaries, tooling, and conformance suite. Human usability trial if possible.

*Exit criteria:* final name cleared and all public identifiers renamed; versioned specification, passing conformance suite, published models/tools, and release documentation.

## 9. Risks and Mitigations

| Risk | Mitigation |
| :--- | :--- |
| A priori vocabulary is hard for off-the-shelf LLMs (cold start) | Keep a prompt-sized 600–800-root core tier; generate synthetic parallel data; fine-tune open models. |
| Invented words tokenize poorly | Evaluate candidate forms against target tokenizers during word generation; balance against edit-distance separation; consider embedding extension/special tokens when fine-tuning. |
| Over-specification forces hallucinated details; under-specification loses meaning | Mandatory explicit `unspec` for variable categories; do not silently resolve `unspec` during translation. |
| Unambiguous grammar is hard for humans to speak | Canonical neutral SVO order; explicit role markers only when arguments move or adjunct attachment is ambiguous; test human readability. |
| Reordered input causes parse drift or multiple ASTs | Normalize every licensed reordering to the same canonical AST; conformance tests assert identical AST output. |
| Similar root forms are confused by typos, mishearing, or token slips | Minimum edit-distance constraints for antonyms and co-hyponyms; speech/typo tests; tokenizer-aware form selection. |
| Predicate/root design is subjective and can drift | Version and namespace the lexicon; document selection criteria; validate against multilingual frequency data and empirical benchmarks. |
| Logic checking overpromises | Bound the semantic core to event/predicate AST checks; make no claim of general theorem proving; offer optional Z3/SMT/Prolog export for external domain rules. |
| Proper names break parsing or morphology, or transliteration is lossy | Structural name marker, opaque spans, original Unicode retention, and footnote/entity-table mapping for transliterations; conformance tests mixing names with roots and affixes. |
| Quoted foreign literals are mistaken for native vocabulary | Explicit quote/delimiter syntax; parser treats literals as opaque; probes in benchmark. |
| Working name collides with IALA Interlingua and leaks LLM priors | Release-blocking rename gate: distinct ASCII-friendly name, availability and registry checks, LLM prompt-leakage tests (Section 10.1). |
| Sidecar metadata diverges from prose or AST | Validate the envelope against its schema and the shared canonical AST; plain prose remains the source of truth. |
| Optimizing against one model overfits the language | Hold out models, languages, and domains; keep rules model-agnostic and grammar-first. |
| Scope creep toward maximalism | Define core and extended tiers; require evaluation justification for new mandatory categories or roots. |

## 10. Design Decision Record and Remaining Choices

The ten design questions are resolved as follows. Details appear in Sections 4–5.

| # | Topic | Decision |
| :--- | :--- | :--- |
| 1 | Grammar architecture | Hybrid with canonical neutral **SVO** order; explicit role/attachment markers for moved arguments or ambiguous adjuncts; parser normalizes every licensed reordering to the same canonical AST. |
| 2 | Word-class marking | Regular suffix word classes plus a closed free-particle set; hard boundary between bound suffixes (class, tense/aspect, number, derivation) and operator/structure particles; minimal four-to-five suffix classes. |
| 3 | Vocabulary sizing | 600–800 core roots for v1 (v1.0 core ships 700 content roots + 7 grammatical), shipped core-only; extended 1,500–4,000-root total later under a versioned, namespaced registry (`v0.1`, `v1.0`, future versions). |
| 4 | Root form strategy | Frequency/Zipf-weighted length, minimum edit-distance separation for antonyms/co-hyponyms, and tokenizer compactness; no semantic taxonomy encoding, at most one subtle broad meta-class cue. |
| 5 | Formal logic depth | Bounded event/predicate AST as the v1 ceiling; mandatory checks for parse uniqueness, valency, reference, scope/polarity, and document-local contradictions; optional Z3/SMT/Prolog export for external domain rules. |
| 6 | Phonology details | `y` = `/j/`, `j` = `/dʒ/`, `ch`/`sh`/`zh`/`ts` digraphs, `/x/` dropped; native vocabulary logically lowercase with cosmetic sentence-start capitalization stripped, never semantic capitalization. |
| 7 | Name marking and transliteration | Structural marker (never capitalization) with chained hyphens for multiword names; names and quoted foreign literals may retain UTF-8/original spelling; transliterations carry an original-spelling footnote or entity mapping; literals are explicitly quoted. |
| 8 | Document envelope | Plain prose required, with Markdown the official preference; optional JSON/YAML sidecar for spec/lexicon versions, source language/defaults, Unicode entity table, warnings, and explicit `unspec` flags. |
| 9 | Target models and languages | Qwen3.5 4B/9B and Gemma 4 E4B/12B as primary fine-tuning targets; Qwen3.6-27B lead teacher/baseline, Gemma 4 27B or Ministral 3 8B optional cross-checks; benchmark English, Spanish, Russian, Arabic (MSA), Mandarin, Japanese, Turkish, Swahili; add Tagalog/Indonesian for clusivity in v1.5 (Section 5.4). |
| 10 | Working name | Retire "Interlingua" before public release; select a distinct, unused, ASCII-friendly name (ideally coined from v1 roots), check ISO 639, PyPI, GitHub, and conlang registries, and test for LLM prior leakage. |

### 10.1 Final Name Release Gate

"Interlingua" is a working name only. It is already the name of the 1951 IALA auxiliary language (ISO 639-1 `ia`), and LLMs have strong pretraining priors toward that language. Prompting a model to translate into "Interlingua" risks leaking Latinate IALA vocabulary into outputs and makes search, package names, and documentation ambiguous.

Before any public release:

1. Select a distinct, unused, ASCII-friendly name—ideally a short compound coined from v1 roots with a clear meaning.
2. Check collisions against ISO 639 language codes, PyPI, GitHub, package registries, and constructed-language registries.
3. Probe candidate names with the target LLMs for unwanted pretraining priors or language leakage.
4. Rename the repository, package, docs, grammar files, and public identifiers, and record the final naming decision.

No public package or release should ship under the name "Interlingua."

### 10.2 Specification Choices Still Open

These are implementation details, not reopened design questions. Choices closed by spec v0.2
(`docs/spec/v0.2/spec.md`) are recorded there; the still-open items remain for later phases.

Resolved in spec v0.2:

- structural proper-name marker, particle/prefix syntax, and hyphen grammar — `zo` marker,
  hyphen-chained name atoms, footnote/entity mapping (§4.7);
- particle inventory and suffix forms for the five word classes (§3.2, §4);
- quotation/delimiter syntax and transliterated-name mapping format — `la{...}` and
  `[^n-<slug>]` mapping fields (§4.7);
- stress rule and digraph boundary rules — strict `CV` syllables, penultimate stress, digraph
  integrity (§2.2–2.3);
- canonical AST JSON schema — AST schema v0.2 in `docs/spec/v0.2/ast.schema.json`;
- bounded logic-checker contract and diagnostic categories (§6.4) and opt-in
  SMT-LIB 2 / Prolog export formats (§6.5, `docs/logic.md`);
- the concrete 700-concept v1.0 core root list and deterministic form assignments, plus the
  versioned namespace registry (`sample` frozen, `core` active, `extended` reserved) — v1.0
  core lexicon and `data/lexicon/registry.json` (§8.1, §9);
- canonical number/unit/time (`-ko`, class `N`) syntax and `time`/`quantity` compilation;
  class-N roots count toward the 600–800 core-root target (§4.8, §9);
- embedded subclauses / communicative predicates using `proposition` nodes — explicitly out of
  scope for v0.2 surface syntax; `proposition` remains an envelope/tooling extension (§4.9).

Still open for later phases:

- structured `assumptions` content or `proposition` links and semantic use of
  `discourse_relations` in contradiction checking (Phase 5 or later revision);
- pronoun expression breadth: `reference` nodes carry only `number` and `clusivity`, so
  quantified/definite pronoun meanings must use full NPs or a future schema revision
  (Phase 5 prompt spec; optionally v0.2);
- cross-tag coreference ergonomics (canonical tag per entity recommendation now; optional
  `same-as`/alias relation in a future revision);
- bounded contradiction signature approximation: untagged description-identical mentions share
  one descriptive signature (translators should tag distinct referents with `re{...}`); revisit
  local-variable-like semantics for unmarked indefinites in a future revision if needed;
- optional solver enhancements: named modal-axiom presets for Z3, opt-in deterministic
  quantifier lowering, and a packaged Prolog `prove/1` companion module (docs snippet and
  `extra_clauses` now exist);
- the JSON/YAML envelope schema (Phase 5);
- canonical surface syntax for range/approximate quantities and calendar dates (envelope/tooling
  constructs in v0.2; possible future grammar revision);
- the Tree-sitter grammar and Markdown wrapper (Phase 5 tooling checklist);
- final pinned model checkpoints/revisions and any benchmark language substitutions (French for
  Spanish or Polish for Russian) if data availability requires them (Phase 6/7).
