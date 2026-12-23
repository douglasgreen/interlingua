"""Phonology and orthography for native Interlingua vocabulary.

Specification v0.1 §2: native vocabulary is lowercase printable ASCII with
strictly ``onset + vowel`` (CV) syllables. The consonant map uses ``y`` for
/j/ and ``j`` for /dʒ/; standalone ``c``, ``q``, and ``x`` are illegal, and
/x/ is not a phoneme of the language.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .errors import PhonologyError

VOWELS = "aeiou"
VOWEL_SET = frozenset(VOWELS)

# Etymological/orthographic single consonants. c, q, and x are intentionally
# absent: c only occurs in the digraph "ch", while q and x never occur.
SINGLE_CONSONANTS = "bdfghjklmnprstvwyz"
SINGLE_CONSONANT_SET = frozenset(SINGLE_CONSONANTS)
DIGRAPHS = ("ch", "sh", "zh", "ts")
DIGRAPH_SET = frozenset(DIGRAPHS)
# Longest spellings first so prefix consumers see digraphs before their first letter.
ONSETS = DIGRAPHS + tuple(SINGLE_CONSONANTS)
ONSET_SET = SINGLE_CONSONANT_SET | DIGRAPH_SET

# Explicit phoneme table, including the normative y/j mapping and digraphs.
PHONEME_MAP: dict[str, str] = {
    "a": "/a/",
    "e": "/e/",
    "i": "/i/",
    "o": "/o/",
    "u": "/u/",
    "b": "/b/",
    "d": "/d/",
    "f": "/f/",
    "g": "/ɡ/",  # always hard
    "h": "/h/",
    "j": "/dʒ/",
    "k": "/k/",
    "l": "/l/",
    "m": "/m/",
    "n": "/n/",
    "p": "/p/",
    "r": "/r/",
    "s": "/s/",
    "t": "/t/",
    "v": "/v/",
    "w": "/w/",
    "y": "/j/",
    "z": "/z/",
    "ch": "/tʃ/",
    "sh": "/ʃ/",
    "zh": "/ʒ/",
    "ts": "/ts/",
}

ASCII_UPPER_TO_LOWER = str.maketrans(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"
)


def normalize_native_case(text: str) -> str:
    """Fold ASCII uppercase to lowercase, leaving non-ASCII characters alone.

    Spec §2.3: native case is not grammatical; ASCII uppercase input in native
    tokens is normalized before parsing, while Unicode inside structural spans
    is never touched. This helper intentionally folds only ASCII A-Z.
    """

    if not isinstance(text, str):
        raise PhonologyError("native token must be a string")
    return text.translate(ASCII_UPPER_TO_LOWER)


def _require_lowercase_ascii_letters(word: str) -> None:
    if not isinstance(word, str) or not word:
        raise PhonologyError("native token must be a non-empty string")
    for ch in word:
        if not ("a" <= ch <= "z"):
            if "A" <= ch <= "Z":
                raise PhonologyError(
                    f"native token {word!r} must be case-folded before syllable parsing"
                )
            raise PhonologyError(
                f"native token {word!r} contains non-ASCII or non-letter character {ch!r}"
            )


def split_syllables(word: str) -> list[str]:
    """Split a lowercase native word into strict CV syllables.

    Raises ``PhonologyError`` on vowel sequences, consonant clusters, illegal
    letters, standalone ``c``, missing onsets/vowels, or non-ASCII input.
    """

    _require_lowercase_ascii_letters(word)
    syllables: list[str] = []
    i = 0
    n = len(word)
    while i < n:
        ch = word[i]
        if ch in VOWEL_SET:
            raise PhonologyError(
                f"native token {word!r}: syllable at position {i} has no consonant onset"
            )
        pair = word[i : i + 2]
        if len(pair) == 2 and pair in DIGRAPH_SET:
            onset = pair
            i += 2
        elif ch in SINGLE_CONSONANT_SET:
            onset = ch
            i += 1
        else:
            raise PhonologyError(
                f"native token {word!r}: illegal onset or letter {ch!r} at position {i}"
            )
        if i >= n or word[i] not in VOWEL_SET:
            found = word[i] if i < n else "end of token"
            raise PhonologyError(
                f"native token {word!r}: onset {onset!r} is not followed by a vowel "
                f"(found {found!r}); consonant clusters and codas are illegal"
            )
        syllables.append(onset + word[i])
        i += 1
    return syllables


def validate_syllable(token: str) -> str:
    """Return *token* if it is exactly one valid native syllable."""

    syllables = split_syllables(token)
    if len(syllables) != 1:
        raise PhonologyError(f"{token!r} is not a single syllable")
    return token


def is_syllable(token: str) -> bool:
    try:
        validate_syllable(token)
    except PhonologyError:
        return False
    return True


def is_native_ascii(text: str) -> bool:
    """True when *text* consists only of printable 7-bit ASCII."""

    return isinstance(text, str) and text != "" and all(32 <= ord(ch) <= 126 for ch in text)


def validate_native_word_shape(word: str) -> list[str]:
    """Validate an already case-folded native token as a content-word shape.

    ``S{2,8}`` is required. This function does not require a lexicon or a word
    class suffix; it checks only the phonological token shape.
    """

    syllables = split_syllables(word)
    if not 2 <= len(syllables) <= 8:
        raise PhonologyError(
            f"native word {word!r} has {len(syllables)} syllable(s); content words "
            "must have 2 to 8 syllables"
        )
    return syllables


def validate_root_form(form: str, bound_suffix_forms: Iterable[str]) -> list[str]:
    """Validate a root base shape (one to three syllables).

    The final syllable must not be equal to any bound suffix syllable, which
    makes the right-to-left suffix boundary unique (spec §2.2, §3.1).
    """

    syllables = split_syllables(form)
    if not 1 <= len(syllables) <= 3:
        raise PhonologyError(
            f"root {form!r} has {len(syllables)} syllable(s); roots must have 1 to 3"
        )
    suffixes = set(bound_suffix_forms)
    if syllables[-1] in suffixes:
        raise PhonologyError(
            f"root {form!r} ends in bound suffix syllable {syllables[-1]!r}"
        )
    return syllables


def stress_index_from_count(count: int) -> int:
    """Return the zero-based stressed syllable index for a native token.

    One-syllable particles are stressed on their only vowel; every other native
    word is stressed on its penultimate syllable.
    """

    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise PhonologyError("syllable count for stress must be a positive integer")
    return 0 if count == 1 else count - 2


def stress_index(word: str) -> int:
    """Return the zero-based stressed syllable index of *word*."""

    return stress_index_from_count(len(split_syllables(word)))


def stressed_syllable(word: str) -> str:
    """Return the stressed syllable of *word*."""

    syllables = split_syllables(word)
    return syllables[stress_index_from_count(len(syllables))]


def phonemes(word: str) -> list[str]:
    """Return one ``/.../`` phoneme string per syllable of *word*.

    Each entry concatenates the onset and vowel phonemes in order, preserving
    the y/j mapping and digraphs (for example ``yaja`` -> ``['/ja/', '/dʒa/']``).
    """

    def bare(phoneme: str) -> str:
        return phoneme.strip("/")

    result: list[str] = []
    for syllable in split_syllables(word):
        if len(syllable) == 3:
            onset, vowel = syllable[:2], syllable[2]
        else:
            onset, vowel = syllable[:1], syllable[1:]
        result.append("/" + bare(PHONEME_MAP[onset]) + bare(PHONEME_MAP[vowel]) + "/")
    return result


@dataclass(frozen=True)
class WordShape:
    """Structural classification derived from phonology alone."""

    token: str
    syllables: tuple[str, ...]
    stress_index: int

    @property
    def syllable_count(self) -> int:
        return len(self.syllables)

    @property
    def stressed_syllable(self) -> str:
        return self.syllables[self.stress_index]
