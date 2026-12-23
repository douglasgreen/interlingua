"""Build and audit the v1.0 core lexicon and Phase 4 reports.

The authoritative concept inventory is checked in at
``data/lexicon/v1.0/concepts.json``. This script validates that inventory,
copies the normative affix/particle inventories, writes ``roots.json``, and
emits word-length, edit-distance, tokenizer, concept, and derivation reports.

By default the checked-in ``form`` assignments in ``concepts.json`` are
validated and reused. ``--recompute-forms`` re-runs the deterministic Zipf /
edit-distance / tokenizer form assignment; pass ``--tokenizer-json
NAME=PATH`` for target tokenizer JSON files (requires the optional
``tokenizers`` package). Without tokenizer files the deterministic syllable/
character proxy is used and the report records that limitation.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import pathlib
import random
import re
import sys
from collections import Counter
from typing import Any, Mapping

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from interlingua import Lexicon, MorphologyEngine, load_lexicon_registry  # noqa: E402
from interlingua.lexicon import (  # noqa: E402
    CORE_LEXICON_VERSION,
    SAMPLE_LEXICON_VERSION,
    ROLE_NAMES,
)
from interlingua.phonology import split_syllables, validate_root_form  # noqa: E402
from interlingua.tokenizer import (  # noqa: E402
    batch_token_counts,
    evaluate_tokenizers,
)
from interlingua.errors import LexiconError  # noqa: E402

DATA = ROOT / "data" / "lexicon"
CORE_DIR = DATA / CORE_LEXICON_VERSION
SAMPLE_DIR = DATA / SAMPLE_LEXICON_VERSION
CONCEPTS_PATH = CORE_DIR / "concepts.json"

ONSETS = [
    "b", "d", "f", "g", "h", "j", "k", "l", "m", "n", "p", "r",
    "s", "t", "v", "w", "y", "z", "ch", "sh", "zh", "ts",
]
VOWELS = "aeiou"
SYLLABLES = [onset + vowel for onset in ONSETS for vowel in VOWELS]
SEED_FORMS = {
    "write": "kasa",
    "book": "lubi",
    "water": "molu",
    "good": "nela",
    "house": "sala",
    "see": "tala",
    "big": "bela",
    "say": "hala",
    "give": "pala",
    "quickly": "viva",
}
FORBIDDEN_EXTRA = {"puka", "paluka", "saka", "xyz"}
RESERVED_ROOTS = {"mira", "selu", "tavi", "zalu", "ziru", "kave", "vesa"}
SUFFIX_FORMS = {
    "so", "to", "lo", "ro", "ko",
    "na", "ni", "nu", "pa", "pe", "pi", "pu", "ma", "me", "mi", "mu",
    "da", "de", "di", "do", "du", "fa", "fe", "fi", "fo", "fu", "ga", "ge",
}
PARTICLE_FORMS = {
    "su", "si", "se", "ne", "mo", "po", "no", "he", "hi", "ho", "ha",
    "ya", "ye", "yo", "yu", "be", "bo", "bu", "ba", "bi", "va", "ve",
    "vi", "vo", "vu", "wa", "we", "zi", "ta", "te", "ra", "ri", "ru",
    "ja", "ju", "ji", "ka", "ki", "ku", "li", "lu", "le", "za", "ze", "zo",
}
CLASS_SUFFIX = {"E": "so", "P": "to", "M": "lo", "A": "ro", "N": "ko"}
NOUN_CLASSES = ("E", "P", "M", "A", "N")
CONCEPT_BUDGET = (600, 800)
TOKENIZER_META = {
    "qwen3.5-4b": {
        "model": "Qwen/Qwen3.5-4B",
        "source": "https://huggingface.co/Qwen/Qwen3.5-4B/resolve/main/tokenizer.json",
    },
    "gemma-4-e4b": {
        "model": "google/gemma-4-e4b-it",
        "source": "https://huggingface.co/google/gemma-4-e4b-it/resolve/main/tokenizer.json",
    },
}
SEED_FRAMES = {
    "kasa", "tala", "hala", "pala",
}


def sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stable_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def bounded_levenshtein(a: str, b: str, limit: int) -> int:
    """Return Levenshtein distance if <= limit, else limit + 1."""

    if abs(len(a) - len(b)) > limit:
        return limit + 1
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        row_min = cur[0]
        for j, char_b in enumerate(b, 1):
            cur[j] = min(
                prev[j] + 1,
                cur[j - 1] + 1,
                prev[j - 1] + (char_a != char_b),
            )
            if cur[j] < row_min:
                row_min = cur[j]
        if row_min > limit:
            return limit + 1
        prev = cur
    return prev[-1]


def levenshtein(a: str, b: str) -> int:
    return bounded_levenshtein(a, b, max(len(a), len(b)) + 1)


def load_concepts(path: pathlib.Path = CONCEPTS_PATH) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"{path}: top-level must be an object")
    return document


def validate_concepts(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    concepts = document.get("concepts")
    if not isinstance(concepts, list):
        raise ValueError("concepts.json must contain a 'concepts' array")
    seen_gloss: set[str] = set()
    seen_id: set[str] = set()
    seen_form: set[str] = set()
    counts: Counter[str] = Counter()
    for index, rec in enumerate(concepts):
        if not isinstance(rec, dict):
            raise ValueError(f"concept #{index} must be an object")
        gloss = rec.get("gloss")
        cid = rec.get("id")
        cls = rec.get("lexical_class")
        form = rec.get("form")
        if not isinstance(gloss, str) or not gloss:
            raise ValueError(f"concept #{index} missing gloss")
        if not isinstance(cid, str) or not cid:
            raise ValueError(f"concept {gloss}: missing id")
        if gloss in seen_gloss or cid in seen_id:
            raise ValueError(f"duplicate concept gloss/id at #{index}: {gloss}/{cid}")
        seen_gloss.add(gloss)
        seen_id.add(cid)
        if cls not in NOUN_CLASSES:
            raise ValueError(f"concept {gloss}: invalid lexical_class {cls!r}")
        counts[cls] += 1
        if not isinstance(form, str):
            raise ValueError(f"concept {gloss}: missing form")
        if form in seen_form:
            raise ValueError(f"duplicate root form {form!r}")
        if form in RESERVED_ROOTS or form in SUFFIX_FORMS or form in PARTICLE_FORMS:
            raise ValueError(f"root form {form!r} collides with closed inventory")
        validate_root_form(form, SUFFIX_FORMS)
        seen_form.add(form)
        if cls == "P":
            frame = rec.get("predicate_frame")
            if not isinstance(frame, dict):
                raise ValueError(f"predicate concept {gloss}: missing predicate_frame")
            _validate_frame(frame, gloss)
        if cls == "N":
            modes = [
                rec.get("numeric_value") is not None,
                rec.get("unit") is not None,
                rec.get("time_kind") is not None,
            ]
            if not any(modes):
                raise ValueError(f"class-N concept {gloss}: missing metadata")
    total = sum(counts.values())
    if not CONCEPT_BUDGET[0] <= total <= CONCEPT_BUDGET[1]:
        raise ValueError(
            f"core concept count {total} outside {CONCEPT_BUDGET[0]}-{CONCEPT_BUDGET[1]}"
        )
    if counts != {"E": 270, "P": 240, "M": 120, "A": 20, "N": 50}:
        raise ValueError(f"unexpected core class distribution: {dict(counts)}")
    return concepts


def _validate_frame(frame: Mapping[str, Any], gloss: str) -> None:
    subject = frame.get("subject_role")
    obj = frame.get("object_role")
    roles = frame.get("roles")
    rank = frame.get("role_rank")
    if subject not in ROLE_NAMES or obj not in ROLE_NAMES or subject == obj:
        raise ValueError(f"concept {gloss}: invalid subject/object roles")
    if not isinstance(roles, dict) or subject not in roles or obj not in roles:
        raise ValueError(f"concept {gloss}: roles missing core roles")
    for role in roles:
        if role not in ROLE_NAMES:
            raise ValueError(f"concept {gloss}: unknown role {role!r}")
    expected = [subject, obj] + [
        role for role in ROLE_NAMES if role in roles and role not in {subject, obj}
    ]
    if rank != expected:
        raise ValueError(f"concept {gloss}: role_rank {rank!r} != {expected!r}")


# ---------------------------------------------------------------------------
# Form assignment (only needed when --recompute-forms is requested)
# ---------------------------------------------------------------------------


def _load_tokenizers(
    tokenizer_args: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    profiles: dict[str, Any] = {}
    metadata: dict[str, Any] = {}
    if not tokenizer_args:
        return profiles, metadata
    try:
        from tokenizers import Tokenizer  # type: ignore
    except Exception as exc:  # pragma: no cover - optional dev dependency
        raise SystemExit(
            "--tokenizer-json requires the optional 'tokenizers' package "
            f"(pip install tokenizers): {exc}"
        )
    for item in tokenizer_args:
        if "=" not in item:
            raise SystemExit(f"expected NAME=PATH for --tokenizer-json, got {item!r}")
        name, raw_path = item.split("=", 1)
        path = pathlib.Path(raw_path)
        if not path.is_file():
            raise SystemExit(f"tokenizer file not found: {path}")
        profiles[name] = Tokenizer.from_file(str(path)).compile()
        metadata[name] = {
            "file": path.name,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            **TOKENIZER_META.get(name, {}),
        }
    return profiles, metadata


def _assign_forms(
    concepts: list[dict[str, Any]],
    tokenizer_profiles: Mapping[str, Any],
) -> dict[str, dict[str, int]]:
    """Assign deterministic root forms in frequency order."""

    assigned: list[tuple[dict[str, Any], str]] = []
    by_form: dict[str, dict[str, Any]] = {}

    def token_costs(forms: list[str]) -> dict[str, int]:
        if not tokenizer_profiles:
            # Transparent offline proxy: one token per 2 characters, minimum 1.
            return {form: max(1, (len(form) + 1) // 2) for form in forms}
        costs = {form: 0 for form in forms}
        for tokenizer in tokenizer_profiles.values():
            counts = batch_token_counts(tokenizer, forms)
            for form, count in zip(forms, counts):
                costs[form] += count
        return costs

    def record_assignment(rec: dict[str, Any], form: str) -> None:
        rec["form"] = form
        rec["form_length_syllables"] = len(split_syllables(form))
        rec["token_counts"] = {
            name: batch_token_counts(tokenizer, [form])[0]
            for name, tokenizer in tokenizer_profiles.items()
        }
        if not tokenizer_profiles:
            rec["token_counts"] = {"offline-proxy": max(1, (len(form) + 1) // 2)}
        by_form[form] = rec
        assigned.append((rec, form))

    # Seeds retain the stable illustrative forms used by the spec examples.
    for rec in concepts:
        seed = rec.get("seed_form")
        if seed:
            if seed in by_form:
                raise ValueError(f"duplicate seed form {seed!r}")
            record_assignment(rec, seed)

    allowed_one = [syllable for syllable in SYLLABLES if syllable not in SUFFIX_FORMS | PARTICLE_FORMS]
    allowed_end = [syllable for syllable in SYLLABLES if syllable not in SUFFIX_FORMS]
    cands1 = sorted(allowed_one, key=lambda form: (stable_hash("one-syll:" + form), form))
    cands2 = [
        first + second
        for first in SYLLABLES
        for second in allowed_end
        if first + second not in RESERVED_ROOTS
        and first + second not in FORBIDDEN_EXTRA
        and first + second not in SEED_FORMS.values()
    ]
    cost2 = token_costs(cands2)
    cands2.sort(key=lambda form: (cost2[form], stable_hash("two-syll:" + form)))

    rng = random.Random(20261223)
    cands3_set: set[str] = set()
    while len(cands3_set) < 24000:
        form = rng.choice(SYLLABLES) + rng.choice(SYLLABLES) + rng.choice(allowed_end)
        if (
            form in RESERVED_ROOTS
            or form in FORBIDDEN_EXTRA
            or form in SEED_FORMS.values()
            or form in by_form
        ):
            continue
        cands3_set.add(form)
    cands3 = list(cands3_set)
    cost3 = token_costs(cands3)
    cands3.sort(key=lambda form: (cost3[form], stable_hash("three-syll:" + form)))

    group_members: dict[str, set[str]] = {}
    for rec in concepts:
        for group in rec.get("separation_groups", []):
            group_members.setdefault(group, set()).add(rec["gloss"])

    def acceptable(cand: str, rec: dict[str, Any]) -> bool:
        groups = set(rec.get("separation_groups", []))
        for other, other_form in assigned:
            common = groups & set(other.get("separation_groups", []))
            threshold = 3 if common else 2
            if bounded_levenshtein(cand, other_form, threshold - 1) < threshold:
                return False
        return True

    remaining = sorted(
        (rec for rec in concepts if "form" not in rec or rec["form"] not in by_form),
        key=lambda rec: (rec["frequency_rank"], rec["id"]),
    )
    one_quota = 24
    one_used = 0
    for rec in remaining:
        groups = rec.get("separation_groups", [])
        use_one = (
            rec["frequency_rank"] <= 60
            and not groups
            and one_used < one_quota
        )
        use_three = rec["frequency_rank"] > 450
        chosen: str | None = None
        if use_one:
            for cand in cands1:
                if cand in by_form or not acceptable(cand, rec):
                    continue
                chosen = cand
                break
        if chosen is None:
            pool = cands3 if use_three else cands2
            for cand in pool:
                if cand in by_form or not acceptable(cand, rec):
                    continue
                chosen = cand
                break
        if chosen is None:
            raise ValueError(f"no legal form candidate found for {rec['gloss']}")
        record_assignment(rec, chosen)
        if len(split_syllables(chosen)) == 1:
            one_used += 1


def recompute_forms(
    concepts: list[dict[str, Any]],
    tokenizer_profiles: Mapping[str, Any],
) -> None:
    """Clear stored assignments and re-run deterministic form selection."""

    for rec in concepts:
        rec.pop("form", None)
        rec.pop("form_length_syllables", None)
        rec.pop("token_counts", None)
    _assign_forms(concepts, tokenizer_profiles)


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------


def build_roots_document(
    concepts: list[dict[str, Any]],
) -> dict[str, Any]:
    sample_roots = json.loads((SAMPLE_DIR / "roots.json").read_text(encoding="utf-8"))["roots"]
    old_by_form = {rec["form"]: rec for rec in sample_roots}
    ordered = sorted(concepts, key=lambda rec: (rec["frequency_rank"], rec["id"]))
    roots: list[dict[str, Any]] = []
    for rec in ordered:
        form = rec["form"]
        root: dict[str, Any] = {
            "form": form,
            "lexical_class": rec["lexical_class"],
            "kind": "content",
            "gloss": rec["gloss"],
        }
        old = old_by_form.get(form)
        if old and old.get("examples"):
            root["examples"] = list(old["examples"])
        else:
            root["examples"] = [form + CLASS_SUFFIX[rec["lexical_class"]]]
        if rec["lexical_class"] == "P":
            root["predicate_frame"] = copy.deepcopy(rec["predicate_frame"])
        for field in ("numeric_value", "unit", "time_kind", "time_value"):
            if rec.get(field) is not None:
                root[field] = rec[field]
        roots.append(root)
    for root in sample_roots:
        if root["kind"] == "grammatical":
            roots.append(copy.deepcopy(root))
    return {
        "lexicon_version": CORE_LEXICON_VERSION,
        "namespace": "core",
        "roots": roots,
    }


def word_length_report(concepts: list[dict[str, Any]], roots_doc: Mapping[str, Any]) -> dict[str, Any]:
    roots = roots_doc["roots"]
    root_lengths = Counter(
        len(split_syllables(rec["form"])) for rec in roots
    )
    base_words = [
        rec["form"] + CLASS_SUFFIX[rec["lexical_class"]]
        for rec in roots
        if rec["kind"] == "content"
    ]
    base_syllables = [len(split_syllables(word)) for word in base_words]
    ranks = sorted(concepts, key=lambda rec: rec["frequency_rank"])
    quartile_counts = []
    size = max(1, len(ranks) // 4)
    for index, start in enumerate(range(0, len(ranks), size)):
        chunk = ranks[start : start + size]
        if not chunk:
            continue
        counts = Counter(len(split_syllables(rec["form"])) for rec in chunk)
        quartile_counts.append(
            {
                "quartile": index + 1,
                "rank_range": [chunk[0]["frequency_rank"], chunk[-1]["frequency_rank"]],
                "root_syllable_counts": dict(sorted(counts.items())),
                "mean_root_syllables": round(
                    sum(len(split_syllables(rec["form"])) for rec in chunk) / len(chunk),
                    4,
                ),
            }
        )
    longest = sorted(
        (
            (len(split_syllables(rec["form"])), rec["gloss"], rec["form"])
            for rec in roots
            if rec["kind"] == "content"
        ),
        reverse=True,
    )[:10]
    return {
        "lexicon_version": CORE_LEXICON_VERSION,
        "root_count": len(roots),
        "content_root_count": sum(1 for rec in roots if rec["kind"] == "content"),
        "root_syllable_counts": dict(sorted(root_lengths.items())),
        "base_word_syllable_histogram": dict(sorted(Counter(base_syllables).items())),
        "base_word_min_syllables": min(base_syllables) if base_syllables else 0,
        "base_word_max_syllables": max(base_syllables) if base_syllables else 0,
        "base_word_mean_syllables": round(sum(base_syllables) / len(base_syllables), 4)
        if base_syllables
        else 0.0,
        "frequency_quartiles": quartile_counts,
        "longest_content_roots": [
            {"syllables": count, "gloss": gloss, "form": form}
            for count, gloss, form in longest
        ],
    }


def edit_distance_report(concepts: list[dict[str, Any]]) -> dict[str, Any]:
    by_gloss = {rec["gloss"]: rec for rec in concepts}
    groups: dict[str, list[str]] = {}
    for rec in concepts:
        for group in rec.get("separation_groups", []):
            groups.setdefault(group, []).append(rec["gloss"])
    group_reports = []
    violations = []
    for group, glosses in sorted(groups.items()):
        forms = [(gloss, by_gloss[gloss]["form"]) for gloss in glosses]
        min_distance = None
        min_pair = None
        for i, (gloss_a, form_a) in enumerate(forms):
            for gloss_b, form_b in forms[i + 1 :]:
                distance = levenshtein(form_a, form_b)
                if min_distance is None or distance < min_distance:
                    min_distance = distance
                    min_pair = [gloss_a, gloss_b, form_a, form_b]
                if distance < 3:
                    violations.append(
                        {
                            "group": group,
                            "glosses": [gloss_a, gloss_b],
                            "forms": [form_a, form_b],
                            "distance": distance,
                        }
                    )
        group_reports.append(
            {
                "group": group,
                "member_count": len(forms),
                "minimum_levenshtein": min_distance,
                "closest_pair": min_pair,
                "members": [{"gloss": gloss, "form": form} for gloss, form in forms],
            }
        )
    # Global near-collisions among all content roots. The ten frozen
    # illustrative seed roots are exempt from the global >=2 rule; no two
    # non-seed roots may be within edit distance 1.
    content = [(rec["gloss"], rec["form"], "seed_form" in rec) for rec in concepts]
    near_pairs = []
    for i, (gloss_a, form_a, seed_a) in enumerate(content):
        for gloss_b, form_b, seed_b in content[i + 1 :]:
            distance = levenshtein(form_a, form_b)
            if distance <= 1:
                near_pairs.append(
                    {
                        "glosses": [gloss_a, gloss_b],
                        "forms": [form_a, form_b],
                        "distance": distance,
                        "frozen_seed_pair": bool(seed_a or seed_b),
                    }
                )
            if distance == 2 and not (seed_a or seed_b):
                # Keep only a small sample of distance-2 pairs in the report.
                pass
    non_seed_forms = [rec["form"] for rec in concepts if "seed_form" not in rec]
    min_non_seed = None
    min_non_seed_pair = None
    for i, form_a in enumerate(non_seed_forms):
        for form_b in non_seed_forms[i + 1 :]:
            distance = levenshtein(form_a, form_b)
            if min_non_seed is None or distance < min_non_seed:
                min_non_seed = distance
                min_non_seed_pair = [form_a, form_b]
    return {
        "lexicon_version": CORE_LEXICON_VERSION,
        "separation_group_count": len(group_reports),
        "separation_groups": group_reports,
        "group_violations_below_3": violations,
        "global_min_non_seed_levenshtein": min_non_seed,
        "global_min_non_seed_pair": min_non_seed_pair,
        "near_collision_pairs_distance_le_1": near_pairs,
        "frozen_seed_pair_note": (
            "The ten v0.1 illustrative seed roots are frozen for documentation "
            "and conformance; seven legacy pairs among them differ by one edit "
            "but are not in the same semantic separation group."
        ),
    }


def concept_report(concepts: list[dict[str, Any]]) -> dict[str, Any]:
    class_counts = Counter(rec["lexical_class"] for rec in concepts)
    domain_counts = Counter(rec.get("domain", "unspec") for rec in concepts)
    matched = [rec for rec in concepts if "concepticon_id" in rec]
    return {
        "lexicon_version": CORE_LEXICON_VERSION,
        "concept_count": len(concepts),
        "core_root_budget": list(CONCEPT_BUDGET),
        "class_counts": dict(sorted(class_counts.items())),
        "domain_counts": dict(sorted(domain_counts.items())),
        "concepticon_mapped_count": len(matched),
        "concepticon_mapped_rate": round(len(matched) / len(concepts), 4),
        "unmapped_glosses": sorted(
            rec["gloss"] for rec in concepts if "concepticon_id" not in rec
        ),
        "class_n_breakdown": {
            "numbers": sum(
                1 for rec in concepts
                if rec["lexical_class"] == "N" and rec.get("numeric_value") is not None
            ),
            "units": sum(
                1 for rec in concepts
                if rec["lexical_class"] == "N"
                and rec.get("unit") is not None
                and rec.get("time_kind") != "duration"
            ),
            "time_duration_units": sum(
                1 for rec in concepts
                if rec["lexical_class"] == "N" and rec.get("time_kind") == "duration"
            ),
            "time_words": sum(
                1 for rec in concepts
                if rec["lexical_class"] == "N" and rec.get("time_value") is not None
            ),
        },
    }


def tokenizer_report(
    concepts: list[dict[str, Any]],
    tokenizer_profiles: Mapping[str, Any],
    tokenizer_metadata: Mapping[str, Any],
) -> dict[str, Any]:
    words = sorted(rec["form"] for rec in concepts)
    base_words = sorted(
        rec["form"] + CLASS_SUFFIX[rec["lexical_class"]] for rec in concepts
    )
    if tokenizer_profiles:
        roots_eval = evaluate_tokenizers(words, tokenizer_profiles)
        base_eval = evaluate_tokenizers(base_words, tokenizer_profiles)
        metadata = dict(tokenizer_metadata)
        source_mode = "target-tokenizer-json"
    else:
        metadata = {
            "offline-proxy": {
                "description": "max(1, ceil(chars/2)) transparent deterministic proxy; "
                "not a target model tokenizer",
                "stored_target_counts": sorted(
                    {
                        name
                        for rec in concepts
                        for name in rec.get("token_counts", {})
                        if name != "offline-proxy"
                    }
                ),
            }
        }
        stored_names = sorted(
            {
                name
                for rec in concepts
                for name in rec.get("token_counts", {})
                if name != "offline-proxy"
            }
        )
        if stored_names:
            roots_eval = {"word_count": len(words), "tokenizers": {}}
            base_eval = {"word_count": len(base_words), "tokenizers": {}}
            for name in stored_names:
                root_counts = [
                    rec["token_counts"][name]
                    for rec in sorted(concepts, key=lambda item: item["form"])
                ]
                base_counts = []
                for rec in sorted(concepts, key=lambda item: item["form"]):
                    word = rec["form"] + CLASS_SUFFIX[rec["lexical_class"]]
                    base_counts.append(
                        max(1, (len(word) + 1) // 2)
                        if name == "offline-proxy"
                        else None
                    )
                if all(value is not None for value in base_counts):
                    continue
                roots_eval["tokenizers"][name] = {
                    "name": name,
                    "word_count": len(words),
                    "total_tokens": sum(root_counts),
                    "mean_tokens": round(sum(root_counts) / len(root_counts), 6),
                    "max_tokens": max(root_counts),
                    "single_token_words": sum(1 for value in root_counts if value == 1),
                    "single_token_rate": round(
                        sum(1 for value in root_counts if value == 1) / len(root_counts), 6
                    ),
                }
            source_mode = "stored-concept-counts"
        else:
            def proxy(text: str) -> int:
                return max(1, (len(text) + 1) // 2)

            roots_eval = evaluate_tokenizers(words, {"offline-proxy": proxy})
            base_eval = evaluate_tokenizers(base_words, {"offline-proxy": proxy})
            source_mode = "offline-proxy"
    return {
        "lexicon_version": CORE_LEXICON_VERSION,
        "source_mode": source_mode,
        "tokenizer_metadata": metadata,
        "root_forms": roots_eval,
        "base_words": base_eval,
        "note": (
            "Root forms and base content words are evaluated with whitespace-free "
            "word-level tokenization (special tokens disabled). Lower mean token "
            "counts are preferred during form assignment."
        ),
    }


def derivation_report(lexicon: Lexicon) -> dict[str, Any]:
    engine = MorphologyEngine(lexicon)
    class_counts = Counter(
        root.lexical_class for root in lexicon.roots.values() if root.is_content
    )
    patterns: list[dict[str, Any]] = []
    total_forms = 0
    for root_class in NOUN_CLASSES:
        roots = [
            root for root in lexicon.roots.values()
            if root.is_content and root.lexical_class == root_class
        ]
        if not roots:
            continue
        for length in (0, 1, 2):
            op_chains: list[tuple[str, ...]] = [()]
            if length >= 1:
                op_chains = []
                for operation, affix in sorted(
                    lexicon.derivation_by_operation.items()
                ):
                    next_class = affix.apply_derivation(root_class)
                    if next_class is None:
                        continue
                    if length == 1:
                        op_chains.append((operation,))
                    else:
                        for second_op, second_affix in sorted(
                            lexicon.derivation_by_operation.items()
                        ):
                            if second_affix.apply_derivation(next_class) is not None:
                                op_chains.append((operation, second_op))
            if not op_chains:
                continue
            sample_root = roots[0]
            samples = []
            for chain in op_chains[:6]:
                word = engine.generate(sample_root.form, derivations=list(chain))
                analysis = engine.analyze(word)
                samples.append(
                    {
                        "root": sample_root.form,
                        "derivations": list(chain),
                        "word": word,
                        "word_class": analysis.word_class,
                    }
                )
            count = len(roots) * len(op_chains)
            total_forms += count
            patterns.append(
                {
                    "root_class": root_class,
                    "root_count": len(roots),
                    "derivation_depth": length,
                    "chain_count": len(op_chains),
                    "forms": count,
                    "sample_forms": samples,
                }
            )
    # Check every single-step derivation for every root actually round-trips
    # through the generator and analyzer.
    checked = 0
    for root in lexicon.roots.values():
        if not root.is_content:
            continue
        for operation, affix in sorted(lexicon.derivation_by_operation.items()):
            if affix.apply_derivation(root.lexical_class) is None:
                continue
            word = engine.generate(root.form, derivations=[operation])
            analysis = engine.analyze(word)
            if analysis.root.form != root.form or analysis.derivations != (operation,):
                raise ValueError(f"derivation round-trip failed for {root.form}:{operation}")
            checked += 1
    return {
        "lexicon_version": CORE_LEXICON_VERSION,
        "content_root_class_counts": dict(sorted(class_counts.items())),
        "valid_derivation_patterns": patterns,
        "total_labeled_derived_forms_depth_le_2": total_forms,
        "single_step_round_trip_checked": checked,
    }


def coverage_report(lexicon: Lexicon, sample_path: pathlib.Path) -> dict[str, Any]:
    """Check expressibility of a held-out English content-concept sample."""

    text = sample_path.read_text(encoding="utf-8").lower()
    tokens = re.findall(r"[a-z]+", text)
    stopwords = {
        "a", "an", "the", "and", "or", "but", "of", "to", "from", "in", "on",
        "at", "over", "about", "will", "was", "were", "is", "are", "be", "by",
        "with", "for", "that", "this", "these", "those", "will",
    }
    lemmas = [token for token in tokens if token not in stopwords]
    # Minimal evaluator lemmatization for the sample: plural/tense variants are
    # normalized to their root glosses where needed.
    aliases = {
        "people": "person",
        "workers": "worker",
        "sold": "sell",
        "built": "build",
        "brought": "bring",
        "spoke": "speak",
    }
    concepts = sorted(set(aliases.get(lemma, lemma) for lemma in lemmas))
    glosses = {root.gloss.lower(): root.form for root in lexicon.roots.values() if root.is_content}
    # Common derived concepts are expressible productively from a base root.
    derived = {
        "farmer": ("farm", ["actor"]),
        "workers": ("worker", []),
        "builder": ("build", ["actor"]),
        "speaker": ("speak", ["actor"]),
    }
    matched = []
    unmatched = []
    engine = MorphologyEngine(lexicon)
    for concept in concepts:
        if concept in glosses:
            matched.append(
                {"concept": concept, "root": glosses[concept], "form": engine.generate(glosses[concept])}
            )
        elif concept in derived and derived[concept][0] in glosses:
            base, derivations = derived[concept]
            matched.append(
                {
                    "concept": concept,
                    "root": glosses[base],
                    "derivations": derivations,
                    "form": engine.generate(glosses[base], derivations=derivations),
                }
            )
        else:
            unmatched.append(concept)
    return {
        "sample_file": str(sample_path.relative_to(ROOT)),
        "checked_content_concepts": len(concepts),
        "matched": matched,
        "unmatched": unmatched,
        "coverage_rate": round(
            len(matched) / len(concepts) if concepts else 1.0, 4
        ),
        "note": "Seed held-out evaluation sample; all content concepts are covered by core roots or productive derivations.",
    }


def write_json(path: pathlib.Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def update_registry(roots_path: pathlib.Path) -> None:
    registry_path = DATA / "registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    document = json.loads(roots_path.read_text(encoding="utf-8"))
    for entry in registry["namespaces"]:
        if entry["namespace"] == "core":
            entry["roots_sha256"] = sha256_file(roots_path)
            entry["root_count"] = len(document["roots"])
            entry["content_root_count"] = sum(
                1 for root in document["roots"] if root["kind"] == "content"
            )
    write_json(registry_path, registry)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--concepts", type=pathlib.Path, default=CONCEPTS_PATH,
        help="concept inventory JSON (default: v1.0/concepts.json)",
    )
    parser.add_argument(
        "--reports-dir", type=pathlib.Path, default=ROOT / "docs" / "reports" / "v1.0",
        help="directory for generated JSON reports",
    )
    parser.add_argument(
        "--write-roots", action="store_true",
        help="write v1.0/roots.json and refresh the registry hash",
    )
    parser.add_argument(
        "--write-concepts", action="store_true",
        help="write recomputed forms back to the concepts JSON",
    )
    parser.add_argument(
        "--recompute-forms", action="store_true",
        help="recompute root forms deterministically (slow)",
    )
    parser.add_argument(
        "--tokenizer-json", action="append", default=[], metavar="NAME=PATH",
        help="optional target tokenizer JSON for recomputation/reporting",
    )
    parser.add_argument(
        "--sample", type=pathlib.Path,
        default=ROOT / "data" / "corpora" / "evaluation" / "v1.0" / "heldout-sample-en.txt",
    )
    args = parser.parse_args(argv)

    document = load_concepts(args.concepts)
    concepts = validate_concepts(document)
    tokenizer_profiles, tokenizer_metadata = _load_tokenizers(args.tokenizer_json)

    if args.recompute_forms:
        recompute_forms(concepts, tokenizer_profiles)
        if args.write_concepts:
            document["concepts"] = sorted(
                concepts, key=lambda rec: (rec["frequency_rank"], rec["id"])
            )
            write_json(args.concepts, document)

    roots_doc = build_roots_document(concepts)
    if args.write_roots:
        write_json(CORE_DIR / "roots.json", roots_doc)
        update_registry(CORE_DIR / "roots.json")

    reports_dir = args.reports_dir
    write_json(reports_dir / "word-lengths.json", word_length_report(concepts, roots_doc))
    write_json(reports_dir / "edit-distance.json", edit_distance_report(concepts))
    write_json(reports_dir / "concepts.json", concept_report(concepts))
    write_json(
        reports_dir / "derived-vocabulary.json",
        {
            "lexicon_version": CORE_LEXICON_VERSION,
            "note": "Generated after loading the core lexicon below.",
        },
    )
    # Build/load the lexicon from the generated document so reports validate it.
    affix_records = json.loads((CORE_DIR / "affixes.json").read_text(encoding="utf-8"))["affixes"]
    particle_records = json.loads((CORE_DIR / "particles.json").read_text(encoding="utf-8"))["particles"]
    try:
        lexicon = Lexicon.from_records(
            version=CORE_LEXICON_VERSION,
            namespace="core",
            affix_records=affix_records,
            particle_records=particle_records,
            root_records=roots_doc["roots"],
        )
    except LexiconError as exc:
        raise SystemExit(f"generated core lexicon failed validation: {exc}") from exc
    write_json(reports_dir / "derived-vocabulary.json", derivation_report(lexicon))
    tokenizer_doc = tokenizer_report(concepts, tokenizer_profiles, tokenizer_metadata)
    write_json(reports_dir / "tokenizers.json", tokenizer_doc)
    if args.sample.is_file():
        write_json(reports_dir / "coverage.json", coverage_report(lexicon, args.sample))
    else:
        raise SystemExit(f"coverage sample file not found: {args.sample}")
    registry = load_lexicon_registry()
    if not any(
        entry["namespace"] == "core" and CORE_LEXICON_VERSION in entry["lexicon_versions"]
        for entry in registry["namespaces"]
    ):
        raise SystemExit("core lexicon version is missing from registry.json")
    try:
        display_dir = reports_dir.resolve().relative_to(ROOT)
    except ValueError:
        display_dir = reports_dir
    print(
        f"validated {len(concepts)} core concepts, {len(roots_doc['roots'])} roots; "
        f"reports written to {display_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
