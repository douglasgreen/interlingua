"""Conformance tests for the morphology engine (spec §3)."""

from __future__ import annotations

import unittest

from interlingua import Lexicon, MorphologyEngine, MorphologyError, TokenClassification
from tests.support import load_fixture


class MorphologyConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lexicon = Lexicon.load_default()
        cls.engine = MorphologyEngine(cls.lexicon)
        cls.fixture = load_fixture("phase1_morphology.json")

    def test_valid_forms(self) -> None:
        for case in self.fixture["valid"]:
            word = case["word"]
            with self.subTest(word=word):
                analysis = self.engine.analyze(word)
                self.assertEqual(
                    analysis.word, case.get("analysis_word", word.lower())
                )
                self.assertEqual(analysis.root.form, case["root"])
                if "derivations" in case:
                    self.assertEqual(list(analysis.derivations), case["derivations"])
                if "word_class" in case:
                    self.assertEqual(analysis.word_class, case["word_class"])
                if "number" in case:
                    self.assertEqual(analysis.number, case["number"])
                if "tense" in case:
                    self.assertEqual(analysis.tense, case["tense"])
                if "aspect" in case:
                    self.assertEqual(analysis.aspect, case["aspect"])
                self.assertEqual(self.engine.validate(word), analysis)
                self.assertTrue(self.engine.is_valid_word(word))
                classification = self.engine.classify(word)
                self.assertEqual(classification.kind, "content_word")
                self.assertEqual(classification.analysis, analysis)

    def test_invalid_forms(self) -> None:
        for case in self.fixture["invalid"]:
            word = case["word"]
            with self.subTest(word=word, reason=case["reason"]):
                with self.assertRaises(MorphologyError):
                    self.engine.analyze(word)
                self.assertFalse(self.engine.is_valid_word(word))

    def test_generation(self) -> None:
        for case in self.fixture["generate"]:
            kwargs = {
                key: value
                for key, value in case.items()
                if key not in {"root", "expected"}
            }
            with self.subTest(case=case):
                word = self.engine.generate(case["root"], **kwargs)
                self.assertEqual(word, case["expected"])
                # Generated forms always pass the analyzer.
                self.engine.analyze(word)

    def test_generation_invalid(self) -> None:
        for case in self.fixture["generate_invalid"]:
            kwargs = {
                key: value
                for key, value in case.items()
                if key not in {"root", "reason"}
            }
            with self.subTest(case=case):
                with self.assertRaises(MorphologyError):
                    self.engine.generate(case["root"], **kwargs)

    def test_explicit_unspec_suffixes_are_distinct_but_canonicalize_to_unspec(self) -> None:
        unmarked = self.engine.analyze("lubiso")
        explicit = self.engine.analyze("lubisonu")
        self.assertEqual(unmarked.number, "unspec")
        self.assertEqual(explicit.number, "unspec")
        self.assertIsNone(unmarked.inflection_suffix("number"))
        self.assertEqual(explicit.inflection_suffix("number"), "nu")
        self.assertEqual(
            explicit.inflections[0].value,
            "unspec",
        )

        unmarked_p = self.engine.analyze("kasatope")
        self.assertEqual(unmarked_p.tense, "present")
        self.assertEqual(self.engine.analyze("kasatopu").tense, "unspec")
        self.assertEqual(self.engine.analyze("kasatopu").inflection_suffix("tense"), "pu")
        self.assertEqual(self.engine.analyze("kasatomu").aspect, "unspec")
        self.assertEqual(self.engine.analyze("kasatomu").inflection_suffix("aspect"), "mu")

    def test_generate_unmarked_vs_explicit_unspec(self) -> None:
        self.assertEqual(self.engine.generate("lubi"), "lubiso")
        self.assertEqual(self.engine.generate("lubi", number="unspec"), "lubisonu")
        self.assertEqual(self.engine.generate("kasa"), "kasato")
        self.assertEqual(self.engine.generate("kasa", tense="unspec"), "kasatopu")
        self.assertEqual(self.engine.generate("kasa", aspect="unspec"), "kasatomu")
        self.assertEqual(
            self.engine.generate(
                "kasa", tense="unspec", aspect="unspec"
            ),
            "kasatopumu",
        )

    def test_partial_predicate_inflections(self) -> None:
        # Both slots are independently optional; aspect alone is licensed.
        analysis = self.engine.analyze("kasatome")
        self.assertEqual(analysis.tense, "unspec")
        self.assertEqual(analysis.aspect, "imperfective")
        self.assertEqual(analysis.inflection_suffix("tense"), None)
        self.assertEqual(analysis.inflection_suffix("aspect"), "me")

    def test_lexeme_reference_shape(self) -> None:
        self.assertEqual(
            self.engine.analyze("kasadeso").to_lexeme(),
            {"root": "kasa", "derivations": ["actor"], "gloss": "write"},
        )
        self.assertEqual(
            self.engine.analyze("lubisoni").to_lexeme(),
            {"root": "lubi", "derivations": [], "gloss": "book"},
        )

    def test_suffix_particle_boundary(self) -> None:
        # Every bound suffix form is illegal as a standalone word.
        for suffix in self.lexicon.suffix_forms:
            with self.subTest(suffix=suffix):
                with self.assertRaises(MorphologyError):
                    self.engine.classify(suffix)
        # Every particle form classifies as a free particle, never as content.
        for form, entry in self.lexicon.particles.items():
            with self.subTest(particle=form):
                classification = self.engine.classify(form)
                self.assertEqual(classification.kind, "particle")
                self.assertEqual(classification.particle, entry)
                self.assertIsNone(classification.analysis)
                # ASCII case folding applies to native tokens.
                upper = self.engine.classify(form.upper())
                self.assertEqual(upper.word, form)
                self.assertEqual(upper.particle, entry)

    def test_classify_content_word_and_errors(self) -> None:
        classification = self.engine.classify("KASATOPE")
        self.assertIsInstance(classification, TokenClassification)
        self.assertEqual(classification.kind, "content_word")
        assert classification.analysis is not None
        self.assertEqual(classification.word, "kasatope")
        self.assertEqual(classification.analysis.word, "kasatope")
        with self.assertRaises(MorphologyError):
            self.engine.classify("kasa")  # bare root
        with self.assertRaises(MorphologyError):
            self.engine.classify("xyz")  # malformed phonotactics
        with self.assertRaises(MorphologyError):
            self.engine.classify("")

    def test_word_length_limits(self) -> None:
        # Sample predicate forms fit within the 8-syllable content ceiling.
        self.assertEqual(
            self.engine.analyze("kasatopeme").word,
            "kasatopeme",
        )
        # The 8-syllable maximum is exercised with a 3-syllable root in the
        # lexicon tests; an oversized/invalid suffix sequence is rejected.
        with self.assertRaises(MorphologyError):
            self.engine.analyze("kasatopamepeme")


if __name__ == "__main__":
    unittest.main()
