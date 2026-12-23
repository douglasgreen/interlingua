# Interlingua Language Specification v0.1

- **Working name:** Interlingua (placeholder; renamed before public release under [plan.md](../../plan.md) §10.1)
- **Specification version:** 0.1 (internal draft, Phase 3 baseline)
- **Status:** Complete through Phase 3; normative unless marked non-normative
- **Date:** 2026-12-23
- **Companion schema:** [`ast.schema.json`](ast.schema.json) (AST schema v0, revision 0.1)
- **Companion example:** [`example.ast.json`](example.ast.json)
- **Companion checker notes:** [`../../logic.md`](../../logic.md)

## 0. Conventions

The key words **MUST**, **MUST NOT**, **SHOULD**, and **MAY** are normative. A *native word* is an
ASCII word built from the phonology in §2; structural name and literal spans (§4.7) may contain
UTF-8. Concrete content roots used in examples (`kasa`, `lubi`, `molu`, `nela`, `sala`, `tala`,
`bela`, `hala`) are **illustrative and non-normative**; they do not reserve lexicon entries.
Affix forms, particle forms, syntax, the closed grammatical-root set (§3.5), and the AST contract
are normative for this version.

This revision resolves the specification choices in `docs/plan.md` §10.2 that are needed through
Phase 3. The exact core lexicon (Phase 4) and document-envelope JSON Schema (Phase 5) remain open.

## 1. Scope

This specification defines:

1. native phonology, orthography, word shape, stress, and token classes (§2);
2. productive morphology, the bound-suffix/particle boundary, and type-checked derivation (§3);
3. canonical SVO grammar, role marking, licensed reordering normalization, NP structure,
   operators, scope, and reference syntax (§4);
4. structural proper-name and foreign-literal handling, including Unicode preservation and
   transliteration mapping (§4.7);
5. the `unspec` policy (§5);
6. the canonical semantic AST v0 (§6 and `ast.schema.json`);
7. the bounded logic-checker contract and opt-in solver export formats (§6.4–6.5).

It does not define the v1 root inventory, predicate frames for content roots, or
the complete document envelope schema.

## 2. Phonology and Orthography

### 2.1 Inventory

Native vocabulary uses lowercase printable ASCII only.

- **Vowels:** `a` /a/, `e` /e/, `i` /i/, `o` /o/, `u` /u/. There is no length, tone, or nasalization
  contrast.
- **Single consonant letters:**

  | Spelling | IPA | Spelling | IPA | Spelling | IPA |
  | :--- | :--- | :--- | :--- | :--- | :--- |
  | `b` | /b/ | `k` | /k/ | `s` | /s/ |
  | `d` | /d/ | `l` | /l/ | `t` | /t/ |
  | `f` | /f/ | `m` | /m/ | `v` | /v/ |
  | `g` | /ɡ/ (always hard) | `n` | /n/ | `w` | /w/ |
  | `h` | /h/ | `p` | /p/ | `y` | /j/ |
  | `j` | /dʒ/ | `r` | /r/ | `z` | /z/ |

- **Digraphs:** `ch` /tʃ/, `sh` /ʃ/, `zh` /ʒ/, `ts` /ts/.
- **Excluded letters:** `q` and `x` never occur. The letter `c` occurs only as the first letter of
  the digraph `ch`; standalone `c` is illegal. `/x/` is not a phoneme of the language.
- **No diphthongs or hiatus:** adjacent vowel letters do not occur inside a native word.

### 2.2 Syllables, word shape, and digraph integrity

A native syllable is strictly **onset + vowel** (`CV`): no onsetless syllables, no codas, no
consonant clusters, and no vowel sequences.

Let:

- `V` = `a | e | i | o | u`;
- `O` = `b | d | f | g | h | j | k | l | m | n | p | r | s | t | v | w | y | z | ch | sh | zh | ts`;
- `S` = `O V` (one syllable).

All native tokens are sequences of syllables:

- **Free particle:** exactly one syllable `S` from the closed particle inventory (§4.1, §4.3,
  §4.5). A standalone one-syllable native token is always a particle.
- **Bound suffix:** exactly one syllable `S` from the closed suffix inventory (§3.2). Suffixes are
  never written as separate words.
- **Root:** one to three syllables `S+`, with the final syllable **not** equal to any bound suffix
  syllable. Roots are bound bases and never stand alone as words.
- **Content word:** one root, followed by zero to two derivation suffixes, exactly one word-class
  suffix, and the class-appropriate inflection suffixes (§3.1). A content word has 2–8 syllables.

Because every syllable has exactly one consonant onset (single letter or digraph) followed by one
vowel, and every word ends in a vowel:

1. two consonant letters can be adjacent only inside one of `ch`, `sh`, `zh`, `ts` as a syllable
   onset;
2. a digraph can never straddle a syllable, root, or suffix boundary;
3. a suffix boundary always falls after a vowel and before a consonant onset, so morpheme
   boundaries cannot split a digraph.

These properties are the normative **digraph integrity rule**.

### 2.3 Case, stress, and punctuation

- Native case is not grammatical. ASCII uppercase input in native tokens is normalized to
  lowercase before parsing (sentence-initial or elsewhere); canonical output is lowercase. Case is
  preserved only inside structural name and quoted-literal spans (§4.7).
- Stress is regular: a one-syllable particle is stressed on its only vowel; any other native word
  is stressed on its **penultimate syllable**. There are no lexical stress exceptions and no
  written stress accents.
- Native sentence punctuation is `.`, `!`, or `?`; it separates sentences and is cosmetic with
  respect to the AST (clause type is carried by particles, §4.1). Markdown punctuation belongs to
  the document layer (§7).
- Whitespace separates tokens. Structural tokens `la{...}` and `re{...}` are single tokens; `zo`
  is a separate particle before a name token.

## 3. Morphology

### 3.1 Word structure and unique segmentation

A content word has the canonical suffix order:

```
root  derivation-suffix{0,2}  word-class-suffix  inflection-suffix{0,2}
```

Inflections are class-specific:

- entity class: optional number suffix (0–1);
- predicate class: optional tense suffix (0–1) followed by optional aspect suffix (0–1);
- modifier, adjunct, and number/unit classes: no inflections.

Segmentation is deterministic:

1. Fold native ASCII uppercase to lowercase.
2. Validate that the token matches `S{2,8}`.
3. Strip the maximal suffix sequence from the right while each final syllable is in the closed
   bound-suffix inventory. The remaining syllables are the root. By §2.2 the root's final syllable
   is not a suffix, so this boundary is unique.
4. Validate the stripped suffix sequence against the fixed slot order and the derivation type
   rules in §3.3.
5. Look up the root in the active lexicon. A root not present, an illegal suffix order/type, or a
   malformed shape is a morphology error.

Every legal form is generated by concatenation under these rules; there are no irregular forms.
The suffix/particle boundary is mechanical: single-syllable words are particles; suffixes occur
only attached to a root/derived base.

### 3.2 Bound suffix inventory

All bound suffixes are distinct monosyllables and are disjoint from the free-particle inventory.

**Word-class suffixes** (exactly one per content word):

| Suffix | Class | Meaning |
| :--- | :--- | :--- |
| `-so` | E (entity) | entity / noun word |
| `-to` | P (predicate) | predicate / event word |
| `-lo` | M (modifier) | attributive modifier word |
| `-ro` | A (adjunct) | clause adjunct word |
| `-ko` | N (number/unit) | number, quantity, or unit word |

**Number suffixes** (entity class only, at most one; unmarked = `unspec`):

| Suffix | Value |
| :--- | :--- |
| `-na` | singular |
| `-ni` | plural |
| `-nu` | explicit `unspec` |

**Tense suffixes** (predicate class only, at most one; unmarked = `unspec`):

| Suffix | Value |
| :--- | :--- |
| `-pa` | past |
| `-pe` | present |
| `-pi` | future |
| `-pu` | explicit `unspec` |

**Aspect suffixes** (predicate class only, at most one, after tense; unmarked = `unspec`):

| Suffix | Value |
| :--- | :--- |
| `-ma` | perfective / completed |
| `-me` | imperfective / progressive |
| `-mi` | habitual |
| `-mu` | explicit `unspec` |

**Derivation suffixes** (zero to two, applied left to right before the word-class suffix):

| Suffix | Operation | Type rule (input → output) |
| :--- | :--- | :--- |
| `-da` | action/event | P → E |
| `-de` | actor/agent | P → E |
| `-di` | result/product | P → E |
| `-do` | instrument | P → E |
| `-du` | place | P → E |
| `-fa` | collective/group | E → E |
| `-fe` | opposite | M → M; P → P |
| `-fi` | diminutive | E → E; M → M |
| `-fo` | augmentative | E → E; M → M |
| `-fu` | resemblance ("like X") | E → M |
| `-ga` | abstract quality/state | M → E |
| `-ge` | member/part of a collective | E → E |

A derivation chain MUST type-check at every step, starting from the root's lexical class and ending
with the class selected by the final word-class suffix. For example, `kasa` (P, "write") +
`-de` (P→E) + `-so` (E) yields `kasadeso` ("writer"); `-fe` cannot apply to that E base.

### 3.3 Reserved grammatical roots

The following roots are reserved closed-class entries and MUST NOT be assigned to content
concepts. They follow ordinary entity morphology (class suffix `-so`, optional number suffix).

| Root | Entity word | Meaning |
| :--- | :--- | :--- |
| `mira` | `miraso` | first-person pronoun (speaker) |
| `selu` | `seluso` | second-person pronoun (addressee) |
| `tavi` | `taviso` | third-person pronoun (animate/inanimate `unspec`) |
| `zalu` | `zaluso` | reflexive pronoun ("self") |
| `ziru` | `ziruso` | reciprocal pronoun ("each other") |
| `kave` | `kaveso` | interrogative pronoun ("who/what/which") |
| `vesa` | `vesaso` | explicitly unspecified entity (`unspec` entity) |

Clusivity (§5) is licensed only on a first-person entity word with the plural suffix `-ni`.

### 3.4 Morphology examples (illustrative roots)

| Form | Analysis | Gloss |
| :--- | :--- | :--- |
| `kasato` | `kasa` + `-to` | write (P) |
| `kasatope` | `kasa` + `-to` + `-pe` | writes / is writing (present, aspect `unspec`) |
| `kasatopeme` | `kasa` + `-to` + `-pe` + `-me` | is writing (present, imperfective) |
| `kasadeso` | `kasa` + `-de` + `-so` | writer |
| `kasadaso` | `kasa` + `-da` + `-so` | act of writing |
| `lubi` + `-so` → `lubiso` | entity | book |
| `lubiso` + `-ni` → `lubisoni` | entity + plural | books |
| `nela` + `-lo` → `nelalo` | modifier | good |
| `nela` + `-fe` + `-lo` → `nelafelo` | modifier + opposite | bad |
| `nela` + `-de` + `-so` → `*neladeso` | invalid: `-de` requires P, not M | — |

Invalid examples include standalone roots (`*kasa`), a suffix as a word (`*so`), wrong class
(`*nela`), illegal derivation type (`*nelafuso`), illegal suffix order (`*kasotope` missing class
`-to`), and illegal phonotactics (`*kasa1`, `*tshaka`, `*qala`, `*kassa`).

## 4. Syntax and Semantics

### 4.1 Clause template and clause-level particles

A clause is an operator prefix followed by a core clause:

```
clause   := operator* core
operator := clause-type | negation | modality | evidentiality | politeness
core     := marked-phrase*  [unmarked-subject]  predicate-word  [unmarked-object]  marked-phrase*
```

Operator particles are a closed class of monosyllables. Each category MAY occur at most once in a
clause; repeating a category is a parse error. Their surface order is free, except that the
sentence interpreter preserves the relative order of `negation` and `modality` in
`operator_scope` (§4.2, §6).

**Clause type** (at most one; unmarked = assertion):

| Particle | Clause type |
| :--- | :--- |
| `su` | polar yes/no question |
| `si` | content question |
| `se` | command/imperative |

**Negation** (at most one; unmarked = affirmative polarity):

| Particle | Value |
| :--- | :--- |
| `ne` | clause negation |

**Modality** (at most one; unmarked = `unspec`):

| Particle | Value |
| :--- | :--- |
| `mo` | possible |
| `po` | necessary |
| `no` | explicit `unspec` |

**Evidentiality** (at most one; unmarked = `unspec`):

| Particle | Value |
| :--- | :--- |
| `he` | witnessed / direct |
| `hi` | hearsay |
| `ho` | inferred |
| `ha` | explicit `unspec` |

**Politeness/register** (at most one; unmarked = `unspec`):

| Particle | Value |
| :--- | :--- |
| `ya` | informal/plain |
| `ye` | formal/polite |
| `yo` | honorific/elevated |
| `yu` | explicit `unspec` |

**Scope.** `evidentiality` and `politeness` are not truth-conditional scope operators.
`negation` and `modality` are ordered outer-to-inner by their surface order: `ne mo ...` reads
`not (possible (...))`, while `mo ne ...` reads `possible (not (...))`. This order is semantic
and is not a licensed reordering; the canonical AST records it in `operator_scope`.

### 4.2 Canonical SVO, valency, and role marking

The neutral clause order is **SVO**: unmarked subject NP, predicate word, unmarked object NP.
The active lexicon supplies a **predicate frame** for every predicate root:

- the semantic role realized by the unmarked subject slot (`subject_role`);
- the semantic role realized by the unmarked object slot (`object_role`);
- for every permitted role, whether it is `required` or `optional`;
- the canonical role-rank used for quantifier scope (§4.4).

Permitted semantic role labels are the closed set:

`agent`, `patient`, `theme`, `recipient`, `experiencer`, `instrument`, `location`, `time`, `cause`,
`purpose`, `comitative`, `source`, `goal`, `manner`.

A clause is valid only if every role permitted by the frame occurs at most once and every required
role occurs exactly once. Roles not permitted by the frame are rejected. An optional role that is
not expressed compiles to an `unspec` role node in the AST; an explicitly unspecified argument is
written with the reserved entity word `vesaso` (§3.3).

**Role-marked phrases.** A marked phrase is an unmarked NP prefixed by a role particle, optionally
preceded by a topic or focus particle:

| Particle | Role / use |
| :--- | :--- |
| `be` | displaced core subject (resolves to the frame's `subject_role`) |
| `bo` | displaced core object (resolves to the frame's `object_role`) |
| `bu` | `recipient` |
| `ba` | `experiencer` |
| `bi` | `instrument` |
| `va` | `location` |
| `ve` | `time` |
| `vi` | `cause` |
| `vo` | `purpose` |
| `vu` | `comitative` |
| `wa` | `source` |
| `we` | `goal` |
| `zi` | `manner` (head is an adjunct word in class A, `-ro`) |
| `ta` | topic (surface order only; stripped in canonical AST) |
| `te` | focus (surface order only; stripped in canonical AST) |

`ta` or `te` MUST be immediately followed by a role particle; they do not replace the role
marker. Marked phrases may appear in the pre-subject or post-object marked zones. Their relative
order has no semantic effect; the parser canonicalizes by semantic role. A role may be realized
exactly once across unmarked and marked positions. Duplicate, missing required, or forbidden roles
are checker errors.

**Licensed reorderings.** All of the following compile to the same canonical AST:

- canonical: `zo Ana kasatope ju lubiso.`
- displaced object: `bo ju lubiso zo Ana kasatope.`
- displaced subject and object: `bo ju lubiso be zo Ana kasatope.`
- topic-marked object: `ta bo ju lubiso zo Ana kasatope.`
- postposed marked subject: `kasatope ju lubiso be zo Ana.`

The canonical AST contains the semantic roles `agent = name(Ana)`, `patient = entity(lubi, ...)`,
tense `present`, and no surface-order or topic/focus field.

### 4.3 Noun phrases (unmarked NPs)

An unmarked NP has the order:

```
unmarked-NP := quantifier? definiteness? countability? clusivity? modifier* head ref-tag?
```

Prefix particles are a closed monosyllabic inventory (all disjoint from bound suffixes and role
particles). Each category MAY occur at most once.

**Quantifier** (unmarked = `unspec`):

| Particle | Value |
| :--- | :--- |
| `ra` | existential ("some") |
| `ri` | universal ("every/all") |
| `ru` | explicit `unspec` |

**Definiteness** (unmarked = `unspec`):

| Particle | Value |
| :--- | :--- |
| `ja` | definite |
| `ju` | indefinite |
| `ji` | explicit `unspec` |

**Countability** (unmarked = `unspec`):

| Particle | Value |
| :--- | :--- |
| `ka` | count |
| `ki` | mass |
| `ku` | explicit `unspec` |

**Clusivity** (unmarked = `unspec`; licensed only on first-person plural `mirasoni`):

| Particle | Value |
| :--- | :--- |
| `li` | inclusive |
| `lu` | exclusive |
| `le` | explicit `unspec` |

**Head.** One of:

- an entity word: root + derivation suffixes + `-so` + optional number suffix;
- a reserved pronoun entity word (§3.3);
- a name structure `zo <name-token>` (§4.7);
- a foreign-literal token `la{...}` (§4.7);
- a standalone reference tag `re{<tag>}` (§4.4);
- a parenthesized coordinated group (§4.5).

Prefix features and attributive modifiers apply only to entity-word heads (including reserved
pronouns). Names, literals, reference tags, and coordinated groups are bare heads; adding
prefix features or modifiers to them is a syntax error. Proper names are inherently definite in
the AST; literal, reference, and group heads carry the features required by their node kinds.

**Modifiers.** A modifier word (class M, suffix `-lo`) precedes its head. Multiple modifiers are
an unordered intersective set: any surface order is accepted, and the canonical AST sorts them
lexicographically by `(root, derivations)`. Modifiers attach only to entity-word heads.

Example: `ja nelalo lubiso` = "the good book". `nelalo` is M from `nela` ("good").

### 4.4 Pronouns, reference tags, and quantifier scope

- The reserved pronoun roots in §3.3 follow entity morphology: `miraso` (I), `mirasoni` (we),
  `li mirasoni` (we inclusive), `seluso` (you), `taviso` (he/she/it/they), `zaluso` (self),
  `ziruso` (each other), `kaveso` (who/what/which), `vesaso` (unspecified entity).
- Third-person and reflexive pronouns require resolution by the checker or an explicit tag.
  `mira` and `selu` are deictic to speaker/addressee; a deictic/unresolved marker MAY be attached
  explicitly with the special reference annotation `re{deictic}` or `re{unresolved}` immediately
  after a pronoun phrase. The checker treats an explicit unresolved marker as a recognized
  explicit-`unspec` outcome, not an error; an untagged dangling or ambiguous reference is an
  error. The bounded accessibility rule is specified in §6.4: reflexives resolve to the event
  subject role, reciprocals require a plural subject role, and untagged third-person pronouns
  resolve only when exactly one number-compatible tagged entity from an earlier clause is
  accessible.
- **Reference tags.** A tag has form `re{<tag>}` with `<tag>` matching `[a-z][a-z0-9-]*`, except
  reserved values `deictic` and `unresolved`. Immediately after an entity-word, name, or literal
  head, `re{tag}` labels that mention with a document-scoped entity tag. A standalone `re{tag}`
  is a reference NP resolving to the unique entity carrying that tag. A tag is bound at most once
  per document; later occurrences with a head are checked as coreferential mentions of the same
  entity, not new bindings. Missing, duplicate-ambiguous, or cyclic tag resolution is a checker
  error.
- **Quantifier scope.** Quantifiers have a deterministic scope order independent of surface
  reordering: core subject > core object > obliques in the canonical rank order
  `recipient > instrument > location > time > cause > purpose > comitative > source > goal >
  manner`. A quantifier at a higher rank scopes over lower ranks. Optional roles absent or
  `unspec` do not affect scope.
- **Content questions.** A content question uses the clause-type particle `si` and places a
  role-marked phrase with head `kaveso` (e.g., `si bo kaveso zo Ana kasatope` — "What did Ana
  write?"). A polar question uses `su` with no `kaveso`. `kaveso` outside a `si` clause is an
  error.

### 4.5 Coordination

Logical connectives are infix free particles:

- `za` = conjunction ("and");
- `ze` = disjunction ("or").

`za` binds tighter than `ze`; both are left-associative. Parentheses `(` `)` group constituents
of a coordination. Coordination is licensed for complete clauses and for unmarked NPs (an NP
group may appear in any unmarked or role-marked argument slot). The canonical AST represents
coordination as a `group` node with `operator` `"conjunction"` or `"disjunction"` and an ordered
`members` array; adjacent groups with the same operator are flattened into one n-ary group in
surface order. Coordination does not license reordering of its members.

### 4.6 Predicate words and valency checks

A predicate word is a content word with class P (`-to`) and optional tense/aspect suffixes. Its
root's predicate frame (§4.2) governs the clause. The parser does not reject an unknown root by
itself (lexicon lookup does); semantic compilation MUST reject:

1. a syntactic subject/object slot when the frame has no corresponding role;
2. a role particle whose role is not permitted by the frame;
3. a required role that is absent;
4. two realizations of the same role;
5. a `manner`-marked phrase whose head is not an adjunct word (`-ro`);
6. any `unspec` field omitted from the canonical AST (it MUST be `"unspec"`).

### 4.7 Structural names and foreign literals

Structural spans are opaque to native phonology and morphology; their Unicode content is
preserved exactly.

**Proper names.** A name phrase is the particle `zo` followed by whitespace and one
**name-token**:

```
name-atom  := (Unicode L | Unicode M | Unicode Nd)+ ( ( '\'' | '.' ) ( Unicode L | Unicode M | Unicode Nd)+ )*
name-token := name-atom ( '-' name-atom )*
```

- Hyphens chain multiword names (`zo New-York`, `zo São-Paulo`, `zo 中国-北京`).
- Case and Unicode are preserved inside `name-atom`; native case folding never touches a name
  token.
- Names are opaque: no bound suffixes attach to them, and they cannot be modified by class-M
  words.
- Examples: `zo Ana`, `zo O'Brien`, `zo U.S.A`, `zo 東京`.
- A name token is normally its own original spelling. If the name is written as an ASCII
  transliteration or with a hyphen in place of original punctuation/spacing, the original
  spelling MUST be recoverable from either:
  1. a Markdown footnote immediately following the name token (no space),
     `[^n-<slug>]`, with one definition line
     `[^n-<slug>]: original=<Unicode spelling>; script=<ISO 15924 or unspec>; type=<person|place|organization|other|unspec>; gender=<feminine|masculine|neuter|unspec>; transliteration=<scheme or unspec>`
     (only `original` is required; values run to `;` or line end and are trimmed); or
  2. the optional document-envelope entity table (§7), keyed by the name alias/surface string with
     the same fields.
  If both mechanisms define the same surface name, they MUST agree or checking fails. Prose is
  the source of truth; the envelope table is an optional index over it.

The AST `name` node records `surface` (the exact token after `zo`), `original`, `script`,
`entity_type`, `gender`, and optional `transliteration`; round-trip renderers MUST emit
`original` unless the target format explicitly requests a transliteration.

**Foreign quoted literals.** A literal token has the form `la{...}` with no whitespace between
`la` and `{`:

- Inside the braces, `\\` decodes to a single backslash and `\}` decodes to `}`; every other
  character (including UTF-8, spaces, and punctuation) is preserved verbatim. An unescaped `}`
  closes the literal; line breaks inside a literal are forbidden.
- Literals are opaque: they are never parsed as native vocabulary, never inflected, and never
  modified by native affixes. They may occupy an NP head position as a quoted mention/borrowing.
- Examples: `la{Schadenfreude}`, `la{你好}`, `la{a \} b}` (text `a } b`).
- The AST `literal` node records the decoded `text` and `language: "unspec"` in v0.1.

**Code and inline code** in Markdown belong to the document layer (§7) and are preserved
separately from native prose; they are not parsed as language tokens.

## 5. `unspec` Policy

Every optional grammatical category has an explicit unspecified value. In the canonical AST,
the value MUST be the JSON string `"unspec"`; omission or `null` is not a substitute.

For bound suffixes and particles, an unmarked category means `unspec`, and the explicit `unspec`
marker names the same canonical value. Canonicalization therefore maps both forms to
`"unspec"` while preserving all explicit non-`unspec` values.

| Category | Values (unmarked = `unspec`) |
| :--- | :--- |
| entity number | singular, plural, `unspec` |
| predicate tense | past, present, future, `unspec` |
| predicate aspect | perfective, imperfective, habitual, `unspec` |
| modality | possible, necessary, `unspec` |
| evidentiality | witnessed, hearsay, inferred, `unspec` |
| politeness | informal, formal, honorific, `unspec` |
| definiteness | definite, indefinite, `unspec` |
| countability | count, mass, `unspec` |
| clusivity | inclusive, exclusive, `unspec` (first-person plural only) |
| quantifier | existential, universal, `unspec` |
| entity gender (envelope/name metadata) | feminine, masculine, neuter, `unspec` |
| literal language | `unspec` in v0.1 |

Mandatory categories have no `unspec`: clause type (`assertion`, `polar_question`,
`content_question`, `command`) and polarity (`affirmative`, `negative`). Roles absent from an
optional frame slot compile to an `unspec` node with `category: "role"`. `unspec` values MUST
survive parse → AST → check → round-trip unchanged. A downstream renderer MAY choose a
target-language default only by recording that choice as a translation assumption; it MUST NOT
overwrite the AST `"unspec"` value.

## 6. Canonical Semantic AST v0

The machine-readable schema is [`ast.schema.json`](ast.schema.json). The canonical AST is a
JSON document:

- `ast_version`: `"0.1"` (this schema revision);
- `lang_version`: `"0.1"`;
- `lexicon_version`: version string of the lexicon used (e.g. `"v0.1"`, or `"unspec"` while no
  lexicon registry is loaded);
- `document_id`: optional document identifier;
- `sentences`: array of sentence nodes;
- `discourse_relations`: array of discourse-relation nodes (optional, default empty);
- `assumptions`: array of assumption records (optional, default empty).

### 6.1 Node types

- **`sentence`**: unique `id`; `clause_type`; `polarity`; `modality`; `evidentiality`;
  `politeness`; `operator_scope` (ordered subset of `["negation","modality"]` preserving
  surface outer-to-inner order for active operators); `event` (an `event` node).
- **`event`**: unique `id`; `predicate` (lexeme reference: `root`, ordered `derivations`,
  optional `gloss`); `roles` (object mapping permitted role labels to argument nodes; declared
  optional roles with no phrase hold an `unspec` node with `category: "role"`); `tense`; `aspect`.
- **`entity`**: unique `id`; `head` (lexeme reference); `features` with `number`, `definiteness`,
  `countability`, `clusivity`, `quantifier`, `gender` (each value or `"unspec"`); `modifiers`
  (canonically sorted array of lexeme references); optional `tag`.
- **`name`**: unique `id`; `surface`; `original`; `script` (ISO 15924 or `"unspec"`);
  `entity_type`; `gender`; optional `transliteration` object (`scheme`, optional `source`);
  optional `tag`.
- **`literal`**: unique `id`; `text` (decoded exact Unicode); `language` (`"unspec"` in v0.1); optional `tag`.
- **`reference`**: unique `id`; `source` (`pronoun` with pronoun kind or `tag` with tag value);
  `number`; `clusivity`; `resolution` object with `kind`:
  - `antecedent` + `target` (entity node id),
  - `deictic` + `person` (`first`/`second`),
  - `tag` + `tag`,
  - `unresolved` + `explicit` boolean (`true` only for an explicit `re{unresolved}` marker or
    deliberate checker-recognized marker; `false` is an error after checking).
- **`time`**: unique `id`; `kind` (`absolute`, `relative`, `duration`, `unspec`);
  `value` (string; may be `"unspec"`); optional `anchor` (node id) and `unit` (string or
  `"unspec"`).
- **`quantity`**: unique `id`; `kind` (`exact`, `range`, `approximate`, `unspec`); `value`
  (canonical numeric string or `"unspec"`); optional `upper` for ranges; `unit` (string or
  `"unspec"`).
- **`proposition`**: unique `id` plus the same clause fields as `sentence`; used when a clause is
  embedded as an argument. (v0.1 grammar does not yet license embedded subclauses; the node type
  exists in the schema for Phase 2/3 extensions.)
- **`group`**: unique `id`; `operator` (`conjunction`, `disjunction`); `members` (ordered array
  of argument/clause nodes, at least two).
- **`unspec`**: unique `id`; `category` (`entity`, `role`, `value`, `reference`, `time`,
  `quantity`, `other`); optional `detail` string.
- **`discourse_relation`**: unique `id`; `relation` (`elaboration`, `contrast`, `cause`,
  `result`, `sequence`, `background`, `condition`, `unspec`); `source` and `target` (sentence
  unit ids).
- **`assumption`**: unique `id`; `text`; `scope` (array of sentence ids or empty for document
  scope).

All node ids are unique within the document and stable across recompilation.

### 6.2 Canonicalization invariants

1. Surface word order is absent from the AST. Licensed argument/adjunct reorderings, topic/focus
   marking, and modifier order produce deep-equal canonical ASTs.
2. Roles are keyed by canonical semantic role label, not by surface position.
3. `modifiers` arrays are sorted lexicographically by `(root, derivations)`.
4. `operator_scope` preserves the semantic outer-to-inner order of negation and modality, but
   `evidentiality`/`politeness` order variations do not affect the AST.
5. `unspec` appears explicitly as the required string value or `unspec` node; never as a missing
   key.
6. Prose name/literal Unicode is preserved; no ASCII lossy normalization is applied to `original`
   or `literal.text`.

### 6.3 Example

[`example.ast.json`](example.ast.json) shows the AST for:

```
zo Ana kasatope ju lubiso.
```

### 6.4 Logic-checker contract (bounded v0.1)

A canonical AST MUST pass the bounded logic checker before translation
rendering. The checker is deterministic and does not mutate its input; on
success it yields a checked copy with auto-resolved reference resolutions
filled in as `antecedent` targets. It MUST enforce:

1. **Schema and canonical structure.** AST schema validation; document-wide
   unique node ids; canonical modifier sorting/deduplication; flattened n-ary
   coordination groups; clause-only top-level coordination and argument-only NP
   coordination; valid lexicon version; existence and kind of antecedent
   targets, time anchors, discourse-relation sentence units, and assumption
   sentence scopes; no cyclic antecedent reference chains.
2. **Lexemes and valency.** Predicate roots have predicate frames; lexeme
   derivation chains type-check left-to-right and end in class `P` (event
   predicate), `E` (entity head), `M` (modifier), or `A` (manner adjunct);
   optional glosses match the lexicon. Event role keys equal the frame roles:
   no forbidden roles, all required roles present and not `unspec` role slots,
   all optional roles present with absent slots represented by an `unspec`
   node of category `role`, manner realized only by a class-`A` adjunct word
   (or an absent-role `unspec` slot), and adjunct-class heads forbidden in
   non-manner roles. Reserved grammatical roots MUST NOT appear as entity-node
   heads. Clusivity is non-`unspec` only on first-person plural references.
3. **References and tags.** First/second person are deictic; explicit
   `re{unresolved}` is accepted as an explicit-`unspec` outcome. Reflexives
   resolve to the current event's subject-role argument (unless that argument
   is an `unspec` slot); reciprocals require a plural subject-role argument
   (plural entity/reference or multi-member group). Untagged third-person
   pronouns resolve only when exactly one number-compatible document-tagged
   entity from an earlier clause is accessible; zero candidates are dangling
   errors and multiple candidates are ambiguous errors. Tags bind at the first
   tagged `entity`/`name`/`literal` head mention in document order and are
   document-scoped; later tied mentions are coreferential, and all concrete
   attributes of the same tag must agree (`unspec` is compatible with any
   concrete value). `re{tag}` references require a binding; missing bindings,
   duplicate/ambiguous conflicts, invalid targets, and cycles fail.
   `kaveso` is permitted only as exactly one unresolved question variable in a
   `content_question`.
4. **Scope and polarity.** `operator_scope` contains `"negation"` iff polarity
   is `"negative"` and `"modality"` iff modality is not `"unspec"`, preserving
   the semantic outer-to-inner order. Quantifier scope order is the
   deterministic AST role rank of §4.4, independent of surface reordering.
5. **Document-local contradictions.** Asserted clauses (top-level assertion
   sentence units and members of asserted conjunctions; not questions,
   commands, or disjunction members) are compared by event signature
   (predicate root/derivations, all role argument signatures, tense, aspect).
   Two asserted clauses with complementary operator formulas under classical
   negation and modal duality (`¬◇P ≡ □¬P`), or both asserting `□P` and `□¬P`
   under the bounded serial reading, are contradictions. Concrete
   disagreements between mentions of the same tag are also contradictions.
   Open-world inference is not checked.
6. **`unspec` preservation.** Missing or `null` optional fields are schema
   errors, never silently defaulted. Checked output MUST preserve every
   `"unspec"` value and `unspec` node unchanged; only auto-resolved reference
   resolutions are filled in.

Implementation diagnostic codes and details are documented in
[`../../logic.md`](../../logic.md).

### 6.5 Optional solver export

Export to an external solver is opt-in and never implicit. The reference
implementation defines deterministic text adapters for:

- **SMT-LIB 2 (`QF_UF`).** Uninterpreted `Arg` sort; predicate declarations per
  predicate lexeme with frame role-rank arity; explicit argument constants
  keyed by canonical semantic identity/tag/reference resolution; Boolean
  `possible` and `necessary` uninterpreted predicates wrapping formulas per
  `operator_scope`; assertions only for asserted clauses; `(check-sat)`.
- **Prolog facts.** `arg/2`, `predicate/2`, `event/5`, and `asserted/2` facts
  with `event/2`, `not/1`, `possible/1`, `necessary/1`, `and/1`, and `or/1`
  formula terms.

By default exporters require the bounded checker to pass; `unspec` values and
`unspec` nodes remain explicit in exported output and are never defaulted.
Optional Z3 invocation is provided when the optional `z3-solver` dependency is
installed; otherwise it fails with a solver-unavailable error. External domain
rules and results remain separate from the core AST and checker status.

## 7. Document Layer (v0.1 outline)

- Plain Interlingua prose is the source of truth; Markdown is the preferred format. Prose never
  requires JSON braces.
- Markdown headings, lists, tables, blockquotes, footnotes, images, links, and fenced/inline code
  are preserved structurally by the document wrapper; code spans are not parsed as native text.
- The optional JSON or YAML sidecar envelope records `lang_version`, `lexicon_version`,
  source language and document defaults, the entity table (surface alias → original spelling,
  script, type, gender/`unspec`), parser/checker warnings, `unspec` flags, and references to the
  canonical AST. The sidecar schema is frozen in Phase 5; this revision fixes only the entity
  fields shared with footnote mappings (§4.7).
- Structured dates, times, numbers, and units use the `time`/`quantity` AST nodes and lexicon
  number/unit words; their concrete root inventory belongs to Phase 4.

## 8. Versioning

The specification is versioned internally as `MAJOR.MINOR` in `docs/spec/`; AST schema versions
track it independently via `ast_version`. Breaking changes to normative forms or AST shape
increment the major version; compatible clarifications/additions increment the minor version.
Lexicon versions are independent (`v0.1`, `v0.2`, …) and are recorded in the AST/envelope.
