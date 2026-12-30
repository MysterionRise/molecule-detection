"""Tests for health check endpoint."""

import threading
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import naming
from app.services.engine import Engine


def test_health_check(client: TestClient) -> None:
    """Test that health endpoint returns 200 OK."""
    response = client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


@pytest.mark.parametrize("engine", [naming.reader, naming.namer], ids=["reader", "namer"])
def test_server_starts_and_stops_the_engines(engine: Engine) -> None:
    """They start with the server, so that the first conversion is not slow."""
    warmed_up = threading.Event()
    with (
        patch.object(engine, "warm_up", side_effect=warmed_up.set),
        patch.object(engine, "stop") as stop,
    ):
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
            assert warmed_up.wait(timeout=5)
            stop.assert_not_called()
        stop.assert_called_once()
