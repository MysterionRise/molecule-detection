"""Tests for finding the parts of a name that SMILES does not show, without starting OPSIN."""

import pytest

from app.services.stereo import find_unshown_stereo

IGNORED = "Optical rotation cannot be used to assign stereochemistry. This term was ignored: "
SEVERAL = "More than one undefined stereocenter for rac- or rel- mixture"


def kinds(name: str, extended_smiles: str, *ignored: str, rest: str | None = None) -> list[str]:
    found = find_unshown_stereo(name, extended_smiles, list(ignored), parse=lambda _: rest)
    return [kind for kind, _ in found]


@pytest.mark.parametrize(
    ("extension", "expected"),
    [
        ("", []),
        (" |$_AV:1;2;3;4;O$|", []),
        (" |$star_e;;;star_e$,$_AV:alpha;1;2;omega$,Sg:n:1,2::ht|", []),
        (" |$_AV:r,;o1:;wU:$|", []),
        (" |$_AV:1;2;3;4;O$,r|", ["RACEMIC"]),
        (" |$_AV:1;2;3;4;O$,&1:1|", ["RACEMIC"]),
        (" |$_AV:1;2;3;4;O$,o1:1|", ["RELATIVE"]),
        (" |$_AV:1;2;3;4;O$,wU:0.0|", ["AXIAL"]),
        (" |$_AV:1;2;3;4;O$,wD:0.0,r|", ["RACEMIC", "AXIAL"]),
    ],
)
def test_flags_after_the_smiles(extension: str, expected: list[str]) -> None:
    assert kinds("a name", "C[C@H](CC)O" + extension) == expected


@pytest.mark.parametrize("flag", ["r", "o1:1,2"])
def test_molecule_that_is_its_own_mirror_image(flag: str) -> None:
    meso, chiral = "C[C@H]([C@H](C)O)O", "C[C@@H]([C@H](C)O)O"
    assert kinds("a name", f"{meso} |{flag}|") == []
    assert len(kinds("a name", f"{chiral} |{flag}|")) == 1


@pytest.mark.parametrize(
    ("name", "ignored", "expected"),
    [
        ("(+-)-camphor", [IGNORED + "(+-)-", SEVERAL], ["RACEMIC"]),
        ("(+/-)-camphor", [IGNORED + "(+/-)-", SEVERAL], ["RACEMIC"]),
        ("rac-camphor", [SEVERAL], ["RACEMIC"]),
        ("rel-camphor", [SEVERAL], ["RELATIVE"]),
        ("DL-lactic acid", [], ["RACEMIC"]),
        ("(+)-camphor", [IGNORED + "(+)-"], ["OPTICAL_ROTATION"]),
        ("rac-a; (+)-b", [IGNORED + "(+)-"], ["RACEMIC", "OPTICAL_ROTATION"]),
        ("a name", ["Something new"], ["UNKNOWN"]),
    ],
)
def test_parts_of_the_name_that_opsin_ignores(
    name: str, ignored: list[str], expected: list[str]
) -> None:
    assert kinds(name, "CC(CC)O", *ignored) == expected


def test_cis_and_trans() -> None:
    chiral, meso = "Br[C@H]1[C@@H](CCCC1)Br", "Br[C@H]1[C@H](CCCC1)Br"
    name = "1,2-dibromocyclohexane"
    assert kinds(f"trans-{name}", chiral, rest="BrC1C(CCCC1)Br") == ["RELATIVE"]
    assert kinds(f"cis-{name}", meso, rest="BrC1C(CCCC1)Br") == []
    # The rest of the name already picks a mirror image
    assert kinds("trans-4-hydroxy-L-proline", chiral, rest="OC1C[C@H](NC1)C(=O)O") == []
    assert kinds("trans-something", chiral, rest=None) == []
