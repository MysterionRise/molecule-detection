"""Tests for the OCSR service."""

import pytest

from app.services.errors import NotAvailableYetError
from app.services.ocsr import image_to_structure


def test_not_available_yet() -> None:
    with pytest.raises(NotAvailableYetError):
        image_to_structure(b"\x89PNG")
