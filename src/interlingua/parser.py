"""Deterministic Lark parser and canonical AST compiler for Interlingua.

The parser combines the Phase 1 context-aware tokenizer and morphology engine
with the token-level Lark grammar in ``grammar/interlingua.lark``. It accepts
canonical SVO clauses and every licensed reordering, then compiles the syntax
tree to the canonical semantic AST defined by spec v0.2 §6.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping

from lark import Lark, Token as LarkToken, Tree
from lark.exceptions import LarkError, UnexpectedInput
from lark.lexer import Lexer

from .ast import AST_VERSION, LANG_VERSION, validate_ast
from .errors import (
    ASTValidationError,
    CompilationError,
    MorphologyError,
    ParseError,
    StructuralError,
    TokenizeError,
)
from .lexer import Token, TokenKind, tokenize
from .lexicon import Lexicon, ParticleEntry
from .morphology import MorphAnalysis, MorphologyEngine
from .structures import (
    FOOTNOTE_SLUG_RE,
    NameMapping,
    parse_entity_table,
    parse_name_footnote_definitions,
    resolve_name,
)

_PACKAGED_GRAMMAR_PATH = (
    Path(__file__).resolve().parent / "data" / "grammar" / "interlingua.lark"
)
GRAMMAR_PATH = (
    _PACKAGED_GRAMMAR_PATH
    if _PACKAGED_GRAMMAR_PATH.is_file()
    else Path(__file__).resolve().parents[2] / "grammar" / "interlingua.lark"
)

_EMPTY_FEATURES = {
    "number": "unspec",
    "definiteness": "unspec",
    "countability": "unspec",
    "clusivity": "unspec",
    "quantifier": "unspec",
    "gender": "unspec",
}

_RESERVED_REF_TAGS = frozenset({"deictic", "unresolved"})
_PRONOUN_KINDS = {
    "mira": "first",
    "selu": "second",
    "tavi": "third",
    "zalu": "reflexive",
    "ziru": "reciprocal",
    "kave": "interrogative",
}
_ID_PREFIXES = {
    "sentence": "s",
    "event": "e",
    "entity": "ent",
    "name": "n",
    "literal": "lit",
    "reference": "ref",
    "time": "t",
    "quantity": "q",
    "group": "g",
    "unspec": "u",
    "proposition": "p",
}


@lru_cache(maxsize=1)
def _load_lark() -> Lark:
    try:
        grammar_text = GRAMMAR_PATH.read_text(encoding="utf-8")
    except OSError as exc:  # pragma: no cover - packaging failure
        raise ParseError(f"cannot read grammar file {GRAMMAR_PATH}: {exc}") from exc
    try:
        return Lark(
            grammar_text,
            parser="lalr",
            lexer=_TokenStreamLexer,
            start="start",
        )
    except LarkError as exc:  # pragma: no cover - grammar configuration error
        raise ParseError(f"cannot load Lark grammar: {exc}") from exc


class _TokenStreamLexer(Lexer):
    """Feed Phase 1/classifier tokens into Lark as a token-type stream."""

    def __init__(self, lexer_conf: Any) -> None:
        self._lexer_conf = lexer_conf

    def lex(self, data: Any):  # type: ignore[override]
        if not isinstance(data, list):
            raise ParseError("parser expects a pre-tokenized input stream")
        for index, item in enumerate(data):
            if not isinstance(item, _GrammarToken):
                raise ParseError("invalid token stream item")
            yield LarkToken(
                item.grammar_type,
                str(index),
                start_pos=item.start_pos,
                end_pos=item.end_pos,
                line=item.line,
                column=item.column,
                end_line=item.end_line,
                end_column=item.end_column,
            )


@dataclass(frozen=True)
class _GrammarToken:
    source: Token
    grammar_type: str
    particle: ParticleEntry | None = None
    analysis: MorphAnalysis | None = None
    start_pos: int = 0
    end_pos: int = 0
    line: int = 1
    column: int = 1
    end_line: int = 1
    end_column: int = 1


@dataclass(frozen=True)
class _NPResult:
    node: dict[str, Any]
    interrogative: bool = False
    adjunct: bool = False


@dataclass(frozen=True)
class _MarkedPhrase:
    role_value: str
    result: _NPResult


class _Compiler:
    def __init__(self, parser: "Parser", records: list[_GrammarToken]) -> None:
        self.parser = parser
        self.records = records

    # ------------------------------------------------------------------
    # Tree helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _data(tree: Tree | LarkToken) -> str:
        return str(tree.data) if isinstance(tree, Tree) else ""

    def _record(self, token: LarkToken) -> _GrammarToken:
        try:
            index = int(token.value)
            return self.records[index]
        except (TypeError, ValueError, IndexError) as exc:
            raise CompilationError("invalid parser token reference") from exc

    @staticmethod
    def _single_tree(tree: Tree) -> Tree:
        trees = [child for child in tree.children if isinstance(child, Tree)]
        if len(trees) != 1:
            raise CompilationError(f"unexpected syntax tree shape at {tree.data!r}")
        return trees[0]

    @staticmethod
    def _single_token(tree: Tree) -> LarkToken:
        tokens = [child for child in tree.children if isinstance(child, LarkToken)]
        if len(tokens) != 1:
            raise CompilationError(f"unexpected syntax tree shape at {tree.data!r}")
        return tokens[0]

    # ------------------------------------------------------------------
    # Document / sentences / clauses
    # ------------------------------------------------------------------
    def compile_document(
        self, tree: Tree, *, document_id: str | None = None
    ) -> dict[str, Any]:
        document_tree = tree
        if self._data(document_tree) == "start":
            document_tree = self._single_tree(document_tree)
        if self._data(document_tree) != "document":
            raise CompilationError("syntax tree root is not a document")
        items = [
            self._compile_sentence_item(child)
            for child in document_tree.children
            if isinstance(child, Tree) and self._data(child) == "sentence_item"
        ]
        if not items:
            raise CompilationError("document contains no sentences")
        counters: dict[str, int] = {}
        sentences = [self._finalize(item, counters) for item in items]
        document: dict[str, Any] = {
            "ast_version": AST_VERSION,
            "lang_version": LANG_VERSION,
            "lexicon_version": self.parser.lexicon.version,
        }
        if document_id is not None:
            if not isinstance(document_id, str) or not document_id:
                raise CompilationError("document_id must be a non-empty string")
            document["document_id"] = document_id
        document["sentences"] = sentences
        document["discourse_relations"] = []
        document["assumptions"] = []
        return document

    def _compile_sentence_item(self, tree: Tree) -> dict[str, Any]:
        clause_expr = self._single_tree(tree)
        return self._compile_clause_expr(clause_expr)

    def _compile_clause_expr(self, tree: Tree) -> dict[str, Any]:
        if self._data(tree) != "clause_expr":
            raise CompilationError("expected clause expression")
        return self._compile_clause_or(self._single_tree(tree))

    def _compile_clause_or(self, tree: Tree) -> dict[str, Any]:
        atoms = [
            self._compile_clause_and(child)
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "clause_and"
        ]
        if not atoms:
            raise CompilationError("empty clause disjunction")
        if len(atoms) == 1:
            return atoms[0]
        return self._make_group("disjunction", atoms)

    def _compile_clause_and(self, tree: Tree) -> dict[str, Any]:
        atoms = [
            self._compile_clause_atom(child)
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "clause_atom"
        ]
        if not atoms:
            raise CompilationError("empty clause conjunction")
        if len(atoms) == 1:
            return atoms[0]
        return self._make_group("conjunction", atoms)

    def _compile_clause_atom(self, tree: Tree) -> dict[str, Any]:
        clause_trees = [
            child
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "clause"
        ]
        if clause_trees:
            return self._compile_clause(clause_trees[0])
        inner = [
            child
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "clause_expr"
        ]
        if not inner:
            raise CompilationError("empty parenthesized clause group")
        if not self._has_direct_connective(inner[0]):
            raise CompilationError("parentheses must enclose a clause coordination")
        return self._compile_clause_expr(inner[0])

    @classmethod
    def _has_direct_connective(cls, expr_tree: Tree) -> bool:
        """True when *expr_tree* contains a ``za``/``ze`` at its top level.

        Rejects both bare ``(A)`` and redundant wrappers ``((A za B))`` in O(1)
        without recursing into nested parentheses.
        """

        level_one = cls._single_tree(expr_tree)  # clause_or or np_or
        conjunction_trees = [
            child for child in level_one.children if isinstance(child, Tree)
        ]
        if len(conjunction_trees) > 1:
            return True
        return any(len(and_tree.children) > 1 for and_tree in conjunction_trees)

    def _compile_clause(self, tree: Tree) -> dict[str, Any]:
        operator_trees = [
            child
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "operator"
        ]
        cores = [
            child
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "core"
        ]
        if len(cores) != 1:
            raise CompilationError("clause must contain exactly one core")
        (
            clause_type,
            polarity,
            modality,
            evidentiality,
            politeness,
            operator_scope,
        ) = self._compile_operators(operator_trees)
        event = self._compile_core(cores[0], clause_type)
        return {
            "node_type": "sentence",
            "clause_type": clause_type,
            "polarity": polarity,
            "modality": modality,
            "evidentiality": evidentiality,
            "politeness": politeness,
            "operator_scope": operator_scope,
            "event": event,
        }

    def _compile_operators(
        self, operator_trees: list[Tree]
    ) -> tuple[str, str, str, str, str, list[str]]:
        clause_type = "assertion"
        polarity = "affirmative"
        modality = "unspec"
        evidentiality = "unspec"
        politeness = "unspec"
        scope: list[str] = []
        seen: set[str] = set()

        for operator_tree in operator_trees:
            category_tree = self._single_tree(operator_tree)
            category = self._data(category_tree)
            if category not in {
                "clause_type",
                "negation",
                "modality",
                "evidentiality",
                "politeness",
            }:
                raise CompilationError(f"unknown operator rule {category!r}")
            if category in seen:
                raise CompilationError(
                    f"operator category {category!r} may occur at most once per clause"
                )
            seen.add(category)
            token = self._single_token(category_tree)
            record = self._record(token)
            if record.particle is None:
                raise CompilationError(f"operator {category!r} is not a particle")
            value = record.particle.value

            if category == "clause_type":
                if value not in {"polar_question", "content_question", "command"}:
                    raise CompilationError(f"invalid clause type {value!r}")
                clause_type = value
            elif category == "negation":
                polarity = "negative"
                scope.append("negation")
            elif category == "modality":
                modality = value
                if value != "unspec":
                    scope.append("modality")
            elif category == "evidentiality":
                evidentiality = value
            elif category == "politeness":
                politeness = value

        return clause_type, polarity, modality, evidentiality, politeness, scope

    # ------------------------------------------------------------------
    # Core clause and roles
    # ------------------------------------------------------------------
    def _compile_core(self, tree: Tree, clause_type: str) -> dict[str, Any]:
        children = list(tree.children)
        predicate_trees = [
            child
            for child in children
            if isinstance(child, Tree) and self._data(child) == "predicate_word"
        ]
        if len(predicate_trees) != 1:
            raise CompilationError("core clause must contain exactly one predicate")
        predicate_tree = predicate_trees[0]
        predicate_index = children.index(predicate_tree)

        pre = children[:predicate_index]
        post = children[predicate_index + 1 :]

        subject_tree: Tree | None = None
        pre_marked: list[Tree] = []
        for child in pre:
            if not isinstance(child, Tree):
                continue
            data = self._data(child)
            if data == "marked_phrase":
                pre_marked.append(child)
            elif data == "unmarked_subject":
                if subject_tree is not None:
                    raise CompilationError("multiple unmarked subjects in clause")
                subject_tree = child
            else:
                raise CompilationError(f"unexpected core child {data!r} before predicate")

        object_tree: Tree | None = None
        post_marked: list[Tree] = []
        seen_post_marked = False
        for child in post:
            if not isinstance(child, Tree):
                continue
            data = self._data(child)
            if data == "marked_phrase":
                seen_post_marked = True
                post_marked.append(child)
            elif data == "unmarked_object":
                if object_tree is not None:
                    raise CompilationError("multiple unmarked objects in clause")
                if seen_post_marked:
                    raise CompilationError(
                        "unmarked object must precede postposed marked phrases"
                    )
                object_tree = child
            else:
                raise CompilationError(f"unexpected core child {data!r} after predicate")

        predicate_record = self._record(self._single_token(predicate_tree))
        if predicate_record.analysis is None:
            raise CompilationError("predicate is not a valid predicate word")
        predicate_analysis = predicate_record.analysis
        if predicate_analysis.word_class != "P":
            raise CompilationError("predicate slot requires predicate class P (-to)")
        root = predicate_analysis.root
        frame = root.predicate_frame
        if frame is None:
            raise CompilationError(
                f"predicate root {root.form!r} has no predicate frame in the lexicon"
            )

        realizations: list[tuple[str, dict[str, Any], bool]] = []
        marked_interrogatives = 0
        unmarked_interrogatives = 0

        if subject_tree is not None:
            np_tree = self._single_tree(subject_tree)
            result = self._compile_unmarked_np(np_tree)
            realizations.append((frame.subject_role, result.node, False))
            if result.interrogative:
                unmarked_interrogatives += 1

        if object_tree is not None:
            np_tree = self._single_tree(object_tree)
            result = self._compile_unmarked_np(np_tree)
            realizations.append((frame.object_role, result.node, False))
            if result.interrogative:
                unmarked_interrogatives += 1

        for marked_tree in [*pre_marked, *post_marked]:
            marked = self._compile_marked_phrase(marked_tree)
            role_value = marked.role_value
            if role_value == "subject":
                role = frame.subject_role
            elif role_value == "object":
                role = frame.object_role
            else:
                role = role_value
            if role not in frame.roles:
                raise CompilationError(
                    f"role {role!r} is not permitted by predicate root {root.form!r}"
                )
            if role == "manner":
                if not marked.result.adjunct:
                    raise CompilationError(
                        "manner role (zi) requires an adjunct word in class A (-ro)"
                    )
            elif marked.result.adjunct:
                raise CompilationError(
                    f"role {role!r} requires an unmarked NP, not an adjunct word"
                )
            realizations.append((role, marked.result.node, True))
            if marked.result.interrogative:
                marked_interrogatives += 1

        realized: dict[str, dict[str, Any]] = {}
        for role, node, _marked in realizations:
            if role in realized:
                raise CompilationError(
                    f"role {role!r} is realized more than once in clause"
                )
            realized[role] = node

        roles: dict[str, Any] = {}
        for role in frame.role_rank:
            if role in realized:
                roles[role] = realized[role]
            elif frame.roles.get(role) == "optional":
                roles[role] = {"node_type": "unspec", "category": "role"}
            else:
                raise CompilationError(
                    f"required role {role!r} is missing for predicate root {root.form!r}"
                )

        total_kaveso = _count_interrogative_references(roles)
        if clause_type != "content_question" and total_kaveso:
            raise CompilationError(
                "interrogative pronoun kaveso is permitted only in a si clause"
            )
        if clause_type == "content_question":
            if total_kaveso != 1:
                raise CompilationError(
                    "content question (si) requires exactly one kaveso argument"
                )
            if unmarked_interrogatives or marked_interrogatives != 1:
                raise CompilationError(
                    "content question kaveso must head a role-marked argument phrase"
                )

        return {
            "node_type": "event",
            "predicate": predicate_analysis.to_lexeme(),
            "roles": roles,
            "tense": predicate_analysis.tense,
            "aspect": predicate_analysis.aspect,
        }

    def _compile_marked_phrase(self, tree: Tree) -> _MarkedPhrase:
        role_trees = [
            child
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "role_marker"
        ]
        head_trees = [
            child
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "marked_head"
        ]
        if len(role_trees) != 1 or len(head_trees) != 1:
            raise CompilationError("malformed marked phrase")
        role_token = self._single_token(role_trees[0])
        role_record = self._record(role_token)
        if role_record.particle is None:
            raise CompilationError("role marker is not a particle")
        head = self._single_tree(head_trees[0])
        head_data = self._data(head)
        if head_data == "unmarked_np":
            result = self._compile_unmarked_np(head)
        elif head_data == "adjunct_word":
            result = self._compile_adjunct_word(head)
        else:
            raise CompilationError(f"unknown marked phrase head {head_data!r}")
        return _MarkedPhrase(role_value=role_record.particle.value, result=result)

    def _compile_adjunct_word(self, tree: Tree) -> _NPResult:
        token = self._single_token(tree)
        record = self._record(token)
        if record.analysis is None or record.analysis.word_class != "A":
            raise CompilationError("manner head must be an adjunct word in class A (-ro)")
        # AST schema v0.2 has no separate adjunct node type; preserve the lexeme
        # in an entity-shaped argument with all features unspecified.
        node = {
            "node_type": "entity",
            "head": record.analysis.to_lexeme(),
            "features": dict(_EMPTY_FEATURES),
            "modifiers": [],
        }
        return _NPResult(node=node, adjunct=True)

    # ------------------------------------------------------------------
    # Noun phrases
    # ------------------------------------------------------------------
    def _compile_unmarked_np(self, tree: Tree) -> _NPResult:
        if self._data(tree) != "unmarked_np":
            raise CompilationError(f"expected unmarked NP, found {self._data(tree)!r}")
        child = self._single_tree(tree)
        data = self._data(child)
        if data == "entity_np":
            return self._compile_entity_np(child)
        if data == "quantity_np":
            return self._compile_quantity_np(child)
        if data == "bare_np":
            return self._compile_bare_np(self._single_tree(child))
        raise CompilationError(f"unknown unmarked NP form {data!r}")

    @staticmethod
    def _feature_value(feature_tree: Tree, records: list[_GrammarToken]) -> str:
        token = _Compiler._single_token(feature_tree)
        try:
            record = records[int(token.value)]
        except (TypeError, ValueError, IndexError) as exc:
            raise CompilationError("invalid feature token reference") from exc
        if record.particle is None:
            raise CompilationError("NP prefix is not a particle")
        return record.particle.value

    def _compile_quantity_np(self, tree: Tree) -> _NPResult:
        """Compile a class-N quantity/time phrase (spec v0.2 §4.8)."""

        analyses: list[MorphAnalysis] = []
        for child in tree.children:
            if not isinstance(child, LarkToken) or child.type != "WORD_N":
                raise CompilationError("unexpected child in quantity phrase")
            record = self._record(child)
            if record.analysis is None:
                raise CompilationError("number/unit word is not a valid content word")
            analysis = record.analysis
            if analysis.word_class != "N":
                raise CompilationError("quantity phrase requires class N (-ko) words")
            if analysis.derivations:
                raise CompilationError("class N words cannot carry derivations")
            analyses.append(analysis)
        if len(analyses) not in {1, 2}:
            raise CompilationError(
                "quantity phrase must contain one or two class N words"
            )

        first = analyses[0].root
        if len(analyses) == 2:
            second = analyses[1].root
            if first.numeric_value is None:
                raise CompilationError(
                    "a two-word quantity/time phrase must begin with a number word"
                )
            if second.unit is None:
                raise CompilationError(
                    "the second word of a quantity/time phrase must be a unit word"
                )
            if second.time_kind == "duration":
                return _NPResult(
                    node={
                        "node_type": "time",
                        "kind": "duration",
                        "value": first.numeric_value,
                        "unit": second.unit,
                    }
                )
            return _NPResult(
                node={
                    "node_type": "quantity",
                    "kind": "exact",
                    "value": first.numeric_value,
                    "unit": second.unit,
                }
            )

        if first.numeric_value is not None:
            return _NPResult(
                node={
                    "node_type": "quantity",
                    "kind": "exact",
                    "value": first.numeric_value,
                    "unit": "unspec",
                }
            )
        if first.unit is not None:
            if first.time_kind == "duration":
                return _NPResult(
                    node={
                        "node_type": "time",
                        "kind": "duration",
                        "value": "unspec",
                        "unit": first.unit,
                    }
                )
            return _NPResult(
                node={
                    "node_type": "quantity",
                    "kind": "unspec",
                    "value": "unspec",
                    "unit": first.unit,
                }
            )
        if first.time_kind in {"absolute", "relative"} and first.time_value:
            return _NPResult(
                node={
                    "node_type": "time",
                    "kind": first.time_kind,
                    "value": first.time_value,
                }
            )
        if first.time_kind == "unspec":
            return _NPResult(
                node={"node_type": "time", "kind": "unspec", "value": "unspec"}
            )
        raise CompilationError(
            f"class-N root {first.form!r} lacks a number/unit/time interpretation"
        )

    def _compile_entity_np(self, tree: Tree) -> _NPResult:
        features: dict[str, str] = {}
        modifiers: list[MorphAnalysis] = []
        head_token: LarkToken | None = None
        tag_tree: Tree | None = None

        for child in tree.children:
            if isinstance(child, Tree):
                data = self._data(child)
                if data in {
                    "quantifier",
                    "definiteness",
                    "countability",
                    "clusivity",
                }:
                    features[data] = self._feature_value(child, self.records)
                elif data == "modifier_word":
                    modifier_token = self._single_token(child)
                    modifier_record = self._record(modifier_token)
                    if (
                        modifier_record.analysis is None
                        or modifier_record.analysis.word_class != "M"
                    ):
                        raise CompilationError("modifier slot requires class M (-lo)")
                    modifiers.append(modifier_record.analysis)
                elif data == "ref_tag":
                    tag_tree = child
                else:
                    raise CompilationError(f"unexpected entity NP child {data!r}")
            elif isinstance(child, LarkToken):
                if child.type == "WORD_E":
                    head_token = child
                else:
                    raise CompilationError(
                        f"unexpected token {child.type!r} in entity NP"
                    )

        if head_token is None:
            raise CompilationError("entity NP is missing its entity head")
        head_record = self._record(head_token)
        if head_record.analysis is None:
            raise CompilationError("entity head is not a valid content word")
        analysis = head_record.analysis
        if analysis.word_class != "E":
            raise CompilationError("entity head must be class E (-so)")
        root = analysis.root
        tag = self._compile_ref_tag(tag_tree) if tag_tree is not None else None

        if root.form == "vesa":
            if (
                any(value != "unspec" for value in features.values())
                or modifiers
                or tag is not None
                or analysis.number != "unspec"
            ):
                raise CompilationError(
                    "explicitly unspecified entity vesaso cannot take non-unspec "
                    "features, singular/plural number, modifiers, or a reference tag"
                )
            return _NPResult(node={"node_type": "unspec", "category": "entity"})

        if root.form in _PRONOUN_KINDS:
            return self._compile_pronoun(analysis, features, modifiers, tag)

        if features.get("clusivity", "unspec") != "unspec":
            raise CompilationError(
                "clusivity is licensed only on first-person plural mirasoni"
            )

        lexemes = [modifier.to_lexeme() for modifier in modifiers]
        unique_lexemes: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
        for lexeme in lexemes:
            key = (lexeme["root"], tuple(lexeme["derivations"]))
            unique_lexemes.setdefault(key, lexeme)
        sorted_modifiers = [
            unique_lexemes[key] for key in sorted(unique_lexemes)
        ]

        node: dict[str, Any] = {
            "node_type": "entity",
            "head": analysis.to_lexeme(),
            "features": {
                "number": analysis.number,
                "definiteness": features.get("definiteness", "unspec"),
                "countability": features.get("countability", "unspec"),
                "clusivity": "unspec",
                "quantifier": features.get("quantifier", "unspec"),
                "gender": "unspec",
            },
            "modifiers": sorted_modifiers,
        }
        if tag is not None:
            self._require_normal_tag(tag)
            node["tag"] = tag
        return _NPResult(node=node)

    def _compile_pronoun(
        self,
        analysis: MorphAnalysis,
        features: Mapping[str, str],
        modifiers: list[MorphAnalysis],
        tag: str | None,
    ) -> _NPResult:
        root = analysis.root
        pronoun = _PRONOUN_KINDS[root.form]

        unsupported = {
            key
            for key, value in features.items()
            if key != "clusivity" and value != "unspec"
        }
        if unsupported or modifiers:
            raise CompilationError(
                "pronoun phrases support only clusivity (and explicit unspec "
                "prefixes); other NP prefixes and modifiers cannot be represented "
                "in the v0.2 reference AST"
            )

        clusivity = features.get("clusivity", "unspec")
        if clusivity != "unspec" and (
            root.form != "mira" or analysis.number != "plural"
        ):
            raise CompilationError(
                "clusivity is licensed only on first-person plural mirasoni"
            )

        if tag is None:
            if pronoun == "first":
                resolution: dict[str, Any] = {"kind": "deictic", "person": "first"}
            elif pronoun == "second":
                resolution = {"kind": "deictic", "person": "second"}
            else:
                resolution = {"kind": "unresolved", "explicit": False}
        elif tag == "unresolved":
            resolution = {"kind": "unresolved", "explicit": True}
        elif tag == "deictic":
            if pronoun not in {"first", "second"}:
                raise CompilationError(
                    "re{deictic} is licensed only on first/second-person pronoun phrases"
                )
            resolution = {"kind": "deictic", "person": pronoun}
        elif pronoun == "interrogative":
            raise CompilationError(
                "interrogative pronoun kaveso cannot take a reference tag"
            )
        else:
            resolution = {"kind": "tag", "tag": tag}

        node = {
            "node_type": "reference",
            "source": {"kind": "pronoun", "pronoun": pronoun},
            "number": analysis.number,
            "clusivity": clusivity,
            "resolution": resolution,
        }
        return _NPResult(node=node, interrogative=(pronoun == "interrogative"))

    def _compile_bare_np(self, tree: Tree) -> _NPResult:
        data = self._data(tree)
        if data == "name_np":
            return self._compile_name_np(tree)
        if data == "literal_np":
            return self._compile_literal_np(tree)
        if data == "ref_np":
            return self._compile_ref_np(tree)
        if data == "np_group":
            return self._compile_np_group(tree)
        raise CompilationError(f"unknown bare NP form {data!r}")

    def _compile_ref_tag(self, tree: Tree) -> str:
        token = self._single_token(tree)
        record = self._record(token)
        return record.source.text

    @staticmethod
    def _require_normal_tag(tag: str) -> None:
        if tag in _RESERVED_REF_TAGS:
            raise CompilationError(
                f"re{{{tag}}} may annotate only a pronoun phrase; "
                "use a document-scoped tag on other heads"
            )

    def _compile_name_np(self, tree: Tree) -> _NPResult:
        name_tokens = [
            child
            for child in tree.children
            if isinstance(child, LarkToken) and child.type == "NAME"
        ]
        if len(name_tokens) != 1:
            raise CompilationError("name phrase is missing its name token")
        name_record = self._record(name_tokens[0])
        source_token = name_record.source
        try:
            resolved = resolve_name(
                source_token.text,
                footnote_slug=source_token.footnote,
                footnote_definitions=self.parser.footnote_definitions,
                entity_table=self.parser.entity_table,
            )
        except StructuralError as exc:
            raise CompilationError(str(exc)) from exc
        node: dict[str, Any] = {
            "node_type": "name",
            **resolved.to_ast_fields(),
        }
        tag_trees = [
            child
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "ref_tag"
        ]
        if tag_trees:
            tag = self._compile_ref_tag(tag_trees[0])
            self._require_normal_tag(tag)
            node["tag"] = tag
        return _NPResult(node=node)

    def _compile_literal_np(self, tree: Tree) -> _NPResult:
        literal_tokens = [
            child
            for child in tree.children
            if isinstance(child, LarkToken) and child.type == "LITERAL"
        ]
        if len(literal_tokens) != 1:
            raise CompilationError("literal phrase is missing its literal token")
        literal_record = self._record(literal_tokens[0])
        node: dict[str, Any] = {
            "node_type": "literal",
            "text": literal_record.source.text,
            "language": "unspec",
        }
        tag_trees = [
            child
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "ref_tag"
        ]
        if tag_trees:
            tag = self._compile_ref_tag(tag_trees[0])
            self._require_normal_tag(tag)
            node["tag"] = tag
        return _NPResult(node=node)

    def _compile_ref_np(self, tree: Tree) -> _NPResult:
        token = self._single_token(tree)
        tag = self._record(token).source.text
        if tag in _RESERVED_REF_TAGS:
            raise CompilationError(
                f"standalone re{{{tag}}} is not a document tag; "
                "attach it to a pronoun phrase"
            )
        node = {
            "node_type": "reference",
            "source": {"kind": "tag", "tag": tag},
            "number": "unspec",
            "clusivity": "unspec",
            "resolution": {"kind": "tag", "tag": tag},
        }
        return _NPResult(node=node)

    def _compile_np_group(self, tree: Tree) -> _NPResult:
        inner_trees = [
            child
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "np_expr"
        ]
        if len(inner_trees) != 1:
            raise CompilationError("malformed parenthesized NP group")
        if not self._has_direct_connective(inner_trees[0]):
            raise CompilationError("parentheses must enclose an NP coordination")
        result = self._compile_np_expr(inner_trees[0])
        return _NPResult(node=result.node, interrogative=False)

    def _compile_np_expr(self, tree: Tree) -> _NPResult:
        if self._data(tree) != "np_expr":
            raise CompilationError("expected NP expression")
        return self._compile_np_or(self._single_tree(tree))

    def _compile_np_or(self, tree: Tree) -> _NPResult:
        parts = [
            self._compile_np_and(child)
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "np_and"
        ]
        if not parts:
            raise CompilationError("empty NP disjunction")
        if len(parts) == 1:
            return parts[0]
        group = self._make_group("disjunction", [part.node for part in parts])
        return _NPResult(node=group, interrogative=False)

    def _compile_np_and(self, tree: Tree) -> _NPResult:
        parts = [
            self._compile_np_atom(child)
            for child in tree.children
            if isinstance(child, Tree) and self._data(child) == "np_atom"
        ]
        if not parts:
            raise CompilationError("empty NP conjunction")
        if len(parts) == 1:
            return parts[0]
        group = self._make_group("conjunction", [part.node for part in parts])
        return _NPResult(node=group, interrogative=False)

    def _compile_np_atom(self, tree: Tree) -> _NPResult:
        return self._compile_unmarked_np(self._single_tree(tree))

    # ------------------------------------------------------------------
    # Groups, IDs, schema validation
    # ------------------------------------------------------------------
    @staticmethod
    def _make_group(operator: str, members: list[dict[str, Any]]) -> dict[str, Any]:
        flat: list[dict[str, Any]] = []
        for member in members:
            if (
                member.get("node_type") == "group"
                and member.get("operator") == operator
            ):
                flat.extend(member["members"])
            else:
                flat.append(member)
        if len(flat) < 2:
            raise CompilationError(
                f"{operator} coordination requires at least two members"
            )
        return {
            "node_type": "group",
            "operator": operator,
            "members": flat,
        }

    def _finalize(self, value: Any, counters: dict[str, int]) -> Any:
        if isinstance(value, list):
            return [self._finalize(item, counters) for item in value]
        if not isinstance(value, dict):
            return value
        node_type = value.get("node_type")
        result: dict[str, Any] = {}
        if isinstance(node_type, str):
            prefix = _ID_PREFIXES.get(node_type)
            if prefix is None:
                raise CompilationError(f"unknown AST node_type {node_type!r}")
            counters[prefix] = counters.get(prefix, 0) + 1
            result["node_type"] = node_type
            result["id"] = f"{prefix}{counters[prefix]}"
        for key, item in value.items():
            if key == "node_type":
                continue
            result[key] = self._finalize(item, counters)
        return result


def _count_interrogative_references(value: Any) -> int:
    count = 0
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if item.get("node_type") == "reference":
                source = item.get("source")
                if (
                    isinstance(source, dict)
                    and source.get("kind") == "pronoun"
                    and source.get("pronoun") == "interrogative"
                ):
                    count += 1
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return count


class Parser:
    """Deterministic parser and canonical AST compiler.

    Parameters
    ----------
    lexicon:
        Lexicon used for morphology validation and predicate frames. Defaults
        to the checked-in v1.0 core lexicon.
    engine:
        Optional pre-built :class:`MorphologyEngine` (overrides *lexicon*).
    footnote_definitions:
        Optional name-footnote definitions keyed by slug, or a definition
        block/iterable of ``[^n-<slug>]: ...`` lines.
    entity_table:
        Optional envelope-style entity table keyed by name surface.
    document_id:
        Default document identifier to include in compiled documents.

    Notes
    -----
    ``parse``/``parse_document`` expect native Interlingua prose (one or more
    sentences separated by sentence punctuation), not raw Markdown. Footnote
    definition lines (``[^n-<slug>]: ...``) must be supplied through
    ``footnote_definitions`` (or stripped by the future Markdown document
    wrapper), not passed as prose sentences to the parser.
    """

    def __init__(
        self,
        lexicon: Lexicon | None = None,
        *,
        engine: MorphologyEngine | None = None,
        footnote_definitions: (
            Mapping[str, NameMapping | Mapping[str, Any]] | str | Iterable[str] | None
        ) = None,
        entity_table: Mapping[str, Any] | None = None,
        document_id: str | None = None,
    ) -> None:
        if engine is None:
            engine = MorphologyEngine(lexicon if lexicon is not None else Lexicon.load_default())
        self.engine = engine
        self.lexicon = engine.lexicon
        self.document_id = document_id
        self.footnote_definitions = self._normalize_footnotes(footnote_definitions)
        self.entity_table = (
            parse_entity_table(entity_table) if entity_table is not None else None
        )

    @staticmethod
    def _normalize_footnotes(
        definitions: (
            Mapping[str, NameMapping | Mapping[str, Any]] | str | Iterable[str] | None
        ),
    ) -> dict[str, NameMapping] | None:
        if definitions is None:
            return None
        if isinstance(definitions, str):
            return parse_name_footnote_definitions(definitions)
        if isinstance(definitions, Mapping):
            normalized: dict[str, NameMapping] = {}
            for slug, mapping in definitions.items():
                if not isinstance(slug, str) or not FOOTNOTE_SLUG_RE.fullmatch(slug):
                    raise StructuralError(f"invalid footnote definition slug {slug!r}")
                if isinstance(mapping, NameMapping):
                    normalized[slug] = mapping
                elif isinstance(mapping, Mapping):
                    normalized[slug] = NameMapping.from_fields(mapping)
                else:
                    raise StructuralError(
                        f"footnote definition for {slug!r} must be a NameMapping"
                    )
            return normalized
        return parse_name_footnote_definitions(definitions)

    # ------------------------------------------------------------------
    # Token classification / parse entry points
    # ------------------------------------------------------------------
    def _prepare_stream(self, text: str) -> list[_GrammarToken]:
        if not isinstance(text, str):
            raise ParseError("text to parse must be a string")
        try:
            phase1_tokens = tokenize(text)
        except (TokenizeError, StructuralError) as exc:
            raise ParseError(str(exc)) from exc
        line_starts = [0]
        for index, ch in enumerate(text):
            if ch == "\n":
                line_starts.append(index + 1)

        def position(pos: int) -> tuple[int, int]:
            line_index = bisect_right(line_starts, pos) - 1
            return line_index + 1, pos - line_starts[line_index] + 1

        records: list[_GrammarToken] = []
        for token in phase1_tokens:
            try:
                record = self._classify_token(token)
            except MorphologyError as exc:
                raise ParseError(str(exc)) from exc
            start_line, start_col = position(token.start)
            end_line, end_col = position(token.end)
            records.append(
                replace(
                    record,
                    start_pos=token.start,
                    end_pos=token.end,
                    line=start_line,
                    column=start_col,
                    end_line=end_line,
                    end_column=end_col,
                )
            )
        return records

    def _classify_token(self, token: Token) -> _GrammarToken:
        kind = token.kind
        if kind == TokenKind.NATIVE:
            classification = self.engine.classify(token.text)
            if classification.kind == "particle":
                particle = classification.particle
                if particle is None:  # pragma: no cover - classifier guarantees it
                    raise ParseError("particle classification missing particle entry")
                category = particle.category
                if category == "clause_type":
                    grammar_type = "CLAUSE_TYPE"
                elif category == "negation":
                    grammar_type = "NEGATION"
                elif category == "modality":
                    grammar_type = "MODALITY"
                elif category == "evidentiality":
                    grammar_type = "EVIDENTIALITY"
                elif category == "politeness":
                    grammar_type = "POLITENESS"
                elif category == "role":
                    grammar_type = "ROLE_MARKER"
                elif category == "topic_focus":
                    grammar_type = "TOPIC_FOCUS"
                elif category == "quantifier":
                    grammar_type = "QUANTIFIER"
                elif category == "definiteness":
                    grammar_type = "DEFINITENESS"
                elif category == "countability":
                    grammar_type = "COUNTABILITY"
                elif category == "clusivity":
                    grammar_type = "CLUSIVITY"
                elif category == "connective":
                    if particle.value == "conjunction":
                        grammar_type = "CONJUNCTION"
                    elif particle.value == "disjunction":
                        grammar_type = "DISJUNCTION"
                    else:
                        raise ParseError(f"unknown connective value {particle.value!r}")
                elif category == "name_marker":
                    grammar_type = "NAME_MARKER"
                else:
                    raise ParseError(f"unsupported particle category {category!r}")
                return _GrammarToken(token, grammar_type, particle=particle)
            analysis = classification.analysis
            if analysis is None:  # pragma: no cover - classifier guarantees it
                raise ParseError("content word classification missing analysis")
            grammar_type = {
                "E": "WORD_E",
                "P": "WORD_P",
                "M": "WORD_M",
                "A": "WORD_A",
                "N": "WORD_N",
            }.get(analysis.word_class)
            if grammar_type is None:
                raise ParseError(f"unsupported word class {analysis.word_class!r}")
            return _GrammarToken(token, grammar_type, analysis=analysis)
        if kind == TokenKind.NAME_MARKER:
            return _GrammarToken(token, "NAME_MARKER")
        if kind == TokenKind.NAME:
            return _GrammarToken(token, "NAME")
        if kind == TokenKind.LITERAL:
            return _GrammarToken(token, "LITERAL")
        if kind == TokenKind.REF_TAG:
            return _GrammarToken(token, "REF_TAG")
        if kind == TokenKind.LPAREN:
            return _GrammarToken(token, "LPAREN")
        if kind == TokenKind.RPAREN:
            return _GrammarToken(token, "RPAREN")
        if kind == TokenKind.PUNCT:
            return _GrammarToken(token, "SENTENCE_PUNCT")
        raise ParseError(f"unsupported token kind {kind!r}")

    def _parse_records(self, records: list[_GrammarToken]) -> Tree:
        try:
            return _load_lark().parse(records)
        except UnexpectedInput as exc:
            raise ParseError(self._format_unexpected(exc, records)) from exc
        except LarkError as exc:
            raise ParseError(f"syntax error: {exc}") from exc
        except RecursionError as exc:
            raise ParseError("input nesting exceeds maximum supported depth") from exc

    @staticmethod
    def _format_unexpected(exc: UnexpectedInput, records: list[_GrammarToken]) -> str:
        expected = sorted(str(item) for item in (getattr(exc, "expected", None) or ()))
        expected_text = (
            "; expected " + ", ".join(expected[:10]) + (" ..." if len(expected) > 10 else "")
            if expected
            else ""
        )
        token = getattr(exc, "token", None)
        if token is not None and str(getattr(token, "value", "")).isdigit():
            index = int(token.value)
            if 0 <= index < len(records):
                src = records[index].source
                line = getattr(token, "line", None) or records[index].line
                column = getattr(token, "column", None) or records[index].column
                return (
                    f"syntax error at line {line}, column {column}: "
                    f"unexpected token {src.raw!r}{expected_text}"
                )
        if records:
            last = records[-1]
            return (
                f"syntax error at end of input (after line {last.end_line}, "
                f"column {last.end_column}){expected_text}"
            )
        return f"syntax error at line 1, column 1: empty input{expected_text}"

    def parse_tree(self, text: str) -> Tree:
        """Tokenize *text* and return the raw Lark syntax tree."""

        return self._parse_records(self._prepare_stream(text))

    def parse(
        self, text: str, *, document_id: str | None = None
    ) -> dict[str, Any]:
        """Parse a one- or multi-sentence document into the canonical AST."""

        records = self._prepare_stream(text)
        tree = self._parse_records(records)
        try:
            compiled = _Compiler(self, records).compile_document(
                tree,
                document_id=document_id if document_id is not None else self.document_id,
            )
            validate_ast(compiled)
        except ASTValidationError as exc:
            raise CompilationError(f"compiled AST failed schema validation: {exc}") from exc
        except CompilationError:
            raise
        except RecursionError as exc:
            raise ParseError("input nesting exceeds maximum supported depth") from exc
        return compiled

    def parse_document(
        self, text: str, *, document_id: str | None = None
    ) -> dict[str, Any]:
        """Alias for :meth:`parse`."""

        return self.parse(text, document_id=document_id)

    def parse_sentence(self, text: str) -> dict[str, Any]:
        """Parse exactly one sentence item and return its AST node."""

        document = self.parse(text)
        sentences = document["sentences"]
        if len(sentences) != 1:
            raise ParseError(
                f"expected exactly one sentence item, found {len(sentences)}"
            )
        return sentences[0]


_PARSER_KWARG_KEYS = frozenset(
    {"lexicon", "engine", "footnote_definitions", "entity_table", "document_id"}
)


def _split_parser_kwargs(kwargs: Mapping[str, Any]) -> dict[str, Any]:
    unknown = set(kwargs) - _PARSER_KWARG_KEYS
    if unknown:
        raise TypeError(
            "unexpected keyword argument(s): "
            + ", ".join(sorted(str(key) for key in unknown))
        )
    return dict(kwargs)


def parse_document(text: str, **kwargs: Any) -> dict[str, Any]:
    """Convenience wrapper around :class:`Parser` for a document."""

    return Parser(**_split_parser_kwargs(kwargs)).parse_document(text)


def parse_sentence(text: str, **kwargs: Any) -> dict[str, Any]:
    """Convenience wrapper around :class:`Parser` for one sentence."""

    return Parser(**_split_parser_kwargs(kwargs)).parse_sentence(text)


def parse(text: str, **kwargs: Any) -> dict[str, Any]:
    """Convenience alias for :func:`parse_document`."""

    return parse_document(text, **kwargs)
