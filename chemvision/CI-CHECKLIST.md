# CI pre-push checklist

```bash
./ci-check.sh
```

This runs everything below except `make dev`. If Docker is not running, it skips the image builds and tells you.

## Backend (in `backend/`)

- [ ] `uv sync --locked --extra dev` succeeds. If not, run `uv lock` and commit `uv.lock`
- [ ] `uv run ruff check .`
- [ ] `uv run ruff format --check .`. To fix, run `uv run ruff format .`
- [ ] `uv run mypy app`
- [ ] `uv run pytest`, with at least 80% coverage

## Frontend (in `frontend/`)

- [ ] `pnpm install --frozen-lockfile` succeeds. If not, run `pnpm install` and commit `pnpm-lock.yaml`
- [ ] `pnpm lint`, warnings are ok
- [ ] `pnpm test:coverage`, with at least 80% coverage
- [ ] `pnpm build`
- [ ] `pnpm test:e2e`. The first time, run `pnpm exec playwright install --only-shell chromium`

## Docker

- [ ] `docker build backend` and `docker build frontend`
- [ ] `make dev` serves <http://localhost:3000> and <http://localhost:8000/health>

## After the push

Both workflows start when you open a pull request, or push to `master` or a `claude/` branch. Check them on the [Actions tab](https://github.com/MysterionRise/molecule-detection/actions). They take about four minutes. [CI.md](../.github/CI.md) describes each job.
