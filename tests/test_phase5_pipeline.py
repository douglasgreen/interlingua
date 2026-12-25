"""Tests for Phase 5 corpus, prompts, round-trip harness, and reports."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from interlingua import (
    CorpusError,
    CorpusItem,
    LogicChecker,
    OpenAICompatibleTranslator,
    Parser,
    RoundTripHarness,
    SmokeCorpus,
    TranslationContext,
    TranslationError,
    build_from_interlingua_messages,
    build_to_interlingua_messages,
    generate_synthetic_documents,
    load_smoke_corpus,
    run_smoke_corpus,
    token_f1_similarity,
    validate_envelope,
    write_synthetic_corpus,
)
from interlingua.corpus import SMOKE_CORPUS_PATH


class ScriptedTranslator:
    def __init__(
        self,
        interlingua_by_text: dict[str, str] | None = None,
        *,
        default_interlingua: str | None = None,
        target_renderer=None,
        fail_to: Exception | None = None,
        fail_from: Exception | None = None,
    ) -> None:
        self.interlingua_by_text = interlingua_by_text or {}
        self.default_interlingua = default_interlingua
        self.target_renderer = target_renderer
        self.fail_to = fail_to
        self.fail_from = fail_from
        self.to_calls: list[dict] = []
        self.from_calls: list[dict] = []
        self._last_source_text = ""

    def translate_to_interlingua(
        self, source_text: str, *, source_language: str, context: TranslationContext
    ) -> str:
        self._last_source_text = source_text
        self.to_calls.append(
            {
                "source_text": source_text,
                "source_language": source_language,
                "context": context,
            }
        )
        if self.fail_to is not None:
            raise self.fail_to
        if source_text in self.interlingua_by_text:
            return self.interlingua_by_text[source_text]
        if self.default_interlingua is not None:
            return self.default_interlingua
        return "zo Ana kasatope ju lubiso."

    def translate_from_interlingua(
        self,
        interlingua_text: str,
        *,
        target_language: str,
        ast,
        envelope,
        context: TranslationContext,
    ) -> str:
        self.from_calls.append(
            {
                "interlingua_text": interlingua_text,
                "target_language": target_language,
                "ast": ast,
                "envelope": envelope,
                "context": context,
            }
        )
        if self.fail_from is not None:
            raise self.fail_from
        if self.target_renderer is not None:
            return self.target_renderer(self._last_source_text, context)
        return self._last_source_text


class SmokeCorpusTests(unittest.TestCase):
    def test_checked_in_smoke_corpus(self) -> None:
        self.assertTrue(SMOKE_CORPUS_PATH.is_file(), SMOKE_CORPUS_PATH)
        corpus = load_smoke_corpus()
        self.assertEqual(corpus.corpus_version, "smoke-v0.2.0")
        self.assertEqual(len(corpus.documents), 15)
        self.assertEqual(len(corpus.probes), 13)
        self.assertEqual(
            set(corpus.languages),
            {"eng", "spa", "rus", "ara", "cmn", "jpn", "tur", "swa"},
        )
        self.assertEqual(len(corpus.items), 28)
        self.assertEqual(corpus.by_id("en-news-01").language, "eng")
        self.assertTrue(all(len(item.phenomena) > 0 for item in corpus.probes))
        self.assertTrue(all(len(item.text.split()) <= 300 for item in corpus.documents))
        with self.assertRaises(CorpusError):
            corpus.by_id("missing")

    def test_invalid_corpus_files_rejected(self) -> None:
        valid = {
            "corpus_version": "smoke-test",
            "description": "test",
            "documents": [
                {
                    "id": "d1",
                    "language": "eng",
                    "domain": "news",
                    "text": "A sentence.",
                }
            ],
            "probes": [],
        }

        def write_and_load(document: dict) -> SmokeCorpus:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "corpus.json"
                path.write_text(json.dumps(document), encoding="utf-8")
                return load_smoke_corpus(path)

        self.assertEqual(len(write_and_load(valid).documents), 1)
        mutations = [
            {**valid, "extra": True},
            {**valid, "documents": []},
            {**valid, "documents": {}},
            {
                **valid,
                "documents": [
                    valid["documents"][0],
                    {**valid["documents"][0], "text": "Another."},
                ],
            },
            {
                **valid,
                "documents": [{**valid["documents"][0], "phenomena": ["a", 1]}],
            },
            {
                **valid,
                "documents": [{**valid["documents"][0], "unknown": 1}],
            },
            {
                **valid,
                "documents": [{**valid["documents"][0], "register": "bogus"}],
            },
            {
                **valid,
                "documents": [{**valid["documents"][0], "text": " "}],
            },
        ]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                with self.assertRaises(CorpusError):
                    write_and_load(mutation)
        with self.assertRaises(CorpusError):
            load_smoke_corpus("/nonexistent/smoke.json")


class SyntheticCorpusTests(unittest.TestCase):
    def test_generator_is_deterministic_and_valid(self) -> None:
        parser = Parser()
        checker = LogicChecker()
        docs = generate_synthetic_documents(12, seed=3)
        self.assertEqual(len(docs), 12)
        again = generate_synthetic_documents(12, seed=3)
        self.assertEqual([doc.to_dict() for doc in docs], [doc.to_dict() for doc in again])
        self.assertNotEqual(docs[0].interlingua_text, docs[1].interlingua_text)
        for doc in docs:
            with self.subTest(document_id=doc.document_id):
                self.assertEqual(doc.source_language, "eng")
                self.assertTrue(doc.source_text.strip())
                ast = parser.parse(doc.interlingua_text)
                result = checker.check(ast)
                self.assertTrue(result.ok, result.errors)
                self.assertTrue(doc.document_id.startswith("syn-3-"))

    def test_generator_validation_and_writer(self) -> None:
        for bad_count in (0, -1, True, "2"):
            with self.subTest(count=bad_count):
                with self.assertRaises(CorpusError):
                    generate_synthetic_documents(bad_count)  # type: ignore[arg-type]
        with self.assertRaises(CorpusError):
            generate_synthetic_documents(2, seed=True)  # type: ignore[arg-type]
        with tempfile.TemporaryDirectory() as tmp:
            path = write_synthetic_corpus(
                Path(tmp) / "synthetic.json", count=3, seed=7
            )
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["corpus_version"], "synthetic-v0.2")
            self.assertEqual(len(data["documents"]), 3)
            self.assertIn("interlingua_text", data["documents"][0])
            self.assertIn("source_text", data["documents"][0])


class PromptAndScoringTests(unittest.TestCase):
    def test_prompt_builders_cover_required_rules(self) -> None:
        to_messages = build_to_interlingua_messages(
            "Hello world.",
            source_language="eng",
            document_defaults={"register": "formal", "domain": "news"},
        )
        self.assertEqual([message["role"] for message in to_messages], ["system", "user"])
        system = to_messages[0]["content"]
        for needle in (
            "Interlingua v0.2",
            "vesaso",
            "re{unresolved}",
            "re{tag}",
            "zo",
            "la{",
            "unspec",
            "Never invent",
            "v0.2 has no surface embedded subclauses",
        ):
            self.assertIn(needle, system)
        user = to_messages[1]["content"]
        self.assertIn("Hello world.", user)
        self.assertIn("source language code: eng".lower(), user.lower())
        self.assertIn("register=formal", user)
        self.assertIn("domain=news", user)

        ast = Parser().parse("zo Ana kasatope ju lubiso.")
        envelope = {"envelope_version": "0.2"}
        from_messages = build_from_interlingua_messages(
            "zo Ana kasatope ju lubiso.",
            target_language="spa",
            checked_ast=ast,
            envelope=envelope,
        )
        self.assertEqual([message["role"] for message in from_messages], ["system", "user"])
        system_from = from_messages[0]["content"]
        for needle in ("original", "unspec", "unresolved", "translation assumption"):
            self.assertIn(needle, system_from)
        user_from = from_messages[1]["content"]
        self.assertIn("Target language code: spa", user_from)
        self.assertIn('"envelope_version": "0.2"', user_from)
        self.assertIn('"node_type":"sentence"', user_from)

    def test_token_f1_similarity(self) -> None:
        self.assertEqual(token_f1_similarity("Ana wrote the book.", "Ana wrote the book."), 1.0)
        self.assertEqual(token_f1_similarity("", ""), 1.0)
        self.assertEqual(token_f1_similarity("Ana", ""), 0.0)
        self.assertAlmostEqual(
            token_f1_similarity("a b", "a b c"),
            0.8,
        )


class RoundTripHarnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.synthetic = generate_synthetic_documents(4, seed=11)
        cls.items = tuple(
            CorpusItem(
                id=doc.document_id,
                language=doc.source_language,
                domain=doc.domain,
                text=doc.source_text,
            )
            for doc in cls.synthetic
        )
        cls.corpus = SmokeCorpus(
            corpus_version="synthetic-test",
            description="synthetic harness test corpus",
            documents=cls.items,
            probes=(),
        )
        cls.mapping = {doc.source_text: doc.interlingua_text for doc in cls.synthetic}

    def test_successful_roundtrip_and_report(self) -> None:
        translator = ScriptedTranslator(self.mapping)
        harness = RoundTripHarness(translator)
        report = harness.run_corpus(self.corpus)
        self.assertEqual(len(report.results), 4)
        for result in report.results:
            self.assertTrue(result.formal_valid)
            self.assertTrue(result.parse_ok)
            self.assertTrue(result.check_ok)
            self.assertTrue(result.envelope_ok)
            self.assertTrue(result.roundtrip_ok)
            self.assertIsNotNone(result.envelope)
            validate_envelope(result.envelope)
            self.assertEqual(result.envelope["source_language"], "eng")
            self.assertEqual(result.envelope["lexicon_version"], "v1.0")
            self.assertEqual(result.semantic_similarity, 1.0)
            self.assertIsNotNone(result.resolved_ast)
        metrics = report.metrics
        self.assertEqual(metrics["overall"]["total"], 4)
        self.assertEqual(metrics["overall"]["formal_valid_rate"], 1.0)
        self.assertEqual(metrics["overall"]["roundtrip_ok_rate"], 1.0)
        self.assertEqual(metrics["overall"]["mean_semantic_similarity"], 1.0)
        self.assertEqual(metrics["by_kind"]["document"]["total"], 4)
        self.assertEqual(metrics["by_language"]["eng"]["formal_valid_rate"], 1.0)
        payload = report.to_dict()
        self.assertEqual(payload["corpus_version"], "synthetic-test")
        self.assertEqual(len(payload["results"]), 4)
        json.dumps(payload)

    def test_target_language_override_and_document_defaults(self) -> None:
        translator = ScriptedTranslator(
            self.mapping,
            target_renderer=lambda _source, context: f"Rendered in {context.target_language}.",
        )
        harness = RoundTripHarness(translator)
        item = self.items[0]
        result = harness.run_item(
            item,
            target_language="spa",
            document_defaults={"register": "formal", "domain": "business"},
        )
        self.assertTrue(result.formal_valid)
        self.assertEqual(result.target_language, "spa")
        self.assertEqual(result.target_text, "Rendered in spa.")
        self.assertEqual(result.envelope["document_defaults"]["register"], "formal")
        self.assertEqual(result.envelope["document_defaults"]["domain"], "business")
        self.assertEqual(translator.to_calls[0]["context"].target_language, "spa")
        self.assertEqual(translator.from_calls[0]["target_language"], "spa")
        self.assertEqual(
            result.envelope["document_defaults"]["register"],
            translator.from_calls[0]["context"].register,
        )

    def test_markdown_wrapper_and_footnote_integration(self) -> None:
        interlingua = (
            "# Heading\n\n"
            "zo Moskva[^n-moskva] talatope ju lubiso.\n\n"
            "Use `code` here.\n\n"
            "```text\nnot parsed !!!\n```\n\n"
            "[^n-moskva]: original=Москва; script=Cyrl; type=place\n"
        )
        translator = ScriptedTranslator(default_interlingua=interlingua)
        harness = RoundTripHarness(translator)
        result = harness.run_item(self.items[0])
        self.assertTrue(result.formal_valid, result.parse_error)
        self.assertEqual(result.mixed_markdown_paragraphs, 1)
        self.assertEqual(
            result.ast["sentences"][0]["event"]["roles"]["experiencer"]["original"],
            "Москва",
        )
        codes = [warning["code"] for warning in result.envelope["warnings"]]
        self.assertIn("mixed_markdown_paragraphs", codes)

    def test_parse_failure_and_no_prose_failure(self) -> None:
        for bad in ("not interlingua at all !!!", "```text\nonly code\n```"):
            with self.subTest(bad=bad):
                translator = ScriptedTranslator(default_interlingua=bad)
                result = RoundTripHarness(translator).run_item(self.items[0])
                self.assertFalse(result.formal_valid)
                self.assertFalse(result.parse_ok)
                self.assertFalse(result.envelope_ok)
                self.assertIsNotNone(result.parse_error)
                self.assertIsNone(result.envelope)
                self.assertIsNone(result.target_text)

    def test_checker_failure_reported(self) -> None:
        translator = ScriptedTranslator(
            default_interlingua="zo Ana talatope taviso."
        )
        result = RoundTripHarness(translator).run_item(self.items[0])
        self.assertTrue(result.parse_ok)
        self.assertFalse(result.check_ok)
        self.assertFalse(result.formal_valid)
        self.assertTrue(result.check_errors)
        self.assertEqual(result.check_errors[0]["source"], "checker")
        self.assertIsNone(result.envelope)
        self.assertIsNone(result.resolved_ast)

    def test_backend_failures_recorded(self) -> None:
        to_failure = ScriptedTranslator(fail_to=RuntimeError("no model"))
        result = RoundTripHarness(to_failure).run_item(self.items[0])
        self.assertFalse(result.formal_valid)
        self.assertIn("no model", result.translation_error)
        self.assertIsNone(result.parse_error)

        from_failure = ScriptedTranslator(
            self.mapping,
            fail_from=RuntimeError("render failed"),
        )
        result = RoundTripHarness(from_failure).run_item(self.items[0])
        self.assertTrue(result.formal_valid)
        self.assertFalse(result.roundtrip_ok)
        self.assertFalse(result.target_error is None)
        self.assertIn("render failed", result.target_error)
        self.assertIsNotNone(result.envelope)

    def test_run_smoke_corpus_convenience_limit(self) -> None:
        corpus = load_smoke_corpus()
        translator = ScriptedTranslator(
            default_interlingua="zo Ana kasatope ju lubiso."
        )
        report = run_smoke_corpus(translator, corpus=corpus, limit=2)
        self.assertEqual(len(report.results), 2)
        self.assertEqual(report.corpus_version, corpus.corpus_version)

    def test_openai_compatible_translator_request_and_response(self) -> None:
        response_payload = {
            "choices": [{"message": {"content": " zo Ana kasatope ju lubiso. "}}]
        }

        class FakeResponse:
            def __init__(self, body: bytes) -> None:
                self._body = body

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self) -> bytes:
                return self._body

        captured = []

        def fake_urlopen(request, timeout):
            captured.append((request, timeout))
            return FakeResponse(json.dumps(response_payload).encode("utf-8"))

        translator = OpenAICompatibleTranslator(
            "test-model",
            base_url="https://example.invalid/v1/",
            api_key="secret",
            temperature=0.2,
            timeout=5,
            max_tokens=100,
        )
        context = TranslationContext(
            document_id="d1",
            source_language="eng",
            target_language="spa",
            domain="news",
            register="formal",
        )
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            result = translator.translate_to_interlingua(
                "Hello.", source_language="eng", context=context
            )
        self.assertEqual(result, "zo Ana kasatope ju lubiso.")
        self.assertEqual(len(captured), 1)
        request, timeout = captured[0]
        self.assertEqual(request.full_url, "https://example.invalid/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        self.assertEqual(timeout, 5)
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["temperature"], 0.2)
        self.assertEqual(payload["max_tokens"], 100)
        self.assertEqual(payload["messages"][0]["role"], "system")
        self.assertIn("Hello.", payload["messages"][1]["content"])

        with self.assertRaises(TranslationError):
            OpenAICompatibleTranslator("").translate_to_interlingua(
                "Hi", source_language="eng", context=context
            )


if __name__ == "__main__":
    unittest.main()
