"""Tests for the table of everyday and trade names, and for the choices made while building it."""

import csv
from pathlib import Path

import pytest
from rdkit import Chem

from app.services.synonyms import SynonymTable, Trust, normalize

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
        ("\N{GREEK SMALL LETTER LAMDA}-carrageenan", "lambda-carrageenan"),
        ("citreamicin \N{GREEK SMALL LETTER ZETA}", "citreamicin zeta"),
        ("PO\N{GREEK SMALL LETTER FINAL SIGMA}\N{GREEK SMALL LETTER OMEGA}", "posigmaomega"),
        ("Cer 38:1;2", "cer 38:1; 2"),
        ("H\N{SUBSCRIPT TWO}O", "h2o"),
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
    assert [meaning.id for meaning in calciol.meanings] == ["CHEBI:28940"]


def test_every_line_can_be_used(table: SynonymTable) -> None:
    lines = table._text.decode().splitlines()
    assert len(lines) > 140_000
    names: set[str] = set()
    for line in lines:
        ids, main_names, smiles, kind, *columns = line.split("\t")
        assert len(columns) == len(Trust)
        assert len({len(column.split("; ")) for column in (ids, main_names, smiles)}) == 1, line
        assert kind == "" or (kind == "racemate" and ";" not in ids), line
        for column in columns:
            assert column[0] == column[-1] == "|"
            new = [name for name in column.split("|") if name]
            assert names.isdisjoint(new), line
            names.update(new)
    assert len(names) > 350_000
    assert all(normalize(name) == name for name in names)


def test_structures_can_be_read(table: SynonymTable) -> None:
    """A sample: every 100th line."""
    for line in table._text.decode().splitlines()[::100]:
        for smiles in line.split("\t")[2].split("; "):
            assert Chem.MolFromSmiles(smiles) is not None, smiles


def test_suggested_names_can_be_found(table: SynonymTable) -> None:
    """The answer to an unclear name is a list of others, which people then enter."""
    lines = [line.split("\t") for line in table._text.decode().splitlines()]
    suggestions = {name for ids, names, *_ in lines if "; " in ids for name in names.split("; ")}
    assert len(suggestions) > 1_000
    missing = {name for name in suggestions if table.find(name) is None}
    # OPSIN reads these
    assert missing == {"1,4,8,11-tetraazacyclotetradecane-1,4,8,11-tetraacetic acid"}


def test_names_that_were_checked_by_hand(table: SynonymTable) -> None:
    with PREFERRED.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    assert len(rows) > 40
    for row in rows:
        entry = table.find(row["name"])
        ids = [meaning.id for meaning in entry.meanings] if entry else []
        assert ids == [f"CHEBI:{number}" for number in row["entries"].split()], row
        assert entry is None or entry.trust == Trust.CHECKED


@pytest.mark.parametrize("name", ["cellulose", "poly(ethylene glycol)", "dbu"])
def test_wrong_answers_are_left_out(table: SynonymTable, name: str) -> None:
    """ChEBI draws one unit of a polymer, and lists DBU for another molecule."""
    assert table.find(name) is None
