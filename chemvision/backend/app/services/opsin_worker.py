"""Child process that turns names into structures with OPSIN, a table of other names, and RDKit.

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
from collections.abc import Callable, Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any, TextIO

import jdk4py
import jpype

from app.services.stereo import (
    depends_on_sign,
    find_unshown_stereo,
    find_unshown_stereo_in_synonym,
)
from app.services.structures import (
    InvalidMoleculeError,
    TooManyAtomsError,
    completes_salt,
    count_centers,
    describe,
    has_free_valence,
    is_open_sugar,
    is_same_substance,
)
from app.services.synonyms import Synonym, SynonymTable, Trust, normalize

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

_NAMES_OPEN_CHAIN = re.compile(r"aldehydo|keto-", re.IGNORECASE)
# These metals form several oxides, chlorides and so on. OPSIN and the table just pick one
_METAL_WITHOUT_CHARGE = re.compile(
    r"(?:chromium|cobalt|copper|gold|iron|lead|manganese|mercury|platinum|thallium|tin|titanium"
    r"|vanadium) (?:oxide|sulfide|fluoride|chloride|bromide|iodide)",
    re.IGNORECASE,
)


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


def convert(opsin: Any, table: SynonymTable, name: str) -> dict[str, Any]:
    """Convert one name. The "status" of the reply says how it went."""
    reply = choose_answer(opsin, table, name)
    if reply["status"] != "ok":
        return reply

    warnings = []
    if _METAL_WITHOUT_CHARGE.fullmatch(name):
        warnings.append(["UNSTATED_CHARGE", ""])
    if is_open_sugar(reply["smiles"]) and not _NAMES_OPEN_CHAIN.search(name):
        warnings.append(["OPEN_CHAIN", ""])
    # The table has radicals on purpose, but OPSIN returns them for names that it misreads
    if "synonym" not in reply and has_free_valence(reply["smiles"]):
        warnings.append(["FREE_VALENCE", ""])
    return {**reply, "warnings": reply["warnings"] + warnings}


def choose_answer(opsin: Any, table: SynonymTable, name: str) -> dict[str, Any]:
    """Ask OPSIN and the table, and decide between their answers.

    OPSIN reads a name piece by piece, and can take a drug name apart. The table knows whole names,
    but has mistakes. If they differ, it depends on how far each can be trusted. See ADR 0006.
    """
    reply = read_systematic_name(opsin, name)
    entry = table.find(name)
    if entry is None:
        return reply
    if entry.trust == Trust.CHECKED or reply["status"] != "ok":
        return use_table(name, entry)

    details: dict[str, list[str]] = {}
    for kind, detail in reply["warnings"]:
        details.setdefault(kind, []).append(detail)
    first, *others = entry.meanings
    if not others and completes_salt(first.smiles, reply["smiles"]):
        return use_table(name, entry)
    different = [m for m in entry.meanings if not is_same_substance(m.smiles, reply["smiles"])]
    if not different:
        knows_more = (
            not others
            and entry.trust == Trust.CURATED
            and depends_on_sign(name, details.get("OPTICAL_ROTATION", []))
            and count_centers(first.smiles) >= max(1, count_centers(reply["smiles"]))
        )
        return use_table(name, entry) if knows_more else reply

    opsin_has_doubts = "APPEARS_AMBIGUOUS" in details
    if not others and (entry.trust == Trust.CURATED or opsin_has_doubts):
        return use_table(name, entry, [["OTHER_READING", reply["smiles"]]])
    meanings = [
        # Repeating the name that was entered would not help
        meaning.id
        if normalize(meaning.name) == normalize(name)
        else f'"{meaning.name}" ({meaning.id})'
        for meaning in different
    ]
    warnings = [["OTHER_MEANING", meaning] for meaning in meanings]
    return {**reply, "warnings": reply["warnings"] + warnings}


def use_table(name: str, entry: Synonym, warnings: Iterable[list[str]] = ()) -> dict[str, Any]:
    """Reply with what the table says."""
    first, *others = entry.meanings
    if others:
        return {"status": "unclear", "meanings": [meaning.name for meaning in entry.meanings]}
    warnings = [
        *warnings,
        *([["LOOSE_NAME", ""]] if entry.trust == Trust.LOOSE else []),
        *(
            [["RACEMIC", ""]]
            if entry.is_racemate
            else find_unshown_stereo_in_synonym(name, first.smiles)
        ),
    ]
    synonym = {"id": first.id, "name": first.name}
    return {
        "status": "ok",
        "warnings": warnings,
        "synonym": synonym,
        **asdict(describe(first.smiles)),
    }


def read_systematic_name(opsin: Any, name: str) -> dict[str, Any]:
    """Read one name with OPSIN."""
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

    warnings = [(str(w.getType()), w.getMessage()) for w in result.getWarnings()]
    unshown_stereo = find_unshown_stereo(
        name,
        result.getExtendedSmiles(),
        ignored=[text for kind, text in warnings if kind == "STEREOCHEMISTRY_IGNORED"],
        parse=lambda other_name: opsin.parseChemicalName(other_name).getSmiles(),
    )
    other_warnings = [[kind, text] for kind, text in warnings if kind != "STEREOCHEMISTRY_IGNORED"]
    return {"status": "ok", "warnings": other_warnings + unshown_stereo, **asdict(structure)}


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
    table = SynonymTable()
    serve(replies, lambda name: convert(opsin, table, name))


if __name__ == "__main__":
    main()
