# Logic Checking and Solver Export

Status: Phase 3 complete (2026-12-23). This document describes the bounded
logic checker in `src/interlingua/logic.py` and the opt-in external solver
adapters in `src/interlingua/solvers.py`. The normative language rules remain
in [`docs/spec/v0.1/spec.md`](spec/v0.1/spec.md) (§6.4–6.5); this document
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
  resolutions filled in as `{"kind": "antecedent", "target": "<node-id>"}`;
  `None` on failure;
- `resolved_references`: mapping from reference node id to final resolution;
- `unspec_paths`: JSON paths of explicit `"unspec"` scalar values and
  `unspec` nodes found in the document (for surfacing explicit underspecification
  to later envelope/translation layers).

Schema failures are reported as a single `ast_schema` diagnostic. The checker
never fills in defaults or rewrites `"unspec"` to a concrete value.

## Checks

### 1. Canonical AST and structural integrity

- The document validates against `docs/spec/v0.1/ast.schema.json`.
- All node ids (including discourse relations and assumptions) are unique and
  match the schema id pattern.
- Modifier arrays are deduplicated and sorted lexicographically by
  `(root, derivations)`.
- Adjacent groups with the same operator are flattened (n-ary canonical
  groups); top-level coordination groups only clauses, and NP groups only
  argument nodes.
- Antecedent targets, time anchors, discourse-relation `source`/`target`
  sentence units, and assumption `scope` sentence ids exist and point to
  nodes of the right kind.
- `lexicon_version` agrees with the checker lexicon (or is `"unspec"`).
- Reference resolution graphs contain no cycles.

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
- Lexicon validation also checks that predicate roots have frames, so a
  content `P` root without a frame fails with `missing_predicate_frame`.

### 3. References, tags, and anaphora

- First- and second-person pronouns are deictic to speaker/addressee; an
  explicit `re{unresolved}` marker is recognized as an explicit-`unspec`
  outcome rather than an error. `re{deictic}` is accepted on first/second
  person pronouns.
- Reflexive `zaluso` resolves to the event's subject-role argument when that
  argument is not an `unspec` slot; otherwise it is dangling.
- Reciprocal `ziruso` requires a plural event subject-role argument (plural
  entity/reference or a multi-member group) and resolves to it; otherwise it
  fails with `invalid_reciprocal_antecedent`.
- Untagged third-person `taviso` resolves only when exactly one distinct
  document-tagged entity from an earlier clause is accessible and
  number-compatible. Zero candidates are dangling; multiple candidates are
  ambiguous. Tags are document-scoped: forward tag references are allowed
  when a tagged head mention exists elsewhere in the document.
- `re{tag}` references require a document-scoped binding produced by a head
  mention (`entity`, `name`, or `literal` with `tag`). Later mentions with the
  same tag are coreferential mentions, not new bindings; their concrete
  attributes must agree (`tag_conflict` otherwise). `unspec` attributes are
  compatible with any concrete value.
- A `kaveso` interrogative reference is a question variable: it may use an
  unresolved resolution, is allowed only in a `content_question`, and a
  content question must contain exactly one `kaveso`.
- Clusivity is licensed only on first-person plural references.

### 4. Scope and polarity

- `operator_scope` contents must be consistent with clause fields:
  - `"negation"` appears exactly when `polarity` is `"negative"`;
  - `"modality"` appears exactly when `modality` is not `"unspec"`.
- The outer-to-inner order of `"negation"` and `"modality"` is semantic and is
  preserved (`ne mo ...` vs `mo ne ...`).
- Quantifier scope is deterministic and surface-independent: core subject >
  core object > obliques in the frame's canonical role rank. Licensed surface
  reorderings compile to the same role-keyed AST before checking.

### 5. Document-local contradictions

Contradiction checking is bounded and conservative:

- Only **asserted** clauses are checked: top-level assertion sentences and
  members of asserted conjunctions. Questions, commands, and disjunction
  members are not treated as asserted facts.
- Event signatures include predicate root/derivations, all frame roles and
  their canonical argument signatures, tense, and aspect. Surface order,
  evidentiality, and politeness do not affect truth-conditional identity.
- A contradiction is reported when two asserted clauses have the same event
  signature and complementary operator formulas under classical negation and
  modal duality (`not possible X` = `necessary not X`), or when both assert
  `necessary P` and `necessary not-P` under the bounded serial modal reading.
  Direct pairs such as `X` vs `ne X`, `mo X` vs `ne mo X`, and
  `po X` vs `mo ne X` are rejected; consistent pairs such as `ne mo X` vs
  `po ne X` normalize to the same formula and pass.
- Same-tag mention conflicts are detected for concrete attribute disagreements
  (name `original`/`script`/`entity_type`/`gender`/transliteration scheme,
  literal text, entity head/features such as number/countability/gender, and
  cross-kind gender). Mention-level definiteness/quantifier changes and
  additive modifiers are not treated as contradictions; `unspec` never
  contradicts a concrete value.

### 6. `unspec` preservation

- The input AST is never mutated. On success, only auto-resolved reference
  resolutions change in `resolved_ast`; all other fields, including every
  `"unspec"` value and `unspec` node, remain byte-for-byte equivalent.
- Missing or `null` fields required by the schema fail as `ast_schema`; they
  are never defaulted.
- Explicit `unspec` suffixes/particles remain canonicalized to the same AST as
  unmarked forms, and the checker reports explicit `unspec` paths via
  `unspec_paths` for downstream envelope/translation reporting.

## Diagnostic codes

| Area | Codes |
| :--- | :--- |
| Schema / document | `ast_schema`, `empty_document`, `lexicon_version_mismatch`, `duplicate_node_id` |
| Canonical structure | `noncanonical_modifiers`, `noncanonical_group`, `invalid_clause_group_member`, `invalid_np_group_member`, `invalid_role_node` |
| Lexemes / valency | `unknown_root`, `unknown_predicate_root`, `missing_predicate_frame`, `lexeme_class_mismatch`, `lexeme_gloss_mismatch`, `invalid_lexeme`, `invalid_lexeme_derivation`, `invalid_entity_head`, `invalid_clusivity`, `role_not_permitted`, `missing_required_role`, `missing_declared_role`, `required_role_unspec_role`, `invalid_unspec_role_category`, `manner_argument_not_adjunct`, `adjunct_in_non_manner_role` |
| References / tags | `dangling_reference`, `ambiguous_reference`, `missing_tag_binding`, `invalid_tag_resolution`, `invalid_deictic_resolution`, `invalid_interrogative_resolution`, `invalid_reciprocal_antecedent`, `cyclic_reference`, `dangling_antecedent_target`, `invalid_antecedent_target`, `interrogative_outside_content_question`, `content_question_missing_interrogative`, `content_question_multiple_interrogatives` |
| Scope / contradictions | `scope_polarity_mismatch`, `scope_modality_mismatch`, `contradiction`, `tag_conflict` |
| Graph / targets | `dangling_time_anchor`, `dangling_discourse_relation`, `invalid_discourse_relation`, `invalid_assumption_scope` |

## Optional solver export

Solver export is **opt-in** and never invoked implicitly by the parser or
checker. By default each exporter runs the bounded checker first and raises
`LogicError` unless the document is clean. Passing `check=False` runs schema
validation only and still requires resolvable predicate frames.

```python
from interlingua import export_prolog, export_smtlib, solve_with_z3

ast = Parser().parse("ne mo zo Ana kasatope ju lubiso.")
smt2 = export_smtlib(ast)       # SMT-LIB 2 (QF_UF) script
plog = export_prolog(ast)       # deterministic Prolog facts
```

### SMT-LIB 2 (`export_smtlib`)

- Emits a deterministic `QF_UF` script with an uninterpreted `Arg` sort.
- Declares one uninterpreted Boolean predicate per distinct predicate lexeme
  `(root, derivations)` with arity equal to the frame's canonical role rank.
- Emits `Arg` constants keyed by canonical semantic argument identity (tagged
  mentions and resolved references share a constant).
- Declares `possible : Bool -> Bool` and `necessary : Bool -> Bool` and wraps
  asserted formulas according to `operator_scope`.
- Asserts only asserted clauses (top-level assertions and conjunctions;
  disjunctions containing non-assertions are skipped with a comment).
  Questions/commands are declared in comments/constants but not asserted.
- Ends with `(check-sat)`. `unspec` values and `unspec` role nodes remain
  explicit (never defaulted).
- `solve_with_z3(ast)` is an optional convenience adapter that loads the
  export into Z3 if the optional `z3-solver` package is installed
  (`pip install -e '.[solvers]'`); otherwise it raises
  `SolverUnavailableError`.

### Prolog (`export_prolog`)

- Emits deterministic facts:
  - `arg(Symbol, Description).`
  - `predicate(PredicateSymbol, [Role, ...]).`
  - `event(EventId, PredicateSymbol, [Role-Arg, ...], Tense, Aspect).`
  - `asserted(ClauseId, Formula).`
- Formulas use `event/2`, `not/1`, `possible/1`, `necessary/1`, and `and/1` /
  `or/1` over lists. `unspec` is emitted as an explicit atom.

### Bounded export limitations

Exports are a bridge for external domain rules, not a complete translation of
natural-language semantics. Quantifier scoping remains deterministic by the
AST/frame rank but is not compiled into quantified SMT formulas; groups,
features, and metadata are preserved in exported terms/comments rather than
expanded into axioms. External rules and results must remain annotated
separately from the core AST.
