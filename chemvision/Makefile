.PHONY: help dev test test-e2e fmt lint build clean install

help:
	@echo "ChemVision Development Commands"
	@echo "================================"
	@echo "make dev        - Start development environment with Docker Compose"
	@echo "make test       - Run all tests (backend + frontend)"
	@echo "make test-e2e   - Test the whole app in a browser"
	@echo "make fmt        - Format all code"
	@echo "make lint       - Lint all code"
	@echo "make build      - Build Docker images"
	@echo "make clean      - Clean up containers and build artifacts"
	@echo "make install    - Install dependencies locally"

dev:
	docker compose -f ops/docker-compose.yml up --build --renew-anon-volumes $(ARGS)

test:
	@echo "Running backend tests..."
	cd backend && uv run --locked --extra dev pytest
	@echo "\nRunning frontend tests..."
	cd frontend && pnpm test:coverage

test-e2e:
	cd frontend && pnpm exec playwright install --only-shell chromium
	cd frontend && pnpm test:e2e

fmt:
	@echo "Formatting backend..."
	cd backend && uv run --locked --extra dev ruff format .
	@echo "Formatting frontend..."
	cd frontend && pnpm format

lint:
	@echo "Linting backend..."
	cd backend && uv run --locked --extra dev ruff check . && uv run --locked --extra dev ruff format --check . && uv run --locked --extra dev mypy app
	@echo "Linting frontend..."
	cd frontend && pnpm lint

build:
	docker compose -f ops/docker-compose.yml build

clean:
	docker compose -f ops/docker-compose.yml down -v
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	rm -rf backend/htmlcov backend/.coverage
	rm -rf frontend/.next frontend/out frontend/coverage

install:
	@echo "Installing backend dependencies..."
	cd backend && uv sync --locked --extra dev && uv run --no-sync orthonym --fetch-jars
	@echo "Installing frontend dependencies..."
	cd frontend && pnpm install --frozen-lockfile
