"""Tests for the Phase 1 tokenizer and sample-sentence validation."""

from __future__ import annotations

import unittest

from interlingua import (
    Lexicon,
    MorphologyEngine,
    TokenKind,
    TokenizeError,
    encode_literal_token,
    parse_literal_token,
    parse_name_footnote_definitions,
    resolve_name,
    tokenize,
)
from tests.support import DATA_DIR


class TokenizerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lexicon = Lexicon.load_default()
        cls.engine = MorphologyEngine(cls.lexicon)

    def _kinds_and_texts(self, text: str):
        tokens = tokenize(text)
        return [t.kind for t in tokens], [t.text for t in tokens], tokens

    def test_canonical_sentence_tokens(self) -> None:
        kinds, texts, tokens = self._kinds_and_texts("zo Ana kasatope ju lubiso.")
        self.assertEqual(
            kinds,
            [
                TokenKind.NAME_MARKER,
                TokenKind.NAME,
                TokenKind.NATIVE,
                TokenKind.NATIVE,
                TokenKind.NATIVE,
                TokenKind.PUNCT,
            ],
        )
        self.assertEqual(texts, ["zo", "Ana", "kasatope", "ju", "lubiso", "."])
        self.assertEqual(tokens[1].raw, "Ana")
        self.assertEqual(tokens[1].footnote, None)

    def test_native_case_folds_but_structural_case_preserved(self) -> None:
        kinds, texts, tokens = self._kinds_and_texts(
            "ZO Ana KASATOPE LA{Foo}."
        )
        self.assertEqual(kinds[0], TokenKind.NAME_MARKER)
        self.assertEqual(tokens[0].text, "zo")
        self.assertEqual(tokens[0].raw, "ZO")
        self.assertEqual(texts[1], "Ana")
        self.assertEqual(texts[2], "kasatope")
        self.assertEqual(tokens[2].raw, "KASATOPE")
        self.assertEqual(kinds[3], TokenKind.LITERAL)
        self.assertEqual(texts[3], "Foo")
        self.assertEqual(tokens[3].raw, "LA{Foo}")

    def test_attached_name_footnote(self) -> None:
        kinds, _, tokens = self._kinds_and_texts(
            "zo Ana[^n-ana] kasatope."
        )
        self.assertEqual(kinds[0], TokenKind.NAME_MARKER)
        self.assertEqual(kinds[1], TokenKind.NAME)
        self.assertEqual(tokens[1].text, "Ana")
        self.assertEqual(tokens[1].footnote, "ana")
        self.assertEqual(tokens[1].raw, "Ana[^n-ana]")
        self.assertEqual(tokens[2].text, "kasatope")
        self.assertEqual(tokens[3].kind, TokenKind.PUNCT)

    def test_unicode_names_and_hyphen_chains(self) -> None:
        for surface in ("東京", "São-Paulo", "中国-北京", "O'Brien", "U.S.A"):
            with self.subTest(surface=surface):
                _, texts, tokens = self._kinds_and_texts(f"zo {surface} kasatope.")
                self.assertEqual(tokens[1].kind, TokenKind.NAME)
                self.assertEqual(tokens[1].text, surface)
                self.assertEqual(texts[1], surface)

    def test_literal_with_spaces_and_escapes(self) -> None:
        _, texts, tokens = self._kinds_and_texts(
            "zo Ana kasatope la{a \\} b} la{你好}."
        )
        self.assertEqual(tokens[3].kind, TokenKind.LITERAL)
        self.assertEqual(tokens[3].text, "a } b")
        self.assertEqual(tokens[3].raw, "la{a \\} b}")
        self.assertEqual(tokens[4].text, "你好")
        self.assertEqual(tokens[4].kind, TokenKind.LITERAL)
        self.assertEqual(tokens[5].kind, TokenKind.PUNCT)

    def test_ref_tag_and_parentheses_tokens(self) -> None:
        kinds, texts, _ = self._kinds_and_texts(
            "(miraso re{deictic} za taviso re{entity-1})"
        )
        self.assertEqual(kinds[0], TokenKind.LPAREN)
        self.assertEqual(kinds[1], TokenKind.NATIVE)
        self.assertEqual(texts[2], "deictic")
        self.assertEqual(kinds[2], TokenKind.REF_TAG)
        self.assertEqual(texts[3], "za")
        self.assertEqual(texts[5], "entity-1")
        self.assertEqual(kinds[5], TokenKind.REF_TAG)
        self.assertEqual(kinds[-1], TokenKind.RPAREN)

    def test_tokenizer_structural_errors(self) -> None:
        invalid = [
            "zo",
            "zo ",
            "zo .",
            "zo(Ana)",
            "zo Ana,",
            "la{unclosed",
            "la{a\nb}",
            "la{x}foo",
            "re{a",
            "re{Tag}",
            "zo Ana[^n-]: x",
            "café kasatope",
        ]
        for text in invalid:
            with self.subTest(text=text):
                from interlingua import TokenizeError

                with self.assertRaises(TokenizeError):
                    tokenize(text)

    def test_tokenized_native_tokens_validate(self) -> None:
        text = "su ne mo zo Ana kasatope ja nelalo lubiso la{你好}."
        for token in tokenize(text):
            if token.kind == TokenKind.NATIVE:
                with self.subTest(word=token.text):
                    self.engine.classify(token.text)
            elif token.kind == TokenKind.LITERAL:
                self.assertEqual(parse_literal_token(token.raw), token.text)
            elif token.kind == TokenKind.NAME:
                self.assertEqual(token.text, "Ana")


class SampleSentenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lexicon = Lexicon.load_default()
        cls.engine = MorphologyEngine(cls.lexicon)
        cls.path = (
            DATA_DIR / "corpora" / "samples" / "v0.1" / "sample-sentences.txt"
        )

    def _parsed_sample(self):
        lines = [
            line.strip()
            for line in self.path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        definition_lines = [line for line in lines if line.startswith("[^n-")]
        sentence_lines = [line for line in lines if not line.startswith("[^n-")]
        definitions = parse_name_footnote_definitions(definition_lines)
        return sentence_lines, definitions

    def test_sample_sentences_are_valid_and_round_trip(self) -> None:
        sentence_lines, definitions = self._parsed_sample()
        self.assertGreaterEqual(len(sentence_lines), 5)
        self.assertEqual(set(definitions), {"moskva", "sao-paulo"})

        seen_names: dict[str, str] = {}
        seen_literals: list[str] = []
        for line in sentence_lines:
            with self.subTest(sentence=line):
                tokens = tokenize(line)
                self.assertTrue(tokens)
                for token in tokens:
                    if token.kind == TokenKind.NATIVE:
                        self.assertTrue(token.text.isascii())
                        self.assertEqual(token.text, token.text.lower())
                        self.engine.classify(token.text)
                    elif token.kind == TokenKind.NAME_MARKER:
                        self.assertEqual(token.text, "zo")
                    elif token.kind == TokenKind.NAME:
                        resolved = resolve_name(
                            token.text,
                            footnote_slug=token.footnote,
                            footnote_definitions=definitions,
                        )
                        self.assertTrue(resolved.original)
                        seen_names[token.text] = resolved.original
                    elif token.kind == TokenKind.LITERAL:
                        self.assertEqual(parse_literal_token(token.raw), token.text)
                        self.assertEqual(
                            parse_literal_token(encode_literal_token(token.text)),
                            token.text,
                        )
                        seen_literals.append(token.text)
                    elif token.kind == TokenKind.PUNCT:
                        self.assertIn(token.text, ".!?")
                    else:
                        self.fail(f"unexpected token kind in sample: {token}")

        self.assertEqual(seen_names["Moskva"], "Москва")
        self.assertEqual(seen_names["São-Paulo"], "São Paulo")
        self.assertIn("你好", seen_literals)
        self.assertIn("a } b", seen_literals)
        self.assertIn("Schadenfreude", seen_literals)


class LexerRegressionTests(unittest.TestCase):
    def test_tokenize_failures_raise_tokenize_error(self) -> None:
        for text in ("la{unclosed", "re{unclosed", "re{Tag}", "zo Ana-"):
            with self.subTest(text=text):
                with self.assertRaises(TokenizeError):
                    tokenize(text)

    def test_token_offsets_slice_raw_source(self) -> None:
        text = "zo Moskva kasatope la{a b} re{x} (su)."
        tokens = tokenize(text)
        self.assertTrue(tokens)
        for tok in tokens:
            with self.subTest(token=tok):
                self.assertEqual(text[tok.start : tok.end], tok.raw)
                self.assertGreaterEqual(tok.start, 0)
                self.assertLessEqual(tok.end, len(text))

    def test_unicode_line_breaks_tokenize_as_tokenize_error(self) -> None:
        with self.assertRaises(TokenizeError):
            tokenize("la{a\u2028b}")


if __name__ == "__main__":
    unittest.main()
