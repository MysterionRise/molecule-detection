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
        "This molecule is too large. The limit is 500 atoms, not counting most hydrogen atoms."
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
    message = "This conversion is not available right now. Please try again in a moment."


class InvalidSmilesError(ConversionError):
    """The input is not a SMILES of a valid molecule."""

    status_code = 422
    error_code = "INVALID_SMILES"
    message = (
        "This is not a valid SMILES. Check brackets, ring numbers, and upper and lower case. "
        "If it is a name, use Name to Structure."
    )


class StructureTooComplexError(ConversionError):
    """The engine ran out of time or memory on this structure."""

    status_code = 422
    error_code = "STRUCTURE_TOO_COMPLEX"
    message = "This molecule took too long, so we stopped. It may be very large or complicated."


class NoVerifiedNameError(ConversionError):
    """No program could write a name that reads back as the same molecule."""

    status_code = 422
    error_code = "NO_VERIFIED_NAME"
    message = (
        "We found no name for this molecule that passed our check. We show a name only if reading it "
        "gives back exactly the same molecule."
    )


class NotAvailableYetError(ConversionError):
    """This conversion has not been built yet."""

    status_code = 501
    error_code = "NOT_IMPLEMENTED"
    message = "This conversion is not available yet."
