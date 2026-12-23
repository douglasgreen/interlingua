"""Phase 4 tests for the v1.0 core lexicon, registry, reports, and class-N syntax."""

from __future__ import annotations

import copy
import json
import unittest
from collections import Counter

from interlingua import (
    ASTValidationError,
    CompilationError,
    Lexicon,
    LexiconError,
    LogicChecker,
    MorphologyEngine,
    MorphologyError,
    ParseError,
    Parser,
    evaluate_tokenizers,
    lexicon_directory,
    load_lexicon_registry,
    summarize_tokenizer,
    validate_ast,
    validate_json_schema,
)
from interlingua.phonology import validate_root_form
from tests.support import DATA_DIR, ROOT

CORE_DIR = DATA_DIR / "lexicon" / "v1.0"
SAMPLE_DIR = DATA_DIR / "lexicon" / "v0.1"
SCHEMA_DIR = DATA_DIR / "lexicon" / "schema"
REPORTS_DIR = ROOT / "docs" / "reports" / "v1.0"
ROLE_ORDER = (
    "agent",
    "patient",
    "theme",
    "recipient",
    "experiencer",
    "instrument",
    "location",
    "time",
    "cause",
    "purpose",
    "comitative",
    "source",
    "goal",
    "manner",
)


def _levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        prev = cur
    return prev[-1]


class CoreLexiconDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lexicon = Lexicon.load_default()
        cls.engine = MorphologyEngine(cls.lexicon)
        cls.concepts_doc = json.loads(
            (CORE_DIR / "concepts.json").read_text(encoding="utf-8")
        )
        cls.concepts = cls.concepts_doc["concepts"]
        cls.roots_doc = json.loads(
            (CORE_DIR / "roots.json").read_text(encoding="utf-8")
        )

    def test_core_counts_and_default_loading(self) -> None:
        self.assertEqual(self.lexicon.version, "v1.0")
        self.assertEqual(self.lexicon.namespace, "core")
        counts = Counter(root.lexical_class for root in self.lexicon.roots.values() if root.is_content)
        self.assertEqual(counts, {"E": 270, "P": 240, "M": 120, "A": 20, "N": 50})
        self.assertEqual(len(self.lexicon.roots), 707)
        self.assertEqual(Lexicon.available_versions(), ("v0.1", "v1.0"))
        self.assertEqual(Lexicon.load_version("v0.1").version, "v0.1")
        with self.assertRaises(LexiconError):
            Lexicon.load_version("v9.9")
        with self.assertRaises(LexiconError):
            lexicon_directory("bad-version")

    def test_affix_and_particle_inventory_is_inherited(self) -> None:
        sample = Lexicon.load_version("v0.1")
        self.assertEqual(
            {form: (entry.category, entry.value) for form, entry in sample.particles.items()},
            {form: (entry.category, entry.value) for form, entry in self.lexicon.particles.items()},
        )
        self.assertEqual(
            [(a.form, a.category, a.value, a.operation, a.rules) for a in sample.affixes],
            [(a.form, a.category, a.value, a.operation, a.rules) for a in self.lexicon.affixes],
        )

    def test_all_roots_are_legal_unique_and_have_valid_examples(self) -> None:
        self.assertEqual(len(self.lexicon.roots), len(set(self.lexicon.roots)))
        closed = self.lexicon.suffix_forms | frozenset(self.lexicon.particles)
        for root in self.lexicon.roots.values():
            with self.subTest(root=root.form):
                validate_root_form(root.form, self.lexicon.suffix_forms)
                if root.is_content:
                    self.assertNotIn(root.form, closed)
                self.assertTrue(root.gloss)
                self.assertTrue(root.examples)
                for example in root.examples:
                    analysis = self.engine.analyze(example)
                    self.assertEqual(analysis.root.form, root.form)
                if root.lexical_class == "P":
                    self.assertIsNotNone(root.predicate_frame)

    def test_seed_forms_are_stable(self) -> None:
        expected = {
            "kasa": "write",
            "lubi": "book",
            "molu": "water",
            "nela": "good",
            "sala": "house",
            "tala": "see",
            "bela": "big",
            "hala": "say",
            "pala": "give",
            "viva": "quickly",
        }
        for form, gloss in expected.items():
            self.assertEqual(self.lexicon.root(form).gloss, gloss)
        self.assertEqual(self.lexicon.root("kasa").predicate_frame.role_rank, ("agent", "patient"))
        self.assertEqual(
            self.lexicon.root("pala").predicate_frame.role_rank,
            ("agent", "theme", "recipient", "instrument", "location", "manner"),
        )

    def test_predicate_frames_are_complete_and_canonical(self) -> None:
        markable = {
            "recipient", "experiencer", "instrument", "location", "time",
            "cause", "purpose", "comitative", "source", "goal", "manner",
        }
        for root in self.lexicon.roots.values():
            frame = root.predicate_frame
            if root.lexical_class != "P" or not root.is_content:
                continue
            with self.subTest(root=root.form):
                self.assertIsNotNone(frame)
                assert frame is not None
                self.assertIn(frame.subject_role, frame.roles)
                self.assertIn(frame.object_role, frame.roles)
                for role in frame.roles:
                    self.assertIn(role, ROLE_ORDER)
                    if role not in {frame.subject_role, frame.object_role}:
                        self.assertIn(role, markable)
                expected_rank = [frame.subject_role, frame.object_role] + [
                    role for role in ROLE_ORDER
                    if role in frame.roles and role not in {frame.subject_role, frame.object_role}
                ]
                self.assertEqual(list(frame.role_rank), expected_rank)

    def test_class_n_metadata(self) -> None:
        n_roots = [
            root for root in self.lexicon.roots.values()
            if root.lexical_class == "N"
        ]
        self.assertEqual(len(n_roots), 50)
        self.assertEqual(sum(1 for root in n_roots if root.numeric_value is not None), 31)
        self.assertEqual(sum(1 for root in n_roots if root.unit is not None), 15)
        self.assertEqual(
            sum(1 for root in n_roots if root.time_kind == "duration"), 7
        )
        self.assertEqual(sum(1 for root in n_roots if root.time_value is not None), 4)
        self.assertEqual(self.lexicon.root("wali").numeric_value, "1")
        self.assertEqual(self.lexicon.root("dimete").unit, "m")
        self.assertEqual(self.lexicon.root("rugu").time_kind, "duration")
        self.assertEqual(self.lexicon.root("pute").time_value, "now")
        for root in n_roots:
            with self.subTest(root=root.form):
                word = self.engine.generate(root.form)
                self.assertEqual(word, root.form + "ko")
                self.assertEqual(self.engine.analyze(word).word_class, "N")
                with self.assertRaises(MorphologyError):
                    self.engine.analyze(word + "ni")
                with self.assertRaises(MorphologyError):
                    self.engine.generate(root.form, derivations=["action"])

    def test_class_n_metadata_validation(self) -> None:
        affixes = json.loads((SAMPLE_DIR / "affixes.json").read_text(encoding="utf-8"))["affixes"]
        particles = json.loads((SAMPLE_DIR / "particles.json").read_text(encoding="utf-8"))["particles"]
        roots = json.loads((SAMPLE_DIR / "roots.json").read_text(encoding="utf-8"))["roots"]

        def build(extra: dict) -> Lexicon:
            return Lexicon.from_records(
                version="v0.1", namespace="sample",
                affix_records=affixes, particle_records=particles,
                root_records=[*roots, extra],
            )

        base = {"form": "saka", "lexical_class": "N", "kind": "content", "gloss": "bad"}
        bad_records = [
            {**base, "numeric_value": "01"},
            {**base, "numeric_value": "1", "unit": "m"},
            {**base, "unit": "not a unit"},
            {**base, "unit": "m", "time_kind": "relative"},
            {**base, "time_kind": "duration"},
            {**base, "time_kind": "relative"},
            {**base, "time_kind": "absolute", "time_value": "today", "unit": "m"},
            {**base, "time_value": "now"},
            {"form": "puka", "lexical_class": "E", "kind": "content", "gloss": "bad", "numeric_value": "1"},
        ]
        for record in bad_records:
            with self.subTest(record=record):
                with self.assertRaises(LexiconError):
                    build(copy.deepcopy(record))

    def test_concept_inventory_and_form_invariants(self) -> None:
        self.assertEqual(self.concepts_doc["lexicon_version"], "v1.0")
        self.assertEqual(self.concepts_doc["namespace"], "core")
        self.assertEqual(len(self.concepts), 700)
        self.assertEqual(
            Counter(rec["lexical_class"] for rec in self.concepts),
            {"E": 270, "P": 240, "M": 120, "A": 20, "N": 50},
        )
        self.assertEqual(len({rec["id"] for rec in self.concepts}), 700)
        self.assertEqual(len({rec["gloss"] for rec in self.concepts}), 700)
        mapped = sum(1 for rec in self.concepts if "concepticon_id" in rec)
        self.assertGreaterEqual(mapped, 550)
        by_gloss = {rec["gloss"]: rec for rec in self.concepts}
        for root in self.lexicon.roots.values():
            if root.is_content:
                rec = by_gloss[root.gloss]
                self.assertEqual(rec["form"], root.form)
                self.assertEqual(rec["lexical_class"], root.lexical_class)
                self.assertEqual(rec["frequency_rank"] > 0, True)

        # Separation groups meet minimum edit distance 3; non-seed roots are
        # globally at least edit distance 2 apart.
        groups: dict[str, list[str]] = {}
        for rec in self.concepts:
            for group in rec.get("separation_groups", []):
                groups.setdefault(group, []).append(rec["gloss"])
        for group, glosses in groups.items():
            with self.subTest(group=group):
                forms = [by_gloss[gloss]["form"] for gloss in glosses]
                for i, form_a in enumerate(forms):
                    for form_b in forms[i + 1 :]:
                        self.assertGreaterEqual(_levenshtein(form_a, form_b), 3)
        non_seed = [rec for rec in self.concepts if "seed_form" not in rec]
        for i, rec_a in enumerate(non_seed):
            for rec_b in non_seed[i + 1 :]:
                if _levenshtein(rec_a["form"], rec_b["form"]) < 2:
                    self.fail(f"non-seed near collision: {rec_a['form']} vs {rec_b['form']}")

    def test_namespace_registry(self) -> None:
        registry = load_lexicon_registry()
        self.assertEqual(registry["registry_version"], "1.0")
        self.assertIn("extended", registry["reserved_namespaces"])
        entries = {entry["namespace"]: entry for entry in registry["namespaces"]}
        self.assertEqual(set(entries), {"sample", "core"})
        self.assertEqual(entries["sample"]["status"], "frozen")
        self.assertEqual(entries["core"]["status"], "active")
        self.assertEqual(entries["sample"]["lexicon_versions"], ["v0.1"])
        self.assertEqual(entries["core"]["lexicon_versions"], ["v1.0"])
        import hashlib

        for entry in entries.values():
            path = DATA_DIR / "lexicon" / entry["roots_file"]
            self.assertTrue(path.is_file())
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(entry["root_count"], len(document["roots"]))
            self.assertEqual(
                entry["content_root_count"],
                sum(1 for root in document["roots"] if root["kind"] == "content"),
            )
            self.assertEqual(
                entry["roots_sha256"], hashlib.sha256(path.read_bytes()).hexdigest()
            )
        self.assertGreaterEqual(len(registry["rules"]), 4)

    def test_schema_validation_for_core_lexicon(self) -> None:
        for name in ("affixes", "particles", "roots"):
            schema = json.loads(
                (SCHEMA_DIR / f"{name}.schema.json").read_text(encoding="utf-8")
            )
            doc = json.loads((CORE_DIR / f"{name}.json").read_text(encoding="utf-8"))
            validate_json_schema(doc, schema)
        # Invalid class-N metadata is also rejected by JSON Schema.
        roots_schema = json.loads(
            (SCHEMA_DIR / "roots.schema.json").read_text(encoding="utf-8")
        )
        bad_doc = copy.deepcopy(self.roots_doc)
        bad_doc["roots"].append(
            {
                "form": "saka",
                "lexical_class": "N",
                "kind": "content",
                "gloss": "bad",
                "numeric_value": "01",
            }
        )
        with self.assertRaises(ASTValidationError):
            validate_json_schema(bad_doc, roots_schema)


class CoreLexiconReportTests(unittest.TestCase):
    def test_reports_exist_and_match_core_lexicon(self) -> None:
        expected = {
            "word-lengths.json",
            "edit-distance.json",
            "concepts.json",
            "derived-vocabulary.json",
            "tokenizers.json",
            "coverage.json",
        }
        for name in expected:
            self.assertTrue((REPORTS_DIR / name).is_file(), name)
        lengths = json.loads((REPORTS_DIR / "word-lengths.json").read_text())
        self.assertEqual(lengths["lexicon_version"], "v1.0")
        self.assertEqual(lengths["content_root_count"], 700)
        self.assertEqual(sum(lengths["root_syllable_counts"].values()), 707)
        self.assertLessEqual(lengths["base_word_max_syllables"], 8)
        self.assertLessEqual(lengths["base_word_min_syllables"], 2)

        distances = json.loads((REPORTS_DIR / "edit-distance.json").read_text())
        self.assertEqual(distances["group_violations_below_3"], [])
        self.assertEqual(distances["global_min_non_seed_levenshtein"], 2)
        self.assertTrue(
            all(
                pair["frozen_seed_pair"]
                for pair in distances["near_collision_pairs_distance_le_1"]
            )
        )

        concepts_report = json.loads((REPORTS_DIR / "concepts.json").read_text())
        self.assertEqual(concepts_report["concept_count"], 700)
        self.assertGreaterEqual(concepts_report["concepticon_mapped_rate"], 0.75)
        self.assertEqual(
            concepts_report["class_n_breakdown"],
            {"numbers": 31, "units": 8, "time_duration_units": 7, "time_words": 4},
        )

        derived = json.loads((REPORTS_DIR / "derived-vocabulary.json").read_text())
        self.assertGreater(derived["total_labeled_derived_forms_depth_le_2"], 10000)
        self.assertGreater(derived["single_step_round_trip_checked"], 3000)

        tokenizers = json.loads((REPORTS_DIR / "tokenizers.json").read_text())
        self.assertEqual(tokenizers["source_mode"], "target-tokenizer-json")
        self.assertEqual(set(tokenizers["tokenizer_metadata"]), {"qwen3.5-4b", "gemma-4-e4b"})
        for name in ("qwen3.5-4b", "gemma-4-e4b"):
            summary = tokenizers["root_forms"]["tokenizers"][name]
            self.assertEqual(summary["word_count"], 700)
            self.assertLess(summary["mean_tokens"], 2.1)
            self.assertGreater(summary["single_token_words"], 0)

        coverage = json.loads((REPORTS_DIR / "coverage.json").read_text())
        self.assertEqual(coverage["unmatched"], [])
        self.assertEqual(coverage["coverage_rate"], 1.0)

    def test_offline_tokenizer_helpers(self) -> None:
        def tokenizer(text: str) -> list[str]:
            return text.split("-")

        self.assertEqual(
            summarize_tokenizer("dash", tokenizer, ["a", "a-b", "a-b-c"]).total_tokens,
            6,
        )
        summary = summarize_tokenizer("int", lambda text: len(text), ["ab", "abc"])
        self.assertEqual(summary.mean_tokens, 2.5)
        report = evaluate_tokenizers(["a", "ab"], {"int": lambda text: len(text)})
        self.assertEqual(report["word_count"], 2)
        self.assertEqual(report["tokenizers"]["int"]["total_tokens"], 3)
        with self.assertRaises(TypeError):
            summarize_tokenizer("bad", lambda text: True, ["a"])


class NumberUnitSyntaxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lexicon = Lexicon.load_default()
        cls.parser = Parser()
        cls.checker = LogicChecker()
        cls.by_gloss = {
            root.gloss: root.form
            for root in cls.lexicon.roots.values()
            if root.is_content
        }

    def _word(self, gloss: str) -> str:
        root = self.by_gloss[gloss]
        entry = self.lexicon.root(root)
        return root + {
            "E": "so", "P": "to", "M": "lo", "A": "ro", "N": "ko"
        }[entry.lexical_class]

    def test_quantity_and_time_compilation(self) -> None:
        one = self._word("one")
        meter = self._word("meter")
        two = self._word("two")
        hour = self._word("hour")
        now = self._word("now")
        today = self._word("today")

        cases = [
            (
                f"zo Ana palatope {one}.",
                {"node_type": "quantity", "kind": "exact", "value": "1", "unit": "unspec"},
            ),
            (
                f"zo Ana palatope {one} {meter}.",
                {"node_type": "quantity", "kind": "exact", "value": "1", "unit": "m"},
            ),
            (
                f"zo Ana palatope {two} {hour}.",
                {"node_type": "time", "kind": "duration", "value": "2", "unit": "h"},
            ),
            (
                f"zo Ana palatope {now}.",
                {"node_type": "time", "kind": "relative", "value": "now"},
            ),
            (
                f"zo Ana palatope {today}.",
                {"node_type": "time", "kind": "absolute", "value": "today"},
            ),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                ast = self.parser.parse(text)
                validate_ast(ast)
                actual = ast["sentences"][0]["event"]["roles"]["theme"]
                for key, value in expected.items():
                    self.assertEqual(actual[key], value)
                self.assertTrue(self.checker.check(ast).ok)

    def test_time_role_with_marked_phrase(self) -> None:
        go = self._word("go")
        now = self._word("now")
        ast = self.parser.parse(f"zo Ana {go} ve {now}.")
        validate_ast(ast)
        time_node = ast["sentences"][0]["event"]["roles"]["time"]
        self.assertEqual(time_node["node_type"], "time")
        self.assertEqual(time_node["value"], "now")
        result = self.checker.check(ast)
        self.assertTrue(result.ok, [d.message for d in result.errors])

    def test_invalid_n_phrases_rejected(self) -> None:
        one = self._word("one")
        two = self._word("two")
        meter = self._word("meter")
        bad_phrases = [
            f"{one} {two}",
            f"{meter} {one}",
            f"{one} {meter} {two}",
            f"ja {one}",
            f"{one} re{{quantity-1}}",
        ]
        for phrase in bad_phrases:
            with self.subTest(phrase=phrase):
                with self.assertRaises((ParseError, CompilationError)):
                    self.parser.parse(f"zo Ana palatope {phrase}.")

    def test_class_n_word_without_metadata_rejected_semantically(self) -> None:
        affixes = json.loads((SAMPLE_DIR / "affixes.json").read_text(encoding="utf-8"))["affixes"]
        particles = json.loads((SAMPLE_DIR / "particles.json").read_text(encoding="utf-8"))["particles"]
        roots = json.loads((SAMPLE_DIR / "roots.json").read_text(encoding="utf-8"))["roots"]
        roots.append(
            {
                "form": "saka",
                "lexical_class": "N",
                "kind": "content",
                "gloss": "metadata-free number",
            }
        )
        lexicon = Lexicon.from_records(
            version="v0.1", namespace="sample",
            affix_records=affixes, particle_records=particles, root_records=roots,
        )
        parser = Parser(lexicon=lexicon)
        self.assertEqual(MorphologyEngine(lexicon).analyze("sakako").word_class, "N")
        with self.assertRaises(CompilationError):
            parser.parse("zo Ana palatope sakako.")

    def test_class_n_is_a_bare_argument_head(self) -> None:
        one = self._word("one")
        good = self._word("good")
        # A class-N phrase may occupy a role slot directly.
        ast = self.parser.parse(f"zo Ana kasatope {one}.")
        self.assertEqual(
            ast["sentences"][0]["event"]["roles"]["patient"]["node_type"],
            "quantity",
        )
        # It cannot take class-M modifiers or sit in the manner adjunct slot.
        with self.assertRaises((ParseError, CompilationError)):
            self.parser.parse(f"zo Ana palatope {good} {one}.")
        with self.assertRaises(ParseError):
            self.parser.parse(f"zo Ana palatope {one} zi {one}.")


if __name__ == "__main__":
    unittest.main()
