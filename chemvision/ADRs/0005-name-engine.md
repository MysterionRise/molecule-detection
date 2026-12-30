# ADR 0005: Reading names with OPSIN and RDKit in a child process

**Date**: 2026-12-24

**Status**: Accepted

## Context

Session 2 of the [roadmap](../docs/ROADMAP.md) turns chemical names into structures. We had to choose an engine and
decide where to run it. The measurements below are from a 4-core Linux machine without a GPU.

- [OPSIN](https://github.com/dan2097/opsin) reads systematic names. It is a Java library: 97.9% of 3,000 PubChem names came out exact, at about 1 ms each.
- [RDKit](https://www.rdkit.org/) checks the result, writes it in one standard form and draws it.
- **Some short names describe huge molecules.** `kiliane` has 1,000 carbon atoms and takes RDKit 3 s to draw. 2,000 atoms take 23 s. When Java and RDKit shared a process, 5,000 atoms crashed it.

## Decision

**One child process holds both OPSIN and RDKit** (`app/services/opsin_worker.py`). The server sends it names as JSON
lines and reads JSON lines back (`app/services/engine.py`, and `worker.py` on the other side).

- The process starts with the server, because starting takes 1 to 9 seconds. It then stays, and handles one name at a time.
- A name gets 2 seconds (`NAME_TIMEOUT_SECONDS`). After that, the process is killed and the next name starts a new one. A crash is handled the same way.
- Molecules of more than 500 atoms, not counting most hydrogen atoms, are refused before drawing.
- Endpoints wait in a thread, so the server keeps answering other requests.
- Each request has a number, and its reply must carry the same one. After any unexpected line the process is replaced. Otherwise one stray line, such as a warning from Java, would hand every later request the answer before its own.
- Java, the OPSIN jar and RDKit come from PyPI (`jdk4py`, `py2opsin`, `rdkit`), locked in `uv.lock`. Nobody has to install Java.

**Errors say whose problem it is.** 422 means that this name has no result, and trying again will not help. 503 means that the
engine does not work.

**The only change to a name for OPSIN is its spacing.** Lower case looks harmless, but it makes OPSIN read
`2-fluoro-N-pentan-2-ylacetamide` as a different molecule without a warning.

**The API adds a warning when SMILES cannot show what the name says.** For `rac-` and `rel-` names, OPSIN's plain SMILES
is one specific mirror image, the same as for a name without the prefix. Only its extended output tells them apart. For
other names, such as `trans-1,2-dibromocyclohexane`, OPSIN says nothing, so `stereo.py` looks at the name as well.

**Labels in the drawing come from RDKit's newer labeller** (`rdCIPLabeler`). The default one prints the wrong R or S for
some molecules, among them all sulfoxides we tried, although the molecule itself is right.

**The user always sees a drawing**, because 1.6% of the PubChem names gave a different molecule with no warning.

## Alternatives considered

- **The `py2opsin` function**: starts Java for each call, and under 8 threads it returned the wrong molecule for 23 of 48 calls. We use only the jar inside the package.
- **Java in the server process**: a crash or a memory problem would take the whole API down.
- **RDKit in the server process**: a large molecule would block every other request while it is drawn.
- **A separate OPSIN service**: one more container to build and watch, for one user on a laptop.

## Consequences

- The backend image grows by about 260 MB, and the child process uses about 190 MB of memory, plus about 30 MB for the [table of everyday names](0006-everyday-names.md).
- Names are read one after another. That is enough for ordinary names. Someone who sends slow names on purpose can keep the engine busy, so public hosting needs a rate limit on this endpoint first. A request waits up to 10 seconds for its turn, or longer when more than 40 are waiting.
- RDKit lists Pillow as a dependency. We leave it out (`exclude-dependencies` in `pyproject.toml`), because we draw SVG and Pillow had a known flaw without a fix.
- OPSIN and RDKit can change their answers between versions. `TestAccuracy` fails if fewer than 97% of the 3,000 names are exact.
- Some gaps give no warning: a name such as `propanol`, which OPSIN reads as propan-1-ol, and `cis` or `trans` next to a part with its own R or S. A double bond that the name leaves open is drawn like a trans one, only without the (E) label.
