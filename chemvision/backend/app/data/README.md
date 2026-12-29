# Synonym table

`synonyms.tsv.gz` holds about 360,000 names for 143,000 molecules: everyday, trade and drug names, but also many systematic
and biochemical ones. The name engine uses it for names that OPSIN cannot read or reads as something else. [ADR 0006](../../../ADRs/0006-everyday-names.md) explains how.

## Source and licence

ChEBI data is from http://www.ebi.ac.uk/chebi - the version of ChEBI is 258.

ChEBI (Chemical Entities of Biological Interest) is made by the European Bioinformatics Institute (EMBL-EBI). Its data is
under the [Creative Commons Attribution 4.0 licence](https://creativecommons.org/licenses/by/4.0/), and so is this table.
The MIT licence of this repository does not cover it.

We changed the data:

- Left out: families of molecules, polymers, molecules of more than 500 atoms, and other structures that we could not confirm, mostly because RDKit reads them differently from ChEBI or not at all. Together, the last two are 864 structures. About a third of those contain a metal, such as cisplatin. In about half, the arrangement in space differs.
- Left out: names of more than 60 characters, unless we suggest them as an answer to an unclear name. Also names that are the main name of a structure we left out, and products with a component we left out.
- Replaced 116 structures that do not fit the main name of their entry, and left out 11 (`scripts/corrected_structures.tsv`).
- Rewrote the structures as RDKit's canonical SMILES. For 315 mixes of mirror images that ChEBI describes only by their two halves, we made one.
- Wrote the names in lower case, without markup, with Greek letters spelled out.
- Where one name belonged to several molecules, chose one by the rules in `scripts/build_synonyms.py`, or kept them all as "unclear".
- Decided 624 names one by one: added some that ChEBI lacks, chose between meanings, and took out mistakes. They are in `scripts/preferred_names.tsv`, with the reason.

An AI assistant made these decisions and corrections, and no chemist has checked them.

## Columns

| Column | What it holds |
|---|---|
| 1 | ChEBI identifier. Several, separated by `; `, if the names in this line stand for several molecules |
| 2 | Main name of each entry, or the name in the column `shown_as` of `preferred_names.tsv` |
| 3 | SMILES of each entry |
| 4 | `racemate` for an equal mix of mirror images, or empty |
| 5 | Names that we decided one by one |
| 6 | Curated names: all names of an entry that ChEBI's own curators checked, drug names (INN), and main names from ChEMBL |
| 7 | Unchecked names: all others |
| 8 | Names that can easily mean something else: short codes in capitals, symbols of elements that also stand for another molecule, and names of a family of molecules |

Names stand between `|` characters, so that a search for `|aspirin|` finds only the whole name.

## Building it again

ChEBI has a new release every month. To move to one, change the version above, then run this in `backend/`:

```bash
mkdir -p /tmp/chebi
for table in compounds names structures relation; do
  curl --fail --retry 5 --output "/tmp/chebi/$table.tsv.gz" "https://ftp.ebi.ac.uk/pub/databases/chebi/flat_files/$table.tsv.gz"
done
uv run python scripts/build_synonyms.py /tmp/chebi
```

It takes about two minutes on four cores. The same files always give the same content. To compare two builds, unpack them
first: the compressed files can differ between versions of Python.

In `preferred_names.tsv`, `entries` holds the ChEBI numbers that a name stands for. If it is empty, the table does not
answer. `shown_as` gives them other names in the message "Do you mean ...?".

`corrected_structures.tsv` holds the right SMILES for an entry with a wrong drawing. If it is empty, the entry is left out. A
few entries keep their drawing: they are in the file because some of their names belong to another molecule. Synonyms of all
entries in this file count as unchecked. The column `name` is only there to help the reader.
