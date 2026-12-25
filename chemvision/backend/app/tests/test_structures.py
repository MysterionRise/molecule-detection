"""Tests for checking and drawing molecules."""

import re
from xml.etree import ElementTree

import pytest
from rdkit.Chem.Draw import rdMolDraw2D

from app.services import structures
from app.services.structures import (
    MAX_ATOMS,
    InvalidMoleculeError,
    TooManyAtomsError,
    completes_salt,
    count_centers,
    describe,
    has_free_valence,
    has_open_center,
    is_chiral,
    is_open_sugar,
    is_same_skeleton,
    is_same_substance,
)


@pytest.mark.parametrize("spelling", ["OCC", "C(C)O", "[CH3][CH2][OH]"])
def test_different_spellings_give_the_same_molecule(spelling: str) -> None:
    structure = describe(spelling)
    assert structure.smiles == "CCO"
    assert structure.inchikey == "LFQSCWFLJHTTHZ-UHFFFAOYSA-N"


def test_drawing_is_an_svg_image() -> None:
    root = ElementTree.fromstring(describe("c1ccccc1O").svg)
    assert root.tag == "{http://www.w3.org/2000/svg}svg"
    assert len(root.findall("{http://www.w3.org/2000/svg}path")) > 5


@pytest.mark.parametrize(
    ("smiles", "labels"),
    [
        ("CC[C@@H](C)O", ["R"]),
        ("CCC(C)O", []),
        ("C/C=C/C", ["E"]),
        # RDKit's default labels are the opposite for these two
        ("C#C[C@@H](O)c1ccccc1", ["R"]),
        ("CC(C)(C)[S@@](N)=O", ["S"]),
    ],
)
def test_stereochemistry_labels(
    smiles: str, labels: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The labels are shapes in the real drawing. Here they are drawn as text, to read them."""
    drawer = rdMolDraw2D.MolDraw2DSVG
    monkeypatch.setattr(
        rdMolDraw2D,
        "MolDraw2DSVG",
        lambda width, height: drawer(width, height, -1, -1, True),
    )
    text = "".join(re.findall(r"<text[^>]*>(.)</text>", describe(smiles).svg))
    assert re.findall(r"\((\w)\)", text) == labels


def test_labels_of_a_complex_molecule_are_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(structures, "MAX_LABEL_STEPS", 1)
    assert "<svg" in describe("C#C[C@@H](O)c1ccccc1").svg


@pytest.mark.parametrize(
    ("smiles", "expected"),
    [
        ("CC[C@@H](C)O", True),
        ("CCC(C)O", False),
        ("C[C@H]([C@H](C)O)O", False),
        ("C[C@@H]([C@H](C)O)O", True),
        ("C/C=C/C", False),
        ("not smiles", False),
    ],
)
def test_is_chiral(smiles: str, expected: bool) -> None:
    assert is_chiral(smiles) is expected


def test_colors_are_readable_on_white() -> None:
    """At least 4.5:1, the contrast that WCAG asks for."""

    def luminance(color: str) -> float:
        channels = [int(color[start : start + 2], 16) / 255 for start in (1, 3, 5)]
        red, green, blue = [
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
        ]
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    svg = describe("OCC(F)(Cl)C(Br)(I)CSCP(N)C").svg
    colors = set(re.findall(r"#[0-9A-F]{6}", svg)) - {"#FFFFFF"}
    assert len(colors) >= 8
    for color in colors:
        assert 1.05 / (luminance(color) + 0.05) >= 4.5, color


def test_carbon_chain_is_drawn_in_black_only() -> None:
    """RDKit marks atoms that are close together in red, the colour of oxygen."""
    svg = describe("C" * 200).svg
    assert set(re.findall(r"#[0-9A-F]{6}", svg)) == {"#000000", "#FFFFFF"}


@pytest.mark.parametrize("smiles", ["", "not smiles", "C(C)(C)(C)(C)C", "c1ccccc"])
def test_invalid_molecules(smiles: str) -> None:
    with pytest.raises(InvalidMoleculeError):
        describe(smiles)


def test_size_limit() -> None:
    assert describe("C" * MAX_ATOMS).svg
    with pytest.raises(TooManyAtomsError):
        describe("C" * (MAX_ATOMS + 1))


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("CCO", "OCC", True),
        ("CCO", "COC", False),
        ("C[C@H](N)C(=O)O", "CC([NH3+])C(=O)[O-]", True),  # charges and stereochemistry
        ("Oc1ccccn1", "O=c1cccc[nH]1", True),  # a hydrogen that moves around
        ("CCO", "[13CH3]CO", True),
        ("CC(=O)O", "CC(=O)[O-].[Na+]", False),
        ("not smiles", "CCO", False),
        ("[*]CC[*]", "[*]CCC[*]", False),  # InChI cannot describe either of them
    ],
)
def test_is_same_skeleton(first: str, second: str, expected: bool) -> None:
    assert is_same_skeleton(first, second) is expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("O=[Zn]", "[O-2].[Zn+2]", True),
        ("O=[Fe]O[Fe]=O", "[Fe+3].[Fe+3].[O-2].[O-2].[O-2]", True),
        ("O=[Fe]", "[Fe+3].[Fe+3].[O-2].[O-2].[O-2]", False),
        ("c1cc[cH-]c1.c1cc[cH-]c1.[Fe+2]", "[CH-]1C=CC=C1.[CH-]1C=CC=C1.[Fe+2]", True),
        ("O=C([O-])c1ccc(N)cc1.[K+]", "O=C([O-])c1ccccc1N.[K+]", False),  # 4-amino and 2-amino
        ("C=CC(=O)[O-].[Na+]", "CCC(=O)[O-].[Na+]", False),  # acrylate and propionate
        ("Cl[Al](Cl)Cl", "O.O.O.O.O.O.[Al+3].[Cl-].[Cl-].[Cl-]", True),
        ("OCC.O", "CCO", True),
        ("O", "O", True),
        ("O", "CCO.O", False),
        ("CCO", "COC", False),
        ("[Na+].[Cl-]", "CCO", False),
        ("not smiles", "[Na+].[Cl-]", False),
        ("CC(=O)C(=O)[O-].[Na+]", "CC(O)C(=O)[O-].[Na+]", False),  # pyruvate and lactate
        ("CC#CC(=O)[O-].[Na+]", "CCCC(=O)[O-].[Na+]", False),  # butynoate and butyrate
        ("[LiH]", "[H-].[Li+]", True),
        ("CCC[CH2][Sn]", "CCC[CH2][SnH3]", False),
        ("O=S(=O)([O-])[O-].[Fe+2]", "O=S(=O)([O-])O.[Fe+]", False),
        ("Oc1ccccc1.[Na]", "[Na+].[O-]c1ccccc1", False),
    ],
)
def test_is_same_substance(first: str, second: str, expected: bool) -> None:
    assert is_same_substance(first, second) is expected
    assert is_same_substance(second, first) is expected


@pytest.mark.parametrize(
    ("smiles", "other", "expected"),
    [
        ("[Na+].[O-]c1ccccc1", "Oc1ccccc1.[Na]", True),
        ("[Na+].[O-]c1ccccc1.O", "Oc1ccccc1.[Na]", True),
        ("[Na+].[O-]c1ccccc1", "Oc1ccccc1.[Na+]", True),  # a charge is left over
        ("Oc1ccccc1.[Na]", "[Na+].[O-]c1ccccc1", False),
        ("Oc1ccccc1.[Na]", "Oc1ccccc1.[Na]", False),
        ("[Na+].[O-]c1ccccc1C", "Oc1ccccc1.[Na]", False),  # another phenol
        ("CC(=O)O", "CC(=O)[O-]", False),  # an ion on purpose
        ("[Na+]", "[Na]", False),
        ("[Li+].[H-]", "[LiH]", False),
    ],
)
def test_completes_salt(smiles: str, other: str, expected: bool) -> None:
    assert completes_salt(smiles, other) is expected


@pytest.mark.parametrize(
    ("smiles", "count"), [("CCO", 0), ("C[C@H](N)O", 1), ("C[C@@H](O)[C@H](N)O", 2)]
)
def test_count_centers(smiles: str, count: int) -> None:
    assert count_centers(smiles) == count


@pytest.mark.parametrize(
    ("smiles", "expected"), [("CCO", False), ("CC(N)O", True), ("C[C@H](N)O", False)]
)
def test_has_open_center(smiles: str, expected: bool) -> None:
    assert has_open_center(smiles) is expected


@pytest.mark.parametrize(
    ("smiles", "expected"),
    [
        ("O=C[C@H](O)[C@@H](O)[C@H](O)[C@H](O)CO", True),  # glucose
        ("O=C(CO)[C@@H](O)[C@H](O)[C@H](O)CO", True),  # fructose
        ("O=CC[C@H](O)[C@H](O)CO", True),  # deoxyribose
        ("OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O", False),  # already a ring
        ("O=CC(O)CO", False),  # too short for a ring
        ("OCC(O)C(O)C(O)CO", False),  # nothing that could close it
        ("O=C(O)[C@H](O)[C@@H](O)[C@H](O)[C@H](O)CO", False),  # gluconic acid
        ("O=CC1CC(O)C(O)C1", False),
    ],
)
def test_is_open_sugar(smiles: str, expected: bool) -> None:
    assert is_open_sugar(smiles) is expected


@pytest.mark.parametrize(
    ("smiles", "expected"),
    [("F[C]Cl", True), ("[S]Cl", True), ("[C]", False), ("CCO", False), ("Cl[Fe]Cl", False)],
)
def test_has_free_valence(smiles: str, expected: bool) -> None:
    assert has_free_valence(smiles) is expected
