"""Canonical semantic AST constants and JSON Schema validation.

The project ships the AST schema as a JSON Schema draft 2020-12 document in
``docs/spec/v0.1/ast.schema.json``. This module implements the small,
well-defined subset of JSON Schema used by that document so validation does
not require an external dependency.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

from .errors import ASTValidationError

AST_VERSION = "0.1"
LANG_VERSION = "0.1"

REPO_ROOT = Path(__file__).resolve().parents[2]
AST_SCHEMA_PATH = REPO_ROOT / "docs" / "spec" / "v0.1" / "ast.schema.json"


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


def validate_ast(
    ast: Any,
    *,
    schema: Mapping[str, Any] | None = None,
    schema_path: str | Path | None = None,
) -> None:
    """Validate *ast* against the v0.1 AST schema.

    Raises :class:`ASTValidationError` with the offending JSON path on failure.
    """

    if schema is None:
        root_schema = load_ast_schema(schema_path)
    else:
        root_schema = dict(schema)
    _Validator(root_schema).validate(ast, root_schema, "$")


class _Validator:
    def __init__(self, root_schema: Mapping[str, Any]) -> None:
        self.root_schema = root_schema

    def _fail(self, path: str, message: str) -> None:
        raise ASTValidationError(f"{path}: {message}")

    def _resolve_ref(self, ref: str) -> Mapping[str, Any]:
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

    def validate(self, value: Any, schema: Mapping[str, Any], path: str) -> None:
        if schema is True or schema == {}:
            return
        if schema is False:
            self._fail(path, "no value is permitted here")
        if not isinstance(schema, Mapping):
            self._fail(path, "invalid schema node")

        if "$ref" in schema:
            self.validate(value, self._resolve_ref(schema["$ref"]), path)
            return

        if "const" in schema and value != schema["const"]:
            self._fail(path, f"expected constant {schema['const']!r}, got {value!r}")

        if "enum" in schema:
            enum = schema["enum"]
            if not isinstance(enum, list) or value not in enum:
                self._fail(path, f"value {value!r} is not in enum {enum!r}")

        if "oneOf" in schema:
            matches: list[Mapping[str, Any]] = []
            for option in schema["oneOf"]:
                try:
                    self.validate(value, option, path)
                except ASTValidationError:
                    continue
                matches.append(option)
            if len(matches) != 1:
                self._fail(
                    path,
                    f"expected exactly one oneOf branch to match, matched {len(matches)}",
                )
            return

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
            return

        if "allOf" in schema:
            for option in schema["allOf"]:
                self.validate(value, option, path)
            return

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
            if "pattern" in schema and re.search(schema["pattern"], value) is None:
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
                        if item == value[j]:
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

            properties = schema.get("properties", {})
            if isinstance(properties, Mapping):
                for required_key in schema.get("required", []):
                    if required_key not in value:
                        self._fail(path, f"missing required property {required_key!r}")
                for key, item in value.items():
                    child_path = f"{path}.{key}"
                    if key in properties:
                        self.validate(item, properties[key], child_path)
                        continue
                    pattern_props = schema.get("patternProperties", {})
                    matched_pattern = False
                    if isinstance(pattern_props, Mapping):
                        for pattern, subschema in pattern_props.items():
                            if re.search(pattern, str(key)) is not None:
                                matched_pattern = True
                                self.validate(item, subschema, child_path)
                    if matched_pattern:
                        continue
                    additional = schema.get("additionalProperties", True)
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
            return isinstance(value, int) and not isinstance(value, bool)
        return False
