"""Tests for the Phase 5 Markdown document wrapper."""

from __future__ import annotations

import unittest

from interlingua import (
    DocumentError,
    LogicChecker,
    MarkdownDocument,
    Parser,
    parse_markdown_document,
    wrap_markdown,
)


class MarkdownWrapperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = Parser()

    def test_heading_and_paragraph_routing(self) -> None:
        text = "# Heading\n\nzo Ana kasatope ju lubiso.\n"
        doc = wrap_markdown(text)
        self.assertIsInstance(doc, MarkdownDocument)
        self.assertEqual([block.kind for block in doc.blocks], ["heading", "paragraph"])
        self.assertEqual(doc.blocks[0].level, 1)
        self.assertEqual(doc.blocks[0].text, "Heading")
        self.assertFalse(doc.blocks[0].parseable)
        self.assertEqual(doc.prose_text, "zo Ana kasatope ju lubiso.")
        ast = doc.to_ast(document_id="doc-heading")
        self.assertEqual(len(ast["sentences"]), 1)
        self.assertTrue(LogicChecker().check(ast).ok)

    def test_fenced_code_and_inline_code_are_never_parsed(self) -> None:
        text = (
            "zo Ana kasatope ju lubiso.\n\n"
            "Run the command `write`.\n\n"
            "```text\n"
            "this is not interlingua !!!\n"
            "zo Ana kasatope la{你好}.\n"
            "```\n"
        )
        doc = wrap_markdown(text)
        kinds = [block.kind for block in doc.blocks]
        self.assertEqual(kinds, ["paragraph", "paragraph", "code_block"])
        self.assertTrue(doc.blocks[0].parseable)
        self.assertFalse(doc.blocks[1].parseable)
        self.assertEqual([span.kind for span in doc.blocks[1].inline_spans], ["code"])
        self.assertEqual(doc.blocks[1].inline_spans[0].text, "write")
        self.assertFalse(doc.blocks[2].parseable)
        self.assertEqual(doc.blocks[2].info, "text")
        self.assertNotIn("not interlingua", doc.prose_text)
        self.assertNotIn("`", doc.prose_text)
        self.assertEqual(len(doc.mixed_paragraphs), 1)
        ast = doc.to_ast(document_id="doc-code")
        self.assertEqual(len(ast["sentences"]), 1)
        self.assertTrue(LogicChecker().check(ast).ok)

    def test_table_list_blockquote_and_generic_footnote_routing(self) -> None:
        text = (
            "| Item | Price |\n"
            "| --- | --- |\n"
            "| Bread | 2 |\n"
            "| Water | 1 |\n\n"
            "- zo Ana kasatope ju lubiso.\n"
            "- zo Mabo talatope ja salaso.\n\n"
            "> zo Ana palatope ju moluso.\n\n"
            "[^1]: A generic note that is not native prose.\n"
        )
        doc = wrap_markdown(text)
        kinds = [block.kind for block in doc.blocks]
        self.assertEqual(
            kinds,
            ["table", "list", "blockquote", "footnote_definition"],
        )
        table = doc.blocks[0]
        self.assertEqual(
            table.rows,
            (("Item", "Price"), ("Bread", "2"), ("Water", "1")),
        )
        self.assertNotIn("Bread", doc.prose_text)
        list_block = doc.blocks[1]
        self.assertEqual(len(list_block.items), 2)
        self.assertEqual(doc.blocks[2].children[0].kind, "paragraph")
        self.assertEqual(doc.generic_footnotes, (("1", "[^1]: A generic note that is not native prose."),))
        self.assertEqual(
            doc.prose_text.split("\n"),
            [
                "zo Ana kasatope ju lubiso.",
                "zo Mabo talatope ja salaso.",
                "zo Ana palatope ju moluso.",
            ],
        )
        ast = doc.to_ast(document_id="doc-structures")
        self.assertEqual(len(ast["sentences"]), 3)
        self.assertTrue(LogicChecker().check(ast).ok)

    def test_name_footnote_extraction_resolves_name_without_parsing_definition(self) -> None:
        text = (
            "zo Moskva[^n-moskva] talatope ju lubiso.\n\n"
            "[^n-moskva]: original=Москва; script=Cyrl; type=place; "
            "gender=unspec; transliteration=unspec\n"
        )
        doc = wrap_markdown(text)
        self.assertIn("moskva", doc.footnote_definitions)
        self.assertEqual(doc.footnote_definitions["moskva"].original, "Москва")
        self.assertNotIn("original=Москва", doc.prose_text)
        ast = doc.to_ast(document_id="doc-name")
        name = ast["sentences"][0]["event"]["roles"]["experiencer"]
        self.assertEqual(name["surface"], "Moskva")
        self.assertEqual(name["original"], "Москва")
        self.assertEqual(name["script"], "Cyrl")
        self.assertEqual(name["entity_type"], "place")

    def test_inline_emphasis_stripped_but_structural_spans_route(self) -> None:
        doc = wrap_markdown("**zo** Ana *kasatope* ju lubiso.\n")
        paragraph = doc.blocks[0]
        self.assertTrue(paragraph.parseable)
        self.assertEqual(paragraph.text, "zo Ana kasatope ju lubiso.")
        self.assertEqual(
            len(doc.to_ast()["sentences"]),
            1,
        )

        mixed = wrap_markdown(
            "See [the guide](https://example.invalid/guide) and ![logo](logo.png).\n"
        )
        spans = mixed.blocks[0].inline_spans
        self.assertEqual([span.kind for span in spans], ["link", "image"])
        self.assertFalse(mixed.blocks[0].parseable)
        self.assertEqual(mixed.prose_text, "")

    def test_literal_and_ref_tokens_are_protected_from_inline_markup(self) -> None:
        text = "zo Ana kasatope la{a * b} re{ana}.\n"
        doc = wrap_markdown(text)
        self.assertEqual(doc.blocks[0].text, "zo Ana kasatope la{a * b} re{ana}.")
        self.assertTrue(doc.blocks[0].parseable)
        self.assertEqual(len(doc.blocks[0].inline_spans), 0)

    def test_no_parseable_prose_raises(self) -> None:
        doc = wrap_markdown("# Heading\n\n```text\ncode only\n```\n")
        self.assertFalse(doc.has_prose)
        with self.assertRaises(DocumentError):
            doc.to_ast()

    def test_malformed_and_duplicate_name_footnotes_rejected(self) -> None:
        with self.assertRaises(DocumentError):
            wrap_markdown("[^n-bad]: script=Cyrl\n")
        with self.assertRaises(DocumentError):
            wrap_markdown(
                "zo Moskva[^n-moskva] talatope ju lubiso.\n\n"
                "[^n-moskva]: original=Москва\n"
                "[^n-moskva]: original=Москва\n"
            )

    def test_extra_footnotes_entity_table_conflict_and_convenience(self) -> None:
        doc = wrap_markdown("zo Moskva talatope ju lubiso.\n")
        ast = doc.to_ast(
            extra_footnote_definitions={},
            entity_table={"Moskva": {"original": "Москва", "script": "Cyrl"}},
            document_id="doc-entity",
        )
        name = ast["sentences"][0]["event"]["roles"]["experiencer"]
        self.assertEqual(name["original"], "Москва")
        self.assertEqual(ast["document_id"], "doc-entity")

        with self.assertRaises(DocumentError):
            doc.to_ast(
                extra_footnote_definitions={},
                entity_table={"Moskva": {"original": "Moskva"}},
                parser=Parser(
                    entity_table={"Moskva": {"original": "Москва"}}
                ),
            )

        parse_markdown_document(
            "zo Ana kasatope ju lubiso.\n",
            parser=self.parser,
        )

    def test_crlf_and_reference_tag_in_paragraph(self) -> None:
        text = "zo Ana kasatope ju lubiso re{book}.\r\n\r\nzo Mabo holetope re{book}.\r\n"
        doc = wrap_markdown(text)
        self.assertEqual(len(doc.prose_segments), 2)
        ast = doc.to_ast()
        self.assertTrue(LogicChecker().check(ast).ok)
        self.assertEqual(len(ast["sentences"]), 2)


if __name__ == "__main__":
    unittest.main()
