"""The worker's side of the conversation with the web server. See engine.py for the other side.

A worker reads one request per line from stdin, as JSON, and writes one JSON reply per line to stdout.
A reply carries the id of its request.
"""

import faulthandler
import json
import os
import sys
from collections.abc import Callable
from typing import Any, TextIO

Answer = Callable[[dict[str, Any]], dict[str, Any]]

# The parent stops slow work much earlier. This is for a worker whose parent was killed meanwhile
MAX_SECONDS = 60.0


def serve(start: Callable[[], Answer], first_request: dict[str, Any]) -> None:
    """Start, and answer requests until the parent closes stdin.

    Args:
        start: Loads everything and returns the function that answers requests.
        first_request: A request that must get the status "ok" before the worker reports to be ready.
    """
    replies = _take_over_stdout()  # before Java starts

    def send(reply: dict[str, Any]) -> None:
        replies.write(json.dumps(reply) + "\n")
        replies.flush()

    faulthandler.dump_traceback_later(MAX_SECONDS, exit=True)
    answer = start()
    # The first request is slow. It also proves that all parts work
    ready = answer(first_request)["status"] == "ok"
    faulthandler.cancel_dump_traceback_later()
    send({"status": "ready" if ready else "broken"})

    for line in sys.stdin:
        request = json.loads(line)
        faulthandler.dump_traceback_later(MAX_SECONDS, exit=True)
        reply = answer(request)
        faulthandler.cancel_dump_traceback_later()
        send({"id": request["id"], **reply})


def _take_over_stdout() -> TextIO:
    """Return the real stdout, for replies only. Whatever else is printed goes to stderr from now on.

    Java prints its own warnings to stdout, where the parent would take them for a reply.
    """
    replies = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    return replies


def forget_java_options() -> None:
    """Keep Java to our own options. It adds those in these variables, and could ignore our limits."""
    for variable in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS"):
        os.environ.pop(variable, None)
