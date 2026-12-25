"""Tests for the naming service, run against the real engine.

They compare molecules, not text: the same molecule can be written as many different SMILES strings.
"""

import csv
import gzip
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from rdkit import Chem

from app.models.schemas import NameToStructureRequest
from app.services import naming
from app.services.errors import (
    AmbiguousNameError,
    ConversionError,
    InvalidStructureError,
    NameNotRecognizedError,
    NotAvailableYetError,
    StructureTooLargeError,
)
from app.services.opsin import OpsinEngine
from app.services.structures import is_same_skeleton

DATA = Path(__file__).parent / "data"
REPO_CASES = json.loads((DATA / "repo_cases.json").read_text())


def canonical(smiles: str) -> str:
    """Write a molecule the one way RDKit always writes it."""
    molecule = Chem.MolFromSmiles(smiles)
    assert molecule is not None, f"Not a molecule: {smiles}"
    return Chem.MolToSmiles(molecule)


class TestCleanName:
    """Only spacing may change."""

    @pytest.mark.parametrize(
        ("name", "cleaned"),
        [
            ("  isopentane ", "isopentane"),
            ("ethyl \t\n acetate", "ethyl acetate"),
            ("aniline;hydrochloride", "aniline; hydrochloride"),
            ("aniline ;  hydrochloride", "aniline; hydrochloride"),
            ("N-Methyl-1H-indole", "N-Methyl-1H-indole"),
        ],
    )
    def test_spacing(self, name: str, cleaned: str) -> None:
        assert naming.clean_name(name) == cleaned


class TestNameToStructure:
    """Tests for name_to_structure."""

    @pytest.mark.parametrize("case", REPO_CASES, ids=lambda case: case["name"])
    def test_names_used_in_this_repo(self, case: dict[str, str]) -> None:
        result = naming.name_to_structure(case["name"])

        assert canonical(result.smiles) == canonical(case["smiles"])
        assert "<svg" in result.svg
        assert result.warnings == []
        assert result.source == "tool"

    def test_returns_the_inchikey(self) -> None:
        assert naming.name_to_structure("ethanol").inchikey == "LFQSCWFLJHTTHZ-UHFFFAOYSA-N"

    def test_case_is_kept(self) -> None:
        """In lower case, OPSIN reads this name as a different molecule."""
        result = naming.name_to_structure("2-fluoro-N-pentan-2-ylacetamide")
        assert canonical(result.smiles) == canonical("CCCC(C)NC(=O)CF")

    def test_stereochemistry_is_kept(self) -> None:
        right = naming.name_to_structure("(2R)-butan-2-ol")
        left = naming.name_to_structure("(2S)-butan-2-ol")
        assert canonical(right.smiles) == canonical("CC[C@@H](C)O")
        assert canonical(left.smiles) == canonical("CC[C@H](C)O")

    def test_mixture_without_a_space(self) -> None:
        result = naming.name_to_structure("aniline;hydrochloride")
        assert canonical(result.smiles) == canonical("Nc1ccccc1.Cl")

    def test_polymer_unit_has_no_inchikey(self) -> None:
        result = naming.name_to_structure("poly(ethylene)")
        assert result.inchikey is None
        assert "<svg" in result.svg

    def test_ambiguous_name_gets_plain_warnings(self) -> None:
        """OPSIN repeats itself here: it warns once for each of the groups."""
        assert naming.name_to_structure("dichlorobenzene").warnings == [
            "This name can mean more than one molecule. The drawing shows only one of them.",
            'The name does not say where to attach "chloro".',
        ]

    @pytest.mark.parametrize(
        ("name", "warning"),
        [
            ("rac-(1R,2S)-2-methylcyclohexan-1-ol", "means a mix of molecules"),
            ("(1RS,2SR)-2-methylcyclohexan-1-ol", "means a mix of molecules"),
            ("(+-)-butan-2-ol", "means a mix of molecules"),
            ("DL-alanine", "means a mix of molecules"),
            ("DL-lactic acid", "means a mix of molecules"),
            ("rac-camphor", "means a mix of molecules"),
            ("rel-(1R,2S)-2-methylcyclohexan-1-ol", "does not say which one it means"),
            ("trans-2-methylcyclohexan-1-ol", "does not say which one it means"),
            ("(R)-1,1'-binaphthalene-2,2'-diol", "in which direction the molecule is twisted"),
            ("(+)-butan-2-ol", 'The "(+)-" in this name was ignored'),
        ],
    )
    def test_stereochemistry_that_smiles_cannot_show(self, name: str, warning: str) -> None:
        """Without the warning, these look the same as a name for one specific molecule."""
        warnings = naming.name_to_structure(name).warnings
        assert len(warnings) == 1
        assert warning in warnings[0]

    @pytest.mark.parametrize(
        "name",
        [
            "(1R,2S)-2-methylcyclohexan-1-ol",
            "cis-1,2-dibromocyclohexane",
            "trans-but-2-ene",
            "trans-4-hydroxy-L-proline",
            "1,1'-binaphthalene-2,2'-diol",
        ],
    )
    def test_nothing_unshown_gets_no_warning(self, name: str) -> None:
        assert naming.name_to_structure(name).warnings == []

    @pytest.mark.parametrize("name", ["methylhexane", "methoxyphenol"])
    def test_word_stem_is_not_quoted_as_a_group(self, name: str) -> None:
        """OPSIN reports "meth" for both of them."""
        assert len(naming.name_to_structure(name).warnings) == 1

    @pytest.mark.parametrize(
        ("name", "gas"),
        [("oxygen", "dioxygen"), ("Nitrogen", "dinitrogen"), ("iodine", "diiodine")],
    )
    def test_element_that_people_know_as_a_gas_or_solid(self, name: str, gas: str) -> None:
        warnings = naming.name_to_structure(name).warnings
        assert len(warnings) == 1
        assert gas in warnings[0]
        assert naming.name_to_structure(gas).warnings == []
        assert naming.name_to_structure("helium").warnings == []

    @pytest.mark.parametrize(
        "name",
        ["not a chemical", "baking powder", "   ", "甲苯", "\N{TEST TUBE}", "[" * 500, "a\0b"],
    )
    def test_unreadable_names(self, name: str) -> None:
        with pytest.raises(NameNotRecognizedError) as error:
            naming.name_to_structure(name)
        assert error.value.details is not None
        assert error.value.details["reason"]

    def test_impossible_molecule(self) -> None:
        """OPSIN accepts this ion, but the chlorine has too many bonds."""
        with pytest.raises(InvalidStructureError):
            naming.name_to_structure("dimethylchloranuide")

    @pytest.mark.parametrize("name", ["kiliane", "nonanonacontanonactanonaliane"])
    def test_huge_molecule_is_refused_quickly(self, name: str) -> None:
        """Drawing 1,000 carbon atoms takes 3 seconds, and 9,999 takes minutes."""
        with pytest.raises(StructureTooLargeError):
            naming.name_to_structure(name)


class TestEverydayNames:
    """Names that OPSIN does not know, or reads as something else."""

    @pytest.mark.parametrize(
        ("name", "smiles", "main_name"),
        [
            ("aspirin", "CC(=O)Oc1ccccc1C(=O)O", "acetylsalicylic acid"),
            ("Tylenol", "CC(=O)Nc1ccc(O)cc1", "paracetamol"),
            ("SILDENAFIL", "CCCc1nn(C)c2c1[nH]c(nc2=O)-c1cc(ccc1OCC)S(=O)(=O)N1CCN(C)CC1", None),
            ("hydrogen", "[H][H]", "dihydrogen"),
            ("table salt", "[Na+].[Cl-]", "sodium chloride"),
            ("THF", "C1CCOC1", "oxolane"),
        ],
    )
    def test_everyday_names(self, name: str, smiles: str, main_name: str | None) -> None:
        result = naming.name_to_structure(name)

        assert is_same_skeleton(result.smiles, smiles)
        assert "<svg" in result.svg
        assert result.warnings == []
        assert result.source == "synonym"
        assert result.synonym is not None
        assert result.synonym.name == (main_name or name.lower())
        assert result.synonym.url == f"https://www.ebi.ac.uk/chebi/{result.synonym.id}"
        assert result.synonym.id.startswith("CHEBI:")

    def test_name_that_both_know_is_read_by_opsin(self) -> None:
        result = naming.name_to_structure("isopropanol")
        assert result.source == "tool"
        assert result.synonym is None

    def test_official_name_wins_over_its_parts(self) -> None:
        """OPSIN reads "methyl" and "dopa", and puts the methyl group on the nitrogen."""
        result = naming.name_to_structure("methyldopa")

        assert canonical(result.smiles) == canonical("C[C@](N)(Cc1ccc(O)c(O)c1)C(=O)O")
        assert result.source == "synonym"
        assert "Read as a systematic name" in result.warnings[0]

    def test_other_name_does_not_win_but_is_mentioned(self) -> None:
        """ChEBI lists it for phenylhydrazine, which is wrong."""
        result = naming.name_to_structure("hydrazobenzene")

        assert canonical(result.smiles) == canonical("c1ccccc1NNc1ccccc1")
        assert result.source == "tool"
        assert '"phenylhydrazine"' in result.warnings[0]

    def test_mix_of_mirror_images(self) -> None:
        result = naming.name_to_structure("thalidomide")

        assert "@" not in result.smiles
        assert len(result.warnings) == 1
        assert "means a mix of molecules" in result.warnings[0]

    @pytest.mark.parametrize("name", ["EDC", "quinone"])
    def test_letter_code_and_name_of_a_group(self, name: str) -> None:
        warnings = naming.name_to_structure(name).warnings
        assert len(warnings) == 1
        assert "can also stand for other molecules" in warnings[0]

    def test_name_with_several_meanings(self) -> None:
        with pytest.raises(AmbiguousNameError) as error:
            naming.name_to_structure("vitamin D")

        assert 'Enter the one you mean: "vitamin D2" or "calciol".' in error.value.message
        assert error.value.details == {"meanings": ["vitamin D2", "calciol"]}
        for meaning in ("vitamin D2", "calciol"):
            assert naming.name_to_structure(meaning).source == "synonym"


class TestAccuracy:
    """The numbers we publish."""

    WORKERS = 3

    def count_right(self, rows: list[dict[str, str]], is_right: Callable[[str, str], bool]) -> int:
        """Convert every name, and compare each result with the expected SMILES."""

        def count(share: list[dict[str, str]]) -> int:
            engine = OpsinEngine(timeout=20)
            right = 0
            try:
                for row in share:
                    name = NameToStructureRequest(name=row["name"]).name
                    try:
                        result = naming.name_to_structure(name, engine)
                    except ConversionError:
                        continue
                    assert "<svg" in result.svg
                    right += is_right(result.smiles, row["smiles"])
            finally:
                engine.stop()
            return right

        with ThreadPoolExecutor(self.WORKERS) as pool:
            return sum(
                pool.map(count, [rows[start :: self.WORKERS] for start in range(self.WORKERS)])
            )

    def test_systematic_names(self) -> None:
        """3,000 names from PubChem. The whole molecule has to be the same."""
        with gzip.open(DATA / "pubchem4000.tsv.gz", "rt", encoding="utf-8") as file:
            rows = [row for row in csv.DictReader(file, delimiter="\t") if row["name"]][:3000]
        assert len(rows) == 3000

        exact = self.count_right(rows, lambda a, b: canonical(a) == canonical(b))

        # 2,936 when this was written, with OPSIN 2.10.0
        assert exact >= 0.97 * len(rows), f"Only {exact} of {len(rows)} names were exact"

    def test_everyday_names(self) -> None:
        """1,128 names from ESOL. The SMILES there lack the stereochemistry, so it is not compared."""
        with (DATA / "esol.tsv").open(encoding="utf-8") as file:
            rows = list(csv.DictReader(file, delimiter="\t"))
        assert len(rows) == 1128

        right = self.count_right(rows, is_same_skeleton)

        # 962 when this was written, with ChEBI 258. Without the table: 624
        assert right >= 0.84 * len(rows), f"Only {right} of {len(rows)} names were right"


class TestSmilesToName:
    """Tests for smiles_to_name."""

    def test_not_available_yet(self) -> None:
        with pytest.raises(NotAvailableYetError):
            naming.smiles_to_name("CC(C)CC")
