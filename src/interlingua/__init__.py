"""Interlingua (working name) reference implementation.

Provides phonology/orthography validation, structural names and foreign
literals, the versioned lexicon schema/loader, morphology, the Phase 2
deterministic parser and canonical AST compiler, and the Phase 3 bounded
logic checker with opt-in solver exports. The working project name is a
placeholder pending the Phase 7 rename gate.
"""

from .ast import AST_SCHEMA_PATH, AST_VERSION, LANG_VERSION, load_ast_schema, validate_ast
from .errors import (
    ASTValidationError,
    CompilationError,
    InterlinguaError,
    LexiconError,
    LogicError,
    MorphologyError,
    ParseError,
    PhonologyError,
    SolverExportError,
    SolverUnavailableError,
    StructuralError,
    TokenizeError,
)
from .logic import (
    CheckResult,
    Diagnostic,
    LogicChecker,
    check_ast,
    check_text,
)
from .parser import (
    GRAMMAR_PATH,
    Parser,
    parse,
    parse_document,
    parse_sentence,
)
from .solvers import (
    export_prolog,
    export_smtlib,
    solve_with_z3,
    z3_available,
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
    "CheckResult",
    "CompilationError",
    "DIGRAPHS",
    "Diagnostic",
    "GRAMMAR_PATH",
    "Inflection",
    "InterlinguaError",
    "LANG_VERSION",
    "Lexicon",
    "LexiconError",
    "LogicChecker",
    "LogicError",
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
    "SolverExportError",
    "SolverUnavailableError",
    "StructuralError",
    "Token",
    "TokenClassification",
    "TokenKind",
    "TokenizeError",
    "VOWELS",
    "check_ast",
    "check_text",
    "encode_literal_token",
    "export_prolog",
    "export_smtlib",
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
    "solve_with_z3",
    "split_syllables",
    "stress_index",
    "stressed_syllable",
    "tokenize",
    "validate_ast",
    "validate_native_word_shape",
    "validate_root_form",
    "validate_syllable",
    "z3_available",
]
