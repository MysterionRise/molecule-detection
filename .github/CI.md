# Continuous integration

Two workflows run on GitHub Actions: on every push to `master`, `main`, `develop` and `claude/**`, on pull requests to the first three, and by hand from the Actions tab. Packages come from the lockfiles, so a run rarely breaks without a change in this repository. What can still move is the base images, the runner, the actions' own releases and the list of known vulnerabilities. Two Java programs that write names come from GitHub releases, with a checksum; if GitHub does not deliver them, re-run the job.

## CI (`workflows/ci.yml`)

| Job | What it checks |
|---|---|
| Backend Tests | `ruff` lint and format, `mypy` in strict mode, `pytest` with at least 80% coverage, on Python 3.11 |
| Frontend Tests | ESLint, Vitest with at least 80% coverage, production build with type checking, on Node 24 |
| Browser Tests | Playwright against the real backend and the production build of the frontend, in Chromium on a desktop and a phone screen. A failed run keeps its report for 7 days |
| Docker Build | Builds both production images, requests a page from each, converts a name and a structure, and waits until Docker reports them healthy. Then runs `make dev` and does the same on ports 3000 and 8000, without the health check |

## Security Scans (`workflows/security.yml`)

Also runs every Monday.

| Job | What it checks |
|---|---|
| Python Security Scan | Bandit on the backend code, `pip-audit` on `uv.lock` |
| Node.js Security Scan | `pnpm audit` on `pnpm-lock.yaml`, high and critical only |
| Container Security Scan | Trivy on both production images, high and critical flaws that already have a fix |

Any finding fails the run. A failure without a code change usually means that a new vulnerability was published:

- **Python or Node.js:** update the package with `uv lock --upgrade-package NAME` or `pnpm update NAME`.
- **Container:** re-run the job first, because the base image may have been fixed since. If that does not help, the package comes from the `FROM` image in the Dockerfile.

Trivy is pinned by digest, because its release tags were hijacked in March 2026 ([advisory](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23)). Dependabot does not update that line, so raise it by hand now and then.

## Dependabot (`dependabot.yml`)

Opens weekly pull requests for Python, Node.js, Docker images and GitHub Actions, with minor and patch updates of packages grouped. It leaves new Node majors and new Python versions to us, because `ci.yml` and the Dockerfiles have to move together. It starts once the file is on `master`.

## Running the checks locally

```bash
cd chemvision
./ci-check.sh
```

It runs the same commands as the CI workflow, except for starting the containers. If Docker is not running, it says so and skips the image builds.
