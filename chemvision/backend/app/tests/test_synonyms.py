"""Tests for the table of everyday and trade names, and for the choices made while building it."""

import csv
from pathlib import Path

import pytest
from rdkit import Chem

from app.services.synonyms import SynonymTable, normalize

PREFERRED = Path(__file__).parents[2] / "scripts" / "preferred_names.tsv"


@pytest.fixture(scope="module")
def table() -> SynonymTable:
    """Read the real table once."""
    return SynonymTable()


@pytest.mark.parametrize(
    ("typed", "key"),
    [
        ("  Vitamin   C ", "vitamin c"),
        ("ASPIRIN\N{REGISTERED SIGN}", "aspirin"),
        ("Tylenol\N{TRADE MARK SIGN}", "tylenol"),
        ("\N{GREEK SMALL LETTER ALPHA}-tocopherol", "alpha-tocopherol"),
        ("\N{GREEK CAPITAL LETTER BETA}-carotene", "beta-carotene"),
        ("2,4\N{EN DASH}D", "2,4-d"),
        ("Hunig\N{RIGHT SINGLE QUOTATION MARK}s base", "hunig's base"),
    ],
)
def test_small_differences_in_typing_do_not_matter(typed: str, key: str) -> None:
    assert normalize(typed) == key
    assert normalize(key) == key


@pytest.mark.parametrize("name", ["", "   ", "|", "aspirin|", "|aspirin|", "spiri", "\n", "\t"])
def test_only_whole_names_are_found(table: SynonymTable, name: str) -> None:
    assert table.find(name) is None


def test_main_name_of_an_unclear_entry_is_not_a_name_for_the_others(table: SynonymTable) -> None:
    """The names column also holds "calciol", next to "vitamin D2"."""
    calciol = table.find("calciol")
    assert calciol is not None
    assert calciol.ids == ["CHEBI:28940"]


def test_every_line_can_be_used(table: SynonymTable) -> None:
    lines = table._text.decode().splitlines()
    assert len(lines) > 140_000
    names: set[str] = set()
    for line in lines:
        ids, main_names, smiles, kind, *columns = line.split("\t")
        assert len(columns) == 3
        assert len(ids.split("; ")) == len(main_names.split("; ")), line
        assert bool(smiles) == (kind in ("", "racemate")) == (";" not in ids), line
        for column in columns:
            assert column[0] == column[-1] == "|"
            new = [name for name in column.split("|") if name]
            assert names.isdisjoint(new), line
            names.update(new)
    assert len(names) > 350_000
    assert all(normalize(name) == name for name in names)


def test_structures_can_be_read(table: SynonymTable) -> None:
    """A sample: every 100th line."""
    structures = [line.split("\t")[2] for line in table._text.decode().splitlines()[::100]]
    assert all(Chem.MolFromSmiles(smiles) is not None for smiles in structures if smiles)


def test_names_that_were_checked_by_hand(table: SynonymTable) -> None:
    with PREFERRED.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    assert len(rows) > 40
    for row in rows:
        entry = table.find(row["name"])
        assert (entry.ids if entry else []) == [f"CHEBI:{e}" for e in row["entries"].split()]
        assert entry is None or entry.is_official


@pytest.mark.parametrize("name", ["cellulose", "poly(ethylene glycol)", "dbu"])
def test_wrong_answers_are_left_out(table: SynonymTable, name: str) -> None:
    """ChEBI draws one unit of a polymer, and lists DBU for another molecule."""
    assert table.find(name) is None
