"""Child process that proposes names for structures, with Openclatura and Orthonym.

Nobody may see a name from here before opsin_worker.py has read it back as the same molecule. It cannot
do that itself: Orthonym needs an older OPSIN, and a process can only load one.
See worker.py for how it talks to the web server, and ADR 0007 for the choice of the two programs.
"""

import logging
import os
import sys
from collections.abc import Callable
from typing import Any

import jdk4py
from rdkit import RDLogger

from app.services import worker

_ORTHONYM_SETTINGS = {
    "JAVA_HOME": str(jdk4py.JAVA_HOME),
    "ORTHONYM_JVM_XMX": "128m",
    # How many molecules it remembers. The default is 20,000
    "ORTHONYM_PROCESS_CACHE": "100",
    # Leave no files behind. They would save no time either
    "ORTHONYM_LEXICON_CACHE": "off",
    "ORTHONYM_JVM_CDS": "off",
    "JAVA_TOOL_OPTIONS": "-XX:+ErrorFileToStderr",  # the report after a crash
}


def _load_openclatura() -> worker.Answer:
    from openclatura import name

    def propose(request: dict[str, Any]) -> dict[str, Any]:
        text = name(request["smiles"], style="iupac2013").name
        return {"status": "ok", "name": text, "is_preferred": False} if text else {"status": "none"}

    return propose


def _load_orthonym() -> worker.Answer:
    worker.forget_java_options()
    os.environ.update(_ORTHONYM_SETTINGS)  # it reads them while it is imported
    from orthonym import Orthonym
    from orthonym.tiers import emit_tier_flags

    # "best-effort" first looks for the preferred IUPAC name, and then for any other
    orthonym = Orthonym(**emit_tier_flags("best-effort"))

    def propose(request: dict[str, Any]) -> dict[str, Any]:
        result = orthonym.name_tiered(request["smiles"])
        if result["tier"] == "abstain":  # then its "name" is a reason
            return {"status": "none"}
        is_preferred = result["tier"] == "pin_verified"
        return {"status": "ok", "name": result["name"], "is_preferred": is_preferred}

    return propose


def start() -> worker.Answer:
    """Load both programs."""
    # They comment on many molecules, and all of that would end up in the server's log
    logging.disable(logging.WARNING)
    RDLogger.DisableLog("rdApp.*")  # type: ignore[attr-defined]
    programs = {"openclatura": _load_openclatura(), "orthonym": _load_orthonym()}
    return lambda request: answer(programs, request)


def answer(
    programs: dict[str, Callable[[dict[str, Any]], dict[str, Any]]], request: dict[str, Any]
) -> dict[str, Any]:
    """Ask one of the programs to name a molecule. They are young, so expect any kind of error."""
    try:
        return programs[request["program"]](request)
    except Exception as e:
        print(f"{request['program']} failed: {e!r}", file=sys.stderr)
        return {"status": "none"}


if __name__ == "__main__":
    worker.serve(start, first_request={"program": "orthonym", "smiles": "CCO"})
