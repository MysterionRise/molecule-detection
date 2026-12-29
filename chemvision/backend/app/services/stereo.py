"""Find what a name says about the arrangement of atoms in space that SMILES does not show.

SMILES can only describe one specific arrangement, or leave it open. So "rac-", "rel-" and similar
parts of a name get lost, and the result looks the same as for a name without them.
"""

import re
from collections.abc import Callable

from app.services.structures import count_centers, has_open_center, is_chiral, net_charge
from app.services.synonyms import plain_dashes

_CIS_TRANS = re.compile(r"\b(?:cis|trans)(?:,(?:cis|trans))*-", re.IGNORECASE)
_RACEMIC_SIGN = re.compile(r"\(\+/?-\)")
_RACEMIC_WORD = re.compile(r"\b(?:rac|DL|dl)-")
# How ChEBI writes it. "DL-473" is a code
_RACEMIC = re.compile(
    r"±|\(\+/?-\)|\bdl-(?!\d\d+\b(?!-))|\brac-|\bracemic\b|\(rs\)-|, dl$", re.IGNORECASE
)
# In "(R,S)-darolutamide" it means one molecule, with two centers
_RACEMIC_IF_OPEN = re.compile(r"\(R,S\)-", re.IGNORECASE)
_SIGN = re.compile(r"\([+-]\)")
# In "Na(+)" it is a charge
_ROTATION = re.compile(r"(?:(?<![^\s,(\[-])|\b[DLRS])(\([+-]\))", re.IGNORECASE)
_LETTERS = re.compile(r"\([\d,]*[RS](?:,[\d,]*[RS])*\)-|\b[DL](?:-(?!\d\d)|\()")


def find_unshown_stereo(
    name: str,
    extended_smiles: str,
    ignored: list[str],
    parse: Callable[[str], str | None],
) -> list[list[str]]:
    """Return pairs of a kind and a detail. Only OPTICAL_ROTATION and UNKNOWN have a detail.

    Args:
        name: the name, as given to OPSIN.
        extended_smiles: OPSIN's extended output, for example "C[C@H](CC)O |$_AV:1;2;3;4;O$,r|".
        ignored: OPSIN's messages about parts of the name that it left out.
        parse: converts another name to SMILES.
    """
    name = plain_dashes(name)
    smiles, _, extension = extended_smiles.partition(" |")
    # Without the atom labels, which stand between dollar signs
    flags = re.sub(r"\$[^$]*\$", "", extension.rstrip("|")).split(",")
    found: list[list[str]] = []

    several_centers = any(message.startswith("More than one undefined") for message in ignored)
    if "r" in flags:
        racemic = is_chiral(smiles)  # otherwise the mirror images are one and the same molecule
    else:
        racemic = (
            any(flag.startswith("&") for flag in flags)
            or any(_RACEMIC_SIGN.search(message) for message in ignored)
            or _RACEMIC_WORD.search(name) is not None
        )
    if racemic:
        found.append(["RACEMIC", ""])

    if any(re.match(r"o\d+:", flag) for flag in flags):
        relative = is_chiral(smiles)
    else:
        relative = several_centers and not racemic
        relative = relative or (not racemic and _is_only_cis_trans(name, smiles, parse))
    if relative:
        found.append(["RELATIVE", ""])

    # A twist around a bond, as in BINOL
    if any(flag.startswith(("wU:", "wD:")) for flag in flags):
        found.append(["AXIAL", ""])

    for message in ignored:
        if message.startswith("Optical rotation"):
            # In "(R)-(+)-limonene", the letter says it all
            is_clear = _LETTERS.search(name) and not has_open_center(smiles)
            if not (is_clear or _RACEMIC_SIGN.search(message)):
                found.append(["OPTICAL_ROTATION", message.rpartition(": ")[2]])
        elif not message.startswith("More than one undefined"):
            found.append(["UNKNOWN", message])
    return found


def find_unshown_stereo_in_synonym(name: str, smiles: str) -> list[list[str]]:
    """Do the same for a name that was looked up, so that OPSIN has not taken it apart."""
    name = plain_dashes(name)
    if _RACEMIC.search(name):
        return [["RACEMIC", ""]]
    if count_centers(smiles) == 0:
        if _RACEMIC_IF_OPEN.match(name):
            return [["RACEMIC", ""]]
        sign = _ROTATION.search(name)
        # At the end of the name of an ion, it is the charge
        if sign and not (sign.end() == len(name) and net_charge(smiles)):
            return [["OPTICAL_ROTATION", sign[1]]]
        if _LETTERS.match(name):
            return [["UNSHOWN", ""]]
    return []


def depends_on_sign(name: str, ignored_signs: list[str]) -> bool:
    """Find out if only (+) or (-) says which mirror image the name means. OPSIN ignores these."""
    has_sign = any(_SIGN.search(plain_dashes(sign)) for sign in ignored_signs)
    return has_sign and not _LETTERS.search(plain_dashes(name))


def _is_only_cis_trans(name: str, smiles: str, parse: Callable[[str], str | None]) -> bool:
    """Find out if "cis" or "trans" is all that the name says about a molecule with a mirror image.

    "trans-1,2-dibromocyclohexane" fits two mirror images, and OPSIN returns one without a warning.
    """
    if not _CIS_TRANS.search(name) or not is_chiral(smiles):
        return False
    rest = parse(_CIS_TRANS.sub("", name))
    return rest is not None and "@" not in rest
