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
from multiprocessing import Pool
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).parents[1]))

from rdkit import Chem

from app.services.structures import MAX_ATOMS
from app.services.synonyms import LIST_SEPARATOR, MAX_NAME_LENGTH, SEPARATOR, TABLE, normalize

# What some names mean, where ChEBI is unclear, incomplete or wrong. Checked by hand
PREFERRED = Path(__file__).with_name("preferred_names.tsv")

MAX_CODE_LENGTH = 5  # of names in capitals, such as "DME", which often mean several molecules

DELETED = "7"  # a status
CHECKED_BY_CHEBI = "3"  # stars; two stars mean checked by whoever submitted the entry
HAS_PART, IS_A = "3", "5"  # types of relation
RACEMATE = "60911"

# In a molfile: a unit that repeats, as in a polymer. The structure shows it only once
POLYMER = re.compile(r"^M  STY.*\b(?:SRU|MON|MER|COP|CRO|MOD|GRA|ANY)\b", re.MULTILINE)


class Molecule(NamedTuple):
    """A structure, and what helps to choose between several."""

    smiles: str
    inchikey: str
    skeleton: str  # the same for all charges and arrangements in space
    parent: str  # the skeleton without salts and water
    atoms: int
    charge: int
    stereo_marks: int
    is_racemate: bool = False


class Candidate(NamedTuple):
    """An entry that a name could mean. The lower the rank, the better."""

    rank: int
    entry: str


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

    smiles = Chem.MolToSmiles(parsed)
    inchikey = Chem.MolToInchiKey(parsed)
    skeleton = parent = inchikey.partition("-")[0] or smiles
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
        charge=sum(abs(atom.GetFormalCharge()) for atom in parsed.GetAtoms()),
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


def add_racemates(folder: Path, molecules: dict[str, Molecule]) -> None:
    """Add the entries that ChEBI describes only as an equal mix of two mirror images."""
    racemates, parts = set(), defaultdict(list)
    for row in read(folder, "relation"):
        if row["status_id"] == DELETED:
            continue
        if row["relation_type_id"] == IS_A and row["final_id"] == RACEMATE:
            racemates.add(row["init_id"])
        elif row["relation_type_id"] == HAS_PART:
            parts[row["init_id"]].append(row["final_id"])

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
    """Remove the markup, such as <i>, from a name."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", name)).split())


def choose(candidates: Iterable[Candidate], molecules: dict[str, Molecule]) -> list[str]:
    """Choose what a name means. More than one entry if that is not clear."""
    best_rank = min(candidate.rank for candidate in candidates)
    entries = sorted({c.entry for c in candidates if c.rank == best_rank}, key=int)

    def keep_lowest(value: Callable[[Molecule], int]) -> None:
        lowest = min(value(molecules[entry]) for entry in entries)
        entries[:] = [entry for entry in entries if value(molecules[entry]) == lowest]

    if len({molecules[entry].parent for entry in entries}) == 1:
        keep_lowest(lambda molecule: molecule.atoms)  # the drug itself, not its salt or hydrate
    if len({molecules[entry].skeleton for entry in entries}) == 1:
        keep_lowest(lambda molecule: molecule.charge)
        keep_lowest(lambda molecule: molecule.stereo_marks)  # claim the least
    if len({molecules[entry].smiles for entry in entries}) == 1:
        return entries[:1]
    return entries


def read_preferred() -> dict[str, list[str]]:
    """Read the entries of the names that were checked by hand."""
    with PREFERRED.open(encoding="utf-8", newline="") as file:
        rows = csv.DictReader(file, delimiter="\t")
        return {normalize(row["name"]): row["entries"].split() for row in rows}


def main(folder: Path) -> None:
    """Build the table."""
    compounds = {row["id"]: row for row in read(folder, "compounds") if row["status_id"] != DELETED}
    drawings = (
        (row["compound_id"], row["molfile"], row["standard_inchi_key"])
        for row in read(folder, "structures")
        # A star stands for any group of atoms: those entries are families of molecules
        if row["default_structure"] == "true"
        and "*" not in row["smiles"]
        and not POLYMER.search(row["molfile"])
    )
    with Pool() as pool:
        results = dict(pool.imap(read_structure, drawings, chunksize=500))
    molecules = {entry: molecule for entry, molecule in results.items() if molecule}
    print(f"{len(molecules)} structures; {len(results) - len(molecules)} not readable")
    add_racemates(folder, molecules)
    molecules = {entry: molecules[entry] for entry in molecules.keys() & compounds.keys()}
    preferred = read_preferred()
    if missing := {entry for entries in preferred.values() for entry in entries} - molecules.keys():
        sys.exit(f"{PREFERRED.name} has entries without a structure: {missing}")

    candidates: dict[str, set[Candidate]] = defaultdict(set)
    not_codes: set[str] = set()

    def add(entry: str, name: str, is_official: bool) -> None:
        name = clean(name)
        key = normalize(name)
        if key and len(key) <= MAX_NAME_LENGTH and SEPARATOR not in key:
            is_checked = compounds[entry]["stars"] == CHECKED_BY_CHEBI
            rank = (0 if is_official else 2) + (0 if is_checked else 1)
            candidates[key].add(Candidate(rank, entry))
            if not name.isupper() or len(name) > MAX_CODE_LENGTH:
                not_codes.add(key)

    for entry in molecules:
        add(entry, compounds[entry]["name"], is_official=True)
        add(entry, compounds[entry]["ascii_name"], is_official=True)
    for row in read(folder, "names"):
        if row["compound_id"] in molecules and row["status_id"] != DELETED:
            for name in (row["name"], row["ascii_name"]):
                add(row["compound_id"], name, is_official=row["type"] == "INN")

    # One line for each entry, or for each set of entries that share an unclear name
    families = {
        normalize(clean(row["name"]))
        for entry, row in compounds.items()
        if entry not in molecules and row["stars"] == CHECKED_BY_CHEBI
    }
    lines: dict[tuple[str, ...], tuple[list[str], ...]] = defaultdict(lambda: ([], [], []))
    for key in candidates.keys() | preferred.keys():
        if key in preferred:
            entries, column = preferred[key], 0
        else:
            entries = choose(candidates[key], molecules)
            is_official = min(candidates[key]).rank < 2
            is_loose = key in families or key not in not_codes
            column = 0 if is_official else 2 if is_loose else 1
        if entries:
            lines[tuple(entries)][column].append(key)

    def join(names: Iterable[str]) -> str:
        return SEPARATOR + "".join(name + SEPARATOR for name in sorted(names))

    counts: Counter[str] = Counter()
    text = ""
    for entries, columns in sorted(lines.items(), key=lambda line: list(map(int, line[0]))):
        molecule = molecules[entries[0]] if len(entries) == 1 else None
        kind = "unclear" if molecule is None else "racemate" if molecule.is_racemate else ""
        names = [re.sub(r"[;|]", ",", clean(compounds[entry]["name"])) for entry in entries]
        fields = [
            LIST_SEPARATOR.join(f"CHEBI:{entry}" for entry in entries),
            LIST_SEPARATOR.join(names),
            molecule.smiles if molecule else "",
            kind,
            *map(join, columns),
        ]
        text += "\t".join(fields) + "\n"
        counts[kind or "molecule"] += 1
        for label, column in zip(("official", "others", "loose"), columns, strict=True):
            counts["unclear names" if molecule is None else label] += len(column)

    TABLE.write_bytes(gzip.compress(text.encode(), compresslevel=9, mtime=0))
    print(dict(counts), f"{len(text) / 1e6:.1f} MB, {TABLE.stat().st_size / 1e6:.1f} MB compressed")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
