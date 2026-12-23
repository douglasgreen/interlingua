"""Opt-in export adapters for external solvers (SMT-LIB 2 and Prolog).

The bounded checker in :mod:`interlingua.logic` is always the primary gate.
These adapters are never invoked implicitly; callers explicitly export a
checked AST when a domain application wants stronger external rules or
solving. Exported formulas represent only asserted clauses; questions and
commands are declared but not asserted.

``unspec`` values are never dropped or defaulted: they remain explicit
constants/atoms in the exported representation.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any, Iterable, Mapping

from .ast import validate_ast
from .errors import (
    LogicError,
    SolverExportError,
    SolverUnavailableError,
)
from .lexicon import Lexicon, PredicateFrame
from .logic import LogicChecker

_UNSPEC = "unspec"


def _walk_typed_nodes(
    value: Any,
    path: str = "$",
) -> Iterable[tuple[str, dict[str, Any]]]:
    if isinstance(value, dict):
        if isinstance(value.get("node_type"), str):
            yield path, value
        for key, item in value.items():
            yield from _walk_typed_nodes(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk_typed_nodes(item, f"{path}[{index}]")


def _index_by_id(ast: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for _path, node in _walk_typed_nodes(ast):
        node_id = node.get("id")
        if isinstance(node_id, str):
            result[node_id] = node
    return result


def _tag_bindings(ast: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    bindings: dict[str, dict[str, Any]] = {}
    for _path, node in _walk_typed_nodes(ast):
        if node.get("node_type") in {"entity", "name", "literal"}:
            tag = node.get("tag")
            if isinstance(tag, str) and tag not in bindings:
                bindings[tag] = node
    return bindings


def _prepare_export(
    ast: Any,
    lexicon: Lexicon | None,
    *,
    check: bool,
) -> tuple[dict[str, Any], Lexicon]:
    checker = LogicChecker(lexicon)
    if check:
        result = checker.check(ast)
        result.raise_for_errors()
        assert result.resolved_ast is not None
        return result.resolved_ast, checker.lexicon
    try:
        validate_ast(ast)
    except Exception as exc:
        raise LogicError(f"AST failed schema validation: {exc}") from exc
    if not isinstance(ast, dict):
        raise LogicError("AST must be a JSON object")
    return copy.deepcopy(ast), checker.lexicon


def _event_frame(
    lexicon: Lexicon,
    event: Mapping[str, Any],
    event_id: str | None,
) -> PredicateFrame:
    predicate = event.get("predicate", {})
    root_form = predicate.get("root") if isinstance(predicate, Mapping) else None
    root = lexicon.roots.get(root_form) if isinstance(root_form, str) else None
    if root is None:
        raise SolverExportError(
            f"cannot resolve predicate root {root_form!r} for event {event_id!r}"
        )
    if root.predicate_frame is None:
        raise SolverExportError(
            f"predicate root {root_form!r} has no predicate frame for event {event_id!r}"
        )
    return root.predicate_frame


def _predicate_symbol(event: Mapping[str, Any]) -> str:
    predicate = event.get("predicate", {})
    root = str(predicate.get("root", "unknown"))
    derivations = predicate.get("derivations", [])
    symbol = f"pred_{root}"
    if derivations:
        symbol += "_" + "_".join(str(item) for item in derivations)
    return _sanitize_identifier(symbol)


def _sanitize_identifier(value: str, *, max_length: int = 48) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", value)
    if not cleaned or cleaned[0].isdigit():
        cleaned = "x_" + cleaned
    return cleaned[:max_length]


class _TermBuilder:
    """Map AST argument nodes to stable semantic solver terms."""

    def __init__(self, ast: Mapping[str, Any]) -> None:
        self.ast = ast
        self.nodes_by_id = _index_by_id(ast)
        self.tag_bindings = _tag_bindings(ast)
        self.key_to_symbol: dict[tuple[Any, ...], str] = {}
        self.symbol_to_description: dict[str, str] = {}
        self.predicates: dict[str, tuple[int, list[str]]] = {}
        self.events: list[tuple[str, str, list[tuple[str, str]], str, str]] = []

    def semantic_key(
        self,
        node: Mapping[str, Any],
        seen: set[str] | None = None,
    ) -> tuple[Any, ...]:
        if seen is None:
            seen = set()
        node_type = node.get("node_type")
        node_id = node.get("id")

        if node_type in {"entity", "name", "literal"}:
            tag = node.get("tag")
            if isinstance(tag, str):
                return ("tag", tag)

        if node_type == "reference":
            if node_id in seen:
                return ("reference-cycle", node_id)
            next_seen = set(seen)
            if isinstance(node_id, str):
                next_seen.add(node_id)
            resolution = node.get("resolution", {})
            if not isinstance(resolution, Mapping):
                return ("reference", resolution)
            kind = resolution.get("kind")
            if kind == "antecedent":
                target = resolution.get("target")
                target_node = (
                    self.nodes_by_id.get(target)
                    if isinstance(target, str)
                    else None
                )
                if target_node is not None:
                    return self.semantic_key(target_node, next_seen)
                return ("antecedent", target)
            if kind == "tag":
                tag = resolution.get("tag")
                binding = (
                    self.tag_bindings.get(tag)
                    if isinstance(tag, str)
                    else None
                )
                if binding is not None:
                    return self.semantic_key(binding, next_seen)
                return ("tag", tag)
            if kind == "deictic":
                return (
                    "deictic",
                    resolution.get("person"),
                    node.get("number"),
                    node.get("clusivity"),
                )
            if kind == "unresolved":
                source = node.get("source", {})
                pronoun = source.get("pronoun") if isinstance(source, Mapping) else None
                return (
                    "unresolved",
                    pronoun,
                    node.get("number"),
                    node.get("clusivity"),
                    resolution.get("explicit"),
                )
            return ("reference", kind)

        if node_type == "entity":
            head = node.get("head", {})
            features = node.get("features", {})
            feature_key = ()
            if isinstance(features, Mapping):
                feature_key = tuple(
                    (key, features.get(key)) for key in sorted(features)
                )
            modifiers = node.get("modifiers", [])
            modifier_key = ()
            if isinstance(modifiers, list):
                modifier_key = tuple(
                    (
                        modifier.get("root"),
                        tuple(modifier.get("derivations", [])),
                    )
                    for modifier in modifiers
                    if isinstance(modifier, Mapping)
                )
            return (
                "entity",
                head.get("root") if isinstance(head, Mapping) else None,
                tuple(head.get("derivations", []))
                if isinstance(head, Mapping)
                else (),
                feature_key,
                modifier_key,
            )
        if node_type == "name":
            transliteration = node.get("transliteration")
            scheme = (
                transliteration.get("scheme")
                if isinstance(transliteration, Mapping)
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
        if node_type == "group":
            members = node.get("members", [])
            member_keys = ()
            if isinstance(members, list):
                member_keys = tuple(
                    self.semantic_key(member, seen)
                    for member in members
                    if isinstance(member, Mapping)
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
            return ("unspec", node.get("category"), node.get("detail"))
        return (str(node_type), node_id)

    def term_symbol(
        self,
        node: Mapping[str, Any],
        seen: set[str] | None = None,
    ) -> str:
        key = self.semantic_key(node, seen)
        existing = self.key_to_symbol.get(key)
        if existing is not None:
            return existing
        readable = _readable_slug(key)
        digest = hashlib.sha256(
            json.dumps(key, ensure_ascii=False, sort_keys=True, default=str).encode(
                "utf-8"
            )
        ).hexdigest()[:8]
        symbol = f"arg_{readable}_{digest}" if readable else f"arg_{digest}"
        self.key_to_symbol[key] = symbol
        self.symbol_to_description[symbol] = json.dumps(
            key, ensure_ascii=False, sort_keys=True, default=str
        )
        return symbol

    def register_event(
        self,
        event: Mapping[str, Any],
        lexicon: Lexicon,
    ) -> tuple[str, list[tuple[str, str]], str, str]:
        event_id = event.get("id")
        frame = _event_frame(lexicon, event, event_id if isinstance(event_id, str) else None)
        roles = event.get("roles", {})
        if not isinstance(roles, Mapping):
            raise SolverExportError(f"event {event_id!r} has invalid roles")
        role_arguments: list[tuple[str, str]] = []
        for role in frame.role_rank:
            if role not in roles:
                raise SolverExportError(
                    f"event {event_id!r} is missing frame role {role!r}"
                )
            argument = roles[role]
            if not isinstance(argument, Mapping):
                raise SolverExportError(
                    f"event {event_id!r} role {role!r} is not an argument node"
                )
            role_arguments.append((role, self.term_symbol(argument)))
        predicate_symbol = _predicate_symbol(event)
        arity = len(frame.role_rank)
        existing = self.predicates.get(predicate_symbol)
        if existing is not None and existing[0] != arity:
            raise SolverExportError(
                f"predicate symbol {predicate_symbol!r} has conflicting arities"
            )
        self.predicates[predicate_symbol] = (arity, list(frame.role_rank))
        tense = str(event.get("tense", _UNSPEC))
        aspect = str(event.get("aspect", _UNSPEC))
        self.events.append(
            (
                str(event_id) if isinstance(event_id, str) else "event_?",
                predicate_symbol,
                role_arguments,
                tense,
                aspect,
            )
        )
        return predicate_symbol, role_arguments, tense, aspect


def _readable_slug(key: tuple[Any, ...]) -> str:
    parts: list[str] = []
    for item in key[:2]:
        if isinstance(item, str):
            parts.append(_sanitize_identifier(item, max_length=16))
    slug = "_".join(part for part in parts if part)
    return slug[:32]


def _collect_terms(
    ast: Mapping[str, Any],
    lexicon: Lexicon,
) -> _TermBuilder:
    builder = _TermBuilder(ast)
    for _path, node in _walk_typed_nodes(ast):
        if node.get("node_type") == "event":
            builder.register_event(node, lexicon)
    return builder


def _iter_clause_formula_items(
    items: Any,
    render_clause,
    render_group,
) -> Iterable[str | None]:
    """Return one formula (or None for non-assertions) per sentence item."""

    if not isinstance(items, list):
        return
    for item in items:
        if not isinstance(item, Mapping):
            yield None
            continue
        node_type = item.get("node_type")
        if node_type in {"sentence", "proposition"}:
            yield render_clause(item)
        elif node_type == "group":
            operator = item.get("operator")
            members = item.get("members", [])
            if not isinstance(members, list):
                yield None
                continue
            member_formulas = list(
                _iter_clause_formula_items(members, render_clause, render_group)
            )
            if any(formula is None for formula in member_formulas):
                yield None
                continue
            formulas = [formula for formula in member_formulas if formula is not None]
            if operator == "conjunction":
                yield render_group("and", formulas)
            elif operator == "disjunction":
                yield render_group("or", formulas)
            else:
                yield None
        else:
            yield None


def _clause_ops(clause: Mapping[str, Any]) -> list[str]:
    scope = clause.get("operator_scope", [])
    if not isinstance(scope, list):
        return []
    modality = clause.get("modality")
    ops: list[str] = []
    for operator in reversed(scope):
        if operator == "negation":
            ops.append("not")
        elif operator == "modality":
            if modality == "necessary":
                ops.append("necessary")
            elif modality == "possible":
                ops.append("possible")
    return ops


def _export_code(ast: Any, lexicon: Lexicon | None, check: bool):
    resolved, lex = _prepare_export(ast, lexicon, check=check)
    builder = _collect_terms(resolved, lex)
    return resolved, lex, builder


def export_smtlib(
    ast: Any,
    *,
    lexicon: Lexicon | None = None,
    check: bool = True,
) -> str:
    """Export a checked canonical AST as an SMT-LIB 2 script (QF_UF).

    This function is opt-in and has no side effects. With ``check=True``
    (default) the AST must pass the bounded logic checker before export.
    """

    resolved, _lex, builder = _export_code(ast, lexicon, check)

    def render_clause(clause: Mapping[str, Any]) -> str | None:
        if clause.get("clause_type") != "assertion":
            return None
        event = clause.get("event")
        if not isinstance(event, Mapping):
            return None
        predicate_symbol = _predicate_symbol(event)
        predicate = builder.predicates.get(predicate_symbol)
        if predicate is None:
            return None
        _arity, role_order = predicate
        roles = event.get("roles", {})
        if not isinstance(roles, Mapping):
            return None
        terms: list[str] = []
        for role in role_order:
            argument = roles.get(role)
            if not isinstance(argument, Mapping):
                return None
            terms.append(builder.term_symbol(argument))
        atom = (
            f"({predicate_symbol}"
            + (" " + " ".join(terms) if terms else "")
            + ")"
        )
        for op in _clause_ops(clause):
            atom = f"({op} {atom})"
        return atom

    def render_group(operator: str, members: list[str]) -> str:
        return f"({operator} {' '.join(members)})"

    assertions: list[str] = []
    for formula in _iter_clause_formula_items(
        resolved.get("sentences", []), render_clause, render_group
    ):
        if formula is not None:
            assertions.append(formula)

    lines: list[str] = [
        "; Generated by interlingua.solvers.export_smtlib",
        f"; AST version {resolved.get('ast_version')}; lexicon "
        f"{resolved.get('lexicon_version')}",
        "(set-logic QF_UF)",
        "(declare-sort Arg 0)",
        "(declare-fun possible (Bool) Bool)",
        "(declare-fun necessary (Bool) Bool)",
    ]
    for predicate_symbol in sorted(builder.predicates):
        arity, roles = builder.predicates[predicate_symbol]
        arg_sorts = " ".join(["Arg"] * arity)
        lines.append(f"; {predicate_symbol}: roles {', '.join(roles)}")
        lines.append(f"(declare-fun {predicate_symbol} ({arg_sorts}) Bool)")
    for symbol in sorted(builder.symbol_to_description):
        lines.append(f"; {symbol} = {builder.symbol_to_description[symbol]}")
        lines.append(f"(declare-const {symbol} Arg)")
    for formula in assertions:
        lines.append(f"(assert {formula})")
    if not assertions:
        lines.append("; no asserted clauses exported")
    lines.append("(check-sat)")
    return "\n".join(lines) + "\n"


def _prolog_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _prolog_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def export_prolog(
    ast: Any,
    *,
    lexicon: Lexicon | None = None,
    check: bool = True,
) -> str:
    """Export a checked canonical AST as deterministic Prolog facts.

    This function is opt-in and has no side effects. With ``check=True``
    (default) the AST must pass the bounded logic checker before export.
    """

    resolved, _lex, builder = _export_code(ast, lexicon, check)

    def render_atom(clause: Mapping[str, Any]) -> str | None:
        event = clause.get("event")
        if not isinstance(event, Mapping):
            return None
        predicate_symbol = _predicate_symbol(event)
        predicate = builder.predicates.get(predicate_symbol)
        if predicate is None:
            return None
        _arity, role_order = predicate
        roles = event.get("roles", {})
        if not isinstance(roles, Mapping):
            return None
        role_terms: list[str] = []
        for role in role_order:
            argument = roles.get(role)
            if not isinstance(argument, Mapping):
                return None
            role_terms.append(
                f"{_prolog_quote(role)}-{_prolog_quote(builder.term_symbol(argument))}"
            )
        atom = (
            f"event({_prolog_quote(predicate_symbol)}, "
            f"[{', '.join(role_terms)}])"
        )
        for op in _clause_ops(clause):
            atom = f"{op}({atom})"
        return atom

    def render_clause(clause: Mapping[str, Any]) -> str | None:
        if clause.get("clause_type") != "assertion":
            return None
        return render_atom(clause)

    def render_group(operator: str, members: list[str]) -> str:
        return f"{operator}([{', '.join(members)}])"

    formula_items = list(
        _iter_clause_formula_items(
            resolved.get("sentences", []), render_clause, render_group
        )
    )

    lines: list[str] = [
        "% Generated by interlingua.solvers.export_prolog",
        f"% AST version {resolved.get('ast_version')}; lexicon "
        f"{resolved.get('lexicon_version')}",
    ]
    for symbol in sorted(builder.symbol_to_description):
        lines.append(
            f"arg({_prolog_quote(symbol)}, "
            f"{_prolog_string(builder.symbol_to_description[symbol])})."
        )
    for predicate_symbol in sorted(builder.predicates):
        _arity, roles = builder.predicates[predicate_symbol]
        lines.append(
            f"predicate({_prolog_quote(predicate_symbol)}, "
            f"[{', '.join(_prolog_quote(role) for role in roles)}])."
        )
    for event_id, predicate_symbol, role_arguments, tense, aspect in builder.events:
        role_pairs = ", ".join(
            f"{_prolog_quote(role)}-{_prolog_quote(symbol)}"
            for role, symbol in role_arguments
        )
        lines.append(
            f"event({_prolog_quote(event_id)}, "
            f"{_prolog_quote(predicate_symbol)}, [{role_pairs}], "
            f"{_prolog_quote(tense)}, {_prolog_quote(aspect)})."
        )
    sentences = resolved.get("sentences", [])
    for index, formula in enumerate(formula_items):
        item = sentences[index] if isinstance(sentences, list) and index < len(sentences) else {}
        item_id = item.get("id") if isinstance(item, Mapping) else None
        if formula is None:
            lines.append(
                f"% skipped non-asserted sentence item {index}"
            )
            continue
        clause_id = item_id if isinstance(item_id, str) else f"item{index}"
        lines.append(
            f"asserted({_prolog_quote(clause_id)}, {formula})."
        )
    return "\n".join(lines) + "\n"


def z3_available() -> bool:
    """Return whether the optional ``z3`` Python package is importable."""

    try:
        __import__("z3")
    except Exception:
        return False
    return True


def solve_with_z3(
    ast: Any,
    *,
    lexicon: Lexicon | None = None,
    check: bool = True,
) -> str:
    """Optionally load the SMT-LIB export into Z3 and return sat/unsat/unknown.

    Raises :class:`SolverUnavailableError` when ``z3-solver`` is not installed.
    """

    try:
        import z3  # type: ignore[import-not-found]
    except Exception as exc:  # pragma: no cover - optional dependency
        raise SolverUnavailableError(
            "z3 is not installed; install the optional 'solvers' extra "
            "(z3-solver) to call solve_with_z3"
        ) from exc
    script = export_smtlib(ast, lexicon=lexicon, check=check)
    assertions = z3.parse_smt2_string(script)
    solver = z3.Solver()
    solver.add(assertions)
    result = solver.check()
    if result == z3.sat:
        return "sat"
    if result == z3.unsat:
        return "unsat"
    return "unknown"
