"""Tests for checking and drawing molecules."""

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


@pytest.mark.parametrize("smiles", ["", "not smiles", "C(C)(C)(C)(C)C", "c1ccccc"])
def test_invalid_molecules(smiles: str) -> None:
    with pytest.raises(InvalidMoleculeError):
        describe(smiles)


def test_size_limit() -> None:
    assert describe("C" * MAX_ATOMS).svg
    with pytest.raises(TooManyAtomsError):
        describe("C" * (MAX_ATOMS + 1))
