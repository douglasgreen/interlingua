"""Round-trip translation harness, prompt builders, and evaluation reports.

The harness runs the Phase 5 pipeline::

    source document -> translator -> Interlingua Markdown
        -> Markdown wrapper -> parser -> logic checker -> envelope
        -> translator -> target document

It supports any translator implementing the small protocol below; an
OpenAI-compatible chat-completions backend is included using the standard
library only. Metrics are reproducible and dependency-free: formal validity,
checker/envelope status, and a token-F1 semantic-fidelity proxy. A custom
``scorer`` callable can be supplied for COMET/embedding metrics later.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Protocol

from .corpus import CorpusItem, SmokeCorpus, load_smoke_corpus
from .document import wrap_markdown
from .envelope import (
    diagnostic_to_warning,
    envelope_from_check_result,
    validate_envelope,
)
from .errors import EnvelopeError, InterlinguaError, TranslationError
from .lexicon import Lexicon
from .logic import LogicChecker

TO_INTERLINGUA_SYSTEM_PROMPT = """You translate source documents into Interlingua v0.2, the semantic pivot language for this project.

Follow these rules strictly:
1. Write plain Interlingua Markdown prose. Preserve document structure (headings, lists, tables, blockquotes, links, images, code fences, and blockquotes) with minimal Markdown. Never emit JSON braces in prose.
2. Use only roots and productive derivations from the v1.0 core lexicon (0-2 derivation suffixes). Never invent roots, compounds, affixes, particles, or grammatical constructions. If a concept has no licensed expression, use a descriptive phrase built from existing vocabulary, a marked proper name `zo ...`, or a quoted foreign literal `la{...}`; record an assumption or gap rather than forcing an irregular form.
3. Use only canonical v0.2 grammar: SVO order; role particles for displaced arguments/adjuncts; closed-class particles for operators; unmarked optional categories mean `unspec`. Never silently guess a category the source leaves unspecified. `vesaso` is a per-occurrence unspecified argument, never a shared constant.
4. Keep proper names structurally marked with `zo` (multiword names hyphenated, e.g. `zo New-York`) and preserve their original Unicode spelling. If an ASCII transliteration is used, preserve the original spelling via a footnote definition `[^n-<slug>]: original=...; script=...; type=...; gender=...; transliteration=...` or the envelope entity table. Put foreign words/mentions in `la{...}` (escape `\\` and `}`), preserving Unicode and never inflecting them.
5. Pronouns and references: use `re{deictic}` only on first/second-person pronouns; use `re{unresolved}` to decline resolution explicitly; `re{tag}` on a pronoun resolves to a bound tag, while on a non-pronoun head it binds a document-scoped tag. Use one canonical tag per entity and tag distinct referents when needed. `reference` nodes carry only number and clusivity; express quantified/definite pronoun meanings as full NPs or record them as assumptions. Never invent pronoun prefixes.
6. v0.2 has no surface embedded subclauses (`proposition` is envelope/tooling only). Render reported speech with separate sentences, a `la{...}` quotation, or explicit `discourse_relations`/assumptions where needed.
7. Numbers, units, and times use class-N words (`-ko`) in licensed quantity/time phrases; ranges, approx quantities, and calendar dates are not surface syntax in v0.2.
8. Output only the Interlingua Markdown translation (including any needed name-footnote definition lines). Do not overwrite or drop explicit `unspec` information. Translators never invent forms on the fly."""

FROM_INTERLINGUA_SYSTEM_PROMPT = """You render verified Interlingua v0.2 documents into the requested target language.

Follow these rules strictly:
1. Use the verified canonical AST and envelope as semantic authority together with the Interlingua prose. Preserve all meaning, structure, names, numbers, units, quotations, and explicit `unspec` values; do not add facts or resolve unresolved references arbitrarily.
2. Preserve Markdown structure (headings, lists, tables, blockquotes, links, images, code fences/code spans). Code spans and code blocks outside prose are copied/preserved structurally and are not native vocabulary.
3. Render `zo` names using their `original` spelling unless the target format explicitly asks for a transliteration; render `la{...}` foreign literals as appropriate quotations/borrowings in the target. Never treat names or literals as native morphology.
4. Keep unresolved references explicitly vague; do not invent antecedents. Where the target language forces a choice for an `unspec` category, choose conservatively and treat that choice as a translation assumption rather than silently changing the source AST/`unspec` value.
5. Output only the target-language Markdown document. Do not add commentary or invented source details."""


@dataclass(frozen=True)
class TranslationContext:
    """Per-document context passed to translator backends."""

    document_id: str | None
    source_language: str
    target_language: str
    domain: str = "unspec"
    register: str = "unspec"


def build_to_interlingua_messages(
    source_text: str,
    *,
    source_language: str = "unspec",
    document_defaults: Mapping[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Build reproducible chat messages for source -> Interlingua translation."""

    defaults = dict(document_defaults or {})
    register = defaults.get("register", "unspec")
    domain = defaults.get("domain", "unspec")
    user = (
        f"Source language code: {source_language}\n"
        f"Document defaults: register={register}, domain={domain}\n\n"
        "Translate the following complete document into Interlingua Markdown:\n\n"
        f"{source_text}"
    )
    return [
        {"role": "system", "content": TO_INTERLINGUA_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def build_from_interlingua_messages(
    interlingua_text: str,
    *,
    target_language: str,
    checked_ast: Mapping[str, Any] | None = None,
    envelope: Mapping[str, Any] | None = None,
    document_defaults: Mapping[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Build reproducible chat messages for Interlingua -> target rendering."""

    defaults = dict(document_defaults or {})
    register = defaults.get("register", "unspec")
    domain = defaults.get("domain", "unspec")
    context_parts = [
        f"Target language code: {target_language}",
        f"Document defaults: register={register}, domain={domain}",
    ]
    if envelope is not None:
        context_parts.append(
            "Envelope sidecar:\n" + json.dumps(envelope, ensure_ascii=False, indent=2)
        )
    if checked_ast is not None:
        context_parts.append(
            "Checked canonical AST:\n"
            + json.dumps(checked_ast, ensure_ascii=False, separators=(",", ":"))
        )
    user = (
        "\n\n".join(context_parts)
        + "\n\nRender this Interlingua document into the target language Markdown:\n\n"
        + interlingua_text
    )
    return [
        {"role": "system", "content": FROM_INTERLINGUA_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


class Translator(Protocol):
    """Protocol implemented by round-trip translator backends."""

    def translate_to_interlingua(
        self,
        source_text: str,
        *,
        source_language: str,
        context: TranslationContext,
    ) -> str: ...

    def translate_from_interlingua(
        self,
        interlingua_text: str,
        *,
        target_language: str,
        ast: Mapping[str, Any],
        envelope: Mapping[str, Any],
        context: TranslationContext,
    ) -> str: ...


class OpenAICompatibleTranslator:
    """Chat-completions translator for OpenAI-compatible HTTP endpoints."""

    def __init__(
        self,
        model: str,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        temperature: float = 0.0,
        timeout: float = 120.0,
        max_tokens: int | None = None,
    ) -> None:
        if not isinstance(model, str) or not model:
            raise TranslationError("model must be a non-empty string")
        self.model = model
        self.base_url = (
            base_url
            or os.environ.get("OPENAI_API_BASE")
            or "https://api.openai.com/v1"
        ).rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY")
        self.temperature = temperature
        self.timeout = timeout
        self.max_tokens = max_tokens

    def _chat(self, messages: list[dict[str, str]]) -> str:
        url = (
            self.base_url
            if self.base_url.endswith("/chat/completions")
            else self.base_url + "/chat/completions"
        )
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
        }
        if self.max_tokens is not None:
            payload["max_tokens"] = self.max_tokens
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise TranslationError(
                f"translation endpoint returned HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise TranslationError(f"translation endpoint request failed: {exc}") from exc
        except TimeoutError as exc:
            raise TranslationError("translation endpoint request timed out") from exc
        try:
            decoded = json.loads(body)
            content = decoded["choices"][0]["message"]["content"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            raise TranslationError(
                "translation endpoint returned an unexpected response shape"
            ) from exc
        if not isinstance(content, str) or not content.strip():
            raise TranslationError("translation endpoint returned empty content")
        return content.strip()

    def translate_to_interlingua(
        self,
        source_text: str,
        *,
        source_language: str,
        context: TranslationContext,
    ) -> str:
        defaults = {
            "register": context.register,
            "domain": context.domain,
        }
        return self._chat(
            build_to_interlingua_messages(
                source_text,
                source_language=source_language,
                document_defaults=defaults,
            )
        )

    def translate_from_interlingua(
        self,
        interlingua_text: str,
        *,
        target_language: str,
        ast: Mapping[str, Any],
        envelope: Mapping[str, Any],
        context: TranslationContext,
    ) -> str:
        defaults = {
            "register": context.register,
            "domain": context.domain,
        }
        return self._chat(
            build_from_interlingua_messages(
                interlingua_text,
                target_language=target_language,
                checked_ast=ast,
                envelope=envelope,
                document_defaults=defaults,
            )
        )


_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


def token_f1_similarity(source: str, target: str) -> float:
    """Dependency-free token multi-set F1 proxy for semantic fidelity.

    This is intentionally only a smoke-baseline proxy; Phase 6+ can pass a
    COMET/embedding scorer to :class:`RoundTripHarness`.
    """

    source_tokens = _WORD_RE.findall(source.lower())
    target_tokens = _WORD_RE.findall(target.lower())
    if not source_tokens and not target_tokens:
        return 1.0
    if not source_tokens or not target_tokens:
        return 0.0
    intersection = sum((Counter(source_tokens) & Counter(target_tokens)).values())
    precision = intersection / len(target_tokens)
    recall = intersection / len(source_tokens)
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


@dataclass(frozen=True)
class RoundTripResult:
    """Result of one source -> Interlingua -> target pipeline run."""

    item_id: str
    kind: str
    source_language: str
    target_language: str
    domain: str
    source_text: str
    interlingua_text: str | None = None
    target_text: str | None = None
    formal_valid: bool = False
    parse_ok: bool = False
    check_ok: bool = False
    envelope_ok: bool = False
    roundtrip_ok: bool = False
    translation_error: str | None = None
    parse_error: str | None = None
    check_errors: tuple[dict[str, Any], ...] = ()
    check_warnings: tuple[dict[str, Any], ...] = ()
    envelope_error: str | None = None
    target_error: str | None = None
    unspec_paths: tuple[str, ...] = ()
    envelope: dict[str, Any] | None = None
    ast: dict[str, Any] | None = None
    resolved_ast: dict[str, Any] | None = None
    semantic_similarity: float | None = None
    mixed_markdown_paragraphs: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "kind": self.kind,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "domain": self.domain,
            "source_text": self.source_text,
            "interlingua_text": self.interlingua_text,
            "target_text": self.target_text,
            "formal_valid": self.formal_valid,
            "parse_ok": self.parse_ok,
            "check_ok": self.check_ok,
            "envelope_ok": self.envelope_ok,
            "roundtrip_ok": self.roundtrip_ok,
            "translation_error": self.translation_error,
            "parse_error": self.parse_error,
            "check_errors": list(self.check_errors),
            "check_warnings": list(self.check_warnings),
            "envelope_error": self.envelope_error,
            "target_error": self.target_error,
            "unspec_paths": list(self.unspec_paths),
            "envelope": self.envelope,
            "ast": self.ast,
            "resolved_ast": self.resolved_ast,
            "semantic_similarity": self.semantic_similarity,
            "mixed_markdown_paragraphs": self.mixed_markdown_paragraphs,
        }


@dataclass(frozen=True)
class EvaluationReport:
    """Results and aggregate metrics for a corpus run."""

    corpus_version: str
    results: tuple[RoundTripResult, ...]

    def _aggregate_group(self, results: tuple[RoundTripResult, ...]) -> dict[str, Any]:
        total = len(results)
        formal = sum(1 for result in results if result.formal_valid)
        roundtrip = sum(1 for result in results if result.roundtrip_ok)
        similarities = [
            result.semantic_similarity
            for result in results
            if result.semantic_similarity is not None
        ]
        return {
            "total": total,
            "formal_valid": formal,
            "formal_valid_rate": (formal / total) if total else 0.0,
            "roundtrip_ok": roundtrip,
            "roundtrip_ok_rate": (roundtrip / total) if total else 0.0,
            "mean_semantic_similarity": (
                sum(similarities) / len(similarities) if similarities else None
            ),
        }

    @property
    def metrics(self) -> dict[str, Any]:
        results = self.results
        by_language: dict[str, dict[str, Any]] = {}
        for language in sorted({result.source_language for result in results}):
            group = tuple(
                result for result in results if result.source_language == language
            )
            by_language[language] = self._aggregate_group(group)
        by_kind: dict[str, dict[str, Any]] = {}
        for kind in sorted({result.kind for result in results}):
            group = tuple(result for result in results if result.kind == kind)
            by_kind[kind] = self._aggregate_group(group)
        return {
            "overall": self._aggregate_group(results),
            "by_kind": by_kind,
            "by_language": by_language,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "corpus_version": self.corpus_version,
            "metrics": self.metrics,
            "results": [result.to_dict() for result in self.results],
        }


class RoundTripHarness:
    """Run the source -> Interlingua -> check -> target pipeline."""

    def __init__(
        self,
        translator: Translator,
        *,
        lexicon: Lexicon | None = None,
        checker: LogicChecker | None = None,
        scorer: Callable[[str, str], float] | None = None,
    ) -> None:
        self.translator = translator
        self.lexicon = lexicon if lexicon is not None else Lexicon.load_default()
        self.checker = (
            checker if checker is not None else LogicChecker(self.lexicon)
        )
        self.scorer = scorer if scorer is not None else token_f1_similarity

    def run_item(
        self,
        item: CorpusItem,
        *,
        target_language: str | None = None,
        document_defaults: Mapping[str, Any] | None = None,
        entity_table: Mapping[str, Any] | None = None,
    ) -> RoundTripResult:
        source_language = item.language
        effective_target = target_language or item.target_language or item.language
        defaults = {
            "register": item.register,
            "domain": item.domain,
            **dict(document_defaults or {}),
        }
        context = TranslationContext(
            document_id=item.id,
            source_language=source_language,
            target_language=effective_target,
            domain=defaults["domain"],
            register=defaults["register"],
        )

        try:
            interlingua_text = self.translator.translate_to_interlingua(
                item.text, source_language=source_language, context=context
            )
            if not isinstance(interlingua_text, str) or not interlingua_text.strip():
                raise TranslationError("translator returned empty Interlingua text")
        except Exception as exc:  # backend/network errors are recorded per item
            return RoundTripResult(
                item_id=item.id,
                kind=item.kind,
                source_language=source_language,
                target_language=effective_target,
                domain=item.domain,
                source_text=item.text,
                translation_error=str(exc),
            )

        try:
            document = wrap_markdown(interlingua_text)
        except Exception as exc:
            return RoundTripResult(
                item_id=item.id,
                kind=item.kind,
                source_language=source_language,
                target_language=effective_target,
                domain=item.domain,
                source_text=item.text,
                interlingua_text=interlingua_text,
                parse_error=str(exc),
            )

        mixed_count = len(document.mixed_paragraphs)
        try:
            ast = document.to_ast(
                lexicon=self.lexicon,
                document_id=item.id,
                entity_table=entity_table,
            )
        except InterlinguaError as exc:
            return RoundTripResult(
                item_id=item.id,
                kind=item.kind,
                source_language=source_language,
                target_language=effective_target,
                domain=item.domain,
                source_text=item.text,
                interlingua_text=interlingua_text,
                parse_error=str(exc),
                mixed_markdown_paragraphs=mixed_count,
            )

        check = self.checker.check(ast)
        check_errors = tuple(
            diagnostic_to_warning(diagnostic, source="checker")
            for diagnostic in check.errors
        )
        check_warnings = tuple(
            diagnostic_to_warning(diagnostic, source="checker")
            for diagnostic in check.warnings
        )
        if not check.ok:
            return RoundTripResult(
                item_id=item.id,
                kind=item.kind,
                source_language=source_language,
                target_language=effective_target,
                domain=item.domain,
                source_text=item.text,
                interlingua_text=interlingua_text,
                parse_ok=True,
                check_errors=check_errors,
                check_warnings=check_warnings,
                ast=ast,
                mixed_markdown_paragraphs=mixed_count,
            )

        extra_warnings: list[dict[str, Any]] = []
        if mixed_count:
            extra_warnings.append(
                {
                    "source": "translation",
                    "code": "mixed_markdown_paragraphs",
                    "message": (
                        f"{mixed_count} paragraph(s) contain inline non-prose spans "
                        "and were routed separately without parser validation"
                    ),
                    "severity": "warning",
                }
            )
        try:
            envelope = envelope_from_check_result(
                check,
                lexicon_version=ast["lexicon_version"],
                source_language=source_language,
                document_defaults=defaults,
                entity_table=entity_table or {},
                warnings=extra_warnings,
                document_id=item.id,
            )
            validate_envelope(envelope)
        except EnvelopeError as exc:
            return RoundTripResult(
                item_id=item.id,
                kind=item.kind,
                source_language=source_language,
                target_language=effective_target,
                domain=item.domain,
                source_text=item.text,
                interlingua_text=interlingua_text,
                parse_ok=True,
                check_ok=True,
                check_warnings=check_warnings,
                envelope_error=str(exc),
                ast=ast,
                resolved_ast=check.resolved_ast,
                unspec_paths=tuple(check.unspec_paths),
                mixed_markdown_paragraphs=mixed_count,
            )

        assert check.resolved_ast is not None
        target_text: str | None = None
        target_error: str | None = None
        semantic_similarity: float | None = None
        try:
            rendered = self.translator.translate_from_interlingua(
                interlingua_text,
                target_language=effective_target,
                ast=check.resolved_ast,
                envelope=envelope,
                context=context,
            )
            if not isinstance(rendered, str) or not rendered.strip():
                raise TranslationError("translator returned empty target text")
            target_text = rendered
            semantic_similarity = float(self.scorer(item.text, rendered))
        except Exception as exc:  # backend/network errors are recorded per item
            target_error = str(exc)

        return RoundTripResult(
            item_id=item.id,
            kind=item.kind,
            source_language=source_language,
            target_language=effective_target,
            domain=item.domain,
            source_text=item.text,
            interlingua_text=interlingua_text,
            target_text=target_text,
            formal_valid=True,
            parse_ok=True,
            check_ok=True,
            envelope_ok=True,
            roundtrip_ok=target_text is not None and target_error is None,
            check_warnings=check_warnings,
            target_error=target_error,
            unspec_paths=tuple(check.unspec_paths),
            envelope=envelope,
            ast=ast,
            resolved_ast=check.resolved_ast,
            semantic_similarity=semantic_similarity,
            mixed_markdown_paragraphs=mixed_count,
        )

    def run_corpus(
        self,
        corpus: SmokeCorpus,
        *,
        target_language: str | None = None,
        limit: int | None = None,
        document_defaults: Mapping[str, Any] | None = None,
    ) -> EvaluationReport:
        items = corpus.items
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
                raise ValueError("limit must be a non-negative integer or None")
            items = items[:limit]
        results = tuple(
            self.run_item(
                item,
                target_language=target_language,
                document_defaults=document_defaults,
            )
            for item in items
        )
        return EvaluationReport(
            corpus_version=corpus.corpus_version, results=results
        )


def run_smoke_corpus(
    translator: Translator,
    *,
    corpus: SmokeCorpus | None = None,
    corpus_path: str | os.PathLike[str] | None = None,
    target_language: str | None = None,
    limit: int | None = None,
    document_defaults: Mapping[str, Any] | None = None,
    lexicon: Lexicon | None = None,
    scorer: Callable[[str, str], float] | None = None,
) -> EvaluationReport:
    """Convenience wrapper to run the checked-in or supplied smoke corpus."""

    loaded = corpus if corpus is not None else load_smoke_corpus(corpus_path)
    harness = RoundTripHarness(
        translator,
        lexicon=lexicon,
        scorer=scorer,
    )
    return harness.run_corpus(
        loaded,
        target_language=target_language,
        limit=limit,
        document_defaults=document_defaults,
    )
