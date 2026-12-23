"""Interlingua (working name) reference implementation.

Provides phonology/orthography validation, structural names and foreign
literals, the versioned lexicon schema/loader, morphology, and the Phase 2
deterministic parser and canonical AST compiler. The working project name is
a placeholder pending the Phase 7 rename gate.
"""

from .ast import AST_SCHEMA_PATH, AST_VERSION, LANG_VERSION, load_ast_schema, validate_ast
from .errors import (
    ASTValidationError,
    CompilationError,
    InterlinguaError,
    LexiconError,
    MorphologyError,
    ParseError,
    PhonologyError,
    StructuralError,
    TokenizeError,
)
from .parser import (
    GRAMMAR_PATH,
    Parser,
    parse,
    parse_document,
    parse_sentence,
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
    "AST_SCHEMA_PATH",
    "ASTValidationError",
    "AST_VERSION",
    "AffixEntry",
    "CompilationError",
    "DIGRAPHS",
    "GRAMMAR_PATH",
    "Inflection",
    "InterlinguaError",
    "LANG_VERSION",
    "Lexicon",
    "LexiconError",
    "MorphAnalysis",
    "MorphologyEngine",
    "MorphologyError",
    "NameMapping",
    "PHONEME_MAP",
    "ParseError",
    "Parser",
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
    "load_ast_schema",
    "normalize_native_case",
    "parse",
    "parse_document",
    "parse_entity_table",
    "parse_literal_token",
    "parse_name_footnote_definition",
    "parse_name_footnote_definitions",
    "parse_name_token",
    "parse_ref_tag",
    "parse_sentence",
    "phonemes",
    "resolve_name",
    "split_syllables",
    "stress_index",
    "stressed_syllable",
    "tokenize",
    "validate_ast",
    "validate_native_word_shape",
    "validate_root_form",
    "validate_syllable",
]
