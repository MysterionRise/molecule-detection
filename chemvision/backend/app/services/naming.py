"""Conversion between chemical names and structures."""

import re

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

# Only whole group names, such as "chloro". OPSIN also reports stems, such as "meth" for methoxy
_UNPLACED_GROUP = re.compile(r"Connection of (.+(?:o|y|yl)) to .+")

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


def _explain(smiles: str, engine_warnings: list[list[str]]) -> list[str]:
    """Say in plain words why this result needs a careful look."""
    texts: dict[str, list[str]] = {}
    for kind, text in engine_warnings:
        texts.setdefault(kind, []).append(text)

    explained = []
    if smiles in _PAIRED_ELEMENTS:
        explained.append(
            "This is a single atom. The element normally comes as two atoms bonded together. "
            f'To see that, enter "{_PAIRED_ELEMENTS[smiles]}".'
        )
    if unclear := texts.pop("APPEARS_AMBIGUOUS", []):
        explained.append(
            "This name can mean more than one molecule. The drawing shows only one of them."
        )
        groups = [match[1] for text in unclear if (match := _UNPLACED_GROUP.fullmatch(text))]
        if groups:
            quoted = ", ".join(f'"{group}"' for group in dict.fromkeys(groups))
            explained.append(f"The name does not say where to attach {quoted}.")
    if texts.pop("RACEMIC", []):
        explained.append(
            "This name means a mix of molecules that differ only in how their atoms are arranged "
            "in space, such as mirror images. The drawing, the SMILES and the InChIKey do not show "
            "that: they may stand for only one of them."
        )
    if texts.pop("RELATIVE", []):
        explained.append(
            "This name fits molecules that are mirror images, and does not say which one it means. "
            "The drawing, the SMILES and the InChIKey may stand for only one of them."
        )
    if texts.pop("AXIAL", []):
        explained.append(
            "This name also says in which direction the molecule is twisted. The drawing, the "
            "SMILES and the InChIKey do not show that: they are the same for its mirror image."
        )
    for sign in dict.fromkeys(texts.pop("OPTICAL_ROTATION", [])):
        explained.append(
            f'The "{sign}" in this name was ignored, because it does not say how the atoms are '
            "arranged. The drawing may show the other mirror image, or none in particular."
        )
    # Anything else in OPSIN's own words
    others = [text for kind_texts in texts.values() for text in kind_texts]
    return explained + list(dict.fromkeys(others))


def smiles_to_name(smiles: str) -> str:
    """Convert SMILES to a chemical name. Planned for session 4 of docs/ROADMAP.md."""
    raise NotAvailableYetError("Structure to name is not available yet.")
