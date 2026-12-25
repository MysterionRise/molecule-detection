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
| ESOL, 1,128 | 55.3% | **85.3%** | 84.6% |
| Drugs (BBBP), 2,039, many of them only code numbers | 3.9% | **70.4%** | 38.0% |

[`chemicals`](https://pypi.org/project/chemicals/) is a Python package with names taken from PubChem. Only about 10% of its
structures say how the atoms are arranged in space, so most drugs would lose that. [ChEBI](https://www.ebi.ac.uk/chebi/)
is curated by chemists, says it where it is known, and every entry has a page to link to.

## Decision

**The table comes from ChEBI** and is part of the repository (5.7 MB). `scripts/build_synonyms.py` builds it from ChEBI's
files. Nothing is downloaded at run time. The licence and the changes we made are in
[`app/data/README.md`](../backend/app/data/README.md).

**OPSIN goes first, with one exception:**

| OPSIN | Table | Answer |
|---|---|---|
| reads it | does not know it, or has the same atoms and bonds | OPSIN's |
| cannot read it | knows it | The table's, labelled "Matched as a synonym", with a link to the entry |
| cannot read it | knows several molecules | Error `NAME_AMBIGUOUS` (422), which lists them |
| reads it | official name of another molecule | The table's, with a warning |
| reads it | another name of another molecule | OPSIN's, with a warning that names the other molecule |

An official name is ChEBI's main name for a molecule or its international drug name (INN). The exception is there because
OPSIN takes names apart: it reads `methyldopa` as dopa with a methyl group on the nitrogen, which is another molecule. In
other names, ChEBI has mistakes too. It lists `hydrazobenzene` for phenylhydrazine.

**Names that can easily mean something else come with a warning**: codes of up to five capital letters, and names that ChEBI
also uses for a whole family of molecules. We compared 1,287 short names with `chemicals`. 14% meant another molecule
there, against 3% of all names.

**About 50 names were checked by hand** (`scripts/preferred_names.tsv`), mostly shorthand from the lab. ChEBI lists `DMAP` for
dimethylaminophenol, but chemists mean a well-known catalyst.

**The table stays one block of text in memory.** A search takes up to 20 ms and the table takes about 30 MB. A dictionary
would be faster, but larger.

## Alternatives considered

- **`chemicals`**: see above. Using it as a second source would add 2 points on both sets, together with its mistakes.
- **PubChem or Wikidata**: much larger, and anyone can add names. Asking them at run time would send every name to another company or project, and the app would not work offline.
- **Correcting typing mistakes**: ESOL has names such as "napthalene". A guess could show the wrong molecule, so it would have to be a question ("Did you mean...?"). Not done.

## Consequences

- 85% on ESOL is the number we publish. A test fails below 84%.
- In that set, 12% of the names have no result. 2.6% (29) give another molecule than ESOL does. We looked at them: most are mistakes in ESOL, three are sugars that OPSIN draws as open chains, and two were mistakes in ChEBI, which we took out. So there will be more.
- Metal complexes such as cisplatin are missing, because RDKit reads their structures differently from ChEBI and we could not check them automatically.
- The table does not update itself. A new ChEBI release needs a run of the script.
