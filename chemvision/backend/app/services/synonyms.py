"""Everyday and trade names, which OPSIN does not know. For the source, see app/data/README.md."""

import gzip
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

TABLE = Path(__file__).parents[1] / "data" / "synonyms.tsv.gz"

# Stands around every name that can be looked up, and nowhere else in the table
SEPARATOR = "|"
LIST_SEPARATOR = "; "

# Longer names are nearly all systematic, and OPSIN reads those
MAX_NAME_LENGTH = 60

_REPLACEMENTS = str.maketrans(
    {
        **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"),  # dashes, minus
        **dict.fromkeys("\u2018\u2019\u02b9\u2032`", "'"),  # quotes, primes
        **dict.fromkeys("\u00ae\u2122\u200b\ufeff"),  # trade marks and invisible characters
        "\u03b1": "alpha",
        "\u03b2": "beta",
        "\u03b3": "gamma",
        "\u03b4": "delta",
        "\u03b5": "epsilon",
        "\u03c9": "omega",
    }
)


def normalize(name: str) -> str:
    """Write a name the way the table does, so that small differences in typing do not matter."""
    # Before NFKC, which turns the trade mark sign into the letters TM
    name = unicodedata.normalize("NFKC", name.translate(_REPLACEMENTS)).casefold()
    return re.sub(r"\s+", " ", name.translate(_REPLACEMENTS)).strip()


@dataclass(frozen=True, slots=True)
class Synonym:
    """What the table says about a name."""

    ids: list[str]  # more than one if the name is used for several molecules
    names: list[str]  # the main name of each
    smiles: str  # empty if there are several
    is_racemate: bool  # an equal mix of mirror images, of which the SMILES shows one or neither
    is_official: bool  # the entry's main name or an international drug name, not just a synonym
    is_loose: bool  # a letter code or the name of a group, which can also mean something else


class SynonymTable:
    """The names in one file. It stays one block of text: a dictionary would need far more memory."""

    def __init__(self, path: Path = TABLE) -> None:
        self._text = gzip.decompress(path.read_bytes())

    def find(self, name: str) -> Synonym | None:
        """Look up a name. Takes up to 20 ms."""
        key = normalize(name)
        if not 0 < len(key) <= MAX_NAME_LENGTH or SEPARATOR in key:
            return None
        quoted = f"{SEPARATOR}{key}{SEPARATOR}"
        position = self._text.find(quoted.encode())
        if position < 0:
            return None
        start = self._text.rfind(b"\n", 0, position) + 1
        end = self._text.index(b"\n", position)
        columns = self._text[start:end].decode().split("\t")
        ids, names, smiles, kind, official, _others, loose = columns
        return Synonym(
            ids=ids.split(LIST_SEPARATOR),
            names=names.split(LIST_SEPARATOR),
            smiles=smiles,
            is_racemate=kind == "racemate",
            is_official=quoted in official,
            is_loose=quoted in loose,
        )
