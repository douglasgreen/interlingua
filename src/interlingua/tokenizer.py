"""Tokenizer evaluation helpers for lexicon form selection and reports.

The language design optimizes root forms for compact tokenization against the
target model tokenizers (plan §4.4, §5.3). This module deliberately depends
only on callables so tests and offline builds do not require Hugging Face
``tokenizers`` or model downloads. A tokenizer callable receives a string and
returns either an integer token count or a sequence of token ids/pieces.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean
from typing import Any, Callable, Iterable, Mapping, Sequence

TokenizerCallable = Callable[[str], Any]
WordTokenizer = Callable[[Sequence[str]], Sequence[Sequence[Any]]]


def _token_count(value: Any) -> int:
    if isinstance(value, bool):
        raise TypeError("tokenizer result must be an int or a token sequence, not bool")
    if isinstance(value, int):
        if value < 0:
            raise ValueError("tokenizer token count must be non-negative")
        return value
    if isinstance(value, (str, bytes)):
        raise TypeError("tokenizer result must be a token count or sequence of tokens")
    ids = getattr(value, "ids", None)
    if ids is not None:
        return len(ids)
    try:
        return len(value)
    except TypeError as exc:
        raise TypeError(
            "tokenizer callable must return an int or a sized token sequence"
        ) from exc


def count_tokens(tokenizer: TokenizerCallable, text: str) -> int:
    """Return the token count of *text* from a single-string tokenizer callable."""

    if not isinstance(text, str):
        raise TypeError("text must be a string")
    return _token_count(tokenizer(text))


def batch_token_counts(
    tokenizer: TokenizerCallable,
    texts: Sequence[str],
    *,
    batch_size: int = 512,
) -> list[int]:
    """Return token counts for *texts*, using optional ``encode_batch`` when present.

    Hugging Face compiled tokenizers expose both ``encode`` and
    ``encode_batch``; plain callables are called once per text. The returned
    counts are always in input order.
    """

    strings = list(texts)
    if any(not isinstance(item, str) for item in strings):
        raise TypeError("texts must contain only strings")
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    encode_batch = getattr(tokenizer, "encode_batch", None)
    if callable(encode_batch):
        counts: list[int] = []
        for start in range(0, len(strings), batch_size):
            chunk = strings[start : start + batch_size]
            encoded = encode_batch(chunk, add_special_tokens=False)
            if len(encoded) != len(chunk):
                raise ValueError("tokenizer batch result length mismatch")
            counts.extend(_token_count(item) for item in encoded)
        return counts
    return [count_tokens(tokenizer, item) for item in strings]


@dataclass(frozen=True)
class TokenizerSummary:
    """Aggregate tokenization metrics for a set of words."""

    name: str
    word_count: int
    total_tokens: int
    mean_tokens: float
    max_tokens: int
    single_token_words: int

    @property
    def single_token_rate(self) -> float:
        return self.single_token_words / self.word_count if self.word_count else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "word_count": self.word_count,
            "total_tokens": self.total_tokens,
            "mean_tokens": round(self.mean_tokens, 6),
            "max_tokens": self.max_tokens,
            "single_token_words": self.single_token_words,
            "single_token_rate": round(self.single_token_rate, 6),
        }


def summarize_tokenizer(
    name: str,
    tokenizer: TokenizerCallable,
    words: Sequence[str],
) -> TokenizerSummary:
    """Compute aggregate tokenizer metrics for *words*."""

    items = list(words)
    if not items:
        return TokenizerSummary(name, 0, 0, 0.0, 0, 0)
    counts = batch_token_counts(tokenizer, items)
    return TokenizerSummary(
        name=name,
        word_count=len(counts),
        total_tokens=sum(counts),
        mean_tokens=mean(counts),
        max_tokens=max(counts),
        single_token_words=sum(1 for count in counts if count == 1),
    )


def evaluate_tokenizers(
    words: Sequence[str],
    tokenizers: Mapping[str, TokenizerCallable],
) -> dict[str, Any]:
    """Return a JSON-serializable tokenization report for *words*."""

    items = list(words)
    summaries = {
        name: summarize_tokenizer(name, tokenizer, items).to_dict()
        for name, tokenizer in tokenizers.items()
    }
    return {"word_count": len(items), "tokenizers": summaries}


def word_token_cost(
    word: str,
    tokenizers: Iterable[TokenizerCallable],
) -> int:
    """Sum the token counts of *word* across *tokenizers* (lower is better)."""

    return sum(count_tokens(tokenizer, word) for tokenizer in tokenizers)
