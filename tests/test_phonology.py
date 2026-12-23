"""Conformance tests for native phonology and orthography (spec §2)."""

from __future__ import annotations

import unittest

from interlingua import (
    DIGRAPHS,
    PHONEME_MAP,
    SINGLE_CONSONANTS,
    VOWELS,
    Lexicon,
    PhonologyError,
    split_syllables,
    stress_index,
    stressed_syllable,
    validate_syllable,
)
from interlingua.phonology import (
    is_native_ascii,
    is_syllable,
    normalize_native_case,
    phonemes,
    stress_index_from_count,
    validate_native_word_shape,
    validate_root_form,
)
from tests.support import load_fixture


class PhonologyConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture = load_fixture("phase1_phonology.json")

    def test_valid_syllables(self) -> None:
        for syllable in self.fixture["valid_syllables"]:
            with self.subTest(syllable=syllable):
                self.assertEqual(validate_syllable(syllable), syllable)
                self.assertTrue(is_syllable(syllable))
                self.assertEqual(split_syllables(syllable), [syllable])

    def test_invalid_syllables(self) -> None:
        for syllable in self.fixture["invalid_syllables"]:
            with self.subTest(syllable=syllable):
                self.assertFalse(is_syllable(syllable))
                with self.assertRaises(PhonologyError):
                    validate_syllable(syllable)

    def test_valid_word_shapes_and_stress(self) -> None:
        for case in self.fixture["valid_words"]:
            word = case["word"]
            with self.subTest(word=word):
                self.assertEqual(split_syllables(word), case["syllables"])
                self.assertEqual(validate_native_word_shape(word), case["syllables"])
                self.assertEqual(stress_index(word), case["stress_index"])
                self.assertEqual(
                    stressed_syllable(word),
                    case["syllables"][case["stress_index"]],
                )

    def test_invalid_word_shapes(self) -> None:
        for case in self.fixture["invalid_words"]:
            word = case["word"]
            with self.subTest(word=word, reason=case["reason"]):
                with self.assertRaises(PhonologyError):
                    validate_native_word_shape(word)

    def test_consonant_mapping_and_exclusions(self) -> None:
        for form, expected in self.fixture["phoneme_expectations"].items():
            with self.subTest(form=form):
                self.assertEqual(PHONEME_MAP[form], expected)
        self.assertEqual(PHONEME_MAP["y"], "/j/")
        self.assertEqual(PHONEME_MAP["j"], "/dʒ/")
        # /x/ is dropped, and q/x/standalone c never occur.
        self.assertNotIn("x", PHONEME_MAP)
        self.assertNotIn("q", PHONEME_MAP)
        self.assertNotIn("c", PHONEME_MAP)
        self.assertNotIn("c", SINGLE_CONSONANTS)
        self.assertNotIn("x", SINGLE_CONSONANTS)
        self.assertNotIn("q", SINGLE_CONSONANTS)
        self.assertNotIn("y", VOWELS)
        self.assertIn("j", SINGLE_CONSONANTS)
        self.assertIn("y", SINGLE_CONSONANTS)
        self.assertEqual(set(DIGRAPHS), {"ch", "sh", "zh", "ts"})
        for word_case in self.fixture["phoneme_words"]:
            with self.subTest(word=word_case["word"]):
                self.assertEqual(phonemes(word_case["word"]), word_case["phonemes"])

    def test_ascii_case_fold_only(self) -> None:
        for source, expected in self.fixture["case_fold"].items():
            with self.subTest(source=source):
                self.assertEqual(normalize_native_case(source), expected)
        self.assertTrue(is_native_ascii("kasa"))
        self.assertFalse(is_native_ascii("café"))
        self.assertFalse(is_native_ascii(""))

    def test_stress_rule(self) -> None:
        self.assertEqual(stress_index_from_count(1), 0)
        self.assertEqual(stress_index_from_count(2), 0)
        self.assertEqual(stress_index_from_count(3), 1)
        self.assertEqual(stress_index_from_count(4), 2)
        with self.assertRaises(PhonologyError):
            stress_index_from_count(0)

    def test_root_shape_and_digraph_integrity(self) -> None:
        lexicon = Lexicon.load_default()
        suffix_forms = lexicon.suffix_forms
        self.assertEqual(validate_root_form("kasa", suffix_forms), ["ka", "sa"])
        self.assertEqual(validate_root_form("ka", suffix_forms), ["ka"])
        with self.assertRaises(PhonologyError):
            # final syllable is a bound suffix (-so)
            validate_root_form("lubiso", suffix_forms)
        with self.assertRaises(PhonologyError):
            # roots have at most three syllables
            validate_root_form("kasalubi", suffix_forms)
        # Digraphs are indivisible onsets in syllable parsing.
        self.assertEqual(split_syllables("chashazhu"), ["cha", "sha", "zhu"])
        with self.assertRaises(PhonologyError):
            split_syllables("tshaka")
        self.assertEqual(split_syllables("tsuwa"), ["tsu", "wa"])


class PhonologyRegressionTests(unittest.TestCase):
    def test_stress_index_from_count_rejects_non_integers_and_nonpositive(self) -> None:
        from interlingua.phonology import stress_index_from_count

        self.assertEqual(stress_index_from_count(1), 0)
        self.assertEqual(stress_index_from_count(5), 3)
        for bad in (0, -1, 1.5, 2.5, True, False, "2", None):
            with self.subTest(bad=bad):
                with self.assertRaises(PhonologyError):
                    stress_index_from_count(bad)

    def test_onsets_order_digraphs_before_single_letters(self) -> None:
        from interlingua.phonology import DIGRAPH_SET, ONSETS

        self.assertEqual(set(ONSETS[:4]), set(DIGRAPH_SET))


if __name__ == "__main__":
    unittest.main()
