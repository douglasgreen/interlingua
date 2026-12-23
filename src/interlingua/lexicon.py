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

_VERSION_RE = re.compile(r"^v[0-9]+\.[0-9]+$")
_NAMESPACE_RE = re.compile(r"^[a-z][a-z0-9-]*$")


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

    @property
    def is_grammatical(self) -> bool:
        return self.kind == "grammatical"

    @property
    def is_content(self) -> bool:
        return self.kind == "content"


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


def _parse_affix_record(record: Any, index: int) -> AffixEntry:
    context = f"affix record #{index}"
    if not isinstance(record, Mapping):
        raise LexiconError(f"{context} must be a JSON object")
    category = record.get("category")
    base_required = ("form", "category", "meaning")
    if category == "word_class":
        _require_exact_keys(
            record,
            required=base_required + ("word_class",),
            context=context,
        )
        form = _require_nonempty_str(record["form"], f"{context}.form")
        meaning = _require_nonempty_str(record["meaning"], f"{context}.meaning")
        word_class = record["word_class"]
        if word_class not in WORD_CLASS_SET:
            raise LexiconError(
                f"{context} has invalid word_class {word_class!r}; "
                f"expected one of {', '.join(WORD_CLASSES)}"
            )
        entry = AffixEntry(
            form=form,
            category="word_class",
            meaning=meaning,
            word_class=word_class,
        )
    elif category in {"number", "tense", "aspect"}:
        _require_exact_keys(
            record,
            required=base_required + ("value",),
            context=context,
        )
        form = _require_nonempty_str(record["form"], f"{context}.form")
        meaning = _require_nonempty_str(record["meaning"], f"{context}.meaning")
        value = _require_nonempty_str(record["value"], f"{context}.value")
        allowed = {
            "number": NUMBER_VALUE_SET,
            "tense": TENSE_VALUE_SET,
            "aspect": ASPECT_VALUE_SET,
        }[category]
        if value not in allowed:
            raise LexiconError(
                f"{context} has invalid {category} value {value!r}"
            )
        entry = AffixEntry(
            form=form,
            category=category,
            meaning=meaning,
            value=value,
        )
    elif category == "derivation":
        _require_exact_keys(
            record,
            required=base_required + ("operation", "rules"),
            context=context,
        )
        form = _require_nonempty_str(record["form"], f"{context}.form")
        meaning = _require_nonempty_str(record["meaning"], f"{context}.meaning")
        operation = record["operation"]
        if operation not in DERIVATION_OPERATION_SET:
            raise LexiconError(
                f"{context} has invalid derivation operation {operation!r}"
            )
        raw_rules = record["rules"]
        if not isinstance(raw_rules, list) or not raw_rules:
            raise LexiconError(f"{context}.rules must be a non-empty array")
        rules: list[tuple[str, str]] = []
        seen_sources: set[str] = set()
        for rule_index, raw_rule in enumerate(raw_rules):
            rule_context = f"{context}.rules[{rule_index}]"
            _require_exact_keys(
                raw_rule,
                required=("from", "to"),
                context=rule_context,
            )
            source = raw_rule["from"]
            target = raw_rule["to"]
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
        entry = AffixEntry(
            form=form,
            category="derivation",
            meaning=meaning,
            operation=operation,
            rules=tuple(rules),
        )
    else:
        raise LexiconError(f"{context} has unknown category {category!r}")
    try:
        validate_syllable(entry.form)
    except Exception as exc:  # PhonologyError carries the useful details
        raise LexiconError(
            f"{context}.form {entry.form!r} is not a valid bound suffix syllable: {exc}"
        ) from exc
    return entry


def _parse_particle_record(record: Any, index: int) -> ParticleEntry:
    context = f"particle record #{index}"
    _require_exact_keys(
        record,
        required=("form", "category", "value", "meaning"),
        context=context,
    )
    form = _require_nonempty_str(record["form"], f"{context}.form")
    category = _require_nonempty_str(record["category"], f"{context}.category")
    value = _require_nonempty_str(record["value"], f"{context}.value")
    meaning = _require_nonempty_str(record["meaning"], f"{context}.meaning")
    if category not in PARTICLE_CATEGORY_SET:
        raise LexiconError(f"{context} has unknown category {category!r}")
    try:
        validate_syllable(form)
    except Exception as exc:
        raise LexiconError(
            f"{context}.form {form!r} is not a valid particle syllable: {exc}"
        ) from exc
    return ParticleEntry(form=form, category=category, value=value, meaning=meaning)


def _parse_predicate_frame(record: Any, context: str) -> PredicateFrame:
    _require_exact_keys(
        record,
        required=("subject_role", "object_role", "roles", "role_rank"),
        context=context,
    )
    subject_role = record["subject_role"]
    object_role = record["object_role"]
    if subject_role not in ROLE_NAME_SET:
        raise LexiconError(f"{context}.subject_role is not a permitted role")
    if object_role not in ROLE_NAME_SET:
        raise LexiconError(f"{context}.object_role is not a permitted role")
    if subject_role == object_role:
        raise LexiconError(f"{context} must use distinct subject and object roles")
    raw_roles = record["roles"]
    if not isinstance(raw_roles, Mapping) or not raw_roles:
        raise LexiconError(f"{context}.roles must be a non-empty object")
    roles: dict[str, str] = {}
    for role, requirement in raw_roles.items():
        if role not in ROLE_NAME_SET:
            raise LexiconError(f"{context}.roles has unknown role {role!r}")
        if requirement not in {"required", "optional"}:
            raise LexiconError(
                f"{context}.roles[{role!r}] must be 'required' or 'optional'"
            )
        roles[role] = requirement
    if subject_role not in roles:
        raise LexiconError(f"{context}.roles must include subject_role")
    if object_role not in roles:
        raise LexiconError(f"{context}.roles must include object_role")
    raw_rank = record["role_rank"]
    if not isinstance(raw_rank, list) or not raw_rank:
        raise LexiconError(f"{context}.role_rank must be a non-empty array")
    if any(role not in ROLE_NAME_SET for role in raw_rank):
        raise LexiconError(f"{context}.role_rank contains an unknown role")
    if len(set(raw_rank)) != len(raw_rank):
        raise LexiconError(f"{context}.role_rank contains duplicate roles")
    if set(raw_rank) != set(roles):
        raise LexiconError(
            f"{context}.role_rank must list exactly the roles in {context}.roles"
        )
    return PredicateFrame(
        subject_role=subject_role,
        object_role=object_role,
        roles=MappingProxyType(roles),
        role_rank=tuple(raw_rank),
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
        optional=("examples", "predicate_frame"),
        context=context,
    )
    form = _require_nonempty_str(record["form"], f"{context}.form")
    lexical_class = record["lexical_class"]
    kind = record["kind"]
    gloss = _require_nonempty_str(record["gloss"], f"{context}.gloss")
    if lexical_class not in WORD_CLASS_SET:
        raise LexiconError(f"{context} has invalid lexical_class {lexical_class!r}")
    if kind not in {"content", "grammatical"}:
        raise LexiconError(f"{context} has invalid kind {kind!r}")
    if not is_native_ascii(form) or form != form.lower():
        raise LexiconError(f"{context}.form must be lowercase ASCII")
    try:
        validate_root_form(form, suffix_forms)
    except Exception as exc:
        raise LexiconError(f"{context}.form {form!r}: {exc}") from exc

    raw_examples = record.get("examples", [])
    if not isinstance(raw_examples, list):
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

    predicate_frame = None
    if "predicate_frame" in record:
        if lexical_class != "P" or kind != "content":
            raise LexiconError(
                f"{context} may only define predicate_frame on a content P root"
            )
        predicate_frame = _parse_predicate_frame(
            record["predicate_frame"], f"{context}.predicate_frame"
        )

    if kind == "grammatical":
        if lexical_class != "E":
            raise LexiconError(
                f"{context} is grammatical; reserved roots must have lexical_class E"
            )
        if predicate_frame is not None:
            raise LexiconError(
                f"{context} is grammatical and cannot define a predicate_frame"
            )

    return RootEntry(
        form=form,
        lexical_class=lexical_class,
        kind=kind,
        gloss=gloss,
        examples=tuple(examples),
        predicate_frame=predicate_frame,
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
        if not isinstance(version, str) or not _VERSION_RE.match(version):
            raise LexiconError(f"lexicon_version {version!r} must look like 'v<major>.<minor>'")
        if not isinstance(namespace, str) or not _NAMESPACE_RE.match(namespace):
            raise LexiconError(
                f"namespace {namespace!r} must match ^[a-z][a-z0-9-]*$"
            )
        self.version = version
        self.namespace = namespace

        affix_list = tuple(affixes)
        particle_list = tuple(particles)
        root_list = tuple(roots)

        affix_by_form: dict[str, AffixEntry] = {}
        for affix in affix_list:
            if affix.form in affix_by_form:
                raise LexiconError(f"duplicate affix form {affix.form!r}")
            try:
                validate_syllable(affix.form)
            except Exception as exc:
                raise LexiconError(
                    f"affix form {affix.form!r} is not a single syllable: {exc}"
                ) from exc
            affix_by_form[affix.form] = affix
        suffix_forms = frozenset(affix_by_form)

        # Validate the complete closed affix inventory for spec v0.1 slots.
        word_class_by_class: dict[str, AffixEntry] = {}
        number_by_value: dict[str, AffixEntry] = {}
        tense_by_value: dict[str, AffixEntry] = {}
        aspect_by_value: dict[str, AffixEntry] = {}
        derivation_by_operation: dict[str, AffixEntry] = {}
        for affix in affix_list:
            if affix.category == "word_class":
                assert affix.word_class is not None
                if affix.word_class in word_class_by_class:
                    raise LexiconError(
                        f"duplicate word-class suffix for {affix.word_class!r}"
                    )
                word_class_by_class[affix.word_class] = affix
            elif affix.category == "number":
                assert affix.value is not None
                if affix.value in number_by_value:
                    raise LexiconError(f"duplicate number suffix for {affix.value!r}")
                number_by_value[affix.value] = affix
            elif affix.category == "tense":
                assert affix.value is not None
                if affix.value in tense_by_value:
                    raise LexiconError(f"duplicate tense suffix for {affix.value!r}")
                tense_by_value[affix.value] = affix
            elif affix.category == "aspect":
                assert affix.value is not None
                if affix.value in aspect_by_value:
                    raise LexiconError(f"duplicate aspect suffix for {affix.value!r}")
                aspect_by_value[affix.value] = affix
            elif affix.category == "derivation":
                assert affix.operation is not None
                if affix.operation in derivation_by_operation:
                    raise LexiconError(
                        f"duplicate derivation suffix for {affix.operation!r}"
                    )
                derivation_by_operation[affix.operation] = affix
            else:
                raise LexiconError(f"unknown affix category {affix.category!r}")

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
        for particle in particle_list:
            if particle.form in particle_by_form:
                raise LexiconError(f"duplicate particle form {particle.form!r}")
            try:
                validate_syllable(particle.form)
            except Exception as exc:
                raise LexiconError(
                    f"particle form {particle.form!r} is not one syllable: {exc}"
                ) from exc
            if particle.category not in PARTICLE_CATEGORY_SET:
                raise LexiconError(
                    f"particle {particle.form!r} has unknown category {particle.category!r}"
                )
            if particle.form in affix_by_form:
                raise LexiconError(
                    f"form {particle.form!r} is both a particle and a bound suffix"
                )
            particle_by_form[particle.form] = particle

        root_by_form: dict[str, RootEntry] = {}
        for root in root_list:
            if root.form in root_by_form:
                raise LexiconError(f"duplicate root form {root.form!r}")
            try:
                validate_root_form(root.form, suffix_forms)
            except Exception as exc:
                raise LexiconError(f"root {root.form!r}: {exc}") from exc
            if root.lexical_class not in WORD_CLASS_SET:
                raise LexiconError(
                    f"root {root.form!r} has invalid lexical_class {root.lexical_class!r}"
                )
            if root.kind not in {"content", "grammatical"}:
                raise LexiconError(f"root {root.form!r} has invalid kind {root.kind!r}")
            if root.kind == "grammatical" and root.lexical_class != "E":
                raise LexiconError(
                    f"grammatical root {root.form!r} must have lexical_class E"
                )
            if root.predicate_frame is not None and (
                root.lexical_class != "P" or root.kind != "content"
            ):
                raise LexiconError(
                    f"root {root.form!r} may only have a predicate_frame on a content P root"
                )
            root_by_form[root.form] = root

        self.roots: Mapping[str, RootEntry] = MappingProxyType(root_by_form)
        self.particles: Mapping[str, ParticleEntry] = MappingProxyType(particle_by_form)
        self.affixes: tuple[AffixEntry, ...] = affix_list
        self.affix_by_form: Mapping[str, AffixEntry] = MappingProxyType(affix_by_form)
        self.suffix_forms: frozenset[str] = suffix_forms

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

        affixes = [
            _parse_affix_record(record, index)
            for index, record in enumerate(affix_records, start=1)
        ]
        suffix_forms = frozenset(affix.form for affix in affixes)
        particles = [
            _parse_particle_record(record, index)
            for index, record in enumerate(particle_records, start=1)
        ]
        roots = [
            _parse_root_record(record, index, suffix_forms=suffix_forms)
            for index, record in enumerate(root_records, start=1)
        ]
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

        versions = {
            affix_doc.get("lexicon_version"),
            particle_doc.get("lexicon_version"),
            root_doc.get("lexicon_version"),
        }
        if len(versions) != 1:
            raise LexiconError(
                "lexicon_version must agree across affixes, particles, and roots files"
            )
        namespaces = {
            affix_doc.get("namespace"),
            particle_doc.get("namespace"),
            root_doc.get("namespace"),
        }
        if len(namespaces) != 1:
            raise LexiconError(
                "namespace must agree across affixes, particles, and roots files"
            )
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
            version=affix_doc["lexicon_version"],
            namespace=affix_doc["namespace"],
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
    def load_default(cls) -> "Lexicon":
        """Load the checked-in v0.1 sample lexicon."""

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
        return form in self.particles

    def has_root(self, form: str) -> bool:
        return form in self.roots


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


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LEXICON_DIR = REPO_ROOT / "data" / "lexicon" / "v0.1"
