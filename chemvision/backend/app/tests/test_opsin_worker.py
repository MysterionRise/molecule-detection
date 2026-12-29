"""Tests for the worker's side of the conversation, without starting Java."""

import json
import subprocess
import sys
from typing import Any
from unittest.mock import Mock

import pytest

from app.services import opsin_worker
from app.services.synonyms import Meaning, Synonym, Trust


def run_worker(setup: str, requests: str) -> subprocess.CompletedProcess[str]:
    """Run the worker with parts of it replaced."""
    script = f"""
import os, sys, time
from app.services import opsin_worker as worker
worker.convert = lambda opsin, table, name: {{"status": "ok", "name": name}}
worker._start_opsin = lambda: None
{setup}
worker.main()
"""
    command = [sys.executable, "-c", script]
    return subprocess.run(command, input=requests, capture_output=True, text=True, timeout=30)


def test_only_replies_reach_stdout() -> None:
    """Java and C++ code write to the file descriptor, past Python's sys.stdout."""
    result = run_worker(
        """
def start():
    os.write(1, b"[warning] from Java while it starts\\n")
def convert(opsin, table, name):
    os.write(1, b"[warning] from RDKit\\n")
    print("from Python", flush=True)
    return {"status": "ok", "name": name}
worker._start_opsin, worker.convert = start, convert
""",
        '{"id": 7, "name": "a"}\n{"id": 8, "name": "b"}\n',
    )

    assert [json.loads(line) for line in result.stdout.splitlines()] == [
        {"status": "ready"},
        {"id": 7, "status": "ok", "name": "a"},
        {"id": 8, "status": "ok", "name": "b"},
    ]
    assert "from Java while it starts" in result.stderr
    assert result.returncode == 0


def test_worker_without_a_parent_does_not_run_forever() -> None:
    """Nobody is left to stop it if the server is killed in the middle of a slow name."""
    result = run_worker(
        """
worker.MAX_SECONDS = 0.3
worker.convert = lambda opsin, table, name: time.sleep(60 if name == "slow" else 0) or {"status": "ok"}
""",
        '{"id": 1, "name": "slow"}\n',
    )

    assert result.returncode == 1
    assert "Timeout" in result.stderr


ETHANOL, ETHER = "CCO", "COC"
OPSIN_FAILS = {"status": "unreadable", "reason": "a reason"}
DOUBT = ["APPEARS_AMBIGUOUS", "a detail"]


def reads(smiles: str, *warnings: list[str]) -> dict[str, Any]:
    return {"status": "ok", "smiles": smiles, "warnings": list(warnings)}


def lists(trust: Trust, *smiles: str, is_racemate: bool = False) -> Synonym:
    meanings = [Meaning(f"CHEBI:{n}", f"name {n}", s) for n, s in enumerate(smiles, start=1)]
    return Synonym(meanings, trust, is_racemate)


@pytest.fixture
def convert(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Decide between a reply of OPSIN and an entry of the table. Returns a short form of the reply."""

    def run(reply: dict[str, Any], entry: Synonym | None, name: str = "a name") -> list[Any]:
        monkeypatch.setattr(opsin_worker, "read_systematic_name", lambda _opsin, _name: reply)
        result = opsin_worker.convert(None, Mock(find=lambda _name: entry), name)
        if result["status"] != "ok":
            return [result["status"]]
        source = "table" if "synonym" in result else "opsin"
        return [source, result["smiles"], *(kind for kind, _ in result["warnings"])]

    return run


class TestWhichAnswerCounts:
    """The table in ADR 0006, row by row."""

    @pytest.mark.parametrize("trust", Trust)
    def test_opsin_cannot_read_it(self, convert: Any, trust: Trust) -> None:
        warnings = ["LOOSE_NAME"] if trust == Trust.LOOSE else []
        assert convert(OPSIN_FAILS, lists(trust, ETHANOL)) == ["table", ETHANOL, *warnings]
        assert convert(OPSIN_FAILS, lists(trust, ETHANOL, ETHER)) == ["unclear"]

    @pytest.mark.parametrize("status", ["invalid", "too_large"])
    def test_opsin_has_no_usable_answer(self, convert: Any, status: str) -> None:
        assert convert({"status": status}, None) == [status]
        assert convert({"status": status}, lists(Trust.UNSURE, ETHANOL)) == ["table", ETHANOL]

    def test_table_does_not_know_it(self, convert: Any) -> None:
        assert convert(reads(ETHANOL, DOUBT), None) == ["opsin", ETHANOL, "APPEARS_AMBIGUOUS"]
        assert convert(OPSIN_FAILS, None) == ["unreadable"]

    def test_we_checked_the_name(self, convert: Any) -> None:
        """Also if only the arrangement in space differs."""
        assert convert(reads(ETHER), lists(Trust.CHECKED, ETHANOL)) == ["table", ETHANOL]
        assert convert(reads(ETHER), lists(Trust.CHECKED, ETHANOL, ETHER)) == ["unclear"]
        left, right = "C[C@H](N)O", "C[C@@H](N)O"
        assert convert(reads(left), lists(Trust.CHECKED, right)) == ["table", right]

    @pytest.mark.parametrize("trust", set(Trust) - {Trust.CHECKED})
    def test_both_mean_the_same(self, convert: Any, trust: Trust) -> None:
        assert convert(reads("OCC", DOUBT), lists(trust, ETHANOL)) == [
            "opsin",
            "OCC",
            "APPEARS_AMBIGUOUS",
        ]
        assert convert(reads("[O-2].[Zn+2]"), lists(trust, "O=[Zn]")) == ["opsin", "[O-2].[Zn+2]"]

    @pytest.mark.parametrize("trust", set(Trust) - {Trust.CHECKED})
    def test_one_of_several_meanings_is_the_same(self, convert: Any, trust: Trust) -> None:
        answer = ["opsin", ETHANOL, "OTHER_MEANING"]
        assert convert(reads(ETHANOL), lists(trust, ETHER, ETHANOL)) == answer
        assert convert(reads(ETHANOL), lists(trust, ETHANOL, ETHER)) == answer

    def test_curated_name(self, convert: Any) -> None:
        answer = ["table", ETHANOL, "OTHER_READING"]
        assert convert(reads(ETHER), lists(Trust.CURATED, ETHANOL)) == answer
        assert convert(reads(ETHER, DOUBT), lists(Trust.CURATED, ETHANOL)) == answer

    def test_curated_mix_of_mirror_images(self, convert: Any) -> None:
        entry = lists(Trust.CURATED, ETHANOL, is_racemate=True)
        assert convert(reads(ETHER), entry) == ["table", ETHANOL, "OTHER_READING", "RACEMIC"]

    @pytest.mark.parametrize("trust", [Trust.UNSURE, Trust.LOOSE])
    def test_name_that_can_be_wrong(self, convert: Any, trust: Trust) -> None:
        """It counts only if OPSIN has doubts itself."""
        entry = lists(trust, ETHANOL)
        assert convert(reads(ETHER), entry) == ["opsin", ETHER, "OTHER_MEANING"]
        assert convert(reads(ETHER, DOUBT), entry)[:3] == ["table", ETHANOL, "OTHER_READING"]

    @pytest.mark.parametrize("trust", [Trust.CURATED, Trust.UNSURE, Trust.LOOSE])
    def test_several_other_meanings(self, convert: Any, trust: Trust) -> None:
        answer = ["opsin", ETHER, "APPEARS_AMBIGUOUS", "OTHER_MEANING", "OTHER_MEANING"]
        assert convert(reads(ETHER, DOUBT), lists(trust, ETHANOL, "CCCO")) == answer

    def test_sign_that_opsin_ignores(self, convert: Any) -> None:
        """OPSIN draws no arrangement for (-)-menthol. The table knows it."""
        flat, left = "CC(N)O", "C[C@H](N)O"
        ignored = reads(flat, ["OPTICAL_ROTATION", "(-)"])
        assert convert(ignored, lists(Trust.CURATED, left), "(-)-a name") == ["table", left]
        keeps_opsin = ["opsin", flat, "OPTICAL_ROTATION"]
        assert convert(ignored, lists(Trust.UNSURE, left), "(-)-a name") == keeps_opsin
        assert convert(ignored, lists(Trust.CURATED, flat), "(-)-a name") == keeps_opsin
        assert convert(ignored, lists(Trust.CURATED, left), "(R)-(-)-a name") == keeps_opsin
        assert convert(ignored, lists(Trust.CURATED, left, flat), "(-)-a name") == keeps_opsin

    @pytest.mark.parametrize("trust", Trust)
    def test_salt_that_opsin_leaves_unfinished(self, convert: Any, trust: Trust) -> None:
        """OPSIN reads "phenol sodium salt" as phenol and the metal."""
        warnings = ["LOOSE_NAME"] if trust == Trust.LOOSE else []
        salt = "[Na+].[O-]c1ccccc1"
        answer = ["table", salt, *warnings]
        assert convert(reads("Oc1ccccc1.[Na]"), lists(trust, salt)) == answer


class TestGeneralWarnings:
    """These do not depend on who gave the answer."""

    @pytest.mark.parametrize("name", ["tin chloride", "Iron oxide"])
    def test_metal_with_several_charges(self, convert: Any, name: str) -> None:
        assert convert(reads("Cl[Sn]Cl"), None, name)[2:] == ["UNSTATED_CHARGE"]
        assert convert(OPSIN_FAILS, lists(Trust.CURATED, "Cl[Sn]Cl"), name)[2:] == [
            "UNSTATED_CHARGE"
        ]

    @pytest.mark.parametrize("name", ["tin(II) chloride", "zinc chloride", "tin chloride oxide"])
    def test_metal_with_one_charge(self, convert: Any, name: str) -> None:
        assert convert(reads("Cl[Sn]Cl"), None, name)[2:] == []

    def test_open_sugar(self, convert: Any) -> None:
        chain = "O=CC(O)C(O)C(O)CO"
        assert convert(reads(chain), None, "D-lyxose")[2:] == ["OPEN_CHAIN"]
        assert convert(reads(chain), None, "aldehydo-D-lyxose")[2:] == []

    def test_only_opsin_makes_radicals_by_mistake(self, convert: Any) -> None:
        assert convert(reads("F[C]Cl"), None)[2:] == ["FREE_VALENCE"]
        assert convert(OPSIN_FAILS, lists(Trust.CURATED, "[N]=O"))[2:] == []
