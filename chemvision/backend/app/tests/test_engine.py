"""Tests for running the worker process: time limits, crashes and restarts.

Small scripts stand in for the real worker, so that they can misbehave on demand.
"""

import os
import signal
import sys
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.services.engine import Engine, Queue, WorkerStoppedError
from app.services.errors import EngineUnavailableError

FAKE_WORKER = """
import json, os, sys, time
print('{"status": "ready"}', flush=True)
for line in sys.stdin:
    request = json.loads(line)
    name = request["name"]
    if name == "noise":
        print("[warning] something from Java", flush=True)
    if name == "late":
        print(json.dumps({"id": request["id"] - 1, "status": "ok", "name": "old"}), flush=True)
    if name == "hang":
        time.sleep(60)
    if name == "crash":
        os._exit(1)
    if name == "slow":
        time.sleep(0.5)
    reply = {"id": request["id"], "status": "ok", "name": name, "pid": os.getpid()}
    print(json.dumps(reply), flush=True)
"""

EngineFactory = Callable[..., Engine]


def wait_until_waiting(queue: Queue, number: int) -> None:
    deadline = time.monotonic() + 5
    while len(queue._waiting) < number:
        assert time.monotonic() < deadline, "This took too long"
        time.sleep(0.001)


@pytest.fixture
def make_engine() -> Iterator[EngineFactory]:
    engines: list[Engine] = []

    def make(
        script: str = FAKE_WORKER,
        timeout: float = 5,
        startup_timeout: float = 10,
        queue_timeout: float = 10,
    ) -> Engine:
        command = [sys.executable, "-c", script]
        engines.append(Engine("", timeout, startup_timeout, queue_timeout, command))
        return engines[-1]

    yield make
    for engine in engines:
        engine.stop()


def test_one_process_serves_many_names(make_engine: EngineFactory) -> None:
    engine = make_engine()
    replies = [engine.ask(name=name) for name in ("a", "b\nc", "\N{GREEK SMALL LETTER ALPHA}")]
    assert [reply["name"] for reply in replies] == ["a", "b\nc", "\N{GREEK SMALL LETTER ALPHA}"]
    assert len({reply["pid"] for reply in replies}) == 1


def test_slow_name_is_stopped_and_the_next_one_works(make_engine: EngineFactory) -> None:
    engine = make_engine(timeout=0.5)
    first = engine.ask(name="a")["pid"]

    started = time.monotonic()
    with pytest.raises(WorkerStoppedError):
        engine.ask(name="hang")
    assert time.monotonic() - started < 3

    assert engine.ask(name="b")["pid"] != first


def test_crash_is_reported_and_the_next_name_works(make_engine: EngineFactory) -> None:
    engine = make_engine()
    with pytest.raises(WorkerStoppedError):
        engine.ask(name="crash")
    assert engine.ask(name="b")["name"] == "b"


class LateTimer:
    """Fires at the last possible moment: when it is cancelled, after the reply was read."""

    def __init__(self, interval: float, function: Callable[[], None]) -> None:
        self.cancel = function

    def start(self) -> None:
        """Do not count down."""

    def join(self) -> None:
        """There is no thread to wait for."""


def test_time_limit_hit_just_as_the_answer_arrives(
    make_engine: EngineFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The answer still counts, and the killed worker must not spoil the next name."""
    engine = make_engine()
    for number in range(10):
        engine.warm_up()
        with monkeypatch.context() as patched:
            patched.setattr("app.services.engine.threading.Timer", LateTimer)
            assert engine.ask(name=f"late {number}")["name"] == f"late {number}"
        assert engine.ask(name=f"next {number}")["name"] == f"next {number}"


def test_start_limit_hit_just_as_the_worker_gets_ready(
    make_engine: EngineFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = make_engine()
    with monkeypatch.context() as patched:
        patched.setattr("app.services.engine.threading.Timer", LateTimer)
        with pytest.raises(EngineUnavailableError):
            engine.ask(name="a")
    assert engine.ask(name="b")["name"] == "b"


def test_worker_that_died_while_idle_is_replaced(make_engine: EngineFactory) -> None:
    engine = make_engine()
    pid = engine.ask(name="a")["pid"]
    os.kill(pid, signal.SIGKILL)
    time.sleep(0.2)
    assert engine.ask(name="b")["pid"] != pid


@pytest.mark.parametrize(
    "script",
    [
        "raise SystemExit('Java is missing')",
        'print(\'{"status": "broken"}\', flush=True); import time; time.sleep(60)',
        "import time; time.sleep(60)",
        "print('noise', flush=True); print('{\"status\": \"ready\"}', flush=True); input()",
    ],
    ids=["exits", "says it is broken", "never gets ready", "prints something else first"],
)
def test_worker_that_does_not_start(make_engine: EngineFactory, script: str) -> None:
    engine = make_engine(script, startup_timeout=0.5)
    engine.warm_up()  # must not raise: the server has to start without the engine
    with pytest.raises(EngineUnavailableError):
        engine.ask(name="a")


def test_missing_program_is_reported_as_unavailable() -> None:
    engine = Engine("", timeout=1, command=["/no/such/program"])
    engine.warm_up()
    with pytest.raises(EngineUnavailableError):
        engine.ask(name="a")


@pytest.mark.parametrize("name", ["noise", "late"])
def test_stray_line_never_becomes_an_answer(make_engine: EngineFactory, name: str) -> None:
    """One extra line would otherwise hand every later request the answer before its own."""
    engine = make_engine()
    with pytest.raises(EngineUnavailableError):
        engine.ask(name=name)
    assert [engine.ask(name=next_name)["name"] for next_name in "abc"] == ["a", "b", "c"]


def test_busy_engine_gives_up_waiting(make_engine: EngineFactory) -> None:
    engine = make_engine(queue_timeout=0.1)
    engine.warm_up()
    slow = threading.Thread(target=engine.ask, kwargs={"name": "slow"})
    slow.start()
    time.sleep(0.1)
    with pytest.raises(EngineUnavailableError):
        engine.ask(name="a")
    slow.join()
    assert engine.ask(name="a")["name"] == "a"


def test_parallel_calls_get_their_own_answers(make_engine: EngineFactory) -> None:
    engine = make_engine()
    names = [f"name {number}" for number in range(200)]
    with ThreadPoolExecutor(16) as pool:
        replies = pool.map(lambda name: engine.ask(name=name), names)
        assert [reply["name"] for reply in replies] == names


def test_the_longest_wait_comes_first() -> None:
    """Otherwise a conversion that asks twice in a row can keep the others waiting."""
    queue = Queue()
    order: list[int] = []

    def take_a_turn(number: int) -> None:
        with queue.turn():
            order.append(number)

    with ThreadPoolExecutor(20) as pool:
        with queue.turn():
            for number in range(20):
                pool.submit(take_a_turn, number)
                wait_until_waiting(queue, number + 1)
    assert order == list(range(20))


def test_whoever_gave_up_gets_no_turn() -> None:
    queue = Queue()
    with queue.turn():
        with pytest.raises(TimeoutError), queue.turn(timeout=0.01):
            pass
    with queue.turn(timeout=0):
        pass


def test_turn_ends_after_an_error() -> None:
    queue = Queue()
    with pytest.raises(ValueError, match="mistake"), queue.turn():
        raise ValueError("mistake")
    with queue.turn(timeout=0):
        pass


def test_stop_can_be_repeated_and_undone(make_engine: EngineFactory) -> None:
    engine = make_engine()
    engine.stop()
    first = engine.ask(name="a")["pid"]
    engine.stop()
    engine.stop()
    assert engine.ask(name="a")["pid"] != first
