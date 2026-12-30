"""Conversion between chemical names and structures."""

import re
import unicodedata
from collections.abc import Iterator
from typing import Any

from app.core.config import settings
from app.models.schemas import NameResponse, StructureResponse, SynonymMatch
from app.services.engine import Engine, WorkerStoppedError
from app.services.errors import (
    AmbiguousNameError,
    EngineUnavailableError,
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

_QUOTATION_MARKS = "\"'\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}"

_HYDROHALIDES = {
    "F": "hydrofluoride",
    "Cl": "hydrochloride",
    "Br": "hydrobromide",
    "I": "hydroiodide",
}
_MULTIPLES = "mono di tri tetra penta hexa hepta octa nona deca undeca dodeca".split()

_CHARGE = re.compile(r"([+-])(\d*)\]")
# Inside of brackets, a second letter would make it another element, such as [Na+]
_NITROGEN = re.compile(r"\[\d*[Nn](?![a-z])|[Nn](?![^\[]*\])")

# A name should end with the most important group of the molecule. IUPAC ranks them like this (P-41)
_PRINCIPAL_GROUPS = [
    re.compile(rf"(?:{ending})(?![^ —])")  # at the end of a word
    for ending in (
        "acid",
        "(?<!hydr)ate",  # esters and salts, but not "monohydrate"
        "yl (?:fluoride|chloride|bromide|iodide)",
        "amide|anilide|hydrazide|urea|guanidine",
        "nitrile",
        "al|aldehyde",
        "one",
        "(?<!thi)ol",
        "thiol",
        "amine|aniline",
        "imine",
    )
]

# Signs of an awkward name. In order: "tricyclo[...]" for a common ring system, "benzene-1-carboxamide"
# for a benzamide, "2-oxa-1λ6-thiaethenyl" for a sulfonyl group, "oxo-λ5-azanyl" for an N-oxide, and
# "(1-oxoethyl)amino" for acetamido
_AWKWARD = re.compile(
    r"cyclo\[|benzene-1-carbox(?:amide|yl)|(?:oxa|thia|aza|phospha)(?:meth|eth|prop|but)|λ5-azanyl"
    r"|1-oxo[a-z]+yl[)\]}]*amino"
)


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
    """Find a systematic name for a SMILES.

    Two programs propose names. Only a name that OPSIN reads as exactly the same molecule counts.
    This blocks, usually for less than a second. It can take 30 seconds for a slow molecule, and
    longer if other requests are waiting.

    Raises:
        ConversionError: if there is no result; the subclass says why.
    """
    smiles = _clean_smiles(smiles)
    try:
        structure = reader.ask(smiles=smiles)
        match structure.pop("status"):
            case "invalid":
                raise InvalidSmilesError()
            case "too_large":
                raise StructureTooLargeError()
            case "unsupported":
                raise NoVerifiedNameError()
            case "unreadable_stereo":
                raise NoVerifiedNameError(
                    "This SMILES describes an arrangement in space that we cannot check, so we would "
                    "miss it in the name. Without the marks @, / and \\ you can get a name for the "
                    "molecule in general."
                )

        plain = structure.pop("plain")
        for names in _propose_names(plain, namer):
            check = reader.ask(smiles=plain, names=names)
            if check["status"] == "ok":
                return NameResponse(name=check["name"], source="tool", **structure)
    except WorkerStoppedError as e:
        raise StructureTooComplexError() from e
    raise NoVerifiedNameError()


def _clean_smiles(text: str) -> str:
    """Remove what comes along when text is copied, and refuse what RDKit would ignore."""
    visible = "".join(c for c in text if unicodedata.category(c) != "Cf")  # zero-width characters
    smiles = visible.strip().strip(_QUOTATION_MARKS).strip()
    if len(smiles.split()) != 1:
        raise InvalidSmilesError("Enter one SMILES, without spaces or line breaks inside.")
    if not (smiles.isascii() and smiles.isprintable()):
        raise InvalidSmilesError(
            "A SMILES has only plain letters, digits and symbols. Look for a letter from another "
            'alphabet, or for a "\N{HORIZONTAL ELLIPSIS}" where the text was cut off.'
        )
    return smiles


def _propose_names(smiles: str, namer: Engine) -> Iterator[list[str]]:
    """Yield lists of names to check, the best ones first. See ADR 0007."""
    if salt := _split_salt(smiles):
        rest, ending = salt
        for names in _ask_both(rest, namer):
            yield [f"{name} {ending}" for name in names]
    yield from _ask_both(smiles, namer)


def _ask_both(smiles: str, namer: Engine) -> Iterator[list[str]]:
    """Ask both programs for a name, and yield the one that reads better first.

    Raises:
        EngineUnavailableError, WorkerStoppedError: after yielding, if one of them was busy or took too
            long. Otherwise we would say that there is no name, although there may be one.
    """
    replies: dict[str, dict[str, Any]] = {}
    failure: Exception | None = None
    # The fast one first: Orthonym can run out of time, and then the next request has to wait
    for program in ("openclatura", "orthonym"):
        try:
            reply = namer.ask(program=program, smiles=smiles)
        except WorkerStoppedError as e:
            failure = failure or e  # the other program may still have a name
            continue
        except EngineUnavailableError as e:
            failure = e
            continue
        if reply["status"] == "ok":
            replies[program] = reply

    names = [
        replies[program]["name"] for program in ("orthonym", "openclatura") if program in replies
    ]
    pieces = smiles.split(".")
    # Openclatura puts nothing between the molecules of a mixture, as in "water water"
    is_mixture = len(pieces) > 1 and not any(_is_ion(piece) for piece in pieces)
    if len(names) == 2 and not replies["orthonym"]["is_preferred"] and not is_mixture:
        names.sort(key=_count_faults)
    if names:
        yield names
    if failure:
        raise failure


def _count_faults(name: str) -> tuple[bool, int]:
    """Say how awkward a name is, for comparing two names of the same molecule."""
    groups = enumerate(_PRINCIPAL_GROUPS)
    rank = next((i for i, group in groups if group.search(name)), len(_PRINCIPAL_GROUPS))
    return bool(_AWKWARD.search(name)), rank


def _split_salt(smiles: str) -> tuple[str, str] | None:
    """Split a salt such as CN.Cl.O into CN and "hydrochloride monohydrate".

    That is how chemists name the acid and the water in a salt, but the programs often do not.
    """
    pieces = [piece for piece in smiles.split(".") if piece != "O"]
    waters = len(smiles.split(".")) - len(pieces)
    acids = [piece for piece in pieces if piece in _HYDROHALIDES]
    others = [piece for piece in pieces if piece not in _HYDROHALIDES]
    endings = []
    if len(others) == 1 and _is_base(others[0]) and len(set(acids)) == 1 and len(acids) <= 4:
        pieces = others
        multiple = "" if len(acids) == 1 else _MULTIPLES[len(acids) - 1]
        endings.append(multiple + _HYDROHALIDES[acids[0]])
    elif not any(_CHARGE.search(piece) for piece in pieces):
        return None  # next to an ordinary molecule, IUPAC calls water "—water (1/1)"
    if 0 < waters <= len(_MULTIPLES):
        endings.append(_MULTIPLES[waters - 1] + "hydrate")
    elif waters:
        return None
    return (".".join(pieces), " ".join(endings)) if endings else None


def _is_base(smiles: str) -> bool:
    """Find out if this could form a salt with an acid. Nearly all such molecules have nitrogen."""
    return bool(_NITROGEN.search(smiles)) and not _is_ion(smiles)


def _is_ion(smiles: str) -> bool:
    return sum(int(sign + (number or "1")) for sign, number in _CHARGE.findall(smiles)) != 0
