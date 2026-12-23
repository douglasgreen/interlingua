# Tree-sitter grammar (scheduled)

The authoritative grammar for parsing and conformance remains the Lark LALR(1)
grammar at `../interlingua.lark`. A Tree-sitter grammar for editor tooling
(syntax highlighting, structural selection, incremental parsing) is scheduled
as a Phase 5 tooling deliverable after the Markdown document wrapper is in
place.

Planned scope:

- mirror the v0.2 surface grammar (`grammar/interlingua.lark`), including
  class-N quantity/time phrases and role-marked reorderings;
- highlight structural tokens (names, literals, reference tags, sentence
  punctuation) with the Phase 1 lexer/structures boundaries;
- keep semantic valency, canonicalization, and `unspec`/checker rules in the
  Python reference implementation rather than duplicating them in Tree-sitter;
- add editor queries and parse tests against the conformance fixtures.
