"""Context-aware tokenizer for native Interlingua plus structural spans.

Native tokens are ASCII-folded to lowercase. The body of names and foreign
literals is preserved byte-for-byte (Unicode intact). Handles multi-character
literal tokens containing spaces, attached name footnotes, and sentence
punctuation.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .errors import StructuralError, TokenizeError
from .phonology import normalize_native_case
from .structures import (
    is_name_char,
    parse_footnote_ref_at,
    scan_literal_token,
    scan_name_token,
    scan_ref_tag,
)


class TokenKind(str, Enum):
    NATIVE = "native"
    NAME_MARKER = "name_marker"
    NAME = "name"
    LITERAL = "literal"
    REF_TAG = "ref_tag"
    LPAREN = "lparen"
    RPAREN = "rparen"
    PUNCT = "punct"


@dataclass(frozen=True)
class Token:
    kind: TokenKind
    text: str
    raw: str
    start: int
    end: int
    footnote: str | None = None


_DELIMITERS = frozenset(".!?()")
_STRUCTURAL_BOUNDARY = frozenset(".!?()")


def _is_token_delimiter(ch: str) -> bool:
    return ch.isspace() or ch in _DELIMITERS


def _ensure_boundary(text: str, pos: int, context: str) -> None:
    if pos >= len(text):
        return
    ch = text[pos]
    if ch.isspace() or ch in _STRUCTURAL_BOUNDARY:
        return
    raise TokenizeError(
        f"{context} must be followed by whitespace, punctuation, '(', ')', or end "
        f"(found {ch!r} at position {pos})"
    )


def tokenize(text: str) -> list[Token]:
    """Tokenize one Interlingua prose line/sentence into tokens.

    Names are recognized only immediately after the ``zo`` name marker and
    require whitespace between ``zo`` and the name token. Foreign literals are
    scanned through their closing unescaped ``}`` even when they contain
    whitespace. The tokenizer does not validate native morphology; use
    :meth:`MorphologyEngine.classify` for each ``NATIVE`` token.
    """

    if not isinstance(text, str):
        raise TokenizeError("text to tokenize must be a string")

    tokens: list[Token] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "(":
            tokens.append(Token(TokenKind.LPAREN, "(", "(", i, i + 1))
            i += 1
            continue
        if ch == ")":
            tokens.append(Token(TokenKind.RPAREN, ")", ")", i, i + 1))
            i += 1
            continue
        if ch in ".!?":
            tokens.append(Token(TokenKind.PUNCT, ch, ch, i, i + 1))
            i += 1
            continue

        prefix = normalize_native_case(text[i : i + 3])
        if prefix == "la{":
            try:
                decoded, raw, end = scan_literal_token(text, i)
            except StructuralError as exc:
                raise TokenizeError(str(exc)) from exc
            _ensure_boundary(text, end, "foreign literal token")
            tokens.append(
                Token(TokenKind.LITERAL, decoded, raw, i, end)
            )
            i = end
            continue
        if prefix == "re{":
            try:
                tag, raw, end = scan_ref_tag(text, i)
            except StructuralError as exc:
                raise TokenizeError(str(exc)) from exc
            _ensure_boundary(text, end, "reference tag")
            tokens.append(Token(TokenKind.REF_TAG, tag, raw, i, end))
            i = end
            continue

        start = i
        while i < n and not _is_token_delimiter(text[i]):
            i += 1
        raw = text[start:i]
        if any(ord(c) > 127 for c in raw):
            raise TokenizeError(
                f"non-ASCII text outside a structural name or literal span: {raw!r}"
            )
        normalized = normalize_native_case(raw)

        if normalized == "zo":
            marker_end = i
            if i >= n or not text[i].isspace():
                raise TokenizeError(
                    "proper-name marker 'zo' must be followed by whitespace and a name token"
                )
            j = i
            while j < n and text[j].isspace():
                j += 1
            if j >= n or not is_name_char(text[j]):
                raise TokenizeError(
                    "proper-name marker 'zo' must be followed by a valid name token"
                )
            try:
                surface, end = scan_name_token(text, j)
            except StructuralError as exc:
                raise TokenizeError(str(exc)) from exc
            footnote_slug: str | None = None
            if text.startswith("[^n-", end):
                try:
                    footnote_slug, end = parse_footnote_ref_at(text, end)
                except StructuralError as exc:
                    raise TokenizeError(str(exc)) from exc
            _ensure_boundary(text, end, "proper name token")
            tokens.append(
                Token(
                    TokenKind.NAME_MARKER,
                    "zo",
                    text[start:marker_end],
                    start,
                    marker_end,
                )
            )
            tokens.append(
                Token(
                    TokenKind.NAME,
                    surface,
                    text[j:end],
                    j,
                    end,
                    footnote=footnote_slug,
                )
            )
            i = end
            continue

        tokens.append(Token(TokenKind.NATIVE, normalized, raw, start, i))

    return tokens
