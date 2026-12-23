"""Conformance tests for names, literals, tags, footnotes, and mappings."""

from __future__ import annotations

import unittest

from interlingua import (
    NameMapping,
    StructuralError,
    encode_literal_token,
    parse_entity_table,
    parse_literal_token,
    parse_name_footnote_definition,
    parse_name_footnote_definitions,
    parse_name_token,
    parse_ref_tag,
    resolve_name,
)
from tests.support import load_fixture


class StructureConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture = load_fixture("phase1_structures.json")

    def test_literal_valid(self) -> None:
        for case in self.fixture["literal_valid"]:
            token = case["token"]
            with self.subTest(token=token):
                self.assertEqual(parse_literal_token(token), case["text"])

    def test_literal_invalid(self) -> None:
        for case in self.fixture["literal_invalid"]:
            token = case["token"]
            with self.subTest(token=token, reason=case["reason"]):
                with self.assertRaises(StructuralError):
                    parse_literal_token(token)

    def test_literal_roundtrip(self) -> None:
        for text in self.fixture["literal_roundtrip_texts"]:
            with self.subTest(text=text):
                token = encode_literal_token(text)
                self.assertTrue(token.startswith("la{"))
                self.assertTrue(token.endswith("}"))
                self.assertEqual(parse_literal_token(token), text)
        with self.assertRaises(StructuralError):
            encode_literal_token("line\nbreak")
        with self.assertRaises(StructuralError):
            encode_literal_token("line\rbreak")

    def test_name_valid(self) -> None:
        for surface in self.fixture["name_valid"]:
            with self.subTest(surface=surface):
                self.assertEqual(parse_name_token(surface), surface)

    def test_name_invalid(self) -> None:
        for case in self.fixture["name_invalid"]:
            surface = case["token"]
            with self.subTest(surface=surface, reason=case["reason"]):
                with self.assertRaises(StructuralError):
                    parse_name_token(surface)

    def test_footnote_definition_valid(self) -> None:
        for case in self.fixture["footnote_definition_valid"]:
            with self.subTest(line=case["line"]):
                slug, mapping = parse_name_footnote_definition(case["line"])
                self.assertEqual(slug, case["slug"])
                fields = case["fields"]
                self.assertEqual(mapping.original, fields["original"])
                self.assertEqual(mapping.script, fields["script"])
                self.assertEqual(mapping.entity_type, fields["type"])
                self.assertEqual(mapping.gender, fields["gender"])
                self.assertEqual(mapping.transliteration, fields["transliteration"])

    def test_footnote_definition_invalid(self) -> None:
        for line in self.fixture["footnote_definition_invalid"]:
            with self.subTest(line=line):
                with self.assertRaises(StructuralError):
                    parse_name_footnote_definition(line)

    def test_footnote_definitions_block(self) -> None:
        block = "\n".join(
            case["line"] for case in self.fixture["footnote_definition_valid"][:2]
        )
        definitions = parse_name_footnote_definitions(block)
        self.assertEqual(set(definitions), {"moskva", "ana"})
        with self.assertRaises(StructuralError):
            parse_name_footnote_definitions(
                "[^n-x]: original=X\n[^n-x]: original=Y"
            )

    def test_entity_type_validation(self) -> None:
        mapping = NameMapping(original="Ana")
        self.assertEqual(mapping.script, "unspec")
        self.assertEqual(mapping.entity_type, "unspec")
        self.assertEqual(mapping.gender, "unspec")
        self.assertEqual(mapping.transliteration, "unspec")
        for kwargs in (
            {"original": ""},
            {"original": "X", "script": "cyrl"},
            {"original": "X", "script": "Latin"},
            {"original": "X", "entity_type": "city"},
            {"original": "X", "gender": "male"},
            {"original": "X", "transliteration": ""},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(StructuralError):
                    NameMapping(**kwargs)

    def test_ref_tag_valid(self) -> None:
        for token in self.fixture["ref_tag_valid"]:
            with self.subTest(token=token):
                tag = parse_ref_tag(token)
                expected = token[len("re{") : -1]
                self.assertEqual(tag, expected)

    def test_ref_tag_invalid(self) -> None:
        for case in self.fixture["ref_tag_invalid"]:
            token = case["token"]
            with self.subTest(token=token, reason=case["reason"]):
                with self.assertRaises(StructuralError):
                    parse_ref_tag(token)

    def test_entity_table_parsing(self) -> None:
        table = {
            "Moskva": {
                "original": "Москва",
                "script": "Cyrl",
                "type": "place",
                "gender": "unspec",
                "transliteration": "iso9",
            },
            "Ana": {"original": "Ana"},
        }
        parsed = parse_entity_table(table)
        self.assertEqual(parsed["Moskva"].original, "Москва")
        self.assertEqual(parsed["Moskva"].transliteration, "iso9")
        self.assertEqual(parsed["Ana"].script, "unspec")
        with self.assertRaises(StructuralError):
            parse_entity_table({"Ana": {"script": "Latn"}})
        with self.assertRaises(StructuralError):
            parse_entity_table({"Ana": {"original": "Ana", "bogus": "x"}})
        with self.assertRaises(StructuralError):
            parse_entity_table({"-bad": {"original": "X"}})

    def test_resolve_name_from_footnote(self) -> None:
        definitions = parse_name_footnote_definitions(
            "\n".join(case["line"] for case in self.fixture["footnote_definition_valid"])
        )
        resolved = resolve_name(
            "Moskva",
            footnote_slug="moskva",
            footnote_definitions=definitions,
        )
        self.assertEqual(resolved.surface, "Moskva")
        self.assertEqual(resolved.original, "Москва")
        self.assertEqual(resolved.source, "footnote")
        self.assertEqual(
            resolved.to_ast_fields(),
            {
                "surface": "Moskva",
                "original": "Москва",
                "script": "Cyrl",
                "entity_type": "place",
                "gender": "unspec",
            },
        )

    def test_resolve_name_with_transliteration(self) -> None:
        definitions = parse_name_footnote_definitions(
            self.fixture["footnote_definition_valid"][2]["line"]
        )
        resolved = resolve_name(
            "New-York",
            footnote_slug="ny",
            footnote_definitions=definitions,
        )
        self.assertEqual(resolved.original, "New York")
        self.assertEqual(resolved.source, "footnote")
        self.assertEqual(
            resolved.to_ast_fields(),
            {
                "surface": "New-York",
                "original": "New York",
                "script": "Latn",
                "entity_type": "place",
                "gender": "unspec",
                "transliteration": {"scheme": "x-system", "source": "footnote"},
            },
        )

    def test_resolve_name_from_envelope_only(self) -> None:
        table = {
            "Moskva": {
                "original": "Москва",
                "script": "Cyrl",
                "type": "place",
                "gender": "unspec",
                "transliteration": "iso9",
            }
        }
        resolved = resolve_name("Moskva", entity_table=table)
        self.assertEqual(resolved.original, "Москва")
        self.assertEqual(resolved.source, "envelope")
        fields = resolved.to_ast_fields()
        self.assertEqual(
            fields["transliteration"],
            {"scheme": "iso9", "source": "envelope"},
        )

    def test_resolve_name_without_mapping(self) -> None:
        resolved = resolve_name("Ana")
        self.assertEqual(resolved.original, "Ana")
        self.assertEqual(resolved.source, "surface")
        self.assertEqual(
            resolved.to_ast_fields(),
            {
                "surface": "Ana",
                "original": "Ana",
                "script": "unspec",
                "entity_type": "unspec",
                "gender": "unspec",
            },
        )

    def test_resolve_name_both_agree_and_conflict(self) -> None:
        definitions = parse_name_footnote_definitions(
            "[^n-moskva]: original=Москва; script=Cyrl; type=place; gender=unspec; transliteration=iso9"
        )
        table = {
            "Moskva": {
                "original": "Москва",
                "script": "Cyrl",
                "type": "place",
                "gender": "unspec",
                "transliteration": "iso9",
            }
        }
        resolved = resolve_name(
            "Moskva",
            footnote_slug="moskva",
            footnote_definitions=definitions,
            entity_table=table,
        )
        self.assertEqual(resolved.original, "Москва")
        self.assertEqual(resolved.source, "footnote")
        self.assertEqual(
            resolved.to_ast_fields()["transliteration"]["scheme"], "iso9"
        )

        conflicting_table = dict(table)
        conflicting_table["Moskva"] = dict(table["Moskva"])
        conflicting_table["Moskva"]["original"] = "Moscow"
        with self.assertRaises(StructuralError):
            resolve_name(
                "Moskva",
                footnote_slug="moskva",
                footnote_definitions=definitions,
                entity_table=conflicting_table,
            )

    def test_resolve_name_missing_footnote_definition(self) -> None:
        with self.assertRaises(StructuralError):
            resolve_name("Moskva", footnote_slug="moskva", footnote_definitions={})
        with self.assertRaises(StructuralError):
            resolve_name("Moskva", footnote_slug="moskva")
        with self.assertRaises(StructuralError):
            resolve_name("-bad")

    def test_name_unicode_preserved(self) -> None:
        for surface in ("東京", "São-Paulo", "Москва", "القاهرة", "中国-北京"):
            with self.subTest(surface=surface):
                resolved = resolve_name(surface)
                self.assertEqual(resolved.original, surface)
                fields = resolved.to_ast_fields()
                self.assertEqual(fields["surface"], surface)
                self.assertEqual(fields["original"], surface)


if __name__ == "__main__":
    unittest.main()
