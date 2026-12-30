# ADR 0007: Naming structures with two programs and a check

**Date**: 2026-12-30

**Status**: Accepted

## Context

Session 4 of the [roadmap](../docs/ROADMAP.md) turns a SMILES into a systematic name. Three open-source packages do this,
all less than a year old: [Orthonym](https://pypi.org/project/orthonym/) 1.2.1 (MIT),
[Openclatura](https://pypi.org/project/openclatura/) 0.4.6 (MIT) and [NISPO](https://pypi.org/project/nispo/) 0.2.2 (BSD). We
compared them with our own prototype, on a 4-core Linux machine without network access.

**Do the names mean the right molecule?** We named 2,057 molecules: 400 each from PubChem, ChEBI, ESOL (small molecules) and
BBBP (drugs), 400 that we put together from pieces and that are in no database, and 57 simple ones. OPSIN read every name
back. "Verified" means that the result was exactly the same molecule, including stereochemistry.

| Program | Verified | Typical time | Over 2 s | Memory |
|---|---|---|---|---|
| Our prototype | 73.9% | 1 ms | 0 | 44 MB |
| NISPO | 96.8% | 24 ms | 1 | 57 MB |
| Openclatura | 96.9% | 7 ms | 1 | 74 MB |
| Orthonym | 97.7% | 50 ms | 24 | 494 MB |
| Orthonym, only names it calls preferred | 61.8% | 63 ms | 35 | 455 MB |

**Would a chemist write the name like that?** A name can be correct and still unreadable: Orthonym may call a quinoline a
"tricyclo[…]hexaene". For 200 molecules on which the programs differed, two AI judges each rated the three names, without
knowing which program wrote which. They gave the same rating in 567 of 600 cases. No chemist has checked them.

| Program | Good | Clumsy | Bad |
|---|---|---|---|
| NISPO | 40% | 19% | 41% |
| Openclatura | 59% | 32% | 9% |
| Orthonym | 74% | 4% | 22% |

Orthonym knows its weak spot. It marks names that it takes for the preferred IUPAC name. Of those ratings, 199 of 202 were
good. Of its other names, 88 of 198 were bad, and nearly all of those have one of two faults:

- They miss the most important group of the molecule, as "N-(3-methylbutanoyl)pyrrolidine" does for a ketone.
- They have a "tricyclo[…]" name for a common ring system.

## Decision

**Two programs propose names, and a third one checks them.** Orthonym and Openclatura run in a child process of their own
(`app/services/naming_worker.py`). The process that reads names ([ADR 0005](0005-name-engine.md)) then reads the proposals back.
The user sees the first one that gives exactly the same molecule.

**The order** (`_propose_names` in `app/services/naming.py`):

| Molecule | First | Second |
|---|---|---|
| Orthonym has a preferred name | Orthonym | Openclatura |
| A mixture of neutral molecules | Orthonym: "glycine—water (1/1)" | Openclatura: "2-aminoacetic acid water" |
| Anything else | the name with fewer faults, or Orthonym's | the other one |

To count faults, we compare the endings of the names. IUPAC ranks the groups of a molecule (acid, ester, amide, … amine), and a
name should end with the highest one. A few patterns that mark an awkward name count more than that, such as `cyclo[` or
`benzene-1-carboxamide`. This is a rule of thumb, and it does not have to be right: both names are correct.

We found this rule in the ratings above. So we tested it on 111 other molecules for which it changes the order, with three AI
judges who did not know the source. They preferred the new choice for 50 molecules and the old one for 29. 31 were ties, and
the judges disagreed on one. Then we added the other patterns, which settle 11 of the 29.

**We add "hydrochloride" and "trihydrate" ourselves.** For a base next to HF, HCl, HBr or HI, and for a salt with water, the programs
name the rest. For `CN(C)C.Cl`, Orthonym writes "N,N-dimethylmethanaminium chloride", in which a hydrogen atom has moved, so the check
rejects it. Openclatura writes "hydrogen chloride trimethylazane". Our answer is "N,N-dimethylmethanamine hydrochloride". Orthonym
names many salts with water correctly, but not all: without this, `[NH3+]CC(=O)[O-].O` would be called "2-ammonioacetate water".

**The check is strict.** Charges, isotopes, stereochemistry and the place of every hydrogen atom have to be the same. Only the style of
drawing does not count, such as `S=O` and `[S+][O-]`, or `Cl[Cu]Cl` and `[Cu+2].[Cl-].[Cl-]`. `identity.py` has the list of these styles. We do not
use RDKit's own list, because some of its rules remove the E or Z of a double bond: names that left it out passed our check. A name
also fails if OPSIN has doubts about it ("dichlorobenzene"), or if it says more than the SMILES does ("rac-"). The table of everyday
names has no say, because it has mistakes.

**We refuse what RDKit would skip without a word**, because the check cannot miss what it never sees. This is the arrangement of allenes
(`CC=[C@]=CC`), of trans-cycloheptene, of two equal rings that share an atom (`C1CCO[C@]2(C1)CCCCO2`) and of a few other rings and cages, and letters that are not ASCII at the ends of the text: RDKit
reads `OC` followed by a Cyrillic С as methanol. RDKit also turns some double bonds in rings around when a SMILES has explicit
hydrogen atoms, as in `[H]/C1=C(/[H])CCCCCC1`. We write those marks anew. To test all this, we wrote 18,000 molecules in 196,000
ways, and none was read as another molecule. For 76,000 SMILES from ChEBI, 99.4% gave the InChIKey that ChEBI has. In the others that we
looked at, ChEBI contradicts itself. One case is left: if a SMILES contradicts itself where a ring closes, as in `C-1CCCCC=1`, RDKit
picks one of the two bonds. The drawing shows which.

**Without a checked name, there is no answer**, only the error `NO_VERIFIED_NAME` (422). No setting turns the check off.

**The app calls it a "verified systematic name"**, not "the IUPAC name". Several correct names can exist, and we cannot prove which
one IUPAC prefers. The drawing shows the molecule that was entered, so that a mistake in the SMILES is easy to see.

**Two processes, because Orthonym needs OPSIN 2.9.0**, while we read names with 2.10.0. With 2.10.0, it writes odd names, such as
`1^1,2^1:2^4,3^1-terphenyl`. One process can only load one of them. This also means that no program checks itself.

**Each program gets 5 seconds** (`NAMING_TIMEOUT_SECONDS`). If one takes longer or crashes, its process is replaced, and the name of
the other one still counts. If that one is no good, the answer is that it took too long (`STRUCTURE_TOO_COMPLEX`), because there may be a
name. This happens to vancomycin.

**We override three of Orthonym's pinned versions.** It asks for older versions of RDKit, JPype and lxml than we use. On the 2,057
molecules, its preferred names were the same with ours for 2,055. For the other 2, it had a name instead of none.

## Alternatives considered

- **Only Openclatura**: smaller and faster, and it verifies almost as many names. But we estimate from the ratings above that only 74% of its names for all molecules are good. For the two together, it is 89% (see below).
- **Only Orthonym**: by the same estimate, 82% good, but 15% bad, against 4% for the two together.
- **NISPO as a third**: it would add 2 of the 2,057 molecules (0.1%), with the least readable names.
- **Our prototype**: it was the fallback in case the packages were no good. It is in the Git history.
- **Neural models**: they write names that look right and are not. The one we tried gave other answers when the same SMILES was written in another order.

## Consequences

- **98.2% of the 4,000 PubChem molecules get a verified name.** Most of the others are radicals, metal compounds, or contain unusual atoms. The test repeats every eighth molecule and fails below 98% (it had 494 of 500).
- **89% of the names read well.** Two AI judges rated 150 names that the finished app gave to molecules that nobody had rated before. Of the 300 ratings, 268 were good, 21 clumsy and 11 bad. The bad ones mostly hide the main group of the molecule, such as an amide, in a prefix. No chemist has checked this.
- Half of the molecules take less than 0.2 s and 99% less than 3 s. About 15 of the 4,000 made a program run into the time limit. The naming process uses 320 to 410 MB of memory, and the image grows by about 60 MB.
- "Verified" is only as good as OPSIN. We repeated the check for 5,562 names with InChI instead of our own comparison, and all of them passed (12 of them only when HCl was drawn in the same way). With OPSIN 2.9.0 as the reader, one name gave a different molecule, so one of the two versions reads it wrongly.
- OPSIN does not read most names with a lower-case r or s, which mark the middle of a symmetric molecule. So ribitol and similar molecules have no name. "cis" and "trans" work.
- SMILES with extensions (`|&1:1|`) are refused. RDKit would ignore the part that says "this is a mix of mirror images".
- Orthonym needs two Java programs that are not on PyPI: OPSIN 2.9.0 and [centres](https://github.com/SiMolecule/centres) 1.2.1. It downloads them from GitHub (16 MB) and compares them with built-in checksums. `make install`, CI and the image build do that ahead of time. In the image, downloads at run time are off.
- centres contains the CDK (LGPL) and vecmath (GPL with classpath exception). Whoever publishes our image has to include their licences.
- Both packages are young and can change their names from version to version. The check makes that safe, but names in tests may need an update.
