"""Tests for the Phase 3 bounded logic checker and solver exports."""

from __future__ import annotations

import copy
import json
import unittest
from typing import Any

from interlingua import (
    CheckResult,
    Lexicon,
    LogicChecker,
    LogicError,
    ParseError,
    Parser,
    SolverExportError,
    SolverUnavailableError,
    check_ast,
    check_text,
    export_prolog,
    export_smtlib,
    solve_with_z3,
    validate_ast,
    z3_available,
)
from tests.support import DATA_DIR, load_fixture

SAMPLE_PATH = DATA_DIR / "corpora" / "samples" / "v0.1" / "sample-sentences.txt"


def _find_node_by_id(value: Any, node_id: str) -> dict[str, Any] | None:
    if isinstance(value, dict):
        if value.get("id") == node_id:
            return value
        for item in value.values():
            found = _find_node_by_id(item, node_id)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_node_by_id(item, node_id)
            if found is not None:
                return found
    return None


def _error_codes(result: Any) -> list[str]:
    return [diagnostic.code for diagnostic in result.errors]


class LogicCheckerConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = Parser()
        cls.checker = LogicChecker()
        cls.fixture = load_fixture("phase3_logic.json")

    def test_valid_cases_pass_and_preserve_input_ast(self) -> None:
        for case in self.fixture["valid"]:
            text = case["text"]
            with self.subTest(text=text):
                ast = self.parser.parse(text)
                original = copy.deepcopy(ast)
                result = self.checker.check(ast)
                self.assertTrue(result.ok, _error_codes(result))
                self.assertEqual(result.errors, ())
                self.assertIsNotNone(result.resolved_ast)
                validate_ast(result.resolved_ast)
                # Checking never mutates the caller's AST.
                self.assertEqual(ast, original)
                # Checking the checked/resolved AST is idempotent.
                second = self.checker.check(result.resolved_ast)
                self.assertTrue(second.ok, _error_codes(second))
                self.assertEqual(second.resolved_ast, result.resolved_ast)
                self.assertTrue(result.unspec_paths)

    def test_invalid_cases_report_expected_codes(self) -> None:
        for case in self.fixture["invalid"]:
            text = case["text"]
            with self.subTest(text=text, code=case["code"]):
                ast = self.parser.parse(text)
                result = self.checker.check(ast)
                self.assertFalse(result.ok)
                self.assertIsNone(result.resolved_ast)
                self.assertIn(case["code"], _error_codes(result))
                with self.assertRaises(LogicError) as context:
                    result.raise_for_errors()
                self.assertEqual(
                    [item.code for item in context.exception.diagnostics],
                    _error_codes(result),
                )

    def test_invalid_metadata_cases_report_expected_codes(self) -> None:
        for case in self.fixture["invalid_with_metadata"]:
            with self.subTest(text=case["text"]):
                parser = Parser(entity_table=case.get("entity_table"))
                ast = parser.parse(case["text"])
                result = self.checker.check(ast)
                self.assertFalse(result.ok)
                self.assertIn(case["code"], _error_codes(result))

    def test_resolution_cases_fill_antecedent_targets(self) -> None:
        for case in self.fixture["resolution_cases"]:
            with self.subTest(text=case["text"]):
                ast = self.parser.parse(case["text"])
                result = self.checker.check(ast)
                self.assertTrue(result.ok, _error_codes(result))
                resolved_ast = result.resolved_ast
                self.assertIsNotNone(resolved_ast)
                self.assertNotEqual(resolved_ast, ast)
                sentence = resolved_ast["sentences"][case["sentence_index"]]
                reference = sentence["event"]["roles"][case["role"]]
                self.assertEqual(reference["node_type"], "reference")
                resolution = reference["resolution"]
                self.assertEqual(resolution["kind"], "antecedent")
                target = _find_node_by_id(resolved_ast, resolution["target"])
                self.assertIsNotNone(target)
                self.assertEqual(
                    target.get("surface"), case["expected_target_surface"]
                )
                self.assertEqual(
                    result.resolved_references[reference["id"]], resolution
                )
                validate_ast(resolved_ast)

    def test_explicit_unresolved_and_deictic_are_preserved(self) -> None:
        ast = self.parser.parse("zo Ana talatope taviso re{unresolved}.")
        result = self.checker.check(ast)
        self.assertTrue(result.ok, _error_codes(result))
        reference = result.resolved_ast["sentences"][0]["event"]["roles"]["theme"]
        self.assertEqual(
            reference["resolution"], {"kind": "unresolved", "explicit": True}
        )
        self.assertEqual(result.resolved_ast, ast)

        ast2 = self.parser.parse("zo Ana talatope miraso re{deictic}.")
        result2 = self.checker.check(ast2)
        self.assertTrue(result2.ok, _error_codes(result2))
        self.assertEqual(result2.resolved_ast, ast2)
        theme2 = result2.resolved_ast["sentences"][0]["event"]["roles"]["theme"]
        self.assertEqual(
            theme2["resolution"], {"kind": "deictic", "person": "first"}
        )

        # re{deictic} on non-deictic pronouns is rejected at parse time rather
        # than silently rewritten into an explicit-unresolved resolution.
        with self.assertRaises(ParseError):
            self.parser.parse("zo Ana talatope taviso re{deictic}.")

    def test_reciprocal_resolves_to_plural_subject(self) -> None:
        ast = self.parser.parse("li mirasoni talatope ziruso.")
        result = self.checker.check(ast)
        self.assertTrue(result.ok, _error_codes(result))
        roles = result.resolved_ast["sentences"][0]["event"]["roles"]
        self.assertEqual(roles["experiencer"]["number"], "plural")
        self.assertEqual(
            roles["theme"]["resolution"],
            {"kind": "antecedent", "target": roles["experiencer"]["id"]},
        )

    def test_sample_corpus_asts_pass_checker(self) -> None:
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
        for line in sentences:
            with self.subTest(sentence=line):
                result = self.checker.check(parser.parse(line))
                self.assertTrue(result.ok, _error_codes(result))


class LogicCheckerSemanticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = Parser()
        cls.checker = LogicChecker()

    def _codes(self, ast: dict[str, Any], **kwargs: Any) -> list[str]:
        result = LogicChecker(**kwargs).check(ast)
        return _error_codes(result)

    def test_valency_errors(self) -> None:
        base = self.parser.parse("zo Ana palatope ju lubiso.")
        self.assertTrue(self.checker.check(base).ok)

        missing_required = copy.deepcopy(base)
        del missing_required["sentences"][0]["event"]["roles"]["agent"]
        self.assertIn("missing_required_role", self._codes(missing_required))

        missing_optional = copy.deepcopy(base)
        del missing_optional["sentences"][0]["event"]["roles"]["recipient"]
        self.assertIn("missing_declared_role", self._codes(missing_optional))

        forbidden = copy.deepcopy(base)
        extra = copy.deepcopy(base["sentences"][0]["event"]["roles"]["agent"])
        extra["id"] = "extra-role-1"
        forbidden["sentences"][0]["event"]["roles"]["cause"] = extra
        self.assertIn("role_not_permitted", self._codes(forbidden))

        required_unspec = copy.deepcopy(base)
        required_unspec["sentences"][0]["event"]["roles"]["agent"] = {
            "node_type": "unspec",
            "id": "u-role-1",
            "category": "role",
        }
        self.assertIn("required_role_unspec_role", self._codes(required_unspec))

        bad_unspec_category = copy.deepcopy(base)
        bad_unspec_category["sentences"][0]["event"]["roles"]["instrument"] = {
            "node_type": "unspec",
            "id": "u-role-2",
            "category": "other",
        }
        self.assertIn(
            "invalid_unspec_role_category", self._codes(bad_unspec_category)
        )

        manner = self.parser.parse(
            "zo Ana palatope ju lubiso zi vivaro."
        )
        self.assertTrue(self.checker.check(manner).ok)
        bad_manner = copy.deepcopy(manner)
        replacement = copy.deepcopy(
            bad_manner["sentences"][0]["event"]["roles"]["theme"]
        )
        replacement["id"] = "bad-manner-1"
        bad_manner["sentences"][0]["event"]["roles"]["manner"] = replacement
        self.assertIn("manner_argument_not_adjunct", self._codes(bad_manner))

        absent_manner = copy.deepcopy(manner)
        absent_manner["sentences"][0]["event"]["roles"]["manner"] = {
            "node_type": "unspec",
            "id": "absent-manner-1",
            "category": "role",
        }
        self.assertTrue(self.checker.check(absent_manner).ok)

        adjunct_nonmanner = copy.deepcopy(manner)
        adjunct_nonmanner["sentences"][0]["event"]["roles"]["theme"]["head"] = {
            "root": "viva",
            "derivations": [],
        }
        self.assertIn(
            "adjunct_in_non_manner_role", self._codes(adjunct_nonmanner)
        )

    def test_lexeme_and_predicate_frame_errors(self) -> None:
        base = self.parser.parse("zo Ana kasatope ju lubiso.")
        self.assertTrue(self.checker.check(base).ok)

        unknown = copy.deepcopy(base)
        unknown["sentences"][0]["event"]["predicate"]["root"] = "zzzz"
        self.assertIn("unknown_predicate_root", self._codes(unknown))

        gloss = copy.deepcopy(base)
        gloss["sentences"][0]["event"]["predicate"]["gloss"] = "read"
        self.assertIn("lexeme_gloss_mismatch", self._codes(gloss))

        entity_predicate = copy.deepcopy(base)
        entity_predicate["sentences"][0]["event"]["predicate"] = {
            "root": "lubi",
            "derivations": [],
        }
        codes = self._codes(entity_predicate)
        self.assertIn("lexeme_class_mismatch", codes)
        self.assertIn("missing_predicate_frame", codes)

        derived_entity = copy.deepcopy(base)
        derived_entity["sentences"][0]["event"]["predicate"] = {
            "root": "kasa",
            "derivations": ["action"],
            "gloss": "write",
        }
        self.assertIn("lexeme_class_mismatch", self._codes(derived_entity))

        # A content P root without a frame is rejected by the checker even if
        # it was not produced by the parser.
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
        no_frame = copy.deepcopy(base)
        no_frame["sentences"][0]["event"]["predicate"] = {
            "root": "puka",
            "derivations": [],
        }
        codes = self._codes(no_frame, lexicon=lexicon)
        self.assertIn("missing_predicate_frame", codes)
        # With the default lexicon the same root is unknown.
        self.assertIn("unknown_predicate_root", self._codes(no_frame))

        entity_head = copy.deepcopy(base)
        entity_head["sentences"][0]["event"]["roles"]["agent"] = {
            "node_type": "entity",
            "id": "ent-p1",
            "head": {"root": "mira", "derivations": []},
            "features": {
                "number": "singular",
                "definiteness": "unspec",
                "countability": "unspec",
                "clusivity": "unspec",
                "quantifier": "unspec",
                "gender": "unspec",
            },
            "modifiers": [],
        }
        self.assertIn("invalid_entity_head", self._codes(entity_head))

    def test_scope_and_polarity_consistency(self) -> None:
        ne_mo = self.parser.parse("ne mo zo Ana kasatope ju lubiso.")
        self.assertEqual(
            ne_mo["sentences"][0]["operator_scope"], ["negation", "modality"]
        )
        result = self.checker.check(ne_mo)
        self.assertTrue(result.ok, _error_codes(result))
        self.assertEqual(result.resolved_ast, ne_mo)

        mo_ne = self.parser.parse("mo ne zo Ana kasatope ju lubiso.")
        result2 = self.checker.check(mo_ne)
        self.assertTrue(result2.ok, _error_codes(result2))
        self.assertNotEqual(ne_mo, mo_ne)

        drop_negation = copy.deepcopy(ne_mo)
        drop_negation["sentences"][0]["operator_scope"] = ["modality"]
        self.assertIn(
            "scope_polarity_mismatch", self._codes(drop_negation)
        )

        flip_polarity = copy.deepcopy(ne_mo)
        flip_polarity["sentences"][0]["polarity"] = "affirmative"
        self.assertIn(
            "scope_polarity_mismatch", self._codes(flip_polarity)
        )

        drop_modality = copy.deepcopy(ne_mo)
        drop_modality["sentences"][0]["modality"] = "unspec"
        codes = self._codes(drop_modality)
        self.assertIn("scope_modality_mismatch", codes)

        extra_modality = self.parser.parse("zo Ana kasatope ju lubiso.")
        extra_modality["sentences"][0]["modality"] = "necessary"
        self.assertIn(
            "scope_modality_mismatch", self._codes(extra_modality)
        )

        # ¬◇X and □¬X are equivalent, not contradictory.
        equivalent = check_text(
            "ne mo zo Ana kasatope ju lubiso. po ne zo Ana kasatope ju lubiso."
        )
        self.assertTrue(equivalent.ok, _error_codes(equivalent))

    def test_canonical_ast_and_reference_integrity_errors(self) -> None:
        base = self.parser.parse("zo Ana kasatope ju lubiso.")

        missing_field = copy.deepcopy(base)
        del missing_field["sentences"][0]["event"]["tense"]
        self.assertIn("ast_schema", self._codes(missing_field))

        null_field = copy.deepcopy(base)
        null_field["sentences"][0]["event"]["aspect"] = None
        self.assertIn("ast_schema", self._codes(null_field))

        duplicate_id = copy.deepcopy(base)
        duplicate_id["sentences"][0]["event"]["roles"]["agent"]["id"] = (
            duplicate_id["sentences"][0]["event"]["roles"]["patient"]["id"]
        )
        self.assertIn("duplicate_node_id", self._codes(duplicate_id))

        modifiers = self.parser.parse(
            "zo Ana kasatope ja nelalo belalo lubiso."
        )
        reversed_modifiers = copy.deepcopy(modifiers)
        reversed_modifiers["sentences"][0]["event"]["roles"]["patient"][
            "modifiers"
        ].reverse()
        self.assertIn(
            "noncanonical_modifiers", self._codes(reversed_modifiers)
        )

        duplicate_modifiers = copy.deepcopy(modifiers)
        patient = duplicate_modifiers["sentences"][0]["event"]["roles"]["patient"]
        patient["modifiers"].append(copy.deepcopy(patient["modifiers"][0]))
        self.assertIn(
            "noncanonical_modifiers", self._codes(duplicate_modifiers)
        )

        wrong_modifier_class = copy.deepcopy(modifiers)
        wrong_modifier_class["sentences"][0]["event"]["roles"]["patient"][
            "modifiers"
        ][0] = {"root": "kasa", "derivations": []}
        self.assertIn("lexeme_class_mismatch", self._codes(wrong_modifier_class))

        # Nested same-operator clause groups are non-canonical.
        group = self.parser.parse(
            "zo Ana kasatope ju lubiso za zo Ana talatope moluso za zo Ana halatope vesaso."
        )
        noncanonical = copy.deepcopy(group)
        top = noncanonical["sentences"][0]
        members = top["members"]
        top["members"] = [
            {
                "node_type": "group",
                "id": "nested-group-1",
                "operator": "conjunction",
                "members": [members[0], members[1]],
            },
            members[2],
        ]
        self.assertIn("noncanonical_group", self._codes(noncanonical))

        empty = copy.deepcopy(base)
        empty["sentences"] = []
        self.assertIn("empty_document", self._codes(empty))

        wrong_version = copy.deepcopy(base)
        wrong_version["lexicon_version"] = "v9.9"
        self.assertIn("lexicon_version_mismatch", self._codes(wrong_version))

        # Discourse relations and assumptions validate their targets.
        linked = self.parser.parse(
            "zo Ana kasatope ju lubiso. zo Ana talatope moluso."
        )
        sentence_ids = [item["id"] for item in linked["sentences"]]
        valid_discourse = copy.deepcopy(linked)
        valid_discourse["discourse_relations"] = [
            {
                "node_type": "discourse_relation",
                "id": "dr1",
                "relation": "sequence",
                "source": sentence_ids[0],
                "target": sentence_ids[1],
            }
        ]
        valid_discourse["assumptions"] = [
            {"id": "a1", "text": "domain assumption", "scope": [sentence_ids[0]]}
        ]
        result = self.checker.check(valid_discourse)
        self.assertTrue(result.ok, _error_codes(result))

        dangling_discourse = copy.deepcopy(valid_discourse)
        dangling_discourse["discourse_relations"][0]["target"] = "missing"
        self.assertIn(
            "dangling_discourse_relation", self._codes(dangling_discourse)
        )

        self_discourse = copy.deepcopy(valid_discourse)
        self_discourse["discourse_relations"][0]["target"] = sentence_ids[0]
        self.assertIn(
            "invalid_discourse_relation", self._codes(self_discourse)
        )

        bad_assumption = copy.deepcopy(valid_discourse)
        bad_assumption["assumptions"][0]["scope"] = ["missing"]
        self.assertIn(
            "invalid_assumption_scope", self._codes(bad_assumption)
        )

        # Time anchors must exist.
        time_bad = copy.deepcopy(base)
        time_bad["sentences"][0]["event"]["roles"]["patient"] = {
            "node_type": "time",
            "id": "t1",
            "kind": "relative",
            "value": "then",
            "anchor": "missing",
        }
        self.assertIn("dangling_time_anchor", self._codes(time_bad))

        # Antecedent targets must exist, be argument nodes, and not cycle.
        unresolved = self.parser.parse("zo Ana talatope taviso re{unresolved}.")
        ref_id = unresolved["sentences"][0]["event"]["roles"]["theme"]["id"]

        missing_target = copy.deepcopy(unresolved)
        missing_target["sentences"][0]["event"]["roles"]["theme"][
            "resolution"
        ] = {"kind": "antecedent", "target": "missing"}
        self.assertIn(
            "dangling_antecedent_target", self._codes(missing_target)
        )

        invalid_target = copy.deepcopy(unresolved)
        invalid_target["sentences"][0]["event"]["roles"]["theme"][
            "resolution"
        ] = {"kind": "antecedent", "target": "s1"}
        self.assertIn("invalid_antecedent_target", self._codes(invalid_target))

        cycle = copy.deepcopy(unresolved)
        cycle["sentences"][0]["event"]["roles"]["theme"]["resolution"] = {
            "kind": "antecedent",
            "target": ref_id,
        }
        self.assertIn("cyclic_reference", self._codes(cycle))

    def test_content_question_and_clusivity_checks(self) -> None:
        question = self.parser.parse("si bo kaveso zo Ana kasatope.")
        self.assertTrue(self.checker.check(question).ok)

        not_question = copy.deepcopy(question)
        not_question["sentences"][0]["clause_type"] = "assertion"
        self.assertIn(
            "interrogative_outside_content_question", self._codes(not_question)
        )

        no_kaveso = copy.deepcopy(question)
        for argument in no_kaveso["sentences"][0]["event"]["roles"].values():
            if (
                argument.get("node_type") == "reference"
                and argument.get("source", {}).get("pronoun") == "interrogative"
            ):
                argument["source"]["pronoun"] = "third"
                argument["resolution"] = {"kind": "unresolved", "explicit": True}
                break
        self.assertIn(
            "content_question_missing_interrogative", self._codes(no_kaveso)
        )

        inclusive = self.parser.parse("li mirasoni kasatope ju lubiso.")
        self.assertTrue(self.checker.check(inclusive).ok)
        bad_clusivity_ref = copy.deepcopy(inclusive)
        bad_clusivity_ref["sentences"][0]["event"]["roles"]["agent"][
            "number"
        ] = "singular"
        self.assertIn("invalid_clusivity", self._codes(bad_clusivity_ref))

        entity = self.parser.parse("zo Ana kasatope ju lubiso.")
        bad_clusivity_entity = copy.deepcopy(entity)
        bad_clusivity_entity["sentences"][0]["event"]["roles"]["patient"][
            "features"
        ]["clusivity"] = "inclusive"
        self.assertIn("invalid_clusivity", self._codes(bad_clusivity_entity))

    def test_reference_resolution_edge_cases(self) -> None:
        # A tag is document-scoped and may bind after a tag reference in text.
        forward = check_text(
            "zo Ana talatope taviso re{person-1}. zo Ana re{person-1} kasatope ju lubiso."
        )
        self.assertTrue(forward.ok, _error_codes(forward))

        # Number compatibility filters cross-clause third-person candidates.
        plural_ref = check_text(
            "zo Ana kasatope ja lubisona re{book-1}. zo Ana talatope tavisoni re{unresolved}."
        )
        self.assertTrue(plural_ref.ok, _error_codes(plural_ref))

        incompatible = check_text(
            "zo Ana kasatope ja lubisona re{book-1}. zo Ana talatope tavisoni."
        )
        self.assertFalse(incompatible.ok)
        self.assertIn("dangling_reference", _error_codes(incompatible))

        first_person = self.parser.parse("zo Ana kasatope miraso.")
        # (miraso in object slot is a first-person deictic reference)
        self.assertTrue(self.checker.check(first_person).ok)
        bad_deictic = copy.deepcopy(first_person)
        bad_deictic["sentences"][0]["event"]["roles"]["patient"][
            "resolution"
        ] = {"kind": "deictic", "person": "second"}
        self.assertIn("invalid_deictic_resolution", self._codes(bad_deictic))

        question = self.parser.parse("si bo kaveso zo Ana kasatope.")
        bad_interrogative = copy.deepcopy(question)
        for argument in bad_interrogative["sentences"][0]["event"]["roles"].values():
            if (
                argument.get("node_type") == "reference"
                and argument.get("source", {}).get("pronoun") == "interrogative"
            ):
                argument["resolution"] = {"kind": "deictic", "person": "first"}
                break
        self.assertIn(
            "invalid_interrogative_resolution", self._codes(bad_interrogative)
        )

        standalone = self.parser.parse(
            "zo Ana re{topic-1} kasatope ju lubiso. zo Ana talatope re{topic-1}."
        )
        self.assertTrue(self.checker.check(standalone).ok)
        bad_tag_resolution = copy.deepcopy(standalone)
        standalone_ref = bad_tag_resolution["sentences"][1]["event"]["roles"]["theme"]
        standalone_ref["resolution"] = {
            "kind": "unresolved",
            "explicit": True,
        }
        self.assertIn(
            "invalid_tag_resolution", self._codes(bad_tag_resolution)
        )

    def test_unspec_preservation(self) -> None:
        ast = self.parser.parse("zo Ana palato ju lubiso.")
        original = copy.deepcopy(ast)
        result = self.checker.check(ast)
        self.assertTrue(result.ok, _error_codes(result))
        self.assertEqual(ast, original)
        self.assertEqual(result.resolved_ast, ast)

        unspec_texts = set(result.unspec_paths)
        self.assertIn("$.sentences[0].event.tense", unspec_texts)
        self.assertIn("$.sentences[0].event.aspect", unspec_texts)
        self.assertIn("$.sentences[0].modality", unspec_texts)
        self.assertIn("$.sentences[0].evidentiality", unspec_texts)
        self.assertIn("$.sentences[0].politeness", unspec_texts)
        self.assertIn("$.sentences[0].event.roles.recipient", unspec_texts)
        self.assertIn("$.sentences[0].event.roles.manner", unspec_texts)

        # Explicit unspec forms canonicalize to the same AST.
        explicit = self.parser.parse("zo Ana palatopumu ju lubisonu.")
        self.assertEqual(explicit, ast)
        self.assertTrue(self.checker.check(explicit).ok)

        # Auto-resolved references leave unspec values untouched.
        with_reference = check_text(
            "zo Ana re{person-1} kasatope ju lubiso. zo Ana talatope taviso."
        )
        self.assertTrue(with_reference.ok, _error_codes(with_reference))
        self.assertIn("$.sentences[0].modality", with_reference.unspec_paths)
        self.assertNotIn(
            "$.sentences[1].event.roles.theme.resolution",
            with_reference.unspec_paths,
        )

        # Missing or null unspec fields are schema errors, never defaults.
        for mutate in (
            lambda a: a["sentences"][0]["event"].pop("aspect"),
            lambda a: a["sentences"][0].__setitem__("modality", None),
        ):
            bad = copy.deepcopy(ast)
            mutate(bad)
            result = self.checker.check(bad)
            self.assertFalse(result.ok)
            self.assertIn("ast_schema", _error_codes(result))

    def test_parse_uniqueness_and_reordering_check_equivalence(self) -> None:
        fixture = load_fixture("phase2_parser.json")
        for case in fixture["valid"]:
            text = case["text"]
            with self.subTest(valid=text):
                first = self.parser.parse(text)
                second = self.parser.parse(text)
                self.assertEqual(first, second)
                self.assertEqual(
                    self.parser.parse_tree(text),
                    self.parser.parse_tree(text),
                )
        for group in fixture["reorderings"]:
            canonical = group["canonical"]
            with self.subTest(canonical=canonical):
                base_result = self.checker.check(self.parser.parse(canonical))
                self.assertTrue(base_result.ok, _error_codes(base_result))
                for variant in group["variants"]:
                    actual = self.parser.parse(variant)
                    self.assertEqual(actual, self.parser.parse(canonical))
                    variant_result = self.checker.check(actual)
                    self.assertTrue(
                        variant_result.ok, _error_codes(variant_result)
                    )
                    self.assertEqual(
                        variant_result.resolved_ast,
                        base_result.resolved_ast,
                    )

    def test_check_text_and_check_ast_helpers(self) -> None:
        result = check_text("zo Ana kasatope ju lubiso.", document_id="doc-1")
        self.assertTrue(result.ok, _error_codes(result))
        self.assertEqual(result.resolved_ast["document_id"], "doc-1")

        ast = self.parser.parse("zo Ana kasatope ju lubiso.")
        self.assertEqual(
            check_ast(ast).resolved_ast, self.checker.check(ast).resolved_ast
        )


class SolverExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = Parser()

    def test_smtlib_export_is_deterministic_and_opt_in(self) -> None:
        ast = self.parser.parse("ne mo zo Ana kasatope ju lubiso.")
        first = export_smtlib(ast)
        second = export_smtlib(ast)
        self.assertEqual(first, second)
        self.assertIn("; Generated by interlingua.solvers.export_smtlib", first)
        self.assertIn("(set-logic QF_UF)", first)
        self.assertIn("(declare-sort Arg 0)", first)
        self.assertIn("(declare-fun possible (Bool) Bool)", first)
        self.assertIn("(declare-fun necessary (Bool) Bool)", first)
        self.assertIn("; pred_kasa: roles agent, patient", first)
        self.assertIn("(declare-fun pred_kasa (Arg Arg) Bool)", first)
        self.assertRegex(
            first,
            r"\(assert \(not \(possible \(pred_kasa arg_name_Ana_[0-9a-f]+ "
            r"arg_entity_lubi_[0-9a-f]+\)\)\)\)",
        )
        self.assertTrue(first.rstrip().endswith("(check-sat)"))
        # unspec is explicit in exported metadata, not dropped/defaulted.
        self.assertIn('"unspec"', first)

        # Optional absent roles export explicit unspec-role constants.
        palatope = export_smtlib(self.parser.parse("zo Ana palatope ju lubiso."))
        self.assertRegex(palatope, r"arg_unspec_role_[0-9a-f]+")
        self.assertIn("(declare-const", palatope)

        # Questions are declared but not asserted.
        question = export_smtlib(
            self.parser.parse("su zo Ana kasatope ju lubiso.")
        )
        self.assertIn("; no asserted clauses exported", question)
        self.assertNotIn("(assert ", question)

    def test_prolog_export_is_deterministic(self) -> None:
        ast = self.parser.parse("ne mo zo Ana kasatope ju lubiso.")
        first = export_prolog(ast)
        second = export_prolog(ast)
        self.assertEqual(first, second)
        self.assertIn("% Generated by interlingua.solvers.export_prolog", first)
        self.assertIn("predicate('pred_kasa', ['agent', 'patient']).", first)
        self.assertIn("event('e1', 'pred_kasa'", first)
        self.assertIn("asserted('s1', not(possible(event('pred_kasa'", first)
        self.assertIn("'present', 'unspec'", first)
        self.assertIn("arg(", first)

        grouped = export_prolog(
            self.parser.parse(
                "zo Ana kasatope ju lubiso za zo Ana talatope moluso."
            )
        )
        self.assertIn("and([event('pred_kasa'", grouped)
        self.assertIn("event('pred_tala'", grouped)

    def test_export_requires_check_by_default(self) -> None:
        invalid = self.parser.parse("zo Ana talatope taviso.")
        with self.assertRaises(LogicError):
            export_smtlib(invalid)
        with self.assertRaises(LogicError):
            export_prolog(invalid)

        schema_invalid = self.parser.parse("zo Ana kasatope ju lubiso.")
        del schema_invalid["sentences"][0]["event"]["tense"]
        with self.assertRaises(LogicError):
            export_smtlib(schema_invalid, check=False)

    def test_z3_adapter_is_optional(self) -> None:
        ast = self.parser.parse("zo Ana kasatope ju lubiso.")
        if z3_available():
            self.assertEqual(solve_with_z3(ast), "sat")
        else:
            with self.assertRaises(SolverUnavailableError):
                solve_with_z3(ast)


class LogicRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = Parser()
        cls.checker = LogicChecker()

    def _codes(self, ast: Any, lexicon: Lexicon | None = None) -> list[str]:
        return [d.code for d in self.checker.check(ast).errors]

    def test_pre_resolved_antecedent_respects_pronoun_constraints(self) -> None:
        # First-person pronoun cannot use antecedent resolution.
        ast = self.parser.parse("zo Ana kasatope miraso.")
        roles = ast["sentences"][0]["event"]["roles"]
        roles["patient"]["resolution"] = {
            "kind": "antecedent",
            "target": roles["agent"]["id"],
        }
        self.assertIn("invalid_deictic_resolution", self._codes(ast))

        # Reflexive must resolve to the event subject argument.
        refl = self.parser.parse("zo Ana palatope zaluso va lubisona.")
        r = refl["sentences"][0]["event"]["roles"]
        r["theme"]["resolution"] = {
            "kind": "antecedent",
            "target": r["location"]["id"],
        }
        self.assertIn("invalid_antecedent_target", self._codes(refl))

        # Valid reflexive pre-resolved target passes and is idempotent.
        r["theme"]["resolution"] = {
            "kind": "antecedent",
            "target": r["agent"]["id"],
        }
        ok_res = self.checker.check(refl)
        self.assertTrue(ok_res.ok, _error_codes(ok_res))
        self.assertEqual(
            self.checker.check(ok_res.resolved_ast).resolved_ast,
            ok_res.resolved_ast,
        )

        # Reciprocal must resolve to a plural subject argument (test target
        # mismatch even when the subject itself is plural).
        rec = self.parser.parse("li mirasoni palatope ziruso va lubisona.")
        rr = rec["sentences"][0]["event"]["roles"]
        rr["theme"]["resolution"] = {
            "kind": "antecedent",
            "target": rr["location"]["id"],
        }
        self.assertIn("invalid_reciprocal_antecedent", self._codes(rec))

        # Third-person pre-resolved antecedent must be number-compatible.
        third = self.parser.parse("ja lubisona kasatope tavisoni.")
        # 'ja lubisona kasatope tavisoni' subject=lubisona(singular), object=tavisoni(plural)
        tr = third["sentences"][0]["event"]["roles"]
        tr["patient"]["resolution"] = {
            "kind": "antecedent",
            "target": tr["agent"]["id"],
        }
        self.assertIn("invalid_antecedent_target", self._codes(third))

    def test_reflexive_with_non_referential_subject_fails_cleanly_first_pass(self) -> None:
        for subject_node in (
            {"node_type": "time", "id": "t_subj", "kind": "absolute", "value": "2026"},
            {
                "node_type": "quantity",
                "id": "q_subj",
                "kind": "exact",
                "value": "3",
                "unit": "m",
            },
            {
                "node_type": "unspec",
                "id": "u_subj",
                "category": "entity",
            },
        ):
            with self.subTest(kind=subject_node["node_type"]):
                ast = self.parser.parse("zo Ana palatope zaluso.")
                ast["sentences"][0]["event"]["roles"]["agent"] = subject_node
                result = self.checker.check(ast)
                self.assertFalse(result.ok)
                self.assertIsNone(result.resolved_ast)
                self.assertIn("dangling_reference", [d.code for d in result.errors])

    def test_antecedent_target_node_kinds_consistent(self) -> None:
        ast = self.parser.parse("vesaso kasatope ju lubiso. zo Ana talatope taviso.")
        ref = ast["sentences"][1]["event"]["roles"]["theme"]
        u_node = ast["sentences"][0]["event"]["roles"]["agent"]
        ref["resolution"] = {"kind": "antecedent", "target": u_node["id"]}
        self.assertIn("invalid_antecedent_target", self._codes(ast))

    def test_contradiction_signatures_unwrap_references_and_keep_unspec_open(self) -> None:
        contradictory = [
            "zo Ana kasatope ja lubiso re{b1}. ne zo Ana kasatope re{b1}.",
            "zo Ana re{p1} kasatope ju lubiso. ne re{p1} kasatope ju lubiso.",
            "zo Ana palatope ju lubiso. ne zo Ana palatope ju lubiso.",  # absent role slots match
        ]
        for text in contradictory:
            with self.subTest(contradictory=text):
                self.assertIn("contradiction", self._codes(self.parser.parse(text)))

        consistent = [
            "vesaso kasatope ju lubiso. ne vesaso kasatope ju lubiso.",
            "taviso re{unresolved} kasatope ju lubiso. ne taviso re{unresolved} kasatope ju lubiso.",
            # Distinct tags are distinct entities even with identical descriptions.
            "zo Ana kasatope ju lubiso re{book-a}. ne zo Ana kasatope ju lubiso re{book-b}.",
        ]
        for text in consistent:
            with self.subTest(consistent=text):
                result = self.checker.check(self.parser.parse(text))
                self.assertTrue(result.ok, _error_codes(result))

        # Tagged head mentions share tag identity regardless of mention-level
        # definiteness/modifier differences (tag agreement permits those).
        for text in (
            "zo Ana kasatope ju lubiso re{book-a}. ne zo Ana kasatope ja lubiso re{book-a}.",
            "zo Ana kasatope nelalo lubiso re{book-a}. ne zo Ana kasatope belalo lubiso re{book-a}.",
            "zo Ana kasatope ju lubiso re{book-a}. ne zo Ana kasatope re{book-a}.",
        ):
            with self.subTest(tagged_contradiction=text):
                self.assertIn("contradiction", self._codes(self.parser.parse(text)))

    def test_tagged_and_untagged_solver_term_identity_aligns_with_checker(self) -> None:
        same_tag = export_smtlib(
            self.parser.parse(
                "zo Ana kasatope ju lubiso re{book-a}. zo Ana talatope ja lubiso re{book-a}."
            )
        )
        term_lines = [
            line for line in same_tag.splitlines() if line.startswith("; arg_")
        ]
        # One tag identity -> one exported argument constant even though the
        # two mentions differ in definiteness.
        self.assertEqual(len([line for line in term_lines if "book-a" in line]), 1)

        different_tags = export_smtlib(
            self.parser.parse(
                "zo Ana kasatope ju lubiso re{book-a}. zo Ana talatope ju lubiso re{book-b}."
            )
        )
        self.assertEqual(
            len(
                [
                    line
                    for line in different_tags.splitlines()
                    if line.startswith("; arg_")
                    and ("book-a" in line or "book-b" in line)
                ]
            ),
            2,
        )

    def test_reciprocal_rejects_disjunction_group_subject(self) -> None:
        bad = self.parser.parse("(zo Ana ze zo Ana) talatope ziruso.")
        self.assertIn("invalid_reciprocal_antecedent", self._codes(bad))
        good = self.parser.parse("(zo Ana za zo Ana) talatope ziruso.")
        result = self.checker.check(good)
        self.assertTrue(result.ok, _error_codes(result))
        roles = result.resolved_ast["sentences"][0]["event"]["roles"]
        self.assertEqual(
            roles["theme"]["resolution"],
            {"kind": "antecedent", "target": roles["experiencer"]["id"]},
        )

    def test_antecedent_target_rejects_clause_coordination_group(self) -> None:
        doc = self.parser.parse(
            "zo Ana kasatope ju lubiso za zo Ana talatope moluso."
        )
        group = doc["sentences"][0]
        self.assertEqual(group["node_type"], "group")
        extra = copy.deepcopy(
            self.parser.parse("zo Ana talatope taviso re{unresolved}.")["sentences"][0]
        )
        extra["id"] = "sExtra"
        extra["event"]["id"] = "eExtra"
        extra["event"]["roles"]["experiencer"]["id"] = "nExtra"
        extra["event"]["roles"]["theme"]["id"] = "rExtra"
        extra["event"]["roles"]["theme"]["resolution"] = {
            "kind": "antecedent",
            "target": group["id"],
        }
        doc["sentences"].append(extra)
        self.assertIn("invalid_antecedent_target", self._codes(doc))

    def test_kaveso_marked_explicit_checker_marker_in_resolved_ast(self) -> None:
        ast = self.parser.parse("si bo kaveso zo Ana kasatope.")
        input_before = copy.deepcopy(ast)
        result = self.checker.check(ast)
        self.assertTrue(result.ok, _error_codes(result))
        self.assertEqual(ast, input_before)
        ref = result.resolved_ast["sentences"][0]["event"]["roles"]["patient"]
        self.assertEqual(ref["resolution"], {"kind": "unresolved", "explicit": True})
        # Input retained its original unresolved resolution.
        self.assertEqual(
            input_before["sentences"][0]["event"]["roles"]["patient"]["resolution"],
            {"kind": "unresolved", "explicit": False},
        )
        # Re-checking resolved output is idempotent.
        again = self.checker.check(result.resolved_ast)
        self.assertTrue(again.ok)
        self.assertEqual(again.resolved_ast, result.resolved_ast)

    def test_time_anchor_kind_and_discourse_unit_targets(self) -> None:
        ast = self.parser.parse("zo Ana kasatope ju lubiso. zo Ana talatope ju moluso.")
        ast["sentences"][0]["event"]["roles"]["patient"] = {
            "node_type": "time", "id": "t1", "kind": "absolute", "value": "2026-01-01",
        }
        ast["sentences"][1]["event"]["roles"]["theme"] = {
            "node_type": "time", "id": "t2", "kind": "relative", "value": "next", "anchor": "t1",
        }
        self.assertTrue(self.checker.check(ast).ok)

        self_anchor = copy.deepcopy(ast)
        self_anchor["sentences"][1]["event"]["roles"]["theme"]["anchor"] = "t2"
        self.assertIn("invalid_time_anchor_kind", self._codes(self_anchor))

        name_anchor = copy.deepcopy(ast)
        name_anchor["sentences"][1]["event"]["roles"]["theme"]["anchor"] = "n1"
        self.assertIn("invalid_time_anchor_kind", self._codes(name_anchor))

        # Discourse relations require sentence ids, not embedded proposition ids.
        rel = copy.deepcopy(ast)
        inner_prop = {
            "node_type": "proposition",
            "id": "propIn",
            "clause_type": "assertion",
            "polarity": "affirmative",
            "modality": "unspec",
            "evidentiality": "unspec",
            "politeness": "unspec",
            "operator_scope": [],
            "event": {
                "node_type": "event",
                "id": "eIn",
                "predicate": {"root": "kasa", "derivations": []},
                "roles": {
                    "agent": copy.deepcopy(ast["sentences"][0]["event"]["roles"]["agent"]),
                    "patient": copy.deepcopy(ast["sentences"][1]["event"]["roles"]["theme"]),
                },
                "tense": "unspec",
                "aspect": "unspec",
            },
        }
        # Unique ids inside embedded proposition event.
        inner_prop["event"]["roles"]["agent"]["id"] = "nPropAg"
        inner_prop["event"]["roles"]["patient"]["id"] = "tPropPt"
        rel["sentences"][0]["event"]["roles"]["patient"] = inner_prop
        rel["discourse_relations"] = [
            {
                "node_type": "discourse_relation",
                "id": "dr1",
                "relation": "cause",
                "source": "propIn",
                "target": rel["sentences"][1]["id"],
            }
        ]
        self.assertIn("dangling_discourse_relation", self._codes(rel))

    def test_proposition_argument_vs_np_group_member(self) -> None:
        def make_prop() -> dict[str, Any]:
            return {
                "node_type": "proposition",
                "id": "propRole",
                "clause_type": "assertion",
                "polarity": "affirmative",
                "modality": "unspec",
                "evidentiality": "unspec",
                "politeness": "unspec",
                "operator_scope": [],
                "event": {
                    "node_type": "event",
                    "id": "ePropRole",
                    "predicate": {"root": "tala", "derivations": [], "gloss": "see"},
                    "roles": {
                        "experiencer": {
                            "node_type": "reference", "id": "refProp1",
                            "source": {"kind": "pronoun", "pronoun": "first"},
                            "number": "unspec", "clusivity": "unspec",
                            "resolution": {"kind": "deictic", "person": "first"},
                        },
                        "theme": {
                            "node_type": "name", "id": "nProp1",
                            "surface": "Ana", "original": "Ana", "script": "unspec",
                            "entity_type": "unspec", "gender": "unspec",
                        },
                    },
                    "tense": "unspec",
                    "aspect": "unspec",
                },
            }

        base = self.parser.parse("zo Ana palatope ju lubiso bu seluso.")
        base["sentences"][0]["event"]["roles"]["recipient"] = make_prop()
        result = self.checker.check(base)
        self.assertTrue(result.ok, _error_codes(result))

        # Same proposition inside an NP coordination group is rejected once
        # with a canonical group diagnostic (not duplicate codes).
        grouped = self.parser.parse("zo Ana palatope ju lubiso bu seluso.")
        extra_name = {
            "node_type": "name", "id": "nExtraX", "surface": "X", "original": "X",
            "script": "unspec", "entity_type": "unspec", "gender": "unspec",
        }
        grouped["sentences"][0]["event"]["roles"]["recipient"] = {
            "node_type": "group", "id": "gNp1", "operator": "conjunction",
            "members": [make_prop(), extra_name],
        }
        codes = self._codes(grouped)
        self.assertEqual(codes.count("invalid_np_group_member"), 1, codes)

    def test_cross_kind_tag_conflict_single_diagnostic(self) -> None:
        res = self.checker.check(
            self.parser.parse("zo Ana re{x} kasatope la{one} re{x}.")
        )
        self.assertFalse(res.ok)
        self.assertEqual([d.code for d in res.errors], ["tag_conflict"])

    def test_long_reference_chain_and_recursion_error_safety(self) -> None:
        template = self.parser.parse("zo Ana talatope taviso re{unresolved}.")
        sent_template = template["sentences"][0]
        sents = []
        n = 1200
        for i in range(n):
            s = copy.deepcopy(sent_template)
            s["id"] = f"s{i}"
            s["event"]["id"] = f"e{i}"
            s["event"]["roles"]["experiencer"]["id"] = f"n{i}"
            s["event"]["roles"]["theme"]["id"] = f"r{i}"
            s["event"]["roles"]["theme"]["resolution"] = {
                "kind": "antecedent",
                "target": f"r{i+1}" if i < n - 1 else "n0",
            }
            sents.append(s)
        doc = {
            "ast_version": "0.1",
            "lang_version": "0.1",
            "lexicon_version": "v0.1",
            "sentences": sents,
            "discourse_relations": [],
            "assumptions": [],
        }
        result = self.checker.check(doc)
        self.assertTrue(result.ok, _error_codes(result))
        self.assertIn("(assert ", export_smtlib(doc, check=False))
        self.assertIn("asserted(", export_prolog(doc, check=False))

        # Deeply nested groups return a CheckResult rather than raising RecursionError.
        ast = self.parser.parse("zo Ana kasatope ju lubiso.")
        leaf = copy.deepcopy(ast["sentences"][0]["event"]["roles"]["patient"])
        node: dict[str, Any] = leaf
        for i in range(200):
            extra = copy.deepcopy(leaf)
            extra["id"] = f"extra{i}"
            op = "conjunction" if i % 2 == 0 else "disjunction"
            node = {
                "node_type": "group",
                "id": f"grp{i}",
                "operator": op,
                "members": [node, extra],
            }
        ast["sentences"][0]["event"]["roles"]["patient"] = node
        checked = self.checker.check(ast)
        self.assertIsInstance(checked, CheckResult)
        for fn in (export_smtlib, export_prolog):
            for check_flag in (True, False):
                with self.subTest(fn=fn.__name__, check=check_flag):
                    with self.assertRaises((LogicError, SolverExportError)):
                        fn(ast, check=check_flag)

        # Cyclic Python dict object graphs also return a clean CheckResult.
        cyc: dict[str, Any] = {
            "node_type": "group", "id": "gCyc", "operator": "conjunction"
        }
        cyc["members"] = [cyc, cyc]
        cyc_result = self.checker.check(cyc)
        self.assertFalse(cyc_result.ok)
        self.assertEqual(cyc_result.errors[0].code, "ast_schema")


class SolverRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = Parser()

    def test_conjunction_with_non_assertion_keeps_asserted_members(self) -> None:
        ast = self.parser.parse(
            "zo Ana kasatope ju lubiso za su zo Ana talatope moluso."
        )
        smt = export_smtlib(ast)
        self.assertIn("(assert (pred_kasa ", smt)
        self.assertNotIn("(assert (pred_tala ", smt)

        pl = export_prolog(ast)
        asserted_lines = [line for line in pl.splitlines() if line.startswith("asserted(")]
        self.assertTrue(any("pred_kasa" in line for line in asserted_lines), asserted_lines)
        self.assertFalse(any("pred_tala" in line for line in asserted_lines), asserted_lines)

        # Multiple asserted members inside a conjunction with a question still combine.
        multi = self.parser.parse(
            "zo Ana kasatope ju lubiso za zo Ana talatope moluso za su zo Ana halatope moluso."
        )
        smt_multi = export_smtlib(multi)
        self.assertIn("(assert (and ", smt_multi)
        self.assertIn("pred_kasa", smt_multi)
        self.assertIn("pred_tala", smt_multi)
        self.assertNotIn("(assert (pred_hala ", smt_multi)

        # A conjunction member that is itself a non-asserted disjunction is
        # skipped without dropping the other asserted conjuncts.
        nested = self.parser.parse(
            "zo Ana kasatope ju lubiso za (zo Ana talatope moluso ze su zo Ana halatope moluso)."
        )
        smt_nested = export_smtlib(nested)
        self.assertIn("(assert (pred_kasa ", smt_nested)
        self.assertNotIn("(assert (pred_tala ", smt_nested)

        # Disjunctions containing non-assertions are skipped with a comment.
        disj = self.parser.parse("zo Ana kasatope ju lubiso ze su zo Ana talatope moluso.")
        smt_disj = export_smtlib(disj)
        self.assertNotIn("(assert ", smt_disj)
        self.assertIn("; skipped non-asserted sentence item", smt_disj)
        self.assertIn("; no asserted clauses exported", smt_disj)

    def test_header_comments_escape_newlines_and_control_chars(self) -> None:
        ast = self.parser.parse("zo Ana kasatope ju lubiso.")
        ast["lexicon_version"] = "v0.1\nnot_a_command; injected"
        smt = export_smtlib(ast, check=False)
        self.assertNotIn("\nnot_a_command", smt)
        self.assertIn("\\nnot_a_command", smt)

        pl = export_prolog(ast, check=False)
        self.assertNotIn("\nnot_a_command", pl)
        self.assertIn("\\nnot_a_command", pl)
        if z3_available():
            import z3

            z3.parse_smt2_string(smt)

    def test_extra_assertions_validation_and_emission(self) -> None:
        ast = self.parser.parse("po zo Ana kasatope ju lubiso.")
        smt = export_smtlib(ast, extra_assertions=["(not possible true)"])
        lines = smt.splitlines()
        idx_extra = lines.index("(assert (not possible true))")
        self.assertEqual(lines[idx_extra + 1], "(check-sat)")
        # Deterministic across calls.
        self.assertEqual(smt, export_smtlib(ast, extra_assertions=["(not possible true)"]))

        for bad in ("(= a b)", [""], ["   "], [123]):
            with self.subTest(bad=bad):
                with self.assertRaises(SolverExportError):
                    export_smtlib(ast, extra_assertions=bad)  # type: ignore[arg-type]
                with self.assertRaises(SolverExportError):
                    export_smtlib(ast, extra_assertions=bad, check=False)  # type: ignore[arg-type]

    def test_prolog_extra_clauses_validation_and_emission(self) -> None:
        ast = self.parser.parse("po zo Ana kasatope ju lubiso.")
        clause = "prove(necessary(F)) :- prove(F)."
        pl = export_prolog(ast, extra_clauses=[clause])
        lines = pl.splitlines()
        self.assertEqual(lines[-1], clause)
        self.assertTrue(lines[-2].startswith("asserted("))
        self.assertEqual(pl, export_prolog(ast, extra_clauses=[clause]))

        for bad in (clause, [""], ["   "], [123]):
            with self.subTest(bad=bad):
                with self.assertRaises(SolverExportError):
                    export_prolog(ast, extra_clauses=bad)  # type: ignore[arg-type]
                with self.assertRaises(SolverExportError):
                    export_prolog(ast, extra_clauses=bad, check=False)  # type: ignore[arg-type]

    def test_unspec_entities_not_forced_coreferential_in_smt(self) -> None:
        smt = export_smtlib(self.parser.parse("vesaso kasatope vesaso."))
        assert_lines = [line for line in smt.splitlines() if line.startswith("(assert ")]
        self.assertEqual(len(assert_lines), 1)
        self.assertRegex(
            assert_lines[0],
            r"\(assert \(pred_kasa (arg_unspec_entity_[0-9a-f]+) (arg_unspec_entity_[0-9a-f]+)\)\)",
        )
        match = assert_lines[0].split()
        first_arg = match[2]
        second_arg = match[3].rstrip(")")
        self.assertNotEqual(
            first_arg, second_arg, "distinct vesaso mentions got the same Arg constant"
        )
        self.assertIn('"unspec"', smt)

    def test_predicate_symbols_long_names_do_not_collide_by_truncation(self) -> None:
        from interlingua.solvers import _predicate_symbol

        base = _predicate_symbol({"predicate": {"root": "kasa", "derivations": []}})
        self.assertEqual(base, "pred_kasa")
        s1 = _predicate_symbol({"predicate": {"root": "a" * 40 + "x", "derivations": []}})
        s2 = _predicate_symbol({"predicate": {"root": "a" * 40 + "y", "derivations": []}})
        self.assertNotEqual(s1, s2)
        self.assertLessEqual(len(s1), 48)
        self.assertLessEqual(len(s2), 48)

    def test_solve_with_z3_extra_assertions_domain_rules(self) -> None:
        if not z3_available():
            self.skipTest("z3-solver optional dependency not installed")

        ast = self.parser.parse("po zo Ana kasatope ju lubiso.")
        base_smt = export_smtlib(ast)
        assert_line = next(
            line for line in base_smt.splitlines() if line.startswith("(assert ")
        )
        inner = assert_line[len("(assert "):-1]  # (necessary (pred_kasa ...))
        self.assertTrue(inner.startswith("(necessary "))
        atom = inner[len("(necessary "):-1]

        self.assertEqual(solve_with_z3(ast), "sat")
        # Uninterpreted 'necessary' alone does not constrain atom truth values.
        self.assertEqual(
            solve_with_z3(ast, extra_assertions=[f"(not {atom})"]), "sat"
        )
        # Supplying the domain's modal axiom-T instance for atom connects □P to P,
        # so □P plus (¬P) becomes unsat in Z3 (in the same symbol context).
        self.assertEqual(
            solve_with_z3(
                ast,
                extra_assertions=[
                    f"(=> (necessary {atom}) {atom})",
                    f"(not {atom})",
                ],
            ),
            "unsat",
        )
        # Invalid extra SMT-LIB surfaces as SolverExportError, not raw z3 errors.
        with self.assertRaises(SolverExportError):
            solve_with_z3(ast, extra_assertions=["(not-a-valid-fn bool )"], check=True)


if __name__ == "__main__":
    unittest.main()
