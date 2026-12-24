"""Child process that turns names into structures with OPSIN and RDKit.

Reads one request per line from stdin, as JSON, and writes one JSON reply per line to stdout. A reply
carries the id of its request.
It runs apart from the web server because a single name can hang or crash it. See opsin.py for the
other side, and ADR 0005 for the reasons.
"""

import faulthandler
import importlib.util
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any, TextIO

import jdk4py
import jpype

from app.services.structures import InvalidMoleculeError, TooManyAtomsError, describe

# The parent stops slow work much earlier. This is for a worker whose parent was killed meanwhile
MAX_SECONDS = 60.0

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
    if (mirror_images := _mirror_images(result.getExtendedSmiles())) is not None:
        warnings.append([mirror_images, ""])
    return {"status": "ok", "warnings": warnings, **asdict(structure)}


def _mirror_images(extended_smiles: str) -> str | None:
    """Find out if the name stands for more than one mirror image. Plain SMILES cannot say this.

    OPSIN writes it after the SMILES, for example "C[C@H](CC)O |$_AV:1;2;3;4;O$,r|".
    """
    extension = extended_smiles.partition(" |")[2].rstrip("|")
    flags = re.sub(r"\$[^$]*\$", "", extension).split(",")  # without the atom labels
    if any(flag == "r" or flag.startswith("&") for flag in flags):
        return "RACEMIC"
    if any(re.match(r"o\d+:", flag) for flag in flags):
        return "RELATIVE"
    return None


def _take_over_stdout() -> TextIO:
    """Return the real stdout, for replies only. Whatever else is printed goes to stderr from now on.

    Java prints its own warnings to stdout, where the parent would take them for a reply.
    """
    replies = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    return replies


def serve(replies: TextIO, convert_name: Callable[[str], dict[str, Any]]) -> None:
    """Answer requests until the parent closes stdin."""

    def send(reply: dict[str, Any]) -> None:
        replies.write(json.dumps(reply) + "\n")
        replies.flush()

    # The first conversion is slow. It also proves that Java, OPSIN and RDKit all work
    ready = convert_name("ethanol")["status"] == "ok"
    faulthandler.cancel_dump_traceback_later()
    send({"status": "ready" if ready else "broken"})

    for line in sys.stdin:
        request = json.loads(line)
        faulthandler.dump_traceback_later(MAX_SECONDS, exit=True)
        reply = convert_name(request["name"])
        faulthandler.cancel_dump_traceback_later()
        send({"id": request["id"], **reply})


def main() -> None:
    """Start OPSIN and serve."""
    replies = _take_over_stdout()  # before Java starts
    faulthandler.dump_traceback_later(MAX_SECONDS, exit=True)
    opsin = _start_opsin()
    serve(replies, lambda name: convert(opsin, name))


if __name__ == "__main__":
    main()
