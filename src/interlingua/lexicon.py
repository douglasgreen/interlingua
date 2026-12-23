"""Versioned lexicon store, validation, and default sample loader.

Root, affix, and particle data live in versioned JSON files under
``data/lexicon/<version>/`` with schemas under ``data/lexicon/schema/``.
This module validates the data invariants that must hold before morphology or
parsing can use the lexicon.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from .errors import LexiconError
from .phonology import (
    is_native_ascii,
    validate_native_word_shape,
    validate_root_form,
    validate_syllable,
)

WORD_CLASSES = ("E", "P", "M", "A", "N")
WORD_CLASS_SET = frozenset(WORD_CLASSES)

NUMBER_VALUES = ("singular", "plural", "unspec")
NUMBER_VALUE_SET = frozenset(NUMBER_VALUES)

TENSE_VALUES = ("past", "present", "future", "unspec")
TENSE_VALUE_SET = frozenset(TENSE_VALUES)

ASPECT_VALUES = ("perfective", "imperfective", "habitual", "unspec")
ASPECT_VALUE_SET = frozenset(ASPECT_VALUES)

DERIVATION_OPERATIONS = (
    "action",
    "actor",
    "result",
    "instrument",
    "place",
    "collective",
    "opposite",
    "diminutive",
    "augmentative",
    "resemblance",
    "quality",
    "member",
)
DERIVATION_OPERATION_SET = frozenset(DERIVATION_OPERATIONS)

ROLE_NAMES = (
    "agent",
    "patient",
    "theme",
    "recipient",
    "experiencer",
    "instrument",
    "location",
    "time",
    "cause",
    "purpose",
    "comitative",
    "source",
    "goal",
    "manner",
)
ROLE_NAME_SET = frozenset(ROLE_NAMES)

PARTICLE_CATEGORIES = (
    "clause_type",
    "negation",
    "modality",
    "evidentiality",
    "politeness",
    "role",
    "topic_focus",
    "quantifier",
    "definiteness",
    "countability",
    "clusivity",
    "connective",
    "name_marker",
)
PARTICLE_CATEGORY_SET = frozenset(PARTICLE_CATEGORIES)

# Spec v0.2 §3.3 closed grammatical roots.
GRAMMATICAL_ROOT_FORMS = frozenset(
    {"mira", "selu", "tavi", "zalu", "ziru", "kave", "vesa"}
)

# Spec v0.2 §4.1–§4.5 closed particle values per category. ``role`` includes the
# abstract displaced-subject/displaced-object values ``subject`` and ``object``
# plus the semantic roles that have a dedicated role particle in §4.2.
PARTICLE_VALUES_BY_CATEGORY: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "clause_type": frozenset({"polar_question", "content_question", "command"}),
        "negation": frozenset({"negative"}),
        "modality": frozenset({"possible", "necessary", "unspec"}),
        "evidentiality": frozenset({"witnessed", "hearsay", "inferred", "unspec"}),
        "politeness": frozenset({"informal", "formal", "honorific", "unspec"}),
        "role": frozenset(
            {
                "subject",
                "object",
                "recipient",
                "experiencer",
                "instrument",
                "location",
                "time",
                "cause",
                "purpose",
                "comitative",
                "source",
                "goal",
                "manner",
            }
        ),
        "topic_focus": frozenset({"topic", "focus"}),
        "quantifier": frozenset({"existential", "universal", "unspec"}),
        "definiteness": frozenset({"definite", "indefinite", "unspec"}),
        "countability": frozenset({"count", "mass", "unspec"}),
        "clusivity": frozenset({"inclusive", "exclusive", "unspec"}),
        "connective": frozenset({"conjunction", "disjunction"}),
        "name_marker": frozenset({"name"}),
    }
)

# Role particles that can realize a non-core role directly (``subject`` and
# ``object`` resolve to the frame's core roles instead).
_MARKABLE_ROLE_VALUES = PARTICLE_VALUES_BY_CATEGORY["role"] - {"subject", "object"}

_VERSION_RE = re.compile(r"^v[0-9]+\.[0-9]+$")
_NAMESPACE_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_NUMERIC_VALUE_RE = re.compile(r"^-?(0|[1-9][0-9]*)(\.[0-9]+)?$")
_UNIT_RE = re.compile(r"^[A-Za-z%][A-Za-z0-9%._/-]*$")
_TIME_KINDS = frozenset({"absolute", "relative", "duration", "unspec"})

SAMPLE_LEXICON_VERSION = "v0.1"
CORE_LEXICON_VERSION = "v1.0"
DEFAULT_LEXICON_VERSION = CORE_LEXICON_VERSION


@dataclass(frozen=True)
class ParticleEntry:
    form: str
    category: str
    value: str
    meaning: str


@dataclass(frozen=True)
class AffixEntry:
    form: str
    category: str
    meaning: str
    word_class: str | None = None
    value: str | None = None
    operation: str | None = None
    # Ordered (input_class, output_class) rules for derivation suffixes.
    rules: tuple[tuple[str, str], ...] = ()

    def apply_derivation(self, input_class: str) -> str | None:
        """Return the output class for *input_class*, or None if illegal."""

        for source, target in self.rules:
            if source == input_class:
                return target
        return None


@dataclass(frozen=True)
class PredicateFrame:
    subject_role: str
    object_role: str
    roles: Mapping[str, str]
    role_rank: tuple[str, ...]


@dataclass(frozen=True)
class RootEntry:
    form: str
    lexical_class: str
    kind: str  # "content" or "grammatical"
    gloss: str
    examples: tuple[str, ...] = ()
    predicate_frame: PredicateFrame | None = None
    # Optional class-N metadata (spec v0.2 §3.2/§4.8): cardinal numeric value,
    # normalized measurement unit, and time-word kind/value.
    numeric_value: str | None = None
    unit: str | None = None
    time_kind: str | None = None
    time_value: str | None = None

    @property
    def is_grammatical(self) -> bool:
        return self.kind == "grammatical"

    @property
    def is_content(self) -> bool:
        return self.kind == "content"

    @property
    def is_number_root(self) -> bool:
        return self.numeric_value is not None

    @property
    def is_unit_root(self) -> bool:
        return self.unit is not None

    @property
    def is_time_root(self) -> bool:
        return self.time_value is not None or self.time_kind in {
            "absolute",
            "relative",
            "duration",
        }


def _require_nonempty_str(value: Any, context: str) -> str:
    if not isinstance(value, str) or not value:
        raise LexiconError(f"{context} must be a non-empty string")
    return value


def _require_exact_keys(
    record: Any,
    *,
    required: Iterable[str],
    optional: Iterable[str] = (),
    context: str,
) -> Mapping[str, Any]:
    if not isinstance(record, Mapping):
        raise LexiconError(f"{context} must be a JSON object")
    if any(not isinstance(key, str) for key in record):
        raise LexiconError(f"{context} keys must be strings")
    required_set = set(required)
    optional_set = set(optional)
    keys = set(record)
    missing = required_set - keys
    if missing:
        raise LexiconError(
            f"{context} is missing required field(s): {', '.join(sorted(missing))}"
        )
    extra = keys - required_set - optional_set
    if extra:
        raise LexiconError(
            f"{context} has unknown field(s): {', '.join(sorted(extra))}"
        )
    return record


def _normalize_affix_entry(affix: AffixEntry, context: str) -> AffixEntry:
    """Validate an :class:`AffixEntry` and return a normalized copy."""

    if not isinstance(affix, AffixEntry):
        raise LexiconError(f"{context} must be an AffixEntry")
    form = _require_nonempty_str(affix.form, f"{context}.form")
    meaning = _require_nonempty_str(affix.meaning, f"{context}.meaning")
    try:
        validate_syllable(form)
    except Exception as exc:  # PhonologyError carries the useful details
        raise LexiconError(
            f"{context}.form {form!r} is not a valid bound suffix syllable: {exc}"
        ) from exc

    category = _require_nonempty_str(affix.category, f"{context}.category")
    if category == "word_class":
        word_class = _require_nonempty_str(affix.word_class, f"{context}.word_class")
        if word_class not in WORD_CLASS_SET:
            raise LexiconError(
                f"{context} has invalid word_class {word_class!r}; "
                f"expected one of {', '.join(WORD_CLASSES)}"
            )
        if affix.value is not None or affix.operation is not None or affix.rules:
            raise LexiconError(f"{context} word_class affix has extraneous fields")
        return AffixEntry(
            form=form, category="word_class", meaning=meaning, word_class=word_class
        )

    if category in {"number", "tense", "aspect"}:
        value = _require_nonempty_str(affix.value, f"{context}.value")
        allowed = {
            "number": NUMBER_VALUE_SET,
            "tense": TENSE_VALUE_SET,
            "aspect": ASPECT_VALUE_SET,
        }[category]
        if value not in allowed:
            raise LexiconError(f"{context} has invalid {category} value {value!r}")
        if affix.word_class is not None or affix.operation is not None or affix.rules:
            raise LexiconError(f"{context} {category} affix has extraneous fields")
        return AffixEntry(
            form=form, category=category, meaning=meaning, value=value
        )

    if category == "derivation":
        operation = _require_nonempty_str(affix.operation, f"{context}.operation")
        if operation not in DERIVATION_OPERATION_SET:
            raise LexiconError(
                f"{context} has invalid derivation operation {operation!r}"
            )
        raw_rules = affix.rules
        if isinstance(raw_rules, (str, bytes)) or not isinstance(
            raw_rules, (list, tuple)
        ):
            raise LexiconError(f"{context}.rules must be a non-empty sequence")
        if not raw_rules:
            raise LexiconError(f"{context}.rules must be a non-empty array")
        rules: list[tuple[str, str]] = []
        seen_sources: set[str] = set()
        for rule_index, raw_rule in enumerate(raw_rules):
            rule_context = f"{context}.rules[{rule_index}]"
            if not isinstance(raw_rule, (list, tuple)) or len(raw_rule) != 2:
                raise LexiconError(
                    f"{rule_context} must be a (from, to) pair"
                )
            source = _require_nonempty_str(raw_rule[0], f"{rule_context}.from")
            target = _require_nonempty_str(raw_rule[1], f"{rule_context}.to")
            if source not in WORD_CLASS_SET:
                raise LexiconError(
                    f"{rule_context}.from has invalid class {source!r}"
                )
            if target not in WORD_CLASS_SET:
                raise LexiconError(
                    f"{rule_context}.to has invalid class {target!r}"
                )
            if source in seen_sources:
                raise LexiconError(
                    f"{context}.rules has duplicate input class {source!r}"
                )
            seen_sources.add(source)
            rules.append((source, target))
        if affix.word_class is not None or affix.value is not None:
            raise LexiconError(f"{context} derivation affix has extraneous fields")
        return AffixEntry(
            form=form,
            category="derivation",
            meaning=meaning,
            operation=operation,
            rules=tuple(rules),
        )

    raise LexiconError(f"{context} has unknown category {category!r}")


def _parse_affix_record(record: Any, index: int) -> AffixEntry:
    context = f"affix record #{index}"
    if not isinstance(record, Mapping):
        raise LexiconError(f"{context} must be a JSON object")
    category = _require_nonempty_str(record.get("category"), f"{context}.category")
    rules: list[tuple[Any, Any]] = []
    if category == "word_class":
        _require_exact_keys(
            record, required=("form", "category", "meaning", "word_class"), context=context
        )
    elif category in {"number", "tense", "aspect"}:
        _require_exact_keys(
            record, required=("form", "category", "value", "meaning"), context=context
        )
    elif category == "derivation":
        _require_exact_keys(
            record,
            required=("form", "category", "meaning", "operation", "rules"),
            context=context,
        )
        raw_rules = record["rules"]
        if not isinstance(raw_rules, list):
            raise LexiconError(f"{context}.rules must be an array")
        for rule_index, raw_rule in enumerate(raw_rules):
            rule_context = f"{context}.rules[{rule_index}]"
            _require_exact_keys(
                raw_rule, required=("from", "to"), context=rule_context
            )
            rules.append((raw_rule["from"], raw_rule["to"]))
    else:
        raise LexiconError(f"{context} has unknown category {category!r}")

    return _normalize_affix_entry(
        AffixEntry(
            form=record.get("form"),
            category=category,
            meaning=record.get("meaning"),
            word_class=record.get("word_class"),
            value=record.get("value"),
            operation=record.get("operation"),
            rules=tuple(rules),
        ),
        context,
    )


def _normalize_particle_entry(
    particle: ParticleEntry, context: str
) -> ParticleEntry:
    if not isinstance(particle, ParticleEntry):
        raise LexiconError(f"{context} must be a ParticleEntry")
    form = _require_nonempty_str(particle.form, f"{context}.form")
    category = _require_nonempty_str(particle.category, f"{context}.category")
    value = _require_nonempty_str(particle.value, f"{context}.value")
    meaning = _require_nonempty_str(particle.meaning, f"{context}.meaning")
    if category not in PARTICLE_CATEGORY_SET:
        raise LexiconError(f"{context} has unknown category {category!r}")
    if value not in PARTICLE_VALUES_BY_CATEGORY[category]:
        raise LexiconError(
            f"{context} has invalid value {value!r} for particle category {category!r}"
        )
    try:
        validate_syllable(form)
    except Exception as exc:
        raise LexiconError(
            f"{context}.form {form!r} is not a valid particle syllable: {exc}"
        ) from exc
    return ParticleEntry(form=form, category=category, value=value, meaning=meaning)


def _parse_particle_record(record: Any, index: int) -> ParticleEntry:
    context = f"particle record #{index}"
    _require_exact_keys(
        record,
        required=("form", "category", "value", "meaning"),
        context=context,
    )
    return _normalize_particle_entry(
        ParticleEntry(
            form=record["form"],
            category=record["category"],
            value=record["value"],
            meaning=record["meaning"],
        ),
        context,
    )


def _normalize_predicate_frame(
    frame: Any, context: str
) -> PredicateFrame:
    if not isinstance(frame, PredicateFrame):
        raise LexiconError(f"{context} must be a PredicateFrame")
    if not isinstance(frame.roles, Mapping):
        raise LexiconError(f"{context}.roles must be a non-empty object")
    if isinstance(frame.role_rank, (str, bytes)) or not isinstance(
        frame.role_rank, (list, tuple)
    ):
        raise LexiconError(f"{context}.role_rank must be a non-empty array")
    return _normalize_predicate_frame_checked(
        frame.subject_role,
        frame.object_role,
        frame.roles,
        frame.role_rank,
        context,
    )


def _parse_predicate_frame(record: Any, context: str) -> PredicateFrame:
    _require_exact_keys(
        record,
        required=("subject_role", "object_role", "roles", "role_rank"),
        context=context,
    )
    raw_roles = record["roles"]
    if not isinstance(raw_roles, Mapping):
        raise LexiconError(f"{context}.roles must be a non-empty object")
    raw_rank = record["role_rank"]
    if not isinstance(raw_rank, list):
        raise LexiconError(f"{context}.role_rank must be a non-empty array")
    return _normalize_predicate_frame_checked(
        record["subject_role"],
        record["object_role"],
        raw_roles,
        raw_rank,
        context,
    )


def _normalize_predicate_frame_checked(
    subject_role: Any,
    object_role: Any,
    raw_roles: Mapping[Any, Any],
    raw_rank: Iterable[Any],
    context: str,
) -> PredicateFrame:
    subject_role = _require_nonempty_str(subject_role, f"{context}.subject_role")
    object_role = _require_nonempty_str(object_role, f"{context}.object_role")
    if subject_role not in ROLE_NAME_SET:
        raise LexiconError(f"{context}.subject_role is not a permitted role")
    if object_role not in ROLE_NAME_SET:
        raise LexiconError(f"{context}.object_role is not a permitted role")
    if subject_role == object_role:
        raise LexiconError(f"{context} must use distinct subject and object roles")

    if not raw_roles:
        raise LexiconError(f"{context}.roles must be a non-empty object")
    roles: dict[str, str] = {}
    for role, requirement in raw_roles.items():
        if not isinstance(role, str) or role not in ROLE_NAME_SET:
            raise LexiconError(f"{context}.roles has unknown role {role!r}")
        if not isinstance(requirement, str) or requirement not in {
            "required",
            "optional",
        }:
            raise LexiconError(
                f"{context}.roles[{role!r}] must be 'required' or 'optional'"
            )
        roles[role] = requirement
    if subject_role not in roles:
        raise LexiconError(f"{context}.roles must include subject_role")
    if object_role not in roles:
        raise LexiconError(f"{context}.roles must include object_role")
    unrealizable = sorted(
        role
        for role in roles
        if role not in {subject_role, object_role}
        and role not in _MARKABLE_ROLE_VALUES
    )
    if unrealizable:
        raise LexiconError(
            f"{context}.roles includes role(s) that cannot be realized on the "
            f"surface syntax by an argument slot or role particle: "
            f"{', '.join(unrealizable)}; only subject_role/object_role and "
            "roles with a dedicated role particle are permitted"
        )

    rank_list = list(raw_rank)
    if not rank_list:
        raise LexiconError(f"{context}.role_rank must be a non-empty array")
    for role in rank_list:
        if not isinstance(role, str) or role not in ROLE_NAME_SET:
            raise LexiconError(f"{context}.role_rank contains an unknown role")
    if len(set(rank_list)) != len(rank_list):
        raise LexiconError(f"{context}.role_rank contains duplicate roles")
    if set(rank_list) != set(roles):
        raise LexiconError(
            f"{context}.role_rank must list exactly the roles in {context}.roles"
        )
    expected_rank = [subject_role, object_role] + [
        role
        for role in ROLE_NAMES
        if role in roles and role not in {subject_role, object_role}
    ]
    if rank_list != expected_rank:
        raise LexiconError(
            f"{context}.role_rank must follow canonical scope order "
            f"{expected_rank!r} (subject_role, object_role, then remaining roles "
            "in canonical order; got "
            f"{rank_list!r})"
        )
    return PredicateFrame(
        subject_role=subject_role,
        object_role=object_role,
        roles=MappingProxyType(roles),
        role_rank=tuple(rank_list),
    )


def _validate_root_rules(
    form: str, lexical_class: str, kind: str, has_frame: bool, context: str
) -> None:
    if lexical_class not in WORD_CLASS_SET:
        raise LexiconError(f"{context} has invalid lexical_class {lexical_class!r}")
    if kind not in {"content", "grammatical"}:
        raise LexiconError(f"{context} has invalid kind {kind!r}")
    if kind == "grammatical" and form not in GRAMMATICAL_ROOT_FORMS:
        raise LexiconError(
            f"{context} has form {form!r}: only the reserved grammatical roots "
            f"({', '.join(sorted(GRAMMATICAL_ROOT_FORMS))}) may use kind 'grammatical'"
        )
    if form in GRAMMATICAL_ROOT_FORMS and kind != "grammatical":
        raise LexiconError(
            f"{context} reserved root {form!r} must have kind 'grammatical'"
        )
    if kind == "grammatical":
        if lexical_class != "E":
            raise LexiconError(
                f"{context} is grammatical; reserved roots must have lexical_class E"
            )
        if has_frame:
            raise LexiconError(
                f"{context} is grammatical and cannot define a predicate_frame"
            )
    if has_frame and (lexical_class != "P" or kind != "content"):
        raise LexiconError(
            f"{context} may only define predicate_frame on a content P root"
        )


def _normalize_n_metadata(
    *,
    root: RootEntry,
    context: str,
) -> tuple[str | None, str | None, str | None, str | None]:
    """Validate class-N number/unit/time metadata (spec v0.2 §4.8)."""

    numeric_value = root.numeric_value
    unit = root.unit
    time_kind = root.time_kind
    time_value = root.time_value
    has_metadata = any(
        value is not None
        for value in (numeric_value, unit, time_kind, time_value)
    )
    if not has_metadata:
        return None, None, None, None
    if root.lexical_class != "N" or root.kind != "content":
        raise LexiconError(
            f"{context} number/unit/time metadata is permitted only on "
            "content class-N roots"
        )

    if numeric_value is not None:
        if not isinstance(numeric_value, str) or not _NUMERIC_VALUE_RE.fullmatch(
            numeric_value
        ):
            raise LexiconError(
                f"{context}.numeric_value must be a canonical signed decimal string"
            )
        if unit is not None or time_kind is not None or time_value is not None:
            raise LexiconError(
                f"{context} numeric_value cannot be combined with unit/time metadata"
            )
        return numeric_value, None, None, None

    if unit is not None:
        if not isinstance(unit, str) or not _UNIT_RE.fullmatch(unit):
            raise LexiconError(
                f"{context}.unit must be a non-empty normalized unit symbol"
            )
        if time_value is not None:
            raise LexiconError(
                f"{context} unit cannot be combined with time_value"
            )
        if time_kind is not None:
            if not isinstance(time_kind, str) or time_kind != "duration":
                raise LexiconError(
                    f"{context}.time_kind with a unit must be 'duration'"
                )
        return None, unit, time_kind, None

    if time_kind is not None:
        if not isinstance(time_kind, str) or time_kind not in _TIME_KINDS:
            raise LexiconError(f"{context}.time_kind has invalid value {time_kind!r}")
        if time_kind == "duration":
            raise LexiconError(
                f"{context} duration time root must define a normalized unit"
            )
        if time_kind == "unspec":
            if time_value is not None:
                raise LexiconError(
                    f"{context} unspec time_kind cannot be combined with time_value"
                )
            return None, None, "unspec", None
        if not isinstance(time_value, str) or not time_value:
            raise LexiconError(
                f"{context} {time_kind} time root must define a non-empty time_value"
            )
        return None, None, time_kind, time_value

    if time_value is not None:
        raise LexiconError(
            f"{context}.time_value requires time_kind absolute or relative"
        )
    return None, None, None, None


def _normalize_root_entry(
    root: RootEntry, *, suffix_forms: frozenset[str], context: str
) -> RootEntry:
    if not isinstance(root, RootEntry):
        raise LexiconError(f"{context} must be a RootEntry")
    form = _require_nonempty_str(root.form, f"{context}.form")
    if not is_native_ascii(form) or form != form.lower():
        raise LexiconError(f"{context}.form must be lowercase ASCII")
    lexical_class = _require_nonempty_str(
        root.lexical_class, f"{context}.lexical_class"
    )
    kind = _require_nonempty_str(root.kind, f"{context}.kind")
    gloss = _require_nonempty_str(root.gloss, f"{context}.gloss")
    try:
        validate_root_form(form, suffix_forms)
    except Exception as exc:
        raise LexiconError(f"{context}.form {form!r}: {exc}") from exc

    _validate_root_rules(
        form, lexical_class, kind, root.predicate_frame is not None, context
    )

    raw_examples = root.examples
    if isinstance(raw_examples, (str, bytes)) or not isinstance(
        raw_examples, (list, tuple)
    ):
        raise LexiconError(f"{context}.examples must be an array")
    examples: list[str] = []
    for example_index, example in enumerate(raw_examples):
        if not isinstance(example, str) or not example:
            raise LexiconError(
                f"{context}.examples[{example_index}] must be a non-empty string"
            )
        try:
            validate_native_word_shape(example)
        except Exception as exc:
            raise LexiconError(
                f"{context}.examples[{example_index}] {example!r}: {exc}"
            ) from exc
        examples.append(example)
    if len(set(examples)) != len(examples):
        raise LexiconError(f"{context}.examples contains duplicates")

    predicate_frame = (
        _normalize_predicate_frame(
            root.predicate_frame, f"{context}.predicate_frame"
        )
        if root.predicate_frame is not None
        else None
    )
    numeric_value, unit, time_kind, time_value = _normalize_n_metadata(
        root=RootEntry(
            form=form,
            lexical_class=lexical_class,
            kind=kind,
            gloss=gloss,
            numeric_value=root.numeric_value,
            unit=root.unit,
            time_kind=root.time_kind,
            time_value=root.time_value,
        ),
        context=context,
    )
    return RootEntry(
        form=form,
        lexical_class=lexical_class,
        kind=kind,
        gloss=gloss,
        examples=tuple(examples),
        predicate_frame=predicate_frame,
        numeric_value=numeric_value,
        unit=unit,
        time_kind=time_kind,
        time_value=time_value,
    )


def _parse_root_record(
    record: Any,
    index: int,
    *,
    suffix_forms: frozenset[str],
) -> RootEntry:
    context = f"root record #{index}"
    _require_exact_keys(
        record,
        required=("form", "lexical_class", "kind", "gloss"),
        optional=(
            "examples",
            "predicate_frame",
            "numeric_value",
            "unit",
            "time_kind",
            "time_value",
        ),
        context=context,
    )
    raw_examples = record.get("examples", [])
    if not isinstance(raw_examples, list):
        raise LexiconError(f"{context}.examples must be an array")
    raw_frame = record.get("predicate_frame")
    predicate_frame = (
        _parse_predicate_frame(raw_frame, f"{context}.predicate_frame")
        if raw_frame is not None
        else None
    )
    return _normalize_root_entry(
        RootEntry(
            form=record["form"],
            lexical_class=record["lexical_class"],
            kind=record["kind"],
            gloss=record["gloss"],
            examples=tuple(raw_examples),
            predicate_frame=predicate_frame,
            numeric_value=record.get("numeric_value"),
            unit=record.get("unit"),
            time_kind=record.get("time_kind"),
            time_value=record.get("time_value"),
        ),
        suffix_forms=suffix_forms,
        context=context,
    )


class Lexicon:
    """Validated, immutable view of a versioned lexicon."""

    def __init__(
        self,
        *,
        version: str,
        namespace: str,
        roots: Iterable[RootEntry],
        affixes: Iterable[AffixEntry],
        particles: Iterable[ParticleEntry],
    ) -> None:
        if not isinstance(version, str) or not _VERSION_RE.fullmatch(version):
            raise LexiconError(f"lexicon_version {version!r} must look like 'v<major>.<minor>'")
        if not isinstance(namespace, str) or not _NAMESPACE_RE.fullmatch(namespace):
            raise LexiconError(
                f"namespace {namespace!r} must match ^[a-z][a-z0-9-]*$"
            )
        self.version = version
        self.namespace = namespace

        try:
            affix_list = tuple(affixes)
            particle_list = tuple(particles)
            root_list = tuple(roots)
        except TypeError as exc:
            raise LexiconError(
                "roots, affixes, and particles must be iterables of lexicon entries"
            ) from exc

        affix_by_form: dict[str, AffixEntry] = {}
        normalized_affixes: list[AffixEntry] = []
        for index, raw_affix in enumerate(affix_list, start=1):
            affix = _normalize_affix_entry(raw_affix, f"affix #{index}")
            if affix.form in affix_by_form:
                raise LexiconError(f"duplicate affix form {affix.form!r}")
            affix_by_form[affix.form] = affix
            normalized_affixes.append(affix)
        affix_list = tuple(normalized_affixes)
        suffix_forms = frozenset(affix_by_form)

        # Validate the complete closed affix inventory for spec v0.2 slots.
        word_class_by_class: dict[str, AffixEntry] = {}
        number_by_value: dict[str, AffixEntry] = {}
        tense_by_value: dict[str, AffixEntry] = {}
        aspect_by_value: dict[str, AffixEntry] = {}
        derivation_by_operation: dict[str, AffixEntry] = {}
        for affix in affix_list:
            if affix.category == "word_class" and affix.word_class is not None:
                if affix.word_class in word_class_by_class:
                    raise LexiconError(
                        f"duplicate word-class suffix for {affix.word_class!r}"
                    )
                word_class_by_class[affix.word_class] = affix
            elif affix.category == "number" and affix.value is not None:
                if affix.value in number_by_value:
                    raise LexiconError(f"duplicate number suffix for {affix.value!r}")
                number_by_value[affix.value] = affix
            elif affix.category == "tense" and affix.value is not None:
                if affix.value in tense_by_value:
                    raise LexiconError(f"duplicate tense suffix for {affix.value!r}")
                tense_by_value[affix.value] = affix
            elif affix.category == "aspect" and affix.value is not None:
                if affix.value in aspect_by_value:
                    raise LexiconError(f"duplicate aspect suffix for {affix.value!r}")
                aspect_by_value[affix.value] = affix
            elif affix.category == "derivation" and affix.operation is not None:
                if affix.operation in derivation_by_operation:
                    raise LexiconError(
                        f"duplicate derivation suffix for {affix.operation!r}"
                    )
                derivation_by_operation[affix.operation] = affix
            else:
                raise LexiconError(
                    f"affix {affix.form!r} has inconsistent category fields"
                )

        for label, mapping, expected in (
            ("word_class", word_class_by_class, WORD_CLASS_SET),
            ("number", number_by_value, NUMBER_VALUE_SET),
            ("tense", tense_by_value, TENSE_VALUE_SET),
            ("aspect", aspect_by_value, ASPECT_VALUE_SET),
            ("derivation", derivation_by_operation, DERIVATION_OPERATION_SET),
        ):
            if set(mapping) != set(expected):
                missing = sorted(set(expected) - set(mapping))
                raise LexiconError(
                    f"{label} affix inventory is incomplete; missing: {', '.join(missing)}"
                )

        particle_by_form: dict[str, ParticleEntry] = {}
        normalized_particles: list[ParticleEntry] = []
        for index, raw_particle in enumerate(particle_list, start=1):
            particle = _normalize_particle_entry(raw_particle, f"particle #{index}")
            if particle.form in particle_by_form:
                raise LexiconError(f"duplicate particle form {particle.form!r}")
            if particle.form in affix_by_form:
                raise LexiconError(
                    f"form {particle.form!r} is both a particle and a bound suffix"
                )
            particle_by_form[particle.form] = particle
            normalized_particles.append(particle)

        particle_values: dict[str, dict[str, ParticleEntry]] = {}
        for particle in normalized_particles:
            by_value = particle_values.setdefault(particle.category, {})
            if particle.value in by_value:
                raise LexiconError(
                    f"duplicate particle value {particle.value!r} in category "
                    f"{particle.category!r} (forms {by_value[particle.value].form!r} "
                    f"and {particle.form!r})"
                )
            by_value[particle.value] = particle
        for category, expected_values in PARTICLE_VALUES_BY_CATEGORY.items():
            actual_values = set(particle_values.get(category, {}))
            if actual_values != set(expected_values):
                missing = sorted(set(expected_values) - actual_values)
                extra = sorted(actual_values - set(expected_values))
                detail = []
                if missing:
                    detail.append("missing values: " + ", ".join(missing))
                if extra:
                    detail.append("unexpected values: " + ", ".join(extra))
                raise LexiconError(
                    f"particle inventory for category {category!r} is incomplete "
                    f"or invalid ({'; '.join(detail)})"
                )

        self.particles: Mapping[str, ParticleEntry] = MappingProxyType(particle_by_form)
        self.affixes: tuple[AffixEntry, ...] = tuple(normalized_affixes)
        self.affix_by_form: Mapping[str, AffixEntry] = MappingProxyType(affix_by_form)
        self.suffix_forms: frozenset[str] = suffix_forms

        root_by_form: dict[str, RootEntry] = {}
        for index, raw_root in enumerate(root_list, start=1):
            root = _normalize_root_entry(
                raw_root, suffix_forms=suffix_forms, context=f"root #{index}"
            )
            if root.form in root_by_form:
                raise LexiconError(f"duplicate root form {root.form!r}")
            root_by_form[root.form] = root
        missing_grammatical = sorted(GRAMMATICAL_ROOT_FORMS - set(root_by_form))
        if missing_grammatical:
            raise LexiconError(
                "root inventory is missing reserved grammatical root(s): "
                + ", ".join(missing_grammatical)
            )

        self.roots: Mapping[str, RootEntry] = MappingProxyType(root_by_form)

        self.word_class_by_class: Mapping[str, AffixEntry] = MappingProxyType(
            word_class_by_class
        )
        self.number_by_value: Mapping[str, AffixEntry] = MappingProxyType(
            number_by_value
        )
        self.tense_by_value: Mapping[str, AffixEntry] = MappingProxyType(
            tense_by_value
        )
        self.aspect_by_value: Mapping[str, AffixEntry] = MappingProxyType(
            aspect_by_value
        )
        self.derivation_by_operation: Mapping[str, AffixEntry] = MappingProxyType(
            derivation_by_operation
        )

        self.word_class_by_suffix: Mapping[str, AffixEntry] = MappingProxyType(
            {a.form: a for a in word_class_by_class.values()}
        )
        self.number_by_suffix: Mapping[str, AffixEntry] = MappingProxyType(
            {a.form: a for a in number_by_value.values()}
        )
        self.tense_by_suffix: Mapping[str, AffixEntry] = MappingProxyType(
            {a.form: a for a in tense_by_value.values()}
        )
        self.aspect_by_suffix: Mapping[str, AffixEntry] = MappingProxyType(
            {a.form: a for a in aspect_by_value.values()}
        )
        self.derivation_by_suffix: Mapping[str, AffixEntry] = MappingProxyType(
            {a.form: a for a in derivation_by_operation.values()}
        )

    @classmethod
    def from_records(
        cls,
        *,
        version: str,
        namespace: str,
        affix_records: Iterable[Any],
        particle_records: Iterable[Any],
        root_records: Iterable[Any],
    ) -> "Lexicon":
        """Build a validated lexicon from raw JSON-like record dictionaries."""

        try:
            affixes = [
                _parse_affix_record(record, index)
                for index, record in enumerate(affix_records, start=1)
            ]
            particles = [
                _parse_particle_record(record, index)
                for index, record in enumerate(particle_records, start=1)
            ]
        except TypeError as exc:
            raise LexiconError("affix_records and particle_records must be iterables") from exc

        suffix_forms = frozenset(affix.form for affix in affixes)
        try:
            roots = [
                _parse_root_record(record, index, suffix_forms=suffix_forms)
                for index, record in enumerate(root_records, start=1)
            ]
        except TypeError as exc:
            raise LexiconError("root_records must be an iterable") from exc

        return cls(
            version=version,
            namespace=namespace,
            roots=roots,
            affixes=affixes,
            particles=particles,
        )

    @classmethod
    def from_files(
        cls,
        *,
        affixes_path: str | Path,
        particles_path: str | Path,
        roots_path: str | Path,
    ) -> "Lexicon":
        affix_doc = _read_json_object(affixes_path)
        particle_doc = _read_json_object(particles_path)
        root_doc = _read_json_object(roots_path)

        _require_exact_keys(
            affix_doc,
            required=("lexicon_version", "namespace", "affixes"),
            context=str(affixes_path),
        )
        _require_exact_keys(
            particle_doc,
            required=("lexicon_version", "namespace", "particles"),
            context=str(particles_path),
        )
        _require_exact_keys(
            root_doc,
            required=("lexicon_version", "namespace", "roots"),
            context=str(roots_path),
        )

        affix_version = _require_nonempty_str(
            affix_doc["lexicon_version"], f"{affixes_path}: lexicon_version"
        )
        particle_version = _require_nonempty_str(
            particle_doc["lexicon_version"], f"{particles_path}: lexicon_version"
        )
        root_version = _require_nonempty_str(
            root_doc["lexicon_version"], f"{roots_path}: lexicon_version"
        )
        if not (affix_version == particle_version == root_version):
            raise LexiconError(
                "lexicon_version must agree across affixes, particles, and roots files"
            )

        affix_namespace = _require_nonempty_str(
            affix_doc["namespace"], f"{affixes_path}: namespace"
        )
        particle_namespace = _require_nonempty_str(
            particle_doc["namespace"], f"{particles_path}: namespace"
        )
        root_namespace = _require_nonempty_str(
            root_doc["namespace"], f"{roots_path}: namespace"
        )
        if not (affix_namespace == particle_namespace == root_namespace):
            raise LexiconError(
                "namespace must agree across affixes, particles, and roots files"
            )

        raw_affixes = affix_doc["affixes"]
        raw_particles = particle_doc["particles"]
        raw_roots = root_doc["roots"]
        if not isinstance(raw_affixes, list) or not raw_affixes:
            raise LexiconError(f"{affixes_path}: 'affixes' must be a non-empty array")
        if not isinstance(raw_particles, list) or not raw_particles:
            raise LexiconError(
                f"{particles_path}: 'particles' must be a non-empty array"
            )
        if not isinstance(raw_roots, list) or not raw_roots:
            raise LexiconError(f"{roots_path}: 'roots' must be a non-empty array")
        return cls.from_records(
            version=affix_version,
            namespace=affix_namespace,
            affix_records=raw_affixes,
            particle_records=raw_particles,
            root_records=raw_roots,
        )

    @classmethod
    def load(cls, directory: str | Path) -> "Lexicon":
        """Load ``affixes.json``, ``particles.json``, and ``roots.json``."""

        path = Path(directory)
        return cls.from_files(
            affixes_path=path / "affixes.json",
            particles_path=path / "particles.json",
            roots_path=path / "roots.json",
        )

    @classmethod
    def load_version(cls, version: str) -> "Lexicon":
        """Load a checked-in lexicon version such as ``v0.1`` or ``v1.0``."""

        if not isinstance(version, str) or not _VERSION_RE.fullmatch(version):
            raise LexiconError(
                f"lexicon_version {version!r} must look like 'v<major>.<minor>'"
            )
        directory = lexicon_directory(version)
        if not directory.is_dir():
            raise LexiconError(f"unknown lexicon version {version!r}")
        return cls.load(directory)

    @classmethod
    def available_versions(cls) -> tuple[str, ...]:
        """Return checked-in lexicon directories in version order."""

        root = _lexicon_data_root()
        if not root.is_dir():
            return ()
        versions = sorted(
            (
                entry.name
                for entry in root.iterdir()
                if entry.is_dir() and _VERSION_RE.fullmatch(entry.name)
            ),
            key=_version_sort_key,
        )
        return tuple(versions)

    @classmethod
    def load_default(cls) -> "Lexicon":
        """Load the default checked-in v1.0 core lexicon."""

        return cls.load(DEFAULT_LEXICON_DIR)

    def root(self, form: str) -> RootEntry:
        try:
            return self.roots[form]
        except KeyError as exc:
            raise LexiconError(f"unknown root {form!r}") from exc

    def particle(self, form: str) -> ParticleEntry:
        try:
            return self.particles[form]
        except KeyError as exc:
            raise LexiconError(f"unknown particle {form!r}") from exc

    def is_particle(self, form: str) -> bool:
        return isinstance(form, str) and form in self.particles

    def has_root(self, form: str) -> bool:
        return isinstance(form, str) and form in self.roots


def _read_json_object(path: str | Path) -> dict[str, Any]:
    resolved = Path(path)
    try:
        with resolved.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise LexiconError(f"cannot read lexicon file {resolved}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise LexiconError(f"invalid JSON in {resolved}: {exc}") from exc
    if not isinstance(data, dict):
        raise LexiconError(f"{resolved}: top-level value must be a JSON object")
    return data


def _version_sort_key(version: str) -> tuple[int, int]:
    major, minor = version[1:].split(".", 1)
    return int(major), int(minor)


def _lexicon_data_root() -> Path:
    packaged = PACKAGE_DATA_DIR / "lexicon"
    if packaged.is_dir():
        return packaged
    return REPO_ROOT / "data" / "lexicon"


def lexicon_directory(version: str) -> Path:
    """Return the filesystem directory for *version*.

    Runtime modules prefer packaged data inside ``interlingua/data/`` and fall
    back to the repository checkout layout.
    """

    if not isinstance(version, str) or not _VERSION_RE.fullmatch(version):
        raise LexiconError(
            f"lexicon_version {version!r} must look like 'v<major>.<minor>'"
        )
    return _lexicon_data_root() / version


def load_lexicon_registry(path: str | Path | None = None) -> dict[str, Any]:
    """Load the versioned lexicon namespace registry."""

    resolved = Path(path) if path is not None else LEXICON_REGISTRY_PATH
    document = _read_json_object(resolved)
    _require_exact_keys(
        document,
        required=("registry_version", "namespaces", "reserved_namespaces", "rules"),
        context=str(resolved),
    )
    namespaces = document["namespaces"]
    if not isinstance(namespaces, list) or not namespaces:
        raise LexiconError(f"{resolved}: 'namespaces' must be a non-empty array")
    reserved = document["reserved_namespaces"]
    if not isinstance(reserved, list) or not all(
        isinstance(item, str) and _NAMESPACE_RE.fullmatch(item) for item in reserved
    ):
        raise LexiconError(
            f"{resolved}: 'reserved_namespaces' must be an array of namespace slugs"
        )
    rules = document["rules"]
    if not isinstance(rules, list) or not rules or not all(
        isinstance(item, str) and item for item in rules
    ):
        raise LexiconError(f"{resolved}: 'rules' must be a non-empty string array")
    seen_namespaces: set[str] = set()
    seen_versions: set[str] = set()
    for index, entry in enumerate(namespaces):
        context = f"{resolved}: namespaces[{index}]"
        if not isinstance(entry, Mapping):
            raise LexiconError(f"{context} must be an object")
        namespace = entry.get("namespace")
        if not isinstance(namespace, str) or not _NAMESPACE_RE.fullmatch(namespace):
            raise LexiconError(f"{context}.namespace is not a valid namespace slug")
        if namespace in seen_namespaces:
            raise LexiconError(f"{context} duplicates namespace {namespace!r}")
        seen_namespaces.add(namespace)
        tier = entry.get("tier")
        if not isinstance(tier, str) or not tier:
            raise LexiconError(f"{context}.tier must be a non-empty string")
        status = entry.get("status")
        if status not in {"active", "frozen", "reserved"}:
            raise LexiconError(f"{context}.status must be active, frozen, or reserved")
        versions = entry.get("lexicon_versions")
        if not isinstance(versions, list) or not all(
            isinstance(item, str) and _VERSION_RE.fullmatch(item) for item in versions
        ):
            raise LexiconError(
                f"{context}.lexicon_versions must be an array of v<major>.<minor> strings"
            )
        for version in versions:
            if version in seen_versions:
                raise LexiconError(
                    f"{context} maps lexicon version {version!r} more than once"
                )
            seen_versions.add(version)
        root_file = entry.get("roots_file")
        if not isinstance(root_file, str) or not root_file:
            raise LexiconError(f"{context}.roots_file must be a non-empty string")
        digest = entry.get("roots_sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            raise LexiconError(f"{context}.roots_sha256 must be a SHA-256 hex digest")
    return document


PACKAGE_DATA_DIR = Path(__file__).resolve().parent / "data"
REPO_ROOT = Path(__file__).resolve().parents[2]
LEXICON_REGISTRY_PATH = _lexicon_data_root() / "registry.json"
SAMPLE_LEXICON_DIR = lexicon_directory(SAMPLE_LEXICON_VERSION)
CORE_LEXICON_DIR = lexicon_directory(CORE_LEXICON_VERSION)
DEFAULT_LEXICON_DIR = lexicon_directory(DEFAULT_LEXICON_VERSION)
