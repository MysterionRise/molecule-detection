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
    EngineUnavailableError,
    InvalidSmilesError,
    NoVerifiedNameError,
    StructureTooComplexError,
    StructureTooLargeError,
)
from app.services.identity import is_same_molecule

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


def proposals(smiles: str, namer: Mock) -> list[str]:
    """All the names that would be checked, in order."""
    return [name for names in naming._propose_names(smiles, namer) for name in names]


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
            ("C[S+]([O-])C", "(methanesulfinyl)methane"),  # the same as CS(C)=O
            ("[Na+].[Cl-]", "sodium chloride"),
            ("CN(C)C.Cl", "N,N-dimethylmethanamine hydrochloride"),
            ("NCCN.Cl.Cl", "ethane-1,2-diamine dihydrochloride"),
            ("CN.[H+].[Cl-]", "methanamine hydrochloride"),  # the same as CN.Cl
            ("NCC(=O)O.O", "glycine\N{EM DASH}water (1/1)"),
            ("CC(=O)[O-].[Na+].O.O.O", "sodium acetate trihydrate"),
            ("CN.Cl.O", "methanamine hydrochloride monohydrate"),
            # Only a base can form a hydrochloride
            ("c1ccccc1.Cl", "benzene\N{EM DASH}hydrogen chloride (1/1)"),
            ("C[N-][N+]#N", "azidomethane"),  # the same as CN=[N+]=[N-]
            ("[Fe+3].[Cl-].[Cl-].[Cl-]", "iron(III) chloride"),  # the same as Cl[Fe](Cl)Cl
            ("[Cu+2].[Cl-].[Cl-].O.O", "copper(II) chloride dihydrate"),
            ("[CH3:1][OH:2]", "methanol"),  # the numbers are only for reactions
            # The nitrogen atom can only point one way, so the name does not have to say which
            (
                "COc1ccc2nccc([C@@H](O)[C@@H]3C[C@@H]4CC[N@]3C[C@@H]4C=C)c2c1",
                "(R)-[(2S,4S,5R)-5-ethenyl-1-azabicyclo[2.2.2]octan-2-yl]"
                "(6-methoxyquinolin-4-yl)methanol",
            ),
            ("O[C@H]1C[N@]2CC[C@@H]1CC2.Cl", "(3R)-1-azabicyclo[2.2.2]octan-3-ol hydrochloride"),
            # RDKit alone would turn these double bonds around when it removes the hydrogen atoms
            ("[H]/C1=C(/[H])CCCCCC1", "(E)-cyclooctene"),
            ("[H]/C1=C(\\[H])CCCCCC1", "(Z)-cyclooctene"),
            ("[H:3]/C1=C(/C)CCCCCCCC1", "(1E)-1-methylcyclodec-1-ene"),
            ("[H]/C(C)=C(/[H])C", "(2E)-but-2-ene"),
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

    @pytest.mark.parametrize(
        "smiles",
        [
            "OC\N{CYRILLIC CAPITAL LETTER ES}",  # would be methanol
            "CCO\N{HORIZONTAL ELLIPSIS}",
            "CC\N{EN DASH}O",
            "CC\x00O",
        ],
    )
    def test_characters_that_rdkit_would_ignore(self, smiles: str) -> None:
        with pytest.raises(InvalidSmilesError, match="plain letters"):
            naming.structure_to_name(smiles)

    @pytest.mark.parametrize(
        "smiles",
        [
            "\N{ZERO WIDTH NO-BREAK SPACE}CCO",
            "CC\N{SOFT HYPHEN}O\N{ZERO WIDTH SPACE}",
            "\N{LEFT DOUBLE QUOTATION MARK}CCO\N{RIGHT DOUBLE QUOTATION MARK}",
            '" CCO"',
        ],
    )
    def test_what_comes_along_with_copied_text(self, smiles: str) -> None:
        assert naming.structure_to_name(smiles).name == "ethanol"

    @pytest.mark.parametrize(
        "smiles",
        [
            "CC=[C@]=CC",
            "C/C=C=C=C/C",
            "C[C@H]1CC/C(=C\\C(=O)O)CC1",
            "Cc1ccc2c(c1)C[N@]1C[N@@]2Cc2cc(C)ccc21",  # Tröger's base
            "C1=C/CCCCC/1",
            "F/C1=C(/F)CCCCC1",
            # Two equal halves that share one atom: the mirror image is another molecule
            "C1CCO[C@]2(C1)CCCCO2",
            "C1CCO[C@@]2(C1)CCCCO2",
            "C1C[C@@]2(CCC3=C2C(=CC=C3)O)C4=C1C=CC=C4O",
            "C1C[C@]2(C[C@H]1C)C[C@@H](C)CC2",
            "C[Te@+](CC)CCC",
            "C[Sb@](CC)c1ccccc1",
            # Nothing says how the double bond in the middle is arranged
            r"[H]/C(C)=C(/[H])C([H])=C([H])C(\[H])=C(\[H])C",
        ],
    )
    def test_arrangement_that_rdkit_would_ignore(self, smiles: str) -> None:
        """The name would be the one of a molecule without that arrangement."""
        with pytest.raises(NoVerifiedNameError, match="cannot check"):
            naming.structure_to_name(smiles)

    @pytest.mark.parametrize(
        "smiles",
        [
            "C1=C\\CCCCC/1",
            "F/C1=C(\\F)CCCCC1",
            "C1=C/CCCC/1",
            "C1C[C@]2(C1)CCCC2",
            "C1CC[C@@]2(CC1)OCCO2",
            # The marks in the ring belong to the chains
            "C/C=C/C1=C(/C=C/[C@H](C)O)COC1=O",
        ],
    )
    def test_marks_that_say_nothing_new(self, smiles: str) -> None:
        """In small rings, every double bond is Z."""
        assert naming.structure_to_name(smiles).name

    @pytest.mark.parametrize("smiles", ["Cl->[Fe]<-Cl", "[H]~n1cccc1", "C[N-][N+]#[N+]N", "Cl:[H]"])
    def test_odd_bonds_do_not_stop_the_engine(self, smiles: str) -> None:
        """RDKit reads these, but fails on them later."""
        naming.structure_to_name("CCO")
        process = naming.reader._process

        with pytest.raises(NoVerifiedNameError):
            naming.structure_to_name(smiles)

        assert naming.reader._process is process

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
            ("CC(F)Cl", "rac-(1S)-1-chloro-1-fluoroethane"),
            ("CC(F)Cl", "rel-(1S)-1-chloro-1-fluoroethane"),
            ("CCC(C)O", "(+)-butan-2-ol"),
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
            # Openclatura's fake name is better here, because it ends with the more important group
            ("CCO", False, ["C acid", "O"]),
            ("CCO", True, ["O", "C acid"]),
            ("CCO.O", False, ["O", "C acid"]),
            ("CC(=O)[O-].[Na+]", False, ["C acid", "O"]),
            ("CC(=O)[O-].[Na+]", True, ["O", "C acid"]),
            ("Cl", False, ["C acid", "O"]),
        ],
    )
    def test_kind_of_molecule(self, smiles: str, is_preferred: bool, names: list[str]) -> None:
        assert proposals(smiles, fake_namer("C acid", "O", is_preferred)) == names

    @pytest.mark.parametrize(
        ("smiles", "rest", "ending"),
        [
            ("CN.Cl", "CN", "hydrochloride"),
            ("Br.Br.CN", "CN", "dihydrobromide"),
            ("c1cc[nH]c1.I", "c1cc[nH]c1", "hydroiodide"),
            ("C[15NH2].F", "C[15NH2]", "hydrofluoride"),
            ("CN.Cl.O", "CN", "hydrochloride monohydrate"),
            ("CC(=O)[O-].O.O.[Na+]", "CC(=O)[O-].[Na+]", "dihydrate"),
            ("C[NH3+].O.[Cl-]", "C[NH3+].[Cl-]", "monohydrate"),
            ("[NH3+]CC(=O)[O-].O", "[NH3+]CC(=O)[O-]", "monohydrate"),
            (".".join(["O"] * 12 + ["[Cl-]", "[Na+]"]), "[Cl-].[Na+]", "dodecahydrate"),
        ],
    )
    def test_salts(self, smiles: str, rest: str, ending: str) -> None:
        assert naming._split_salt(smiles) == (rest, ending)
        assert proposals(smiles, fake_namer("name")) == [f"name {ending}", "name"]

    @pytest.mark.parametrize(
        "smiles",
        [
            "CN",
            "Cl",
            "O.O",
            "CCO.O",
            "O.Cl",
            "[Fe].Cl.Cl.Cl",
            "[Zn].Cl",  # not every "n" is nitrogen
            "C[SnH2]C.Cl",
            "[Na].Cl",
            "C[N+](C)(C)C.Cl",
            "CN.CN.Cl",
            "CN.Br.Cl",
            "CN.Cl.Cl.Cl.Cl.Cl",
            ".".join(["O"] * 13 + ["[Cl-]", "[Na+]"]),
        ],
    )
    def test_what_is_not_such_a_salt(self, smiles: str) -> None:
        assert naming._split_salt(smiles) is None

    @pytest.mark.parametrize(
        ("better", "worse"),
        [
            # The one that ends with the more important group
            ("3-methyl-1-(pyrrolidin-1-yl)butan-1-one", "N-(3-methylbutanoyl)pyrrolidine"),
            ("1-ethynylcyclohexyl carbamate", "1-(carbamoyloxy)-1-ethynylcyclohexane"),
            ("(1S,3R)-3-aminocyclopentanecarboxylic acid", "(1S,3R)-1-carboxy-3-aminocyclopentane"),
            ("2-(2-methylphenyl)ethane-1-thiol", "1-methyl-2-(2-sulfanylethyl)benzene"),
            # The one without a sign of awkwardness, even if the other ends with a better group
            ("4H-pyrido[1,2-a]pyrimidin-4-one", "1,5-diazabicyclo[4.4.0]deca-3,5-dien-2-one"),
            ("N-methylbenzamide", "N-methylbenzene-1-carboxamide"),
            ("4-(phenylsulfonyl)morpholine", "4-(1-phenyl-2-oxa-1λ6-thiaeth-1-en-1-yl)morpholine"),
            ("2-acetamidopropanoic acid", "2-[(1-oxoethyl)amino]propanoic acid"),
            ("dimethyl sulfoxide", "2-oxido-2-thiapropan-2-ium"),
            ("N,N-dimethylmethanamine N-oxide", "[dimethyl(oxo)-λ5-azanyl]methane"),
        ],
    )
    def test_name_that_reads_better(self, better: str, worse: str) -> None:
        assert proposals("CCO", fake_namer(better, worse)) == [better, worse]
        assert proposals("CCO", fake_namer(worse, better)) == [better, worse]

    def test_equally_good_names(self) -> None:
        """Orthonym's reads better more often."""
        names = proposals("CCO", fake_namer("hydroxyethane", "methylmethanol"))
        assert names == ["methylmethanol", "hydroxyethane"]
        names = proposals("CCO", fake_namer("ethan-1-ol", "ethanol"))
        assert names == ["ethanol", "ethan-1-ol"]

    def test_program_that_takes_too_long(self) -> None:
        """The name of the other program still counts."""
        slow = WorkerStoppedError()
        assert naming.structure_to_name("CCO", namer=fake_namer("ethanol", slow)).name == "ethanol"
        assert naming.structure_to_name("CCO", namer=fake_namer(slow, "ethanol")).name == "ethanol"

    def test_program_that_might_have_had_a_name(self) -> None:
        """Without a correct name, say that it took too long, and do not start again for the salt."""
        slow = WorkerStoppedError()
        for namer in (fake_namer("wrong", slow), fake_namer(slow, NONE)):
            with pytest.raises(StructureTooComplexError):
                naming.structure_to_name("CCO", namer=namer)
        both = Mock(ask=Mock(side_effect=slow))
        with pytest.raises(StructureTooComplexError):
            naming.structure_to_name("CN.Cl", namer=both)
        assert both.ask.call_count == 2

    def test_program_that_is_busy(self) -> None:
        """A correct name of the other program counts. Without one, there may still be a name."""
        busy = EngineUnavailableError()
        assert naming.structure_to_name("CCO", namer=fake_namer("ethanol", busy)).name == "ethanol"
        assert naming.structure_to_name("CCO", namer=fake_namer(busy, "ethanol")).name == "ethanol"
        slow = WorkerStoppedError()
        for namer in (
            fake_namer("wrong", busy),
            fake_namer(busy, NONE),
            fake_namer(busy, slow),
            fake_namer(slow, busy),
        ):
            with pytest.raises(EngineUnavailableError):
                naming.structure_to_name("CCO", namer=namer)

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

    @pytest.mark.parametrize(
        ("smiles", "is_preferred"), [("CN(C)C.CCO", True), ("CC(=O)[O-].[Na+].O.O.O", False)]
    )
    def test_names_that_orthonym_prefers(self, smiles: str, is_preferred: bool) -> None:
        """This decides which name comes first."""
        reply = naming.namer.ask(program="orthonym", smiles=smiles)
        assert reply["is_preferred"] is is_preferred


class TestSameMolecule:
    """What the check compares."""

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ("OCC", "CCO"),
            ("C[S@+]([O-])c1ccccc1", "C[S@](=O)c1ccccc1"),
            ("C1=CC=CC=C1O", "Oc1ccccc1"),
            ("CN(=O)=O", "C[N+](=O)[O-]"),
            ("O=n1ccccc1", "[O-][n+]1ccccc1"),
            ("CN=N#N", "CN=[N+]=[N-]"),
            ("C=N#N", "C=[N+]=[N-]"),
            ("CP(=O)=O", "C[P+](=O)[O-]"),
            ("C[S+2]([O-])([O-])C", "CS(C)(=O)=O"),
            ("C[Se+](C)[O-]", "C[Se](C)=O"),
            ("C[P+](C)(C)[O-]", "CP(C)(C)=O"),
            ("C[N-][N+]#N", "CN=[N+]=[N-]"),
            ("COC(=O)[CH-][N+]#N", "COC(=O)C=[N+]=[N-]"),
            ("CC(=O)[S-]", "CC([O-])=S"),
            ("CN.Cl.Cl", "CN.[H+].[H+].[Cl-].[Cl-]"),
            ("[HH]", "[H][H]"),
            ("[CH3:1][OH:2]", "CO"),
            ("C1C[N@]2CC[C@@H]1CC2", "C1CN2CCC1CC2"),
            ("O[C@H]1C[N@]2CC[C@@H]1CC2.Cl", "O[C@H]1CN2CCC1CC2.Cl"),
            ("Cl[Cu]Cl", "[Cu+2].[Cl-].[Cl-]"),
            ("O[Bi](O)O", "[Bi+3].[OH-].[OH-].[OH-]"),
            ("O[C@H]1C[N@]2CC[C@@H]1CC2", "O[C@H]1CN2CCC1CC2"),
            # The nitrogen atom of quinine can only point one way
            ("C=C[C@H]1C[N@@]2CC[C@H]1C[C@H]2CO", "C=C[C@H]1CN2CC[C@H]1C[C@H]2CO"),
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
            # The double bond is part of a chain of charges, which RDKit's own rules redraw
            (r"CN(C)/[N+]([O-])=N/[O-]", r"CN(C)/[N+]([O-])=N\[O-]"),
            (r"CN(C)/[N+]([O-])=N/[O-]", "CN(C)[N+]([O-])=N[O-]"),
            (r"[O-]/C(C)=C/C=[N+](C)C", r"[O-]/C(C)=C\C=[N+](C)C"),
            ("C[N@]1C[C@H]1C", "C[N@@]1C[C@H]1C"),  # a small ring keeps the nitrogen in place
            ("[Fe+2].[Cl-].[Cl-]", "Cl[Fe](Cl)Cl"),
            ("F[Sn@](Cl)(Br)I", "F[Sn@@](Cl)(Br)I"),
            ("F[Pt@SP1](F)(Cl)Cl", "F[Pt@SP2](F)(Cl)Cl"),
            ("C[Hg]Cl", "C[Hg+].[Cl-]"),  # the carbon atom shares its electrons
            ("CC1C[N@]2C[N@]1CC2", "CC1CN2CCN1C2"),  # no carbon atom says how this cage is built
            ("C[N@+](CC)(CCC)CCCC", "C[N+](CC)(CCC)CCCC"),
            ("CC(O)=S", "CC(=O)S"),
            ("CN.[H+].[Cl-]", "C[NH3+].[Cl-]"),
            ("CN.[H+].[Cl-]", "CN.[Cl-]"),
            ("[*:1]C", "[*:2]C"),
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
