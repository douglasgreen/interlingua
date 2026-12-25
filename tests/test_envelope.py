"""Tests for the Phase 5 document envelope schema and validator."""

from __future__ import annotations

import copy
import importlib.util
import tempfile
import unittest
from pathlib import Path

from interlingua import (
    AST_SCHEMA_URI,
    Diagnostic,
    ENVELOPE_SCHEMA_PATH,
    ENVELOPE_SCHEMA_URI,
    ENVELOPE_VERSION,
    EnvelopeError,
    LogicChecker,
    Parser,
    build_envelope,
    diagnostic_to_warning,
    dumps_envelope,
    envelope_from_check_result,
    load_envelope,
    load_envelope_schema,
    loads_envelope,
    parser_options_from_envelope,
    save_envelope,
    validate_envelope,
)

HAS_YAML = importlib.util.find_spec("yaml") is not None
HAS_JSONSCHEMA = importlib.util.find_spec("jsonschema") is not None


class EnvelopeValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = Parser()
        cls.schema = load_envelope_schema()
        cls.base_envelope = build_envelope(
            lexicon_version="v1.0",
            source_language="eng",
            document_defaults={"register": "formal", "domain": "news"},
            entity_table={
                "Moskva": {
                    "original": "Москва",
                    "script": "Cyrl",
                    "type": "place",
                }
            },
            warnings=[
                {
                    "source": "parser",
                    "code": "sample_warning",
                    "message": "A parser warning",
                    "path": "$.sentences[0]",
                }
            ],
            unspec_paths=["$.sentences[0].modality", "$.sentences[0].modality", "$.sentences[0].evidentiality"],
            document_id="doc-1",
        )

    def test_schema_path_and_metadata(self) -> None:
        self.assertTrue(ENVELOPE_SCHEMA_PATH.is_file(), ENVELOPE_SCHEMA_PATH)
        self.assertEqual(self.schema["$id"], ENVELOPE_SCHEMA_URI)
        self.assertEqual(ENVELOPE_VERSION, "0.2")
        self.assertEqual(AST_SCHEMA_URI, "urn:interlingua:ast:0.2")
        self.assertEqual(self.schema["properties"]["envelope_version"]["const"], "0.2")

    @unittest.skipUnless(
        HAS_JSONSCHEMA, "jsonschema optional dev dependency is not installed"
    )
    def test_schema_valid_under_draft_2020_12(self) -> None:
        from jsonschema import Draft202012Validator

        Draft202012Validator.check_schema(self.schema)
        validator = Draft202012Validator(self.schema)
        self.assertTrue(validator.is_valid(self.base_envelope))

    def test_build_envelope_canonical_and_valid(self) -> None:
        envelope = self.base_envelope
        validate_envelope(envelope)
        self.assertEqual(
            envelope["entity_table"],
            {"Moskva": {"original": "Москва", "script": "Cyrl", "type": "place"}},
        )
        self.assertEqual(
            envelope["unspec_paths"],
            ["$.sentences[0].modality", "$.sentences[0].evidentiality"],
        )
        self.assertEqual(envelope["document_defaults"]["register"], "formal")
        self.assertEqual(envelope["document_id"], "doc-1")
        self.assertEqual(envelope["ast_schema"], AST_SCHEMA_URI)
        options = parser_options_from_envelope(envelope)
        ast = Parser(**options).parse("zo Moskva talatope ju lubiso.")
        name = ast["sentences"][0]["event"]["roles"]["experiencer"]
        self.assertEqual(name["original"], "Москва")
        self.assertEqual(name["script"], "Cyrl")
        self.assertEqual(ast["document_id"], "doc-1")

    def test_defaults_and_diagnostic_conversion(self) -> None:
        envelope = build_envelope(lexicon_version="unspec")
        self.assertEqual(envelope["source_language"], "unspec")
        self.assertEqual(envelope["document_defaults"], {"register": "unspec", "domain": "unspec"})
        self.assertEqual(envelope["entity_table"], {})
        self.assertEqual(envelope["warnings"], [])
        self.assertEqual(envelope["unspec_paths"], [])

        ast = self.parser.parse("zo Ana palatope vesaso.")
        result = LogicChecker().check(ast)
        self.assertTrue(result.ok)
        self.assertTrue(result.unspec_paths)
        envelope = envelope_from_check_result(
            result,
            lexicon_version=ast["lexicon_version"],
            source_language="eng",
            entity_table={"Ana": {"original": "Ana", "type": "person"}},
            document_id="check-doc",
        )
        validate_envelope(envelope)
        self.assertEqual(envelope["unspec_paths"], list(result.unspec_paths))
        warning = diagnostic_to_warning(
            Diagnostic(code="c", message="m", path="$", node_id=None),
            source="checker",
        )
        self.assertEqual(warning["source"], "checker")
        self.assertEqual(warning["code"], "c")
        self.assertEqual(warning["path"], "$")

    def test_invalid_envelopes_rejected(self) -> None:
        mutations = [
            lambda e: e.pop("envelope_version"),
            lambda e: e.__setitem__("envelope_version", "0.1"),
            lambda e: e.__setitem__("lang_version", "1.0"),
            lambda e: e.__setitem__("ast_version", "0.1"),
            lambda e: e.__setitem__("lexicon_version", "1.0"),
            lambda e: e.__setitem__("ast_schema", "urn:other:ast:0.2"),
            lambda e: e.__setitem__("source_language", "EN"),
            lambda e: e.__setitem__("source_language", "eng\n"),
            lambda e: e.__setitem__("extra", True),
            lambda e: e.__setitem__("document_id", ""),
            lambda e: e["document_defaults"].__setitem__("register", "bogus"),
            lambda e: e["document_defaults"].__setitem__("domain", ""),
            lambda e: e["document_defaults"].__setitem__("extra", "x"),
            lambda e: e["entity_table"].__setitem__(
                "Bad Name", {"original": "X"}
            ),
            lambda e: e["entity_table"]["Moskva"].__setitem__("original", ""),
            lambda e: e["entity_table"]["Moskva"].__setitem__("original", "a\nb"),
            lambda e: e["entity_table"]["Moskva"].__setitem__("script", "cyrl"),
            lambda e: e["entity_table"]["Moskva"].__setitem__("type", "city"),
            lambda e: e["entity_table"]["Moskva"].__setitem__("gender", "male"),
            lambda e: e["entity_table"]["Moskva"].__setitem__("extra", "x"),
            lambda e: e["warnings"][0].__setitem__("source", "bogus"),
            lambda e: e["warnings"][0].__setitem__("code", "Bad Code"),
            lambda e: e["warnings"][0].__setitem__("message", ""),
            lambda e: e["warnings"].append({"source": "checker", "code": "c"}),
            lambda e: e["unspec_paths"].append("$.sentences[0].modality"),
            lambda e: e["unspec_paths"].append(""),
        ]
        for mutate in mutations:
            envelope = copy.deepcopy(self.base_envelope)
            mutate(envelope)
            with self.subTest(envelope=envelope):
                with self.assertRaises(EnvelopeError):
                    validate_envelope(envelope)

        with self.assertRaises(EnvelopeError):
            build_envelope(lexicon_version="v1.0", source_language="ENG")
        with self.assertRaises(EnvelopeError):
            build_envelope(
                lexicon_version="v1.0",
                warnings=[{"source": "checker", "code": "missing_message"}],
            )
        with self.assertRaises(EnvelopeError):
            build_envelope(
                lexicon_version="v1.0",
                entity_table={"Not a name": {"original": "X"}},
            )

    def test_json_roundtrip_and_files(self) -> None:
        text = dumps_envelope(self.base_envelope)
        self.assertIn("Москва", text)
        loaded = loads_envelope(text)
        self.assertEqual(loaded, self.base_envelope)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "doc.json"
            save_envelope(self.base_envelope, path)
            self.assertEqual(load_envelope(path), self.base_envelope)
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            with self.assertRaises(EnvelopeError):
                load_envelope(bad)
        with self.assertRaises(EnvelopeError):
            loads_envelope("[]")
        with self.assertRaises(EnvelopeError):
            dumps_envelope(self.base_envelope, format="toml")

    @unittest.skipUnless(HAS_YAML, "PyYAML optional dependency is not installed")
    def test_yaml_roundtrip_when_available(self) -> None:
        text = dumps_envelope(self.base_envelope, format="yaml")
        self.assertIn("Москва", text)
        loaded = loads_envelope(text, format="yaml")
        self.assertEqual(loaded, self.base_envelope)

    @unittest.skipIf(HAS_YAML, "PyYAML is installed")
    def test_yaml_without_dependency_raises_clear_error(self) -> None:
        with self.assertRaises(EnvelopeError):
            loads_envelope("{}", format="yaml")

    def test_warning_normalization_defaults_source(self) -> None:
        envelope = build_envelope(
            lexicon_version="v1.0",
            warnings=[{"code": "w", "message": "warning"}],
        )
        self.assertEqual(envelope["warnings"][0]["source"], "translation")
        validate_envelope(envelope)


if __name__ == "__main__":
    unittest.main()
