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

_UNPLACED_GROUP = re.compile(r"Connection of (.+) to .+")

# "Oxygen" is read as one atom, while most people mean the gas
_PAIRED_ELEMENTS = {
    "[N]": "dinitrogen",
    "[O]": "dioxygen",
    "[F]": "difluorine",
    "[Cl]": "dichlorine",
    "[Br]": "dibromine",
    "[I]": "diiodine",
}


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
                warnings=_explain(reply["smiles"], reply["warnings"]),
                source="tool",
            )
        case "invalid":
            raise InvalidStructureError()
        case "too_large":
            raise StructureTooLargeError()
        case _:
            raise NameNotRecognizedError(details={"reason": reply.get("reason")})


def _explain(smiles: str, opsin_warnings: list[Any]) -> list[str]:
    """Say in plain words why this result needs a careful look."""
    explained = []
    if smiles in _PAIRED_ELEMENTS:
        explained.append(
            "This is a single atom. The element normally comes as two atoms bonded together. "
            f'To see that, enter "{_PAIRED_ELEMENTS[smiles]}".'
        )

    texts = list(
        dict.fromkeys(text for kind, text in opsin_warnings if kind == "APPEARS_AMBIGUOUS")
    )
    if texts:
        explained.append(
            "This name can mean more than one molecule. The drawing shows only one of them."
        )
        groups = [match[1] for text in texts if (match := _UNPLACED_GROUP.fullmatch(text))]
        if groups:
            quoted = ", ".join(f'"{group}"' for group in dict.fromkeys(groups))
            explained.append(f"The name does not say where to attach {quoted}.")

    others = [text for kind, text in opsin_warnings if kind != "APPEARS_AMBIGUOUS"]
    return explained + list(dict.fromkeys(others))


def smiles_to_name(smiles: str) -> str:
    """Convert SMILES to a chemical name. Planned for session 4 of docs/ROADMAP.md."""
    raise NotAvailableYetError("Structure to name is not available yet.")
