"""Checking and drawing molecules with RDKit.

Call this from a worker process only. RDKit needs minutes to draw a molecule of a few thousand atoms,
and it holds Python's global lock while it works.
"""

from dataclasses import dataclass

from rdkit import Chem, RDLogger
from rdkit.Chem import rdCIPLabeler
from rdkit.Chem.Draw import rdMolDraw2D

# Drawing takes 0.3 s at 500 atoms, 3 s at 1,000 and 23 s at 2,000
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


def is_same_skeleton(first: str, second: str) -> bool:
    """Find out if two molecules have the same atoms and bonds.

    Charges, the arrangement in space and the exact place of mobile hydrogen atoms do not count.
    """
    if first == second:
        return True
    keys = []
    for smiles in (first, second):
        molecule = Chem.MolFromSmiles(smiles)
        key = Chem.MolToInchiKey(molecule) if molecule else ""  # type: ignore[no-untyped-call]
        keys.append(key.partition("-")[0])
    return bool(keys[0]) and keys[0] == keys[1]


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
