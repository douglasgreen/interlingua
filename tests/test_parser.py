"""Conformance tests for the Phase 2 grammar, parser, and AST compiler."""

from __future__ import annotations

import copy
import json
import re
import unittest
from pathlib import Path

from lark import Lark

from interlingua import (
    ASTValidationError,
    CompilationError,
    GRAMMAR_PATH,
    Lexicon,
    ParseError,
    Parser,
    StructuralError,
    validate_ast,
)
from tests.support import DATA_DIR, ROOT, load_fixture

ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
SAMPLE_PATH = DATA_DIR / "corpora" / "samples" / "v0.1" / "sample-sentences.txt"


def _collect_ids(value, result=None):
    if result is None:
        result = []
    if isinstance(value, dict):
        if "id" in value:
            result.append(value["id"])
        for item in value.values():
            _collect_ids(item, result)
    elif isinstance(value, list):
        for item in value:
            _collect_ids(item, result)
    return result


class ParserConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = Parser()
        cls.fixture = load_fixture("phase2_parser.json")

    def test_valid_cases_parse_and_validate(self) -> None:
        for case in self.fixture["valid"]:
            text = case["text"]
            with self.subTest(text=text):
                ast = self.parser.parse(text)
                validate_ast(ast)
                self.assertEqual(ast["ast_version"], "0.1")
                self.assertEqual(ast["lang_version"], "0.1")
                self.assertEqual(ast["lexicon_version"], "v0.1")
                self.assertEqual(ast["discourse_relations"], [])
                self.assertEqual(ast["assumptions"], [])
                # Deterministic recompilation produces an identical AST and IDs.
                self.assertEqual(self.parser.parse(text), ast)
                ids = _collect_ids(ast)
                self.assertEqual(len(ids), len(set(ids)))
                for node_id in ids:
                    self.assertRegex(node_id, ID_RE)

    def test_valid_metadata_cases(self) -> None:
        for case in self.fixture["valid_with_metadata"]:
            with self.subTest(text=case["text"]):
                parser = Parser(
                    footnote_definitions=case.get("footnote_definitions"),
                    entity_table=case.get("entity_table"),
                )
                ast = parser.parse(case["text"])
                validate_ast(ast)
                roles = ast["sentences"][0]["event"]["roles"]
                name = roles["agent"]
                self.assertEqual(name["node_type"], "name")
                self.assertEqual(name["surface"], case["expected_surface"])
                self.assertEqual(name["original"], case["expected_original"])

    def test_invalid_cases_rejected(self) -> None:
        for case in self.fixture["invalid"]:
            text = case["text"]
            with self.subTest(text=text, reason=case["reason"]):
                with self.assertRaises(ParseError):
                    self.parser.parse(text)

    def test_licensed_reorderings_normalize_identically(self) -> None:
        for group in self.fixture["reorderings"]:
            canonical = group["canonical"]
            with self.subTest(canonical=canonical):
                expected = self.parser.parse(canonical)
                for variant in group["variants"]:
                    with self.subTest(variant=variant):
                        actual = self.parser.parse(variant)
                        self.assertEqual(actual, expected)
                        validate_ast(actual)

    def test_operator_scope_order(self) -> None:
        for case in self.fixture["scope_order_pairs"]:
            with self.subTest(text=case["text"]):
                ast = self.parser.parse(case["text"])
                self.assertEqual(
                    ast["sentences"][0]["operator_scope"],
                    case["expected_scope"],
                )
                validate_ast(ast)

    def test_negation_modality_order_is_semantic(self) -> None:
        ne_mo = self.parser.parse("ne mo zo Ana kasatope ju lubiso.")
        mo_ne = self.parser.parse("mo ne zo Ana kasatope ju lubiso.")
        self.assertNotEqual(ne_mo, mo_ne)
        self.assertEqual(ne_mo["sentences"][0]["polarity"], "negative")
        self.assertEqual(ne_mo["sentences"][0]["modality"], "possible")
        self.assertEqual(
            ne_mo["sentences"][0]["operator_scope"], ["negation", "modality"]
        )
        self.assertEqual(
            mo_ne["sentences"][0]["operator_scope"], ["modality", "negation"]
        )
        # Swapping non-scope operators does normalize to the same AST.
        self.assertEqual(
            self.parser.parse("he ye zo Ana kasatope ju lubiso."),
            self.parser.parse("ye he zo Ana kasatope ju lubiso."),
        )


class ParserAstTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = Parser()

    def _first_sentence(self, text: str, **kwargs):
        return Parser(**kwargs).parse(text)["sentences"][0]

    def test_matches_checked_in_example_ast(self) -> None:
        expected = json.loads(
            (ROOT / "docs" / "spec" / "v0.1" / "example.ast.json").read_text(
                encoding="utf-8"
            )
        )
        actual = Parser(document_id="spec-example-1").parse(
            "zo Ana kasatope ju lubiso."
        )
        self.assertEqual(actual, expected)
        validate_ast(actual)

    def test_clause_operator_fields(self) -> None:
        sentence = self._first_sentence(
            "hi po ye se zo Ana kasatope ju lubiso."
        )
        self.assertEqual(sentence["clause_type"], "command")
        self.assertEqual(sentence["polarity"], "affirmative")
        self.assertEqual(sentence["modality"], "necessary")
        self.assertEqual(sentence["evidentiality"], "hearsay")
        self.assertEqual(sentence["politeness"], "formal")
        self.assertEqual(sentence["operator_scope"], ["modality"])

        polar = self._first_sentence("su zo Ana kasatope ju lubiso.")
        self.assertEqual(polar["clause_type"], "polar_question")
        content = self._first_sentence("si bo kaveso zo Ana kasatope.")
        self.assertEqual(content["clause_type"], "content_question")
        self.assertEqual(
            content["event"]["roles"]["patient"]["source"],
            {"kind": "pronoun", "pronoun": "interrogative"},
        )

    def test_np_features_modifiers_and_canonical_sorting(self) -> None:
        first = self._first_sentence(
            "zo Ana kasatope ri ja ki belalo nelalo lubisoni."
        )
        second = self._first_sentence(
            "zo Ana kasatope ri ja ki nelalo belalo lubisoni."
        )
        self.assertEqual(first, second)
        patient = first["event"]["roles"]["patient"]
        self.assertEqual(patient["node_type"], "entity")
        self.assertEqual(patient["head"]["root"], "lubi")
        self.assertEqual(
            patient["features"],
            {
                "number": "plural",
                "definiteness": "definite",
                "countability": "mass",
                "clusivity": "unspec",
                "quantifier": "universal",
                "gender": "unspec",
            },
        )
        self.assertEqual(
            [m["root"] for m in patient["modifiers"]], ["bela", "nela"]
        )
        validate_ast(self._first_sentence_with_doc(first))

    @staticmethod
    def _first_sentence_with_doc(sentence: dict) -> dict:
        return {
            "ast_version": "0.1",
            "lang_version": "0.1",
            "lexicon_version": "v0.1",
            "sentences": [sentence],
            "discourse_relations": [],
            "assumptions": [],
        }

    def test_duplicate_modifiers_deduplicated(self) -> None:
        sentence = self._first_sentence(
            "zo Ana kasatope ja nelalo nelalo lubiso."
        )
        patient = sentence["event"]["roles"]["patient"]
        self.assertEqual(len(patient["modifiers"]), 1)

    def test_explicit_unspec_canonicalizes(self) -> None:
        self.assertEqual(
            self.parser.parse("zo Ana kasatope ju lubiso."),
            self.parser.parse("zo Ana kasatope ju lubisonu."),
        )
        self.assertEqual(
            self.parser.parse("zo Ana kasato ju lubiso."),
            self.parser.parse("zo Ana kasatopu ju lubiso."),
        )
        # Unmarked tense/aspect vs explicit unspec produce the same fields.
        explicit = self._first_sentence("zo Ana kasatopumu ju lubiso.")
        self.assertEqual(explicit["event"]["tense"], "unspec")
        self.assertEqual(explicit["event"]["aspect"], "unspec")

    def test_valency_optional_roles_and_manner(self) -> None:
        sentence = self._first_sentence(
            "zo Ana palatope ju lubiso bu zo Ana va ju salaso zi vivaro."
        )
        event = sentence["event"]
        self.assertEqual(event["predicate"]["root"], "pala")
        self.assertEqual(
            set(event["roles"]),
            {"agent", "theme", "recipient", "instrument", "location", "manner"},
        )
        self.assertEqual(event["roles"]["recipient"]["node_type"], "name")
        self.assertEqual(event["roles"]["location"]["head"]["root"], "sala")
        self.assertEqual(event["roles"]["manner"]["head"]["root"], "viva")
        self.assertEqual(
            event["roles"]["instrument"],
            {
                "node_type": "unspec",
                "id": "u1",
                "category": "role",
            },
        )

        # Swapping marked phrases around the canonical SVO core normalizes.
        moved = self._first_sentence(
            "bu zo Ana va ju salaso zo Ana palatope ju lubiso zi vivaro."
        )
        self.assertEqual(moved, sentence)
        validate_ast(self._first_sentence_with_doc(sentence))

        with self.assertRaises(CompilationError):
            self.parser.parse("zo Ana palatope ju lubiso zi ju lubiso.")
        with self.assertRaises(CompilationError):
            self.parser.parse("zo Ana palatope ju lubiso bu vivaro.")
        with self.assertRaises(CompilationError):
            self.parser.parse("zo Ana palatope ju lubiso be zo Ana.")
        with self.assertRaises(CompilationError):
            self.parser.parse("zo Ana kasatope ju lubiso bu zo Ana.")

    def test_compiler_rejects_predicate_without_frame(self) -> None:
        roots = json.loads(
            (DATA_DIR / "lexicon" / "v0.1" / "roots.json").read_text(
                encoding="utf-8"
            )
        )["roots"]
        roots.append(
            {
                "form": "puka",
                "lexical_class": "P",
                "kind": "content",
                "gloss": "no frame",
            }
        )
        affixes = json.loads(
            (DATA_DIR / "lexicon" / "v0.1" / "affixes.json").read_text(
                encoding="utf-8"
            )
        )["affixes"]
        particles = json.loads(
            (DATA_DIR / "lexicon" / "v0.1" / "particles.json").read_text(
                encoding="utf-8"
            )
        )["particles"]
        lexicon = Lexicon.from_records(
            version="v0.1",
            namespace="sample",
            affix_records=affixes,
            particle_records=particles,
            root_records=roots,
        )
        with self.assertRaises(CompilationError):
            Parser(lexicon=lexicon).parse("zo Ana pukato ju lubiso.")

    def test_pronouns_references_and_tags(self) -> None:
        first = self._first_sentence("zo Ana talatope miraso.")
        first_pronoun = first["event"]["roles"]["theme"]
        self.assertEqual(first_pronoun["node_type"], "reference")
        self.assertEqual(
            first_pronoun["source"], {"kind": "pronoun", "pronoun": "first"}
        )
        self.assertEqual(
            first_pronoun["resolution"], {"kind": "deictic", "person": "first"}
        )
        self.assertEqual(first_pronoun["number"], "unspec")

        second = self._first_sentence("zo Ana talatope seluso.")
        self.assertEqual(
            second["event"]["roles"]["theme"]["resolution"],
            {"kind": "deictic", "person": "second"},
        )

        third = self._first_sentence("zo Ana talatope taviso re{unresolved}.")
        theme = third["event"]["roles"]["theme"]
        self.assertEqual(theme["source"], {"kind": "pronoun", "pronoun": "third"})
        self.assertEqual(
            theme["resolution"], {"kind": "unresolved", "explicit": True}
        )

        tagged = self._first_sentence("zo Ana talatope taviso re{person-1}.")
        self.assertEqual(
            tagged["event"]["roles"]["theme"]["resolution"],
            {"kind": "tag", "tag": "person-1"},
        )

        inclusive = self._first_sentence("li mirasoni kasatope ju lubiso.")
        agent = inclusive["event"]["roles"]["agent"]
        self.assertEqual(agent["number"], "plural")
        self.assertEqual(agent["clusivity"], "inclusive")
        validate_ast(self._first_sentence_with_doc(inclusive))

        standalone = self._first_sentence(
            "zo Ana kasatope ju lubiso re{book-1}."
        )
        self.assertEqual(
            standalone["event"]["roles"]["patient"]["tag"], "book-1"
        )
        ref = self._first_sentence("zo Ana talatope re{person-1}.")
        theme = ref["event"]["roles"]["theme"]
        self.assertEqual(theme["node_type"], "reference")
        self.assertEqual(theme["source"], {"kind": "tag", "tag": "person-1"})
        self.assertEqual(theme["resolution"], {"kind": "tag", "tag": "person-1"})
        validate_ast(self._first_sentence_with_doc(ref))

        unspec = self._first_sentence("zo Ana halatope vesaso.")
        self.assertEqual(
            unspec["event"]["roles"]["theme"],
            {"node_type": "unspec", "id": "u1", "category": "entity"},
        )

        with self.assertRaises(ParseError):
            self.parser.parse("li miraso kasatope ju lubiso.")
        with self.assertRaises(ParseError):
            self.parser.parse("zo Ana talatope re{deictic}.")
        with self.assertRaises(ParseError):
            self.parser.parse("zo Ana kasatope ju lubiso re{unresolved}.")

    def test_names_and_literals_unicode(self) -> None:
        footnote = (
            "[^n-moskva]: original=Москва; script=Cyrl; type=place; "
            "gender=unspec; transliteration=iso9"
        )
        ast = Parser(
            footnote_definitions=footnote,
            entity_table={
                "Moskva": {
                    "original": "Москва",
                    "script": "Cyrl",
                    "type": "place",
                    "gender": "unspec",
                    "transliteration": "iso9",
                }
            },
        ).parse("zo Moskva[^n-moskva] kasatope la{你好} re{quoted}.")
        validate_ast(ast)
        name = ast["sentences"][0]["event"]["roles"]["agent"]
        self.assertEqual(name["surface"], "Moskva")
        self.assertEqual(name["original"], "Москва")
        self.assertEqual(name["script"], "Cyrl")
        self.assertEqual(name["entity_type"], "place")
        self.assertEqual(
            name["transliteration"], {"scheme": "iso9", "source": "footnote"}
        )
        literal = ast["sentences"][0]["event"]["roles"]["patient"]
        self.assertEqual(literal["node_type"], "literal")
        self.assertEqual(literal["text"], "你好")
        self.assertEqual(literal["language"], "unspec")
        self.assertEqual(literal["tag"], "quoted")

        with self.assertRaises(ParseError):
            Parser(
                footnote_definitions=footnote,
                entity_table={
                    "Moskva": {
                        "original": "Moscow",
                        "script": "Cyrl",
                        "type": "place",
                        "gender": "unspec",
                        "transliteration": "iso9",
                    }
                },
            ).parse("zo Moskva[^n-moskva] kasatope ju lubiso.")
        with self.assertRaises(ParseError):
            Parser().parse("zo Moskva[^n-moskva] kasatope ju lubiso.")

        escaped = Parser().parse("zo Ana kasatope la{a \\} b}.")
        self.assertEqual(
            escaped["sentences"][0]["event"]["roles"]["patient"]["text"], "a } b"
        )
        self.assertEqual(
            escaped["sentences"][0]["event"]["roles"]["patient"]["language"],
            "unspec",
        )

    def test_coordination_precedence_flattening_and_np_groups(self) -> None:
        sentence = self._first_sentence(
            "zo Ana kasatope ju lubiso za zo Ana talatope moluso ze zo Ana halatope vesaso."
        )
        self.assertEqual(sentence["node_type"], "group")
        self.assertEqual(sentence["operator"], "disjunction")
        self.assertEqual(len(sentence["members"]), 2)
        self.assertEqual(sentence["members"][0]["node_type"], "group")
        self.assertEqual(sentence["members"][0]["operator"], "conjunction")
        self.assertEqual(len(sentence["members"][0]["members"]), 2)
        self.assertEqual(sentence["members"][1]["node_type"], "sentence")
        validate_ast(self._first_sentence_with_doc(sentence))

        # Associativity changes surface parentheses, not the flattened group.
        left = self._first_sentence(
            "(zo Ana kasatope ju lubiso za zo Ana talatope moluso) za zo Ana halatope vesaso."
        )
        right = self._first_sentence(
            "zo Ana kasatope ju lubiso za (zo Ana talatope moluso za zo Ana halatope vesaso)."
        )
        flat = self._first_sentence(
            "zo Ana kasatope ju lubiso za zo Ana talatope moluso za zo Ana halatope vesaso."
        )
        self.assertEqual(left, right)
        self.assertEqual(left, flat)
        self.assertEqual(left["operator"], "conjunction")
        self.assertEqual(len(left["members"]), 3)

        np_group = self._first_sentence(
            "zo Ana kasatope (ju lubiso za ja moluso)."
        )
        patient = np_group["event"]["roles"]["patient"]
        self.assertEqual(patient["node_type"], "group")
        self.assertEqual(patient["operator"], "conjunction")
        self.assertEqual(len(patient["members"]), 2)
        self.assertEqual(
            [m["features"]["definiteness"] for m in patient["members"]],
            ["indefinite", "definite"],
        )
        validate_ast(self._first_sentence_with_doc(np_group))

        # Disjunction inside conjunction is preserved as a nested group.
        nested = self._first_sentence(
            "zo Ana kasatope (ju lubiso za (ja moluso ze ju salaso))."
        )
        patient = nested["event"]["roles"]["patient"]
        self.assertEqual(patient["operator"], "conjunction")
        self.assertEqual(len(patient["members"]), 2)
        self.assertEqual(patient["members"][1]["operator"], "disjunction")
        validate_ast(self._first_sentence_with_doc(nested))

        with self.assertRaises(ParseError):
            self.parser.parse("zo Ana kasatope (ju lubiso).")
        with self.assertRaises(ParseError):
            self.parser.parse("zo Ana kasatope ju lubiso za.")

    def test_case_folding_and_unicode_preservation(self) -> None:
        ast = Parser(entity_table={"東京": {"original": "東京"}}).parse(
            "ZO 東京 KASATOPE JU LUBISO!"
        )
        validate_ast(ast)
        sentence = ast["sentences"][0]
        self.assertEqual(sentence["event"]["roles"]["agent"]["surface"], "東京")
        self.assertEqual(sentence["event"]["roles"]["agent"]["original"], "東京")
        self.assertEqual(
            sentence["event"]["predicate"],
            {"root": "kasa", "derivations": [], "gloss": "write"},
        )

    def test_parse_sentence_and_document_helpers(self) -> None:
        document = self.parser.parse_document(
            "zo Ana kasatope ju lubiso. su zo Ana talatope moluso?"
        )
        self.assertEqual(len(document["sentences"]), 2)
        validate_ast(document)

        node = self.parser.parse_sentence("zo Ana kasatope ju lubiso")
        self.assertEqual(node["node_type"], "sentence")
        validate_ast(self._first_sentence_with_doc(node))

        with self.assertRaises(ParseError):
            self.parser.parse_sentence(
                "zo Ana kasatope ju lubiso. zo Ana talatope moluso."
            )
        with self.assertRaises(ParseError):
            self.parser.parse("")

    def test_parse_tree_is_lark_tree_and_lalr_grammar_is_clean(self) -> None:
        from lark import Tree

        tree = self.parser.parse_tree("zo Ana kasatope ju lubiso.")
        self.assertIsInstance(tree, Tree)
        self.assertEqual(tree.data, "start")
        # Building the grammar as LALR(1) proves there are no shift/reduce or
        # reduce/reduce conflicts (and therefore no grammar ambiguity).
        grammar_text = GRAMMAR_PATH.read_text(encoding="utf-8")
        Lark(grammar_text, parser="lalr", lexer="basic")

    def test_schema_validation_rejects_invalid_ast(self) -> None:
        ast = self.parser.parse("zo Ana kasatope ju lubiso.")
        validate_ast(ast)
        bad = copy.deepcopy(ast)
        del bad["sentences"][0]["event"]["tense"]
        with self.assertRaises(ASTValidationError):
            validate_ast(bad)
        bad2 = copy.deepcopy(ast)
        bad2["sentences"][0]["operator_scope"] = ["negation", "negation"]
        with self.assertRaises(ASTValidationError):
            validate_ast(bad2)
        bad3 = copy.deepcopy(ast)
        bad3["sentences"][0]["event"]["roles"]["agent"]["bogus"] = True
        with self.assertRaises(ASTValidationError):
            validate_ast(bad3)

    def test_sample_corpus_parses_to_valid_asts(self) -> None:
        lines = [
            line.strip()
            for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        definitions = "\n".join(
            line for line in lines if line.startswith("[^n-")
        )
        sentences = [line for line in lines if not line.startswith("[^n-")]
        parser = Parser(footnote_definitions=definitions)
        originals = {}
        literals = []
        for line in sentences:
            with self.subTest(sentence=line):
                ast = parser.parse(line)
                validate_ast(ast)
                event = ast["sentences"][0]["event"]
                for role, argument in event["roles"].items():
                    if argument["node_type"] == "name":
                        originals[argument["surface"]] = argument["original"]
                    if argument["node_type"] == "literal":
                        literals.append(argument["text"])
        self.assertEqual(originals["Moskva"], "Москва")
        self.assertEqual(originals["São-Paulo"], "São Paulo")
        self.assertIn("你好", literals)
        self.assertIn("a } b", literals)

    def test_lexical_and_tokenizer_errors_wrapped_as_parse_error(self) -> None:
        for text in (
            "zo Ana kasatope café.",
            "zo Ana kasatope la{unclosed.",
            "zo -Ana kasatope ju lubiso.",
            "zo Ana kasatope kasa.",
            "zo Ana kasatope ju lubiso..",
        ):
            with self.subTest(text=text):
                with self.assertRaises(ParseError):
                    self.parser.parse(text)

    def test_structural_errors_in_parser_constructor(self) -> None:
        with self.assertRaises(StructuralError):
            Parser(entity_table={"Bad Name": {"original": "X"}})
        with self.assertRaises(StructuralError):
            Parser(footnote_definitions={"[^n-x]": {"script": "Cyrl"}})


if __name__ == "__main__":
    unittest.main()
