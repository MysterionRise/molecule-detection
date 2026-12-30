"""Conversion between chemical names and structures."""

import re
from typing import Any

from app.core.config import settings
from app.models.schemas import NameResponse, StructureResponse, SynonymMatch
from app.services.engine import Engine, WorkerStoppedError
from app.services.errors import (
    AmbiguousNameError,
    InvalidSmilesError,
    InvalidStructureError,
    NameNotRecognizedError,
    NameTooComplexError,
    NoVerifiedNameError,
    StructureTooComplexError,
    StructureTooLargeError,
)
from app.services.synonyms import normalize

reader = Engine("opsin_worker", timeout=settings.name_timeout_seconds)
namer = Engine("naming_worker", timeout=settings.naming_timeout_seconds)

_CHEBI_PAGE = "https://www.ebi.ac.uk/chebi/{id}"
_MAX_MEANINGS = 5

# Only whole group names, such as "chloro". OPSIN also reports stems, such as "meth" for methoxy
_UNPLACED_GROUP = re.compile(r"Connection of (.+(?:o|y|yl)) to .+")

# "Oxygen" is read as one atom, while most people mean the gas
_PAIRED_ELEMENTS = {
    "[H]": "dihydrogen",
    "[N]": "dinitrogen",
    "[O]": "dioxygen",
    "[F]": "difluorine",
    "[Cl]": "dichlorine",
    "[Br]": "dibromine",
    "[I]": "diiodine",
}

_HYDROHALIDES = {"Cl": "hydrochloride", "Br": "hydrobromide", "I": "hydroiodide"}
_MULTIPLES = {1: "", 2: "di", 3: "tri", 4: "tetra"}


def clean_name(name: str) -> str:
    """Fix the spacing of a name, and nothing else.

    OPSIN needs a space after the semicolons that separate the parts of a mixture; PubChem leaves it
    out. Do not change upper or lower case: it has a meaning, as in N-methyl or 1H-indole.
    """
    return re.sub(r"\s*;\s*", "; ", " ".join(name.split())).strip()


def name_to_structure(name: str, reader: Engine = reader) -> StructureResponse:
    """Convert a chemical name to a structure. Blocks for up to a few seconds.

    Raises:
        ConversionError: if there is no result; the subclass says why.
    """
    try:
        reply = reader.ask(name=clean_name(name))
    except WorkerStoppedError as e:
        raise NameTooComplexError() from e
    match reply["status"]:
        case "ok":
            synonym = reply.get("synonym")
            return StructureResponse(
                smiles=reply["smiles"],
                inchikey=reply["inchikey"],
                svg=reply["svg"],
                warnings=_explain(reply["smiles"], reply["warnings"]),
                source="synonym" if synonym else "tool",
                synonym=synonym
                and SynonymMatch(**synonym, url=_CHEBI_PAGE.format(id=synonym["id"])),
            )
        case "unclear":
            raise _describe_ambiguity(name, reply["meanings"])
        case "invalid":
            raise InvalidStructureError()
        case "too_large":
            raise StructureTooLargeError()
        case _:
            raise NameNotRecognizedError(details={"reason": reply.get("reason")})


def _describe_ambiguity(name: str, meanings: list[str]) -> AmbiguousNameError:
    # Entering the same name again would not help
    others = [m for m in dict.fromkeys(meanings) if normalize(m) != normalize(name)]
    if len(others) > _MAX_MEANINGS:
        listed = _join([f'"{meaning}"' for meaning in others[:_MAX_MEANINGS]], "and")
        message = f"This name is used for {len(others)} molecules, such as {listed}."
    elif others:
        listed = _join([f'"{meaning}"' for meaning in others], "or")
        message = f"This name is used for more than one molecule. Do you mean {listed}?"
    else:
        message = "This name is used for more than one molecule. Enter a systematic (IUPAC) name."
    return AmbiguousNameError(message, details={"meanings": others})


def _join(items: list[str], last_word: str) -> str:
    return f" {last_word} ".join(filter(None, [", ".join(items[:-1]), items[-1]]))


def _explain(smiles: str, engine_warnings: list[list[str]]) -> list[str]:
    """Say in plain words why this result needs a careful look."""
    texts: dict[str, list[str]] = {}
    for kind, text in engine_warnings:
        texts.setdefault(kind, []).append(text)

    explained = []
    if smiles in _PAIRED_ELEMENTS:
        texts.pop("OTHER_MEANING", None)  # the same thing in other words
        explained.append(
            "This is a single atom. The element normally comes as two atoms bonded together. "
            f'To see that, enter "{_PAIRED_ELEMENTS[smiles]}".'
        )
    if readings := texts.pop("OTHER_READING", []):
        explained.append(
            "This is the molecule that ChEBI, a chemical database, lists under this name. Read as a "
            f"systematic name, it would be a different one: {readings[0]}"
        )
    if meanings := texts.pop("OTHER_MEANING", []):
        listed = _join(meanings[:_MAX_MEANINGS], "and")
        explained.append(
            "ChEBI, a chemical database, also uses this name for "
            + (
                f"{len(meanings)} other molecules, such as "
                if len(meanings) > _MAX_MEANINGS
                else ""
            )
            + (f"another molecule: {listed}." if len(meanings) == 1 else f"{listed}.")
            + " Check which one you mean."
        )
    if texts.pop("UNSTATED_CHARGE", []):
        explained.append(
            "This metal forms several such compounds, and the name does not say which one it means. "
            'A number after the metal does, as in "iron(III) oxide".'
        )
    if texts.pop("LOOSE_NAME", []):
        explained.append(
            "This name can also stand for other molecules. Check that this is the one you mean."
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
    if texts.pop("UNSHOWN", []):
        explained.append(
            "This name says how the atoms are arranged in space. The drawing, the SMILES and the "
            "InChIKey do not show that: they are the same for its mirror image."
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
    if texts.pop("OPEN_CHAIN", []):
        explained.append(
            "This is the open chain of a sugar. In water, most of its molecules form a ring."
        )
    if texts.pop("FREE_VALENCE", []):
        explained.append(
            "An atom in this structure has room for one more bond, as in a radical. An ordinary "
            "molecule has no such atom, so check the name."
        )
    # Anything else in OPSIN's own words
    others = [text for kind_texts in texts.values() for text in kind_texts]
    return explained + list(dict.fromkeys(others))


def structure_to_name(smiles: str, reader: Engine = reader, namer: Engine = namer) -> NameResponse:
    """Find a systematic name for a SMILES. Blocks for up to about 15 seconds.

    Two programs propose names. Only a name that OPSIN reads as exactly the same molecule counts.

    Raises:
        ConversionError: if there is no result; the subclass says why.
    """
    if len(smiles.split()) != 1:
        raise InvalidSmilesError("Enter one SMILES, without spaces or line breaks inside.")
    try:
        structure = reader.ask(smiles=smiles.strip())
        match structure.pop("status"):
            case "invalid":
                raise InvalidSmilesError()
            case "too_large":
                raise StructureTooLargeError()

        names = _propose_names(structure["smiles"], namer)
        check = reader.ask(smiles=structure["smiles"], names=names)
    except WorkerStoppedError as e:
        raise StructureTooComplexError() from e
    if check["status"] != "ok":
        raise NoVerifiedNameError()
    return NameResponse(name=check["name"], source="tool", **structure)


def _propose_names(smiles: str, namer: Engine) -> list[str]:
    """Ask both programs for a name, and put the better one first. See ADR 0007.

    Orthonym writes the best names, but only those it calls preferred. For other molecules, Openclatura
    is easier to read. But it puts nothing between the parts of a mixture, as in "water water".
    """
    if salt := _split_hydrohalide(smiles):
        base, ending = salt
        return [f"{name} {ending}" for name in _propose_names(base, namer)]

    # The fast one first: Orthonym can run out of time, and then the next request has to wait
    openclatura = _propose_name("openclatura", smiles, namer)
    orthonym = _propose_name("orthonym", smiles, namer)
    parts = smiles.split(".")
    is_mixture = len(parts) > 1 and not any(_is_ion(part) for part in parts)
    if orthonym.get("is_preferred") or is_mixture:
        proposals = [orthonym, openclatura]
    else:
        proposals = [openclatura, orthonym]
    return [proposal["name"] for proposal in proposals if proposal["status"] == "ok"]


def _split_hydrohalide(smiles: str) -> tuple[str, str] | None:
    """Split a salt such as CN.Cl into CN and "hydrochloride", which both programs avoid."""
    parts = smiles.split(".")
    acids = [part for part in parts if part in _HYDROHALIDES]
    bases = [part for part in parts if part not in _HYDROHALIDES]
    if len(bases) != 1 or len(set(acids)) != 1 or len(acids) not in _MULTIPLES:
        return None
    return bases[0], _MULTIPLES[len(acids)] + _HYDROHALIDES[acids[0]]


def _is_ion(smiles: str) -> bool:
    charges = re.findall(r"([+-])(\d*)\]", smiles)
    return sum(int(sign + (number or "1")) for sign, number in charges) != 0


def _propose_name(program: str, smiles: str, namer: Engine) -> dict[str, Any]:
    try:
        return namer.ask(program=program, smiles=smiles)
    except WorkerStoppedError:
        return {"status": "none"}  # the other program may still have a name
