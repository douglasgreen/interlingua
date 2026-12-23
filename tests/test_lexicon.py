"""Tests for versioned lexicon data, schema, and loader validation."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from interlingua import Lexicon, LexiconError, MorphologyEngine
from tests.support import DATA_DIR

LEXICON_DIR = DATA_DIR / "lexicon" / "v0.1"
SCHEMA_DIR = DATA_DIR / "lexicon" / "schema"


class DefaultLexiconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lexicon = Lexicon.load_default()
        cls.engine = MorphologyEngine(cls.lexicon)

    def test_metadata_and_counts(self) -> None:
        self.assertEqual(self.lexicon.version, "v1.0")
        self.assertEqual(self.lexicon.namespace, "core")
        self.assertEqual(len(self.lexicon.affixes), 28)
        self.assertEqual(len(self.lexicon.particles), 45)
        self.assertEqual(len(self.lexicon.roots), 707)
        self.assertEqual(
            sum(1 for root in self.lexicon.roots.values() if root.is_content), 700
        )
        self.assertEqual(
            sum(1 for root in self.lexicon.roots.values() if root.is_grammatical), 7
        )

    def test_frozen_sample_lexicon_still_loads(self) -> None:
        sample = Lexicon.load_version("v0.1")
        self.assertEqual(sample.version, "v0.1")
        self.assertEqual(sample.namespace, "sample")
        self.assertEqual(len(sample.roots), 17)
        self.assertTrue(sample.root("kasa").is_content)

    def test_normative_affix_inventory(self) -> None:
        expected_word_classes = {"so": "E", "to": "P", "lo": "M", "ro": "A", "ko": "N"}
        self.assertEqual(
            {a.form: a.word_class for a in self.lexicon.word_class_by_suffix.values()},
            expected_word_classes,
        )
        self.assertEqual(
            {a.form: a.value for a in self.lexicon.number_by_suffix.values()},
            {"na": "singular", "ni": "plural", "nu": "unspec"},
        )
        self.assertEqual(
            {a.form: a.value for a in self.lexicon.tense_by_suffix.values()},
            {"pa": "past", "pe": "present", "pi": "future", "pu": "unspec"},
        )
        self.assertEqual(
            {a.form: a.value for a in self.lexicon.aspect_by_suffix.values()},
            {
                "ma": "perfective",
                "me": "imperfective",
                "mi": "habitual",
                "mu": "unspec",
            },
        )
        expected_derivations = {
            "action": "da",
            "actor": "de",
            "result": "di",
            "instrument": "do",
            "place": "du",
            "collective": "fa",
            "opposite": "fe",
            "diminutive": "fi",
            "augmentative": "fo",
            "resemblance": "fu",
            "quality": "ga",
            "member": "ge",
        }
        self.assertEqual(
            {
                op: entry.form
                for op, entry in self.lexicon.derivation_by_operation.items()
            },
            expected_derivations,
        )
        expected_rules = {
            "action": {("P", "E")},
            "actor": {("P", "E")},
            "result": {("P", "E")},
            "instrument": {("P", "E")},
            "place": {("P", "E")},
            "collective": {("E", "E")},
            "opposite": {("M", "M"), ("P", "P")},
            "diminutive": {("E", "E"), ("M", "M")},
            "augmentative": {("E", "E"), ("M", "M")},
            "resemblance": {("E", "M")},
            "quality": {("M", "E")},
            "member": {("E", "E")},
        }
        for operation, expected in expected_rules.items():
            with self.subTest(operation=operation):
                self.assertEqual(
                    set(self.lexicon.derivation_by_operation[operation].rules),
                    expected,
                )

    def test_normative_particle_inventory(self) -> None:
        expected_forms = {
            # clause type, negation, modality, evidentiality, politeness
            "su", "si", "se",
            "ne",
            "mo", "po", "no",
            "he", "hi", "ho", "ha",
            "ya", "ye", "yo", "yu",
            # role markers and topic/focus
            "be", "bo", "bu", "ba", "bi", "va", "ve", "vi", "vo", "vu",
            "wa", "we", "zi",
            "ta", "te",
            # NP prefixes
            "ra", "ri", "ru",
            "ja", "ju", "ji",
            "ka", "ki", "ku",
            "li", "lu", "le",
            # connectives and name marker
            "za", "ze",
            "zo",
        }
        self.assertEqual(set(self.lexicon.particles), expected_forms)
        self.assertTrue(self.lexicon.particle("zo").category == "name_marker")
        self.assertTrue(
            set(self.lexicon.particles).isdisjoint(self.lexicon.suffix_forms)
        )

    def test_reserved_roots_are_grammatical_entities(self) -> None:
        expected = {
            "mira": "miraso",
            "selu": "seluso",
            "tavi": "taviso",
            "zalu": "zaluso",
            "ziru": "ziruso",
            "kave": "kaveso",
            "vesa": "vesaso",
        }
        for root_form, word in expected.items():
            with self.subTest(root=root_form):
                root = self.lexicon.root(root_form)
                self.assertEqual(root.kind, "grammatical")
                self.assertEqual(root.lexical_class, "E")
                analysis = self.engine.analyze(word)
                self.assertEqual(analysis.root.form, root_form)
                self.assertEqual(analysis.word_class, "E")

    def test_sample_root_examples_are_valid(self) -> None:
        for root in self.lexicon.roots.values():
            for example in root.examples:
                with self.subTest(root=root.form, example=example):
                    analysis = self.engine.analyze(example)
                    self.assertEqual(analysis.root.form, root.form)

    def test_predicate_frames(self) -> None:
        kasa = self.lexicon.root("kasa")
        self.assertIsNotNone(kasa.predicate_frame)
        assert kasa.predicate_frame is not None
        self.assertEqual(kasa.predicate_frame.subject_role, "agent")
        self.assertEqual(kasa.predicate_frame.object_role, "patient")
        self.assertEqual(kasa.predicate_frame.roles["agent"], "required")
        self.assertEqual(kasa.predicate_frame.role_rank, ("agent", "patient"))

    def test_schema_files_are_valid_json(self) -> None:
        for name in ("affixes.schema.json", "particles.schema.json", "roots.schema.json"):
            with self.subTest(schema=name):
                path = SCHEMA_DIR / name
                data = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(
                    data["$schema"],
                    "https://json-schema.org/draft/2020-12/schema",
                )
                self.assertIn("$id", data)
                self.assertEqual(data["type"], "object")


class LexiconValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.affixes_doc = json.loads(
            (LEXICON_DIR / "affixes.json").read_text(encoding="utf-8")
        )
        self.particles_doc = json.loads(
            (LEXICON_DIR / "particles.json").read_text(encoding="utf-8")
        )
        self.roots_doc = json.loads(
            (LEXICON_DIR / "roots.json").read_text(encoding="utf-8")
        )

    def _lexicon(self, affixes=None, particles=None, roots=None) -> Lexicon:
        return Lexicon.from_records(
            version="v0.1",
            namespace="sample",
            affix_records=affixes if affixes is not None else self.affixes_doc["affixes"],
            particle_records=particles
            if particles is not None
            else self.particles_doc["particles"],
            root_records=roots if roots is not None else self.roots_doc["roots"],
        )

    def test_duplicate_affix_form_rejected(self) -> None:
        affixes = copy.deepcopy(self.affixes_doc["affixes"])
        duplicate = copy.deepcopy(affixes[0])
        duplicate["word_class"] = "P"
        affixes.append(duplicate)
        with self.assertRaises(LexiconError):
            self._lexicon(affixes=affixes)

    def test_missing_affix_slot_rejected(self) -> None:
        affixes = copy.deepcopy(self.affixes_doc["affixes"])
        affixes = [a for a in affixes if a["form"] != "ge"]
        with self.assertRaises(LexiconError):
            self._lexicon(affixes=affixes)

    def test_particle_suffix_collision_rejected(self) -> None:
        particles = copy.deepcopy(self.particles_doc["particles"])
        particles.append(
            {"form": "so", "category": "role", "value": "x", "meaning": "collision"}
        )
        with self.assertRaises(LexiconError):
            self._lexicon(particles=particles)

    def test_duplicate_particle_rejected(self) -> None:
        particles = copy.deepcopy(self.particles_doc["particles"])
        particles.append(copy.deepcopy(particles[0]))
        with self.assertRaises(LexiconError):
            self._lexicon(particles=particles)

    def test_unknown_particle_category_rejected(self) -> None:
        particles = copy.deepcopy(self.particles_doc["particles"])
        particles[0]["category"] = "mood"
        with self.assertRaises(LexiconError):
            self._lexicon(particles=particles)

    def test_bad_suffix_syllable_rejected(self) -> None:
        affixes = copy.deepcopy(self.affixes_doc["affixes"])
        affixes[0]["form"] = "sh"
        with self.assertRaises(LexiconError):
            self._lexicon(affixes=affixes)

    def test_duplicate_root_rejected(self) -> None:
        roots = copy.deepcopy(self.roots_doc["roots"])
        roots.append(copy.deepcopy(roots[0]))
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

    def test_root_ending_in_bound_suffix_rejected(self) -> None:
        roots = copy.deepcopy(self.roots_doc["roots"])
        roots.append(
            {
                "form": "lubiso",
                "lexical_class": "E",
                "kind": "content",
                "gloss": "bad root ending in suffix",
            }
        )
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

    def test_four_syllable_root_rejected(self) -> None:
        roots = copy.deepcopy(self.roots_doc["roots"])
        roots.append(
            {
                "form": "kasalubi",
                "lexical_class": "E",
                "kind": "content",
                "gloss": "too long",
            }
        )
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

    def test_grammatical_root_must_be_class_e(self) -> None:
        roots = copy.deepcopy(self.roots_doc["roots"])
        roots[-1]["lexical_class"] = "M"
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

    def test_invalid_derivation_rule_rejected(self) -> None:
        affixes = copy.deepcopy(self.affixes_doc["affixes"])
        for affix in affixes:
            if affix.get("operation") == "action":
                affix["rules"] = [{"from": "Q", "to": "E"}]
        with self.assertRaises(LexiconError):
            self._lexicon(affixes=affixes)

    def test_unknown_root_field_rejected(self) -> None:
        roots = copy.deepcopy(self.roots_doc["roots"])
        roots[0]["extra"] = "nope"
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

    def test_invalid_predicate_frame_rejected(self) -> None:
        roots = copy.deepcopy(self.roots_doc["roots"])
        roots[0]["predicate_frame"]["roles"] = {"agent": "required"}
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

    def test_predicate_frame_only_on_predicate_content_root(self) -> None:
        roots = copy.deepcopy(self.roots_doc["roots"])
        roots[1]["predicate_frame"] = {
            "subject_role": "agent",
            "object_role": "patient",
            "roles": {"agent": "required", "patient": "required"},
            "role_rank": ["agent", "patient"],
        }
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

    def test_version_mismatch_between_files_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            root_doc = copy.deepcopy(self.roots_doc)
            root_doc["lexicon_version"] = "v0.2"
            (directory / "affixes.json").write_text(
                json.dumps(self.affixes_doc), encoding="utf-8"
            )
            (directory / "particles.json").write_text(
                json.dumps(self.particles_doc), encoding="utf-8"
            )
            (directory / "roots.json").write_text(
                json.dumps(root_doc), encoding="utf-8"
            )
            with self.assertRaises(LexiconError):
                Lexicon.load(directory)

    def test_missing_file_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(LexiconError):
                Lexicon.load(tmp)

    def test_custom_three_syllable_root_and_maximum_word(self) -> None:
        roots = copy.deepcopy(self.roots_doc["roots"])
        roots.append(
            {
                "form": "paluka",
                "lexical_class": "P",
                "kind": "content",
                "gloss": "sample three-syllable root",
            }
        )
        lexicon = self._lexicon(roots=roots)
        engine = MorphologyEngine(lexicon)
        word = engine.generate(
            "paluka",
            derivations=["opposite", "opposite"],
            tense="present",
            aspect="imperfective",
        )
        self.assertEqual(word, "palukafefetopeme")
        analysis = engine.analyze(word)
        self.assertEqual(analysis.root.form, "paluka")
        self.assertEqual(len(analysis.derivations), 2)
        self.assertEqual(len(word), 16)


class LexiconRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lexicon = Lexicon.load_default()
        self.affixes_doc = json.loads(
            (LEXICON_DIR / "affixes.json").read_text(encoding="utf-8")
        )
        self.particles_doc = json.loads(
            (LEXICON_DIR / "particles.json").read_text(encoding="utf-8")
        )
        self.roots_doc = json.loads(
            (LEXICON_DIR / "roots.json").read_text(encoding="utf-8")
        )

    def _lexicon(self, affixes=None, particles=None, roots=None) -> Lexicon:
        return Lexicon.from_records(
            version="v0.1",
            namespace="sample",
            affix_records=affixes if affixes is not None else copy.deepcopy(self.affixes_doc["affixes"]),
            particle_records=particles if particles is not None else copy.deepcopy(self.particles_doc["particles"]),
            root_records=roots if roots is not None else copy.deepcopy(self.roots_doc["roots"]),
        )

    def test_particle_values_and_slots_validated(self) -> None:
        # Changing a particle to an invalid value for its category is rejected.
        particles = copy.deepcopy(self.particles_doc["particles"])
        for p in particles:
            if p["form"] == "ru":
                p["value"] = "mood"
        with self.assertRaises(LexiconError):
            self._lexicon(particles=particles)

        # bu value cannot be an arbitrary ROLE_NAME that has no role particle ('agent').
        particles = copy.deepcopy(self.particles_doc["particles"])
        for p in particles:
            if p["form"] == "bu":
                p["value"] = "agent"
        with self.assertRaises(LexiconError):
            self._lexicon(particles=particles)

        # Duplicate value in one category (ru -> universal, colliding with ri) rejected.
        particles = copy.deepcopy(self.particles_doc["particles"])
        for p in particles:
            if p["form"] == "ru":
                p["value"] = "universal"
        with self.assertRaises(LexiconError):
            self._lexicon(particles=particles)

        # Single-field corruption of be -> object breaks completeness of subject slot.
        particles = copy.deepcopy(self.particles_doc["particles"])
        for p in particles:
            if p["form"] == "be":
                p["value"] = "object"
        with self.assertRaises(LexiconError):
            self._lexicon(particles=particles)

        # Removing name marker zo or negation ne is rejected by completeness checks.
        for missing in ("zo", "ne"):
            with self.subTest(missing=missing):
                particles = [
                    p for p in self.particles_doc["particles"] if p["form"] != missing
                ]
                with self.assertRaises(LexiconError):
                    self._lexicon(particles=particles)

    def test_reserved_grammatical_roots_closed_and_consistent(self) -> None:
        # Non-reserved root marked grammatical is rejected (parser cannot compile it).
        roots = copy.deepcopy(self.roots_doc["roots"])
        roots.append(
            {
                "form": "paluka",
                "lexical_class": "E",
                "kind": "grammatical",
                "gloss": "not a reserved root",
            }
        )
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

        # Reserved root marked content is rejected (would allow mirafiso derivation).
        roots = copy.deepcopy(self.roots_doc["roots"])
        for r in roots:
            if r["form"] == "mira":
                r["kind"] = "content"
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

    def test_role_rank_must_follow_canonical_scope_order(self) -> None:
        for bad_rank in (
            ["agent", "theme", "location", "recipient", "instrument", "manner"],
            ["manner", "location", "instrument", "recipient", "theme", "agent"],
        ):
            with self.subTest(rank=bad_rank):
                roots = copy.deepcopy(self.roots_doc["roots"])
                for r in roots:
                    if r["form"] == "pala":
                        r["predicate_frame"]["role_rank"] = bad_rank
                with self.assertRaises(LexiconError):
                    self._lexicon(roots=roots)

    def test_malformed_json_types_raise_lexicon_error_not_type_error(self) -> None:
        affix_cases = [
            lambda a: a[0].__setitem__("category", []),
            lambda a: next(x for x in a if x["category"] == "word_class").__setitem__("word_class", []),
            lambda a: next(x for x in a if x["category"] == "tense").__setitem__("value", {}),
            lambda a: next(x for x in a if x["category"] == "derivation").__setitem__("operation", []),
            lambda a: next(x for x in a if x["category"] == "derivation").__setitem__("rules", [{"from": [], "to": "E"}]),
        ]
        for mut in affix_cases:
            aff = copy.deepcopy(self.affixes_doc["affixes"])
            mut(aff)
            with self.subTest(kind="affix", mut=mut):
                with self.assertRaises(LexiconError):
                    self._lexicon(affixes=aff)

        part_cases = [
            lambda p: p[0].__setitem__("category", []),
            lambda p: p[0].__setitem__("value", []),
            lambda p: p[0].__setitem__("form", {}),
        ]
        for mut in part_cases:
            par = copy.deepcopy(self.particles_doc["particles"])
            mut(par)
            with self.subTest(kind="particle", mut=mut):
                with self.assertRaises(LexiconError):
                    self._lexicon(particles=par)

        root_cases = [
            lambda r: r[0].__setitem__("lexical_class", []),
            lambda r: r[0].__setitem__("kind", {}),
            lambda r: r[0]["predicate_frame"].__setitem__("subject_role", []),
            lambda r: r[0]["predicate_frame"].__setitem__("object_role", {}),
            lambda r: r[0]["predicate_frame"]["roles"].__setitem__("agent", []),
            lambda r: r[0]["predicate_frame"].__setitem__("role_rank", [[]]),
        ]
        for mut in root_cases:
            roo = copy.deepcopy(self.roots_doc["roots"])
            mut(roo)
            with self.subTest(kind="root", mut=mut):
                with self.assertRaises(LexiconError):
                    self._lexicon(roots=roo)

        # Non-string dict key in a record.
        with self.assertRaises(LexiconError):
            self._lexicon(roots=[{**self.roots_doc["roots"][0], 1: "x"}])  # type: ignore[dict-item]

    def test_version_and_namespace_fullmatch_and_from_files_types(self) -> None:
        for bad_version in ("v0.1\n", "version-1", 1):
            with self.assertRaises(LexiconError):
                Lexicon.from_records(
                    version=bad_version,  # type: ignore[arg-type]
                    namespace="sample",
                    affix_records=self.affixes_doc["affixes"],
                    particle_records=self.particles_doc["particles"],
                    root_records=self.roots_doc["roots"],
                )
        with self.assertRaises(LexiconError):
            self._lexicon_with_namespace("sample\n")

        for bad_field in ("lexicon_version", "missing_lexicon_version"):
            with tempfile.TemporaryDirectory() as tmp:
                d = Path(tmp)
                (d / "affixes.json").write_text(
                    json.dumps(self.affixes_doc), encoding="utf-8"
                )
                (d / "particles.json").write_text(
                    json.dumps(self.particles_doc), encoding="utf-8"
                )
                bad_roots = copy.deepcopy(self.roots_doc)
                if bad_field == "lexicon_version":
                    bad_roots["lexicon_version"] = []
                else:
                    del bad_roots["lexicon_version"]
                (d / "roots.json").write_text(json.dumps(bad_roots), encoding="utf-8")
                with self.assertRaises(LexiconError):
                    Lexicon.load(d)

    def _lexicon_with_namespace(self, namespace: str) -> Lexicon:
        return Lexicon.from_records(
            version="v0.1",
            namespace=namespace,
            affix_records=self.affixes_doc["affixes"],
            particle_records=self.particles_doc["particles"],
            root_records=self.roots_doc["roots"],
        )

    def test_normative_affix_and_particle_inventory_matches_spec_v0_1(self) -> None:
        # These maps are normative for spec v0.1 (data/lexicon/README.md). A
        # deliberate or accidental reassignment of a suffix/particle form must
        # fail loudly even if the loader's internal consistency checks pass.
        expected_particles = {
            "su": ("clause_type", "polar_question"),
            "si": ("clause_type", "content_question"),
            "se": ("clause_type", "command"),
            "ne": ("negation", "negative"),
            "mo": ("modality", "possible"),
            "po": ("modality", "necessary"),
            "no": ("modality", "unspec"),
            "he": ("evidentiality", "witnessed"),
            "hi": ("evidentiality", "hearsay"),
            "ho": ("evidentiality", "inferred"),
            "ha": ("evidentiality", "unspec"),
            "ya": ("politeness", "informal"),
            "ye": ("politeness", "formal"),
            "yo": ("politeness", "honorific"),
            "yu": ("politeness", "unspec"),
            "be": ("role", "subject"),
            "bo": ("role", "object"),
            "bu": ("role", "recipient"),
            "ba": ("role", "experiencer"),
            "bi": ("role", "instrument"),
            "va": ("role", "location"),
            "ve": ("role", "time"),
            "vi": ("role", "cause"),
            "vo": ("role", "purpose"),
            "vu": ("role", "comitative"),
            "wa": ("role", "source"),
            "we": ("role", "goal"),
            "zi": ("role", "manner"),
            "ta": ("topic_focus", "topic"),
            "te": ("topic_focus", "focus"),
            "ra": ("quantifier", "existential"),
            "ri": ("quantifier", "universal"),
            "ru": ("quantifier", "unspec"),
            "ja": ("definiteness", "definite"),
            "ju": ("definiteness", "indefinite"),
            "ji": ("definiteness", "unspec"),
            "ka": ("countability", "count"),
            "ki": ("countability", "mass"),
            "ku": ("countability", "unspec"),
            "li": ("clusivity", "inclusive"),
            "lu": ("clusivity", "exclusive"),
            "le": ("clusivity", "unspec"),
            "za": ("connective", "conjunction"),
            "ze": ("connective", "disjunction"),
            "zo": ("name_marker", "name"),
        }
        actual_particles = {
            p.form: (p.category, p.value) for p in self.lexicon.particles.values()
        }
        self.assertEqual(actual_particles, expected_particles)

        expected_affixes = {
            "so": ("word_class", "E"),
            "to": ("word_class", "P"),
            "lo": ("word_class", "M"),
            "ro": ("word_class", "A"),
            "ko": ("word_class", "N"),
            "na": ("number", "singular"),
            "ni": ("number", "plural"),
            "nu": ("number", "unspec"),
            "pa": ("tense", "past"),
            "pe": ("tense", "present"),
            "pi": ("tense", "future"),
            "pu": ("tense", "unspec"),
            "ma": ("aspect", "perfective"),
            "me": ("aspect", "imperfective"),
            "mi": ("aspect", "habitual"),
            "mu": ("aspect", "unspec"),
            "da": ("derivation", "action", (("P", "E"),)),
            "de": ("derivation", "actor", (("P", "E"),)),
            "di": ("derivation", "result", (("P", "E"),)),
            "do": ("derivation", "instrument", (("P", "E"),)),
            "du": ("derivation", "place", (("P", "E"),)),
            "fa": ("derivation", "collective", (("E", "E"),)),
            "fe": ("derivation", "opposite", (("M", "M"), ("P", "P"))),
            "fi": ("derivation", "diminutive", (("E", "E"), ("M", "M"))),
            "fo": ("derivation", "augmentative", (("E", "E"), ("M", "M"))),
            "fu": ("derivation", "resemblance", (("E", "M"),)),
            "ga": ("derivation", "quality", (("M", "E"),)),
            "ge": ("derivation", "member", (("E", "E"),)),
        }
        actual_affixes = {}
        for affix in self.lexicon.affixes:
            if affix.category == "word_class":
                key = ("word_class", affix.word_class)
            elif affix.category == "derivation":
                key = ("derivation", affix.operation, affix.rules)
            else:
                key = (affix.category, affix.value)
            actual_affixes[affix.form] = key
        self.assertEqual(actual_affixes, expected_affixes)

    def test_reserved_grammatical_roots_are_all_required(self) -> None:
        roots = [
            r for r in copy.deepcopy(self.roots_doc["roots"]) if r["form"] != "mira"
        ]
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

    def test_predicate_frame_roles_must_be_surface_realizable(self) -> None:
        # 'theme' has no dedicated role particle, so it cannot appear as an
        # additional non-core role in a v0.1 frame.
        roots = copy.deepcopy(self.roots_doc["roots"])
        for root in roots:
            if root["form"] == "pala":
                root["predicate_frame"] = {
                    "subject_role": "agent",
                    "object_role": "patient",
                    "roles": {
                        "agent": "required",
                        "patient": "required",
                        "theme": "optional",
                    },
                    "role_rank": ["agent", "patient", "theme"],
                }
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

        # Oblique 'agent' is likewise not markable if it is not a core role.
        roots = copy.deepcopy(self.roots_doc["roots"])
        for root in roots:
            if root["form"] == "pala":
                root["predicate_frame"] = {
                    "subject_role": "experiencer",
                    "object_role": "theme",
                    "roles": {
                        "experiencer": "required",
                        "theme": "required",
                        "agent": "optional",
                    },
                    "role_rank": ["experiencer", "theme", "agent"],
                }
        with self.assertRaises(LexiconError):
            self._lexicon(roots=roots)

        # Roles with dedicated particles (recipient, manner) remain allowed.
        roots = copy.deepcopy(self.roots_doc["roots"])
        for root in roots:
            if root["form"] == "pala":
                root["predicate_frame"] = {
                    "subject_role": "agent",
                    "object_role": "theme",
                    "roles": {
                        "agent": "required",
                        "theme": "required",
                        "recipient": "optional",
                        "manner": "optional",
                    },
                    "role_rank": ["agent", "theme", "recipient", "manner"],
                }
        lexicon = self._lexicon(roots=roots)
        self.assertIn("pala", lexicon.roots)

    def test_direct_constructor_validates_and_normalizes_entries(self) -> None:
        from interlingua import AffixEntry, ParticleEntry

        affixes = list(self.lexicon.affixes)
        particles = list(self.lexicon.particles.values())
        roots = list(self.lexicon.roots.values())

        bad_affixes = [
            AffixEntry(form="so", category="word_class", meaning="m", word_class=None)
            if a.form == "so" else a
            for a in affixes
        ]
        with self.assertRaises(LexiconError):
            Lexicon(version="v0.1", namespace="sample", roots=roots, affixes=bad_affixes, particles=particles)

        bad_rules = [
            AffixEntry(
                form=a.form, category="derivation", meaning=a.meaning,
                operation=a.operation,
                rules=(("P", "E"), ("P", "P")),
            ) if a.category == "derivation" and a.form == "da" else a
            for a in affixes
        ]
        with self.assertRaises(LexiconError):
            Lexicon(version="v0.1", namespace="sample", roots=roots, affixes=bad_rules, particles=particles)

        bad_particles = [
            ParticleEntry(form=p.form, category=p.category, value="bogus", meaning=p.meaning)
            if p.form == "mo" else p
            for p in particles
        ]
        with self.assertRaises(LexiconError):
            Lexicon(version="v0.1", namespace="sample", roots=roots, affixes=affixes, particles=bad_particles)

        # Valid direct construction normalizes predicate frame roles to read-only mapping.
        lex = Lexicon(
            version="v0.1", namespace="sample", roots=roots, affixes=affixes, particles=particles
        )
        frame = lex.roots["kasa"].predicate_frame
        self.assertIsNotNone(frame)
        assert frame is not None
        with self.assertRaises(TypeError):
            frame.roles["agent"] = "optional"  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
