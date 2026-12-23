"""Optional parity tests against an external Draft 2020-12 validator.

These tests run when the optional ``jsonschema`` package is installed (for
example via ``pip install -e '.[dev]'`` in CI). They cross-check the bundled
stdlib-only validator in :mod:`interlingua.ast` against the reference
implementation on the shipped schemas and deterministic AST/lexicon mutations.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import random
import unittest
from typing import Any, Callable

from interlingua import Parser, load_ast_schema, validate_json_schema
from interlingua.errors import ASTValidationError
from tests.support import DATA_DIR

HAS_JSONSCHEMA = importlib.util.find_spec("jsonschema") is not None


def _ours_accepts(value: Any, schema: dict[str, Any]) -> bool:
    try:
        validate_json_schema(value, schema)
    except ASTValidationError:
        return False
    return True


@unittest.skipUnless(
    HAS_JSONSCHEMA, "jsonschema optional dev dependency is not installed"
)
class JSONSchemaParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from jsonschema import Draft202012Validator

        cls.Draft202012Validator = Draft202012Validator
        cls.parser = Parser()
        cls.ast_schema = load_ast_schema()
        Draft202012Validator.check_schema(cls.ast_schema)
        cls.ast_validator = Draft202012Validator(cls.ast_schema)
        cls.lexicon_schemas: dict[str, dict[str, Any]] = {}
        cls.lexicon_docs: dict[str, dict[str, Any]] = {}
        for name in ("affixes", "particles", "roots"):
            schema = json.loads(
                (
                    DATA_DIR / "lexicon" / "schema" / f"{name}.schema.json"
                ).read_text(encoding="utf-8")
            )
            doc = json.loads(
                (
                    DATA_DIR / "lexicon" / "v0.1" / f"{name}.json"
                ).read_text(encoding="utf-8")
            )
            Draft202012Validator.check_schema(schema)
            cls.lexicon_schemas[name] = schema
            cls.lexicon_docs[name] = doc

    def _assert_same(
        self, value: Any, schema: dict[str, Any], *, label: str
    ) -> None:
        ours = _ours_accepts(value, schema)
        theirs = self.Draft202012Validator(schema).is_valid(value)
        self.assertEqual(ours, theirs, f"validator disagreement on {label}: {value!r}")

    def _ast_mutations(self) -> list[Callable[[dict[str, Any]], None]]:
        def sentence(ast: dict[str, Any]) -> dict[str, Any]:
            return ast["sentences"][0]

        def event(ast: dict[str, Any]) -> dict[str, Any]:
            return sentence(ast)["event"]

        def roles(ast: dict[str, Any]) -> dict[str, Any]:
            return event(ast)["roles"]

        def agent(ast: dict[str, Any]) -> dict[str, Any]:
            return roles(ast)["agent"]

        def patient(ast: dict[str, Any]) -> dict[str, Any]:
            return roles(ast)["patient"]

        mutations: list[Callable[[dict[str, Any]], None]] = [
            lambda a: a.pop("ast_version"),
            lambda a: a.__setitem__("ast_version", "0.3"),
            lambda a: a.__setitem__("lang_version", 1),
            lambda a: a.__setitem__("lexicon_version", ""),
            lambda a: a.__setitem__("document_id", None),
            lambda a: a.__setitem__("extra", True),
            lambda a: a.__setitem__("sentences", {}),
            lambda a: a["sentences"].append({"node_type": "sentence"}),
            lambda a: a["discourse_relations"].append(
                {
                    "node_type": "discourse_relation",
                    "id": "dr",
                    "relation": "bogus",
                    "source": "s1",
                    "target": "s1",
                }
            ),
            lambda a: a["assumptions"].append(
                {"id": "a1", "text": "", "scope": ["s1"]}
            ),
            lambda a: sentence(a).pop("id"),
            lambda a: sentence(a).__setitem__("id", "1bad"),
            lambda a: sentence(a).__setitem__("clause_type", "question"),
            lambda a: sentence(a).__setitem__("polarity", "positive"),
            lambda a: sentence(a).__setitem__("modality", "maybe"),
            lambda a: sentence(a).__setitem__("operator_scope", ["negation", "negation"]),
            lambda a: sentence(a).__setitem__("operator_scope", ["negation", "modality", "x"]),
            lambda a: sentence(a).__setitem__("operator_scope", ["other"]),
            lambda a: sentence(a).__setitem__("extra", 1),
            lambda a: event(a).pop("tense"),
            lambda a: event(a).__setitem__("aspect", None),
            lambda a: event(a)["predicate"].__setitem__("root", "Kasa"),
            lambda a: event(a)["predicate"].__setitem__("root", "a"),
            lambda a: event(a)["predicate"].__setitem__(
                "derivations", ["action", "actor", "result"]
            ),
            lambda a: event(a)["predicate"].__setitem__("derivations", ["bogus"]),
            lambda a: event(a)["predicate"].__setitem__("gloss", ""),
            lambda a: event(a)["roles"].__setitem__("bogus", patient(a)),
            lambda a: event(a)["roles"].__setitem__("agent", "not-a-node"),
            lambda a: agent(a).__setitem__("extra", True),
            lambda a: agent(a).__setitem__("tag", "Bad"),
            lambda a: patient(a).__setitem__("modifiers", {}),
            lambda a: patient(a)["head"].pop("derivations"),
            lambda a: patient(a)["features"].pop("gender"),
            lambda a: patient(a)["features"].__setitem__("gender", "unknown"),
            lambda a: patient(a)["features"].__setitem__("extra", "unspec"),
            lambda a: agent(a)["head"].__setitem__("root", "not-a-root"),
            lambda a: a["sentences"].append(
                {
                    "node_type": "name",
                    "id": "nX",
                    "surface": "X",
                    "original": "X",
                    "script": "unspec",
                    "entity_type": "unspec",
                    "gender": "unspec",
                }
            ),
            lambda a: a["sentences"][0]["event"]["roles"].__setitem__(
                "agent",
                {
                    "node_type": "name",
                    "id": "nX",
                    "surface": "X",
                    "original": "X",
                    "script": "latn",
                    "entity_type": "unspec",
                    "gender": "unspec",
                },
            ),
            lambda a: a["sentences"][0]["event"]["roles"].__setitem__(
                "agent",
                {
                    "node_type": "name",
                    "id": "nX",
                    "surface": "X",
                    "original": "X",
                    "script": "Latn",
                    "entity_type": "place",
                    "gender": "unspec",
                    "transliteration": {"scheme": "iso9", "source": "bogus"},
                },
            ),
            lambda a: a["sentences"][0]["event"]["roles"].__setitem__(
                "agent",
                {
                    "node_type": "literal",
                    "id": "litX",
                    "text": "x",
                    "language": "eng",
                },
            ),
            lambda a: a["sentences"][0]["event"]["roles"].__setitem__(
                "agent",
                {
                    "node_type": "reference",
                    "id": "refX",
                    "source": {"kind": "pronoun", "pronoun": "bogus"},
                    "number": "unspec",
                    "clusivity": "unspec",
                    "resolution": {"kind": "unresolved", "explicit": False},
                },
            ),
            lambda a: a["sentences"][0]["event"]["roles"].__setitem__(
                "agent",
                {
                    "node_type": "reference",
                    "id": "refX",
                    "source": {"kind": "pronoun", "pronoun": "first"},
                    "number": "unspec",
                    "clusivity": "unspec",
                    "resolution": {"kind": "deictic", "person": "third"},
                },
            ),
            lambda a: a["sentences"][0]["event"]["roles"].__setitem__(
                "agent",
                {
                    "node_type": "time",
                    "id": "tX",
                    "kind": "unspec",
                    "value": "x",
                    "unit": "",
                },
            ),
            lambda a: a["sentences"][0]["event"]["roles"].__setitem__(
                "agent",
                {
                    "node_type": "quantity",
                    "id": "qX",
                    "kind": "exact",
                    "value": "3",
                    "upper": 4,
                    "unit": "unspec",
                },
            ),
            lambda a: a["sentences"][0]["event"]["roles"].__setitem__(
                "agent",
                {
                    "node_type": "unspec",
                    "id": "uX",
                    "category": "bogus",
                },
            ),
            lambda a: a["sentences"][0]["event"]["roles"].__setitem__(
                "agent",
                {
                    "node_type": "group",
                    "id": "gX",
                    "operator": "conjunction",
                    "members": [
                        {
                            "node_type": "name",
                            "id": "nY",
                            "surface": "Y",
                            "original": "Y",
                            "script": "unspec",
                            "entity_type": "unspec",
                            "gender": "unspec",
                        }
                    ],
                },
            ),
            lambda a: a["sentences"].__setitem__(
                0,
                {
                    "node_type": "group",
                    "id": "gTop",
                    "operator": "xor",
                    "members": [sentence(a), sentence(a)],
                },
            ),
        ]
        return mutations

    def test_ast_schema_parity_on_mutations(self) -> None:
        base = self.parser.parse("zo Ana kasatope ju lubiso.")
        base = copy.deepcopy(base)
        mutations = self._ast_mutations()
        for index, mutate in enumerate(mutations):
            value = copy.deepcopy(base)
            try:
                mutate(value)
            except (KeyError, TypeError, IndexError, AttributeError):
                continue
            with self.subTest(case="single", index=index):
                self._assert_same(value, self.ast_schema, label=f"mutation {index}")

        rng = random.Random(20261223)
        for index in range(250):
            value = copy.deepcopy(base)
            applied: list[int] = []
            for _ in range(rng.randint(2, 4)):
                choice = rng.randrange(len(mutations))
                candidate = copy.deepcopy(value)
                try:
                    mutations[choice](candidate)
                except (KeyError, TypeError, IndexError, AttributeError):
                    continue
                value = candidate
                applied.append(choice)
            with self.subTest(case="random", index=index, applied=applied):
                self._assert_same(value, self.ast_schema, label=f"random {index}")

    def test_pattern_trailing_newline_intentional_ecma_difference(self) -> None:
        base = copy.deepcopy(self.parser.parse("zo Ana kasatope ju lubiso."))
        base["sentences"][0]["id"] = "s1\n"
        # Our validator follows ECMA-262 non-multiline $ semantics strictly.
        self.assertFalse(_ours_accepts(base, self.ast_schema))

    def test_core_lexicon_schema_parity(self) -> None:
        for name in ("affixes", "particles", "roots"):
            schema = self.lexicon_schemas[name]
            doc = json.loads(
                (DATA_DIR / "lexicon" / "v1.0" / f"{name}.json").read_text(
                    encoding="utf-8"
                )
            )
            with self.subTest(name=name):
                self._assert_same(copy.deepcopy(doc), schema, label=f"v1.0 {name}")
                self.assertTrue(
                    self.Draft202012Validator(schema).is_valid(doc),
                    f"shipped v1.0 {name}.json must pass the reference validator",
                )

    def test_lexicon_schema_parity(self) -> None:
        for name, schema in self.lexicon_schemas.items():
            doc = self.lexicon_docs[name]
            self._assert_same(copy.deepcopy(doc), schema, label=name)
            self.assertTrue(
                self.Draft202012Validator(schema).is_valid(doc),
                f"shipped {name}.json must pass the reference validator",
            )

        particle_schema = self.lexicon_schemas["particles"]
        particle_doc = copy.deepcopy(self.lexicon_docs["particles"])
        for particle in particle_doc["particles"][:20]:
            original_value = particle["value"]
            for bad_value in ("mood", "", "universal" if original_value == "existential" else "bogus"):
                mutated = copy.deepcopy(self.lexicon_docs["particles"])
                for item in mutated["particles"]:
                    if item["form"] == particle["form"]:
                        item["value"] = bad_value
                self._assert_same(
                    mutated,
                    particle_schema,
                    label=f"particle {particle['form']} -> {bad_value!r}",
                )
            removed = copy.deepcopy(self.lexicon_docs["particles"])
            removed["particles"] = [
                item for item in removed["particles"] if item["form"] != particle["form"]
            ]
            self._assert_same(
                removed, particle_schema, label=f"particle removed {particle['form']}"
            )

        rng = random.Random(7)
        for name in ("affixes", "roots"):
            schema = self.lexicon_schemas[name]
            doc = self.lexicon_docs[name]
            list_key = name
            for index in range(100):
                mutated = copy.deepcopy(doc)
                items = mutated[list_key]
                record = rng.choice(items)
                operation = rng.randrange(4)
                if operation == 0:
                    record.pop(rng.choice(list(record)), None)
                elif operation == 1:
                    record["extra"] = rng.choice([None, 1, "x", []])
                elif operation == 2 and len(record) > 1:
                    key = rng.choice(list(record))
                    record[key] = rng.choice([None, 1, [], {}, "bogus"])
                else:
                    items.append(copy.deepcopy(record))
                with self.subTest(schema=name, index=index):
                    self._assert_same(
                        mutated, schema, label=f"{name} mutation {index}"
                    )


if __name__ == "__main__":
    unittest.main()
