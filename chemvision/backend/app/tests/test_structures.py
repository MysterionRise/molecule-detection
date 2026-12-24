"""Tests for checking and drawing molecules."""

import re
from xml.etree import ElementTree

import pytest

from app.services.structures import (
    MAX_ATOMS,
    InvalidMoleculeError,
    TooManyAtomsError,
    describe,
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


def test_drawing_labels_stereochemistry() -> None:
    """The (R) or (S) label adds strokes that the flat molecule does not have."""
    assert describe("CC[C@@H](C)O").svg.count("<path") > describe("CCC(C)O").svg.count("<path")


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
