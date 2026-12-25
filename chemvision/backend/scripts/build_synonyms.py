"""Build app/data/synonyms.tsv.gz from the files that ChEBI publishes.

Run it from the backend folder, with the folder that holds the downloads:

    uv run python scripts/build_synonyms.py <folder>

app/data/README.md says which files to download, and describes the result.
"""

import csv
import gzip
import html
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from enum import IntEnum
from multiprocessing import Pool
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).parents[1]))

from rdkit import Chem

from app.services.structures import MAX_ATOMS, is_same_skeleton
from app.services.synonyms import LIST_SEPARATOR, SEPARATOR, TABLE, Trust, normalize

# What some names mean, where ChEBI is unclear, incomplete or wrong. Checked by hand
PREFERRED = Path(__file__).with_name("preferred_names.tsv")
# Entries of which ChEBI has a wrong drawing. Without a SMILES, the entry is left out
CORRECTED = Path(__file__).with_name("corrected_structures.tsv")

# Longer names are nearly all systematic, and OPSIN reads those
MAX_NAME_LENGTH = 60
MAX_CODE_LENGTH = 5  # of names in capitals, such as "DME", which often mean several molecules

DELETED = "7"  # a status
CHECKED_BY_CHEBI = "3"  # stars; two stars mean checked by whoever submitted the entry
DRUG_SOURCE = "ChEMBL"  # its main names are reliable, also without a check by ChEBI
HAS_PART, IS_A = "3", "5"  # types of relation
RACEMATE = "60911"

# A name such as "Budesonide component of symbicort"
COMPONENT = re.compile(r".+ component of (.+)", re.IGNORECASE)

# In a molfile: a unit that repeats, as in a polymer. The structure shows it only once
POLYMER = re.compile(r"^M  STY.*\b(?:SRU|MON|MER|COP|CRO|MOD|GRA|ANY)\b", re.MULTILINE)


class Molecule(NamedTuple):
    """A structure, and what helps to choose between several."""

    smiles: str
    inchikey: str
    skeleton: str  # the same for all charges and arrangements in space
    parent: str  # the skeleton without salts and water
    atoms: int
    charge: tuple[int, int]  # of the whole molecule, and of all atoms without their signs
    stereo_marks: int
    is_racemate: bool = False


class Rank(IntEnum):
    """How an entry got a name. The lower, the better."""

    CHECKED_MAIN = 0  # main name or drug name (INN) of an entry that ChEBI's curators checked
    DRUG = 1  # the same of other entries. The main name only if it comes from ChEMBL
    MAIN = 2
    CHECKED_SYNONYM = 3
    SYNONYM = 4


TRUST = {
    Rank.CHECKED_MAIN: Trust.CURATED,
    Rank.DRUG: Trust.CURATED,
    Rank.CHECKED_SYNONYM: Trust.CURATED,
    Rank.MAIN: Trust.UNSURE,
    Rank.SYNONYM: Trust.UNSURE,
}


class Preferred(NamedTuple):
    """What we decided about a name."""

    entries: list[str]  # none if the table must not answer
    labels: list[str]  # to show instead of the main names of the entries, if there are any


def read(folder: Path, name: str) -> Iterator[dict[str, str]]:
    """Read one of ChEBI's tables."""
    csv.field_size_limit(10**8)
    with gzip.open(folder / f"{name}.tsv.gz", "rt", encoding="utf-8", newline="") as file:
        yield from csv.DictReader(file, delimiter="\t")


def to_molecule(molecule: Chem.Mol, is_racemate: bool = False) -> Molecule | None:
    """Describe a molecule, if it survives being written as SMILES and read again."""
    parsed = Chem.MolFromSmiles(Chem.MolToSmiles(molecule))
    if parsed is None or not 0 < parsed.GetNumAtoms() <= MAX_ATOMS:
        return None
    if any(atom.GetAtomicNum() == 0 for atom in parsed.GetAtoms()):  # any atom or group
        return None

    smiles = Chem.MolToSmiles(parsed)
    inchikey = Chem.MolToInchiKey(parsed)
    skeleton = parent = inchikey.partition("-")[0] or smiles
    charges = [atom.GetFormalCharge() for atom in parsed.GetAtoms()]
    parts = Chem.GetMolFrags(parsed, asMols=True)
    if len(parts) > 1:
        largest = max(parts, key=lambda part: part.GetNumAtoms())
        parent = Chem.MolToInchiKey(largest).partition("-")[0] or Chem.MolToSmiles(largest)
    return Molecule(
        smiles=smiles,
        inchikey=inchikey,
        skeleton=skeleton,
        parent=parent,
        atoms=parsed.GetNumAtoms(),
        charge=(abs(sum(charges)), sum(map(abs, charges))),
        stereo_marks=len(re.findall(r"@+|[/\\]", smiles)),
        is_racemate=is_racemate,
    )


def read_structure(row: tuple[str, str, str]) -> tuple[str, Molecule | None]:
    """Read one structure. None if RDKit does not see the same molecule in it as ChEBI."""
    entry, molfile, inchikey = row
    # Not ChEBI's SMILES: in this release, they lack the hydrogen on many ring nitrogens
    drawn = Chem.MolFromMolBlock(molfile)
    molecule = to_molecule(drawn) if drawn is not None else None
    return entry, molecule if molecule and molecule.inchikey == inchikey else None


def read_structures(folder: Path) -> dict[str, Molecule | None]:
    """Read the structures of all entries that stand for one molecule. None if that fails."""
    drawings = (
        (row["compound_id"], row["molfile"], row["standard_inchi_key"])
        for row in read(folder, "structures")
        # A star stands for any group of atoms: those entries are families of molecules
        if row["default_structure"] == "true"
        and "*" not in row["smiles"]
        and not POLYMER.search(row["molfile"])
    )
    with Pool() as pool:
        return dict(pool.imap(read_structure, drawings, chunksize=500))


def correct_structures(molecules: dict[str, Molecule]) -> set[str]:
    """Replace or remove the structures that we know to be wrong, and return their entries."""
    corrected = set()
    with CORRECTED.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            if row["entry"] not in molecules:
                sys.exit(f"{CORRECTED.name} has an entry without a structure: {row['entry']}")
            del molecules[row["entry"]]
            corrected.add(row["entry"])
            if row["smiles"]:
                molecule = to_molecule(Chem.MolFromSmiles(row["smiles"]))
                assert molecule
                molecules[row["entry"]] = molecule
    return corrected


def add_racemates(folder: Path, molecules: dict[str, Molecule]) -> None:
    """Mark the equal mixes of two mirror images, and add those that ChEBI has no drawing of."""
    racemates, parts = set(), defaultdict(list)
    for row in read(folder, "relation"):
        if row["status_id"] == DELETED:
            continue
        if row["relation_type_id"] == IS_A and row["final_id"] == RACEMATE:
            racemates.add(row["init_id"])
        elif row["relation_type_id"] == HAS_PART:
            parts[row["init_id"]].append(row["final_id"])

    for entry in racemates & molecules.keys():
        halves = molecules[entry].smiles.split(".")
        if len(halves) != 2 or not is_same_skeleton(*halves):  # otherwise the drawing shows both
            molecules[entry] = molecules[entry]._replace(is_racemate=True)

    for entry in racemates - molecules.keys():
        halves = [molecules.get(part) for part in parts[entry]]
        if len(halves) != 2 or halves[0] is None or halves[1] is None:
            continue
        mirrored = Chem.MolFromSmiles(halves[0].smiles)
        for atom in mirrored.GetAtoms():
            atom.InvertChirality()
        if Chem.CanonSmiles(Chem.MolToSmiles(mirrored)) != Chem.CanonSmiles(halves[1].smiles):
            continue
        # With one center, leaving it open says it all. With more, that would add other molecules
        shown = Chem.MolFromSmiles(min(half.smiles for half in halves if half))
        if len(re.findall("@+", halves[0].smiles)) == 1:
            for atom in shown.GetAtoms():
                atom.SetChiralTag(Chem.ChiralType.CHI_UNSPECIFIED)
        if racemate := to_molecule(shown, is_racemate=True):
            molecules[entry] = racemate


def clean(name: str) -> str:
    """Remove the markup, such as <i>, from a name. Not "<->", which is part of some names."""
    return " ".join(html.unescape(re.sub(r"</?[a-z]+>", "", name)).split())


def choose(
    key: str,
    ranks: dict[str, Rank],
    compounds: dict[str, dict[str, str]],
    molecules: dict[str, Molecule],
) -> list[str]:
    """Choose what a name means. More than one entry if that is not clear.

    Args:
        key: the name, normalized.
        ranks: the entries that have this name.
        compounds: ChEBI's description of all entries.
        molecules: the structures of all entries.
    """
    # "Fe" is also a short name for Phe-Glu, because upper and lower case do not count
    if len(key) <= 2:
        for entry in ranks:
            if compounds[entry]["name"].endswith(" atom"):
                return [entry]

    best_rank = min(ranks.values())
    entries = sorted((entry for entry, rank in ranks.items() if rank == best_rank), key=int)

    def keep_lowest(value: Callable[[Molecule], int | tuple[int, int]]) -> None:
        lowest = min(value(molecules[entry]) for entry in entries)
        entries[:] = [entry for entry in entries if value(molecules[entry]) == lowest]

    if len({molecules[entry].parent for entry in entries}) == 1:
        keep_lowest(lambda molecule: molecule.atoms)  # the drug itself, not its salt or hydrate
    if len({molecules[entry].skeleton for entry in entries}) == 1:
        keep_lowest(lambda molecule: molecule.charge)
        keep_lowest(lambda molecule: molecule.stereo_marks)  # claim the least
    if len({molecules[entry].inchikey for entry in entries}) == 1:
        return entries[:1]
    # ChEBI lists "nabumetone" as the French drug name of another molecule, too
    main = [entry for entry in entries if normalize(clean(compounds[entry]["name"])) == key]
    return main if len(main) == 1 else entries


def add_components(
    entries: list[str], parts: set[str], molecules: dict[str, Molecule]
) -> list[str]:
    """Return all active substances of a product, or nothing if we lack the structure of one.

    ChEBI lists "tobradex" as a name of dexamethasone, which is only one of its two components.

    Args:
        entries: what the name of the product means, without this information.
        parts: the entries that ChEBI calls a component of the product.
        molecules: the structures of all entries.
    """
    if any(entry not in molecules for entry in parts):
        return []
    parents: dict[str, str] = {}
    for entry in sorted(parts, key=int):
        parents.setdefault(molecules[entry].parent, entry)
    if len(parents) == 1:
        for entry in entries:
            parents.setdefault(molecules[entry].parent, entry)
    return sorted(parents.values(), key=int) if len(parents) > 1 else entries


def is_code(names: Iterable[str]) -> bool:
    """Find out if a name is only written as a letter code, such as "DME"."""
    return all(name.isupper() and len(name) <= MAX_CODE_LENGTH for name in names)


def is_formula(name: str, molecule: Molecule) -> bool:
    """Find out if a name is the formula of the molecule, such as "SO3"."""
    parts = re.findall(r"([A-Z][a-z]?)(\d*)", name)
    if "".join(symbol + number for symbol, number in parts) != name:
        return False
    counts: Counter[str] = Counter()
    for symbol, number in parts:
        counts[symbol] += int(number or 1)
    atoms = Chem.AddHs(Chem.MolFromSmiles(molecule.smiles)).GetAtoms()
    return molecule.charge[0] == 0 and counts == Counter(atom.GetSymbol() for atom in atoms)


def rate(
    key: str,
    ranks: dict[str, Rank],
    spellings: set[str],
    molecules: dict[str, Molecule],
    is_family: bool,
) -> Trust:
    """Say how sure it is what a name means.

    Args:
        key: the name, normalized.
        ranks: the entries that have this name.
        spellings: the ways in which ChEBI writes it.
        molecules: the structures of all entries.
        is_family: if it is also the name of an entry without a structure.
    """
    rank = min(ranks.values())
    entry, *others = ranks
    has_one_meaning = len({molecules[entry].skeleton for entry in ranks}) == 1
    can_mean_more = (
        (len(key) <= 2 and not has_one_meaning)
        or (is_code(spellings) and not (rank == Rank.CHECKED_MAIN and has_one_meaning))
        or (is_family and rank not in (Rank.CHECKED_MAIN, Rank.DRUG))
    )
    if can_mean_more and not is_family and not others:
        can_mean_more = not any(is_formula(name, molecules[entry]) for name in spellings)
    return Trust.LOOSE if can_mean_more else TRUST[rank]


def read_preferred() -> dict[str, Preferred]:
    """Read our own decisions."""
    preferred = {}
    with PREFERRED.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            labels = row["shown_as"].split(LIST_SEPARATOR) if row["shown_as"] else []
            key = normalize(row["name"])
            if key in preferred:
                sys.exit(f"{PREFERRED.name} has {key} twice")
            preferred[key] = Preferred(row["entries"].split(), labels)
    return preferred


def main(folder: Path) -> None:
    """Build the table."""
    compounds = {row["id"]: row for row in read(folder, "compounds") if row["status_id"] != DELETED}
    structures = read_structures(folder)
    molecules = {entry: molecule for entry, molecule in structures.items() if molecule}
    print(f"{len(molecules)} structures; {len(structures) - len(molecules)} not readable")
    corrected = correct_structures(molecules)
    add_racemates(folder, molecules)
    molecules = {entry: molecules[entry] for entry in molecules.keys() & compounds.keys()}
    preferred = read_preferred()
    decided = {entry for decision in preferred.values() for entry in decision.entries}
    if missing := decided - molecules.keys():
        sys.exit(f"{PREFERRED.name} has entries without a structure: {missing}")

    # For each name in the form we look up: its entries, the ways it is written, and if it is also
    # the name of a family
    ranks: dict[str, dict[str, Rank]] = defaultdict(dict)
    spellings: dict[str, set[str]] = defaultdict(set)
    families: set[str] = set()
    not_readable: set[str] = set()  # the main names of entries that have another structure
    components: dict[str, set[str]] = defaultdict(set)  # of a product, by its name

    def add(entry: str, name: str, is_main: bool = False, is_drug: bool = False) -> None:
        name = clean(name)
        key = normalize(name)
        if not key or len(key) > MAX_NAME_LENGTH or SEPARATOR in key:
            return
        is_checked = compounds[entry]["stars"] == CHECKED_BY_CHEBI
        if entry not in molecules:
            if is_main and entry in structures:
                not_readable.add(key)
            # Everybody uses the name of an amino acid also for its residue, so do not warn of that
            if is_checked and not compounds[entry]["name"].endswith((" residue", " group")):
                families.add(key)
            return
        if is_main or is_drug:
            rank = Rank.CHECKED_MAIN if is_checked else Rank.DRUG if is_drug else Rank.MAIN
        elif is_checked and entry not in corrected:
            rank = Rank.CHECKED_SYNONYM
        else:  # a synonym of a corrected entry may belong to the wrong structure
            rank = Rank.SYNONYM
        ranks[key][entry] = min(rank, ranks[key].get(entry, rank))
        spellings[key].add(name)

    for entry, row in compounds.items():
        for name in (row["name"], row["ascii_name"]):
            add(entry, name, is_main=True, is_drug=row["source"] == DRUG_SOURCE)
    for row in read(folder, "names"):
        if row["compound_id"] in compounds and row["status_id"] != DELETED:
            for name in (row["name"], row["ascii_name"]):
                add(row["compound_id"], name, is_drug=row["type"] == "INN")
            if match := COMPONENT.fullmatch(clean(row["name"])):
                components[normalize(match[1])].add(row["compound_id"])

    # One line for each entry, or for each set of entries that share an unclear name
    lines: dict[tuple[str, ...], tuple[list[str], ...]] = defaultdict(
        lambda: tuple([] for _ in Trust)
    )
    labels: dict[tuple[str, ...], list[str]] = {}
    for key in ranks.keys() | preferred.keys():
        if key in preferred:
            entries = tuple(preferred[key].entries)
            if entries:
                lines[entries][Trust.CHECKED].append(key)
                if preferred[key].labels:
                    labels[entries] = preferred[key].labels
        elif key not in not_readable or min(ranks[key].values()) <= Rank.MAIN:
            entries = tuple(choose(key, ranks[key], compounds, molecules))
            if min(ranks[key].values()) > Rank.MAIN:
                entries = tuple(add_components(list(entries), components[key], molecules))
            trust = rate(key, ranks[key], spellings[key], molecules, key in families)
            if entries:
                lines[entries][trust].append(key)

    # An unclear name gets the main names as an answer, so those have to work as well
    known = preferred.keys() | {
        key for columns in lines.values() for column in columns for key in column
    }
    for entry in {entry for entries in lines if len(entries) > 1 for entry in entries}:
        key = normalize(clean(compounds[entry]["name"]))
        if key not in known and SEPARATOR not in key:
            lines[(entry,)][Trust.CURATED].append(key)

    def join(names: Iterable[str]) -> str:
        return SEPARATOR + "".join(name + SEPARATOR for name in sorted(names))

    counts: Counter[str] = Counter()
    text = ""
    for entries, columns in sorted(lines.items(), key=lambda line: list(map(int, line[0]))):
        names = labels.get(entries) or [clean(compounds[entry]["name"]) for entry in entries]
        is_racemate = len(entries) == 1 and molecules[entries[0]].is_racemate
        fields = [
            LIST_SEPARATOR.join(f"CHEBI:{entry}" for entry in entries),
            LIST_SEPARATOR.join(re.sub(r"[;|]", ",", name) for name in names),
            LIST_SEPARATOR.join(molecules[entry].smiles for entry in entries),
            "racemate" if is_racemate else "",
            *map(join, columns),
        ]
        text += "\t".join(fields) + "\n"
        counts["molecules" if len(entries) == 1 else "sets of molecules"] += 1
        counts["racemates"] += is_racemate
        for level, column in zip(Trust, columns, strict=True):
            counts[level.name if len(entries) == 1 else "unclear names"] += len(column)

    # Not gzip.compress, which writes another header in newer versions of Python
    with TABLE.open("wb") as file, gzip.GzipFile("", "wb", 9, file, mtime=0) as packed:
        packed.write(text.encode())
    print(dict(counts), f"{len(text) / 1e6:.1f} MB, {TABLE.stat().st_size / 1e6:.1f} MB compressed")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
