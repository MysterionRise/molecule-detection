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
| ESOL, 1,128 | 55.3% | **85.4%** | 84.6% |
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
| reads it | has the same atoms and bonds | OPSIN's, with two exceptions below |
| reads it | a curated name of another molecule | The table's, with a warning that shows OPSIN's reading |
| reads it, but reports doubts | an unchecked name of another molecule | The same |
| reads it | an unchecked name of another molecule | OPSIN's, with a warning that names the other molecule |
| reads it | several other molecules | The same |
| anything | a name we decided one by one | The table's, or the list if we found several meanings |

A name is curated if ChEBI's own curators checked the entry, or if it is an international drug name (INN) or the main name
of an entry from the ChEMBL drug database. Names that can easily mean something else (see below) count as unchecked,
whoever checked the entry.

Salts and metal compounds count as the same if one source draws a bond where the other has charges, or if only water
differs. If both have the same atoms and bonds, the table's answer counts in two cases:

- OPSIN leaves a salt unfinished. It reads `saccharin sodium` as saccharin next to a bare sodium atom.
- The name is curated, and only its (+) or (-) says which mirror image it means. OPSIN ignores these signs.

If ChEBI lists a name as a component of a product, such as `tobradex`, the table answers with all components.

**Why the table often wins.** OPSIN takes names apart: it reads `methyldopa` as dopa with a methyl group on the nitrogen,
which is another molecule. But ChEBI has mistakes too. For about 6,400 names, both have an answer and the answers differ. We took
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

**Names that can easily mean something else come with a warning** if the answer is the table's: codes of up to five capital
letters, symbols of elements that also stand for another molecule, and names that ChEBI also uses for a whole family of
molecules. We compared 1,287 short names with `chemicals`. 14% meant another molecule there, against 3% of all names. Four
kinds of names get no such warning: a main name of a curated entry or a drug name, even if a family shares it; a code that
is the main name of a curated entry and has no other meaning; the formula of the molecule, such as `SO3`; and names that we
decided one by one.

**Three more warnings do not depend on the source**: a metal compound without the charge of the metal (`tin chloride`), a
sugar drawn as an open chain, and an answer from OPSIN in which an atom lacks a bond (`chlorofluorocarbon`).

**624 names were decided one by one** (`scripts/preferred_names.tsv`): shorthand from the lab, names with several meanings,
and mistakes in ChEBI. ChEBI lists `DMAP` for dimethylaminophenol, but chemists mean a well-known catalyst. **135 entries
have a correction of their own** (`scripts/corrected_structures.tsv`), mostly because the main name and the drawing are
different molecules.

Most of these come from a review of about 2,700 suspicious names and entries. An AI judge looked at each. Where it would
change the app's answer, a second one compared the two structures, without knowing which was the correction. It confirmed
236 of 247 names and 108 of 150 entries. The rest we decided case by case or left out. About 130 names for which the first
judge found two meanings had no second judge. No chemist has checked any of this.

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
- In that set, 12% of the names have no result. 2.3% (26) give another molecule than ESOL does. We looked at them: most are mistakes in ESOL, and three names mean more than one molecule. Before that count, we took out three mistakes in ChEBI that this set showed us. So there will be more.
- About 1 in 5 of the names on which OPSIN and ChEBI differ still give the less likely molecule. Those answers carry a warning, unless we decided the name one by one.
- OPSIN and the table count as the same if the atoms and bonds are the same. For about 200 names, they draw opposite arrangements in space, and the app shows OPSIN's without a warning.
- About 850 structures are missing, mostly because RDKit reads them differently from ChEBI or not at all, so we could not check them automatically. About a third contain a metal, such as cisplatin.
- The table does not update itself. A new ChEBI release needs a run of the script.
