"""Conversion between chemical names and structures."""

import re
from typing import Any

from app.core.config import settings
from app.models.schemas import StructureResponse
from app.services.errors import (
    InvalidStructureError,
    NameNotRecognizedError,
    NotAvailableYetError,
    StructureTooLargeError,
)
from app.services.opsin import OpsinEngine

engine = OpsinEngine(timeout=settings.name_timeout_seconds)


def clean_name(name: str) -> str:
    """Fix the spacing of a name, and nothing else.

    OPSIN needs a space after the semicolons that separate the parts of a mixture; PubChem leaves it
    out. Do not change upper or lower case: it has a meaning, as in N-methyl or 1H-indole.
    """
    return re.sub(r"\s*;\s*", "; ", " ".join(name.split())).strip()


def name_to_structure(name: str, engine: OpsinEngine = engine) -> StructureResponse:
    """Convert a chemical name to a structure. Blocks for up to a few seconds.

    Raises:
        ConversionError: if there is no result; the subclass says why.
    """
    reply = engine.convert(clean_name(name))
    match reply["status"]:
        case "ok":
            return StructureResponse(
                smiles=reply["smiles"],
                inchikey=reply["inchikey"],
                svg=reply["svg"],
                warnings=_explain(reply["warnings"]),
                source="tool",
            )
        case "invalid":
            raise InvalidStructureError()
        case "too_large":
            raise StructureTooLargeError()
        case _:
            raise NameNotRecognizedError(details={"reason": reply.get("reason")})


def _explain(warnings: list[Any]) -> list[str]:
    """Put OPSIN's warnings into plain words, with one sentence for each kind."""
    unclear = list(dict.fromkeys(text for kind, text in warnings if kind == "APPEARS_AMBIGUOUS"))
    other = list(dict.fromkeys(text for kind, text in warnings if kind != "APPEARS_AMBIGUOUS"))
    explained = []
    if unclear:
        explained.append(
            "This name can mean more than one molecule. The drawing shows only one of them. "
            f"Unclear: {'; '.join(unclear[:3])}."
        )
    return explained + other


def smiles_to_name(smiles: str) -> str:
    """Convert SMILES to a chemical name. Planned for session 4 of docs/ROADMAP.md."""
    raise NotAvailableYetError("Structure to name is not available yet.")
