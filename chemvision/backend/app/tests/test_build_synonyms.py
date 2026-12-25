"""Tests for the rules of the script that builds the table of everyday and trade names."""

import importlib.util
from pathlib import Path
from typing import Any

import pytest
from rdkit import Chem

from app.services.synonyms import Trust

SCRIPT = Path(__file__).parents[2] / "scripts" / "build_synonyms.py"


def load_script() -> Any:
    spec = importlib.util.spec_from_file_location("build_synonyms", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = load_script()
Rank = build.Rank


def molecules(**smiles: str) -> dict[str, Any]:
    """Describe molecules. The keys start with "e", because an entry's number is not a valid word."""
    return {
        entry.removeprefix("e"): build.to_molecule(Chem.MolFromSmiles(value))
        for entry, value in smiles.items()
    }


def choose(key: str, ranks: dict[str, Any], names: dict[str, str], **smiles: str) -> list[str]:
    compounds = {entry: {"name": names.get(entry, f"entry {entry}")} for entry in ranks}
    return build.choose(key, ranks, compounds, molecules(**smiles))  # type: ignore[no-any-return]


class TestChoose:
    """What a name means, if several entries have it."""

    SAME_RANK = {"1": Rank.MAIN, "2": Rank.MAIN}

    def test_best_rank(self) -> None:
        ranks = {"1": Rank.SYNONYM, "2": Rank.DRUG}
        assert choose("a", ranks, {}, e1="CCO", e2="COC") == ["2"]

    def test_really_unclear(self) -> None:
        assert choose("a", self.SAME_RANK, {}, e1="CCO", e2="COC") == ["1", "2"]

    def test_drug_without_its_salt(self) -> None:
        assert choose("a", self.SAME_RANK, {}, e1="CCN.Cl", e2="CCN") == ["2"]

    def test_no_charge(self) -> None:
        assert choose("a", self.SAME_RANK, {}, e1="CC(=O)[O-]", e2="CC(=O)O") == ["2"]

    def test_claims_the_least(self) -> None:
        assert choose("a", self.SAME_RANK, {}, e1="C[C@H](N)O", e2="CC(N)O") == ["2"]
        both = choose("a", self.SAME_RANK, {}, e1="C[C@H](N)O", e2="C[C@@H](N)O")
        assert both == ["1", "2"]

    def test_main_name_decides_in_the_end(self) -> None:
        assert choose("b", self.SAME_RANK, {"2": "B"}, e1="CCO", e2="COC") == ["2"]

    def test_symbol_of_an_element(self) -> None:
        ranks = {"1": Rank.CHECKED_MAIN, "2": Rank.SYNONYM}
        names = {"2": "iron atom"}
        assert choose("fe", ranks, names, e1="CCO", e2="[Fe]") == ["2"]
        assert choose("iron", ranks, names, e1="CCO", e2="[Fe]") == ["1"]


def test_atoms_that_stand_for_anything_are_not_molecules() -> None:
    assert build.to_molecule(Chem.MolFromSmiles("*CC")) is None


@pytest.mark.parametrize(
    ("entries", "parts", "expected"),
    [
        (["1"], set(), ["1"]),
        (["1"], {"1", "2"}, ["1"]),  # a drug and its salt
        (["1"], {"2", "3"}, ["2", "3"]),  # the product holds the salt of 1, and 3
        (["1"], {"2"}, ["1"]),  # the salt of 1
        (["1"], {"3"}, ["1", "3"]),
        (["1"], {"9"}, []),  # an entry without a structure
    ],
)
def test_product_with_several_substances(
    entries: list[str], parts: set[str], expected: list[str]
) -> None:
    known = molecules(e1="CCN", e2="CCN.Cl", e3="CCO")
    assert build.add_components(entries, parts, known) == expected


@pytest.mark.parametrize(
    ("names", "expected"),
    [(["DME"], True), (["DME", "Dme"], False), (["ASPIRIN"], False), (["2,4-D"], True)],
)
def test_is_code(names: list[str], expected: bool) -> None:
    assert build.is_code(names) is expected


@pytest.mark.parametrize(
    ("name", "smiles", "expected"),
    [
        ("SO3", "O=S(=O)=O", True),
        ("HCOOH", "OC=O", True),
        ("CO", "[C-]#[O+]", True),
        ("Co", "[C-]#[O+]", False),  # cobalt
        ("NO2", "O=N[O-]", False),  # an ion
        ("SO2", "O=S(=O)=O", False),
        ("KF", "NCCCC[C@H](N)C(=O)O", False),
        ("so3", "O=S(=O)=O", False),
    ],
)
def test_is_formula(name: str, smiles: str, expected: bool) -> None:
    assert build.is_formula(name, *molecules(e1=smiles).values()) is expected


class TestRate:
    """How sure it is what a name means."""

    def rate(self, name: str, rank: Any, is_family: bool = False, **smiles: str) -> Trust:
        entries = molecules(**(smiles or {"e1": "CCO"}))
        return build.rate(  # type: ignore[no-any-return]
            name.lower(), dict.fromkeys(entries, rank), {name}, entries, is_family
        )

    @pytest.mark.parametrize(
        ("rank", "trust"),
        [
            (Rank.CHECKED_MAIN, Trust.CURATED),
            (Rank.DRUG, Trust.CURATED),
            (Rank.CHECKED_SYNONYM, Trust.CURATED),
            (Rank.MAIN, Trust.UNSURE),
            (Rank.SYNONYM, Trust.UNSURE),
        ],
    )
    def test_ordinary_name(self, rank: Any, trust: Trust) -> None:
        assert self.rate("A name", rank) == trust

    def test_letter_code(self) -> None:
        assert self.rate("DME", Rank.CHECKED_SYNONYM) == Trust.LOOSE
        assert self.rate("DME", Rank.CHECKED_MAIN) == Trust.CURATED
        assert self.rate("DME", Rank.CHECKED_MAIN, e1="CCO", e2="COC") == Trust.LOOSE

    def test_formula(self) -> None:
        assert self.rate("SO3", Rank.CHECKED_SYNONYM, e1="O=S(=O)=O") == Trust.CURATED
        assert self.rate("SO3", Rank.CHECKED_SYNONYM, e1="O=S(=O)=O", e2="CCO") == Trust.LOOSE

    def test_family(self) -> None:
        assert self.rate("A family", Rank.CHECKED_SYNONYM, is_family=True) == Trust.LOOSE
        assert self.rate("A family", Rank.DRUG, is_family=True) == Trust.CURATED

    def test_short_name(self) -> None:
        assert self.rate("Ab", Rank.CHECKED_SYNONYM) == Trust.CURATED
        assert self.rate("Ab", Rank.CHECKED_MAIN, e1="CCO", e2="COC") == Trust.LOOSE
