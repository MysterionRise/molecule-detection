"""Tests for the worker's side of the conversation with the server."""

import json
import subprocess
import sys


def run_worker(setup: str, requests: str) -> subprocess.CompletedProcess[str]:
    """Run a worker that repeats the name it is sent, with parts of it replaced."""
    script = f"""
import os, sys, time
from app.services import worker
def start():
    return answer
def answer(request):
    return {{"status": "ok", "name": request["name"]}}
{setup}
worker.serve(start, first_request={{"name": "first"}})
"""
    command = [sys.executable, "-c", script]
    return subprocess.run(command, input=requests, capture_output=True, text=True, timeout=30)


def test_only_replies_reach_stdout() -> None:
    """Java and C++ code write to the file descriptor, past Python's sys.stdout."""
    result = run_worker(
        """
def start():
    os.write(1, b"[warning] from Java while it starts\\n")
    return answer
def answer(request):
    os.write(1, b"[warning] from RDKit\\n")
    print("from Python", flush=True)
    return {"status": "ok", "name": request["name"]}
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


def test_worker_that_fails_the_first_request_is_not_ready() -> None:
    result = run_worker('answer = lambda request: {"status": "none"}', "")

    assert json.loads(result.stdout) == {"status": "broken"}


def test_worker_without_a_parent_does_not_run_forever() -> None:
    """Nobody is left to stop it if the server is killed in the middle of a slow request."""
    result = run_worker(
        """
worker.MAX_SECONDS = 0.3
answer = lambda request: time.sleep(60 if request["name"] == "slow" else 0) or {"status": "ok"}
""",
        '{"id": 1, "name": "slow"}\n',
    )

    assert result.returncode == 1
    assert "Timeout" in result.stderr
