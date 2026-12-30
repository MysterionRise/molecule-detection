# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

ChemVision is a web application for molecular structure recognition and chemical nomenclature conversion. It provides three core operations:
- **Image → Structure**: Extract SMILES notation from molecular diagrams (OCSR)
- **Name → Structure**: Convert IUPAC chemical names to SMILES
- **Structure → Name**: Generate systematic names from SMILES

Early version: Name → Structure works, through OPSIN, RDKit and a table of everyday names from ChEBI. Structure → Name works, through Orthonym and Openclatura, checked by OPSIN. Image → Structure returns HTTP 501. The plan, split into sessions, is in `chemvision/docs/ROADMAP.md`.

## Repository Structure

```
.github/           # CI, security scans, Dependabot config, CI.md (GitHub reads only this folder)
CLAUDE.md
README.md
.pre-commit-config.yaml
structure2name/    # Unfinished Java prototype from 2021; its test names are still useful
chemvision/
├── frontend/      # Next.js 16 (App Router, React 19, TypeScript, Tailwind, shadcn/ui)
├── backend/       # FastAPI (Python 3.11+, Pydantic v2, structlog)
├── ml/            # Empty placeholder
├── ops/           # Docker Compose configuration
├── docs/          # ROADMAP.md, spikes/ (prototypes and test samples), older reports
├── ADRs/          # Architecture Decision Records (0001–0007)
└── SECURITY.md    # Security policy and vulnerability reporting
```

## Development Commands

Needs [uv](https://docs.astral.sh/uv/), Node 24 with Corepack (pnpm's version is pinned in `frontend/package.json`) and Docker. All commands run from the `chemvision/` directory:

```bash
make dev      # Start frontend (3000) + backend (8000) with Docker Compose
make test     # Run all tests (backend pytest + frontend vitest)
make test-e2e # Test the whole app in a browser (Playwright)
make lint     # Run all linters (ruff check and format check, mypy, eslint)
make fmt      # Format all code (ruff format, prettier)
make build    # Build Docker images
make clean    # Clean up containers and artifacts
make install  # Install the locked dependencies locally (uv + pnpm), and two Java files for Orthonym
```

Run `./ci-check.sh` before pushing to run the CI checks locally; it works from any folder and skips the image builds, with a message, if Docker is not running. `./run-tests.sh` does the same without Docker and the browser tests, and stops at the first failure.

### Running Tests Individually

**Backend:**
```bash
cd chemvision/backend
uv run --extra dev pytest
uv run --extra dev pytest --no-cov app/tests/test_convert_endpoints.py  # Single test file
```

**Frontend:**
```bash
cd chemvision/frontend
pnpm test        # Watch mode
pnpm test --run  # Single run
pnpm test:coverage  # Single run with the 80% coverage gate, as in CI
pnpm test:e2e    # Browser tests; starts the backend and a production build, or uses running ones
```

### Testing Standards

- **Backend**: 80%+ coverage enforced via `pyproject.toml`. Tests cover endpoints, services, config, and error handling. Uses pytest-asyncio (`asyncio_mode = "auto"`). Chemistry tests run the real engine and compare molecules, not SMILES text; The `TestAccuracy` classes check 3,000 PubChem and 1,128 ESOL names (about 20 s) and name 500 PubChem molecules (about 45 s). The rate limiter is reset before every test.
- **Frontend**: 80%+ coverage enforced by `pnpm test:coverage` (thresholds in `vitest.config.mts`). Tests cover all form components, ResultCard, tabs, API client, and main page. Uses @testing-library/react and jsdom.
- **Browser**: `frontend/e2e/` tests the two working tabs with Playwright, without mocks. Playwright's version is pinned.
- **ADR 0004** (`ADRs/0004-testing-strategy.md`) documents the full testing strategy.

## Architecture

### Backend (FastAPI)
- **Entry point**: `backend/app/main.py`
- **Routers**: `backend/app/routers/convert.py` - Three conversion endpoints
- **Services**: `backend/app/services/` - Business logic (naming.py, ocsr.py). They return a response model or raise a `ConversionError` (errors.py), which carries the HTTP status, code and message
- **Engines**: `engine.py` starts, times and restarts a child process, and `worker.py` is the other side. There are two: `opsin_worker.py` reads names with OPSIN (Java, through JPype) and RDKit (`structures.py`); `naming_worker.py` writes names with Orthonym and Openclatura. Each has its own version of OPSIN, so they cannot be merged. Do not import RDKit in the web server: it can hang on large molecules. See ADR 0005
- **Everyday names**: `synonyms.py` looks them up in `app/data/synonyms.tsv.gz`. Do not edit that file: `scripts/build_synonyms.py` builds it from ChEBI, and `scripts/preferred_names.tsv` (names) and `scripts/corrected_structures.tsv` (entries) hold corrections. `opsin_worker.py` decides between OPSIN and the table. See ADR 0006
- **Structure to name**: never show a name that `opsin_worker.py` has not read back as the same molecule. `identity.py` says what "the same" means, and `naming.py` decides which name comes first. See ADR 0007
- **Names**: before OPSIN, fix only the spacing. Changing the case makes OPSIN return wrong molecules
- **Schemas**: `backend/app/models/schemas.py` - Pydantic request/response models
- **Config**: `backend/app/core/config.py` - Environment-based settings via pydantic-settings
- **Middleware**: Correlation ID tracking via structlog context vars
- **Image validation**: Magic bytes check for PNG/JPEG; configurable upload size limit (`settings.max_upload_size`, default 10MB)
- **CORS**: Configured via `settings.cors_origins` (JSON array from environment)

### Frontend (Next.js)
- **Entry point**: `frontend/app/page.tsx` - Main tabbed interface
- **Forms**: `frontend/components/forms/` - One form per conversion type (React Hook Form + Zod validation)
- **Results**: `frontend/components/results/` - `ResultCard` (copy/download), `StructureResult` (drawing, warnings, InChIKey, link to ChEBI) and `NameResult` (name and drawing)
- **UI Components**: `frontend/components/ui/` - shadcn/ui base components (Tailwind Merge, CVA, Lucide React icons)
- **API Client**: `frontend/lib/api.ts` - API client with `ApiError` class
- **Path alias**: `@/*` maps to project root
- **Test setup**: `frontend/tests/setup.ts` - Testing Library configuration

### API Endpoints
- `POST /api/name-to-structure` - Chemical name → SMILES, InChIKey, SVG drawing and warnings. 422 if the name has no result or several, 503 if the engine is down
- `POST /api/structure-to-name` - SMILES → systematic name that was read back, with InChIKey and drawing. 422 if there is none, 503 if an engine is down
- `POST /api/image-to-structure` - Image → structure (501 for now)
- `GET /health` - Health check

Image uploads are limited to 10 requests a minute per client. The global 60-a-minute default is configured but not enforced.

### Error Response Format
The conversion endpoints wrap errors in `detail`:
```json
{
  "detail": {
    "error_code": "NOT_IMPLEMENTED",
    "message": "Human-readable description",
    "details": null,
    "correlation_id": "uuid"
  }
}
```
Unhandled exceptions return the same fields without the `detail` wrapper. Validation errors (422) use FastAPI's format without the repeated input, and 429 responses use slowapi's. `frontend/lib/api.ts` handles all of them except the 429, which shows a generic message.

## Code Quality Standards

- **Backend**: 80%+ test coverage, strict mypy type checking (with Pydantic plugin), ruff linting
- **Frontend**: ESLint flat config (next/core-web-vitals + TypeScript + JSX a11y), Prettier formatting, strict TypeScript
- **Pre-commit hooks**: Configured in the root `.pre-commit-config.yaml`; install with `uv tool install pre-commit`, then `pre-commit install`
- **Lockfiles**: `backend/uv.lock` and `frontend/pnpm-lock.yaml`. After changing `pyproject.toml`, run `uv lock`, or CI and the Docker build will fail

## Security

- **SECURITY.md**: Vulnerability reporting procedures and security measures
- **`.github/workflows/security.yml`**: Runs the scans below on every pull request, on pushes to `master` and `claude/**`, and weekly. Findings fail the run
- **Bandit**: SAST scanning for Python code
- **detect-secrets**: Pre-commit hook with `.secrets.baseline`
- **Dependency auditing**: `pip-audit` (Python) and `pnpm audit` (Node.js)
- **Trivy**: Scans both images for high and critical flaws that have a fix
- **Docker**: Both production images run as a non-root user, without pip, npm or yarn
- **Dependabot**: Weekly updates for uv, npm, Docker, and GitHub Actions (`.github/dependabot.yml`)

## Key Configuration Files

- `chemvision/Makefile` - Development commands
- `chemvision/ADRs/` - Architecture Decision Records (0001–0007)
- `chemvision/ops/docker-compose.yml` - Local development setup
- `.github/workflows/ci.yml` - CI pipeline definition
- `.github/workflows/security.yml` - Security scans
- `.github/CI.md` - Detailed CI workflow documentation
- `.github/CODEOWNERS` - Code ownership rules
- `chemvision/commitlint.config.js` - Conventional commits enforcement
- `chemvision/CONTRIBUTING.md` - Contribution guidelines
- `chemvision/SECURITY.md` - Security policy
- `chemvision/CI-CHECKLIST.md` - CI verification checklist
- `chemvision/.editorconfig` - Editor configuration
- `chemvision/docs/ROADMAP.md` - Goal, sessions and what was dropped
- `chemvision/docs/QA_BUG_REPORT.md` - Bug list from February 2026, with what is fixed
- `chemvision/docs/GAP_ANALYSIS.md` - Historical report; partly out of date
