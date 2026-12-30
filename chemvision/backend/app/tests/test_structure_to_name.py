"""Tests for structure to name, run against the real engines unless they say otherwise."""

import csv
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from rdkit import Chem

from app.services import naming, naming_worker
from app.services.engine import Engine, WorkerStoppedError
from app.services.errors import (
    ConversionError,
    InvalidSmilesError,
    NoVerifiedNameError,
    StructureTooComplexError,
    StructureTooLargeError,
)
from app.services.structures import is_same_molecule

DATA = Path(__file__).parent / "data"
REPO_CASES = json.loads((DATA / "repo_cases.json").read_text())
TEXTBOOK = json.loads((DATA / "textbook50.json").read_text())

NONE = {"status": "none"}


def fake_namer(openclatura: Any = NONE, orthonym: Any = NONE, is_preferred: bool = False) -> Mock:
    """Stand in for the naming programs. Give each one a name, or an error to raise."""

    def ask(program: str, smiles: str) -> dict[str, Any]:
        result = {"openclatura": openclatura, "orthonym": orthonym}[program]
        if isinstance(result, Exception):
            raise result
        if isinstance(result, dict):
            return result
        return {
            "status": "ok",
            "name": result,
            "is_preferred": program == "orthonym" and is_preferred,
        }

    return Mock(ask=ask)


class TestNames:
    """What the two programs and the check give together."""

    @pytest.mark.parametrize("smiles", TEXTBOOK + [case["smiles"] for case in REPO_CASES])
    def test_simple_molecules_have_a_name(self, smiles: str) -> None:
        """50 textbook molecules, and all that this repo used before it had an engine."""
        result = naming.structure_to_name(smiles)

        assert result.smiles == Chem.CanonSmiles(smiles)  # type: ignore[no-untyped-call]
        assert "<svg" in result.svg
        # Entering the name in the other tab leads back to the same molecule
        there_and_back = naming.name_to_structure(result.name)
        assert there_and_back.smiles == result.smiles
        assert there_and_back.warnings == []

    @pytest.mark.parametrize(
        ("smiles", "name"),
        [
            (" CC(=O)Oc1ccccc1C(=O)O\n", "2-(acetyloxy)benzoic acid"),
            ("C[C@H](N)C(=O)O", "(2S)-2-aminopropanoic acid"),
            ("C/C=C\\C", "(2Z)-but-2-ene"),
            ("[13CH4]", "(13C)methane"),
            ("C[S+]([O-])C", "dimethyl sulfoxide"),  # the same as CS(C)=O
            ("[Na+].[Cl-]", "sodium chloride"),
            ("CN(C)C.Cl", "N,N-dimethylmethanamine hydrochloride"),
            ("NCCN.Cl.Cl", "ethane-1,2-diamine dihydrochloride"),
            ("NCC(=O)O.O", "glycine\N{EM DASH}water (1/1)"),
        ],
    )
    def test_names(self, smiles: str, name: str) -> None:
        assert naming.structure_to_name(smiles).name == name

    @pytest.mark.parametrize("smiles", ["*CC", "[CH3]"])
    def test_what_has_no_name(self, smiles: str) -> None:
        with pytest.raises(NoVerifiedNameError):
            naming.structure_to_name(smiles)


class TestInput:
    """What cannot be named at all."""

    @pytest.mark.parametrize("smiles", ["aspirin", "C6H6", "C(C)(C)(C)(C)C", "C1CC", "CCO>>CC=O"])
    def test_not_a_valid_smiles(self, smiles: str) -> None:
        with pytest.raises(InvalidSmilesError, match="not a valid SMILES"):
            naming.structure_to_name(smiles)

    @pytest.mark.parametrize("smiles", ["", " ", "CCO ethanol", "CCO\nCCC", "C[C@H](O)F |&1:1|"])
    def test_more_or_less_than_one_smiles(self, smiles: str) -> None:
        """RDKit would ignore what follows the space, also if it says that this is a mixture."""
        with pytest.raises(InvalidSmilesError, match="one SMILES"):
            naming.structure_to_name(smiles)

    def test_too_large(self) -> None:
        with pytest.raises(StructureTooLargeError):
            naming.structure_to_name("C" * 501)


class TestOnlyVerifiedNames:
    """The programs can be wrong. A wrong name must never reach the user."""

    @pytest.mark.parametrize("is_preferred", [True, False])
    @pytest.mark.parametrize(
        ("smiles", "wrong_name"),
        [
            ("CCO", "propan-1-ol"),
            ("CCO", "methoxymethane"),  # the same atoms, in another order
            ("CCO", "ethanolate"),
            ("[13CH3]O", "methanol"),
            ("C[C@H](N)C(=O)O", "(2R)-2-aminopropanoic acid"),
            ("C[C@H](N)C(=O)O", "2-aminopropanoic acid"),
            ("CC(N)C(=O)O", "(2S)-2-aminopropanoic acid"),
            ("C/C=C\\C", "(2E)-but-2-ene"),
            ("Oc1ccccn1", "pyridin-2(1H)-one"),  # a hydrogen atom in another place
            ("CN.Cl", "methanaminium chloride"),  # the same here
            ("CCN.Cl", "methanamine"),
            ("CCO", "not a name"),
            ("CCO", "dimethylchloranuide"),  # OPSIN reads it, but it is not a valid molecule
            ("CCO", ""),
            ("CCO", "\N{TEST TUBE}"),
            # OPSIN reads these as the molecule, but the name means more than that
            ("Clc1ccccc1Cl", "dichlorobenzene"),
            ("C[C@H](F)Cl", "rac-(1S)-1-chloro-1-fluoroethane"),
            # Only our table of everyday names knows it, and that table has mistakes
            ("CC(=O)Oc1ccccc1C(=O)O", "acetylsalicylsaeure"),
        ],
    )
    def test_wrong_names_are_not_shown(
        self, smiles: str, wrong_name: str, is_preferred: bool
    ) -> None:
        namer = fake_namer(wrong_name, wrong_name, is_preferred)

        with pytest.raises(NoVerifiedNameError):
            naming.structure_to_name(smiles, namer=namer)

    def test_the_next_name_gets_a_chance(self) -> None:
        namer = fake_namer("ethanol", orthonym="propan-1-ol", is_preferred=True)
        assert naming.structure_to_name("CCO", namer=namer).name == "ethanol"

    def test_nothing_proposed(self) -> None:
        with pytest.raises(NoVerifiedNameError):
            naming.structure_to_name("CCO", namer=fake_namer())


class TestWhichNameComesFirst:
    """The order of the names, with fake programs that both give a correct one."""

    @pytest.mark.parametrize(
        ("smiles", "is_preferred", "names"),
        [
            ("CCO", True, ["O", "C"]),
            ("CCO", False, ["C", "O"]),
            ("CCO.O", False, ["O", "C"]),
            ("CC(=O)[O-].[Na+]", False, ["C", "O"]),
            ("CC(=O)[O-].[Na+]", True, ["O", "C"]),
            ("CC[N+](=O)[O-].O", False, ["O", "C"]),  # the charges are inside one part
            ("CN.Cl", True, ["O hydrochloride", "C hydrochloride"]),
            ("Br.Br.CN", False, ["C dihydrobromide", "O dihydrobromide"]),
            ("CN.Cl.O", False, ["O", "C"]),
            ("Cl", False, ["C", "O"]),
        ],
    )
    def test_order(self, smiles: str, is_preferred: bool, names: list[str]) -> None:
        assert naming._propose_names(smiles, fake_namer("C", "O", is_preferred)) == names

    def test_program_that_takes_too_long(self) -> None:
        """The name of the other program still counts."""
        stopped = WorkerStoppedError()
        assert naming._propose_names("CCO", fake_namer("C", stopped)) == ["C"]
        assert naming._propose_names("CCO", fake_namer(stopped, "O", True)) == ["O"]
        assert naming._propose_names("CCO", fake_namer(stopped, stopped)) == []

    def test_drawing_that_takes_too_long(self) -> None:
        with pytest.raises(StructureTooComplexError):
            naming.structure_to_name("CCO", reader=Mock(ask=Mock(side_effect=WorkerStoppedError)))


class TestNamingWorker:
    """The part that runs the programs."""

    def test_program_that_fails(self) -> None:
        def fail(request: dict[str, Any]) -> dict[str, Any]:
            raise RecursionError

        request = {"program": "orthonym", "smiles": "CCO"}
        assert naming_worker.answer({"orthonym": fail}, request) == NONE


class TestSameMolecule:
    """What the check compares."""

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ("OCC", "CCO"),
            ("C[S@+]([O-])c1ccccc1", "C[S@](=O)c1ccccc1"),
            ("C1=CC=CC=C1O", "Oc1ccccc1"),
            ("CN(=O)=O", "C[N+](=O)[O-]"),
        ],
    )
    def test_same(self, first: str, second: str) -> None:
        assert is_same_molecule(first, second)

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ("C[S@+]([O-])c1ccccc1", "C[S@@](=O)c1ccccc1"),
            ("CS(C)=O", "CS(C)(=O)=O"),
            ("NCC(=O)O", "[NH3+]CC(=O)[O-]"),
            ("CC(=O)O", "CC(=O)[O-]"),
            ("CCO", "CC[18OH]"),
            ("CCO", "not a molecule"),
            ("not a molecule", "not a molecule"),
        ],
    )
    def test_different(self, first: str, second: str) -> None:
        assert not is_same_molecule(first, second)


class TestAccuracy:
    """The number we publish. ADR 0007 has it for all 4,000 molecules, which would take too long here."""

    WORKERS = 3

    def test_pubchem(self) -> None:
        """Every eighth molecule of the PubChem sample."""
        with gzip.open(DATA / "pubchem4000.tsv.gz", "rt", encoding="utf-8") as file:
            molecules = [row["smiles"] for row in csv.DictReader(file, delimiter="\t")][::8]
        assert len(molecules) == 500

        def count(share: list[str]) -> int:
            reader = Engine("opsin_worker", timeout=20)
            namer = Engine("naming_worker", timeout=20)
            named = 0
            try:
                for smiles in share:
                    try:
                        naming.structure_to_name(smiles, reader, namer)
                    except ConversionError as error:
                        assert error.status_code == 422  # no name, and not a broken engine
                        continue
                    named += 1
            finally:
                reader.stop()
                namer.stop()
            return named

        with ThreadPoolExecutor(self.WORKERS) as pool:
            shares = [molecules[start :: self.WORKERS] for start in range(self.WORKERS)]
            named = sum(pool.map(count, shares))

        # 494 when this was written, with Orthonym 1.2.1 and Openclatura 0.4.6
        assert named >= 0.98 * len(molecules), f"Only {named} of {len(molecules)} have a name"
