"""Runs the OPSIN worker process: starts it, limits its time, and replaces it when it fails."""

import json
import subprocess  # nosec B404 - runs only the fixed command below
import sys
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import structlog

from app.services.errors import EngineUnavailableError, NameTooComplexError

logger = structlog.get_logger()

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_WORKER_COMMAND = (sys.executable, "-m", "app.services.opsin_worker")


class OpsinEngine:
    """One worker process that reads one name at a time. Safe to use from several threads."""

    def __init__(
        self,
        timeout: float,
        startup_timeout: float = 30.0,
        queue_timeout: float = 10.0,
        command: Sequence[str] = _WORKER_COMMAND,
    ) -> None:
        self._timeout = timeout
        self._startup_timeout = startup_timeout
        self._queue_timeout = queue_timeout
        self._command = command
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None

    def warm_up(self) -> None:
        """Start the worker ahead of the first request. Failure is only logged: requests try again."""
        try:
            with self._lock:
                self._ensure_running()
        except EngineUnavailableError:
            logger.error("opsin_warm_up_failed")

    def stop(self) -> None:
        """End the worker. The next request starts a new one."""
        with self._lock:
            process, self._process = self._process, None
            if process is None:
                return
            try:
                process.communicate(timeout=5)  # closes stdin, which ends the worker's loop
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()

    def convert(self, name: str) -> dict[str, Any]:
        """Send one name to the worker and return its reply."""
        if not self._lock.acquire(timeout=self._queue_timeout):
            logger.warning("opsin_busy")
            raise EngineUnavailableError()
        try:
            process = self._ensure_running()
            reply = self._exchange(process, json.dumps(name), self._timeout)
        finally:
            self._lock.release()

        if reply is None:
            raise NameTooComplexError()
        return reply

    def _ensure_running(self) -> subprocess.Popen[str]:
        if self._process is not None and self._process.poll() is None:
            return self._process

        logger.info("opsin_starting")
        # Names are never part of the command: they reach the worker through stdin, as JSON.
        # It gets its own session, so that Ctrl+C in a terminal reaches only the server
        self._process = subprocess.Popen(  # nosec B603
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            encoding="utf-8",
            cwd=_BACKEND_ROOT,
            start_new_session=True,
        )
        reply = self._exchange(self._process, None, self._startup_timeout)
        if reply is None or reply.get("status") != "ready":
            self._discard()
            logger.error("opsin_start_failed")
            raise EngineUnavailableError()
        return self._process

    def _exchange(
        self, process: subprocess.Popen[str], request: str | None, timeout: float
    ) -> dict[str, Any] | None:
        """Send a line and wait for the reply. Returns None if the worker died or took too long."""
        assert process.stdin is not None and process.stdout is not None  # nosec B101
        expired = threading.Event()

        def expire() -> None:
            expired.set()
            process.kill()  # ends the readline() below

        timer = threading.Timer(timeout, expire)
        timer.start()
        try:
            if request is not None:
                process.stdin.write(request + "\n")
                process.stdin.flush()
            line = process.stdout.readline()
        except BrokenPipeError:
            line = ""
        finally:
            timer.cancel()
            timer.join()

        if expired.is_set() or not line:
            logger.warning("opsin_worker_lost", timed_out=expired.is_set())
            self._discard()
        if not line.endswith("\n"):
            return None
        reply: dict[str, Any] = json.loads(line)
        return reply

    def _discard(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.communicate()
            self._process = None
