# Interlingua Specification (working name)

Internal, versioned language specification. The working name is a placeholder and must be
renamed before public release; see `../plan.md` §10.1 and `../naming.md`.

## Versions

| Version | Status | Date | Contents |
| :--- | :--- | :--- | :--- |
| [v0.1](v0.1/spec.md) | Current; Phases 0–3 implemented | 2026-12-23 | Phonology/orthography, morphology, canonical SVO syntax and role marking, `unspec` policy, names/literals, document-layer outline, [AST schema v0](v0.1/ast.schema.json) + [example AST](v0.1/example.ast.json), and bounded logic-checker/solver-export contract (§6.4–6.5, [logic notes](../logic.md)). |

Versioning policy:

- Specification versions use `MAJOR.MINOR`; the current internal release is `v0.1`.
- AST schema revisions are recorded by `ast_version` in the AST document and `$id` in the schema
  (currently `0.1`).
- Lexicon versions are independent (`v0.1`, `v0.2`, …) and recorded in AST/envelope metadata.
- Breaking normative changes increment `MAJOR`; compatible clarifications and additions increment
  `MINOR`.

## Validation

The AST schema is JSON Schema draft 2020-12 (`docs/spec/v0.1/ast.schema.json`).
`docs/spec/v0.1/example.ast.json` is the canonical example for
`zo Ana kasatope ju lubiso.`

## Open items outside v0.1

- Core lexicon (Phase 4) and content-root predicate frames.
- Document-envelope JSON Schema and YAML mapping (Phase 5).
- Embedded subclauses, solver export formats, and any grammar extensions identified in
  Phase 2/3 conformance work.
- Final project name and public identifier rename (Phase 7 release gate).
