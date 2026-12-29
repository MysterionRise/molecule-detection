"""Everyday and trade names, which OPSIN does not know. For the source, see app/data/README.md."""

import gzip
import re
import unicodedata
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import NamedTuple

TABLE = Path(__file__).parents[1] / "data" / "synonyms.tsv.gz"

# Stands around every name that can be looked up, and nowhere else in the table
SEPARATOR = "|"
LIST_SEPARATOR = "; "

# In the order of their Unicode numbers. Sigma has two small letters
_GREEK = (
    "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma "
    "sigma tau upsilon phi chi psi omega"
).split()

_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"), "-")  # and minus
_REPLACEMENTS = _DASHES | str.maketrans(
    {
        **dict.fromkeys("\u2018\u2019\u02b9\u2032`", "'"),  # quotes, primes
        **dict.fromkeys("\u00ae\u2122\u200b\ufeff"),  # trade marks and invisible characters
        **{chr(0x3B1 + position): letter for position, letter in enumerate(_GREEK)},
    }
)


def plain_dashes(name: str) -> str:
    """Replace the dashes and minus signs that texts are printed with by the one on the keyboard."""
    return name.translate(_DASHES)


def normalize(name: str) -> str:
    """Write a name the way the table does, so that small differences in typing do not matter."""
    # Before NFKC, which turns the trade mark sign into the letters TM
    name = unicodedata.normalize("NFKC", name.translate(_REPLACEMENTS)).casefold()
    name = re.sub(r"\s*;\s*", "; ", name.translate(_REPLACEMENTS))  # as clean_name does for OPSIN
    return re.sub(r"\s+", " ", name).strip()


class Trust(IntEnum):
    """How sure it is that a name means this molecule. In the order of the table's last columns."""

    CHECKED = 0  # by us, one by one
    CURATED = 1  # a drug name, or any name of an entry that ChEBI's own curators checked
    UNSURE = 2  # a name that only its submitter checked
    LOOSE = 3  # a letter code or the name of a family, which can easily mean something else


class Meaning(NamedTuple):
    """An entry that a name stands for."""

    id: str
    name: str  # its main name
    smiles: str


@dataclass(frozen=True, slots=True)
class Synonym:
    """What the table says about a name."""

    meanings: list[Meaning]  # more than one if the name is used for several molecules
    trust: Trust
    is_racemate: bool  # an equal mix of mirror images, of which the SMILES shows one or neither


class SynonymTable:
    """The names in one file. It stays one block of text: a dictionary would need far more memory."""

    def __init__(self, path: Path = TABLE) -> None:
        self._text = gzip.decompress(path.read_bytes())

    def find(self, name: str) -> Synonym | None:
        """Look up a name. Takes up to 20 ms."""
        key = normalize(name)
        if not key or SEPARATOR in key:
            return None
        quoted = f"{SEPARATOR}{key}{SEPARATOR}"
        position = self._text.find(quoted.encode())
        if position < 0:
            return None
        start = self._text.rfind(b"\n", 0, position) + 1
        end = self._text.index(b"\n", position)
        ids, names, smiles, kind, *keys = self._text[start:end].decode().split("\t")
        fields = (column.split(LIST_SEPARATOR) for column in (ids, names, smiles))
        return Synonym(
            meanings=[Meaning(*values) for values in zip(*fields, strict=True)],
            trust=next(trust for trust in Trust if quoted in keys[trust]),
            is_racemate=kind == "racemate",
        )
