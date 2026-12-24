# ChemVision

[![CI](https://github.com/MysterionRise/molecule-detection/actions/workflows/ci.yml/badge.svg)](https://github.com/MysterionRise/molecule-detection/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Node 24](https://img.shields.io/badge/node-24-green.svg)](https://nodejs.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

> Web application for molecular structure recognition and chemical nomenclature conversion

**Status: early demo.** The interface, API, tests and CI are in place, but the only conversion that works is the name `isopentane`. Everything else returns "not yet implemented" (HTTP 501). The [roadmap](docs/ROADMAP.md) lists what comes next.

## What it is for

- **Image → Structure**: Upload molecular diagrams and extract SMILES notation
- **Name → Structure**: Convert IUPAC chemical names to SMILES
- **Structure → Name**: Generate IUPAC names from SMILES notation
- Copy or download every result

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

# Response (Phase 1 demo):
# {"smiles": "CC(C)CC", "source": "demo"}
```

### Structure to Name

```bash
curl -X POST http://localhost:8000/api/structure-to-name \
  -H "Content-Type: application/json" \
  -d '{"smiles": "CC(C)CC"}'

# Response (Phase 1):
# {"detail": {"error_code": "NOT_IMPLEMENTED", "message": "...", "details": null, "correlation_id": "..."}}
```

### Image to Structure

```bash
curl -X POST http://localhost:8000/api/image-to-structure \
  -F "image=@molecule.png"

# Response (Phase 1):
# {"detail": {"error_code": "NOT_IMPLEMENTED", "message": "...", "details": null, "correlation_id": "..."}}
```

## Development

### Running Tests

```bash
make test        # backend and frontend, both with an 80% coverage minimum
./run-tests.sh   # the same, plus linters, type checks and a production build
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

On every pull request, one workflow runs the tests, builds the images and starts `make dev`. A second one scans the code, the dependencies and the images for known vulnerabilities. See [CI.md](../.github/CI.md).

## Architecture

ChemVision is a monorepo with clear separation of concerns:

- **Frontend**: Next.js 16 (App Router), TypeScript, Tailwind CSS, shadcn/ui
- **Backend**: FastAPI (Python 3.11+), Pydantic v2, structured logging
- **Ops**: Docker Compose for local dev, GitHub Actions for CI

See [ADRs](./ADRs) for architectural decision records.

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT License - see [LICENSE](./LICENSE)

## Acknowledgments

- Inspired by modern cheminformatics tools and the RDKit community
