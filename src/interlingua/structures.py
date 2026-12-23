"""Structural names, foreign literals, reference tags, and name mappings.

Specification v0.1 §4.7: native vocabulary is ASCII, while structurally
delimited proper names and quoted foreign literals may retain arbitrary
Unicode. Structural spans are opaque and are never case-folded or inflected.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .errors import StructuralError

NAME_ATOM_PUNCTUATION = ("'", ".")
SCRIPT_RE = re.compile(r"^[A-Z][a-z]{3}$")
TAG_RE = re.compile(r"^[a-z][a-z0-9-]*$")
FOOTNOTE_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")

ENTITY_TYPE_VALUES = frozenset({"person", "place", "organization", "other", "unspec"})
GENDER_VALUES = frozenset({"feminine", "masculine", "neuter", "unspec"})
MAPPING_FIELDS = frozenset(
    {"original", "script", "type", "gender", "transliteration"}
)


def is_name_char(ch: str) -> bool:
    """True for Unicode L, M, or Nd characters permitted in name atoms."""

    if len(ch) != 1:
        return False
    category = unicodedata.category(ch)
    return category.startswith("L") or category.startswith("M") or category == "Nd"


def scan_name_token(text: str, start: int = 0) -> tuple[str, int]:
    """Scan a name-token starting at *start*.

    Grammar (spec §4.7)::

        name-atom  := (L | M | Nd)+ ( ( ' | . ) (L | M | Nd)+ )*
        name-token := name-atom ( '-' name-atom )*

    Returns ``(surface, end_index)`` with exact case and Unicode preserved.
    """

    if not isinstance(text, str):
        raise StructuralError("name token must be a string")
    n = len(text)
    if start < 0 or start >= n or not is_name_char(text[start]):
        raise StructuralError("expected a name token")

    def scan_atom(pos: int) -> int:
        if pos >= n or not is_name_char(text[pos]):
            raise StructuralError("name atom must begin with a letter, mark, or Nd digit")
        pos += 1
        while pos < n and is_name_char(text[pos]):
            pos += 1
        while pos < n and text[pos] in NAME_ATOM_PUNCTUATION:
            if pos + 1 < n and is_name_char(text[pos + 1]):
                pos += 2
                while pos < n and is_name_char(text[pos]):
                    pos += 1
            else:
                break
        return pos

    end = scan_atom(start)
    while end < n and text[end] == "-":
        if end + 1 < n and is_name_char(text[end + 1]):
            end = scan_atom(end + 1)
        else:
            raise StructuralError(
                "invalid hyphen in name token: hyphens must chain name atoms"
            )
    return text[start:end], end


def parse_name_token(token: str) -> str:
    """Validate that *token* is exactly one name-token and return it."""

    if not isinstance(token, str) or not token:
        raise StructuralError("name token must be a non-empty string")
    if any(ch.isspace() for ch in token):
        raise StructuralError(f"invalid name token {token!r}: whitespace is not allowed")
    surface, end = scan_name_token(token, 0)
    if end != len(token):
        raise StructuralError(
            f"invalid name token {token!r}: unexpected character at position {end}"
        )
    return surface


def scan_literal_token(text: str, start: int = 0) -> tuple[str, str, int]:
    """Scan and decode a ``la{...}`` token at *start*.

    Returns ``(decoded_text, raw_token, end_index)``. Native case folding is
    applied only to the ASCII ``la{`` introducer; the body is preserved exactly
    apart from ``\\\\`` -> ``\\`` and ``\\}`` -> ``}`` decoding.
    """

    if not isinstance(text, str):
        raise StructuralError("literal token must be a string")
    if start < 0 or start + 3 > len(text) or text[start : start + 3].lower() != "la{":
        raise StructuralError("expected a literal token beginning with 'la{'")
    i = start + 3
    n = len(text)
    decoded: list[str] = []
    while i < n:
        ch = text[i]
        if ch in "\r\n":
            raise StructuralError("line breaks are forbidden inside a foreign literal")
        if ch == "\\":
            if i + 1 < n and text[i + 1] in ("\\", "}"):
                decoded.append(text[i + 1])
                i += 2
                continue
            decoded.append("\\")
            i += 1
            continue
        if ch == "}":
            raw = text[start : i + 1]
            return "".join(decoded), raw, i + 1
        decoded.append(ch)
        i += 1
    raise StructuralError("unterminated foreign literal; expected closing '}'")


def parse_literal_token(token: str) -> str:
    """Parse a complete ``la{...}`` token and return its decoded text."""

    if not isinstance(token, str) or not token:
        raise StructuralError("literal token must be a non-empty string")
    if token[:3].lower() != "la{":
        raise StructuralError("literal token must have the form la{...}")
    decoded, _raw, end = scan_literal_token(token, 0)
    if end != len(token):
        raise StructuralError(
            f"invalid literal token: unexpected trailing content at position {end}"
        )
    return decoded


def encode_literal_token(text: str) -> str:
    """Encode exact Unicode *text* as a ``la{...}`` token.

    Backslash and ``}`` are escaped; line breaks are rejected because they are
    forbidden inside literals.
    """

    if not isinstance(text, str):
        raise StructuralError("literal text must be a string")
    if "\n" in text or "\r" in text:
        raise StructuralError("line breaks are forbidden inside a foreign literal")
    escaped = text.replace("\\", "\\\\").replace("}", "\\}")
    return "la{" + escaped + "}"


def scan_ref_tag(text: str, start: int = 0) -> tuple[str, str, int]:
    """Scan a ``re{<tag>}`` token at *start*.

    Returns ``(tag, raw_token, end_index)``. Tag values must match
    ``[a-z][a-z0-9-]*``; ``deictic`` and ``unresolved`` are valid reserved
    values under the same lexical shape.
    """

    if not isinstance(text, str):
        raise StructuralError("reference tag must be a string")
    if start < 0 or start + 3 > len(text) or text[start : start + 3].lower() != "re{":
        raise StructuralError("expected a reference tag beginning with 're{'")
    close = text.find("}", start + 3)
    if close == -1:
        raise StructuralError("unterminated reference tag; expected closing '}'")
    tag = text[start + 3 : close]
    if "\n" in tag or "\r" in tag:
        raise StructuralError("line breaks are forbidden inside a reference tag")
    if not TAG_RE.match(tag):
        raise StructuralError(
            f"invalid reference tag {tag!r}; expected pattern [a-z][a-z0-9-]*"
        )
    return tag, text[start : close + 1], close + 1


def parse_ref_tag(token: str) -> str:
    """Validate a complete ``re{<tag>}`` token and return the tag value."""

    if not isinstance(token, str) or not token:
        raise StructuralError("reference tag must be a non-empty string")
    if token[:3].lower() != "re{":
        raise StructuralError("reference tag must have the form re{<tag>}")
    tag, _raw, end = scan_ref_tag(token, 0)
    if end != len(token):
        raise StructuralError(
            f"invalid reference tag: unexpected trailing content at position {end}"
        )
    return tag


def parse_footnote_ref_at(text: str, start: int = 0) -> tuple[str, int]:
    """Parse ``[^n-<slug>]`` at *start* and return ``(slug, end_index)``."""

    prefix = "[^n-"
    if not isinstance(text, str) or not text.startswith(prefix, start):
        raise StructuralError("expected a name footnote reference [^n-<slug>]")
    close = text.find("]", start + len(prefix))
    if close == -1:
        raise StructuralError("unterminated name footnote reference")
    slug = text[start + len(prefix) : close]
    if "\n" in slug or "\r" in slug or not FOOTNOTE_SLUG_RE.match(slug):
        raise StructuralError(f"invalid name footnote slug {slug!r}")
    return slug, close + 1


@dataclass(frozen=True)
class NameMapping:
    """Entity-table/footnote mapping for a proper name surface form."""

    original: str
    script: str = "unspec"
    entity_type: str = "unspec"
    gender: str = "unspec"
    transliteration: str = "unspec"

    def __post_init__(self) -> None:
        if not isinstance(self.original, str) or not self.original:
            raise StructuralError("name mapping 'original' must be a non-empty string")
        if not isinstance(self.script, str) or (
            self.script != "unspec" and not SCRIPT_RE.match(self.script)
        ):
            raise StructuralError(
                "name mapping 'script' must be 'unspec' or an ISO 15924 code"
            )
        if self.entity_type not in ENTITY_TYPE_VALUES:
            raise StructuralError(
                "name mapping 'type' must be person, place, organization, other, or unspec"
            )
        if self.gender not in GENDER_VALUES:
            raise StructuralError(
                "name mapping 'gender' must be feminine, masculine, neuter, or unspec"
            )
        if not isinstance(self.transliteration, str) or not self.transliteration:
            raise StructuralError(
                "name mapping 'transliteration' must be 'unspec' or a scheme name"
            )

    @classmethod
    def from_fields(cls, fields: Mapping[str, Any]) -> "NameMapping":
        if not isinstance(fields, Mapping):
            raise StructuralError("name mapping fields must be an object")
        unknown = set(fields) - MAPPING_FIELDS
        if unknown:
            raise StructuralError(
                "unknown name mapping field(s): " + ", ".join(sorted(unknown))
            )
        if "original" not in fields:
            raise StructuralError("name mapping requires 'original'")
        values: dict[str, Any] = {}
        for key in MAPPING_FIELDS:
            if key in fields:
                value = fields[key]
                if not isinstance(value, str):
                    raise StructuralError(f"name mapping {key!r} must be a string")
                values[key] = value.strip()
        return cls(
            original=values["original"],
            script=values.get("script", "unspec"),
            entity_type=values.get("type", "unspec"),
            gender=values.get("gender", "unspec"),
            transliteration=values.get("transliteration", "unspec"),
        )


def parse_name_footnote_definition(line: str) -> tuple[str, NameMapping]:
    """Parse one ``[^n-<slug>]: key=value; ...`` definition line."""

    if not isinstance(line, str):
        raise StructuralError("footnote definition must be a string")
    stripped = line.strip()
    prefix = "[^n-"
    if not stripped.startswith(prefix):
        raise StructuralError("name footnote definition must start with [^n-<slug>]:")
    close = stripped.find("]", len(prefix))
    if close == -1:
        raise StructuralError("name footnote definition is missing closing ']'")
    slug = stripped[len(prefix) : close]
    if not FOOTNOTE_SLUG_RE.match(slug):
        raise StructuralError(f"invalid name footnote slug {slug!r}")
    if close + 1 >= len(stripped) or stripped[close + 1] != ":":
        raise StructuralError("name footnote definition must be followed by ':'")
    content = stripped[close + 2 :]
    fields: dict[str, str] = {}
    for raw_part in content.split(";"):
        part = raw_part.strip()
        if not part:
            continue
        if "=" not in part:
            raise StructuralError(
                f"malformed name footnote field {part!r}; expected key=value"
            )
        key, value = part.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            raise StructuralError("empty key in name footnote definition")
        if key in fields:
            raise StructuralError(f"duplicate name footnote field {key!r}")
        fields[key] = value
    return slug, NameMapping.from_fields(fields)


def parse_name_footnote_definitions(
    lines_or_text: str | Iterable[str],
) -> dict[str, NameMapping]:
    """Parse a block of name footnote definition lines keyed by slug."""

    lines = lines_or_text.splitlines() if isinstance(lines_or_text, str) else lines_or_text
    definitions: dict[str, NameMapping] = {}
    for line in lines:
        if isinstance(line, str) and not line.strip():
            continue
        slug, mapping = parse_name_footnote_definition(line)
        if slug in definitions:
            raise StructuralError(f"duplicate name footnote definition for {slug!r}")
        definitions[slug] = mapping
    return definitions


def parse_entity_table(
    table: Mapping[str, Mapping[str, Any]],
) -> dict[str, NameMapping]:
    """Parse an envelope-style entity table keyed by name surface."""

    if not isinstance(table, Mapping):
        raise StructuralError("entity table must be a mapping")
    result: dict[str, NameMapping] = {}
    for surface, fields in table.items():
        if not isinstance(surface, str) or not surface:
            raise StructuralError("entity table keys must be non-empty name surfaces")
        parse_name_token(surface)
        if isinstance(fields, NameMapping):
            result[surface] = fields
        else:
            result[surface] = NameMapping.from_fields(fields)
    return result


@dataclass(frozen=True)
class ResolvedName:
    surface: str
    mapping: NameMapping
    source: str  # "surface", "footnote", or "envelope"

    @property
    def original(self) -> str:
        return self.mapping.original

    def to_ast_fields(self) -> dict[str, Any]:
        """Return the AST ``name`` properties apart from ``id`` and ``tag``."""

        result: dict[str, Any] = {
            "surface": self.surface,
            "original": self.mapping.original,
            "script": self.mapping.script,
            "entity_type": self.mapping.entity_type,
            "gender": self.mapping.gender,
        }
        if self.mapping.transliteration != "unspec":
            transliteration: dict[str, Any] = {"scheme": self.mapping.transliteration}
            if self.source in {"footnote", "envelope"}:
                transliteration["source"] = self.source
            result["transliteration"] = transliteration
        return result


def resolve_name(
    surface: str,
    *,
    footnote_slug: str | None = None,
    footnote_definitions: Mapping[str, NameMapping] | None = None,
    entity_table: Mapping[str, NameMapping] | Mapping[str, Mapping[str, Any]] | None = None,
) -> ResolvedName:
    """Resolve a name surface to original spelling and metadata.

    A footnote mapping is selected by *footnote_slug*; an envelope entity-table
    mapping is keyed by *surface*. If both mechanisms define the same surface,
    their fields must agree exactly (spec §4.7) or a ``StructuralError`` is
    raised. With no mapping, the surface is its own original spelling.
    """

    parse_name_token(surface)
    if footnote_definitions is not None:
        for slug, mapping in footnote_definitions.items():
            if not isinstance(slug, str) or not isinstance(mapping, NameMapping):
                raise StructuralError(
                    "footnote_definitions must map slugs to NameMapping values"
                )

    parsed_entity_table: dict[str, NameMapping] | None
    if entity_table is None:
        parsed_entity_table = None
    elif all(isinstance(value, NameMapping) for value in entity_table.values()):
        parsed_entity_table = dict(entity_table)  # type: ignore[arg-type]
    else:
        parsed_entity_table = parse_entity_table(entity_table)  # type: ignore[arg-type]

    mapping: NameMapping | None = None
    source: str | None = None
    if footnote_slug is not None:
        if footnote_definitions is None or footnote_slug not in footnote_definitions:
            raise StructuralError(
                f"missing footnote definition for attached slug {footnote_slug!r}"
            )
        mapping = footnote_definitions[footnote_slug]
        source = "footnote"

    if parsed_entity_table is not None and surface in parsed_entity_table:
        envelope_mapping = parsed_entity_table[surface]
        if mapping is not None and mapping != envelope_mapping:
            raise StructuralError(
                f"footnote and envelope entity table disagree for name {surface!r}"
            )
        if mapping is None:
            mapping = envelope_mapping
            source = "envelope"

    if mapping is None:
        mapping = NameMapping(original=surface)
        source = "surface"

    assert source is not None
    return ResolvedName(surface=surface, mapping=mapping, source=source)
