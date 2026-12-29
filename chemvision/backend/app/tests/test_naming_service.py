"""Tests for the naming service, run against the real engine.

They compare molecules, not text: the same molecule can be written as many different SMILES strings.
"""

import csv
import gzip
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock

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
from app.services.structures import describe, is_same_skeleton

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
            ("NAC", "CC(=O)NC(CS)C(=O)O", "N-acetyl-L-cysteine"),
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

    @pytest.mark.parametrize(
        ("name", "smiles"),
        [
            # OPSIN reads "methyl" and "dopa", and puts the methyl group on the nitrogen
            ("methyldopa", "C[C@](N)(Cc1ccc(O)c(O)c1)C(=O)O"),
            ("nitroglycerine", "O=[N+]([O-])OCC(CO[N+](=O)[O-])O[N+](=O)[O-]"),
            ("phenoxyethanol", "OCCOc1ccccc1"),  # not 1-phenoxyethanol
            ("Azeton", "CC(C)=O"),  # German for acetone
        ],
    )
    def test_curated_name_wins_over_its_parts(self, name: str, smiles: str) -> None:
        result = naming.name_to_structure(name)

        assert canonical(result.smiles) == canonical(smiles)
        assert result.source == "synonym"
        assert "Read as a systematic name" in result.warnings[0]

    def test_unchecked_name_does_not_win_but_is_mentioned(self) -> None:
        """ChEBI lists it for dimethyl trisulfide, which its curators have not checked."""
        result = naming.name_to_structure("methyldisulfide")

        assert canonical(result.smiles) == canonical("CSSC")
        assert result.source == "tool"
        assert 'another molecule: "Dimethyl trisulfide" (CHEBI:4614).' in result.warnings[0]

    @pytest.mark.parametrize(
        ("name", "smiles"),
        [
            ("hydrazobenzene", "c1ccccc1NNc1ccccc1"),  # ChEBI: phenylhydrazine
            ("aluminum chloride", "Cl[Al](Cl)Cl"),  # ChEBI: with water
            ("zinc oxide", "[O-2].[Zn+2]"),  # ChEBI: drawn with a bond
        ],
    )
    def test_no_warning_without_a_real_difference(self, name: str, smiles: str) -> None:
        result = naming.name_to_structure(name)
        assert canonical(result.smiles) == canonical(smiles)
        assert result.source == "tool"
        assert result.warnings == []

    @pytest.mark.parametrize(
        ("name", "smiles"),
        [
            ("saccharin sodium", "O=C1[N-]S(=O)(=O)c2ccccc21.[Na+]"),
            (
                "L-thyroxine sodium",
                "N[C@@H](Cc1cc(I)c(Oc2cc(I)c(O)c(I)c2)c(I)c1)C(=O)[O-].[Na+]",
            ),
        ],
    )
    def test_salt_that_opsin_leaves_unfinished(self, name: str, smiles: str) -> None:
        """OPSIN returns the free acid next to a bare sodium atom."""
        result = naming.name_to_structure(name)
        assert canonical(result.smiles) == canonical(smiles)
        assert result.warnings == []

    @pytest.mark.parametrize(
        ("name", "warnings"),
        [
            ("diiron trisulfate", ["Read as a systematic name, it would be a different one"]),
            ("tin chloride", ["This metal forms several such compounds"]),
            ("sulfur monochloride", ["room for one more bond"]),
            ("D-ribulose", ["the open chain of a sugar"]),
            ("L-Lysopine", ["how the atoms are arranged in space"]),
            ("DL\N{NON-BREAKING HYPHEN}bufuralol", ["means a mix of molecules"]),
            ("(\N{MINUS SIGN})-dioxibrassinin", ['The "(-)" in this name was ignored']),
            ("glucose", []),
            ("Na(+)", []),
            ("SO3", []),
            ("(R)-(+)-limonene", []),
        ],
    )
    def test_warnings(self, name: str, warnings: list[str]) -> None:
        found = naming.name_to_structure(name).warnings
        assert len(found) == len(warnings)
        assert all(part in text for part, text in zip(warnings, found, strict=True))

    def test_sign_that_only_the_table_knows(self) -> None:
        """OPSIN ignores (+) and (-)."""
        smiles = {
            sign: naming.name_to_structure(f"({sign})-limonene").smiles for sign in ("+", "-")
        }
        assert canonical(smiles["+"]) == canonical("CC1=CC[C@H](C(C)=C)CC1")
        assert canonical(smiles["-"]) == canonical("CC1=CC[C@@H](C(C)=C)CC1")

    def test_symbol_of_an_element(self) -> None:
        """Fe is also a short name for Phe-Glu."""
        result = naming.name_to_structure("Fe")
        assert result.smiles == "[Fe]"
        assert "can also stand for other molecules" in result.warnings[0]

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

        assert error.value.message.endswith('Do you mean "vitamin D2" or "vitamin D3"?')
        assert error.value.details == {"meanings": ["vitamin D2", "vitamin D3"]}
        for meaning in ("vitamin D2", "vitamin D3"):
            assert naming.name_to_structure(meaning).source == "synonym"

    @pytest.mark.parametrize(
        ("meanings", "message"),
        [
            (["a", "The Name", "a", "b"], 'Do you mean "a" or "b"?'),
            (["the name", "THE NAME"], "Enter a systematic (IUPAC) name."),
            (list("abcdef"), 'for 6 molecules, such as "a", "b", "c", "d" and "e".'),
        ],
    )
    def test_suggested_meanings(self, meanings: list[str], message: str) -> None:
        engine = Mock(convert=lambda _name: {"status": "unclear", "meanings": meanings})
        with pytest.raises(AmbiguousNameError) as error:
            naming.name_to_structure("the name", engine)
        assert error.value.message.endswith(message)

    def test_many_other_meanings(self) -> None:
        reply = {**asdict(describe("CCO")), "status": "ok"}
        warnings = [["OTHER_MEANING", f'"{letter}" (CHEBI:1)'] for letter in "abcdef"]
        engine = Mock(convert=lambda _name: {**reply, "warnings": warnings})
        warning = naming.name_to_structure("the name", engine).warnings[0]
        assert "for 6 other molecules, such as" in warning
        assert "CHEBI:1), " in warning
        assert '"f"' not in warning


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

        # 963 when this was written, with ChEBI 258. Without the table: 624
        assert right >= 0.84 * len(rows), f"Only {right} of {len(rows)} names were right"


class TestSmilesToName:
    """Tests for smiles_to_name."""

    def test_not_available_yet(self) -> None:
        with pytest.raises(NotAvailableYetError):
            naming.smiles_to_name("CC(C)CC")
