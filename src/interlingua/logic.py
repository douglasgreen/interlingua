"""Bounded logic checker for canonical Interlingua ASTs (Phase 3).

The checker is deliberately bounded: it validates canonical AST structure and
schema, predicate frames/valency, reference and tag resolution, operator
scope/polarity consistency, explicit ``unspec`` preservation, and
document-local contradictions. It does not attempt open-world theorem
proving; optional solver export lives in :mod:`interlingua.solvers`.

Reference resolution rules (bounded v0.2):

* first/second-person pronouns are deictic (or explicitly tagged/unresolved);
* reflexive pronouns resolve to the event's subject-role argument;
* reciprocal pronouns resolve to a plural event subject-role argument;
* untagged third-person pronouns resolve only when exactly one distinct
  tag-bound entity from an earlier clause is accessible and number-compatible;
  otherwise they are dangling or ambiguous errors;
* ``re{tag}`` references require a matching document-scoped tag binding, and
  all tagged mentions of the same tag must have compatible attributes;
* explicit ``re{unresolved}`` markers are recognized explicit-``unspec``
  outcomes rather than errors.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from .ast import validate_ast
from .errors import ASTValidationError, LogicError
from .lexicon import Lexicon, PredicateFrame, RootEntry

_UNSPEC = "unspec"

_CLAUSE_NODE_TYPES = frozenset({"sentence", "proposition"})
_REFERENTIAL_NODE_TYPES = frozenset(
    {"entity", "name", "literal", "reference", "group"}
)
_TIME_ANCHOR_NODE_TYPES = frozenset({"time", "event"})


@dataclass(frozen=True)
class Diagnostic:
    """One checker diagnostic with a stable code and JSON path."""

    code: str
    message: str
    path: str
    node_id: str | None = None


@dataclass(frozen=True)
class CheckResult:
    """Result of checking a canonical AST."""

    errors: tuple[Diagnostic, ...] = ()
    warnings: tuple[Diagnostic, ...] = ()
    resolved_ast: dict[str, Any] | None = None
    resolved_references: Mapping[str, Mapping[str, Any]] = field(
        default_factory=dict
    )
    unspec_paths: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.errors

    def raise_for_errors(self) -> "CheckResult":
        """Raise :class:`LogicError` if the check produced any errors."""

        if self.errors:
            details = "; ".join(
                f"{item.code} at {item.path}: {item.message}"
                for item in self.errors
            )
            raise LogicError(
                f"logic check failed ({len(self.errors)} error(s)): {details}",
                diagnostics=self.errors,
            )
        return self


class LogicChecker:
    """Validate and check canonical ASTs against the bounded v0.2 semantics."""

    def __init__(
        self,
        lexicon: Lexicon | None = None,
        *,
        engine: Any | None = None,
    ) -> None:
        if engine is not None:
            lexicon = engine.lexicon
        if lexicon is None:
            lexicon = Lexicon.load_default()
        self.lexicon = lexicon

    def check(self, ast: Any) -> CheckResult:
        """Check *ast* and return a :class:`CheckResult`.

        The input AST is never mutated. On success, ``resolved_ast`` is a deep
        copy with auto-resolved reference resolutions filled in
        (``kind: "antecedent"``). On failure, ``resolved_ast`` is ``None``.
        """

        try:
            validate_ast(ast)
        except ASTValidationError as exc:
            return CheckResult(
                errors=(
                    Diagnostic(
                        code="ast_schema",
                        message=str(exc),
                        path="$",
                    ),
                )
            )
        except RecursionError:
            return CheckResult(
                errors=(
                    Diagnostic(
                        code="ast_schema",
                        message="AST exceeds maximum nesting depth or contains a cyclic object graph",
                        path="$",
                    ),
                )
            )
        if not isinstance(ast, dict):  # pragma: no cover - schema guarantees object
            return CheckResult(
                errors=(
                    Diagnostic("ast_schema", "AST must be a JSON object", "$"),
                )
            )

        try:
            resolved_ast = copy.deepcopy(ast)
        except RecursionError:
            return CheckResult(
                errors=(
                    Diagnostic(
                        code="ast_schema",
                        message="AST exceeds maximum nesting depth for copying",
                        path="$",
                    ),
                )
            )
        run = _CheckRun(self.lexicon, ast, resolved_ast)
        try:
            run.run()
        except RecursionError:
            return CheckResult(
                errors=(
                    Diagnostic(
                        code="ast_schema",
                        message="AST nesting depth exceeds checker limit",
                        path="$",
                    ),
                )
            )
        if run.errors:
            return CheckResult(
                errors=tuple(run.errors),
                warnings=tuple(run.warnings),
                resolved_ast=None,
                resolved_references={},
                unspec_paths=tuple(run.unspec_paths),
            )

        # The resolved copy must still be a valid canonical AST.
        try:
            validate_ast(resolved_ast)
        except (ASTValidationError, RecursionError) as exc:
            return CheckResult(
                errors=(
                    Diagnostic(
                        "ast_schema",
                        f"resolved AST failed schema validation: {exc}",
                        "$",
                    ),
                ),
                warnings=tuple(run.warnings),
                unspec_paths=tuple(run.unspec_paths),
            )

        resolutions: dict[str, Mapping[str, Any]] = {}
        for _path, node in _walk_typed_nodes(resolved_ast):
            if node.get("node_type") == "reference":
                node_id = node.get("id")
                if isinstance(node_id, str):
                    resolutions[node_id] = MappingProxyType(
                        copy.deepcopy(node["resolution"])
                    )
        return CheckResult(
            errors=(),
            warnings=tuple(run.warnings),
            resolved_ast=resolved_ast,
            resolved_references=MappingProxyType(resolutions),
            unspec_paths=tuple(run.unspec_paths),
        )


class _CheckRun:
    def __init__(
        self,
        lexicon: Lexicon,
        original: dict[str, Any],
        resolved: dict[str, Any],
    ) -> None:
        self.lexicon = lexicon
        self.original = original
        self.ast = resolved
        self.errors: list[Diagnostic] = []
        self.warnings: list[Diagnostic] = []
        self.unspec_paths: list[str] = []

        self.nodes_by_id: dict[str, tuple[str, dict[str, Any]]] = {}
        self.resolved_nodes_by_id: dict[str, dict[str, Any]] = _index_nodes_by_id(
            resolved
        )
        self.typed_nodes: list[tuple[str, dict[str, Any], str | None]] = []
        self.clause_nodes: list[tuple[str, dict[str, Any], str | None]] = []
        self.clause_order: list[str] = []
        self.clause_order_index: dict[str, int] = {}
        self.sentence_ids: set[str] = set()
        self.top_level_paths: set[str] = set()
        self.clause_group_paths: set[str] = set()

        self.tagged_mentions: list[tuple[str, dict[str, Any], str | None]] = []
        self.tag_mentions: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        self.tag_bindings: dict[str, tuple[str, dict[str, Any], str | None]] = {}
        self.final_resolutions: dict[str, dict[str, Any]] = {}
        self._signature_cache: dict[str, tuple[Any, ...]] = {}

    # ------------------------------------------------------------------
    # Diagnostics / traversal helpers
    # ------------------------------------------------------------------
    def _error(
        self,
        code: str,
        message: str,
        path: str,
        node_id: str | None = None,
    ) -> None:
        self.errors.append(Diagnostic(code, message, path, node_id))

    def _warn(
        self,
        code: str,
        message: str,
        path: str,
        node_id: str | None = None,
    ) -> None:
        self.warnings.append(Diagnostic(code, message, path, node_id))

    def _has_errors(self, code: str | None = None) -> bool:
        if code is None:
            return bool(self.errors)
        return any(item.code == code for item in self.errors)

    @staticmethod
    def _node_id(node: Any) -> str | None:
        if isinstance(node, dict):
            value = node.get("id")
            if isinstance(value, str):
                return value
        return None

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    def run(self) -> None:
        sentences = self.ast.get("sentences", [])
        self.top_level_paths = {
            f"$.sentences[{index}]" for index in range(len(sentences))
        }
        self._collect_clause_group_paths(sentences, "$.sentences")
        self._collect_unspec(self.ast, "$")
        self._collect_structures(self.ast, "$", None)

        self._check_lexicon_version()
        self._check_document_shape()
        self._check_structural_references()
        self._check_discourse_and_assumptions()
        self._check_canonical_groups_and_modifiers()
        self._check_tag_mentions()
        self._check_clauses()
        self._check_reference_cycles()
        self._check_contradictions()

    def _collect_clause_group_paths(self, value: Any, path: str) -> None:
        if not isinstance(value, list):
            return
        for index, item in enumerate(value):
            item_path = f"{path}[{index}]"
            if not isinstance(item, dict):
                continue
            if item.get("node_type") == "group":
                self.clause_group_paths.add(item_path)
                members = item.get("members")
                if isinstance(members, list):
                    self._collect_clause_group_paths(
                        members, f"{item_path}.members"
                    )

    def _collect_unspec(self, value: Any, path: str) -> None:
        if isinstance(value, str):
            if value == _UNSPEC:
                self.unspec_paths.append(path)
            return
        if isinstance(value, list):
            for index, item in enumerate(value):
                self._collect_unspec(item, f"{path}[{index}]")
            return
        if isinstance(value, dict):
            if value.get("node_type") == "unspec":
                self.unspec_paths.append(path)
            for key, item in value.items():
                self._collect_unspec(item, f"{path}.{key}")

    def _collect_structures(
        self,
        value: Any,
        path: str,
        current_clause: str | None,
    ) -> None:
        if isinstance(value, list):
            for index, item in enumerate(value):
                self._collect_structures(item, f"{path}[{index}]", current_clause)
            return
        if not isinstance(value, dict):
            return

        node_type = value.get("node_type")
        node_id = value.get("id")
        enclosing_clause = current_clause

        if isinstance(node_id, str):
            if node_id in self.nodes_by_id:
                first_path = self.nodes_by_id[node_id][0]
                self._error(
                    "duplicate_node_id",
                    f"node id {node_id!r} is already used at {first_path}",
                    path,
                    node_id,
                )
            else:
                self.nodes_by_id[node_id] = (path, value)

        if isinstance(node_type, str):
            self.typed_nodes.append((path, value, enclosing_clause))
            if node_type in _CLAUSE_NODE_TYPES:
                if isinstance(node_id, str):
                    if node_id not in self.clause_order_index:
                        self.clause_order_index[node_id] = len(self.clause_order)
                        self.clause_order.append(node_id)
                    self.clause_nodes.append((path, value, enclosing_clause))
                    if node_type == "sentence":
                        self.sentence_ids.add(node_id)
                current_clause = node_id if isinstance(node_id, str) else current_clause
            if node_type in {"entity", "name", "literal"} and isinstance(
                value.get("tag"), str
            ):
                self.tagged_mentions.append((path, value, enclosing_clause))
                self.tag_mentions.setdefault(value["tag"], []).append((path, value))

        for key, item in value.items():
            if key in {"id", "node_type"}:
                continue
            self._collect_structures(item, f"{path}.{key}", current_clause)

    # ------------------------------------------------------------------
    # Document-level structural checks
    # ------------------------------------------------------------------
    def _check_lexicon_version(self) -> None:
        version = self.ast.get("lexicon_version")
        if version == _UNSPEC:
            return
        if version != self.lexicon.version:
            self._error(
                "lexicon_version_mismatch",
                f"AST expects lexicon version {version!r} but checker has "
                f"{self.lexicon.version!r}",
                "$.lexicon_version",
            )

    def _check_document_shape(self) -> None:
        if not self.ast.get("sentences"):
            self._error(
                "empty_document",
                "document must contain at least one sentence item",
                "$.sentences",
            )

    def _check_structural_references(self) -> None:
        for path, node, _clause in self.typed_nodes:
            node_type = node.get("node_type")
            node_id = self._node_id(node)
            if node_type == "reference":
                resolution = node.get("resolution")
                if isinstance(resolution, dict) and resolution.get("kind") == "antecedent":
                    target = resolution.get("target")
                    target_path = f"{path}.resolution.target"
                    entry = self.nodes_by_id.get(target) if isinstance(target, str) else None
                    if entry is None:
                        self._error(
                            "dangling_antecedent_target",
                            f"antecedent target {target!r} does not exist in document",
                            target_path,
                            node_id,
                        )
                        continue
                    target_node = entry[1]
                    if not _is_valid_antecedent_target(target_node):
                        self._error(
                            "invalid_antecedent_target",
                            f"antecedent target {target!r} is not a referential argument node",
                            target_path,
                            node_id,
                        )
            elif node_type == "time":
                if "anchor" in node:
                    anchor = node["anchor"]
                    if not isinstance(anchor, str) or anchor not in self.nodes_by_id:
                        self._error(
                            "dangling_time_anchor",
                            f"time anchor {anchor!r} does not exist in document",
                            f"{path}.anchor",
                            node_id,
                        )
                    elif anchor == node_id or self.nodes_by_id[anchor][1].get("node_type") not in _TIME_ANCHOR_NODE_TYPES:
                        self._error(
                            "invalid_time_anchor_kind",
                            f"time anchor {anchor!r} must reference a different time or event node",
                            f"{path}.anchor",
                            node_id,
                        )

    def _check_discourse_and_assumptions(self) -> None:
        relations = self.ast.get("discourse_relations", [])
        for index, relation in enumerate(relations):
            if not isinstance(relation, dict):
                continue
            path = f"$.discourse_relations[{index}]"
            node_id = self._node_id(relation)
            pinned = relation.get("source"), relation.get("target")
            for label, target in zip(("source", "target"), pinned):
                if target not in self.sentence_ids:
                    self._error(
                        "dangling_discourse_relation",
                        f"discourse relation {label} {target!r} is not a sentence "
                        "id in this document",
                        f"{path}.{label}",
                        node_id,
                    )
            if pinned[0] == pinned[1] and pinned[0] in self.sentence_ids:
                self._error(
                    "invalid_discourse_relation",
                    "discourse relation source and target must differ",
                    path,
                    node_id,
                )

        assumptions = self.ast.get("assumptions", [])
        for index, assumption in enumerate(assumptions):
            if not isinstance(assumption, dict):
                continue
            path = f"$.assumptions[{index}]"
            node_id = self._node_id(assumption)
            scope = assumption.get("scope", [])
            if isinstance(scope, list):
                for scope_index, target in enumerate(scope):
                    if not isinstance(target, str) or target not in self.sentence_ids:
                        self._error(
                            "invalid_assumption_scope",
                            f"assumption scope id {target!r} is not a sentence id",
                            f"{path}.scope[{scope_index}]",
                            node_id,
                        )

    def _check_canonical_groups_and_modifiers(self) -> None:
        for path, node, _clause in self.typed_nodes:
            node_type = node.get("node_type")
            node_id = self._node_id(node)
            if node_type == "group":
                operator = node.get("operator")
                members = node.get("members", [])
                if isinstance(members, list):
                    for index, member in enumerate(members):
                        if not isinstance(member, dict):
                            continue
                        if (
                            member.get("node_type") == "group"
                            and member.get("operator") == operator
                        ):
                            self._error(
                                "noncanonical_group",
                                f"nested {operator} group must be flattened into one "
                                "n-ary group",
                                f"{path}.members[{index}]",
                                node_id,
                            )
                    if (
                        path in self.top_level_paths
                        or path in self.clause_group_paths
                    ):
                        for index, member in enumerate(members):
                            if not isinstance(member, dict):
                                continue
                            if member.get("node_type") not in {
                                "sentence",
                                "proposition",
                                "group",
                            }:
                                self._error(
                                    "invalid_clause_group_member",
                                    "clause coordination may group only clauses",
                                    f"{path}.members[{index}]",
                                    node_id,
                                )
                    else:
                        for index, member in enumerate(members):
                            if not isinstance(member, dict):
                                continue
                            if member.get("node_type") in {"sentence", "proposition"}:
                                self._error(
                                    "invalid_np_group_member",
                                    "NP coordination may group only argument nodes, not clauses",
                                    f"{path}.members[{index}]",
                                    node_id,
                                )
            elif node_type == "entity":
                modifiers = node.get("modifiers", [])
                if isinstance(modifiers, list):
                    keys: list[tuple[str, tuple[str, ...]]] = []
                    for modifier in modifiers:
                        if not isinstance(modifier, dict):
                            continue
                        root = modifier.get("root", "")
                        derivations = modifier.get("derivations", [])
                        keys.append((root, tuple(derivations)))
                    if len(keys) != len(set(keys)):
                        self._error(
                            "noncanonical_modifiers",
                            "entity modifiers must be deduplicated",
                            f"{path}.modifiers",
                            node_id,
                        )
                    elif keys != sorted(keys):
                        self._error(
                            "noncanonical_modifiers",
                            "entity modifiers must be sorted lexicographically by "
                            "(root, derivations)",
                            f"{path}.modifiers",
                            node_id,
                        )

    # ------------------------------------------------------------------
    # Tag mentions
    # ------------------------------------------------------------------
    def _check_tag_mentions(self) -> None:
        for tag in sorted(self.tag_mentions):
            mentions = self.tag_mentions[tag]
            first_path, first_node = mentions[0]
            binding_clause = self._enclosing_clause_of_path(first_path)
            self.tag_bindings[tag] = (first_path, first_node, binding_clause)
            if len(mentions) < 2:
                continue

            seen_conflicts: set[tuple[str, str, str, str]] = set()
            for i in range(len(mentions)):
                _path_a, node_a = mentions[i]
                for j in range(i + 1, len(mentions)):
                    path_b, node_b = mentions[j]
                    for field_name, value_a, value_b in self._tag_conflicts(
                        node_a, node_b
                    ):
                        low, high = sorted((str(value_a), str(value_b)))
                        key = (tag, field_name, low, high)
                        if key in seen_conflicts:
                            continue
                        seen_conflicts.add(key)
                        self._error(
                            "tag_conflict",
                            f"mentions tagged re{{{tag}}} disagree on {field_name}: "
                            f"{value_a!r} vs {value_b!r}",
                            path_b,
                            self._node_id(node_b),
                        )

    def _enclosing_clause_of_path(self, target_path: str) -> str | None:
        # Tagged mentions were recorded with their enclosing clause in
        # self.tagged_mentions; recover it by path.
        for path, node, clause_id in self.tagged_mentions:
            if path == target_path:
                return clause_id
        return None

    @staticmethod
    def _tag_conflicts(
        node_a: dict[str, Any], node_b: dict[str, Any]
    ) -> Iterable[tuple[str, Any, Any]]:
        type_a = node_a.get("node_type")
        type_b = node_b.get("node_type")

        def concrete_differs(a: Any, b: Any) -> bool:
            return (
                a is not None
                and b is not None
                and a != _UNSPEC
                and b != _UNSPEC
                and a != b
            )

        if type_a == "literal" and type_b == "literal":
            if node_a.get("text") != node_b.get("text"):
                yield ("text", node_a.get("text"), node_b.get("text"))
            return

        if type_a == "name" and type_b == "name":
            for field_name, key in (
                ("original", "original"),
                ("script", "script"),
                ("entity_type", "entity_type"),
                ("gender", "gender"),
            ):
                a, b = node_a.get(key), node_b.get(key)
                if field_name == "original":
                    if a != b:
                        yield (field_name, a, b)
                elif concrete_differs(a, b):
                    yield (field_name, a, b)
            trans_a = node_a.get("transliteration")
            trans_b = node_b.get("transliteration")
            if isinstance(trans_a, dict) and isinstance(trans_b, dict):
                a, b = trans_a.get("scheme"), trans_b.get("scheme")
                if concrete_differs(a, b):
                    yield ("transliteration.scheme", a, b)
            return

        if type_a == "entity" and type_b == "entity":
            head_a = (node_a.get("head", {}).get("root"), tuple(
                node_a.get("head", {}).get("derivations", [])
            ))
            head_b = (node_b.get("head", {}).get("root"), tuple(
                node_b.get("head", {}).get("derivations", [])
            ))
            if head_a != head_b:
                yield ("head", head_a, head_b)
            feats_a = node_a.get("features", {})
            feats_b = node_b.get("features", {})
            for feature in ("number", "countability", "gender"):
                a, b = feats_a.get(feature), feats_b.get(feature)
                if concrete_differs(a, b):
                    yield (f"features.{feature}", a, b)
            return

        if {type_a, type_b} == {"name", "entity"}:
            name = node_a if type_a == "name" else node_b
            entity = node_b if type_a == "name" else node_a
            a = name.get("gender")
            b = entity.get("features", {}).get("gender")
            if concrete_differs(a, b):
                yield ("gender", a, b)
            return

        if "literal" in {type_a, type_b} and type_a != type_b:
            yield ("node_kind", type_a, type_b)

    # ------------------------------------------------------------------
    # Clause checks
    # ------------------------------------------------------------------
    def _check_clauses(self) -> None:
        for path, clause, _enclosing in self.clause_nodes:
            self._check_clause(clause, path)

    def _check_clause(self, clause: dict[str, Any], path: str) -> None:
        node_id = self._node_id(clause)
        self._check_operator_scope(clause, path, node_id)

        event = clause.get("event")
        if not isinstance(event, dict):
            return
        event_path = f"{path}.event"
        frame, subject_arg, refs = self._check_event(event, event_path, clause)

        interrogatives = [
            ref for ref in refs
            if ref[1].get("source", {}).get("pronoun") == "interrogative"
        ]
        clause_type = clause.get("clause_type")
        if clause_type == "content_question":
            if not interrogatives:
                self._error(
                    "content_question_missing_interrogative",
                    "content question requires exactly one kaveso argument",
                    path,
                    node_id,
                )
            elif len(interrogatives) > 1:
                self._error(
                    "content_question_multiple_interrogatives",
                    "content question may contain only one kaveso argument",
                    path,
                    node_id,
                )
        elif interrogatives:
            self._error(
                "interrogative_outside_content_question",
                "kaveso is permitted only in a content question (si)",
                interrogatives[0][2],
                self._node_id(interrogatives[0][1]),
            )

        subject_role = frame.subject_role if frame is not None else None
        for role, ref_node, ref_path in refs:
            self._check_reference(
                ref_node,
                ref_path,
                clause=clause,
                frame=frame,
                subject_role=subject_role,
                subject_arg=subject_arg,
                role=role,
            )

    def _check_operator_scope(
        self,
        clause: dict[str, Any],
        path: str,
        node_id: str | None,
    ) -> None:
        scope = clause.get("operator_scope", [])
        if not isinstance(scope, list):
            return
        has_negation = "negation" in scope
        has_modality = "modality" in scope
        if (clause.get("polarity") == "negative") != has_negation:
            self._error(
                "scope_polarity_mismatch",
                "operator_scope 'negation' must be present exactly when polarity "
                "is 'negative'",
                f"{path}.operator_scope",
                node_id,
            )
        if (clause.get("modality") != _UNSPEC) != has_modality:
            self._error(
                "scope_modality_mismatch",
                "operator_scope 'modality' must be present exactly when modality "
                "is not 'unspec'",
                f"{path}.operator_scope",
                node_id,
            )

    def _check_event(
        self,
        event: dict[str, Any],
        path: str,
        clause: dict[str, Any],
    ) -> tuple[
        PredicateFrame | None,
        dict[str, Any] | None,
        list[tuple[str, dict[str, Any], str]],
    ]:
        node_id = self._node_id(event)
        predicate = event.get("predicate")
        frame: PredicateFrame | None = None
        if isinstance(predicate, dict):
            root, final_class = self._check_lexeme(
                predicate,
                f"{path}.predicate",
                node_id=node_id,
                unknown_code="unknown_predicate_root",
            )
            if root is not None:
                if final_class is not None and final_class != "P":
                    self._error(
                        "lexeme_class_mismatch",
                        f"predicate lexeme must derive to class P, got {final_class}",
                        f"{path}.predicate",
                        node_id,
                    )
                if root.predicate_frame is None:
                    self._error(
                        "missing_predicate_frame",
                        f"predicate root {root.form!r} has no predicate frame in "
                        f"lexicon {self.lexicon.version}",
                        f"{path}.predicate",
                        node_id,
                    )
                else:
                    frame = root.predicate_frame

        roles = event.get("roles")
        refs: list[tuple[str, dict[str, Any], str]] = []
        subject_arg: dict[str, Any] | None = None
        if not isinstance(roles, dict):
            return frame, subject_arg, refs

        if frame is not None:
            for role in roles:
                if role not in frame.roles:
                    self._error(
                        "role_not_permitted",
                        f"role {role!r} is not permitted by predicate frame "
                        f"{event.get('predicate', {}).get('root')!r}",
                        f"{path}.roles.{role}",
                        self._node_id(roles[role]),
                    )
            for role in frame.role_rank:
                if role not in roles:
                    requirement = frame.roles[role]
                    code = (
                        "missing_required_role"
                        if requirement == "required"
                        else "missing_declared_role"
                    )
                    self._error(
                        code,
                        f"role {role!r} is {requirement} and must be present; "
                        "absent optional roles use an unspec role node",
                        f"{path}.roles",
                        node_id,
                    )

        for role in frame.role_rank if frame is not None else list(roles):
            if role not in roles:
                continue
            arg = roles[role]
            arg_path = f"{path}.roles.{role}"
            requirement = frame.roles.get(role) if frame is not None else None
            if isinstance(arg, dict) and arg.get("node_type") == "unspec":
                category = arg.get("category")
                if category == "role":
                    if frame is not None and requirement == "required":
                        self._error(
                            "required_role_unspec_role",
                            f"required role {role!r} cannot be an unspec role slot",
                            arg_path,
                            self._node_id(arg),
                        )
                    continue
            if isinstance(arg, dict):
                self._collect_argument_refs(
                    arg,
                    arg_path,
                    role,
                    refs,
                    top_level_role=True,
                )
            if frame is not None and role == frame.subject_role and isinstance(arg, dict):
                subject_arg = arg

        return frame, subject_arg, refs

    def _collect_argument_refs(
        self,
        node: dict[str, Any],
        path: str,
        role: str,
        refs: list[tuple[str, dict[str, Any], str]],
        *,
        top_level_role: bool,
    ) -> None:
        node_type = node.get("node_type")
        node_id = self._node_id(node)

        if node_type == "entity":
            root, final_class = self._check_lexeme(
                node.get("head", {}),
                f"{path}.head",
                node_id=node_id,
                unknown_code="unknown_root",
            )
            if final_class is not None:
                if role == "manner":
                    if final_class != "A":
                        self._error(
                            "manner_argument_not_adjunct",
                            "manner role (zi) requires an adjunct word in class A (-ro)",
                            path,
                            node_id,
                        )
                elif final_class == "A":
                    self._error(
                        "adjunct_in_non_manner_role",
                        "adjunct-class head is licensed only for the manner role",
                        path,
                        node_id,
                    )
                elif final_class != "E":
                    self._error(
                        "lexeme_class_mismatch",
                        f"entity head must derive to class E, got {final_class}",
                        f"{path}.head",
                        node_id,
                    )
            if root is not None and root.kind == "grammatical":
                self._error(
                    "invalid_entity_head",
                    f"reserved grammatical root {root.form!r} must compile to a "
                    "reference or unspec node, not an entity node",
                    f"{path}.head",
                    node_id,
                )
            features = node.get("features", {})
            if isinstance(features, dict) and features.get("clusivity") != _UNSPEC:
                self._error(
                    "invalid_clusivity",
                    "clusivity is licensed only on first-person plural references",
                    f"{path}.features.clusivity",
                    node_id,
                )
            modifiers = node.get("modifiers", [])
            if isinstance(modifiers, list):
                for index, modifier in enumerate(modifiers):
                    if not isinstance(modifier, dict):
                        continue
                    _mroot, modifier_class = self._check_lexeme(
                        modifier,
                        f"{path}.modifiers[{index}]",
                        node_id=node_id,
                        unknown_code="unknown_root",
                    )
                    if modifier_class is not None and modifier_class != "M":
                        self._error(
                            "lexeme_class_mismatch",
                            f"modifier must derive to class M, got {modifier_class}",
                            f"{path}.modifiers[{index}]",
                            node_id,
                        )
            return

        if node_type == "reference":
            if role == "manner":
                self._error(
                    "manner_argument_not_adjunct",
                    "manner role (zi) requires an adjunct word in class A (-ro)",
                    path,
                    node_id,
                )
            refs.append((role, node, path))
            return

        if node_type == "group":
            if role == "manner":
                self._error(
                    "manner_argument_not_adjunct",
                    "manner role (zi) requires an adjunct word in class A (-ro)",
                    path,
                    node_id,
                )
            members = node.get("members", [])
            if isinstance(members, list):
                for index, member in enumerate(members):
                    if not isinstance(member, dict):
                        continue
                    member_path = f"{path}.members[{index}]"
                    # Clause-member node types are validated in
                    # _check_canonical_groups_and_modifiers.
                    self._collect_argument_refs(
                        member,
                        member_path,
                        role,
                        refs,
                        top_level_role=False,
                    )
            return

        if node_type == "unspec":
            category = node.get("category")
            if not top_level_role:
                if category != "entity":
                    self._error(
                        "invalid_role_node",
                        "only explicitly unspecified entity nodes (category 'entity') "
                        "may appear inside a coordinated NP; role placeholders "
                        "cannot be group members",
                        path,
                        node_id,
                    )
                if role == "manner":
                    self._error(
                        "manner_argument_not_adjunct",
                        "manner role (zi) requires an adjunct word in class A (-ro)",
                        path,
                        node_id,
                    )
                return
            if role == "manner" and category != "role":
                self._error(
                    "manner_argument_not_adjunct",
                    "manner role (zi) requires an adjunct word in class A (-ro)",
                    path,
                    node_id,
                )
            if category not in {"role", "entity"}:
                self._error(
                    "invalid_unspec_role_category",
                    "unspec node in an argument slot must have category 'role' "
                    "or 'entity'",
                    path,
                    node_id,
                )
            return

        if node_type == "proposition":
            if role == "manner":
                self._error(
                    "manner_argument_not_adjunct",
                    "manner role (zi) requires an adjunct word in class A (-ro)",
                    path,
                    node_id,
                )
            return

        if node_type in {"name", "literal"}:
            if role == "manner":
                self._error(
                    "manner_argument_not_adjunct",
                    "manner role (zi) requires an adjunct word in class A (-ro)",
                    path,
                    node_id,
                )
            return

        if node_type in {"time", "quantity"}:
            if role == "manner":
                self._error(
                    "manner_argument_not_adjunct",
                    "manner role (zi) requires an adjunct word in class A (-ro)",
                    path,
                    node_id,
                )
            return

    def _check_lexeme(
        self,
        lexeme: Mapping[str, Any],
        path: str,
        *,
        node_id: str | None,
        unknown_code: str,
    ) -> tuple[RootEntry | None, str | None]:
        if not isinstance(lexeme, Mapping):
            self._error("invalid_lexeme", "lexeme must be an object", path, node_id)
            return None, None
        root_form = lexeme.get("root")
        root = self.lexicon.roots.get(root_form) if isinstance(root_form, str) else None
        if root is None:
            self._error(
                unknown_code,
                f"unknown root {root_form!r} in lexicon {self.lexicon.version}",
                path,
                node_id,
            )
            return None, None

        final_class: str | None = root.lexical_class
        derivations = lexeme.get("derivations", [])
        if not isinstance(derivations, list):
            derivations = []
        for index, operation in enumerate(derivations):
            affix = self.lexicon.derivation_by_operation.get(operation)
            if affix is None:
                self._error(
                    "invalid_lexeme_derivation",
                    f"unknown derivation operation {operation!r}",
                    f"{path}.derivations[{index}]",
                    node_id,
                )
                final_class = None
                break
            next_class = (
                affix.apply_derivation(final_class) if final_class is not None else None
            )
            if next_class is None:
                self._error(
                    "invalid_lexeme_derivation",
                    f"derivation {operation!r} cannot apply to class {final_class!r}",
                    f"{path}.derivations[{index}]",
                    node_id,
                )
                final_class = None
                break
            final_class = next_class

        gloss = lexeme.get("gloss")
        if gloss is not None and gloss != root.gloss:
            self._error(
                "lexeme_gloss_mismatch",
                f"lexeme gloss {gloss!r} does not match lexicon gloss "
                f"{root.gloss!r} for root {root.form!r}",
                f"{path}.gloss",
                node_id,
            )
        return root, final_class

    # ------------------------------------------------------------------
    # Reference resolution
    # ------------------------------------------------------------------
    def _check_reference(
        self,
        ref: dict[str, Any],
        path: str,
        *,
        clause: dict[str, Any],
        frame: PredicateFrame | None,
        subject_role: str | None,
        subject_arg: dict[str, Any] | None,
        role: str,
    ) -> None:
        node_id = self._node_id(ref)
        source = ref.get("source")
        resolution = ref.get("resolution")
        if not isinstance(source, dict) or not isinstance(resolution, dict):
            return
        resolved_ref = (
            self.resolved_nodes_by_id.get(node_id)
            if isinstance(node_id, str)
            else None
        )
        if resolved_ref is None:
            resolved_ref = ref

        clusivity = ref.get("clusivity")
        if clusivity != _UNSPEC:
            if (
                source.get("kind") != "pronoun"
                or source.get("pronoun") != "first"
                or ref.get("number") != "plural"
            ):
                self._error(
                    "invalid_clusivity",
                    "clusivity is licensed only on first-person plural mirasoni",
                    f"{path}.clusivity",
                    node_id,
                )

        if source.get("kind") == "tag":
            source_tag = source.get("tag")
            if resolution.get("kind") != "tag" or resolution.get("tag") != source_tag:
                self._error(
                    "invalid_tag_resolution",
                    "standalone reference tag must resolve with kind 'tag' to the "
                    "same tag",
                    f"{path}.resolution",
                    node_id,
                )
            if source_tag not in self.tag_bindings:
                self._error(
                    "missing_tag_binding",
                    f"reference tag re{{{source_tag}}} has no tagged entity mention "
                    "in this document",
                    path,
                    node_id,
                )
            self.final_resolutions[node_id or path] = copy.deepcopy(resolution)
            return

        if source.get("kind") != "pronoun":
            return

        pronoun = source.get("pronoun")
        res_kind = resolution.get("kind")
        if pronoun == "interrogative":
            if res_kind != "unresolved":
                self._error(
                    "invalid_interrogative_resolution",
                    "kaveso is a question variable and must use an unresolved "
                    "resolution",
                    f"{path}.resolution",
                    node_id,
                )
            else:
                # §6.1: unresolved explicit=False is an error state after
                # checking. Record the question variable as a deliberate
                # checker-recognized marker in the resolved copy only.
                interrogative_resolution = {
                    "kind": "unresolved",
                    "explicit": True,
                }
                resolved_ref["resolution"] = interrogative_resolution
                self.final_resolutions[node_id or path] = copy.deepcopy(
                    interrogative_resolution
                )
            return

        if pronoun in {"first", "second"}:
            expected_person = "first" if pronoun == "first" else "second"
            if res_kind == "deictic":
                if resolution.get("person") != expected_person:
                    self._error(
                        "invalid_deictic_resolution",
                        f"{pronoun}-person pronoun must resolve deictically to "
                        f"{expected_person} person",
                        f"{path}.resolution",
                        node_id,
                    )
            elif res_kind == "unresolved":
                if resolution.get("explicit") is not True:
                    self._error(
                        "invalid_deictic_resolution",
                        f"{pronoun}-person pronoun is inherently deictic; use "
                        "re{unresolved} explicitly to mark it unresolved",
                        f"{path}.resolution",
                        node_id,
                    )
            elif res_kind == "tag":
                tag = resolution.get("tag")
                if tag not in self.tag_bindings:
                    self._error(
                        "missing_tag_binding",
                        f"reference tag re{{{tag}}} has no tagged entity mention "
                        "in this document",
                        path,
                        node_id,
                    )
            else:
                self._error(
                    "invalid_deictic_resolution",
                    f"{pronoun}-person pronoun resolution must be deictic, tag, "
                    "or explicit unresolved",
                    f"{path}.resolution",
                    node_id,
                )
            self.final_resolutions[node_id or path] = copy.deepcopy(resolution)
            return

        if pronoun not in {"third", "reflexive", "reciprocal"}:
            return

        if res_kind == "tag":
            tag = resolution.get("tag")
            if tag not in self.tag_bindings:
                self._error(
                    "missing_tag_binding",
                    f"reference tag re{{{tag}}} has no tagged entity mention in "
                    "this document",
                    path,
                    node_id,
                )
            self.final_resolutions[node_id or path] = copy.deepcopy(resolution)
            return

        if res_kind == "deictic":
            self._error(
                "invalid_deictic_resolution",
                f"{pronoun} pronoun cannot resolve deictically",
                f"{path}.resolution",
                node_id,
            )
            self.final_resolutions[node_id or path] = copy.deepcopy(resolution)
            return

        if res_kind == "antecedent":
            target = resolution.get("target")
            entry = (
                self.nodes_by_id.get(target) if isinstance(target, str) else None
            )
            if entry is not None and _is_valid_antecedent_target(entry[1]):
                target_node = entry[1]
                if pronoun == "reflexive":
                    subject_target = self._valid_subject_target(
                        subject_arg, exclude_id=node_id
                    )
                    if subject_target is None or target != subject_target:
                        self._error(
                            "invalid_antecedent_target",
                            "reflexive pronoun must resolve to the event's "
                            "subject-role argument",
                            f"{path}.resolution.target",
                            node_id,
                        )
                elif pronoun == "reciprocal":
                    subject_target = self._valid_subject_target(
                        subject_arg, exclude_id=node_id
                    )
                    if (
                        subject_target is None
                        or target != subject_target
                        or not self._is_plural_argument(subject_arg)
                    ):
                        self._error(
                            "invalid_reciprocal_antecedent",
                            "reciprocal pronoun must resolve to a plural event "
                            "subject-role argument",
                            f"{path}.resolution.target",
                            node_id,
                        )
                elif not self._number_compatible(ref.get("number"), target_node):
                    self._error(
                        "invalid_antecedent_target",
                        f"reference number {ref.get('number')!r} is incompatible "
                        f"with antecedent {target!r}",
                        f"{path}.resolution.target",
                        node_id,
                    )
            self.final_resolutions[node_id or path] = copy.deepcopy(resolution)
            return

        if res_kind == "unresolved":
            if resolution.get("explicit") is True:
                self.final_resolutions[node_id or path] = copy.deepcopy(resolution)
                return

            new_resolution: dict[str, Any] | None = None
            if pronoun == "reflexive":
                target = self._valid_subject_target(
                    subject_arg, exclude_id=node_id
                )
                if target is None:
                    self._error(
                        "dangling_reference",
                        "reflexive pronoun has no accessible subject antecedent",
                        path,
                        node_id,
                    )
                else:
                    new_resolution = {"kind": "antecedent", "target": target}
            elif pronoun == "reciprocal":
                if not self._is_plural_argument(subject_arg):
                    self._error(
                        "invalid_reciprocal_antecedent",
                        "reciprocal pronoun requires a plural subject antecedent",
                        path,
                        node_id,
                    )
                else:
                    target = self._valid_subject_target(
                        subject_arg, exclude_id=node_id
                    )
                    if target is None:
                        self._error(
                            "dangling_reference",
                            "reciprocal pronoun subject is not a referential antecedent target",
                            path,
                            node_id,
                        )
                    else:
                        new_resolution = {"kind": "antecedent", "target": target}
            else:  # third person
                candidates = self._accessible_third_person_candidates(
                    clause, ref
                )
                if not candidates:
                    self._error(
                        "dangling_reference",
                        "third-person pronoun has no accessible antecedent; add a "
                        "document tag or re{unresolved}",
                        path,
                        node_id,
                    )
                elif len(candidates) > 1:
                    tags = ", ".join(f"re{{{tag}}}" for tag, _node in candidates)
                    self._error(
                        "ambiguous_reference",
                        f"third-person pronoun has multiple accessible antecedents: {tags}",
                        path,
                        node_id,
                    )
                else:
                    _tag, target_node = candidates[0]
                    target_id = self._node_id(target_node)
                    if target_id is not None:
                        new_resolution = {
                            "kind": "antecedent",
                            "target": target_id,
                        }

            if new_resolution is not None:
                resolved_ref["resolution"] = new_resolution
                self.final_resolutions[node_id or path] = copy.deepcopy(new_resolution)
            else:
                self.final_resolutions[node_id or path] = copy.deepcopy(resolution)
            return

    @staticmethod
    def _valid_subject_target(
        subject_arg: dict[str, Any] | None,
        *,
        exclude_id: str | None = None,
    ) -> str | None:
        if not _is_valid_antecedent_target(subject_arg) or not isinstance(subject_arg, dict):
            return None
        target = subject_arg.get("id")
        if not isinstance(target, str):
            return None
        if exclude_id is not None and target == exclude_id:
            return None
        return target

    @staticmethod
    def _is_plural_argument(node: dict[str, Any] | None) -> bool:
        if not isinstance(node, dict):
            return False
        node_type = node.get("node_type")
        if node_type == "entity":
            return node.get("features", {}).get("number") == "plural"
        if node_type == "reference":
            return node.get("number") == "plural"
        if node_type == "group":
            members = node.get("members")
            return (
                node.get("operator") == "conjunction"
                and isinstance(members, list)
                and len(members) >= 2
            )
        return False

    def _accessible_third_person_candidates(
        self,
        clause: dict[str, Any],
        ref: dict[str, Any],
    ) -> list[tuple[str, dict[str, Any]]]:
        clause_id = self._node_id(clause)
        if clause_id is None:
            return []
        current_order = self.clause_order_index.get(clause_id)
        if current_order is None:
            return []
        ref_number = ref.get("number")
        candidates: list[tuple[str, dict[str, Any]]] = []
        for tag in sorted(self.tag_bindings):
            _binding_path, binding_node, binding_clause = self.tag_bindings[tag]
            if binding_clause is None:
                continue
            binding_order = self.clause_order_index.get(binding_clause)
            if binding_order is None or binding_order >= current_order:
                continue
            if not self._number_compatible(ref_number, binding_node):
                continue
            candidates.append((tag, binding_node))
        return candidates

    @staticmethod
    def _number_compatible(
        reference_number: Any, candidate: dict[str, Any]
    ) -> bool:
        if not isinstance(reference_number, str) or reference_number == _UNSPEC:
            return True
        candidate_number: Any = _UNSPEC
        if candidate.get("node_type") == "entity":
            candidate_number = candidate.get("features", {}).get("number", _UNSPEC)
        if not isinstance(candidate_number, str) or candidate_number == _UNSPEC:
            return True
        return candidate_number == reference_number

    def _check_reference_cycles(self) -> None:
        references = {
            node_id: node
            for node_id, (_path, node) in self.nodes_by_id.items()
            if node.get("node_type") == "reference"
        }
        # Functional graph (at most one outgoing antecedent per node): once a
        # chain's outcome is known, nodes on it never need to be re-walked.
        finished: set[str] = set()
        for start_id in references:
            if start_id in finished:
                continue
            seen: list[str] = []
            position: dict[str, int] = {}
            current: str | None = start_id
            while isinstance(current, str) and current in references:
                if current in finished:
                    break
                if current in position:
                    cycle_start = position[current]
                    cycle = seen[cycle_start:]
                    for cycle_id in cycle:
                        self._error(
                            "cyclic_reference",
                            "antecedent reference resolution forms a cycle: "
                            + " -> ".join(cycle + [current]),
                            self.nodes_by_id[cycle_id][0],
                            cycle_id,
                        )
                    break
                position[current] = len(seen)
                seen.append(current)
                resolution = references[current].get("resolution")
                if not isinstance(resolution, dict):
                    break
                if resolution.get("kind") != "antecedent":
                    break
                target = resolution.get("target")
                current = target if isinstance(target, str) else None
            finished.update(seen)

    # ------------------------------------------------------------------
    # Document-local contradictions
    # ------------------------------------------------------------------
    def _check_contradictions(self) -> None:
        clauses = list(self._iter_asserted_clauses())
        seen_formulas: dict[tuple[Any, ...], tuple[str, str | None]] = {}
        for path, clause in clauses:
            event = clause.get("event")
            if not isinstance(event, dict):
                continue
            formula = self._clause_formula(clause, event)
            conflicting = self._conflicting_seen(formula, seen_formulas)
            if conflicting is not None:
                other_path, _other_id = conflicting
                self._error(
                    "contradiction",
                    "asserted clause contradicts the clause at " + other_path,
                    path,
                    self._node_id(clause),
                )
            seen_formulas.setdefault(formula, (path, self._node_id(clause)))

    def _iter_asserted_clauses(
        self,
        value: Any | None = None,
        path: str = "$.sentences",
    ) -> Iterable[tuple[str, dict[str, Any]]]:
        if value is None:
            value = self.ast.get("sentences", [])
        if not isinstance(value, list):
            return
        for index, item in enumerate(value):
            item_path = f"{path}[{index}]"
            if not isinstance(item, dict):
                continue
            node_type = item.get("node_type")
            if node_type in _CLAUSE_NODE_TYPES:
                if item.get("clause_type") == "assertion":
                    yield item_path, item
            elif node_type == "group":
                if item.get("operator") == "conjunction":
                    members = item.get("members", [])
                    if isinstance(members, list):
                        yield from self._iter_asserted_clauses(
                            members, f"{item_path}.members"
                        )

    def _conflicting_seen(
        self,
        formula: tuple[Any, ...],
        seen: Mapping[tuple[Any, ...], tuple[str, str | None]],
    ) -> tuple[str, str | None] | None:
        complement = self._negate_formula(formula)
        if complement in seen:
            return seen[complement]
        # Necessary P and necessary not-P are inconsistent under the bounded
        # serial modal reading used by the checker.
        if formula and formula[0] == "box":
            boxed_complement = ("box", self._negate_formula(formula[1]))
            if boxed_complement in seen:
                return seen[boxed_complement]
        return None

    def _clause_formula(
        self, clause: dict[str, Any], event: dict[str, Any]
    ) -> tuple[Any, ...]:
        expression: tuple[Any, ...] = ("event", self._event_signature(event))
        scope = clause.get("operator_scope", [])
        if not isinstance(scope, list):
            scope = []
        for operator in reversed(scope):
            if operator == "negation":
                expression = self._negate_formula(expression)
            elif operator == "modality":
                modality = clause.get("modality")
                if modality == "necessary":
                    expression = ("box", expression)
                elif modality == "possible":
                    expression = ("diamond", expression)
        return expression

    def _negate_formula(self, expression: tuple[Any, ...]) -> tuple[Any, ...]:
        operator = expression[0]
        if operator == "not":
            return expression[1]
        if operator == "event":
            return ("not", expression)
        if operator == "box":
            return ("diamond", self._negate_formula(expression[1]))
        if operator == "diamond":
            return ("box", self._negate_formula(expression[1]))
        return ("not", expression)

    def _event_signature(self, event: dict[str, Any]) -> tuple[Any, ...]:
        predicate = event.get("predicate", {})
        predicate_key = (
            predicate.get("root"),
            tuple(predicate.get("derivations", [])),
        )
        roles = event.get("roles", {})
        roles_key: list[tuple[str, tuple[Any, ...]]] = []
        if isinstance(roles, dict):
            for role in sorted(roles):
                roles_key.append(
                    (role, self._argument_signature(roles[role], set()))
                )
        return (
            predicate_key,
            tuple(roles_key),
            event.get("tense"),
            event.get("aspect"),
        )

    def _argument_signature(
        self,
        node: Any,
        seen: set[str],
    ) -> tuple[Any, ...]:
        if not isinstance(node, dict):
            return ("invalid", repr(node))
        node_type = node.get("node_type")
        if node_type in {"entity", "name", "literal"}:
            tag = node.get("tag")
            if isinstance(tag, str):
                # Tagged head mentions share tag-based identity, matching the
                # solver term key (mentions sharing a tag are coreferential;
                # distinct tags remain distinct even with identical descriptions).
                return ("tag", tag)
        if node_type == "entity":
            modifiers = node.get("modifiers", [])
            modifier_keys = tuple(
                (m.get("root"), tuple(m.get("derivations", [])))
                for m in modifiers
                if isinstance(m, dict)
            )
            features = node.get("features", {})
            feature_key = tuple(
                (key, features.get(key))
                for key in sorted(features)
                if isinstance(features, dict)
            )
            return (
                "entity",
                node.get("head", {}).get("root"),
                tuple(node.get("head", {}).get("derivations", [])),
                feature_key,
                modifier_keys,
            )
        if node_type == "name":
            transliteration = node.get("transliteration")
            scheme = (
                transliteration.get("scheme")
                if isinstance(transliteration, dict)
                else None
            )
            return (
                "name",
                node.get("original"),
                node.get("script"),
                node.get("entity_type"),
                node.get("gender"),
                scheme,
            )
        if node_type == "literal":
            return ("literal", node.get("text"), node.get("language"))
        if node_type == "reference":
            # Follow reference/tag/antecedent chains iteratively so long chains
            # never exhaust Python's call stack, and unwrap to the target's
            # signature so P(tag) and P(entity) share one argument signature.
            cacheable = not seen
            path_ids: list[str] = []

            def finish(sig: tuple[Any, ...]) -> tuple[Any, ...]:
                if cacheable:
                    for rid in path_ids:
                        self._signature_cache[rid] = sig
                return sig

            local_seen = set(seen)
            current: dict[str, Any] = node
            while isinstance(current, dict) and current.get("node_type") == "reference":
                cid = self._node_id(current)
                if cacheable and cid is not None and cid in self._signature_cache:
                    return finish(self._signature_cache[cid])
                if cid is not None:
                    if cid in local_seen:
                        return ("reference-cycle", cid)
                    local_seen.add(cid)
                    path_ids.append(cid)
                resolution = self.final_resolutions.get(
                    cid or "", current.get("resolution", {})
                )
                if not isinstance(resolution, dict):
                    return finish(("reference-unresolved", cid))
                kind = resolution.get("kind")
                if kind == "antecedent":
                    target = resolution.get("target")
                    target_entry = (
                        self.nodes_by_id.get(target)
                        if isinstance(target, str)
                        else None
                    )
                    if target_entry is None:
                        return finish(("antecedent", target))
                    current = target_entry[1]
                    continue
                if kind == "tag":
                    tag = resolution.get("tag")
                    binding = (
                        self.tag_bindings.get(tag)
                        if isinstance(tag, str)
                        else None
                    )
                    if binding is None:
                        return finish(("tag", tag))
                    current = binding[1]
                    continue
                if kind == "deictic":
                    return finish(
                        (
                            "deictic",
                            resolution.get("person"),
                            current.get("number"),
                            current.get("clusivity"),
                        )
                    )
                if kind == "unresolved":
                    # Explicitly unresolved references have per-occurrence
                    # identity: two unresolved mentions are not assumed to
                    # corefer, so they cannot create false contradictions.
                    source = current.get("source", {})
                    return finish(
                        (
                            "unresolved",
                            cid,
                            source.get("pronoun") if isinstance(source, dict) else None,
                            current.get("number"),
                        )
                    )
                return finish(("reference", kind))
            return finish(self._argument_signature(current, local_seen))
        if node_type == "group":
            members = node.get("members", [])
            member_keys: tuple[Any, ...] = ()
            if isinstance(members, list):
                member_keys = tuple(
                    self._argument_signature(member, seen)
                    for member in members
                )
            return ("group", node.get("operator"), member_keys)
        if node_type == "time":
            return (
                "time",
                node.get("kind"),
                node.get("value"),
                node.get("unit"),
            )
        if node_type == "quantity":
            return (
                "quantity",
                node.get("kind"),
                node.get("value"),
                node.get("upper"),
                node.get("unit"),
            )
        if node_type == "unspec":
            if node.get("category") == "role":
                # Absent optional role slots carry no referent and match any
                # other absent slot of the same role kind for signature purposes.
                return ("unspec", "role")
            # An explicitly unspecified entity (vesaso) or other value has its
            # own per-mention identity rather than a shared rigid constant.
            return ("unspec", node.get("category"), self._node_id(node))
        if node_type == "proposition":
            event = node.get("event")
            return (
                "proposition",
                node.get("clause_type"),
                node.get("polarity"),
                node.get("modality"),
                tuple(node.get("operator_scope", [])),
                self._event_signature(event) if isinstance(event, dict) else None,
            )
        return ("node", node_type, node.get("id"))


def _is_referential_group(node: dict[str, Any]) -> bool:
    """True when a group contains only argument nodes, never clause nodes."""

    stack: list[Any] = [node]
    seen: set[int] = set()
    while stack:
        item = stack.pop()
        if not isinstance(item, dict):
            return False
        marker = id(item)
        if marker in seen:
            continue
        seen.add(marker)
        node_type = item.get("node_type")
        if node_type in {"sentence", "proposition"}:
            return False
        if node_type == "group":
            members = item.get("members")
            if not isinstance(members, list) or len(members) < 2:
                return False
            stack.extend(members)
        elif node_type not in {
            "entity",
            "name",
            "literal",
            "reference",
            "time",
            "quantity",
            "unspec",
        }:
            return False
    return True


def _is_valid_antecedent_target(node: Any) -> bool:
    if not (
        isinstance(node, dict)
        and node.get("node_type") in _REFERENTIAL_NODE_TYPES
        and isinstance(node.get("id"), str)
    ):
        return False
    if node.get("node_type") == "group":
        return _is_referential_group(node)
    return True


def _walk_typed_nodes(
    value: Any,
    path: str = "$",
) -> Iterable[tuple[str, dict[str, Any]]]:
    stack: list[tuple[str, Any]] = [(path, value)]
    while stack:
        current_path, item = stack.pop()
        if isinstance(item, dict):
            if isinstance(item.get("node_type"), str):
                yield current_path, item
            children = [
                (f"{current_path}.{key}", child) for key, child in item.items()
            ]
            for child_path, child in reversed(children):
                stack.append((child_path, child))
        elif isinstance(item, list):
            for index in range(len(item) - 1, -1, -1):
                stack.append((f"{current_path}[{index}]", item[index]))


def _index_nodes_by_id(value: Any) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for _path, node in _walk_typed_nodes(value):
        node_id = node.get("id")
        if isinstance(node_id, str):
            result[node_id] = node
    return result


def check_ast(
    ast: Any,
    *,
    lexicon: Lexicon | None = None,
) -> CheckResult:
    """Check a canonical AST with the bounded v0.2 logic checker."""

    return LogicChecker(lexicon).check(ast)


def check_text(
    text: str,
    *,
    lexicon: Lexicon | None = None,
    **parser_kwargs: Any,
) -> CheckResult:
    """Parse *text* and check the resulting canonical AST.

    ``parser_kwargs`` are forwarded to :class:`interlingua.parser.Parser`
    (for example ``footnote_definitions`` or ``entity_table``).
    """

    from .parser import Parser

    parser_keys = {
        "engine",
        "footnote_definitions",
        "entity_table",
        "document_id",
    }
    unknown_keys = set(parser_kwargs) - parser_keys
    if unknown_keys:
        raise TypeError(
            "unexpected keyword argument(s) for check_text: "
            + ", ".join(sorted(str(key) for key in unknown_keys))
        )
    parser_options = {
        key: value for key, value in parser_kwargs.items() if key != "document_id"
    }
    document_id = parser_kwargs.get("document_id")
    parser = Parser(lexicon=lexicon, **parser_options)
    ast = parser.parse(text, document_id=document_id)
    return LogicChecker(parser.lexicon).check(ast)
