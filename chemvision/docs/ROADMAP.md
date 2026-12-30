# ChemVision roadmap

Written 2026-12-23, updated 2026-12-30 after session 4. This replaces the Phase 2 and Phase 3 lists in `chemvision/README.md`.

## Goal

**ChemVision 1.0: on all three tabs, real input gets an answer the user can check, or an honest "I can't do this one".
It starts with one command on a laptop, and its accuracy is measured and published.**

We get there by integrating existing open-source engines, not by training models or writing a new namer.

This is not a unique product. The Steinbeck lab's
[Cheminformatics Microservice](https://github.com/Steinbeck-Lab/cheminformatics-microservice) already offers all
three conversions. What 1.0 gives us is a finished, trustworthy app and a base for something more distinctive (see
"After 1.0").

## Where the project stands

- Name to structure works for systematic, everyday and trade names, with a drawing, an InChIKey and warnings.
- Structure to name gives a systematic name that was read back as the same molecule, or says that it has none.
- The image tab says that it is not available yet.
- `make dev` works from a fresh clone. CI, the security scans and Dependabot are running.
- The backend tests run the real engine. They compare molecules, and they repeat the name measurements below (structure to name on 500 of the 4,000 molecules). Browser tests cover the two working tabs.
- `structure2name/` is an unfinished 2021 Java stub. Its 7 test names are worth keeping.

## What the engines can do

Measured in December 2026 on a 4-core machine without a GPU. An independent second run repeated the PubChem and
familiar-benchmark results on fresh samples. The newer-source figures were measured once, in that second run. Our tests
repeat the ESOL and PubChem figures.

"Exact" includes stereochemistry. "Right atoms and bonds" ignores it.

| Conversion | Engine | Result | Ready? |
|---|---|---|---|
| Name to structure | OPSIN 2.10 | 97.9% exact on 3,000 PubChem names. About 1 ms each | Yes |
| | with a table of names from ChEBI | Right atoms and bonds for 85% of the 1,128 ESOL names, everyday and trade names among them; 55% without the table | Yes |
| Structure to name | Orthonym and Openclatura, checked by OPSIN | A verified name for 98.2% of 4,000 PubChem molecules. Usually 0.15 s, sometimes several seconds | Yes |
| | our 450-line prototype, checked by OPSIN | 78% of the same molecules | No longer used |
| Image to structure | MolScribe | Right atoms and bonds for 87% of 168 familiar benchmark images and 68% of 250 from newer sources (exact: 82% and 64%). About 1.6 s and 1 GB of memory | As an assistant |

Two limits shape the design:

- **Wrong answers can look confident, so the user must see a drawing.** 1.6% of the PubChem names gave a different molecule with no warning. On the newer image sources, 53% of answers came back unflagged and 91% of those had the right atoms and bonds.
- **PubChem names are computer-generated.** They show that OPSIN reads well-formed names. They say little about what people type.

## Sessions

Each session is one branch and one pull request. Start one with: *"Do session N of chemvision/docs/ROADMAP.md."*
You can stop after session 2, 4 or 7 and still have something complete. Prototype code and exact versions are in
[`spikes/2026-12`](spikes/2026-12/README.md).

### 1. Make the repo healthy (done 2026-12-23)

- pnpm, the Python packages and the Trivy image are pinned. `make dev` used to fail because a newer pnpm refused to install.
- Next.js 16, React 19 and Node 24. `pnpm audit` went from 112 known vulnerabilities to none.
- CI, security scans and Dependabot sit in the root `.github/`, where GitHub reads them. Coverage of at least 80% is enforced on both sides, and CI starts `make dev` and requests a page.
- The first container scan found flaws in tools that came with the base images. Those tools are gone from both images.
- The missing API client tests exist, the local scripts and commit hooks work, and the docs match the code.

### 2. Name to structure works (done 2026-12-24)

- OPSIN and RDKit share one long-lived child process with a 2 s limit and a restart. RDKit was meant to run in the server, but a 7-letter name (`diliane`, 2,000 atoms) takes it 23 s to draw. See [ADR 0005](../ADRs/0005-name-engine.md).
- Molecules of more than 500 atoms are refused. That limit was not planned.
- "This name has no result" (422) and "the engine does not work" (503) are separate errors.
- Names that SMILES cannot fully express (such as `rac-`, `rel-`, `trans-` and `(+)-`) and names that OPSIN reports as ambiguous come with a warning in plain words.
- Only the spacing of a name is changed. A test covers a name that gives a wrong molecule in lower case.
- The name tab is the first one, and every result has a drawing.

**Result:** all 9 repo cases pass in CI. 2,936 of the 3,000 PubChem names (97.9%) are exact; the test fails below 97%. 16 requests at a time gave the right answers.

### 3. Everyday names (done 2026-12-25)

- A table of 360,000 names from ChEBI answers for names that OPSIN does not know. It beat the PyPI package `chemicals` from the trial, above all on drugs: 70% of 2,039 names against 38%. See [ADR 0006](../ADRs/0006-everyday-names.md).
- These results say "Matched as a synonym" and link to the ChEBI entry.
- If they give different atoms or bonds, a rule decides, and the answer says so, except for names that an AI assistant decided one by one. The rule comes from 790 such names that AI judges compared without knowing the source: ChEBI's curated names win (`methyldopa`), and unchecked ones only if OPSIN has doubts.
- Names with several meanings (`vitamin D`) list them. Short codes come with a warning.
- The error for an unknown name now says that our list may be incomplete.
- Playwright tests the name tab in CI, on a desktop and a phone screen.

**Result:** 963 of the 1,128 ESOL names (85.4%) give the right atoms and bonds. The test fails below 84%. The PubChem result did not change.

**Left over:** a chemist has not checked the 624 names and 135 entries that an AI assistant decided one by one. About 850 structures are missing, such as cisplatin. A typing mistake gives no result ("Did you mean...?" would help).

### 4. Structure to name (done 2026-12-30)

- We compared Orthonym, Openclatura, NISPO and our prototype on 2,057 molecules. All three packages got a verified name for about 97%, the prototype for 74%. The real difference is how the names read: AI judges rated them without knowing the source. See [ADR 0007](../ADRs/0007-structure-to-name.md).
- Two of them work together. Orthonym's name comes first when it is a preferred IUPAC name, otherwise the one that reads better by a rule of thumb.
- They run in a second child process, because Orthonym needs an older OPSIN. The first process reads each name back with its own OPSIN.
- A name that does not give exactly the same molecule is never shown. The label says "Verified systematic name".
- The result has a drawing of the SMILES that was entered. Salts such as `CN.Cl` are called hydrochlorides, and salts with water hydrates.

**Result:** all 7 JUnit molecules and the 50 textbook molecules get a verified name, and so do 3,927 of the 4,000 PubChem molecules (98.2%). The test names 500 of them and fails below 98%. Another test offers wrong names, 18 kinds of them, and none gets through.

**Left over:** no chemist has checked how good the names are. AI judges found 89% of them good, 7% clumsy and 4% bad. About 1 in 50 molecules gets no name, mostly radicals and metal compounds, and large ones such as vancomycin that take too long. The app does not show the everyday name of a structure (aspirin), although the ChEBI table has it.

### 5. Image to structure: the engine

- Run MolScribe in its own container, started by `make dev`. If it is off or crashes, the other tabs keep working and the image tab says that image reading is unavailable.
- Decode images safely: limit pixels, reject broken files, fix rotation, transparency and dark backgrounds.
- Keep the junk-image guard, and add a hard timeout and a memory limit.
- Flag an answer as "please check" if it does not parse, contains `*`, has several fragments, or has confidence below 0.85.

**Done when** the triol image and the cropped isopentane image are read correctly, the full isopentane figure is flagged, at least 90% of unflagged answers have the right atoms and bonds on the 250 newer-source images in `image_sample.csv`, and typical images take under 3 s.

### 6. Image to structure: the screen

- Let the user crop before sending. Show the upload and the drawn answer side by side, with editable SMILES.
- Warn about repeat brackets such as (CH2)n: MolScribe can drop them without a flag (4 cases seen).
- Make upload work from the keyboard, and keep the focus on the button while a conversion runs. Add browser tests for all three tabs.

**Done when** a user can fix a wrong reading without leaving the page, and the browser tests pass in CI.

### 7. Release 1.0

- Publish an accuracy page: each number with its sample, size and date, and the command that reproduces it.
- Remove `structure2name/`, `ml/` and `docs/spikes/`, once their test cases and samples live in the test data. Close or fix what is still open in `QA_BUG_REPORT.md`.
- Include licence notices for OPSIN, its bundled libraries, Orthonym, centres (LGPL and GPL parts), Openclatura, the Java runtime, MolScribe and OpenNMT-py.

**Done when** someone who has never seen the repo can start it and convert one example on each tab using only the README.

## After 1.0

Choose one, or stop. Both reuse the interface and the test cases.

| Option | For | Against |
|---|---|---|
| **Free public page, no server.** All three conversions in the browser | No hosting cost, private by design. We found no open-source equivalent | Depends on [nazuchem](https://www.npmjs.com/package/nazuchem), first published in November 2026, which we have not compared with the original OPSIN. It would use a different image model (DECIMER, a 316 MB download, about 5 s per image), tried only on 70 easy drawings |
| **Naming practice.** The student types a name, sees what it really means, and learns which rule it broke | Small and fun. In a quick trial on 20 made-up student names, 18 could be drawn. Of those, 16 were corrected and 2 were already right | Free sites such as [RealOChem](https://realochem.study/) already give feedback on mistakes. Needs a chemistry teacher to review it |

## Dropped from the old roadmap

| Item | Why |
|---|---|
| Training a Transformer for names | Rule-based packages now do this. The neural model we tried fell from 70% to 25% when the same molecule was written in a different atom order |
| Training our own image model | One published model reports about 20 hours on ten GPUs, and MolScribe is good enough to integrate |
| Writing our own full namer | At least six open ones appeared in 2026 |
| 90% image accuracy as a promise | Reached on computer-rendered test images (98%), not on arbitrary real ones (about 65 to 75%) |
| OAuth, 1000 requests a minute, SLOs, job queues, tracing | There are no accounts, no users yet and one maintainer |
| Comparison with commercial tools | Needs paid licences |

If the app is ever hosted publicly, first deal with these: a rate limit on every route, a limit on how many
slow conversions wait at the same time (they share 40 threads with everything else), upload limits at the proxy,
a configurable API address, security headers, less user input in the logs, and a credit on the page for ChEBI, with its
address, version and licence.

## Needs the owner

- **GitHub settings:** turn on Dependabot alerts and private vulnerability reporting, and protect `master`. All three are off.
- **Source of the isopentane figure** in the repo root. Its licence is not recorded, so it cannot go into a published test set yet.

## Not checked

- What other projects can do comes from their own documentation, read by one reviewer.
- Real phone photos, hand-drawn structures and pages with several molecules were not tested.
