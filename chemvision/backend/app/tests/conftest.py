"""Pytest configuration and fixtures."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.rate_limit import limiter
from app.main import app
from app.services import naming


@pytest.fixture(autouse=True)
def reset_rate_limiter() -> None:
    """Give each test a full request quota; the limiter's counts live as long as the process."""
    limiter.reset()


@pytest.fixture(scope="session", autouse=True)
def stop_engines() -> Iterator[None]:
    """End the child processes after the last test. The first test to need one starts it."""
    yield
    naming.reader.stop()
    naming.namer.stop()


@pytest.fixture
def client() -> TestClient:
    """Create a test client for the FastAPI app."""
    return TestClient(app)
