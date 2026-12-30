# ChemVision

[![CI](https://github.com/MysterionRise/molecule-detection/actions/workflows/ci.yml/badge.svg)](https://github.com/MysterionRise/molecule-detection/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Node 24](https://img.shields.io/badge/node-24-green.svg)](https://nodejs.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

> Web application for molecular structure recognition and chemical nomenclature conversion

**Status: early version.** Name → Structure works for systematic (IUPAC) names, and for many everyday and trade names. Structure → Name gives systematic names that were checked. Image → Structure returns "not available yet" (HTTP 501). The [roadmap](docs/ROADMAP.md) lists what comes next.

## What it is for

- **Name → Structure**: Convert a chemical name to a drawing, SMILES and InChIKey
- **Structure → Name**: Get a systematic name for a SMILES, together with a drawing
- **Image → Structure** (planned): Read a molecule from a picture
- Copy or download the SMILES or the name

## How good are the answers?

[OPSIN](https://github.com/dan2097/opsin) reads the names. On 3,000 computer-generated names from PubChem, 97.9% gave exactly the right molecule, including its stereochemistry. 1.6% gave a different molecule without a warning, which is why every result comes with a drawing to check. The other 0.5% gave no result. The backend tests fail if fewer than 97% are exact.

Names that people type are harder. OPSIN does not know everyday and trade names, such as aspirin, so we look those up in a table made from [ChEBI](https://www.ebi.ac.uk/chebi/). On the 1,128 names of the ESOL solubility set, 85% gave the right atoms and bonds (55% without the table). 12% gave no result, and 2% gave a different molecule than ESOL does. Most of those are mistakes in ESOL. [ADR 0006](ADRs/0006-everyday-names.md) has the details.

For **structure to name**, [Orthonym](https://pypi.org/project/orthonym/) and [Openclatura](https://pypi.org/project/openclatura/) write the names, and OPSIN reads them back. You only see a name if that gives exactly the same molecule. 98.2% of 4,000 molecules from PubChem got such a name; for the others, the app says that it has none. The name is not always the one that IUPAC prefers. [ADR 0007](ADRs/0007-structure-to-name.md) has the details.

## Quick Start

### Using Docker (Recommended)

```bash
# Start the full stack
make dev

# Access the application
# Frontend: http://localhost:3000
# Backend API: http://localhost:8000
# API Docs: http://localhost:8000/docs
```

### Native Development

**Backend** (Python 3.11+ and [uv](https://docs.astral.sh/uv/getting-started/installation/))

```bash
cd backend
uv sync --extra dev
uv run orthonym --fetch-jars  # two Java programs (16 MB) that write names; Java itself comes with uv sync
uv run uvicorn app.main:app --reload --port 8000
```

**Frontend** (Node 24)

```bash
cd frontend
corepack enable  # provides the pnpm version pinned in package.json
pnpm install
pnpm dev
```

## API Examples

### Name to Structure

```bash
curl -X POST http://localhost:8000/api/name-to-structure \
  -H "Content-Type: application/json" \
  -d '{"name": "isopentane"}'

# Response, with the drawing shortened:
# {"smiles": "CCC(C)C", "inchikey": "QWTDNUCVQCZILF-UHFFFAOYSA-N", "svg": "<?xml ...", "warnings": [], "source": "tool", "synonym": null}
```

`source` is `synonym` if the answer comes from the table of everyday names. `synonym` then has the `id`, `name` and `url` of the ChEBI entry.

If a name has no result, the response is a 422 with one of these codes in `detail.error_code`:

| Code | Meaning |
|---|---|
| `NAME_NOT_RECOGNIZED` | The name could not be read, and is not in the table of everyday names |
| `NAME_AMBIGUOUS` | The name is used for several molecules. The message lists up to five of them |
| `INVALID_STRUCTURE` | The name was read, but the result is not a valid molecule |
| `STRUCTURE_TOO_LARGE` | The molecule has more than 500 atoms, not counting most hydrogen atoms |
| `NAME_TOO_COMPLEX` | Reading took longer than 2 seconds |

A 503 with `ENGINE_UNAVAILABLE` means that the problem is on our side.

### Structure to Name

```bash
curl -X POST http://localhost:8000/api/structure-to-name \
  -H "Content-Type: application/json" \
  -d '{"smiles": "CC(C)CC"}'

# Response, with the drawing shortened:
# {"name": "2-methylbutane", "source": "tool", "smiles": "CCC(C)C", "inchikey": "QWTDNUCVQCZILF-UHFFFAOYSA-N", "svg": "<?xml ..."}
```

If a structure has no result, the response is a 422 with one of these codes:

| Code | Meaning |
|---|---|
| `INVALID_SMILES` | The input is not a valid SMILES, or more than one |
| `NO_VERIFIED_NAME` | No name passed the check. Typical for radicals, metal compounds and structures with a `*` |
| `STRUCTURE_TOO_LARGE` | The molecule has more than 500 atoms, not counting most hydrogen atoms |
| `STRUCTURE_TOO_COMPLEX` | A naming program took longer than 5 seconds and the other one had no correct name, or drawing or checking took longer than 2 seconds. There may be a name |

### Image to Structure

```bash
curl -X POST http://localhost:8000/api/image-to-structure \
  -F "image=@molecule.png"

# Response for now (501):
# {"detail": {"error_code": "NOT_IMPLEMENTED", "message": "...", "details": null, "correlation_id": "..."}}
```

## Development

### Running Tests

```bash
make test        # backend and frontend, both with an 80% coverage minimum
make test-e2e    # the whole app in a browser, on a desktop and a phone screen
./run-tests.sh   # the tests of "make test", plus linters, type checks and a production build
```

To run one side:

```bash
cd backend && uv run --extra dev pytest
cd frontend && pnpm test    # watch mode; add --run for a single run
```

Coverage reports are written to `backend/htmlcov/index.html` and `frontend/coverage/index.html`.

### Code Formatting

```bash
make fmt
```

### Linting

```bash
make lint
```

### Continuous Integration (CI)

Run the same checks locally before pushing:

```bash
./ci-check.sh
```

On every pull request, one workflow runs the tests, also in a browser, builds the images and starts `make dev`. A second one scans the code, the dependencies and the images for known vulnerabilities. See [CI.md](../.github/CI.md).

## Architecture

ChemVision is a monorepo with clear separation of concerns:

- **Frontend**: Next.js 16 (App Router), TypeScript, Tailwind CSS, shadcn/ui
- **Backend**: FastAPI (Python 3.11+), Pydantic v2, structured logging
- **Chemistry**: OPSIN, RDKit and a table of everyday names in a child process of the backend ([why](ADRs/0005-name-engine.md)), and Orthonym and Openclatura in a second one ([why](ADRs/0007-structure-to-name.md)). The Java that they need is installed with the Python packages
- **Ops**: Docker Compose for local dev, GitHub Actions for CI

See [ADRs](./ADRs) for architectural decision records.

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT License - see [LICENSE](./LICENSE). The [table of everyday names](backend/app/data/README.md) is under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) instead.

## Acknowledgments

- [OPSIN](https://github.com/dan2097/opsin), [Orthonym](https://pypi.org/project/orthonym/), [Openclatura](https://pypi.org/project/openclatura/) and [RDKit](https://www.rdkit.org/) do the chemistry
- The everyday names come from [ChEBI](https://www.ebi.ac.uk/chebi/)
- The test names come from [PubChem](https://pubchem.ncbi.nlm.nih.gov/) and, through [DeepChem](https://github.com/deepchem/deepchem), from the ESOL solubility set
