# ADR 0006: Everyday names from ChEBI

**Date**: 2026-12-25

**Status**: Accepted

## Context

OPSIN reads systematic names ([ADR 0005](0005-name-engine.md)). It does not know that aspirin is
2-(acetyloxy)benzoic acid. On the 1,128 names of the ESOL solubility set, many of them everyday or trade names, it gave the
right atoms and bonds for 55%. Session 3 of the [roadmap](../docs/ROADMAP.md) adds a table of such names.

We compared two sources, each as an addition to OPSIN:

| Names | OPSIN alone | with ChEBI | with `chemicals` |
|---|---|---|---|
| ESOL, 1,128 | 55.3% | **85.2%** | 84.6% |
| Drugs (BBBP), 2,039, of which about 6% are only code numbers | 3.9% | **70.4%** | 38.0% |

For the drugs, only the largest part of a salt is compared.

[`chemicals`](https://pypi.org/project/chemicals/) is a Python package with names taken from PubChem. Only about 10% of its
structures say how the atoms are arranged in space, so most drugs would lose that.
[ChEBI](https://www.ebi.ac.uk/chebi/) says it where it is known, and every entry has a page to link to. Its own curators
checked 30% of the molecules in our table, which have 55% of the names. The rest was checked only by whoever sent it in.

## Decision

**The table comes from ChEBI** and is part of the repository (5.7 MB). `scripts/build_synonyms.py` builds it from ChEBI's
files. Nothing is downloaded at run time. The licence and the changes we made are in
[`app/data/README.md`](../backend/app/data/README.md).

**OPSIN and the table both look at every name:**

| OPSIN | Table | Answer |
|---|---|---|
| reads it | does not know it | OPSIN's |
| cannot read it | knows it | The table's, labelled "Matched as a synonym", with a link to the entry |
| cannot read it | knows several molecules | Error `NAME_AMBIGUOUS` (422), which lists them |
| reads it | has the same atoms and bonds | OPSIN's. The table's if the name has a (+) or (-), which OPSIN ignores |
| reads it | a curated name of another molecule | The table's, with a warning that shows OPSIN's reading |
| reads it, but reports doubts | an unchecked name of another molecule | The same |
| reads it | an unchecked name of another molecule | OPSIN's, with a warning that names the other molecule |
| reads it | several other molecules | The same |
| anything | a name we checked by hand | The table's, or the list if we found several meanings |

A name is curated if ChEBI's own curators checked the entry, or if it is an international drug name (INN) or the main name
of an entry from the ChEMBL drug database. Salts and metal compounds count as the same if one source draws a bond where
the other has charges, or if only water differs.

**Why the table often wins.** OPSIN takes names apart: it reads `methyldopa` as dopa with a methyl group on the nitrogen,
which is another molecule. But ChEBI has mistakes too. For 6,394 names, both have an answer and the answers differ. We took
790 of them. Two AI judges looked at each name and the two structures, without knowing which came from where. They
agreed on 96% and contradicted each other on 4 names. ChEBI was right this often:

| Name in ChEBI | OPSIN | ChEBI is right |
|---|---|---|
| Curated, main name or drug name | sure or not | 154 of 175 (88%) |
| Curated, other name | has doubts | 96 of 97 (99%) |
| Curated, other name | is sure | 74 of 88 (84%) |
| Unchecked | has doubts | 163 of 174 (94%) |
| Unchecked | is sure | 101 of 181 (56%) |

The last group is close to a coin toss, and neither the source nor the form of the name splits it well. There, OPSIN's
answer stays, because it can be followed from the name. The numbers leave out 75 names for which neither answer was clearly
better. No chemist has checked the judges.

**Names that can easily mean something else come with a warning**: codes of up to five capital letters, symbols of elements,
and names that ChEBI also uses for a whole family of molecules. We compared 1,287 short names with `chemicals`. 14% meant
another molecule there, against 3% of all names. Three kinds of names get no such warning: the main name or drug name of a
molecule, even if a family shares it; a code that is the main name of a curated entry and has no other meaning; and codes
that we checked by hand.

**About 115 names were decided by hand** (`scripts/preferred_names.tsv`): shorthand from the lab, and mistakes in ChEBI that
reviews found. ChEBI lists `DMAP` for dimethylaminophenol, but chemists mean a well-known catalyst. An AI assistant chose
them one by one, and no chemist has checked them.

**The table stays one block of text in memory.** A search takes up to 20 ms and the table takes about 30 MB. A dictionary
would be faster, but larger.

## Alternatives considered

- **`chemicals`**: see above. Using it as a second source would add 2 points on both sets, together with its mistakes.
- **PubChem or Wikidata**: much larger, and anyone can add names. Asking them at run time would send every name to another company or project, and the app would not work offline.
- **OPSIN always first**: safe for systematic names, but `nitroglycerine` and `phenoxyethanol` would come out wrong.
- **Only the curated part of ChEBI**: it lacks common names such as `tropicamide`.
- **Correcting typing mistakes**: ESOL has names such as "napthalene". A guess could show the wrong molecule, so it would have to be a question ("Did you mean...?"). Not done.

## Consequences

- 85% on ESOL is the number we publish. A test fails below 84%.
- In that set, 12% of the names have no result. 2.5% (28) give another molecule than ESOL does. We looked at them: most are mistakes in ESOL, and three are sugars that OPSIN draws as open chains. Before that count, we took out two mistakes in ChEBI that this set showed us. So there will be more.
- About 1 in 5 of the names on which OPSIN and ChEBI differ still give the less likely molecule. Those answers carry a warning, unless we decided the name by hand.
- 842 structures are missing, because RDKit reads them differently from ChEBI and we could not check them automatically. About a third contain a metal, such as cisplatin.
- The table does not update itself. A new ChEBI release needs a run of the script.
