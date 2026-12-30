#!/bin/bash

# ChemVision Test Runner Script
# Runs all tests for backend and frontend

set -e  # Exit on error

cd "$(dirname "$0")"

echo "======================================"
echo "ChemVision Test Suite"
echo "======================================"
echo ""

# Color codes
GREEN='\033[0;32m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Backend Tests
echo -e "${BLUE}Running Backend Tests...${NC}"
echo "--------------------------------------"
cd backend

echo "→ Installing backend dependencies..."
uv sync --quiet --locked --extra dev
uv run --no-sync orthonym --fetch-jars

echo "→ Running ruff (lint)..."
uv run --no-sync ruff check .

echo "→ Running ruff (format check)..."
uv run --no-sync ruff format --check .

echo "→ Running mypy (type check)..."
uv run --no-sync mypy app

echo "→ Running pytest with coverage..."
uv run --no-sync pytest

echo -e "${GREEN}✓ Backend tests passed!${NC}"
echo ""

# Frontend Tests
cd ../frontend
echo -e "${BLUE}Running Frontend Tests...${NC}"
echo "--------------------------------------"

echo "→ Installing frontend dependencies..."
pnpm install --frozen-lockfile --silent

echo "→ Running ESLint..."
pnpm lint

echo "→ Running vitest..."
pnpm test:coverage

echo "→ Building production bundle..."
pnpm build

echo -e "${GREEN}✓ Frontend tests passed!${NC}"
echo ""

# Summary
echo "======================================"
echo -e "${GREEN}✓ All tests passed successfully!${NC}"
echo "======================================"
echo ""
echo "Coverage reports:"
echo "  Backend:  backend/htmlcov/index.html"
echo "  Frontend: frontend/coverage/index.html"
echo ""
