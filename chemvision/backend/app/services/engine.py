"""Runs a worker process: starts it, limits its time, and replaces it when it fails.

worker.py is the other side.
"""

import itertools
import json
import subprocess  # nosec B404 - runs only the fixed command below
import sys
import threading
from collections import deque
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import structlog

from app.services.errors import EngineUnavailableError

logger = structlog.get_logger()

_BACKEND_ROOT = Path(__file__).resolve().parents[2]


class WorkerStoppedError(Exception):
    """The worker took too long or crashed on this request. The next request gets a new worker."""


class Queue:
    """A lock that goes to whoever has waited longest. threading.Lock does not promise that.

    With an ordinary lock, a conversion that asks twice in a row often gets both turns, and the others
    wait until they run out of time.
    """

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._is_taken = False
        self._waiting: deque[threading.Event] = deque()

    @contextmanager
    def turn(self, timeout: float | None = None) -> Iterator[None]:
        """Wait for a turn, and hold it for the "with" block. Raises TimeoutError."""
        with self._guard:
            my_turn = threading.Event()
            if self._is_taken:
                self._waiting.append(my_turn)
            else:
                self._is_taken = True
                my_turn.set()
        if not my_turn.wait(timeout):
            with self._guard:
                if not my_turn.is_set():  # it can still come at the last moment
                    self._waiting.remove(my_turn)
                    raise TimeoutError
        try:
            yield
        finally:
            with self._guard:
                if self._waiting:
                    self._waiting.popleft().set()
                else:
                    self._is_taken = False


class Engine:
    """One worker process that handles one request at a time. Safe to use from several threads."""

    def __init__(
        self,
        worker: str,
        timeout: float,
        startup_timeout: float = 30.0,
        queue_timeout: float = 10.0,
        command: Sequence[str] | None = None,
    ) -> None:
        """Prepare an engine without starting it.

        Args:
            worker: Name of the module to run, inside app.services.
            timeout: How many seconds one request may take.
            startup_timeout: How many seconds the worker may take to start.
            queue_timeout: How many seconds a request may wait for the ones before it.
            command: For tests: what to run instead of the module.
        """
        self._timeout = timeout
        self._startup_timeout = startup_timeout
        self._queue_timeout = queue_timeout
        self._command = command or (sys.executable, "-m", f"app.services.{worker}")
        self._logger = logger.bind(worker=worker)
        self._queue = Queue()
        self._process: subprocess.Popen[str] | None = None
        self._request_ids = itertools.count(1)

    def warm_up(self) -> None:
        """Start the worker ahead of the first request. Failure is only logged: requests try again."""
        try:
            with self._queue.turn():
                self._ensure_running()
        except EngineUnavailableError:
            self._logger.error("worker_warm_up_failed")

    def stop(self) -> None:
        """End the worker. The next request starts a new one."""
        with self._queue.turn():
            process, self._process = self._process, None
            if process is None:
                return
            try:
                process.communicate(timeout=5)  # closes stdin, which ends the worker's loop
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()

    def ask(self, **request: Any) -> dict[str, Any]:
        """Send one request to the worker and return its reply.

        Raises:
            WorkerStoppedError: if the worker took too long or crashed on this request.
            EngineUnavailableError: if it does not work at all, or is busy with other requests.
        """
        try:
            with self._queue.turn(self._queue_timeout):
                process = self._ensure_running()
                numbered_request = {**request, "id": next(self._request_ids)}
                reply = self._exchange(process, numbered_request, self._timeout)
        except TimeoutError as e:
            self._logger.warning("worker_busy")
            raise EngineUnavailableError() from e

        if reply is None:
            raise WorkerStoppedError()
        return reply

    def _ensure_running(self) -> subprocess.Popen[str]:
        if self._process is not None and self._process.poll() is None:
            return self._process

        self._logger.info("worker_starting")
        try:
            # User input is never part of the command: it reaches the worker through stdin, as JSON.
            # It gets its own session, so that Ctrl+C in a terminal reaches only the server
            self._process = subprocess.Popen(  # nosec B603
                self._command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                encoding="utf-8",
                errors="replace",
                cwd=_BACKEND_ROOT,
                start_new_session=True,
            )
            reply = self._exchange(self._process, None, self._startup_timeout)
        except (OSError, EngineUnavailableError) as e:
            self._logger.error("worker_start_failed", error=repr(e))
            raise EngineUnavailableError() from e
        # The time limit can end the process just as it reports to be ready
        if reply is None or reply["status"] != "ready" or self._process is None:
            self._discard()
            self._logger.error("worker_start_failed", reply=reply)
            raise EngineUnavailableError()
        return self._process

    def _exchange(
        self, process: subprocess.Popen[str], request: dict[str, Any] | None, timeout: float
    ) -> dict[str, Any] | None:
        """Send a request and wait for its reply. Without a request, wait for the "ready" message.

        Returns None if the worker died or took too long. After anything unexpected the worker is
        thrown away: a late or stray line must never become the answer to the next request.
        """
        assert process.stdin is not None and process.stdout is not None  # nosec B101
        expired = threading.Event()

        def expire() -> None:
            expired.set()
            process.kill()  # ends the readline() below

        timer = threading.Timer(timeout, expire)
        timer.start()
        try:
            if request is not None:
                process.stdin.write(json.dumps(request) + "\n")
                process.stdin.flush()
            line = process.stdout.readline()
        except BrokenPipeError:
            line = ""
        finally:
            timer.cancel()
            timer.join()

        reply = _parse_reply(line, expected_id=request["id"] if request else None)
        if expired.is_set() or reply is None:
            self._logger.warning("worker_lost", timed_out=expired.is_set(), last_line=line[:200])
            self._discard()
        if reply is None and line and not expired.is_set():
            raise EngineUnavailableError()
        return reply

    def _discard(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.communicate()
            self._process = None


def _parse_reply(line: str, expected_id: int | None) -> dict[str, Any] | None:
    """Read a line from the worker. Returns None unless it is the reply to this very request."""
    try:
        reply = json.loads(line)
    except ValueError:
        return None
    if not isinstance(reply, dict) or reply.get("id") != expected_id or "status" not in reply:
        return None
    return reply
