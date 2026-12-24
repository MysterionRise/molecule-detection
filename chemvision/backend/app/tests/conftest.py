"""Pytest configuration and fixtures."""

import pytest
from fastapi.testclient import TestClient

from app.core.rate_limit import limiter
from app.main import app


@pytest.fixture(autouse=True)
def reset_rate_limiter() -> None:
    """Give each test a full request quota; the limiter's counts live as long as the process."""
    limiter.reset()


@pytest.fixture
def client() -> TestClient:
    """Create a test client for the FastAPI app."""
    return TestClient(app)
