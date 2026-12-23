"""Tests for the Phase 3 bounded logic checker and solver exports."""

from __future__ import annotations

import copy
import json
import unittest
from typing import Any

from interlingua import (
    Lexicon,
    LogicChecker,
    LogicError,
    Parser,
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

        ast2 = self.parser.parse("zo Ana talatope taviso re{deictic}.")
        result2 = self.checker.check(ast2)
        self.assertTrue(result2.ok, _error_codes(result2))
        self.assertEqual(result2.resolved_ast, ast2)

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


if __name__ == "__main__":
    unittest.main()
