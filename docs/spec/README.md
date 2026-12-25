# Interlingua Specification (working name)

Internal, versioned language specification. The working name is a placeholder and must be
renamed before public release; see `../plan.md` §10.1 and `../naming.md`.

## Versions

| Version | Status | Date | Contents |
| :--- | :--- | :--- | :--- |
| [v0.1](v0.1/spec.md) | Archived (Phases 0–3 baseline) | 2026-12-23 | Phonology/orthography, morphology, canonical SVO syntax and role marking, `unspec` policy, names/literals, document-layer outline, [AST schema v0.1](v0.1/ast.schema.json) + [example AST](v0.1/example.ast.json), and bounded logic-checker/solver-export contract (§6.4–6.5, [logic notes](../logic.md)). |
| [v0.2](v0.2/spec.md) | Current; Phases 0–4 implemented, Phase 5 baseline envelope schema added | 2026-12-24 | All v0.1 content plus the normative v1.0 core lexicon (700 content + 7 grammatical roots), versioned namespace registry rules (§8.1), class-N number/unit/time syntax and compilation (§4.8), explicit embedded-clause scope decision (§4.9), [AST schema v0.2](v0.2/ast.schema.json) + [example AST](v0.2/example.ast.json), Phase 4 reports under [`docs/reports/v1.0/`](../reports/v1.0/), and the Phase 5 baseline document-envelope schema [envelope.schema.json](v0.2/envelope.schema.json). |

Versioning policy:

- Specification versions use `MAJOR.MINOR`; the current internal release is `v0.2`.
- AST schema revisions are recorded by `ast_version` in the AST document and `$id` in the schema
  (currently `0.2`).
- Lexicon versions are independent (`v0.1`, `v1.0`, …) and recorded in AST/envelope metadata;
  namespaces are registered in `data/lexicon/registry.json`.
- Breaking normative changes increment `MAJOR`; compatible clarifications and additions increment
  `MINOR`.

## Validation

The AST schema is JSON Schema draft 2020-12 (`docs/spec/v0.2/ast.schema.json`).
`docs/spec/v0.2/example.ast.json` is the canonical example for
`zo Ana kasatope ju lubiso.` parsed with `document_id="spec-example-1"` and the v1.0 core
lexicon. The reference implementation validates against it with the stdlib-only
draft 2020-12 subset validator in `src/interlingua/ast.py` (`validate_ast`);
`validate_json_schema` exposes the same validator for lexicon data against the
schemas in `data/lexicon/schema/`.

## Open items outside v0.2

- Extended-tier root inventory, future domain namespaces, and form expansion after the v1.0 core
  (Phase 4 core is complete; the `extended` namespace slug is reserved).
- Optional YAML mapping for the document envelope (JSON schema in `v0.2/envelope.schema.json`;
  YAML support uses the optional `PyYAML` extra; Phase 5).
- Embedded subclauses in the surface grammar (`proposition` remains an AST/tooling node in v0.2;
  see §4.9 out-of-scope decision).
- Range/approximate quantities and calendar-date surface forms (envelope/tooling constructs in
  v0.2; possible future grammar revision).
- Tree-sitter editor grammar and Markdown document wrapper (Phase 5/tooling).
- Final project name and public identifier rename (Phase 9 release gate).
