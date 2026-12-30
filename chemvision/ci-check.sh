#!/bin/bash

# Runs the checks from .github/workflows/ci.yml locally. Needs uv, pnpm and,
# for the image builds, a running Docker daemon.

set +e # Keep going after a failure; failures are counted in FAILED

cd "$(dirname "$0")" || exit 1

GREEN='\033[0;32m'
RED='\033[0;31m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

FAILED=0
SKIPPED=0

section() {
    echo "======================================"
    echo "$1"
    echo "======================================"
    echo ""
}

run_check() {
    local name="$1"
    shift
    echo -e "${BLUE}→ $name${NC}"
    if "$@"; then
        echo -e "${GREEN}✓ $name passed${NC}"
    else
        echo -e "${RED}✗ $name failed${NC}"
        FAILED=$((FAILED + 1))
    fi
    echo ""
}

section "Backend"
cd backend || exit 1

run_check "Backend: Install locked dependencies" uv sync --quiet --locked --extra dev
run_check "Backend: Fetch Orthonym's Java programs" uv run --no-sync orthonym --fetch-jars
run_check "Backend: Ruff lint" uv run --no-sync ruff check .
run_check "Backend: Ruff format check" uv run --no-sync ruff format --check .
run_check "Backend: Mypy type check" uv run --no-sync mypy app
run_check "Backend: Pytest with coverage" uv run --no-sync pytest --cov-fail-under=80

section "Frontend"
cd ../frontend || exit 1

run_check "Frontend: Install locked dependencies" pnpm install --frozen-lockfile --silent
run_check "Frontend: ESLint" pnpm lint
run_check "Frontend: Vitest with coverage" pnpm test:coverage
run_check "Frontend: Build" pnpm build
run_check "Frontend: Install Chromium" pnpm exec playwright install --only-shell chromium
run_check "Frontend: Browser tests" env CI=1 pnpm test:e2e

section "Docker"
cd .. || exit 1

if docker info > /dev/null 2>&1; then
    run_check "Docker: Backend build" docker build -t chemvision-backend:test backend
    run_check "Docker: Frontend build" docker build -t chemvision-frontend:test frontend
else
    echo -e "${YELLOW}! Docker is not running, so the image builds were not checked${NC}"
    echo ""
    SKIPPED=2
fi

echo "======================================"
if [ "$FAILED" -gt 0 ]; then
    echo -e "${RED}✗ $FAILED check(s) failed${NC}"
    exit 1
elif [ "$SKIPPED" -gt 0 ]; then
    echo -e "${YELLOW}✓ Everything that ran passed; $SKIPPED Docker check(s) skipped${NC}"
else
    echo -e "${GREEN}✓ All checks passed${NC}"
fi
