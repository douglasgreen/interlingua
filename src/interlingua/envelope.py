"""Document envelope (sidecar) schema, validation, and serialization.

Plain prose remains the source of truth; the optional JSON/YAML sidecar
records versions, source language/defaults, the entity table, parser/checker
warnings, explicit ``unspec`` paths, and references to the shared AST schema
(spec v0.2 §4.5, §7). JSON works with the standard library only; YAML requires
the optional ``PyYAML`` dependency.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from .ast import AST_VERSION, LANG_VERSION, validate_json_schema
from .errors import ASTValidationError, EnvelopeError, StructuralError
from .structures import NameMapping, parse_entity_table

ENVELOPE_VERSION = "0.2"
ENVELOPE_SCHEMA_URI = "urn:interlingua:envelope:0.2"
AST_SCHEMA_URI = "urn:interlingua:ast:0.2"

_PACKAGE_DATA_DIR = Path(__file__).resolve().parent / "data"
_PACKAGED_ENVELOPE_SCHEMA = (
    _PACKAGE_DATA_DIR / "spec" / "v0.2" / "envelope.schema.json"
)
_REPO_ROOT = Path(__file__).resolve().parents[2]
ENVELOPE_SCHEMA_PATH = (
    _PACKAGED_ENVELOPE_SCHEMA
    if _PACKAGED_ENVELOPE_SCHEMA.is_file()
    else _REPO_ROOT / "docs" / "spec" / "v0.2" / "envelope.schema.json"
)

_REGISTER_VALUES = frozenset({"unspec", "informal", "formal", "honorific"})
_WARNING_SOURCES = frozenset({"parser", "checker", "envelope", "translation"})


def load_envelope_schema(path: str | Path | None = None) -> dict[str, Any]:
    """Load the checked-in envelope schema (or *path* if supplied)."""

    resolved = Path(path) if path is not None else ENVELOPE_SCHEMA_PATH
    try:
        with resolved.open("r", encoding="utf-8") as handle:
            schema = json.load(handle)
    except OSError as exc:
        raise EnvelopeError(
            f"cannot read envelope schema {resolved}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise EnvelopeError(
            f"invalid JSON in envelope schema {resolved}: {exc}"
        ) from exc
    if not isinstance(schema, dict):
        raise EnvelopeError(f"{resolved}: envelope schema must be a JSON object")
    return schema


def _name_mapping_to_dict(mapping: NameMapping) -> dict[str, str]:
    """Serialize a validated :class:`NameMapping` using minimal fields."""

    result: dict[str, str] = {"original": mapping.original}
    if mapping.script != "unspec":
        result["script"] = mapping.script
    if mapping.entity_type != "unspec":
        result["type"] = mapping.entity_type
    if mapping.gender != "unspec":
        result["gender"] = mapping.gender
    if mapping.transliteration != "unspec":
        result["transliteration"] = mapping.transliteration
    return result


def normalize_entity_table(
    entity_table: Mapping[str, Any] | None,
) -> dict[str, dict[str, str]]:
    """Validate and canonicalize an entity table for the envelope."""

    if entity_table is None:
        return {}
    try:
        parsed = parse_entity_table(entity_table)
    except StructuralError as exc:
        raise EnvelopeError(f"invalid entity table: {exc}") from exc
    return {
        surface: _name_mapping_to_dict(mapping)
        for surface, mapping in parsed.items()
    }


def _normalize_document_defaults(defaults: Mapping[str, Any] | None) -> dict[str, str]:
    if defaults is None:
        return {"register": "unspec", "domain": "unspec"}
    if not isinstance(defaults, Mapping):
        raise EnvelopeError("document_defaults must be an object")
    unknown = set(defaults) - {"register", "domain"}
    if unknown:
        raise EnvelopeError(
            "unknown document_defaults field(s): "
            + ", ".join(sorted(str(key) for key in unknown))
        )
    register = defaults.get("register", "unspec")
    domain = defaults.get("domain", "unspec")
    if register not in _REGISTER_VALUES:
        raise EnvelopeError(f"invalid document_defaults.register {register!r}")
    if not isinstance(domain, str) or not domain:
        raise EnvelopeError("document_defaults.domain must be a non-empty string or 'unspec'")
    return {"register": register, "domain": domain}


def _normalize_warning(warning: Any, *, default_source: str = "envelope") -> dict[str, Any]:
    if isinstance(warning, Mapping):
        record = dict(warning)
    elif all(
        hasattr(warning, attr) for attr in ("code", "message", "path")
    ):
        record = {
            "source": default_source,
            "code": warning.code,
            "message": warning.message,
            "path": warning.path,
        }
        node_id = getattr(warning, "node_id", None)
        if node_id is not None:
            record["node_id"] = node_id
    else:
        raise EnvelopeError(
            "warnings must be mappings or diagnostics with code/message/path"
        )
    record.setdefault("source", default_source)
    if record["source"] not in _WARNING_SOURCES:
        raise EnvelopeError(f"invalid warning source {record['source']!r}")
    if not isinstance(record.get("code"), str) or not record["code"]:
        raise EnvelopeError("warning code must be a non-empty string")
    if not isinstance(record.get("message"), str) or not record["message"]:
        raise EnvelopeError("warning message must be a non-empty string")
    return record


def diagnostic_to_warning(
    diagnostic: Any,
    *,
    source: str = "checker",
    severity: str | None = None,
) -> dict[str, Any]:
    """Convert a checker/parser ``Diagnostic`` into an envelope warning."""

    record: dict[str, Any] = {
        "source": source,
        "code": getattr(diagnostic, "code", None),
        "message": getattr(diagnostic, "message", None),
    }
    path = getattr(diagnostic, "path", None)
    if path is not None:
        record["path"] = path
    node_id = getattr(diagnostic, "node_id", None)
    if node_id is not None:
        record["node_id"] = node_id
    if severity is not None:
        record["severity"] = severity
    return _normalize_warning(record, default_source=source)


def validate_envelope(
    envelope: Any,
    *,
    schema: Mapping[str, Any] | None = None,
    schema_path: str | Path | None = None,
) -> None:
    """Validate a document envelope against the v0.2 envelope schema.

    Raises :class:`EnvelopeError` with a diagnostic-style message on failure.
    """

    if schema is None:
        root_schema: Mapping[str, Any] = load_envelope_schema(schema_path)
    elif isinstance(schema, Mapping):
        root_schema = schema if isinstance(schema, dict) else dict(schema)
    else:
        raise EnvelopeError("schema must be a JSON Schema object")
    try:
        validate_json_schema(envelope, root_schema)
    except ASTValidationError as exc:
        raise EnvelopeError(f"envelope failed schema validation: {exc}") from exc
    if not isinstance(envelope, Mapping):
        raise EnvelopeError("envelope must be a JSON object")
    # Semantic validation beyond JSON Schema: Unicode name-token grammar,
    # exact original spelling constraints, and normalized entity mappings.
    try:
        parse_entity_table(envelope["entity_table"])
    except StructuralError as exc:
        raise EnvelopeError(f"invalid entity table: {exc}") from exc


def build_envelope(
    *,
    lexicon_version: str,
    source_language: str = "unspec",
    document_defaults: Mapping[str, Any] | None = None,
    entity_table: Mapping[str, Any] | None = None,
    warnings: Iterable[Any] = (),
    unspec_paths: Iterable[str] = (),
    document_id: str | None = None,
    lang_version: str = LANG_VERSION,
    ast_version: str = AST_VERSION,
    ast_schema: str = AST_SCHEMA_URI,
) -> dict[str, Any]:
    """Build and validate a canonical document envelope.

    ``warnings`` may contain mappings or objects with ``code``/``message``/
    ``path`` attributes (such as checker diagnostics). ``unspec_paths`` are
    deduplicated in input order.
    """

    defaults = _normalize_document_defaults(document_defaults)
    normalized_warnings = [
        _normalize_warning(item, default_source="translation")
        for item in warnings
    ]
    paths: list[str] = []
    seen_paths: set[str] = set()
    for path in unspec_paths:
        if not isinstance(path, str) or not path:
            raise EnvelopeError("unspec_paths entries must be non-empty strings")
        if path not in seen_paths:
            seen_paths.add(path)
            paths.append(path)

    envelope: dict[str, Any] = {}
    if document_id is not None:
        envelope["document_id"] = document_id
    envelope.update(
        {
            "envelope_version": ENVELOPE_VERSION,
            "lang_version": lang_version,
            "ast_version": ast_version,
            "lexicon_version": lexicon_version,
            "ast_schema": ast_schema,
            "source_language": source_language,
            "document_defaults": defaults,
            "entity_table": normalize_entity_table(entity_table),
            "warnings": normalized_warnings,
            "unspec_paths": paths,
        }
    )
    validate_envelope(envelope)
    return envelope


def envelope_from_check_result(
    check_result: Any,
    *,
    lexicon_version: str,
    source_language: str = "unspec",
    document_defaults: Mapping[str, Any] | None = None,
    entity_table: Mapping[str, Any] | None = None,
    warnings: Iterable[Any] = (),
    document_id: str | None = None,
) -> dict[str, Any]:
    """Build an envelope from a passing/failing :class:`CheckResult`.

    Checker warnings become envelope warnings; checker ``unspec_paths`` are
    preserved. Errors are intentionally *not* written into the envelope
    warnings; callers should handle a failed check separately.
    """

    combined_warnings = list(warnings)
    for diagnostic in getattr(check_result, "warnings", ()):
        combined_warnings.append(diagnostic_to_warning(diagnostic, source="checker"))
    unspec_paths = getattr(check_result, "unspec_paths", ())
    return build_envelope(
        lexicon_version=lexicon_version,
        source_language=source_language,
        document_defaults=document_defaults,
        entity_table=entity_table,
        warnings=combined_warnings,
        unspec_paths=unspec_paths,
        document_id=document_id,
    )


def parser_options_from_envelope(envelope: Mapping[str, Any]) -> dict[str, Any]:
    """Return ``Parser`` options contributed by a validated envelope."""

    validate_envelope(envelope)
    options: dict[str, Any] = {
        "entity_table": dict(envelope["entity_table"]),
    }
    document_id = envelope.get("document_id")
    if document_id is not None:
        options["document_id"] = document_id
    return options


def _import_yaml() -> Any:
    try:
        import yaml  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise EnvelopeError(
            "YAML envelope support requires the optional 'PyYAML' dependency "
            "(install interlingua[yaml])"
        ) from exc
    return yaml


def loads_envelope(text: str, *, format: str = "json") -> dict[str, Any]:
    """Parse and validate an envelope from JSON (or optional YAML) text."""

    if not isinstance(text, str):
        raise EnvelopeError("envelope text must be a string")
    normalized_format = format.lower()
    try:
        if normalized_format == "json":
            envelope = json.loads(text)
        elif normalized_format in {"yaml", "yml"}:
            yaml = _import_yaml()
            envelope = yaml.safe_load(text)
        else:
            raise EnvelopeError(
                f"unsupported envelope format {format!r}; expected json or yaml"
            )
    except EnvelopeError:
        raise
    except json.JSONDecodeError as exc:
        raise EnvelopeError(f"invalid envelope JSON: {exc}") from exc
    except Exception as exc:
        # PyYAML exposes YAMLError; avoid importing it in the JSON-only path.
        if exc.__class__.__name__ == "YAMLError":
            raise EnvelopeError(f"invalid envelope YAML: {exc}") from exc
        raise
    if not isinstance(envelope, dict):
        raise EnvelopeError("envelope must decode to a JSON/YAML object")
    validate_envelope(envelope)
    return envelope


def dumps_envelope(envelope: Mapping[str, Any], *, format: str = "json") -> str:
    """Validate and serialize an envelope as JSON (or optional YAML)."""

    validate_envelope(envelope)
    normalized_format = format.lower()
    if normalized_format == "json":
        return json.dumps(envelope, ensure_ascii=False, indent=2) + "\n"
    if normalized_format in {"yaml", "yml"}:
        yaml = _import_yaml()
        return yaml.safe_dump(
            dict(envelope), allow_unicode=True, sort_keys=False
        )
    raise EnvelopeError(
        f"unsupported envelope format {format!r}; expected json or yaml"
    )


def load_envelope(
    path: str | Path, *, format: str | None = None
) -> dict[str, Any]:
    """Load and validate an envelope file (JSON or optional YAML)."""

    resolved = Path(path)
    selected_format = format
    if selected_format is None:
        suffix = resolved.suffix.lower()
        selected_format = "yaml" if suffix in {".yaml", ".yml"} else "json"
    try:
        text = resolved.read_text(encoding="utf-8")
    except OSError as exc:
        raise EnvelopeError(f"cannot read envelope {resolved}: {exc}") from exc
    return loads_envelope(text, format=selected_format)


def save_envelope(
    envelope: Mapping[str, Any],
    path: str | Path,
    *,
    format: str | None = None,
) -> Path:
    """Validate and write an envelope file; returns the resolved path."""

    resolved = Path(path)
    selected_format = format
    if selected_format is None:
        suffix = resolved.suffix.lower()
        selected_format = "yaml" if suffix in {".yaml", ".yml"} else "json"
    try:
        resolved.write_text(
            dumps_envelope(envelope, format=selected_format), encoding="utf-8"
        )
    except OSError as exc:
        raise EnvelopeError(f"cannot write envelope {resolved}: {exc}") from exc
    return resolved
