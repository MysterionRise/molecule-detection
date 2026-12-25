# Synonym table

`synonyms.tsv.gz` holds about 360,000 everyday, trade and drug names for 143,000 molecules. The name engine uses it for
names that OPSIN cannot read or reads as something else. [ADR 0006](../../../ADRs/0006-everyday-names.md) explains how.

## Source and licence

ChEBI data is from http://www.ebi.ac.uk/chebi - the version of ChEBI is 258.

ChEBI (Chemical Entities of Biological Interest) is made by the European Bioinformatics Institute (EMBL-EBI). Its data is
under the [Creative Commons Attribution 4.0 licence](https://creativecommons.org/licenses/by/4.0/), and so is this table.
The MIT licence of this repository does not cover it.

We changed the data:

- Left out: names of more than 60 characters, families of molecules, polymers, molecules of more than 500 atoms, and the 842 structures that RDKit reads differently from ChEBI. Most of those contain a metal, such as cisplatin.
- Rewrote the structures as RDKit's canonical SMILES. For 313 mixes of mirror images that ChEBI describes only by their two halves, we made one.
- Wrote the names in lower case, without markup, with Greek letters spelled out.
- Where one name belonged to several molecules, chose one by the rules in `scripts/build_synonyms.py`, or kept them all as "unclear".
- Corrected about 50 names by hand. They are in `scripts/preferred_names.tsv`, with the reason.

## Columns

| Column | What it holds |
|---|---|
| 1 | ChEBI identifier. Several, separated by `; `, if the names in this line are unclear |
| 2 | Main name of each entry |
| 3 | SMILES. Empty if the names are unclear |
| 4 | `racemate` for an equal mix of mirror images, `unclear`, or empty |
| 5 | Official names: the main name, international drug names (INN) and names checked by hand |
| 6 | Other names |
| 7 | Other names that can easily mean something else: short codes in capitals, and names of a family of molecules |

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

It takes about two minutes on four cores. The same files always give the same table.
