# ChemVision roadmap

Written 2026-12-23. This replaces the Phase 2 and Phase 3 lists in `chemvision/README.md`.

## Goal

**ChemVision 1.0: on all three tabs, real input gets an answer the user can check, or an honest "I can't do this one".
It starts with one command on a laptop, and its accuracy is measured and published.**

We get there by integrating existing open-source engines, not by training models or writing a new namer.

This is not a unique product. The Steinbeck lab's
[Cheminformatics Microservice](https://github.com/Steinbeck-Lab/cheminformatics-microservice) already offers all
three conversions. What 1.0 gives us is a finished, trustworthy app and a base for something more distinctive (see
"After 1.0").

## Where the project stands

- The app is a sound shell: FastAPI, Next.js, 62 backend and 43 frontend tests, all passing.
- One conversion works: `isopentane`. Everything else returns "not yet implemented", including the example in the root README.
- A fresh clone does not start with Docker, because the pnpm version is not pinned. CI on GitHub fails for the same reason: on 2026-12-23 the backend job passed, and the frontend and Docker jobs failed ([run](https://github.com/MysterionRise/molecule-detection/actions/runs/51456572059)).
- Security scans and Dependabot are not running. Their files are in `chemvision/.github/`, which GitHub ignores.
- The tests check one molecule. A rigged engine that is right only for isopentane passed all 62 backend tests.
- `structure2name/` is an unfinished 2021 Java stub. Its 7 test names are worth keeping.

## What the engines can do

Measured in December 2026 on a 4-core machine without a GPU. An independent second run repeated the PubChem and
familiar-benchmark results on fresh samples. The ESOL and newer-source figures were measured once, in that second run.

"Exact" includes stereochemistry. "Right atoms and bonds" ignores it.

| Conversion | Engine | Result | Ready? |
|---|---|---|---|
| Name to structure | OPSIN 2.10 | 97.9% exact on 3,000 PubChem names. About 1 ms each | Yes |
| | on everyday and trade names | Right atoms and bonds for 55% of the 1,128 ESOL names; 85% with a synonym table | Needs the table |
| Structure to name | our 450-line prototype, checked by OPSIN | 78% exact on 4,000 PubChem molecules; 1 wrong name in 3,119 before checking | As a fallback |
| | Orthonym, Openclatura, NISPO | Authors claim 98 to 99.8%. **We have not run them** | Test first |
| Image to structure | MolScribe | Right atoms and bonds for 87% of 168 familiar benchmark images and 68% of 250 from newer sources (exact: 82% and 64%). About 1.6 s and 1 GB of memory | As an assistant |

Two limits shape the design:

- **Wrong answers can look confident, so the user must see a drawing.** About 1.4% of the PubChem names gave a different molecule with no warning. On the newer image sources, 53% of answers came back unflagged and 91% of those had the right atoms and bonds.
- **PubChem names are computer-generated.** They show that OPSIN reads well-formed names. They say little about what people type.

## Sessions

Each session is one branch and one pull request. Start one with: *"Do session N of chemvision/docs/ROADMAP.md."*
You can stop after session 2, 4 or 7 and still have something complete. Prototype code and exact versions are in
[`spikes/2026-12`](spikes/2026-12/README.md).

### 1. Make the repo healthy

Work in this order, or CI goes red halfway:

1. Pin pnpm: `"packageManager": "pnpm@10.28.0"` in `frontend/package.json`.
2. Limit the `lib/` rule in `.gitignore` to the backend, and rewrite the missing `frontend/tests/lib/api.test.ts`. The original was never committed.
3. Move CI, security and Dependabot files to the root `.github/`, merge the two `ci.yml` files, and update the action versions.
4. Move from Node 20 (past end of life) to 24, and from Next.js 14.1 (37 known advisories) to 16. Next 16.5.3 built and passed all tests in a trial; `next lint` has to be replaced with `eslint .`.
5. Add a backend lockfile. Reset the rate limiter between tests. Fix the paths in `ci-check.sh` and the pre-commit config.
6. Correct `CLAUDE.md`, and give the root README a short description, a status and run instructions. Point the README roadmap here.

**Done when** CI is green on GitHub with coverage enforced on both sides, its Docker job starts the `make dev` stack and gets a page from port 3000 and `/health` from port 8000, and the security workflow has run once. (Cloud sessions cannot run `make dev` themselves: there is no Docker daemon.)

### 2. Name to structure works

- Run OPSIN as one long-lived child process, off the event loop, with a 2 s limit and restart.
- Replace `str | None` with a typed result, and separate "could not read this name" (422) from "engine unavailable" (503).
- Clean up names only as the spike README describes: fix the spacing (91% to 98% exact) and remove `.lower()`, which makes OPSIN return wrong molecules.
- Pass every result through RDKit. Return canonical SMILES, InChIKey, a drawing and OPSIN's warnings.
- Add test cases that compare molecules rather than text, starting with `repo_cases.json`.
- Make the name tab the default.

**Done when** all 9 repo cases pass in CI, at least 97% of the 3,000 saved PubChem names are exact, 16 parallel requests give no wrong answers, and the user sees a drawing for every result.

### 3. Everyday names

- Add a synonym table for names OPSIN does not know, such as aspirin and trade names. The trial used the table in the PyPI package `chemicals` 1.5.2 (MIT, derived from PubChem), which has at least one wrong entry. ChEBI (CC BY 4.0) is better curated, but we have not measured it.
- Label these results "matched as a synonym". Word errors so that "not supported" does not read as "you made a typo".
- Add browser tests for the name tab.

**Done when** at least 80% of ESOL names give the right atoms and bonds (55% without the table, 85% in the trial).

### 4. Structure to name

- **Compare first.** Run [Orthonym](https://pypi.org/project/orthonym/), [Openclatura](https://pypi.org/project/openclatura/) and [NISPO](https://pypi.org/project/nispo/) on the same molecules, each in its own environment, with OPSIN as the judge and our prototype as the baseline. This needs the owner's go-ahead (see "Needs the owner"). Without it, use the prototype.
- Put the winner behind our own small interface, so it can be swapped. All three are under a year old on PyPI. Orthonym 1.2.1 pins older RDKit and JPype versions than session 2 uses; the OPSIN prototype also passes its 9 cases on those.
- Show a name only if OPSIN reads it back as the same molecule. Label it "verified systematic name", not "the IUPAC name".

**Done when** all 7 JUnit molecules and the 50 textbook molecules get a verified name, a test proves that unverified names are never shown, and at least 78% of the saved PubChem sample gets a verified name (what the prototype reached). If a package wins, raise that bar to just below its measured score.

### 5. Image to structure: the engine

- Run MolScribe in its own container, started by `make dev`. If it is off or crashes, the other tabs keep working and the image tab says that image reading is unavailable.
- Decode images safely: limit pixels, reject broken files, fix rotation, transparency and dark backgrounds.
- Keep the junk-image guard, and add a hard timeout and a memory limit.
- Flag an answer as "please check" if it does not parse, contains `*`, has several fragments, or has confidence below 0.85.

**Done when** the triol image and the cropped isopentane image are read correctly, the full isopentane figure is flagged, at least 90% of unflagged answers have the right atoms and bonds on the 250 newer-source images in `image_sample.csv`, and typical images take under 3 s.

### 6. Image to structure: the screen

- Let the user crop before sending. Show the upload and the drawn answer side by side, with editable SMILES.
- Warn about repeat brackets such as (CH2)n: MolScribe can drop them without a flag (4 cases seen).
- Make upload work from the keyboard. Add browser tests for all three tabs.

**Done when** a user can fix a wrong reading without leaving the page, and the browser tests pass in CI.

### 7. Release 1.0

- Publish an accuracy page: each number with its sample, size and date, and the command that reproduces it.
- Remove `structure2name/`, `ml/` and `docs/spikes/`, once their test cases and samples live in the test data. Close or fix what is still open in `QA_BUG_REPORT.md`.
- Include licence notices for OPSIN, its bundled libraries, the Java runtime, MolScribe and OpenNMT-py.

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

If the app is ever hosted publicly, first deal with these: a rate limit on every route, upload limits at the proxy,
a configurable API address, security headers, and less user input in the logs.

## Needs the owner

- **Go-ahead to install and run Orthonym, Openclatura and NISPO** in an isolated environment (session 4). The permission check refused this in December. It also refused a comparison of nazuchem with OPSIN.
- **GitHub settings:** turn on Dependabot alerts and protect `master`. Both are off.
- **Source of the isopentane figure** in the repo root. Its licence is not recorded, so it cannot go into a published test set yet.

## Not checked

- The frontend Docker image and `make dev` were tried with pnpm pinned, but only with the system-package steps stubbed out.
- What other projects can do comes from their own documentation, read by one reviewer.
- Real phone photos, hand-drawn structures and pages with several molecules were not tested.
