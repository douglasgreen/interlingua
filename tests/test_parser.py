"""Conformance tests for the Phase 2 grammar, parser, and AST compiler."""

from __future__ import annotations

import copy
import json
import re
import unittest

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


class ParserRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from interlingua import LogicChecker

        cls.parser = Parser()
        cls.checker = LogicChecker()

    def test_valid_fixtures_do_not_violate_checker_invariants(self) -> None:
        from interlingua import LogicChecker

        # Bounded discourse/reference codes may legitimately fire on Phase 2
        # valid syntax cases (e.g. a bare third-person taviso); canonical
        # structure, valency, scope, and question-count invariants never may.
        allowed_discourse_codes = {
            "dangling_reference",
            "ambiguous_reference",
            "missing_tag_binding",
            "tag_conflict",
            "contradiction",
            "invalid_reciprocal_antecedent",
        }
        fixture = load_fixture("phase2_parser.json")
        for case in fixture["valid"] + fixture["valid_with_metadata"]:
            kw = {
                k: case[k]
                for k in ("entity_table", "footnote_definitions")
                if k in case
            }
            with self.subTest(text=case["text"]):
                ast = Parser(**kw).parse(case["text"])
                result = LogicChecker().check(ast)
                unexpected = [
                    d for d in result.errors if d.code not in allowed_discourse_codes
                ]
                self.assertEqual(unexpected, [], [d.message for d in unexpected])

    def test_explicit_unspec_no_modality_canonicalizes(self) -> None:
        from interlingua import check_text

        base = self.parser.parse("zo Ana kasatope ju lubiso.")
        self.assertEqual(self.parser.parse("no zo Ana kasatope ju lubiso."), base)
        ne_base = self.parser.parse("ne zo Ana kasatope ju lubiso.")
        self.assertEqual(self.parser.parse("no ne zo Ana kasatope ju lubiso."), ne_base)
        self.assertEqual(self.parser.parse("ne no zo Ana kasatope ju lubiso."), ne_base)
        self.assertTrue(check_text("no zo Ana kasatope ju lubiso.").ok)
        # ne no still has negative polarity and empty modality scope.
        ast = self.parser.parse("ne no zo Ana kasatope ju lubiso.")["sentences"][0]
        self.assertEqual(ast["polarity"], "negative")
        self.assertEqual(ast["modality"], "unspec")
        self.assertEqual(ast["operator_scope"], ["negation"])
        # Duplicate modality with no and mo still rejected.
        with self.assertRaises(ParseError):
            self.parser.parse("mo no zo Ana kasatope ju lubiso.")

    def test_explicit_unspec_le_clusivity_canonicalizes(self) -> None:
        self.assertEqual(
            self.parser.parse("le miraso kasatope ju lubiso."),
            self.parser.parse("miraso kasatope ju lubiso."),
        )
        self.assertEqual(
            self.parser.parse("le lubiso kasatope ju moluso."),
            self.parser.parse("lubiso kasatope ju moluso."),
        )
        self.assertEqual(
            self.parser.parse("le mirasoni kasatope ju lubiso."),
            self.parser.parse("mirasoni kasatope ju lubiso."),
        )
        for bad in ("li lubiso kasatope ju moluso.", "li miraso kasatope ju lubiso."):
            with self.assertRaises(ParseError):
                self.parser.parse(bad)

    def test_vesaso_number_and_group_members(self) -> None:
        ast = self.parser.parse("zo Ana kasatope vesaso.")
        self.assertEqual(
            ast["sentences"][0]["event"]["roles"]["patient"]["category"], "entity"
        )
        self.assertEqual(
            self.parser.parse("zo Ana kasatope vesasonu."), ast
        )
        for bad in ("zo Ana kasatope vesasoni.", "zo Ana kasatope vesasona."):
            with self.assertRaises(ParseError):
                self.parser.parse(bad)
        # vesaso inside an NP coordination passes both parser and checker.
        group_ast = self.parser.parse("zo Ana kasatope (vesaso za ju moluso).")
        self.assertTrue(self.checker.check(group_ast).ok)
        # A role-slot category 'role' unspec placeholder is rejected in NP groups.
        bad = self.parser.parse("zo Ana kasatope (ju moluso za ja salaso).")
        members = bad["sentences"][0]["event"]["roles"]["patient"]["members"]
        members[0] = {"node_type": "unspec", "id": "u_fake", "category": "role"}
        res = self.checker.check(bad)
        self.assertIn("invalid_role_node", [d.code for d in res.errors])

    def test_re_deictic_only_on_first_and_second_person(self) -> None:
        for text, person in (
            ("miraso re{deictic} kasatope ju lubiso.", "first"),
            ("seluso re{deictic} kasatope miraso.", "second"),
        ):
            with self.subTest(text=text):
                ast = self.parser.parse(text)
                result = self.checker.check(ast)
                self.assertTrue(result.ok, [d.code for d in result.errors])
        for bad in (
            "taviso re{deictic} kasatope ju lubiso.",
            "zo Ana kasatope zaluso re{deictic}.",
            "zo Ana talatope zaluso re{deictic}.",
            "si bo kaveso re{deictic} zo Ana kasatope.",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ParseError):
                    self.parser.parse(bad)

    def test_kaveso_must_head_single_role_marked_phrase(self) -> None:
        valid = self.parser.parse("si bu kaveso zo Ana palatope ju lubiso.")
        self.assertTrue(self.checker.check(valid).ok)
        for bad in (
            "si bo (kaveso za ju lubiso) zo Ana kasatope.",
            "si bo (ju lubiso za kaveso) zo Ana kasatope.",
            "si bo (kaveso za kaveso) zo Ana kasatope.",
            "si bo kaveso bi kaveso zo Ana palatope.",
            "si bo kaveso re{person-1} zo Ana kasatope.",
            "zo Ana kasatope (kaveso za ju lubiso).",
            "si kaveso kasatope ju lubiso.",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ParseError):
                    self.parser.parse(bad)

    def test_parentheses_direct_coordination_and_recursion_guard(self) -> None:
        for bad in (
            "((ju lubiso za ja moluso)) palatope ja salaso bu zo Ana.",
            "((zo Ana kasatope ju lubiso za zo Ana talatope moluso)).",
            "(" * 141 + "ju lubiso za ja moluso" + ")" * 141 + " palatope ja salaso bu zo Ana.",
            "(" * 2000 + "ju lubiso za ja moluso" + ")" * 2000 + " palatope ja salaso bu zo Ana.",
        ):
            with self.subTest(length=len(bad)):
                try:
                    self.parser.parse(bad)
                except ParseError:
                    pass
                else:
                    self.fail(f"expected ParseError for deeply parenthesized input (len={len(bad)})")

        # Genuine nested alternating groups must never leak raw RecursionError.
        # Each parenthesized group directly encloses a coordination, and adjacent
        # connectives alternate so groups are not flattened into one another.
        s = "(ju lubiso za ja moluso)"
        for depth in range(160):
            conn = "ze" if depth % 2 == 0 else "za"
            operand = "ja salaso" if depth % 3 else "ju moluso"
            s = f"({s} {conn} {operand})"
        sentence = f"zo Ana kasatope {s}."
        try:
            ast = self.parser.parse(sentence)
            self.assertIsInstance(ast, dict)
        except ParseError:
            pass  # clean ParseError on depth limit is also acceptable

    def test_syntax_error_diagnostics_include_position_and_source_token(self) -> None:
        with self.assertRaises(ParseError) as ctx:
            self.parser.parse("zo Ana ne kasatope ju lubiso.")
        msg = str(ctx.exception)
        self.assertIn("line 1, column 8", msg)
        self.assertIn("'ne'", msg)
        self.assertNotIn("line None", msg)

        with self.assertRaises(ParseError) as ctx2:
            self.parser.parse("zo Ana kasatope ju lubiso.\nzo Ana ne kasatope.")
        self.assertIn("line 2", str(ctx2.exception))

    def test_convenience_wrappers_reject_unknown_kwargs(self) -> None:
        from interlingua import check_text, parse_document, parse_sentence

        with self.assertRaises(TypeError):
            parse_sentence("zo Ana kasatope ju lubiso.", typoo_kwarg=1)
        with self.assertRaises(TypeError):
            parse_document("zo Ana kasatope ju lubiso.", typoo_kwarg=1)
        with self.assertRaises(TypeError):
            check_text("zo Ana kasatope ju lubiso.", entity_tables={})
        # Valid kwargs still work through wrappers.
        self.assertIn("id", parse_sentence("zo Ana kasatope ju lubiso.", document_id="doc-7"))


if __name__ == "__main__":
    unittest.main()
