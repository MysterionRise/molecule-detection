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
    """The engine does not know this name."""

    status_code = 422
    error_code = "NAME_NOT_RECOGNIZED"
    message = (
        "This name could not be read. Check the spelling. "
        "Many everyday and trade names are not supported yet."
    )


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
