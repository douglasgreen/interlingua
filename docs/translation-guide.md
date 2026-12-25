# Translation Guide (Phase 5 baseline)

Status: **Frozen for the Phase 5 baseline** (2026-12-24). This guide is the
human-readable translation protocol for the source -> Interlingua -> target
pipeline, implementing `docs/plan.md` §5.5 and spec v0.2. The matching
reproducible system prompts live in `src/interlingua/eval.py`
(`TO_INTERLINGUA_SYSTEM_PROMPT` / `FROM_INTERLINGUA_SYSTEM_PROMPT`).

## 1. Scope and format

- Plain **Interlingua prose in Markdown** is the source of truth. Prose never
  requires JSON braces or sidecar metadata.
- The optional JSON/YAML **envelope** (`docs/spec/v0.2/envelope.schema.json`)
  accompanies prose for automated pipelines: versions, source language,
  document defaults, entity table, warnings, and `unspec` paths. It never
  replaces prose.
- A source -> Interlingua prompt returns Interlingua Markdown prose only
  (including name-footnote definitions when used). The envelope is built by the
  pipeline after parsing/checking, not invented by the LLM.
- Preserve headings, paragraphs, lists, tables, blockquotes, footnotes,
  quotations, links/images, and fenced/inline code structurally. Code spans
  and code blocks are structural, not native vocabulary. A mixed paragraph
  containing inline code/links/raw HTML is routed separately by the Markdown
  wrapper and is not passed to `Parser`.
- Proper names use the structural marker `zo`; foreign literals use `la{...}`.
  Names/literals never receive native affixes or case-folding.

## 2. Lexicon and growth discipline

Translators **must not invent** roots, compounds, affixes, particles, or
grammar. Use this order for any meaning:

1. an existing v1.0 core root;
2. a productive derivation from an existing root (0–2 suffixes, type-checked);
3. a compositional phrase (modifier + head, role-marked phrase, coordination,
   or a descriptive paraphrase in existing vocabulary);
4. a licensed lexical compound (none in v0.2 surface morphology; phrase-first
   default);
5. a structurally marked proper name (`zo ...`) or quoted foreign literal
   (`la{...}`) only when the item is genuinely a name or foreign form;
6. an explicit paraphrase or assumption/`unspec` when no faithful expression
   exists.

Record unresolved lexical or grammatical gaps in the gap register/envelope
instead of forcing an irregular form. Rare/specialized concepts do not receive
short roots; they remain descriptive or enter later versioned domain/extended
namespaces through the lexicon admission process.

## 3. Grammar and `unspec`

- Canonical neutral order is **SVO**. Move an argument or adjunct only with
  explicit role marking (`be`/`bo` for displaced core roles; dedicated role
  particles for adjuncts; `ta`/`te` only before a role particle).
- Use the closed operator particles for clause type, negation, modality,
  evidentiality, and politeness. Preserve `negation`/`modality` surface order
  because it determines scope (`ne mo ...` vs `mo ne ...`).
- Every optional category is `unspec` when the source is silent; never guess a
  default. Explicit-`unspec` particles (`no`, `ha`, `yu`, `ru`, `ji`, `ku`,
  `le`, etc.) canonicalize to `"unspec"` and must survive round-trip.
- `vesaso` is a **per-occurrence** unspecified argument, never a shared
  constant. Do not attach number, modifiers, or tags to it.
- `reference` nodes carry only `number` and `clusivity`. Quantified or
  definite pronoun meanings ("everyone", "them", "the one") must use full NPs
  or be recorded as assumptions; do not invent prefix features on pronouns.
- v0.2 has no surface embedded subclauses: `proposition` is envelope/tooling
  only. Render reported speech as separate sentences plus
  `discourse_relations`/assumptions, or as a quoted `la{...}` literal, not as
  an invented subordinate syntax.
- Class-N (`-ko`) words express canonical numbers, units, and times. Ranges,
  approximate quantities, and calendar dates are envelope/tooling constructs in
  v0.2, not surface grammar.

## 4. Pronouns, tags, and reference identity

1. `mira`/`selu` (first/second person) are deictic; `re{deictic}` is licensed
   only on first/second-person pronoun phrases.
2. `re{unresolved}` explicitly declines anaphoric resolution and is accepted on
   non-interrogative pronouns as an explicit-`unspec` outcome. Do not use it
   to hide a resolvable reference.
3. `re{tag}` on a **pronoun** resolves that pronoun to the entity bound to
   `<tag>`. Immediately after a non-pronoun entity/name/literal **head**, the
   same syntax **binds** that mention with a document-scoped tag.
4. Prefer **one canonical tag per entity** and tag distinct referents when they
   must stay distinct. Mentions sharing a tag must agree on concrete attributes
   (`literal.text`, `name.original`/script/type/gender, `entity` head/number/
   countability/gender where concrete); `"unspec"` never conflicts. Same-tag
   mentions share identity even when definiteness/quantifier differ.
5. Untagged, description-identical mentions share a bounded checker signature.
   If two distinct referents share a description, give them distinct tags so
   contradiction checks do not conflate them.
6. `taviso` resolves only when exactly one number-compatible document-tagged
   entity from an earlier clause is accessible; otherwise it is dangling or
   ambiguous. `zalu` resolves to the event subject; `ziru` requires a plural
   subject. Prefer explicit tags or `re{unresolved}` when context is unclear.

## 5. Names, literals, and numbers

- Multiword names use hyphen-chained name atoms (`zo New-York`,
  `zo São-Paulo`, `zo 中国-北京`). Unicode case and script are preserved.
- When using an ASCII transliteration or replacing punctuation/spacing with
  hyphens, preserve the original spelling in either:
  - a name footnote immediately after the name token:
    `[^n-<slug>]: original=<Unicode>; script=<ISO 15924|unspec>; type=<person|place|organization|other|unspec>; gender=<feminine|masculine|neuter|unspec>; transliteration=<scheme|unspec>`; or
  - the envelope `entity_table` keyed by surface name with the same fields.
  If both are present for the same surface, they must agree.
- Foreign literal tokens are `la{...}`; escape `\` as `\\` and `}` as `\}`;
  line breaks are forbidden. Literal contents are opaque and never inflected.
- Use canonical class-N quantity/time phrases for numbers/units/times; record
  uncertain units or non-surface date/range meanings as assumptions or in the
  envelope rather than adding syntax.

## 6. Target rendering and `unspec`

- Render from the verified prose + checked AST + envelope. Do not add facts,
  fill in missing times/evidentiality/clusivity, or resolve an explicit
  unresolved marker arbitrarily.
- If a target language forces a value where Interlingua has `unspec`, choose a
  conservative rendering and record that choice as a **translation
  assumption**; never overwrite the source AST's `"unspec"` values.
- Keep original proper-name spelling unless the target format explicitly asks
  for a transliteration; render foreign literals as appropriate target
  quotations/borrowings, not native morphology.
- Preserve Markdown structure and code/link structures; do not translate code
  spans or identifiers as native words.
- The pipeline reports checker warnings and explicit `unspec` paths in the
  envelope so downstream consumers can audit unresolved/underspecified content.

## 7. Baseline prompt skeleton

Use the exact system prompts in `src/interlingua/eval.py` for reproducible
baseline runs. The user message supplies the source-language code, document
defaults (register/domain), and the full source document for source ->
Interlingua; for Interlingua -> target it supplies the target-language code,
defaults, envelope, checked canonical AST, and the Interlingua Markdown
document. The harness uses temperature 0 by default and never retries silently
with altered rules; translation failures and parse/checker errors are recorded
per document in the evaluation report.
