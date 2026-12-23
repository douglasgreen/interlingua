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
    ASTValidationError,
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
        if result.resolved_ast is None:  # pragma: no cover - guaranteed by raise_for_errors
            raise LogicError("logic checker did not produce a resolved AST")
        return result.resolved_ast, checker.lexicon
    try:
        validate_ast(ast)
    except (ASTValidationError, RecursionError) as exc:
        raise LogicError(f"AST failed schema validation: {exc}") from exc
    if not isinstance(ast, dict):
        raise LogicError("AST must be a JSON object")
    try:
        return copy.deepcopy(ast), checker.lexicon
    except RecursionError as exc:
        raise SolverExportError("AST nesting exceeds solver export copy limit") from exc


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
    if isinstance(derivations, list) and derivations:
        symbol += "_" + "_".join(str(item) for item in derivations)
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", symbol)
    if not cleaned or cleaned[0].isdigit():
        cleaned = "x_" + cleaned
    if len(cleaned) > 48:
        digest = hashlib.sha256(symbol.encode("utf-8")).hexdigest()[:10]
        cleaned = cleaned[:37] + "_" + digest
    return cleaned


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
        local_seen = set(seen) if seen is not None else set()
        current: Mapping[str, Any] = node

        # Follow reference chains iteratively and unwrap to the target term.
        while isinstance(current, Mapping) and current.get("node_type") == "reference":
            current_id = (
                current.get("id") if isinstance(current.get("id"), str) else None
            )
            if current_id is not None:
                if current_id in local_seen:
                    return ("reference-cycle", current_id)
                local_seen.add(current_id)
            resolution = current.get("resolution", {})
            if not isinstance(resolution, Mapping):
                return ("reference", current_id)
            kind = resolution.get("kind")
            if kind == "antecedent":
                target = resolution.get("target")
                target_node = (
                    self.nodes_by_id.get(target)
                    if isinstance(target, str)
                    else None
                )
                if target_node is None:
                    return ("antecedent", str(target))
                current = target_node
                continue
            if kind == "tag":
                tag = resolution.get("tag")
                binding = (
                    self.tag_bindings.get(tag)
                    if isinstance(tag, str)
                    else None
                )
                if binding is None:
                    return ("tag", str(tag))
                current = binding
                continue
            if kind == "deictic":
                return (
                    "deictic",
                    resolution.get("person"),
                    current.get("number"),
                    current.get("clusivity"),
                )
            if kind == "unresolved":
                # Unresolved references are not forced coreferential with one
                # another in external solvers.
                return ("unresolved", current_id)
            return ("reference", str(kind), current_id)

        node_type = current.get("node_type")
        node_id = current.get("id") if isinstance(current.get("id"), str) else None

        if node_type in {"entity", "name", "literal"}:
            tag = current.get("tag")
            if isinstance(tag, str):
                return ("tag", tag)

        if node_type == "entity":
            head = current.get("head", {})
            features = current.get("features", {})
            feature_key = ()
            if isinstance(features, Mapping):
                feature_key = tuple(
                    (str(key), features.get(key)) for key in sorted(features, key=str)
                )
            modifiers = current.get("modifiers", [])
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
            transliteration = current.get("transliteration")
            scheme = (
                transliteration.get("scheme")
                if isinstance(transliteration, Mapping)
                else None
            )
            return (
                "name",
                current.get("original"),
                current.get("script"),
                current.get("entity_type"),
                current.get("gender"),
                scheme,
            )
        if node_type == "literal":
            return ("literal", current.get("text"), current.get("language"))
        if node_type == "group":
            members = current.get("members", [])
            member_keys = ()
            if isinstance(members, list):
                member_keys = tuple(
                    self.semantic_key(member, local_seen)
                    for member in members
                    if isinstance(member, Mapping)
                )
            return ("group", current.get("operator"), member_keys)
        if node_type == "time":
            return (
                "time",
                current.get("kind"),
                current.get("value"),
                current.get("unit"),
            )
        if node_type == "quantity":
            return (
                "quantity",
                current.get("kind"),
                current.get("value"),
                current.get("upper"),
                current.get("unit"),
            )
        if node_type == "unspec":
            if current.get("category") == "role":
                return ("unspec", "role", current.get("detail"))
            return ("unspec", current.get("category"), node_id)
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
            if operator == "conjunction":
                # A conjunction asserts each of its asserted members even if a
                # sibling (such as a question or command) is not asserted.
                formulas = [formula for formula in member_formulas if formula is not None]
                if not formulas:
                    yield None
                elif len(formulas) == 1:
                    yield formulas[0]
                else:
                    yield render_group("and", formulas)
            elif operator == "disjunction":
                # Skipping non-asserted disjuncts would change disjunctive
                # truth conditions, so disjunctions with non-assertions are skipped.
                if any(formula is None for formula in member_formulas):
                    yield None
                else:
                    formulas = [
                        formula for formula in member_formulas if formula is not None
                    ]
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
    try:
        builder = _collect_terms(resolved, lex)
    except RecursionError as exc:
        raise SolverExportError(
            "AST nesting depth exceeds solver export recursion limit"
        ) from exc
    return resolved, lex, builder


def _validate_extra_assertions(extra_assertions: Iterable[str]) -> list[str]:
    if isinstance(extra_assertions, (str, bytes)):
        raise SolverExportError(
            "extra_assertions must be an iterable of SMT-LIB expressions, "
            "not a single string"
        )
    cleaned: list[str] = []
    try:
        items = list(extra_assertions)
    except TypeError as exc:
        raise SolverExportError("extra_assertions must be an iterable") from exc
    for index, item in enumerate(items):
        if not isinstance(item, str) or not item.strip():
            raise SolverExportError(
                f"extra_assertions[{index}] must be a non-empty SMT-LIB string"
            )
        cleaned.append(item.strip())
    return cleaned


def _validate_extra_clauses(extra_clauses: Iterable[str]) -> list[str]:
    if isinstance(extra_clauses, (str, bytes)):
        raise SolverExportError(
            "extra_clauses must be an iterable of Prolog clause strings, "
            "not a single string"
        )
    try:
        items = list(extra_clauses)
    except TypeError as exc:
        raise SolverExportError("extra_clauses must be an iterable") from exc
    cleaned: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, str) or not item.strip():
            raise SolverExportError(
                f"extra_clauses[{index}] must be a non-empty Prolog clause string"
            )
        cleaned.append(item.strip())
    return cleaned


def _comment_metadata(resolved: Mapping[str, Any]) -> str:
    ast_version = json.dumps(str(resolved.get("ast_version")), ensure_ascii=True)
    lexicon_version = json.dumps(
        str(resolved.get("lexicon_version")), ensure_ascii=True
    )
    return f"AST version {ast_version}; lexicon {lexicon_version}"


def export_smtlib(
    ast: Any,
    *,
    lexicon: Lexicon | None = None,
    check: bool = True,
    extra_assertions: Iterable[str] = (),
) -> str:
    """Export a checked canonical AST as an SMT-LIB 2 script (QF_UF).

    This function is opt-in and has no side effects. With ``check=True``
    (default) the AST must pass the bounded logic checker before export.
    ``extra_assertions`` supplies optional domain SMT-LIB expressions that are
    wrapped in ``(assert ...)`` and emitted before ``(check-sat)``.
    """

    extras = _validate_extra_assertions(extra_assertions)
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
    skipped_comments: list[str] = []
    for index, formula in enumerate(
        _iter_clause_formula_items(
            resolved.get("sentences", []), render_clause, render_group
        )
    ):
        if formula is not None:
            assertions.append(formula)
        else:
            skipped_comments.append(
                f"; skipped non-asserted sentence item {index}"
            )

    lines: list[str] = [
        "; Generated by interlingua.solvers.export_smtlib",
        "; " + _comment_metadata(resolved),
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
    lines.extend(skipped_comments)
    for formula in assertions:
        lines.append(f"(assert {formula})")
    for extra in extras:
        lines.append(f"(assert {extra})")
    if not assertions and not extras:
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
    extra_clauses: Iterable[str] = (),
) -> str:
    """Export a checked canonical AST as deterministic Prolog facts.

    This function is opt-in and has no side effects. With ``check=True``
    (default) the AST must pass the bounded logic checker before export.
    ``extra_clauses`` supplies optional domain Prolog clauses (for example a
    ``prove/1`` rule for ``possible/1`` or ``necessary/1``) emitted after the
    generated facts.
    """

    extras = _validate_extra_clauses(extra_clauses)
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
        "% " + _comment_metadata(resolved),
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
    lines.extend(extras)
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
    extra_assertions: Iterable[str] = (),
) -> str:
    """Optionally load the SMT-LIB export into Z3 and return sat/unsat/unknown.

    Raises :class:`SolverUnavailableError` when ``z3-solver`` is not installed.
    ``extra_assertions`` supplies domain SMT-LIB expressions (wrapped in
    ``assert``) evaluated in the same symbol context as the AST export.
    """

    try:
        import z3  # type: ignore[import-not-found]
    except Exception as exc:  # pragma: no cover - optional dependency
        raise SolverUnavailableError(
            "z3 is not installed; install the optional 'solvers' extra "
            "(z3-solver) to call solve_with_z3"
        ) from exc
    script = export_smtlib(
        ast, lexicon=lexicon, check=check, extra_assertions=extra_assertions
    )
    try:
        assertions = z3.parse_smt2_string(script)
        solver = z3.Solver()
        solver.add(assertions)
        result = solver.check()
    except Exception as exc:
        raise SolverExportError(f"Z3 failed to process exported SMT-LIB: {exc}") from exc
    if result == z3.sat:
        return "sat"
    if result == z3.unsat:
        return "unsat"
    return "unknown"
