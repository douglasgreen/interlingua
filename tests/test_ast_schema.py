"""Tests for the JSON Schema validator subset and packaged resource paths."""

from __future__ import annotations

import json
import unittest

from interlingua import (
    AST_SCHEMA_PATH,
    GRAMMAR_PATH,
    Lexicon,
    LogicChecker,
    Parser,
    load_ast_schema,
    validate_ast,
    validate_json_schema,
)
from interlingua.errors import ASTValidationError
from interlingua.lexicon import DEFAULT_LEXICON_DIR
from tests.support import DATA_DIR


class ASTSchemaValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = Parser()
        cls.schema = load_ast_schema()

    def _base_ast(self) -> dict:
        return self.parser.parse("zo Ana kasatope ju lubiso.")

    def test_packaged_and_repo_resource_paths_resolve(self) -> None:
        self.assertTrue(GRAMMAR_PATH.is_file(), GRAMMAR_PATH)
        self.assertTrue(AST_SCHEMA_PATH.is_file(), AST_SCHEMA_PATH)
        self.assertTrue(DEFAULT_LEXICON_DIR.is_dir(), DEFAULT_LEXICON_DIR)
        self.assertTrue((DEFAULT_LEXICON_DIR / "affixes.json").is_file())
        self.assertTrue((DEFAULT_LEXICON_DIR / "particles.json").is_file())
        self.assertTrue((DEFAULT_LEXICON_DIR / "roots.json").is_file())
        # Default lexicon loads from the resolved directory.
        self.assertEqual(Lexicon.load_default().version, "v1.0")

    def test_trailing_newline_rejected_on_patterned_strings(self) -> None:
        for mutate in (
            lambda a: a["sentences"][0].__setitem__("id", "s1\n"),
            lambda a: a["sentences"][0]["event"]["roles"]["agent"].__setitem__(
                "tag", "ana\n"
            ),
            lambda a: a["sentences"][0]["event"]["predicate"].__setitem__(
                "root", "kasa\n"
            ),
            lambda a: a["sentences"][0]["event"]["roles"]["agent"].__setitem__(
                "script", "Latn\n"
            ),
        ):
            ast = self._base_ast()
            mutate(ast)
            with self.assertRaises(ASTValidationError):
                validate_ast(ast)
            result = LogicChecker().check(ast)
            self.assertFalse(result.ok)
            self.assertEqual(result.errors[0].code, "ast_schema")

        # 'original' is free text (minLength 1 only) and may end with whitespace.
        ast = self._base_ast()
        ast["sentences"][0]["event"]["roles"]["agent"]["original"] = "Ana\n"
        validate_ast(ast)

    def test_pattern_ecma_end_anchor_and_literals(self) -> None:
        schema = {"pattern": "^[a-z]+$"}
        with self.assertRaises(ASTValidationError):
            validate_ast("abc\n", schema=schema)
        validate_ast("abc", schema=schema)
        # Unanchored pattern still matches substrings.
        validate_ast("xabcy", schema={"pattern": "abc"})
        # Escaped \$ and $ inside character classes are literal dollars.
        validate_ast("abc$", schema={"pattern": r"^abc\$"})
        with self.assertRaises(ASTValidationError):
            validate_ast("abc", schema={"pattern": r"^abc\$"})
        validate_ast("a$b", schema={"pattern": r"^[a$b]+$"})

    def test_bool_and_number_distinct_for_const_enum_unique(self) -> None:
        with self.assertRaises(ASTValidationError):
            validate_ast(True, schema={"const": 1})
        with self.assertRaises(ASTValidationError):
            validate_ast(1, schema={"const": True})
        validate_ast(1.0, schema={"const": 1})
        with self.assertRaises(ASTValidationError):
            validate_ast(True, schema={"enum": [1, 2]})
        with self.assertRaises(ASTValidationError):
            validate_ast(1, schema={"enum": [True]})
        validate_ast([1, True], schema={"type": "array", "uniqueItems": True})
        with self.assertRaises(ASTValidationError):
            validate_ast([1, 1.0], schema={"type": "array", "uniqueItems": True})
        validate_ast(
            [{"a": True}, {"a": 1}],
            schema={"type": "array", "uniqueItems": True},
        )
        with self.assertRaises(ASTValidationError):
            validate_ast(
                [{"a": True}, {"a": True}],
                schema={"type": "array", "uniqueItems": True},
            )

    def test_combinators_and_ref_apply_alongside_siblings(self) -> None:
        schema = {
            "$defs": {"s": {"type": "string"}},
            "properties": {
                "x": {"$ref": "#/$defs/s", "minLength": 3},
            },
        }
        with self.assertRaises(ASTValidationError):
            validate_ast({"x": "ab"}, schema=schema)
        validate_ast({"x": "abc"}, schema=schema)

        for kw in ("oneOf", "anyOf", "allOf"):
            with self.subTest(keyword=kw):
                with self.assertRaises(ASTValidationError):
                    validate_ast("a", schema={kw: [{"type": "string"}], "minLength": 3})
                validate_ast("abc", schema={kw: [{"type": "string"}], "minLength": 3})

    def test_properties_pattern_properties_and_required(self) -> None:
        schema = {
            "type": "object",
            "properties": {"a": {"type": "string"}},
            "patternProperties": {"^a": {"minLength": 3}},
            "required": ["a"],
            "additionalProperties": False,
        }
        with self.assertRaises(ASTValidationError):
            validate_ast({"a": "x"}, schema=schema)
        with self.assertRaises(ASTValidationError):
            validate_ast({"a": "abc", "b": "x"}, schema=schema)
        validate_ast({"a": "abc"}, schema=schema)
        # required applies even when properties is absent from schema.
        with self.assertRaises(ASTValidationError):
            validate_ast({}, schema={"type": "object", "required": ["a"]})

    def test_integer_type_semantics(self) -> None:
        validate_ast(1, schema={"type": "integer"})
        validate_ast(1.0, schema={"type": "integer"})
        with self.assertRaises(ASTValidationError):
            validate_ast(1.5, schema={"type": "integer"})
        with self.assertRaises(ASTValidationError):
            validate_ast(True, schema={"type": "integer"})

    def test_group_member_proposition_schema_overlap_fixed(self) -> None:
        base = self._base_ast()
        s1 = base["sentences"][0]
        s2 = self.parser.parse("zo Ana talatope ju lubiso.")["sentences"][0]
        prop_event = s2["event"]
        prop_event["id"] = "e_prop"
        prop_event["roles"]["theme"]["id"] = "e_theme"
        prop_event["roles"]["experiencer"]["id"] = "e_exp"
        prop = {
            "node_type": "proposition",
            "id": "p1",
            "clause_type": "assertion",
            "polarity": "affirmative",
            "modality": "unspec",
            "evidentiality": "unspec",
            "politeness": "unspec",
            "operator_scope": [],
            "event": prop_event,
        }
        base["sentences"][0] = {
            "node_type": "group",
            "id": "g1",
            "operator": "conjunction",
            "members": [s1, prop],
        }
        validate_ast(base)
        result = LogicChecker().check(base)
        self.assertTrue(result.ok, [d.message for d in result.errors])


class LexiconJSONSchemaTests(unittest.TestCase):
    def test_shipped_lexicon_files_validate_against_schemas(self) -> None:
        schema_dir = DATA_DIR / "lexicon" / "schema"
        data_dir = DATA_DIR / "lexicon" / "v0.1"
        for name in ("affixes", "particles", "roots"):
            with self.subTest(name=name):
                schema = json.loads(
                    (schema_dir / f"{name}.schema.json").read_text(encoding="utf-8")
                )
                doc = json.loads(
                    (data_dir / f"{name}.json").read_text(encoding="utf-8")
                )
                validate_json_schema(doc, schema)

    def test_particle_schema_rejects_invalid_category_values(self) -> None:
        schema = json.loads(
            (DATA_DIR / "lexicon" / "schema" / "particles.schema.json").read_text(
                encoding="utf-8"
            )
        )
        doc = json.loads(
            (DATA_DIR / "lexicon" / "v0.1" / "particles.json").read_text(
                encoding="utf-8"
            )
        )
        mutated = json.loads(json.dumps(doc))
        for particle in mutated["particles"]:
            if particle["form"] == "ru":
                particle["value"] = "universal"  # quantifier value, valid string, wrong value
        # "universal" IS a valid quantifier value, so schema passes; "mood" fails.
        validate_json_schema(mutated, schema)
        for particle in mutated["particles"]:
            if particle["form"] == "ru":
                particle["value"] = "mood"
        with self.assertRaises(ASTValidationError):
            validate_json_schema(mutated, schema)


if __name__ == "__main__":
    unittest.main()
