"""What can go wrong in a conversion, as the user should see it."""

from typing import Any


class ConversionError(Exception):
    """A conversion that ended without a result, for a reason we can explain."""

    status_code: int
    error_code: str
    message: str

    def __init__(self, message: str | None = None, details: dict[str, Any] | None = None) -> None:
        if message is not None:
            self.message = message
        self.details = details
        super().__init__(self.message)


class NameNotRecognizedError(ConversionError):
    """Neither OPSIN nor the synonym table knows this name."""

    status_code = 422
    error_code = "NAME_NOT_RECOGNIZED"
    message = (
        "We found no molecule for this name. It may be a correct name that we do not know: "
        "our list of everyday and trade names is not complete. "
        "Try the systematic (IUPAC) name, or another spelling."
    )


class AmbiguousNameError(ConversionError):
    """The table lists this name for several molecules, and OPSIN cannot read it."""

    status_code = 422
    error_code = "NAME_AMBIGUOUS"
    message = "This name is used for more than one molecule."


class InvalidStructureError(ConversionError):
    """The name was read, but as something that is not a valid molecule."""

    status_code = 422
    error_code = "INVALID_STRUCTURE"
    message = "The name was read, but the result is not a valid molecule."


class StructureTooLargeError(ConversionError):
    """The molecule has more atoms than we can draw in reasonable time."""

    status_code = 422
    error_code = "STRUCTURE_TOO_LARGE"
    message = (
        "This molecule is too large to draw. "
        "The limit is 500 atoms, not counting most hydrogen atoms."
    )


class NameTooComplexError(ConversionError):
    """The engine ran out of time or memory on this name."""

    status_code = 422
    error_code = "NAME_TOO_COMPLEX"
    message = (
        "Reading this name took too long, so it was stopped. "
        "It may describe a very large or complicated molecule."
    )


class EngineUnavailableError(ConversionError):
    """The engine itself does not work, whatever the input."""

    status_code = 503
    error_code = "ENGINE_UNAVAILABLE"
    message = "Reading names is not available right now. Please try again in a moment."


class NotAvailableYetError(ConversionError):
    """This conversion has not been built yet."""

    status_code = 501
    error_code = "NOT_IMPLEMENTED"
    message = "This conversion is not available yet."
