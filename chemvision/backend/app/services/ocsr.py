"""Optical chemical structure recognition (OCSR): reading a molecule from an image."""

from app.models.schemas import StructureResponse
from app.services.errors import NotAvailableYetError


def image_to_structure(image_bytes: bytes) -> StructureResponse:
    """Convert an image to a structure. Planned for session 5 of docs/ROADMAP.md."""
    raise NotAvailableYetError("Image to structure is not available yet.")
