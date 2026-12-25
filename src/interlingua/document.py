"""Markdown document wrapper for plain Interlingua prose.

The reference parser accepts native Interlingua prose sentences only. Markdown
adds structural constructs that must not be handed to the parser as prose:
headings, code spans/fenced code, tables, links/images, thematic breaks, HTML,
and footnote definition lines. This module wraps Markdown into a block model,
extracts name-footnote definitions for ``Parser(footnote_definitions=...)``,
and exposes only parseable prose segments for parsing. Mixed paragraphs that
contain inline code, links, images, or raw HTML are preserved as structural
blocks and are *not* passed to the parser.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from .errors import DocumentError, StructuralError
from .lexicon import Lexicon
from .parser import Parser
from .structures import (
    FOOTNOTE_SLUG_RE,
    NameMapping,
    parse_entity_table,
    parse_name_footnote_definition,
    parse_name_footnote_definitions,
)

_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_ATX_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*#*[ \t]*$")
_SETEXT_UNDERLINE_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
_THEMATIC_BREAK_RE = re.compile(
    r"^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$"
)
_BLOCKQUOTE_RE = re.compile(r"^ {0,3}> ?(.*)$")
_UNORDERED_LIST_RE = re.compile(r"^( {0,3})([-+*])([ \t]+)(.*)$")
_ORDERED_LIST_RE = re.compile(r"^( {0,3})(\d{1,9})([.)])([ \t]+)(.*)$")
_FOOTNOTE_DEF_RE = re.compile(r"^\[\^([^\]\s]+)\]:[ \t]?(.*)$")
_HTML_BLOCK_RE = re.compile(r"^ {0,3}<(?:!--|/?[A-Za-z][A-Za-z0-9-]*(?:\s|>|/))")
_TABLE_DELIM_CELL_RE = re.compile(r"^:?-{3,}:?$")


@dataclass(frozen=True)
class InlineSpan:
    """One non-prose inline Markdown span extracted from a paragraph."""

    kind: str
    raw: str
    text: str = ""
    target: str | None = None


@dataclass(frozen=True)
class MarkdownBlock:
    """One structural Markdown block.

    ``kind`` is one of ``paragraph``, ``heading``, ``code_block``, ``table``,
    ``list``, ``blockquote``, ``thematic_break``, ``html_block``, or
    ``footnote_definition``. Container blocks use ``children``/``items``.
    """

    kind: str
    raw: str
    text: str = ""
    level: int | None = None
    info: str | None = None
    rows: tuple[tuple[str, ...], ...] = ()
    children: tuple["MarkdownBlock", ...] = ()
    items: tuple[tuple["MarkdownBlock", ...], ...] = ()
    ordered: bool | None = None
    start: int | None = None
    inline_spans: tuple[InlineSpan, ...] = ()
    parseable: bool = False
    slug: str | None = None
    mapping: NameMapping | None = None


@dataclass(frozen=True)
class ProseSegment:
    """A parseable prose segment in document order."""

    location: tuple[Any, ...]
    text: str
    block_kind: str = "paragraph"


@dataclass(frozen=True)
class MarkdownDocument:
    """Wrapped Markdown document with routed structure and prose."""

    source_text: str
    blocks: tuple[MarkdownBlock, ...]
    footnote_definitions: Mapping[str, NameMapping] = field(default_factory=dict)
    generic_footnotes: tuple[tuple[str, str], ...] = ()

    @property
    def prose_segments(self) -> tuple[ProseSegment, ...]:
        return tuple(_collect_prose(self.blocks))

    @property
    def prose_text(self) -> str:
        return "\n".join(segment.text for segment in self.prose_segments)

    @property
    def has_prose(self) -> bool:
        return bool(self.prose_segments)

    @property
    def mixed_paragraphs(self) -> tuple[MarkdownBlock, ...]:
        """Paragraph blocks skipped because they contain inline non-prose spans."""

        result: list[MarkdownBlock] = []

        def walk(blocks: tuple[MarkdownBlock, ...]) -> None:
            for block in blocks:
                if block.kind == "paragraph" and block.inline_spans:
                    result.append(block)
                elif block.kind == "blockquote":
                    walk(block.children)
                elif block.kind == "list":
                    for item in block.items:
                        walk(item)

        walk(self.blocks)
        return tuple(result)

    def to_ast(
        self,
        *,
        parser: Parser | None = None,
        lexicon: Lexicon | None = None,
        document_id: str | None = None,
        entity_table: Mapping[str, Any] | None = None,
        extra_footnote_definitions: (
            Mapping[str, NameMapping | Mapping[str, Any]] | str | Iterable[str] | None
        ) = None,
    ) -> dict[str, Any]:
        """Parse the document's parseable prose into one canonical AST.

        Footnote definitions extracted from the Markdown are supplied to the
        parser separately. Structural blocks and mixed paragraphs are not
        passed to the parser and remain available on this wrapper object.
        """

        if not self.has_prose:
            raise DocumentError("Markdown document contains no parseable native prose")
        footnotes = dict(self.footnote_definitions)
        if extra_footnote_definitions is not None:
            for slug, mapping in _normalize_footnotes(extra_footnote_definitions).items():
                if slug in footnotes and footnotes[slug] != mapping:
                    raise DocumentError(
                        f"conflicting footnote definition for {slug!r}"
                    )
                footnotes[slug] = mapping

        combined_entity_table: dict[str, Any] | None
        if parser is not None and parser.entity_table is not None:
            combined_entity_table = dict(parser.entity_table)
        else:
            combined_entity_table = None
        if entity_table is not None:
            try:
                extra_table = parse_entity_table(entity_table)
            except StructuralError as exc:
                raise DocumentError(f"invalid entity table: {exc}") from exc
            if combined_entity_table is None:
                combined_entity_table = {}
            for surface, mapping in extra_table.items():
                existing = combined_entity_table.get(surface)
                if existing is not None:
                    if not isinstance(existing, NameMapping):
                        existing = NameMapping.from_fields(existing, strip=False)
                    if existing != mapping:
                        raise DocumentError(
                            f"conflicting entity-table mapping for {surface!r}"
                        )
                combined_entity_table[surface] = mapping

        effective_document_id = (
            document_id
            if document_id is not None
            else (parser.document_id if parser is not None else None)
        )
        effective_lexicon = (
            lexicon
            if lexicon is not None
            else (parser.lexicon if parser is not None else None)
        )
        effective_parser = Parser(
            lexicon=effective_lexicon,
            footnote_definitions=footnotes or None,
            entity_table=combined_entity_table,
            document_id=effective_document_id,
        )
        return effective_parser.parse(
            self.prose_text, document_id=effective_document_id
        )


def _normalize_footnotes(
    definitions: Mapping[str, NameMapping | Mapping[str, Any]] | str | Iterable[str],
) -> dict[str, NameMapping]:
    if isinstance(definitions, str):
        return parse_name_footnote_definitions(definitions)
    if isinstance(definitions, Mapping):
        result: dict[str, NameMapping] = {}
        for slug, mapping in definitions.items():
            if not isinstance(slug, str) or not FOOTNOTE_SLUG_RE.fullmatch(slug):
                raise DocumentError(f"invalid footnote definition slug {slug!r}")
            if isinstance(mapping, NameMapping):
                result[slug] = mapping
            elif isinstance(mapping, Mapping):
                try:
                    result[slug] = NameMapping.from_fields(mapping)
                except StructuralError as exc:
                    raise DocumentError(str(exc)) from exc
            else:
                raise DocumentError(
                    f"footnote definition for {slug!r} must be a mapping"
                )
        return result
    try:
        return parse_name_footnote_definitions(definitions)
    except StructuralError as exc:
        raise DocumentError(str(exc)) from exc


def _collect_prose(
    blocks: tuple[MarkdownBlock, ...], prefix: tuple[Any, ...] = ()
) -> Iterable[ProseSegment]:
    for index, block in enumerate(blocks):
        location = (*prefix, index)
        if block.kind == "paragraph" and block.parseable:
            yield ProseSegment(location=location, text=block.text)
        elif block.kind == "blockquote":
            yield from _collect_prose(block.children, (*location, "quote"))
        elif block.kind == "list":
            for item_index, item_blocks in enumerate(block.items):
                yield from _collect_prose(
                    item_blocks, (*location, "item", item_index)
                )


def _split_table_row(line: str) -> tuple[str, ...]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith("\\|"):
        stripped = stripped[:-1]
    cells: list[str] = []
    current: list[str] = []
    escaped = False
    for char in stripped:
        if escaped:
            current.append(char)
            escaped = False
            continue
        if char == "\\":
            escaped = True
            current.append(char)
            continue
        if char == "|":
            cells.append("".join(current).strip())
            current = []
            continue
        current.append(char)
    cells.append("".join(current).strip())
    return tuple(cells)


def _is_table_delimiter(line: str) -> bool:
    if "-" not in line or "|" not in line:
        return False
    cells = _split_table_row(line)
    return bool(cells) and all(_TABLE_DELIM_CELL_RE.fullmatch(cell) for cell in cells)


def _starts_block(lines: list[str], index: int) -> bool:
    line = lines[index]
    if _FENCE_RE.match(line):
        return True
    if _ATX_HEADING_RE.match(line):
        return True
    if _THEMATIC_BREAK_RE.match(line):
        return True
    if _BLOCKQUOTE_RE.match(line):
        return True
    if _UNORDERED_LIST_RE.match(line) or _ORDERED_LIST_RE.match(line):
        return True
    if _FOOTNOTE_DEF_RE.match(line):
        return True
    if _HTML_BLOCK_RE.match(line):
        return True
    if index + 1 < len(lines) and "|" in line and _is_table_delimiter(lines[index + 1]):
        return True
    if index + 1 < len(lines) and line.strip() and _SETEXT_UNDERLINE_RE.match(lines[index + 1]):
        return True
    return False


def _scan_inline(text: str) -> tuple[str, tuple[InlineSpan, ...]]:
    spans: list[InlineSpan] = []
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        char = text[i]
        prefix = text[i : i + 3].lower()
        if prefix == "la{":
            j = i + 3
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "}":
                    j += 1
                    break
                j += 1
            out.append(text[i:j])
            i = j
            continue
        if prefix == "re{":
            close = text.find("}", i + 3)
            if close != -1 and "\n" not in text[i : close + 1]:
                out.append(text[i : close + 1])
                i = close + 1
                continue
        if char == "`":
            j = i
            while j < n and text[j] == "`":
                j += 1
            ticks = text[i:j]
            close = text.find(ticks, j)
            if close != -1:
                raw = text[i : close + len(ticks)]
                content = text[j:close].strip()
                spans.append(InlineSpan("code", raw, content))
                out.append(" ")
                i = close + len(ticks)
                continue
            out.append(char)
            i += 1
            continue
        if char == "!" and i + 1 < n and text[i + 1] == "[":
            close_label = text.find("]", i + 2)
            if (
                close_label != -1
                and close_label + 1 < n
                and text[close_label + 1] == "("
            ):
                close_url = text.find(")", close_label + 2)
                if close_url != -1:
                    raw = text[i : close_url + 1]
                    spans.append(
                        InlineSpan(
                            "image",
                            raw,
                            text[i + 2 : close_label],
                            text[close_label + 2 : close_url],
                        )
                    )
                    out.append(" ")
                    i = close_url + 1
                    continue
        if char == "[":
            if i + 1 < n and text[i + 1] == "^":
                close = text.find("]", i + 2)
                if close != -1:
                    slug = text[i + 2 : close]
                    if slug.startswith("n-"):
                        # Attached name footnote reference: leave for the lexer.
                        out.append(text[i : close + 1])
                        i = close + 1
                        continue
                    spans.append(
                        InlineSpan("footnote_ref", text[i : close + 1], slug)
                    )
                    out.append(" ")
                    i = close + 1
                    continue
            close_label = text.find("]", i + 1)
            if (
                close_label != -1
                and close_label + 1 < n
                and text[close_label + 1] == "("
            ):
                close_url = text.find(")", close_label + 2)
                if close_url != -1:
                    raw = text[i : close_url + 1]
                    spans.append(
                        InlineSpan(
                            "link",
                            raw,
                            text[i + 1 : close_label],
                            text[close_label + 2 : close_url],
                        )
                    )
                    out.append(" ")
                    i = close_url + 1
                    continue
        if char == "<":
            close = text.find(">", i + 1)
            if close != -1 and "\n" not in text[i : close + 1]:
                raw = text[i : close + 1]
                inner = text[i + 1 : close]
                if (
                    re.match(r"^(?:https?://|mailto:|[A-Za-z][A-Za-z0-9+.-]*://)", inner)
                    or (" " not in inner and "@" in inner)
                ):
                    spans.append(InlineSpan("autolink", raw, inner))
                    out.append(" ")
                    i = close + 1
                    continue
                if inner.startswith("!--") or re.match(
                    r"^/?[A-Za-z][A-Za-z0-9-]*(?:\s[^>]*)?/?$", inner
                ):
                    spans.append(InlineSpan("html", raw, inner))
                    out.append(" ")
                    i = close + 1
                    continue
        if char in "*_~":
            if text.startswith("**", i) or text.startswith("__", i) or text.startswith("~~", i):
                i += 2
                continue
            if char in "*_":
                i += 1
                continue
        out.append(char)
        i += 1

    cleaned = "".join(out)
    cleaned = re.sub(r"[ \t]*\n[ \t]*", " ", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned, tuple(spans)


def _paragraph_block(raw_lines: list[str]) -> MarkdownBlock:
    raw = "\n".join(raw_lines)
    text, spans = _scan_inline(raw)
    return MarkdownBlock(
        kind="paragraph",
        raw=raw,
        text=text,
        inline_spans=spans,
        parseable=bool(text) and not spans,
    )


def _list_marker(line: str) -> tuple[str, int, int, bool, int, str] | None:
    unordered = _UNORDERED_LIST_RE.match(line)
    if unordered:
        indent = len(unordered.group(1))
        marker = unordered.group(2)
        spaces = unordered.group(3)
        content = unordered.group(4)
        content_indent = indent + len(marker) + len(spaces.expandtabs(4))
        return ("unordered", indent, len(marker), False, content_indent, content)
    ordered = _ORDERED_LIST_RE.match(line)
    if ordered:
        indent = len(ordered.group(1))
        marker = ordered.group(2) + ordered.group(3)
        spaces = ordered.group(4)
        content = ordered.group(5)
        content_indent = indent + len(marker) + len(spaces.expandtabs(4))
        return ("ordered", indent, len(marker), True, content_indent, content)
    return None


def _parse_blocks(
    lines: list[str],
    footnote_definitions: dict[str, NameMapping],
    generic_footnotes: list[tuple[str, str]],
) -> list[MarkdownBlock]:
    blocks: list[MarkdownBlock] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        fence_match = _FENCE_RE.match(line)
        if fence_match:
            fence = fence_match.group(1)
            info = fence_match.group(2).strip()
            fence_char = fence[0]
            fence_len = len(fence)
            start = i
            i += 1
            content_lines: list[str] = []
            closing_re = re.compile(
                rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$"
            )
            while i < n and not closing_re.match(lines[i]):
                content_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1  # consume closing fence
            blocks.append(
                MarkdownBlock(
                    kind="code_block",
                    raw="\n".join(lines[start:i]),
                    text="\n".join(content_lines),
                    info=info or None,
                    parseable=False,
                )
            )
            continue

        # Indented code block (4 spaces or tab) at block start.
        if line.startswith("    ") or line.startswith("\t"):
            start = i
            content_lines = []
            while i < n and (
                not lines[i].strip()
                or lines[i].startswith("    ")
                or lines[i].startswith("\t")
            ):
                if lines[i].startswith("    "):
                    content_lines.append(lines[i][4:])
                elif lines[i].startswith("\t"):
                    content_lines.append(lines[i][1:])
                else:
                    content_lines.append("")
                i += 1
            while content_lines and not content_lines[-1]:
                content_lines.pop()
            blocks.append(
                MarkdownBlock(
                    kind="code_block",
                    raw="\n".join(lines[start:i]),
                    text="\n".join(content_lines),
                    info=None,
                    parseable=False,
                )
            )
            continue

        atx = _ATX_HEADING_RE.match(line)
        if atx:
            heading_text = (atx.group(2) or "").strip()
            blocks.append(
                MarkdownBlock(
                    kind="heading",
                    raw=line,
                    text=heading_text,
                    level=len(atx.group(1)),
                    parseable=False,
                )
            )
            i += 1
            continue

        # Setext heading (a nonblank line followed by === or ---).
        if i + 1 < n and line.strip() and _SETEXT_UNDERLINE_RE.match(lines[i + 1]):
            underline = lines[i + 1]
            level = 1 if "=" in underline else 2
            blocks.append(
                MarkdownBlock(
                    kind="heading",
                    raw="\n".join(lines[i : i + 2]),
                    text=line.strip(),
                    level=level,
                    parseable=False,
                )
            )
            i += 2
            continue

        if _THEMATIC_BREAK_RE.match(line):
            blocks.append(
                MarkdownBlock(kind="thematic_break", raw=line, parseable=False)
            )
            i += 1
            continue

        if (
            i + 1 < n
            and "|" in line
            and _is_table_delimiter(lines[i + 1])
        ):
            start = i
            header = _split_table_row(line)
            rows: list[tuple[str, ...]] = [header]
            i += 1
            delimiter = _is_table_delimiter(lines[i])
            if delimiter:
                i += 1
            while i < n and lines[i].strip() and "|" in lines[i]:
                if _is_table_delimiter(lines[i]):
                    i += 1
                    continue
                rows.append(_split_table_row(lines[i]))
                i += 1
            blocks.append(
                MarkdownBlock(
                    kind="table",
                    raw="\n".join(lines[start:i]),
                    rows=tuple(rows),
                    parseable=False,
                )
            )
            continue

        quote = _BLOCKQUOTE_RE.match(line)
        if quote:
            start = i
            inner_lines: list[str] = []
            while i < n:
                match = _BLOCKQUOTE_RE.match(lines[i])
                if not match:
                    break
                inner_lines.append(match.group(1))
                i += 1
            children = tuple(
                _parse_blocks(inner_lines, footnote_definitions, generic_footnotes)
            )
            blocks.append(
                MarkdownBlock(
                    kind="blockquote",
                    raw="\n".join(lines[start:i]),
                    children=children,
                    parseable=False,
                )
            )
            continue

        marker = _list_marker(line)
        if marker:
            list_kind, base_indent, _marker_len, ordered, _content_indent, _ = marker
            start = i
            items: list[tuple[MarkdownBlock, ...]] = []
            start_number = int(re.match(r"^\s*(\d+)", line).group(1)) if ordered else None
            while i < n:
                current_marker = _list_marker(lines[i])
                if (
                    current_marker is None
                    or current_marker[0] != list_kind
                    or current_marker[1] != base_indent
                ):
                    break
                _kind, _indent, _len, _ordered, content_indent, first_content = current_marker
                item_lines = [first_content]
                i += 1
                while i < n:
                    candidate = lines[i]
                    if not candidate.strip():
                        # Loose list: blank lines belong if the list continues.
                        j = i + 1
                        while j < n and not lines[j].strip():
                            j += 1
                        if j < n:
                            next_marker = _list_marker(lines[j])
                            next_indent = len(lines[j]) - len(lines[j].lstrip(" "))
                            if (
                                next_marker is not None
                                and next_marker[0] == list_kind
                                and next_marker[1] == base_indent
                            ) or next_indent >= content_indent:
                                item_lines.append("")
                                i += 1
                                continue
                        break
                    candidate_marker = _list_marker(candidate)
                    if (
                        candidate_marker is not None
                        and candidate_marker[1] == base_indent
                    ):
                        break
                    if candidate.startswith("\t") and len(candidate) > 1:
                        item_lines.append(candidate[1:])
                        i += 1
                        continue
                    indent = len(candidate) - len(candidate.lstrip(" "))
                    if indent >= content_indent:
                        item_lines.append(candidate[content_indent:])
                        i += 1
                        continue
                    if indent > base_indent:
                        item_lines.append(candidate[base_indent:].lstrip())
                        i += 1
                        continue
                    break
                children = tuple(
                    _parse_blocks(item_lines, footnote_definitions, generic_footnotes)
                )
                items.append(children)
                # Skip blank lines between items only when another item follows.
                j = i
                while j < n and not lines[j].strip():
                    j += 1
                if j < n:
                    next_marker = _list_marker(lines[j])
                    if (
                        next_marker is not None
                        and next_marker[0] == list_kind
                        and next_marker[1] == base_indent
                    ):
                        i = j
                        continue
                break
            blocks.append(
                MarkdownBlock(
                    kind="list",
                    raw="\n".join(lines[start:i]),
                    items=tuple(items),
                    ordered=ordered,
                    start=start_number,
                    parseable=False,
                )
            )
            continue

        footnote = _FOOTNOTE_DEF_RE.match(line)
        if footnote:
            raw_slug = footnote.group(1)
            raw = line
            mapping: NameMapping | None = None
            slug = raw_slug
            if raw_slug.startswith("n-"):
                try:
                    slug, mapping = parse_name_footnote_definition(line)
                except StructuralError as exc:
                    raise DocumentError(str(exc)) from exc
                if slug in footnote_definitions:
                    raise DocumentError(
                        f"duplicate name footnote definition for {slug!r}"
                    )
                footnote_definitions[slug] = mapping
            else:
                generic_footnotes.append((raw_slug, raw))
            blocks.append(
                MarkdownBlock(
                    kind="footnote_definition",
                    raw=raw,
                    text=footnote.group(2),
                    slug=slug,
                    mapping=mapping,
                    parseable=False,
                )
            )
            i += 1
            continue

        if _HTML_BLOCK_RE.match(line):
            start = i
            html_lines = [line]
            i += 1
            while i < n and lines[i].strip():
                html_lines.append(lines[i])
                i += 1
            blocks.append(
                MarkdownBlock(
                    kind="html_block",
                    raw="\n".join(lines[start:i]),
                    text="\n".join(html_lines),
                    parseable=False,
                )
            )
            continue

        # Paragraph: collect until a blank line or an interrupting block.
        paragraph_lines = [line]
        i += 1
        while i < n and lines[i].strip() and not _starts_block(lines, i):
            paragraph_lines.append(lines[i])
            i += 1
        blocks.append(_paragraph_block(paragraph_lines))
    return blocks


def wrap_markdown(text: str) -> MarkdownDocument:
    """Wrap Markdown *text* into routed blocks, prose segments, and footnotes."""

    if not isinstance(text, str):
        raise DocumentError("Markdown text must be a string")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    footnote_definitions: dict[str, NameMapping] = {}
    generic_footnotes: list[tuple[str, str]] = []
    blocks = tuple(
        _parse_blocks(lines, footnote_definitions, generic_footnotes)
    )
    return MarkdownDocument(
        source_text=normalized,
        blocks=blocks,
        footnote_definitions=footnote_definitions,
        generic_footnotes=tuple(generic_footnotes),
    )


def parse_markdown_document(markdown_text: str, **kwargs: Any) -> dict[str, Any]:
    """Convenience wrapper: wrap Markdown and parse its prose to a canonical AST."""

    return wrap_markdown(markdown_text).to_ast(**kwargs)
