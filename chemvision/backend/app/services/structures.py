"""Checking and drawing molecules with RDKit.

Call this from a worker process only. RDKit needs minutes to draw a molecule of a few thousand atoms,
and it holds Python's global lock while it works.
"""

import re
from dataclasses import dataclass

from rdkit import Chem, RDLogger
from rdkit.Chem import rdCIPLabeler
from rdkit.Chem.Draw import rdMolDraw2D
from rdkit.Chem.MolStandardize import rdMolStandardize

# A plain chain takes about 0.3 s to draw at 500 atoms, 3 s at 1,000 and 23 s at 2,000. Proteins,
# sugars and strands of DNA or RNA are slower: 1 to 4 s at 430 to 500 atoms, so some of them are over
# the time limit
MAX_ATOMS = 500
DRAWING_WIDTH = 480
DRAWING_HEIGHT = 320
MAX_LABEL_STEPS = 250_000  # about 0.2 s

# RDKit's own colours for these elements are too pale to read on white. By atomic number, as RGB
ATOM_COLORS = {
    8: (0.85, 0.0, 0.0),
    9: (0.0, 0.45, 0.45),
    15: (0.7, 0.3, 0.0),
    16: (0.5, 0.42, 0.0),
    17: (0.0, 0.5, 0.0),
}

# Hydrogen, the noble gases, and what is right of the line from boron to astatine
_NON_METALS = {1, 2, *range(5, 11), *range(14, 19), *range(32, 37), *range(52, 55), 85, 86}

# A sugar with an open chain that could close to a ring of five or six atoms
_OPEN_SUGARS = [
    Chem.MolFromSmarts("O=[CH]!@[CH2,CH]!@[CH]([OH])!@[CH]([OH])!@[#6]"),  # like glucose
    Chem.MolFromSmarts("[OH][CH2]!@C(=O)!@[CH]([OH])!@[CH]([OH])!@[#6]"),  # like fructose
]

RDLogger.DisableLog("rdApp.*")  # type: ignore[attr-defined]


class InvalidMoleculeError(ValueError):
    """The SMILES does not describe a valid molecule."""


class TooManyAtomsError(ValueError):
    """The molecule is larger than MAX_ATOMS."""


@dataclass(frozen=True)
class Structure:
    """A molecule that RDKit has accepted."""

    smiles: str
    inchikey: str | None
    svg: str


def describe(smiles: str) -> Structure:
    """Check a SMILES string and return it in canonical form, with an InChIKey and a drawing."""
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None or molecule.GetNumAtoms() == 0:
        raise InvalidMoleculeError(smiles)
    if molecule.GetNumAtoms() > MAX_ATOMS:
        raise TooManyAtomsError(f"{molecule.GetNumAtoms()} atoms")

    return Structure(
        smiles=Chem.MolToSmiles(molecule),
        # Empty for molecules InChI cannot describe, such as polymer units
        inchikey=Chem.MolToInchiKey(molecule) or None,  # type: ignore[no-untyped-call]
        svg=_draw(molecule),
    )


def is_same_molecule(first: str, second: str) -> bool:
    """Find out if two SMILES describe exactly the same molecule.

    Charges, isotopes, the arrangement in space and the place of every hydrogen atom have to be the
    same. The only thing that does not count is the style of drawing, as in S=O and [S+][O-].
    """
    style = _in_one_style(first)
    return style is not None and style == _in_one_style(second)


def _in_one_style(smiles: str) -> str | None:
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        return None
    molecule = rdMolStandardize.Normalizer().normalize(molecule)
    # Writing it once is not always enough: the text can change when it is read again
    return str(Chem.CanonSmiles(Chem.MolToSmiles(molecule)))  # type: ignore[no-untyped-call]


def is_same_skeleton(first: str, second: str) -> bool:
    """Find out if two molecules have the same atoms and bonds.

    Charges, isotopes, the arrangement in space and the exact place of mobile hydrogen atoms do not
    count.
    """
    if first == second:
        return True
    keys = []
    for smiles in (first, second):
        molecule = Chem.MolFromSmiles(smiles)
        key = Chem.MolToInchiKey(molecule) if molecule else ""  # type: ignore[no-untyped-call]
        keys.append(key.partition("-")[0])
    return bool(keys[0]) and keys[0] == keys[1]


def is_same_substance(first: str, second: str) -> bool:
    """Find out if two SMILES describe the same skeleton, or the same salt or metal compound.

    One source draws zinc oxide with a bond, another with ions. So if there is a metal, its bonds do
    not count, but the pieces around it have to be the same. The water in a solid does not count.
    """
    first, second = _without_water(first), _without_water(second)
    if not _has_same_pieces(first, second):
        return False
    # A hydrogen more or less changes the charge of the metal, as in iron(II) and iron(III) sulfate
    return not _has_metal(first) or _count_hydrogens(first) == _count_hydrogens(second)


def completes_salt(smiles: str, other: str) -> bool:
    """Find out if a SMILES describes a salt properly, and the other one leaves it unfinished.

    OPSIN reads "saccharin sodium" as saccharin next to sodium, the metal.
    """
    return (
        _is_unfinished_salt(other)
        and not _is_unfinished_salt(smiles)
        and _has_same_pieces(_without_water(smiles), _without_water(other))
    )


def _is_unfinished_salt(smiles: str) -> bool:
    if "." not in smiles:
        return False
    molecule = Chem.MolFromSmiles(smiles)
    return Chem.GetFormalCharge(molecule) != 0 or any(
        _is_metal(atom) and not (atom.GetFormalCharge() or atom.GetDegree() or atom.GetTotalNumHs())
        for atom in molecule.GetAtoms()
    )


def _has_same_pieces(first: str, second: str) -> bool:
    if is_same_skeleton(first, second):
        return True
    pieces = _pieces_around_metals(first)
    return pieces is not None and pieces == _pieces_around_metals(second)


def _without_water(smiles: str) -> str:
    return ".".join(piece for piece in smiles.split(".") if piece != "O") or smiles


def _pieces_around_metals(smiles: str) -> list[str] | None:
    """Take a molecule apart at its metal atoms. None if it has no metal.

    Charges, the kinds of bonds, and hydrogen atoms that are not on carbon are left out.
    """
    if not _has_metal(smiles):
        return None

    molecule = Chem.MolFromSmiles(smiles)
    pieces = Chem.RWMol()
    for atom in molecule.GetAtoms():
        piece = Chem.Atom(atom.GetAtomicNum())
        piece.SetIsotope(atom.GetIsotope())
        piece.SetNoImplicit(True)
        if atom.GetAtomicNum() == 6:
            piece.SetNumExplicitHs(atom.GetTotalNumHs())
        pieces.AddAtom(piece)
    for bond in molecule.GetBonds():
        if not (_is_metal(bond.GetBeginAtom()) or _is_metal(bond.GetEndAtom())):
            pieces.AddBond(bond.GetBeginAtomIdx(), bond.GetEndAtomIdx(), Chem.BondType.SINGLE)
    # The hydrogen atoms on carbon tell a double bond from a single one
    return sorted(
        piece
        for piece in Chem.MolToSmiles(pieces, allHsExplicit=True).split(".")
        if piece != "[H]"  # a hydride
    )


def _has_metal(smiles: str) -> bool:
    molecule = Chem.MolFromSmiles(smiles)
    return molecule is not None and any(_is_metal(atom) for atom in molecule.GetAtoms())


def _is_metal(atom: Chem.Atom) -> bool:
    return atom.GetAtomicNum() not in _NON_METALS


def _count_hydrogens(smiles: str) -> int:
    atoms = Chem.AddHs(Chem.MolFromSmiles(smiles)).GetAtoms()
    return sum(atom.GetAtomicNum() == 1 for atom in atoms)


def net_charge(smiles: str) -> int:
    """Add up the charges of a molecule."""
    return Chem.GetFormalCharge(Chem.MolFromSmiles(smiles))


def count_centers(smiles: str) -> int:
    """Count the atoms whose arrangement in space the SMILES describes."""
    return len(re.findall("@+", smiles))


def has_open_center(smiles: str) -> bool:
    """Find out if the SMILES leaves the arrangement of an atom in space open."""
    centers = Chem.FindMolChiralCenters(  # type: ignore[no-untyped-call]
        Chem.MolFromSmiles(smiles), includeUnassigned=True, useLegacyImplementation=False
    )
    return any(label == "?" for _, label in centers)


def is_open_sugar(smiles: str) -> bool:
    """Find out if this is the open chain of a sugar that is mostly a ring in water."""
    molecule = Chem.MolFromSmiles(smiles)
    return any(molecule.HasSubstructMatch(pattern) for pattern in _OPEN_SUGARS)


def has_free_valence(smiles: str) -> bool:
    """Find out if an atom could still form a bond. Single atoms and metals do not count."""
    molecule = Chem.MolFromSmiles(smiles)
    return any(
        atom.GetNumRadicalElectrons() and atom.GetDegree() and not _is_metal(atom)
        for atom in molecule.GetAtoms()
    )


def is_chiral(smiles: str) -> bool:
    """Find out if a molecule, as written, differs from its mirror image."""
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        return False
    mirror_image = Chem.Mol(molecule)
    for atom in mirror_image.GetAtoms():
        atom.InvertChirality()
    canonical = Chem.CanonSmiles(Chem.MolToSmiles(molecule))  # type: ignore[no-untyped-call]
    mirrored = Chem.CanonSmiles(Chem.MolToSmiles(mirror_image))  # type: ignore[no-untyped-call]
    return bool(canonical != mirrored)


def _draw(molecule: Chem.Mol) -> str:
    # RDKit's default labels are wrong for some molecules, such as all sulfoxides
    try:
        rdCIPLabeler.AssignCIPLabels(molecule, maxRecursiveIterations=MAX_LABEL_STEPS)
    except RuntimeError:
        pass  # too complex: this leaves the molecule without labels, not with wrong ones

    drawer = rdMolDraw2D.MolDraw2DSVG(DRAWING_WIDTH, DRAWING_HEIGHT)
    options = drawer.drawOptions()
    # R/S and E/Z labels, so the drawing can be compared with the name
    options.addStereoAnnotation = True  # type: ignore[assignment]
    # Do not circle atoms that are close together: in red, the marks look like part of the molecule
    options.flagCloseContactsDist = -1  # type: ignore[assignment]
    options.updateAtomPalette(ATOM_COLORS)
    # The water molecules of a hydrate overlap if their letters are large
    if sum(len(fragment) == 1 for fragment in Chem.GetMolFrags(molecule)) > 2:
        options.maxFontSize = 16  # type: ignore[assignment]
    rdMolDraw2D.PrepareAndDrawMolecule(drawer, molecule)
    drawer.FinishDrawing()
    return drawer.GetDrawingText()
