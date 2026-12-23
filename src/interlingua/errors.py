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
