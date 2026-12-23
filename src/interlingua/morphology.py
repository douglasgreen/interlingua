"""Productive morphology engine for Interlingua.

Implements deterministic segmentation, type-checked derivation, inflection,
generation, and the mechanical suffix/particle boundary from spec v0.2 §3.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .errors import MorphologyError, PhonologyError
from .lexicon import (
    ASPECT_VALUE_SET,
    NUMBER_VALUE_SET,
    TENSE_VALUE_SET,
    WORD_CLASS_SET,
    AffixEntry,
    Lexicon,
    ParticleEntry,
    RootEntry,
)
from .phonology import normalize_native_case, split_syllables, validate_native_word_shape


@dataclass(frozen=True)
class Inflection:
    category: str  # "number", "tense", or "aspect"
    value: str
    suffix: str


@dataclass(frozen=True)
class MorphAnalysis:
    word: str
    root: RootEntry
    derivations: tuple[str, ...]
    derivation_suffixes: tuple[str, ...]
    word_class: str
    word_class_suffix: str
    inflections: tuple[Inflection, ...]

    def inflection_suffix(self, category: str) -> str | None:
        for inflection in self.inflections:
            if inflection.category == category:
                return inflection.suffix
        return None

    def inflection_value(self, category: str) -> str:
        for inflection in self.inflections:
            if inflection.category == category:
                return inflection.value
        return "unspec"

    @property
    def number(self) -> str:
        return self.inflection_value("number")

    @property
    def tense(self) -> str:
        return self.inflection_value("tense")

    @property
    def aspect(self) -> str:
        return self.inflection_value("aspect")

    def to_lexeme(self) -> dict[str, Any]:
        """Return the AST lexeme-reference shape for this word's root."""

        lexeme: dict[str, Any] = {
            "root": self.root.form,
            "derivations": list(self.derivations),
        }
        if self.root.gloss:
            lexeme["gloss"] = self.root.gloss
        return lexeme


@dataclass(frozen=True)
class TokenClassification:
    kind: str  # "particle" or "content_word"
    word: str
    particle: ParticleEntry | None = None
    analysis: MorphAnalysis | None = None


class MorphologyEngine:
    """Generate and validate native words against a loaded lexicon."""

    def __init__(self, lexicon: Lexicon) -> None:
        self.lexicon = lexicon

    # ------------------------------------------------------------------
    # Validation / analysis
    # ------------------------------------------------------------------
    def analyze(self, token: str) -> MorphAnalysis:
        """Segment and validate a content word, returning its full analysis.

        Follows spec §3.1 order: case-fold, validate ``S{2,8}``, strip maximal
        suffix sequence from the right, validate suffix slot order and class
        inflection slots, then look up the root and type-check derivations.
        """

        if not isinstance(token, str) or not token:
            raise MorphologyError("word must be a non-empty string")
        normalized = normalize_native_case(token)
        try:
            syllables = validate_native_word_shape(normalized)
        except PhonologyError as exc:
            raise MorphologyError(str(exc)) from exc

        split_at = len(syllables)
        while split_at > 0 and syllables[split_at - 1] in self.lexicon.suffix_forms:
            split_at -= 1
        root_syllables = syllables[:split_at]
        suffix_syllables = syllables[split_at:]

        if not root_syllables:
            raise MorphologyError(
                f"word {normalized!r} consists only of bound suffixes; no root present"
            )
        if len(root_syllables) > 3:
            raise MorphologyError(
                f"word {normalized!r} has a {len(root_syllables)}-syllable root "
                "candidate; roots have at most 3 syllables"
            )
        if not suffix_syllables:
            raise MorphologyError(
                f"word {normalized!r} has no word-class suffix (standalone roots are illegal)"
            )

        suffix_entries = [self.lexicon.affix_by_form[s] for s in suffix_syllables]

        # Suffix slot order (before lexicon root lookup, per §3.1 steps 4 and 5).
        cursor = 0
        derivation_entries: list[AffixEntry] = []
        while cursor < len(suffix_entries) and suffix_entries[cursor].category == "derivation":
            derivation_entries.append(suffix_entries[cursor])
            cursor += 1
        if len(derivation_entries) > 2:
            raise MorphologyError(
                f"word {normalized!r} has {len(derivation_entries)} derivation suffixes; "
                "at most 2 are licensed"
            )
        if cursor >= len(suffix_entries):
            raise MorphologyError(
                f"word {normalized!r} is missing a word-class suffix"
            )
        class_entry = suffix_entries[cursor]
        if class_entry.category != "word_class" or not isinstance(class_entry.word_class, str):
            raise MorphologyError(
                f"word {normalized!r} has illegal suffix order: expected a word-class "
                f"suffix, found -{class_entry.form} ({class_entry.category})"
            )
        cursor += 1
        remaining = suffix_entries[cursor:]
        actual_class = class_entry.word_class

        misplaced = [
            affix for affix in remaining if affix.category in {"word_class", "derivation"}
        ]
        if misplaced:
            bad = misplaced[0]
            raise MorphologyError(
                f"word {normalized!r} has illegal suffix order: expected class inflection "
                f"after -{class_entry.form}, found -{bad.form} ({bad.category})"
            )

        if actual_class == "E":
            if len(remaining) > 1:
                raise MorphologyError(
                    f"word {normalized!r} has too many entity inflections"
                )
            if remaining and remaining[0].category != "number":
                raise MorphologyError(
                    f"word {normalized!r}: entity class accepts only a number suffix, "
                    f"found -{remaining[0].form} ({remaining[0].category})"
                )
        elif actual_class == "P":
            if len(remaining) > 2:
                raise MorphologyError(
                    f"word {normalized!r} has too many predicate inflections"
                )
            if len(remaining) == 1 and remaining[0].category not in {"tense", "aspect"}:
                raise MorphologyError(
                    f"word {normalized!r}: predicate class accepts tense/aspect suffixes, "
                    f"found -{remaining[0].form} ({remaining[0].category})"
                )
            if len(remaining) == 2 and (
                remaining[0].category != "tense" or remaining[1].category != "aspect"
            ):
                raise MorphologyError(
                    f"word {normalized!r}: predicate inflections must be tense followed "
                    "by aspect; illegal suffix order"
                )
        elif remaining:
            raise MorphologyError(
                f"word {normalized!r}: class {actual_class} takes no inflections; "
                f"found -{remaining[0].form}"
            )

        inflections: list[Inflection] = []
        for affix in remaining:
            if not isinstance(affix.value, str):
                raise MorphologyError(
                    f"inflection suffix -{affix.form} in {normalized!r} has no value"
                )
            inflections.append(
                Inflection(category=affix.category, value=affix.value, suffix=affix.form)
            )

        # Lexicon root lookup and derivation type-checking (§3.1 step 5).
        root_form = "".join(root_syllables)
        root_entry = self.lexicon.roots.get(root_form)
        if root_entry is None:
            raise MorphologyError(
                f"unknown root {root_form!r} in word {normalized!r}"
            )

        current_class = root_entry.lexical_class
        derivation_operations: list[str] = []
        derivation_forms: list[str] = []
        for affix in derivation_entries:
            output_class = affix.apply_derivation(current_class)
            if output_class is None or not isinstance(affix.operation, str):
                raise MorphologyError(
                    f"word {normalized!r}: derivation -{affix.form} "
                    f"({affix.operation}) cannot apply to class {current_class}"
                )
            current_class = output_class
            derivation_operations.append(affix.operation)
            derivation_forms.append(affix.form)

        if current_class != actual_class:
            raise MorphologyError(
                f"word {normalized!r}: derivation chain yields class {current_class}, "
                f"but word-class suffix -{class_entry.form} selects class {actual_class}"
            )

        if root_entry.is_grammatical:
            if derivation_entries or actual_class != "E":
                raise MorphologyError(
                    f"word {normalized!r}: reserved grammatical root {root_entry.form!r} "
                    "takes only entity class -so with optional number"
                )

        return MorphAnalysis(
            word=normalized,
            root=root_entry,
            derivations=tuple(derivation_operations),
            derivation_suffixes=tuple(derivation_forms),
            word_class=actual_class,
            word_class_suffix=class_entry.form,
            inflections=tuple(inflections),
        )

    def validate(self, token: str) -> MorphAnalysis:
        """Validate a content word; alias for :meth:`analyze`."""

        return self.analyze(token)

    def is_valid_word(self, token: str) -> bool:
        try:
            self.analyze(token)
        except (MorphologyError, PhonologyError):
            return False
        return True

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------
    def generate(
        self,
        root: str,
        *,
        derivations: Sequence[str] = (),
        word_class: str | None = None,
        number: str | None = None,
        tense: str | None = None,
        aspect: str | None = None,
    ) -> str:
        """Generate a legal content word by concatenation.

        Passing ``None`` for number/tense/aspect leaves the category unmarked.
        Passing ``"unspec"`` emits the explicit ``unspec`` suffix (``-nu``,
        ``-pu``, ``-mu``). ``derivations`` must be an ordered sequence (list or
        tuple) of 0–2 operation names. Derived words pick their final class from
        the derivation chain unless ``word_class`` is supplied as a consistency
        check.
        """

        if not isinstance(root, str) or not root:
            raise MorphologyError("root must be a non-empty string")
        root_form = normalize_native_case(root)
        root_entry = self.lexicon.roots.get(root_form)
        if root_entry is None:
            raise MorphologyError(f"unknown root {root_form!r}")

        if isinstance(derivations, (str, bytes, bytearray)) or not isinstance(
            derivations, Sequence
        ):
            raise MorphologyError(
                "derivations must be an ordered sequence of operation names (list or tuple)"
            )
        derivation_names = tuple(derivations)
        if len(derivation_names) > 2:
            raise MorphologyError(
                f"at most 2 derivation suffixes are licensed; got {len(derivation_names)}"
            )
        if root_entry.is_grammatical and derivation_names:
            raise MorphologyError(
                f"reserved grammatical root {root_entry.form!r} cannot take derivations"
            )

        current_class = root_entry.lexical_class
        derivation_forms: list[str] = []
        for operation in derivation_names:
            if not isinstance(operation, str) or operation not in self.lexicon.derivation_by_operation:
                raise MorphologyError(f"unknown derivation operation {operation!r}")
            affix = self.lexicon.derivation_by_operation[operation]
            output_class = affix.apply_derivation(current_class)
            if output_class is None:
                raise MorphologyError(
                    f"derivation -{affix.form} ({operation}) cannot apply to class "
                    f"{current_class} (root {root_entry.form!r})"
                )
            current_class = output_class
            derivation_forms.append(affix.form)

        if root_entry.is_grammatical and current_class != "E":
            raise MorphologyError(
                f"reserved grammatical root {root_entry.form!r} must stay class E"
            )

        if word_class is None:
            final_class = current_class
        else:
            if not isinstance(word_class, str) or word_class not in WORD_CLASS_SET:
                raise MorphologyError(f"unknown word class {word_class!r}")
            if word_class != current_class:
                raise MorphologyError(
                    f"requested word class {word_class}, but root/derivation chain "
                    f"yields class {current_class}"
                )
            final_class = word_class

        if number is not None:
            if final_class != "E":
                raise MorphologyError(
                    "number suffix is licensed only on entity class (E)"
                )
            if not isinstance(number, str) or number not in NUMBER_VALUE_SET:
                raise MorphologyError(f"invalid number value {number!r}")
        if tense is not None or aspect is not None:
            if final_class != "P":
                raise MorphologyError(
                    "tense/aspect suffixes are licensed only on predicate class (P)"
                )
            if tense is not None and (not isinstance(tense, str) or tense not in TENSE_VALUE_SET):
                raise MorphologyError(f"invalid tense value {tense!r}")
            if aspect is not None and (not isinstance(aspect, str) or aspect not in ASPECT_VALUE_SET):
                raise MorphologyError(f"invalid aspect value {aspect!r}")

        class_affix = self.lexicon.word_class_by_class[final_class]
        parts = [root_entry.form, *derivation_forms, class_affix.form]
        if number is not None:
            parts.append(self.lexicon.number_by_value[number].form)
        if tense is not None:
            parts.append(self.lexicon.tense_by_value[tense].form)
        if aspect is not None:
            parts.append(self.lexicon.aspect_by_value[aspect].form)

        word = "".join(parts)
        # Guarantee generator/validator agreement.
        self.analyze(word)
        return word

    # ------------------------------------------------------------------
    # Phonology/morphology boundary and token classification
    # ------------------------------------------------------------------
    def classify(self, token: str) -> TokenClassification:
        """Classify a native token as a free particle or a content word.

        This enforces the mechanical boundary: single-syllable native tokens
        are particles only (bound suffixes and roots cannot stand alone);
        multi-syllable native tokens must be valid content words.
        """

        if not isinstance(token, str) or not token:
            raise MorphologyError("token must be a non-empty string")
        normalized = normalize_native_case(token)
        try:
            syllables = split_syllables(normalized)
        except PhonologyError as exc:
            raise MorphologyError(str(exc)) from exc

        if len(syllables) == 1:
            particle = self.lexicon.particles.get(normalized)
            if particle is not None:
                return TokenClassification(
                    kind="particle", word=normalized, particle=particle
                )
            if normalized in self.lexicon.suffix_forms:
                raise MorphologyError(
                    f"bound suffix {normalized!r} cannot stand alone as a word"
                )
            raise MorphologyError(
                f"standalone one-syllable token {normalized!r} is not a particle"
            )

        analysis = self.analyze(normalized)
        return TokenClassification(kind="content_word", word=normalized, analysis=analysis)
