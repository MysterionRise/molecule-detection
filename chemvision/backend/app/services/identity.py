"""Finding out if two SMILES mean exactly the same molecule, for checking a name.

Call this from a worker process only, like structures.py. RDKit forgets some details of a SMILES without
a word, and a check cannot miss what it never sees. So this also reads them itself.
"""

from rdkit import Chem
from rdkit.Chem import rdMolDescriptors
from rdkit.Chem.MolStandardize import rdMolStandardize

from app.services.structures import is_metal

# Bring atoms and bonds that people draw in several ways into one of them. RDKit does this for nitrogen with
# five bonds, as in CN(=O)=O, when it reads a SMILES. It has a longer list of its own for the rest, but some
# of those rules also remove the E or Z of a double bond
_STYLES = {
    "sulfone": "[S+2:1]([O-:2])([O-:3])>>[S+0:1](=[O-0:2])(=[O-0:3])",
    "sulfoxide": "[!O:1][S,Se;+1;D3:2]([O-:3])[!O:4]>>[*:1][*+0:2](=[O-0:3])[*:4]",
    "phosphorus with two =O": "[P,As,Sb;+1;D3:1](=[O,S,Se,Te:2])[O,S,Se,Te;-1:3]>>[*+0:1](=[*:2])=[*+0:3]",
    "phosphate": "[P+;D4:1][O,S,Se,Te;-1:2]>>[*+0:1]=[*+0:2]",
    "azide with a triple bond": "[*:1][N-:2][N+:3]#[N:4]>>[*:1][N+0:2]=[N+:3]=[N-:4]",
    "diazo with a triple bond": "[#6-:1][N+:2]#[N:3]>>[#6+0:1]=[N+:2]=[N-:3]",
    "ion of a thioacid": "[S,Se;-1:1][C,P,S:2]=[O;+0:3]>>[*+0:1]=[*:2][O-:3]",
}
_ONE_STYLE = rdMolStandardize.NormalizerFromData(
    "".join(f"{name}\t{rule}\n" for name, rule in _STYLES.items()),
    rdMolStandardize.CleanupParameters(),
)
_SAME_PIECES = {"[HH]": "[H][H]", "[C]=O": "[C-]#[O+]"}
_HALIDES = {"[F-]": "F", "[Cl-]": "Cl", "[Br-]": "Br", "[I-]": "I"}

_HALIDE_OR_HYDROXIDE = Chem.MolFromSmarts("[$([F,Cl,Br,I;H0]),OH1;D1;+0]-*")
_ANTIMONY = 51
_PYRAMIDS = {51, 52, 83}  # Sb, Te and Bi


def is_same_molecule(first: str, second: str) -> bool:
    """Find out if two SMILES describe exactly the same molecule.

    Charges, isotopes, the arrangement in space and the place of every hydrogen atom have to be the
    same. The only thing that does not count is the style of drawing: see in_one_style.
    """
    style = in_one_style(first)
    return style is not None and style == in_one_style(second)


def in_one_style(smiles: str) -> str | None:
    """Write a molecule so that the style of drawing makes no difference, as in S=O and [S+][O-].

    Returns None if the SMILES is not valid.
    """
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        return None
    for atom in molecule.GetAtoms():
        if atom.GetAtomicNum():  # on a "*", the number says which open end it is
            atom.SetAtomMapNum(0)
    _clear_fixed_nitrogens(molecule)
    molecule = _ONE_STYLE.normalize(_split_metal_halides(molecule))
    # Writing it once is not always enough: the text can change when it is read again
    molecule = Chem.MolFromSmiles(Chem.MolToSmiles(molecule))
    if molecule is None:
        return None
    canonical = Chem.MolToSmiles(molecule)

    pieces = [_SAME_PIECES.get(piece, piece) for piece in canonical.split(".")]
    for halide, acid in _HALIDES.items():  # HCl as [H+].[Cl-]
        while "[H+]" in pieces and halide in pieces:
            pieces.remove("[H+]")
            pieces[pieces.index(halide)] = acid
    return ".".join(sorted(pieces))


def _split_metal_halides(molecule: Chem.Mol) -> Chem.Mol:
    """Draw a metal with nothing but halides and hydroxides around it as ions, as in Cl[Cu]Cl."""
    ligands = {index for index, _ in molecule.GetSubstructMatches(_HALIDE_OR_HYDROXIDE)}
    ions = Chem.RWMol(molecule)
    for metal in ions.GetAtoms():
        around = [atom.GetIdx() for atom in metal.GetNeighbors()]
        if (
            is_metal(metal)
            and metal.GetAtomicNum() not in (0, _ANTIMONY)  # SbCl3 is called trichlorostibane
            and not metal.GetFormalCharge()
            and not metal.GetTotalNumHs()
            and not metal.GetChiralTag()  # ions have no arrangement
            and ligands.issuperset(around)
        ):
            for index in around:
                ions.RemoveBond(metal.GetIdx(), index)
                ions.GetAtomWithIdx(index).SetFormalCharge(-1)
            metal.SetFormalCharge(len(around))
    Chem.SanitizeMol(ions)
    return ions.GetMol()


def _clear_fixed_nitrogens(molecule: Chem.Mol) -> None:
    """Remove the @ of nitrogen atoms if another atom already says which way they point."""
    for atom in molecule.GetAtoms():
        is_neutral_nitrogen = atom.GetAtomicNum() == 7 and not atom.GetFormalCharge()
        if is_neutral_nitrogen and atom.GetChiralTag() and _is_held_in_place(atom):
            atom.SetChiralTag(Chem.ChiralType.CHI_UNSPECIFIED)


def _is_held_in_place(nitrogen: Chem.Atom) -> bool:
    """Find out if a nitrogen atom is in a small cage with a marked atom at the other end, as in quinine.

    Three chains connect the two ends. Both ends have to point outwards, so one mark says it all.
    """
    molecule = nitrogen.GetOwningMol()
    rings = [set(ring) for ring in molecule.GetRingInfo().AtomRings() if len(ring) <= 8]
    for other in molecule.GetAtoms():
        ends = {nitrogen.GetIdx(), other.GetIdx()}
        cage = set().union(*(ring for ring in rings if ends <= ring))
        if (
            other.GetAtomicNum() != 7
            and other.GetChiralTag()
            and not molecule.GetBondBetweenAtoms(*ends)
            and all(
                sum(neighbor.GetIdx() in cage for neighbor in end.GetNeighbors()) == 3
                for end in (nitrogen, other)
            )
        ):
            return True
    return False


def without_hydrogen_atoms(smiles: str) -> str:
    """Write a SMILES again without its "[H]".

    When RDKit removes them, it turns some double bonds in rings around, as in [H]/C1=C(/[H])CCCCCC1.
    Only the marks / and \\ are wrong, so have them written anew.
    """
    if "[H" not in smiles or "*" in smiles:
        return smiles
    molecule = Chem.MolFromSmiles(smiles, _keep_everything())
    if molecule is None:
        return smiles
    molecule = Chem.RemoveHs(molecule)
    for bond in molecule.GetBonds():
        bond.SetBondDir(Chem.BondDir.NONE)
    Chem.SetDoubleBondNeighborDirections(molecule)
    return Chem.MolToSmiles(molecule)


def has_unreadable_stereo(smiles: str) -> bool:
    """Find out if RDKit ignores a part of what a valid SMILES says about the arrangement in space."""
    molecule = Chem.MolFromSmiles(smiles, _keep_everything(sanitize=False))
    return (
        _has_marked_allene(molecule)
        or _has_twisted_ring(molecule)
        or _has_marked_cage(molecule)
        or _has_lost_mark(smiles, molecule)
        or _invents_double_bond(smiles)
        or _is_better_known_to_new_method(smiles)
    )


def _keep_everything(sanitize: bool = True) -> Chem.SmilesParserParams:
    parameters = Chem.SmilesParserParams()
    parameters.removeHs = False  # type: ignore[assignment]
    parameters.sanitize = sanitize  # type: ignore[assignment]
    return parameters


def _has_marked_allene(molecule: Chem.Mol) -> bool:
    """Look for marks at double bonds in a row.

    The two ends of C=C=C can be arranged like the four corners of a carbon atom, and the two ends of
    C=C=C=C like those of one double bond.
    """
    inner = {
        atom.GetIdx()
        for atom in molecule.GetAtoms()
        if [bond.GetBondType() for bond in atom.GetBonds()] == [Chem.BondType.DOUBLE] * 2
    }
    if any(molecule.GetAtomWithIdx(index).GetChiralTag() for index in inner):
        return True
    for bond in molecule.GetBonds():
        middle = {bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()}
        if middle <= inner:
            ends = [
                neighbor
                for index in middle
                for neighbor in molecule.GetAtomWithIdx(index).GetNeighbors()
                if neighbor.GetIdx() not in middle
            ]
            if all(any(b.GetBondDir() for b in end.GetBonds()) for end in ends):
                return True
    return False


def _has_twisted_ring(molecule: Chem.Mol) -> bool:
    """Look for a ring of seven atoms in which a double bond has the marks of E.

    RDKit takes the double bonds of all rings up to this size for Z. Smaller rings are really like that:
    marks next to them belong to another double bond.
    """
    Chem.GetSymmSSSR(molecule)
    rings = [set(ring) for ring in molecule.GetRingInfo().AtomRings() if len(ring) == 7]
    for bond in molecule.GetBonds():
        ends = [bond.GetBeginAtom(), bond.GetEndAtom()]
        if bond.GetBondType() != Chem.BondType.DOUBLE:
            continue
        for ring in rings:
            if ring.issuperset(end.GetIdx() for end in ends):
                sides = {_find_side_of_ring(end, ring) for end in ends}
                if sides == {"up", "down"}:
                    return True
    return False


def _find_side_of_ring(atom: Chem.Atom, ring: set[int]) -> str | None:
    """Read the / or \\ at one end of a double bond. Returns None if there is none."""
    for bond in atom.GetBonds():
        if bond.GetBondDir() in (Chem.BondDir.ENDUPRIGHT, Chem.BondDir.ENDDOWNRIGHT):
            goes_up = bond.GetBondDir() == Chem.BondDir.ENDUPRIGHT
            if bond.GetEndAtomIdx() == atom.GetIdx():
                goes_up = not goes_up
            # A group on the ring is on the other side
            if bond.GetOtherAtomIdx(atom.GetIdx()) not in ring:
                goes_up = not goes_up
            return "up" if goes_up else "down"
    return None


def _has_marked_cage(molecule: Chem.Mol) -> bool:
    """Look for marks on a nitrogen atom that is in a cage and on a benzene ring, as in Tröger's base.

    RDKit thinks that it can flip, like other nitrogen atoms on a benzene ring.
    """
    marked = {atom.GetIdx() for atom in molecule.GetAtoms() if atom.GetChiralTag()}
    molecule = Chem.Mol(molecule)
    Chem.SanitizeMol(molecule)
    corners: list[int] = []
    rdMolDescriptors.CalcNumBridgeheadAtoms(molecule, corners)  # type: ignore[arg-type]
    for index in marked.intersection(corners):
        atom = molecule.GetAtomWithIdx(index)
        if atom.GetAtomicNum() == 7 and not (atom.GetChiralTag() or _is_held_in_place(atom)):
            return True
    return False


def _has_lost_mark(smiles: str, unchanged: Chem.Mol) -> bool:
    """Look for marks that RDKit drops although the mirror image is another molecule.

    It does that for Te, Sb and Bi with three neighbors, and where two equal halves share one atom, as in
    1,7-dioxaspiro[5.5]undecane.
    """
    molecule = Chem.MolFromSmiles(smiles, _keep_everything())
    ranks = list(Chem.CanonicalRankAtoms(molecule, breakTies=False, includeChirality=True))
    rings = [set(ring) for ring in molecule.GetRingInfo().AtomRings()]
    for before, atom in zip(unchanged.GetAtoms(), molecule.GetAtoms(), strict=True):
        if not before.GetChiralTag() or atom.GetChiralTag():
            continue
        around = {neighbor.GetIdx() for neighbor in atom.GetNeighbors()}
        kinds = sorted(ranks[index] for index in around)
        if atom.GetAtomicNum() in _PYRAMIDS and len(set(kinds)) == len(kinds) == 3:
            return True
        if len(kinds) == 4 and kinds[0] == kinds[1] != kinds[2] == kinds[3]:
            if any(
                atom.GetIdx() in ring and len({ranks[index] for index in ring & around}) == 2
                for ring in rings
            ):
                return True
    return False


def _invents_double_bond(smiles: str) -> bool:
    """Find out if a double bond without marks gets some when "[H]" is removed.

    In C=C-C=C-C=C, the marks for the outer ones also apply to the one in the middle.
    """
    if "[H" not in smiles:
        return False
    before = Chem.MolFromSmiles(smiles, _keep_everything())
    after = Chem.MolFromSmiles(without_hydrogen_atoms(smiles))
    return _count_arranged_bonds(after) > _count_arranged_bonds(before)


def _is_better_known_to_new_method(smiles: str) -> bool:
    """RDKit's newer method knows a few more cases, such as 4-methylcyclohexylidene."""
    known = _count_arranged(Chem.MolFromSmiles(smiles))
    Chem.SetUseLegacyStereoPerception(False)
    try:
        molecule = Chem.MolFromSmiles(smiles)
        _clear_fixed_nitrogens(molecule)
        return _count_arranged(Chem.MolFromSmiles(Chem.MolToSmiles(molecule))) > known
    finally:
        Chem.SetUseLegacyStereoPerception(True)


def _count_arranged(molecule: Chem.Mol) -> int:
    """Count the atoms and double bonds whose arrangement in space is known."""
    atoms = sum(bool(atom.GetChiralTag()) for atom in molecule.GetAtoms())
    return atoms + _count_arranged_bonds(molecule)


def _count_arranged_bonds(molecule: Chem.Mol) -> int:
    return sum(bond.GetStereo() > Chem.BondStereo.STEREOANY for bond in molecule.GetBonds())
