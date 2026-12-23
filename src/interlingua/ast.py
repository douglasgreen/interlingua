"""Canonical semantic AST constants and JSON Schema validation.

The project ships the AST schema as a JSON Schema draft 2020-12 document in
``docs/spec/v0.2/ast.schema.json``. This module implements the subset of JSON
Schema draft 2020-12 keywords used by the AST and lexicon schemas so validation
does not require an external dependency:

``type``, ``const``, ``enum``, ``pattern``, ``minLength``, ``maxLength``,
``minItems``, ``maxItems``, ``uniqueItems``, ``items``, ``properties``,
``patternProperties``, ``additionalProperties``, ``required``,
``propertyNames``, ``minProperties``, ``maxProperties``, ``$ref`` (local
``#/...`` references), ``allOf``, ``anyOf``, and ``oneOf``.

Combinators and ``$ref`` apply alongside their sibling validation keywords, per
draft 2020-12. Boolean and numeric values are kept distinct for ``const``,
``enum``, and ``uniqueItems``. ``pattern`` and ``patternProperties`` use
ECMA-262 non-multiline ``$`` end-of-input semantics (translated to ``\\Z``).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from .errors import ASTValidationError

AST_VERSION = "0.2"
LANG_VERSION = "0.2"

PACKAGE_DATA_DIR = Path(__file__).resolve().parent / "data"
_PACKAGED_AST_SCHEMA = PACKAGE_DATA_DIR / "spec" / "v0.2" / "ast.schema.json"
REPO_ROOT = Path(__file__).resolve().parents[2]
AST_SCHEMA_PATH = (
    _PACKAGED_AST_SCHEMA
    if _PACKAGED_AST_SCHEMA.is_file()
    else REPO_ROOT / "docs" / "spec" / "v0.2" / "ast.schema.json"
)


def load_ast_schema(path: str | Path | None = None) -> dict[str, Any]:
    """Load the checked-in AST schema (or *path* if supplied)."""

    resolved = Path(path) if path is not None else AST_SCHEMA_PATH
    try:
        with resolved.open("r", encoding="utf-8") as handle:
            schema = json.load(handle)
    except OSError as exc:
        raise ASTValidationError(f"cannot read AST schema {resolved}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ASTValidationError(f"invalid JSON in AST schema {resolved}: {exc}") from exc
    if not isinstance(schema, dict):
        raise ASTValidationError(f"{resolved}: AST schema must be a JSON object")
    return schema


def validate_json_schema(
    value: Any, schema: Mapping[str, Any]
) -> None:
    """Validate *value* against a JSON Schema mapping in the supported subset.

    Raises :class:`ASTValidationError` with the offending JSON path on failure.
    """

    if not isinstance(schema, Mapping):
        raise ASTValidationError("schema must be a JSON Schema object")
    root_schema = schema if isinstance(schema, dict) else dict(schema)
    _Validator(root_schema).validate(value, root_schema, "$")


def validate_ast(
    ast: Any,
    *,
    schema: Mapping[str, Any] | None = None,
    schema_path: str | Path | None = None,
) -> None:
    """Validate *ast* against the v0.2 AST schema (or a supplied *schema*).

    Raises :class:`ASTValidationError` with the offending JSON path on failure.
    """

    if schema is None:
        root_schema: Mapping[str, Any] = load_ast_schema(schema_path)
    elif isinstance(schema, Mapping):
        root_schema = schema if isinstance(schema, dict) else dict(schema)
    else:
        raise ASTValidationError("schema must be a JSON Schema object")
    _Validator(root_schema).validate(ast, root_schema, "$")


@lru_cache(maxsize=256)
def _compile_pattern(pattern: str) -> re.Pattern[str]:
    """Compile a regex pattern with ECMA-262 non-multiline ``$`` semantics."""

    if not isinstance(pattern, str):
        raise ValueError(f"schema pattern must be a string, got {pattern!r}")
    if "(?m" in pattern or "(?im" in pattern:
        return re.compile(pattern)
    out: list[str] = []
    in_class = False
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "\\" and i + 1 < len(pattern):
            out.append(pattern[i : i + 2])
            i += 2
            continue
        if ch == "[" and not in_class:
            in_class = True
        elif ch == "]" and in_class:
            in_class = False
        elif ch == "$" and not in_class:
            out.append(r"\Z")
            i += 1
            continue
        out.append(ch)
        i += 1
    return re.compile("".join(out))


def _json_equal(a: Any, b: Any) -> bool:
    """JSON value equality (booleans are distinct from numbers)."""

    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        return set(a.keys()) == set(b.keys()) and all(
            _json_equal(a[k], b[k]) for k in a
        )
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(
            _json_equal(x, y) for x, y in zip(a, b)
        )
    return False


class _Validator:
    def __init__(self, root_schema: Mapping[str, Any]) -> None:
        self.root_schema = root_schema

    def _fail(self, path: str, message: str) -> None:
        raise ASTValidationError(f"{path}: {message}")

    def _resolve_ref(self, ref: Any) -> Mapping[str, Any]:
        if not isinstance(ref, str) or not ref.startswith("#/"):
            self._fail("$", f"unsupported schema $ref {ref!r}")
        target: Any = self.root_schema
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, Mapping) or part not in target:
                self._fail("$", f"unresolvable schema $ref {ref!r}")
            target = target[part]
        if not isinstance(target, Mapping):
            self._fail("$", f"schema $ref {ref!r} is not an object")
        return target

    def validate(self, value: Any, schema: Any, path: str) -> None:
        if schema is True or schema == {}:
            return
        if schema is False:
            self._fail(path, "no value is permitted here")
        if not isinstance(schema, Mapping):
            self._fail(path, "invalid schema node")

        # Applicators ($ref and combinators) validate independently and do NOT
        # suppress sibling keywords in draft 2020-12.
        if "$ref" in schema:
            self.validate(value, self._resolve_ref(schema["$ref"]), path)

        if "allOf" in schema:
            for option in schema["allOf"]:
                self.validate(value, option, path)

        if "anyOf" in schema:
            matched = False
            for option in schema["anyOf"]:
                try:
                    self.validate(value, option, path)
                    matched = True
                    break
                except ASTValidationError:
                    continue
            if not matched:
                self._fail(path, "value did not match any anyOf branch")

        if "oneOf" in schema:
            matches = 0
            for option in schema["oneOf"]:
                try:
                    self.validate(value, option, path)
                except ASTValidationError:
                    continue
                matches += 1
            if matches != 1:
                self._fail(
                    path,
                    f"expected exactly one oneOf branch to match, matched {matches}",
                )

        if "const" in schema and not _json_equal(value, schema["const"]):
            self._fail(path, f"expected constant {schema['const']!r}, got {value!r}")

        if "enum" in schema:
            enum = schema["enum"]
            if not isinstance(enum, list) or not any(
                _json_equal(value, item) for item in enum
            ):
                self._fail(path, f"value {value!r} is not in enum {enum!r}")

        if "type" in schema:
            expected = schema["type"]
            if isinstance(expected, list):
                if not any(self._matches_type(value, t) for t in expected):
                    self._fail(path, f"expected type {expected!r}, got {type(value).__name__}")
            elif not self._matches_type(value, expected):
                self._fail(path, f"expected type {expected!r}, got {type(value).__name__}")

        if isinstance(value, str):
            if "minLength" in schema:
                if len(value) < schema["minLength"]:
                    self._fail(
                        path,
                        f"string length {len(value)} is less than minLength "
                        f"{schema['minLength']}",
                    )
            if "maxLength" in schema and len(value) > schema["maxLength"]:
                self._fail(path, f"string length {len(value)} exceeds maxLength")
            if "pattern" in schema:
                try:
                    compiled = _compile_pattern(schema["pattern"])
                except (re.error, ValueError) as exc:
                    self._fail(path, f"invalid schema pattern: {exc}")
                if compiled.search(value) is None:
                    self._fail(
                        path,
                        f"string {value!r} does not match pattern {schema['pattern']!r}",
                    )

        if isinstance(value, list):
            if "minItems" in schema and len(value) < schema["minItems"]:
                self._fail(path, f"array has fewer than {schema['minItems']} items")
            if "maxItems" in schema and len(value) > schema["maxItems"]:
                self._fail(path, f"array has more than {schema['maxItems']} items")
            if schema.get("uniqueItems"):
                for i, item in enumerate(value):
                    for j in range(i):
                        if _json_equal(item, value[j]):
                            self._fail(path, f"array items {j} and {i} are duplicates")
            item_schema = schema.get("items")
            if item_schema is not None:
                for index, item in enumerate(value):
                    self.validate(item, item_schema, f"{path}[{index}]")

        if isinstance(value, Mapping):
            if "minProperties" in schema and len(value) < schema["minProperties"]:
                self._fail(path, f"object has fewer than {schema['minProperties']} properties")
            if "maxProperties" in schema and len(value) > schema["maxProperties"]:
                self._fail(path, f"object has more than {schema['maxProperties']} properties")

            for required_key in schema.get("required", []):
                if required_key not in value:
                    self._fail(path, f"missing required property {required_key!r}")

            properties = schema.get("properties", {})
            if not isinstance(properties, Mapping):
                properties = {}
            pattern_props = schema.get("patternProperties", {})
            if not isinstance(pattern_props, Mapping):
                pattern_props = {}
            additional = schema.get("additionalProperties", True)

            for key, item in value.items():
                key_str = str(key)
                child_path = f"{path}.{key_str}"
                matched = False
                if key in properties:
                    matched = True
                    self.validate(item, properties[key], child_path)
                for pattern, subschema in pattern_props.items():
                    try:
                        compiled = _compile_pattern(pattern)
                    except (re.error, ValueError) as exc:
                        self._fail(path, f"invalid patternProperties key: {exc}")
                    if compiled.search(key_str) is not None:
                        matched = True
                        self.validate(item, subschema, child_path)
                if matched:
                    continue
                if additional is False:
                    self._fail(path, f"additional property {key!r} is not allowed")
                if isinstance(additional, Mapping):
                    self.validate(item, additional, child_path)

            if "propertyNames" in schema:
                for key in value:
                    self.validate(str(key), schema["propertyNames"], f"{path}.<key>")

    @staticmethod
    def _matches_type(value: Any, expected: Any) -> bool:
        if expected == "object":
            return isinstance(value, Mapping)
        if expected == "array":
            return isinstance(value, list)
        if expected == "string":
            return isinstance(value, str)
        if expected == "boolean":
            return isinstance(value, bool)
        if expected == "null":
            return value is None
        if expected == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if expected == "integer":
            if isinstance(value, bool):
                return False
            if isinstance(value, int):
                return True
            return isinstance(value, float) and value.is_integer()
        return False
