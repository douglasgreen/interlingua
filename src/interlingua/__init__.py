"""Interlingua (working name) reference implementation.

Phase 1 provides phonology/orthography validation, structural names and
foreign literals, the versioned lexicon schema/loader, and the morphology
engine. The working project name is a placeholder pending the Phase 7 rename
gate.
"""

from .errors import (
    InterlinguaError,
    LexiconError,
    MorphologyError,
    PhonologyError,
    StructuralError,
    TokenizeError,
)
from .lexer import Token, TokenKind, tokenize
from .lexicon import (
    AffixEntry,
    Lexicon,
    ParticleEntry,
    PredicateFrame,
    RootEntry,
)
from .morphology import (
    Inflection,
    MorphAnalysis,
    MorphologyEngine,
    TokenClassification,
)
from .phonology import (
    DIGRAPHS,
    PHONEME_MAP,
    SINGLE_CONSONANTS,
    VOWELS,
    is_syllable,
    normalize_native_case,
    phonemes,
    split_syllables,
    stressed_syllable,
    stress_index,
    validate_native_word_shape,
    validate_root_form,
    validate_syllable,
)
from .structures import (
    NameMapping,
    ResolvedName,
    encode_literal_token,
    parse_entity_table,
    parse_literal_token,
    parse_name_footnote_definition,
    parse_name_footnote_definitions,
    parse_name_token,
    parse_ref_tag,
    resolve_name,
)

__all__ = [
    "AffixEntry",
    "DIGRAPHS",
    "Inflection",
    "InterlinguaError",
    "Lexicon",
    "LexiconError",
    "MorphAnalysis",
    "MorphologyEngine",
    "MorphologyError",
    "NameMapping",
    "PHONEME_MAP",
    "ParticleEntry",
    "PhonologyError",
    "PredicateFrame",
    "ResolvedName",
    "RootEntry",
    "SINGLE_CONSONANTS",
    "StructuralError",
    "Token",
    "TokenClassification",
    "TokenKind",
    "TokenizeError",
    "VOWELS",
    "encode_literal_token",
    "is_syllable",
    "normalize_native_case",
    "parse_entity_table",
    "parse_literal_token",
    "parse_name_footnote_definition",
    "parse_name_footnote_definitions",
    "parse_name_token",
    "parse_ref_tag",
    "phonemes",
    "resolve_name",
    "split_syllables",
    "stress_index",
    "stressed_syllable",
    "tokenize",
    "validate_native_word_shape",
    "validate_root_form",
    "validate_syllable",
]
