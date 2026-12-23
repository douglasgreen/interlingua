# Logic Checking and Solver Export

Status: Phase 3 complete (2026-12-23). This document describes the bounded
logic checker in `src/interlingua/logic.py` and the opt-in external solver
adapters in `src/interlingua/solvers.py`. The normative language rules remain
in [`docs/spec/v0.2/spec.md`](spec/v0.2/spec.md) (§6.4–6.5); this document
records the implementation contract, diagnostic codes, and practical usage.

## Scope

The checker is a mandatory, deterministic validation gate on a canonical AST.
It verifies:

1. canonical AST schema and structural integrity;
2. predicate/lexeme class chains and predicate-frame valency;
3. reference, tag, and anaphora resolution;
4. operator scope, polarity, and attitude consistency;
5. document-local explicit contradictions;
6. explicit `unspec` preservation and canonicalization invariants.

It intentionally does **not** perform open-world inference or general theorem
proving ("Bill is in Paris, therefore Bill is in France" is outside the core
contract). External domain rules belong in an optional solver layer, separate
from the AST and annotated distinctly from core checker results.

## Usage

```python
from interlingua import Parser, LogicChecker, check_ast, check_text

ast = Parser().parse("zo Ana kasatope ju lubiso.")
result = LogicChecker().check(ast)
assert result.ok
checked_ast = result.resolved_ast          # input ast is never mutated
assert check_ast(ast).ok
assert check_text("zo Ana kasatope ju lubiso.").ok

# Raise LogicError with all diagnostics when a document fails.
bad = Parser().parse("zo Ana talatope taviso.")
bad_result = LogicChecker().check(bad)
bad_result.raise_for_errors()              # raises LogicError
```

`CheckResult` contains:

- `ok`: `True` when there are no errors;
- `errors` / `warnings`: tuples of `Diagnostic(code, message, path, node_id)`;
- `resolved_ast`: a deep copy on success with auto-resolved reference
  resolutions filled in as `{"kind": "antecedent", "target": "<node-id>"}` and
  interrogative `kaveso` resolutions marked
  `{"kind": "unresolved", "explicit": true}` (so no `unresolved` reference in
  `resolved_ast` retains `explicit: false`, per spec §6.1); `None` on failure;
- `resolved_references`: mapping from reference node id to final resolution;
- `unspec_paths`: JSON paths of explicit `"unspec"` scalar values and
  `unspec` nodes found in the document (for surfacing explicit underspecification
  to later envelope/translation layers).

Schema failures are reported as a single `ast_schema` diagnostic. Inputs that
exceed validator/checker recursion limits or contain cyclic Python dict/list
object graphs also return a clean `ast_schema` diagnostic rather than raising
`RecursionError`. Checking is idempotent (`check(result.resolved_ast)` on a
passing result returns `ok=True` and the same `resolved_ast`). The checker
never fills in defaults or rewrites `"unspec"` to a concrete value.

The bundled schema validator (`interlingua.ast`) implements the JSON Schema
draft 2020-12 keywords used by the AST and lexicon schemas without external
dependencies: `type`, `const`, `enum`, `pattern`, `minLength`, `maxLength`,
`minItems`, `maxItems`, `uniqueItems`, `items`, `properties`,
`patternProperties`, `additionalProperties`, `required`, `propertyNames`,
`minProperties`, `maxProperties`, local `$ref`, `allOf`, `anyOf`, `oneOf`.
It follows draft 2020-12 applicator semantics (`$ref` and combinators apply
alongside sibling keywords), distinguishes booleans from numbers in `const`/
`enum`/`uniqueItems`, and compiles `pattern` `$` anchors with ECMA-262
end-of-input semantics (`\Z` rather than Python's before-trailing-newline `$`).
Other keywords (`if`/`then`/`else`, `not`, `format`, `contains`, etc.) are not
used by the shipped schemas and are not part of this subset.

## Checks

### 1. Canonical AST and structural integrity

- The document validates against `docs/spec/v0.2/ast.schema.json`.
- All node ids (including discourse relations and assumptions) are unique and
  match the schema id pattern.
- Modifier arrays are deduplicated and sorted lexicographically by
  `(root, derivations)`.
- Adjacent groups with the same operator are flattened (n-ary canonical
  groups); top-level coordination groups only clauses (`sentence`,
  `proposition`, or nested clause groups), and NP groups only argument nodes
  (never `sentence` or `proposition`).
- Antecedent targets exist and are referent nodes (`entity`, `name`, `literal`,
  `reference`, or an argument-only `group` — never `unspec`, `time`, `quantity`,
  `proposition`, or clause nodes, including a clause-coordination group); time
  `anchor` values exist and point to a different `time`
  or `event` node (not the time node itself); discourse-relation `source`/
  `target` and assumption `scope` ids point to existing `sentence` node ids
  (not embedded `proposition` ids or group ids), and discourse `source` and
  `target` differ.
- `lexicon_version` agrees with the checker lexicon (or is `"unspec"`).
- Reference resolution graphs contain no cycles (`O(N)` traversal with
  memoized chain outcomes).

### 2. Lexemes, predicate frames, and valency

- Every lexeme root must exist in the active lexicon; optional glosses must
  match the lexicon gloss.
- Derivation operations must apply left-to-right and end in the class required
  by the context: `P` for event predicates, `E` for entity heads, `M` for
  modifiers, and `A` for manner adjuncts. Reserved grammatical roots must
  compile to reference/unspec nodes, not entity nodes.
- Event roles must match the predicate frame exactly:
  - no roles outside the frame;
  - required roles present and not represented by an `unspec` role slot;
  - optional roles present, with absent optional slots represented by an
    `unspec` node with `category: "role"` (binding the explicit-`unspec`
    requirement);
  - manner role argument is an adjunct word (class `A`, `-ro`), or the
    explicit absent-role `unspec` slot;
  - an adjunct-class head is rejected in any non-manner role.
- `unspec` nodes in argument positions must have category `role` (an absent
  optional slot, rejected in required slots and inside NP groups) or `entity`
  (an explicit `vesaso` argument, permitted directly in a role slot and inside
  NP groups). Other `unspec` categories fail with `invalid_unspec_role_category`
  or `invalid_role_node`.
- A content `P` root without a frame fails with `missing_predicate_frame`
  (predicate frames are optional on lexicon `P` roots at load time so minimal
  lexicons can be tested, but required for predicate use).
- Spec v0.2 class-N words compile in the parser to `quantity`/`time` argument
  nodes from lexicon metadata (`numeric_value`, `unit`, `time_kind`,
  `time_value`); they are valid arguments wherever an unmarked/marked NP is
  licensed but never appear as lexeme references. The checker validates them
  through the AST schema, accepts them in role slots, and includes
  `(kind, value, [upper], unit)` in contradiction signatures and solver
  argument constants. They are exported as ordinary argument terms.
- Tagged heads, references, and `time`/`quantity` signatures follow the same
  identity rules across checker contradiction checks and solver exports
  (documented in spec §6.4–6.5 and `tests/test_logic.py`).

### 3. References, tags, and anaphora

- First- and second-person pronouns must resolve as `deictic` with the matching
  `person`, as a bound `tag` (`resolution.kind == "tag"` whose tag is bound),
  or as `unresolved` with `explicit: true`. Any other resolution (including
  `antecedent` on a first/second-person pronoun, or `unresolved` with
  `explicit: false`) fails with `invalid_deictic_resolution`. At surface level,
  `re{deictic}` is accepted by the parser only on first/second-person pronouns
  and `re{unresolved}` on any pronoun; attaching `re{deictic}` to other pronouns
  is a `ParseError`, not a silent rewrite.
- Pre-resolved `antecedent` resolutions on third-person, reflexive, and
  reciprocal pronouns are validated by the same pronoun constraints as
  auto-resolved references (target existence and referent kind are also checked
  structurally):
  - Reflexive `zaluso` resolves to (and an explicit `antecedent` target must be)
    the current event's subject-role argument node id, which must itself be a
    valid referent target and not the reflexive node itself; otherwise
    `dangling_reference` (auto-resolution) or `invalid_antecedent_target`
    (explicit target).
  - Reciprocal `ziruso` requires a plural, referential event subject-role
    argument (plural entity/reference or a multi-member conjunction group; a
    disjunction group is not plural) and resolves to (or must explicitly target)
    that argument; otherwise `invalid_reciprocal_antecedent` (or
    `dangling_reference` when a plural subject is not a referential target).
  - Third-person explicit `antecedent` targets must be number-compatible with
    the reference's `number`; mismatch fails with `invalid_antecedent_target`.
- Untagged third-person `taviso` resolves only when exactly one distinct
  document-tagged binding from an earlier clause is accessible and
  number-compatible. Zero candidates are dangling; multiple candidates
  (distinct tag bindings, even on identically spelled names) are ambiguous.
  Tags are document-scoped: forward tag references are allowed when a tagged
  head mention exists elsewhere in the document.
- `re{tag}` references (`source.kind == "tag"`) require `resolution` of
  `{"kind": "tag", "tag": <same tag>}` and a document-scoped binding produced
  by a tagged head mention (`entity`, `name`, or `literal` with `tag`).
  Pronoun resolutions with `kind: "tag"` likewise require a bound tag.
- Tag agreement (`tag_conflict`, per spec §4.4):
  - `literal` + `literal`: `text` must match;
  - `literal` + `name` or `literal` + `entity`: incompatible mention kinds
    (always `tag_conflict`);
  - `name` + `name`: `original` must be equal; `script`, `entity_type`,
    `gender`, and `transliteration.scheme` must not disagree when both are
    concrete (non-`"unspec"`);
  - `entity` + `entity`: `head` root/derivations must match; `number`,
    `countability`, and `gender` must not disagree when concrete;
  - `name` + `entity`: `gender` must not disagree when concrete;
  - `definiteness` and `quantifier` are mention-level properties and may
    differ on coreferential mentions; modifiers are not compared;
  - `"unspec"` never conflicts with a concrete value, and conflict
    deduplication is order-insensitive.
- A `kaveso` interrogative reference is a question variable: it must use an
  `unresolved` resolution (`invalid_interrogative_resolution` otherwise), is
  allowed only in a `content_question`, and a `content_question` must contain
  exactly one `kaveso`. On success the checker writes
  `{"kind": "unresolved", "explicit": true}` into `resolved_ast` as a
  deliberate checker-recognized marker (input AST is unchanged), keeping
  `resolved_ast` free of `unresolved(explicit: false)` per spec §6.1. The
  parser additionally enforces that `kaveso` directly heads a single
  role-marked phrase (not inside an NP group, unmarked slot, or tagged with a
  document tag).
- Clusivity is licensed only on first-person plural references (at surface
  level, non-`unspec` `li`/`lu` only on `mirasoni`; explicit `le` canonicalizes
  to `unspec`).

### 4. Scope and polarity

- `operator_scope` contents must be consistent with clause fields:
  - `"negation"` appears exactly when `polarity` is `"negative"`;
  - `"modality"` appears exactly when `modality` is not `"unspec"`.
- The outer-to-inner order of `"negation"` and `"modality"` is semantic and is
  preserved (`ne mo ...` vs `mo ne ...`).
- Quantifier scope is deterministic and surface-independent: core `subject_role`
  > core `object_role` > remaining roles in canonical `ROLE_NAMES` order, which
  the lexicon loader enforces on every frame's `role_rank` (§4.4). Licensed
  surface reorderings compile to the same role-keyed AST before checking.

### 5. Document-local contradictions

Contradiction checking is bounded and conservative:

- Only **asserted** clauses are checked: top-level assertion sentences and
  members of asserted conjunctions. Questions, commands, and disjunction
  members are not treated as asserted facts.
- Event signatures include predicate root/derivations, all frame roles and
  their canonical argument signatures, tense, and aspect. Surface order,
  evidentiality, and politeness do not affect truth-conditional identity.
- Reference arguments resolved via `antecedent` or `tag` to an existing node
  are **unwrapped** to the target's argument signature (matching solver-export
  term identity), so `P(re{b1})` and `P(ja lubiso re{b1})` have the same
  signature and `P` vs `ne P` is detected. Chains are followed iteratively
  (no recursion limit on long reference chains) and top-level reference
  signatures are memoized per check run.
- Tagged head mentions (`entity`, `name`, `literal` with `tag`) have
  tag-based argument identity `("tag", tag)`, matching the solver-export term
  key: all mentions sharing a tag share one signature regardless of
  mention-level `definiteness`/`quantifier`/modifier differences, while
  distinct tags remain distinct even when their descriptions are identical.
  Untagged entity/name/literal mentions use their descriptive argument
  signature.
- Explicitly unresolved references (`resolution.kind == "unresolved"`) and
  distinct `vesaso` (`unspec` with `category != "role"`) nodes have **per-node
  identity**: two separate unspecified entities are not assumed to be the
  same individual, so `vesaso P` and `ne vesaso P` are NOT flagged as a
  contradiction. Absent optional role slots (`category: "role"`) share a
  placeholder signature for their role (the role label is part of the event's
  `roles` key), so omitting an optional role does not mask a real `P` vs `ne P`
  contradiction. Description-identical untagged `entity` mentions retain the
  same bounded descriptive signature.
- A contradiction is reported when two asserted clauses have the same event
  signature and complementary operator formulas under classical negation and
  modal duality (`not possible X` = `necessary not X`), or when both assert
  `necessary P` and `necessary not-P` under the bounded serial modal reading.
  Direct pairs such as `X` vs `ne X`, `mo X` vs `ne mo X`, and
  `po X` vs `mo ne X` are rejected; consistent pairs such as `ne mo X` vs
  `po ne X` normalize to the same formula and pass.
- Same-tag concrete attribute conflicts are reported as `tag_conflict` with
  the agreement rules in §3 above.

### 6. `unspec` preservation

- The input AST is never mutated. On success, only reference `resolution`
  objects change in `resolved_ast` (auto-resolved `antecedent` targets and the
  `kaveso` `explicit: true` marker); every `"unspec"` scalar value and every
  `unspec` node remain completely unchanged.
- Missing or `null` fields required by the schema fail as `ast_schema`; they
  are never defaulted.
- Explicit `unspec` suffixes/particles remain canonicalized to the same AST as
  unmarked forms (including `no` for modality, which adds nothing to
  `operator_scope`, and `le` for clusivity), and the checker reports explicit
  `unspec` paths via `unspec_paths` for downstream envelope/translation
  reporting.

## Diagnostic codes

| Area | Codes |
| :--- | :--- |
| Schema / document | `ast_schema`, `empty_document`, `lexicon_version_mismatch`, `duplicate_node_id` |
| Canonical structure | `noncanonical_modifiers`, `noncanonical_group`, `invalid_clause_group_member`, `invalid_np_group_member`, `invalid_role_node` |
| Lexemes / valency | `unknown_root`, `unknown_predicate_root`, `missing_predicate_frame`, `lexeme_class_mismatch`, `lexeme_gloss_mismatch`, `invalid_lexeme`, `invalid_lexeme_derivation`, `invalid_entity_head`, `invalid_clusivity`, `role_not_permitted`, `missing_required_role`, `missing_declared_role`, `required_role_unspec_role`, `invalid_unspec_role_category`, `manner_argument_not_adjunct`, `adjunct_in_non_manner_role` |
| References / tags | `dangling_reference`, `ambiguous_reference`, `missing_tag_binding`, `invalid_tag_resolution`, `invalid_deictic_resolution`, `invalid_interrogative_resolution`, `invalid_reciprocal_antecedent`, `cyclic_reference`, `dangling_antecedent_target`, `invalid_antecedent_target`, `interrogative_outside_content_question`, `content_question_missing_interrogative`, `content_question_multiple_interrogatives` |
| Scope / contradictions | `scope_polarity_mismatch`, `scope_modality_mismatch`, `contradiction`, `tag_conflict` |
| Graph / targets | `dangling_time_anchor`, `invalid_time_anchor_kind`, `dangling_discourse_relation`, `invalid_discourse_relation`, `invalid_assumption_scope` |

## Optional solver export

Solver export is **opt-in** and never invoked implicitly by the parser or
checker. By default each exporter runs the bounded checker first and raises
`LogicError` unless the document is clean. Passing `check=False` runs schema
validation only (raising `LogicError` on schema failure) and still requires
resolvable predicate frames (`SolverExportError` otherwise). Export functions
never leak raw `RecursionError` on deep ASTs; nesting/copy/schema limits raise
`LogicError` or `SolverExportError`.

```python
from interlingua import export_prolog, export_smtlib, solve_with_z3

ast = Parser().parse("ne mo zo Ana kasatope ju lubiso.")
smt2 = export_smtlib(ast)       # SMT-LIB 2 (QF_UF) script
plog = export_prolog(ast)       # deterministic Prolog facts
```

### SMT-LIB 2 (`export_smtlib`)

- Emits a deterministic `QF_UF` script with an uninterpreted `Arg` sort.
- Declares one uninterpreted Boolean predicate per distinct predicate lexeme
  `(root, derivations)` with arity equal to the frame's canonical `role_rank`.
  Symbols longer than 48 characters receive a SHA-256 digest suffix so
  truncation cannot collide distinct predicates.
- Emits `Arg` constants keyed by canonical semantic argument identity:
  - Tagged mentions and references resolving to them share a constant.
  - Distinct `vesaso` mentions (`unspec` with `category != "role"`) and distinct
    unresolved references receive **distinct** constants (they are not forced
    to corefer).
  - Absent optional `category: "role"` `unspec` slots share an explicit
    `arg_unspec_role_...` constant per category/detail, never defaulted.
- Declares `possible : Bool -> Bool` and `necessary : Bool -> Bool` and wraps
  asserted formulas according to `operator_scope` (outer-to-inner).
- Asserts only asserted clauses (top-level assertions and asserted
  conjunctions):
  - A **conjunction** asserts all of its asserted members even when a sibling
    question or command is omitted (`P za su Q` asserts `P`).
  - A **disjunction** containing a non-asserted member is skipped entirely so
    disjunctive truth conditions are not changed.
  - Every skipped top-level sentence item emits `; skipped non-asserted
    sentence item <index>` (or `% skipped ...` in Prolog). Questions and
    commands still have their predicates/constants declared.
- Ends with `(check-sat)`. Optional `extra_assertions` (an iterable of non-empty
  SMT-LIB expression strings, not a bare string) are each wrapped in
  `(assert ...)` and placed immediately before `(check-sat)` so domain axioms
  share all predicate and constant declarations. Passing an invalid
  `extra_assertions` shape raises `SolverExportError` (even without Z3).
- Header metadata (`ast_version`, `lexicon_version`) is JSON-escaped on a single
  ASCII line so strings containing newlines or control characters cannot break
  out of `;` or `%` comments, even under `check=False`.
- `solve_with_z3(ast, *, lexicon=None, check=True, extra_assertions=())` loads the
  exported script into Z3 (if `z3-solver` is installed via
  `pip install -e '.[solvers]'`; otherwise raises `SolverUnavailableError`)
  and returns `"sat"`, `"unsat"`, or `"unknown"`. Z3 parsing/checking failures
  (such as malformed `extra_assertions` syntax) raise `SolverExportError`.

### Prolog (`export_prolog`)

- Emits deterministic facts:
  - `arg(Symbol, Description).` (`Description` is a double-quoted JSON-encoded
    description string of the argument key; verified parseable by SWI-Prolog
    `read_term/2`. Note that double-quoted text is a SWI-Prolog `string` object
    rather than an ISO Prolog character-code list; portable callers that need
    ISO `chars` should convert or use an engine/flag that yields code lists.)
  - `predicate(PredicateSymbol, [Role, ...]).`
  - `event(EventId, PredicateSymbol, [Role-Arg, ...], Tense, Aspect).`
  - `asserted(ClauseId, Formula).` (`ClauseId` is the top-level sentence or
    group item id; skipped items emit a `%` comment instead.)
- Formulas use `event/2`, `not/1`, `possible/1`, `necessary/1`, and `and/1` /
  `or/1` over lists (`and` and `or` here are list-based term functors per spec
  §6.5, not ISO Prolog operators). `unspec` is emitted as an explicit atom.
- Optional `extra_clauses` (an iterable of non-empty Prolog clause strings, not
  a bare string) are appended after the generated facts. Passing an invalid
  `extra_clauses` shape raises `SolverExportError` (even without SWI-Prolog).
  `possible/1` and `necessary/1` are uninterpreted term functors by default;
  domain clauses can supply modal axioms or additional `prove/1` cases.

A minimal reference proof interpreter for the exported formula terms (SWI-
Prolog built-ins `member/2` and `forall/2`; `possible/1` and `necessary/1`
remain opaque unless domain clauses are supplied via `extra_clauses`):

```prolog
prove(event(Predicate, Roles)) :-
    event(_, Predicate, Roles, _, _).
prove(not(Formula)) :-
    \+ prove(Formula).
prove(and(Formulas)) :-
    forall(member(Formula, Formulas), prove(Formula)).
prove(or(Formulas)) :-
    member(Formula, Formulas),
    prove(Formula).
% possible/1 and necessary/1 are uninterpreted by default; add domain rules:
% prove(necessary(Formula)) :- prove(Formula).
```

This snippet is a bounded illustration, not a classical theorem prover:
negation is Prolog negation-as-failure and modal operators require explicit
domain rules. Query `asserted(Id, Formula), prove(Formula)` to evaluate an
exported fact, or supply consistency checks via `extra_assertions` /
`extra_clauses`.

### Bounded export limitations

Exports are a bridge for external domain rules, not a complete translation of
natural-language semantics:

- `possible` and `necessary` are **unconstrained uninterpreted functions**
  `(Bool) -> Bool`, not modal operators with built-in axioms. Consequently,
  modal-duality contradictions such as `□P` + `¬◇P` or `□P` + `□¬P` are
  **satisfiable in SMT** unless callers supply modal axioms (for example a
  ground axiom-T instance `(=> (necessary P) P)` via `extra_assertions`).
- With default `check=True` and no `extra_assertions`, every document exported
  by `solve_with_z3` is already checker-consistent and evaluates to `"sat"`;
  `unsat` results arise when domain `extra_assertions` constrain the exported
  predicates/constants (or with `check=False` on raw formulas).
- Quantifier scoping remains deterministic by AST/frame `role_rank` but is not
  compiled into quantified SMT formulas; NP groups, features, and metadata are
  preserved in exported argument keys/comments rather than expanded into
  axioms, and untagged entities with identical descriptions/features share an
  argument term key. External rules and results must remain annotated
  separately from the core AST.
