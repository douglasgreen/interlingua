"""Error hierarchy for the Interlingua reference implementation."""


class InterlinguaError(ValueError):
    """Base class for all reference-implementation errors."""


class PhonologyError(InterlinguaError):
    """Raised when a native token violates phonology or orthography rules."""


class MorphologyError(InterlinguaError):
    """Raised when a native word violates morphology rules or lexicon lookup."""


class LexiconError(InterlinguaError):
    """Raised when lexicon data is malformed or internally inconsistent."""


class StructuralError(InterlinguaError):
    """Raised when a name, literal, reference tag, or footnote is malformed."""


class TokenizeError(StructuralError):
    """Raised when text cannot be tokenized into valid Interlingua tokens."""


class ParseError(InterlinguaError):
    """Raised when text cannot be parsed or cannot compile to a valid AST."""


class CompilationError(ParseError):
    """Raised when a syntax tree violates canonical/clause semantics."""


class ASTValidationError(InterlinguaError):
    """Raised when a compiled AST does not conform to the AST schema."""


class LogicError(InterlinguaError):
    """Raised when the bounded logic checker rejects an AST or document."""

    def __init__(self, message: str, diagnostics: tuple[object, ...] = ()) -> None:
        super().__init__(message)
        self.diagnostics = diagnostics


class DocumentError(InterlinguaError):
    """Raised when a Markdown document cannot be wrapped or parsed."""


class EnvelopeError(InterlinguaError):
    """Raised when a document envelope/sidecar is malformed or invalid."""


class TranslationError(InterlinguaError):
    """Raised when a translation backend fails or returns an invalid response."""


class CorpusError(InterlinguaError):
    """Raised when a corpus file or synthetic corpus request is invalid."""


class SolverExportError(InterlinguaError):
    """Raised when an AST cannot be exported to an external solver format."""


class SolverUnavailableError(InterlinguaError):
    """Raised when an optional external solver dependency is not installed."""
