"""Tests for health check endpoint."""

import threading
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.services import naming


def test_health_check(client: TestClient) -> None:
    """Test that health endpoint returns 200 OK."""
    response = client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


def test_server_starts_and_stops_the_name_engine() -> None:
    """The engine starts with the server, so that the first name is not slow."""
    warmed_up = threading.Event()
    with (
        patch.object(naming.engine, "warm_up", side_effect=warmed_up.set),
        patch.object(naming.engine, "stop") as stop,
    ):
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
            assert warmed_up.wait(timeout=5)
            stop.assert_not_called()
        stop.assert_called_once()
