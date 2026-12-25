"""Corpus loading and minimal deterministic synthetic corpus generation.

The Phase 5 smoke corpus is checked in under ``data/corpora/smoke/v0.2/``.
This module also provides a small dependency-free generator that produces
deterministic parallel English/Interlingua short documents from core-lexicon
roots for pipeline and harness tests.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .errors import CorpusError
from .lexicon import Lexicon
from .morphology import MorphologyEngine

_PACKAGED_SMOKE_PATH = (
    Path(__file__).resolve().parent
    / "data"
    / "corpora"
    / "smoke"
    / "v0.2"
    / "smoke.json"
)
_REPO_ROOT = Path(__file__).resolve().parents[2]
SMOKE_CORPUS_PATH = (
    _PACKAGED_SMOKE_PATH
    if _PACKAGED_SMOKE_PATH.is_file()
    else _REPO_ROOT / "data" / "corpora" / "smoke" / "v0.2" / "smoke.json"
)


@dataclass(frozen=True)
class CorpusItem:
    """One source document or probe in a corpus."""

    id: str
    language: str
    domain: str
    text: str
    kind: str = "document"
    phenomena: tuple[str, ...] = ()
    target_language: str | None = None
    register: str = "unspec"

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.id,
            "language": self.language,
            "domain": self.domain,
            "text": self.text,
        }
        if self.kind != "document":
            result["kind"] = self.kind
        if self.phenomena:
            result["phenomena"] = list(self.phenomena)
        if self.target_language is not None:
            result["target_language"] = self.target_language
        if self.register != "unspec":
            result["register"] = self.register
        return result


@dataclass(frozen=True)
class SmokeCorpus:
    """Versioned smoke corpus of short documents and targeted probes."""

    corpus_version: str
    description: str
    documents: tuple[CorpusItem, ...]
    probes: tuple[CorpusItem, ...]

    @property
    def items(self) -> tuple[CorpusItem, ...]:
        return (*self.documents, *self.probes)

    @property
    def languages(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(item.language for item in self.items))

    def by_id(self, item_id: str) -> CorpusItem:
        for item in self.items:
            if item.id == item_id:
                return item
        raise CorpusError(f"unknown corpus item {item_id!r}")


@dataclass(frozen=True)
class SyntheticDocument:
    """Deterministic parallel English/Interlingua synthetic document."""

    document_id: str
    domain: str
    source_language: str
    source_text: str
    interlingua_text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.document_id,
            "language": self.source_language,
            "domain": self.domain,
            "source_text": self.source_text,
            "interlingua_text": self.interlingua_text,
        }


def _parse_corpus_item(
    record: Any, *, kind: str, seen_ids: set[str]
) -> CorpusItem:
    if not isinstance(record, Mapping):
        raise CorpusError(f"{kind} corpus item must be an object")
    allowed = {
        "id",
        "language",
        "domain",
        "text",
        "phenomena",
        "target_language",
        "register",
    }
    unknown = set(record) - allowed
    if unknown:
        raise CorpusError(
            f"unknown {kind} field(s): " + ", ".join(sorted(str(k) for k in unknown))
        )
    item_id = record.get("id")
    language = record.get("language")
    domain = record.get("domain")
    text = record.get("text")
    if not isinstance(item_id, str) or not item_id:
        raise CorpusError(f"{kind} item missing non-empty 'id'")
    if item_id in seen_ids:
        raise CorpusError(f"duplicate corpus item id {item_id!r}")
    seen_ids.add(item_id)
    if not isinstance(language, str) or not language:
        raise CorpusError(f"corpus item {item_id!r} missing non-empty 'language'")
    if not isinstance(domain, str) or not domain:
        raise CorpusError(f"corpus item {item_id!r} missing non-empty 'domain'")
    if not isinstance(text, str) or not text.strip():
        raise CorpusError(f"corpus item {item_id!r} missing non-empty 'text'")
    phenomena_raw = record.get("phenomena", [])
    if not isinstance(phenomena_raw, list) or any(
        not isinstance(value, str) or not value for value in phenomena_raw
    ):
        raise CorpusError(
            f"corpus item {item_id!r} 'phenomena' must be an array of non-empty strings"
        )
    target_language = record.get("target_language")
    if target_language is not None and (
        not isinstance(target_language, str) or not target_language
    ):
        raise CorpusError(
            f"corpus item {item_id!r} target_language must be a non-empty string"
        )
    register = record.get("register", "unspec")
    if not isinstance(register, str) or register not in {
        "unspec",
        "informal",
        "formal",
        "honorific",
    }:
        raise CorpusError(f"corpus item {item_id!r} has invalid register {register!r}")
    return CorpusItem(
        id=item_id,
        language=language,
        domain=domain,
        text=text,
        kind=kind,
        phenomena=tuple(phenomena_raw),
        target_language=target_language,
        register=register,
    )


def load_smoke_corpus(path: str | Path | None = None) -> SmokeCorpus:
    """Load the checked-in smoke corpus or *path*."""

    resolved = Path(path) if path is not None else SMOKE_CORPUS_PATH
    try:
        data = json.loads(resolved.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CorpusError(f"cannot read corpus {resolved}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise CorpusError(f"invalid JSON in corpus {resolved}: {exc}") from exc
    if not isinstance(data, dict):
        raise CorpusError(f"{resolved}: corpus must be a JSON object")
    allowed = {"corpus_version", "description", "documents", "probes"}
    unknown = set(data) - allowed
    if unknown:
        raise CorpusError(
            "unknown corpus field(s): " + ", ".join(sorted(str(k) for k in unknown))
        )
    corpus_version = data.get("corpus_version")
    description = data.get("description")
    documents_raw = data.get("documents")
    probes_raw = data.get("probes", [])
    if not isinstance(corpus_version, str) or not corpus_version:
        raise CorpusError("corpus_version must be a non-empty string")
    if not isinstance(description, str) or not description:
        raise CorpusError("description must be a non-empty string")
    if not isinstance(documents_raw, list) or not documents_raw:
        raise CorpusError("documents must be a non-empty array")
    if not isinstance(probes_raw, list):
        raise CorpusError("probes must be an array")
    seen_ids: set[str] = set()
    documents = tuple(
        _parse_corpus_item(record, kind="document", seen_ids=seen_ids)
        for record in documents_raw
    )
    probes = tuple(
        _parse_corpus_item(record, kind="probe", seen_ids=seen_ids)
        for record in probes_raw
    )
    return SmokeCorpus(
        corpus_version=corpus_version,
        description=description,
        documents=documents,
        probes=probes,
    )


class _GlossIndex:
    def __init__(self, lexicon: Lexicon) -> None:
        self.lexicon = lexicon
        self.engine = MorphologyEngine(lexicon)
        self._by_gloss: dict[str, Any] = {}
        for root in lexicon.roots.values():
            if root.is_content:
                self._by_gloss.setdefault(root.gloss.lower(), root)

    def root_form(self, gloss: str) -> str:
        root = self._by_gloss.get(gloss.lower())
        if root is None:
            raise CorpusError(f"core lexicon has no root with gloss {gloss!r}")
        return root.form

    def word(self, gloss: str, **kwargs: Any) -> str:
        return self.engine.generate(self.root_form(gloss), **kwargs)


_NAME_AGENTS = (("zo Ana", "Ana"), ("zo Mabo", "Mabo"), ("zo Rina", "Rina"))
_ENTITY_AGENTS = (
    ("man", "the man"),
    ("woman", "the woman"),
    ("student", "the student"),
    ("teacher", "the teacher"),
    ("farmer", "the farmer"),
)
_ENTITY_OBJECTS = (
    ("book", "the book"),
    ("house", "the house"),
    ("bread", "the bread"),
    ("water", "the water"),
    ("bridge", "the bridge"),
)
_PRED_EN = {
    "write": {
        "present": "write",
        "past": "wrote",
        "future": "will write",
        "progressive": "is writing",
    },
    "read": {
        "present": "read",
        "past": "read",
        "future": "will read",
        "progressive": "is reading",
    },
    "build": {
        "present": "build",
        "past": "built",
        "future": "will build",
        "progressive": "is building",
    },
    "see": {
        "present": "see",
        "past": "saw",
        "future": "will see",
        "progressive": "is seeing",
    },
    "give": {
        "present": "give",
        "past": "gave",
        "future": "will give",
        "progressive": "is giving",
    },
}
_THIRD_PERSON = {"write": "writes", "read": "reads", "build": "builds", "see": "sees", "give": "gives"}


def _subject(index: int, gloss_index: _GlossIndex) -> tuple[str, str, bool]:
    if index % 3 == 0:
        inter, english = _NAME_AGENTS[(index // 3) % len(_NAME_AGENTS)]
        return inter, english, True
    gloss, english = _ENTITY_AGENTS[(index - 1) % len(_ENTITY_AGENTS)]
    return f"ja {gloss_index.word(gloss)}", english, True


def _object(index: int, gloss_index: _GlossIndex) -> tuple[str, str]:
    gloss, english = _ENTITY_OBJECTS[index % len(_ENTITY_OBJECTS)]
    return f"ja {gloss_index.word(gloss)}", english


def _predicate_en(gloss: str, tense: str, *, singular: bool = True, neg: bool = False) -> str:
    table = _PRED_EN[gloss]
    if tense == "progressive":
        return ("is not " if neg else "is ") + table["progressive"].split()[-1]
    if neg:
        if tense == "past":
            return "did not " + table["present"]
        if tense == "future":
            return "will not " + table["present"]
        base = table["present"]
        return ("does not " + base) if singular else ("do not " + base)
    if tense == "present" and singular:
        return _THIRD_PERSON[gloss]
    return table[tense]


def _write_sentence(
    gloss_index: _GlossIndex,
    *,
    predicate: str,
    agent_index: int,
    object_index: int,
    tense: str,
) -> tuple[str, str]:
    subject_inter, subject_en, singular = _subject(agent_index, gloss_index)
    object_inter, object_en = _object(object_index, gloss_index)
    pred_word = gloss_index.word(predicate, tense=tense)
    inter = f"{subject_inter} {pred_word} {object_inter}."
    en = f"{subject_en} {_predicate_en(predicate, tense, singular=singular)} {object_en}."
    return inter, en


def _template_pool(gloss_index: _GlossIndex) -> list[tuple[str, str]]:
    """Build the small template pool for synthetic documents."""

    pool: list[tuple[str, str]] = []
    # Simple affirmative, negative, modifier, plural, progressive, and give frames.
    for tense in ("present", "past", "future"):
        for predicate in ("write", "read", "build", "see"):
            for offset in range(2):
                pool.append(
                    _write_sentence(
                        gloss_index,
                        predicate=predicate,
                        agent_index=offset,
                        object_index=offset,
                        tense=tense,
                    )
                )
    subject_inter, subject_en, singular = _subject(0, gloss_index)
    object_inter, object_en = _object(0, gloss_index)
    pool.append(
        (
            f"ne {subject_inter} {gloss_index.word('write', tense='past')} {object_inter}.",
            f"{subject_en} {_predicate_en('write', 'past', neg=True)} {object_en}.",
        )
    )
    subject_inter2, subject_en2, _ = _subject(1, gloss_index)
    good_word = gloss_index.word("good")
    book_word = gloss_index.word("book")
    pool.append(
        (
            f"{subject_inter2} {gloss_index.word('write', tense='present')} ja {good_word} {book_word}.",
            f"{subject_en2} {_predicate_en('write', 'present')} the good book.",
        )
    )
    pool.append(
        (
            f"{subject_inter2} {gloss_index.word('read', tense='present')} ja {gloss_index.word('book', number='plural')}.",
            f"{subject_en2} {_predicate_en('read', 'present')} the books.",
        )
    )
    subject_inter3, subject_en3, _ = _subject(2, gloss_index)
    pool.append(
        (
            f"{subject_inter3} {gloss_index.word('write', tense='present', aspect='imperfective')} {object_inter}.",
            f"{subject_en3} is writing {object_en}.",
        )
    )
    recipient_inter, recipient_en, _ = _subject(3, gloss_index)
    pool.append(
        (
            f"{subject_inter} {gloss_index.word('give', tense='present')} {object_inter} bu {recipient_inter}.",
            f"{subject_en} {_predicate_en('give', 'present', singular=singular)} {object_en} to {recipient_en.replace('the ', 'the ')}.",
        )
    )
    return pool


def generate_synthetic_documents(
    count: int = 8,
    *,
    seed: int = 0,
    lexicon: Lexicon | None = None,
) -> list[SyntheticDocument]:
    """Generate deterministic short parallel English/Interlingua documents."""

    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        raise CorpusError("count must be a positive integer")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise CorpusError("seed must be an integer")
    active_lexicon = lexicon if lexicon is not None else Lexicon.load_default()
    gloss_index = _GlossIndex(active_lexicon)
    pool = _template_pool(gloss_index)
    domains = (
        "news",
        "encyclopedia",
        "business",
        "law",
        "science",
        "technology",
        "instructions",
        "narrative",
    )
    documents: list[SyntheticDocument] = []
    for index in range(count):
        rng = random.Random(seed * 1000 + index)
        chosen_indices: list[int] = []
        while len(chosen_indices) < 3:
            candidate = rng.randrange(len(pool))
            if candidate not in chosen_indices:
                chosen_indices.append(candidate)
        chosen = [pool[candidate] for candidate in chosen_indices]
        interlingua_text = " ".join(item[0] for item in chosen)
        source_text = " ".join(item[1] for item in chosen)
        documents.append(
            SyntheticDocument(
                document_id=f"syn-{seed}-{index:02d}",
                domain=domains[(index + seed) % len(domains)],
                source_language="eng",
                source_text=source_text,
                interlingua_text=interlingua_text,
            )
        )
    return documents


def write_synthetic_corpus(
    path: str | Path,
    *,
    count: int = 8,
    seed: int = 0,
    lexicon: Lexicon | None = None,
) -> Path:
    """Write generated synthetic documents as a JSON corpus file."""

    documents = generate_synthetic_documents(count, seed=seed, lexicon=lexicon)
    payload = {
        "corpus_version": "synthetic-v0.2",
        "description": "Deterministic synthetic English/Interlingua parallel documents.",
        "documents": [document.to_dict() for document in documents],
    }
    resolved = Path(path)
    try:
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise CorpusError(f"cannot write synthetic corpus {resolved}: {exc}") from exc
    return resolved
