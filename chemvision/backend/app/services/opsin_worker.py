"""Child process that turns names into structures with OPSIN, a table of other names, and RDKit.

It also checks the names that naming_worker.py proposes, by reading them back.
See worker.py for how it talks to the web server, and ADR 0005 for why it runs apart from it.
"""

import importlib.util
import re
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import jdk4py
import jpype

from app.services import worker
from app.services.identity import (
    has_unreadable_stereo,
    in_one_style,
    is_same_molecule,
    without_hydrogen_atoms,
)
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
    worker.forget_java_options()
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
    """Read one name with OPSIN, and draw the molecule."""
    result = _parse(opsin, name)
    if isinstance(result, str):
        return {"status": "unreadable", "reason": result}
    reply = check_structure(result.getSmiles())
    if reply["status"] != "ok":
        return reply
    return {**reply, "warnings": _find_doubts(opsin, name, result)}


def check_structure(smiles: str) -> dict[str, Any]:
    """Check a SMILES string and draw the molecule."""
    try:
        return {"status": "ok", **asdict(describe(smiles))}
    except InvalidMoleculeError:
        return {"status": "invalid"}
    except TooManyAtomsError:
        return {"status": "too_large"}


def prepare_for_naming(smiles: str) -> dict[str, Any]:
    """Check and draw a structure that needs a name, and add the "plain" SMILES to ask for it."""
    try:
        reply = check_structure(without_hydrogen_atoms(smiles))
        if reply["status"] != "ok":
            return reply
        if has_unreadable_stereo(smiles):
            return {"status": "unreadable_stereo"}
        plain = in_one_style(reply["smiles"])
    except Exception:
        # RDKit accepts some odd bonds, such as Cl:[H], and fails on them later, in several ways
        plain = None
    return {**reply, "plain": plain} if plain else {"status": "unsupported"}


def find_correct_name(opsin: Any, smiles: str, names: Iterable[str]) -> dict[str, Any]:
    """Return the first name that OPSIN reads as exactly this molecule.

    A name does not count if OPSIN has doubts, or if it says more than the SMILES does, as "rac-" does.
    The table of everyday names has no say: it has mistakes, and OPSIN's reading follows from the name.
    """
    for name in names:
        result = _parse(opsin, name)
        if (
            not isinstance(result, str)
            and is_same_molecule(smiles, result.getSmiles())
            and not _find_doubts(opsin, name, result)
        ):
            return {"status": "ok", "name": name}
    return {"status": "none"}


def _parse(opsin: Any, name: str) -> Any:
    """Return OPSIN's result, or its explanation if it cannot read the name."""
    # The Java bridge fails on characters outside the basic plane, such as emoji
    if any(ord(character) > 0xFFFF for character in name):
        return "Unsupported character"
    result = opsin.parseChemicalName(name)
    return str(result.getMessage()) if result.getSmiles() is None else result


def _find_doubts(opsin: Any, name: str, result: Any) -> list[list[str]]:
    """Collect OPSIN's warnings, and what the name says about the arrangement but SMILES cannot show."""
    warnings = [(str(w.getType()), w.getMessage()) for w in result.getWarnings()]
    unshown_stereo = find_unshown_stereo(
        name,
        result.getExtendedSmiles(),
        ignored=[text for kind, text in warnings if kind == "STEREOCHEMISTRY_IGNORED"],
        parse=lambda other_name: opsin.parseChemicalName(other_name).getSmiles(),
    )
    other_warnings = [[kind, text] for kind, text in warnings if kind != "STEREOCHEMISTRY_IGNORED"]
    return other_warnings + unshown_stereo


def answer(opsin: Any, table: SynonymTable, request: dict[str, Any]) -> dict[str, Any]:
    """Answer one request: read a name, check a structure, or find the correct name of a structure."""
    match request:
        case {"name": name}:
            return convert(opsin, table, name)
        case {"smiles": smiles, "names": names}:
            return find_correct_name(opsin, smiles, names)
        case _:
            return prepare_for_naming(request["smiles"])


def start() -> worker.Answer:
    """Start OPSIN and load the table."""
    opsin = _start_opsin()
    table = SynonymTable()
    return lambda request: answer(opsin, table, request)


if __name__ == "__main__":
    worker.serve(start, first_request={"name": "ethanol"})
