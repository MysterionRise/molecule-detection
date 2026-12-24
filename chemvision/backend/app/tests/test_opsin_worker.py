"""Tests for the worker's side of the conversation, without starting Java."""

import json
import subprocess
import sys

import pytest

from app.services.opsin_worker import _mirror_images


def run_worker(setup: str, requests: str) -> subprocess.CompletedProcess[str]:
    """Run the worker with parts of it replaced."""
    script = f"""
import os, sys, time
from app.services import opsin_worker as worker
worker.convert = lambda opsin, name: {{"status": "ok", "name": name}}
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
def convert(opsin, name):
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
worker.convert = lambda opsin, name: time.sleep(60 if name == "slow" else 0) or {"status": "ok"}
""",
        '{"id": 1, "name": "slow"}\n',
    )

    assert result.returncode == 1
    assert "Timeout" in result.stderr


@pytest.mark.parametrize(
    ("extended_smiles", "expected"),
    [
        ("CCO |$_AV:1;2;O$|", None),
        ("CCO", None),
        ("[*:1]CC[*:2] |$star_e;;;star_e$,$_AV:alpha;1;2;omega$,Sg:n:1,2::ht|", None),
        ("C[C@H](CC)O |$_AV:1;2;3;4;O$,r|", "RACEMIC"),
        ("C[C@H](CC)O |$_AV:1;2;3;4;O$,&1:1|", "RACEMIC"),
        ("C[C@H](CC)O |$_AV:1;2;3;4;O$,o1:1|", "RELATIVE"),
        ("CO |$_AV:r,;o1:$|", None),
    ],
)
def test_mirror_images(extended_smiles: str, expected: str | None) -> None:
    assert _mirror_images(extended_smiles) == expected
