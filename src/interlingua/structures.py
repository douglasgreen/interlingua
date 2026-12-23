"""Structural names, foreign literals, reference tags, and name mappings.

Specification v0.2 §4.7: native vocabulary is ASCII, while structurally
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

# Every code point on which Python str.splitlines() breaks, plus C1 NEL/LS/PS.
LINE_BREAK_CHARS = frozenset("\n\x0b\x0c\r\x1c\x1d\x1e\x85\u2028\u2029")
ASCII_UPPER_TO_LOWER = str.maketrans(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"
)

ENTITY_TYPE_VALUES = frozenset({"person", "place", "organization", "other", "unspec"})
GENDER_VALUES = frozenset({"feminine", "masculine", "neuter", "unspec"})
MAPPING_FIELDS = frozenset(
    {"original", "script", "type", "gender", "transliteration"}
)


def _require_scan_position(text: Any, start: Any) -> None:
    if not isinstance(text, str):
        raise StructuralError("text to scan must be a string")
    if (
        isinstance(start, bool)
        or not isinstance(start, int)
        or start < 0
        or start >= len(text)
    ):
        raise StructuralError(f"invalid scan start position {start!r}")


def _has_line_break(text: str) -> bool:
    return any(ch in LINE_BREAK_CHARS for ch in text)


def _has_surrogate(text: str) -> bool:
    return any(0xD800 <= ord(ch) <= 0xDFFF for ch in text)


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

    _require_scan_position(text, start)
    n = len(text)
    if not is_name_char(text[start]):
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

    _require_scan_position(text, start)
    if start + 3 > len(text) or text[start : start + 3].translate(ASCII_UPPER_TO_LOWER) != "la{":
        raise StructuralError("expected a literal token beginning with 'la{'")
    i = start + 3
    n = len(text)
    decoded: list[str] = []
    while i < n:
        ch = text[i]
        if ch in LINE_BREAK_CHARS:
            raise StructuralError("line breaks are forbidden inside a foreign literal")
        if 0xD800 <= ord(ch) <= 0xDFFF:
            raise StructuralError(
                "surrogate code points are not valid UTF-8 literal characters"
            )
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
    if token[:3].translate(ASCII_UPPER_TO_LOWER) != "la{":
        raise StructuralError("literal token must have the form la{...}")
    decoded, _raw, end = scan_literal_token(token, 0)
    if end != len(token):
        raise StructuralError(
            f"invalid literal token: unexpected trailing content at position {end}"
        )
    return decoded


def encode_literal_token(text: str) -> str:
    """Encode exact Unicode *text* as a ``la{...}`` token.

    Backslash and ``}`` are escaped; line breaks and lone surrogates are
    rejected so encoded tokens always round-trip as single-line UTF-8 spans.
    """

    if not isinstance(text, str):
        raise StructuralError("literal text must be a string")
    if _has_line_break(text):
        raise StructuralError("line breaks are forbidden inside a foreign literal")
    if _has_surrogate(text):
        raise StructuralError(
            "surrogate code points are not valid UTF-8 literal characters"
        )
    escaped = text.replace("\\", "\\\\").replace("}", "\\}")
    return "la{" + escaped + "}"


def scan_ref_tag(text: str, start: int = 0) -> tuple[str, str, int]:
    """Scan a ``re{<tag>}`` token at *start*.

    Returns ``(tag, raw_token, end_index)``. Tag values must match
    ``[a-z][a-z0-9-]*``; ``deictic`` and ``unresolved`` are valid reserved
    values under the same lexical shape.
    """

    _require_scan_position(text, start)
    if start + 3 > len(text) or text[start : start + 3].translate(ASCII_UPPER_TO_LOWER) != "re{":
        raise StructuralError("expected a reference tag beginning with 're{'")
    close = text.find("}", start + 3)
    if close == -1:
        raise StructuralError("unterminated reference tag; expected closing '}'")
    tag = text[start + 3 : close]
    if _has_line_break(tag):
        raise StructuralError("line breaks are forbidden inside a reference tag")
    if not TAG_RE.fullmatch(tag):
        raise StructuralError(
            f"invalid reference tag {tag!r}; expected pattern [a-z][a-z0-9-]*"
        )
    return tag, text[start : close + 1], close + 1


def parse_ref_tag(token: str) -> str:
    """Validate a complete ``re{<tag>}`` token and return the tag value."""

    if not isinstance(token, str) or not token:
        raise StructuralError("reference tag must be a non-empty string")
    if token[:3].translate(ASCII_UPPER_TO_LOWER) != "re{":
        raise StructuralError("reference tag must have the form re{<tag>}")
    tag, _raw, end = scan_ref_tag(token, 0)
    if end != len(token):
        raise StructuralError(
            f"invalid reference tag: unexpected trailing content at position {end}"
        )
    return tag


def parse_footnote_ref_at(text: str, start: int = 0) -> tuple[str, int]:
    """Parse ``[^n-<slug>]`` at *start* and return ``(slug, end_index)``."""

    _require_scan_position(text, start)
    prefix = "[^n-"
    if not text.startswith(prefix, start):
        raise StructuralError("expected a name footnote reference [^n-<slug>]")
    close = text.find("]", start + len(prefix))
    if close == -1:
        raise StructuralError("unterminated name footnote reference")
    slug = text[start + len(prefix) : close]
    if _has_line_break(slug) or not FOOTNOTE_SLUG_RE.fullmatch(slug):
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
        if (
            not isinstance(self.original, str)
            or not self.original.strip()
            or _has_line_break(self.original)
            or _has_surrogate(self.original)
        ):
            raise StructuralError(
                "name mapping 'original' must be a non-empty UTF-8 string "
                "without line breaks or lone surrogates"
            )
        if not isinstance(self.script, str) or (
            self.script != "unspec" and not SCRIPT_RE.fullmatch(self.script)
        ):
            raise StructuralError(
                "name mapping 'script' must be 'unspec' or an ISO 15924 code"
            )
        if not isinstance(self.entity_type, str) or self.entity_type not in ENTITY_TYPE_VALUES:
            raise StructuralError(
                "name mapping 'type' must be person, place, organization, other, or unspec"
            )
        if not isinstance(self.gender, str) or self.gender not in GENDER_VALUES:
            raise StructuralError(
                "name mapping 'gender' must be feminine, masculine, neuter, or unspec"
            )
        if (
            not isinstance(self.transliteration, str)
            or not self.transliteration
            or _has_line_break(self.transliteration)
            or _has_surrogate(self.transliteration)
        ):
            raise StructuralError(
                "name mapping 'transliteration' must be 'unspec' or a scheme name"
            )

    @classmethod
    def from_fields(
        cls, fields: Mapping[str, Any], *, strip: bool = True
    ) -> "NameMapping":
        if not isinstance(fields, Mapping):
            raise StructuralError("name mapping fields must be an object")
        if any(not isinstance(key, str) for key in fields):
            raise StructuralError("name mapping field names must be strings")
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
                values[key] = value.strip() if strip else value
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
    without_trailing_eol = line
    if without_trailing_eol.endswith("\r\n"):
        without_trailing_eol = without_trailing_eol[:-2]
    elif without_trailing_eol.endswith(("\r", "\n")):
        without_trailing_eol = without_trailing_eol[:-1]
    if _has_line_break(without_trailing_eol):
        raise StructuralError("name footnote definition must be a single line")
    stripped = without_trailing_eol.strip()
    prefix = "[^n-"
    if not stripped.startswith(prefix):
        raise StructuralError("name footnote definition must start with [^n-<slug>]:")
    close = stripped.find("]", len(prefix))
    if close == -1:
        raise StructuralError("name footnote definition is missing closing ']'")
    slug = stripped[len(prefix) : close]
    if not FOOTNOTE_SLUG_RE.fullmatch(slug):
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

    if isinstance(lines_or_text, str):
        lines: Iterable[str] = lines_or_text.splitlines()
    elif isinstance(lines_or_text, Iterable):
        lines = lines_or_text
    else:
        raise StructuralError(
            "footnote definitions must be a string or an iterable of lines"
        )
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
    table: Mapping[str, Mapping[str, Any] | NameMapping],
) -> dict[str, NameMapping]:
    """Parse an envelope-style entity table keyed by name surface.

    Structured JSON values are validated verbatim (not whitespace-trimmed) so
    exact ``original`` spellings are preserved.
    """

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
            result[surface] = NameMapping.from_fields(fields, strip=False)
    return result


@dataclass(frozen=True)
class ResolvedName:
    surface: str
    mapping: NameMapping
    source: str  # "surface", "footnote", or "envelope"
    transliteration_source: str | None = None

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
            trans_source = self.transliteration_source or self.source
            if trans_source in {"footnote", "envelope"}:
                transliteration["source"] = trans_source
            result["transliteration"] = transliteration
        return result


def _merge_name_mappings(
    footnote: NameMapping, envelope: NameMapping, surface: str
) -> tuple[NameMapping, str]:
    """Merge compatible footnote and envelope metadata (spec §4.7, §6.4.3).

    ``original`` must match exactly; ``unspec`` in any other field is compatible
    with a concrete value from the other source and merges to that value.
    Returns ``(merged_mapping, transliteration_origin)``.
    """

    if footnote.original != envelope.original:
        raise StructuralError(
            f"footnote and envelope entity table disagree on original spelling "
            f"for name {surface!r}: {footnote.original!r} vs {envelope.original!r}"
        )

    def merge_field(label: str, a: str, b: str) -> str:
        if a != "unspec" and b != "unspec" and a != b:
            raise StructuralError(
                f"footnote and envelope entity table disagree on {label!r} "
                f"for name {surface!r}: {a!r} vs {b!r}"
            )
        return a if a != "unspec" else b

    script = merge_field("script", footnote.script, envelope.script)
    entity_type = merge_field("type", footnote.entity_type, envelope.entity_type)
    gender = merge_field("gender", footnote.gender, envelope.gender)
    transliteration = merge_field(
        "transliteration", footnote.transliteration, envelope.transliteration
    )
    trans_origin = (
        "footnote" if footnote.transliteration != "unspec" else "envelope"
    )
    return (
        NameMapping(
            original=footnote.original,
            script=script,
            entity_type=entity_type,
            gender=gender,
            transliteration=transliteration,
        ),
        trans_origin,
    )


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
    their fields must agree (``original`` identical, ``unspec`` compatible with
    any concrete value) or a ``StructuralError`` is raised. With no mapping, the
    surface is its own original spelling.
    """

    parse_name_token(surface)
    if footnote_slug is not None and (
        not isinstance(footnote_slug, str) or not FOOTNOTE_SLUG_RE.fullmatch(footnote_slug)
    ):
        raise StructuralError(f"invalid footnote slug {footnote_slug!r}")
    if footnote_definitions is not None:
        if not isinstance(footnote_definitions, Mapping):
            raise StructuralError("footnote_definitions must be a mapping")
        for slug, mapping in footnote_definitions.items():
            if (
                not isinstance(slug, str)
                or not FOOTNOTE_SLUG_RE.fullmatch(slug)
                or not isinstance(mapping, NameMapping)
            ):
                raise StructuralError(
                    "footnote_definitions must map valid slugs to NameMapping values"
                )

    parsed_entity_table = (
        parse_entity_table(entity_table) if entity_table is not None else None
    )

    footnote_mapping: NameMapping | None = None
    if footnote_slug is not None:
        if footnote_definitions is None or footnote_slug not in footnote_definitions:
            raise StructuralError(
                f"missing footnote definition for attached slug {footnote_slug!r}"
            )
        footnote_mapping = footnote_definitions[footnote_slug]

    envelope_mapping: NameMapping | None = None
    if parsed_entity_table is not None and surface in parsed_entity_table:
        envelope_mapping = parsed_entity_table[surface]

    if footnote_mapping is not None and envelope_mapping is not None:
        merged, trans_origin = _merge_name_mappings(
            footnote_mapping, envelope_mapping, surface
        )
        return ResolvedName(
            surface=surface,
            mapping=merged,
            source="footnote",
            transliteration_source=trans_origin,
        )
    if footnote_mapping is not None:
        return ResolvedName(surface=surface, mapping=footnote_mapping, source="footnote")
    if envelope_mapping is not None:
        return ResolvedName(surface=surface, mapping=envelope_mapping, source="envelope")
    return ResolvedName(
        surface=surface, mapping=NameMapping(original=surface), source="surface"
    )
