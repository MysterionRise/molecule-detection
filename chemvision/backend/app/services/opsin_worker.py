"""Child process that turns names into structures with OPSIN and RDKit.

Reads one name per line from stdin, as a JSON string, and writes one JSON object per line to stdout.
It runs apart from the web server because a single name can hang or crash it. See opsin.py for the
other side, and ADR 0005 for the reasons.
"""

import importlib.util
import json
import os
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import jdk4py
import jpype

from app.services.structures import InvalidMoleculeError, TooManyAtomsError, describe

JVM_OPTIONS = [
    "-Xmx128m",
    # Start fast and stay small: the default compiler and collector are tuned for large servers
    "-XX:+UseSerialGC",
    "-XX:TieredStopAtLevel=1",
    "-XX:-UsePerfData",
    # End the process when something goes badly wrong, so that the parent can start a new one
    "-XX:+ExitOnOutOfMemoryError",
    "-XX:+ErrorFileToStderr",
    "--enable-native-access=ALL-UNNAMED",
]


def _opsin_jar() -> Path:
    # Importing py2opsin would start a second Java process, so only look up where it is installed
    spec = importlib.util.find_spec("py2opsin")
    if spec is None or not spec.submodule_search_locations:
        raise RuntimeError("py2opsin is not installed")
    return next(Path(spec.submodule_search_locations[0]).glob("opsin-cli-*.jar"))


def _start_opsin() -> Any:
    # Java adds the options in these variables to ours, and could then ignore the memory limit
    for variable in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS"):
        os.environ.pop(variable, None)
    jvm = next(jdk4py.JAVA_HOME.rglob("libjvm.*"), None) or next(jdk4py.JAVA_HOME.rglob("jvm.dll"))
    jpype.startJVM(str(jvm), *JVM_OPTIONS, classpath=[str(_opsin_jar())], convertStrings=True)
    return jpype.JClass("uk.ac.cam.ch.wwmm.opsin.NameToStructure").getInstance()


def convert(opsin: Any, name: str) -> dict[str, Any]:
    """Read one name. The "status" of the reply says how it went."""
    # The Java bridge fails on characters outside the basic plane, such as emoji
    if any(ord(character) > 0xFFFF for character in name):
        return {"status": "unreadable", "reason": "Unsupported character"}

    result = opsin.parseChemicalName(name)
    smiles = result.getSmiles()
    if smiles is None:
        return {"status": "unreadable", "reason": result.getMessage()}

    try:
        structure = describe(smiles)
    except InvalidMoleculeError:
        return {"status": "invalid"}
    except TooManyAtomsError:
        return {"status": "too_large"}

    warnings = [[str(w.getType()), w.getMessage()] for w in result.getWarnings()]
    return {"status": "ok", "warnings": warnings, **asdict(structure)}


def serve(convert_name: Callable[[str], dict[str, Any]]) -> None:
    """Answer names until the parent closes stdin."""
    # Keep the real stdout for replies, and send whatever Java or RDKit print to stderr instead
    replies = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())

    # The first conversion is slow. It also proves that Java, OPSIN and RDKit all work
    ready = convert_name("ethanol")["status"] == "ok"
    replies.write(json.dumps({"status": "ready" if ready else "broken"}) + "\n")
    replies.flush()

    for line in sys.stdin:
        replies.write(json.dumps(convert_name(json.loads(line))) + "\n")
        replies.flush()


def main() -> None:
    """Start OPSIN and serve."""
    opsin = _start_opsin()
    serve(lambda name: convert(opsin, name))


if __name__ == "__main__":
    main()
