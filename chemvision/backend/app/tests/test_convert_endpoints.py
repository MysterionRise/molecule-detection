"""Tests for conversion endpoints."""

import asyncio
import threading
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from rdkit import Chem

from app.main import app
from app.services import naming
from app.services.engine import Engine
from app.services.errors import EngineUnavailableError


class TestNameToStructure:
    """Tests for name-to-structure endpoint."""

    def test_returns_structure_and_drawing(self, client: TestClient) -> None:
        """Test a systematic name."""
        response = client.post("/api/name-to-structure", json={"name": "2-methylbutane"})

        assert response.status_code == 200
        data = response.json()
        assert data["svg"].count("<svg") == 1
        del data["svg"]
        assert data == {
            "smiles": "CCC(C)C",
            "inchikey": "QWTDNUCVQCZILF-UHFFFAOYSA-N",
            "warnings": [],
            "source": "tool",
            "synonym": None,
        }

    def test_everyday_name_says_where_it_was_found(self, client: TestClient) -> None:
        """Test a name that only the synonym table knows."""
        response = client.post("/api/name-to-structure", json={"name": "Aspirin"})

        assert response.status_code == 200
        data = response.json()
        assert data["source"] == "synonym"
        assert data["synonym"] == {
            "id": "CHEBI:15365",
            "name": "acetylsalicylic acid",
            "url": "https://www.ebi.ac.uk/chebi/CHEBI:15365",
        }

    def test_warnings_are_passed_on(self, client: TestClient) -> None:
        """Test a name that fits several molecules."""
        response = client.post("/api/name-to-structure", json={"name": "chlorobutane"})

        assert response.status_code == 200
        assert "more than one molecule" in response.json()["warnings"][0]

    @pytest.mark.parametrize(
        ("name", "error_code"),
        [
            ("some-unknown-molecule", "NAME_NOT_RECOGNIZED"),
            ("   ", "NAME_NOT_RECOGNIZED"),
            ("vitamin D", "NAME_AMBIGUOUS"),
            ("dimethylchloranuide", "INVALID_STRUCTURE"),
            ("kiliane", "STRUCTURE_TOO_LARGE"),
        ],
    )
    def test_names_without_a_result_return_422(
        self, client: TestClient, name: str, error_code: str
    ) -> None:
        """Test that a problem with the name is reported as one, with the reason."""
        response = client.post("/api/name-to-structure", json={"name": name})

        assert response.status_code == 422
        error = response.json()["detail"]
        assert error["error_code"] == error_code
        assert error["message"]
        assert error["correlation_id"] == response.headers["X-Correlation-ID"]

    def test_broken_engine_returns_503(self, client: TestClient) -> None:
        """Test that a problem on our side is not blamed on the name."""
        with patch.object(naming.reader, "ask", side_effect=EngineUnavailableError()):
            response = client.post("/api/name-to-structure", json={"name": "ethanol"})

        assert response.status_code == 503
        assert response.json()["detail"]["error_code"] == "ENGINE_UNAVAILABLE"

    async def test_parallel_requests_get_their_own_answers(self) -> None:
        """Test 16 requests at a time, with a different molecule in each."""
        stems = ["pent", "hex", "hept", "oct", "non", "dec", "undec", "dodec"]
        endings = {"ane": "", "an-1-ol": "O", "an-1-amine": "N", "ane-1-thiol": "S"}
        expected = {
            stem + ending: "C" * carbons + atom
            for carbons, stem in enumerate(stems, start=5)
            for ending, atom in endings.items()
        }

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            limit = asyncio.Semaphore(16)

            async def convert(name: str) -> str:
                async with limit:
                    response = await client.post("/api/name-to-structure", json={"name": name})
                return str(response.json()["smiles"])

            for _ in range(3):
                answers = await asyncio.gather(*map(convert, expected))
                assert dict(zip(expected, answers, strict=True)) == {
                    name: Chem.MolToSmiles(Chem.MolFromSmiles(smiles))
                    for name, smiles in expected.items()
                }

    async def test_slow_name_does_not_block_other_requests(self) -> None:
        """Test that the server still answers while a name is being read."""
        started = threading.Event()
        finish = threading.Event()

        def wait(name: str) -> None:
            started.set()
            finish.wait(timeout=10)
            raise EngineUnavailableError()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch.object(naming.reader, "ask", side_effect=wait):
                slow = asyncio.create_task(
                    client.post("/api/name-to-structure", json={"name": "slow"})
                )
                await asyncio.to_thread(started.wait, 10)
                health = await client.get("/health")
                still_running = not slow.done()
                finish.set()
                assert (await slow).status_code == 503

        assert health.status_code == 200
        assert still_running

    def test_validation_empty_name(self, client: TestClient) -> None:
        """Test that empty name fails validation."""
        response = client.post(
            "/api/name-to-structure",
            json={"name": ""},
        )

        assert response.status_code == 422  # Validation error


class TestStructureToName:
    """Tests for structure-to-name endpoint."""

    def test_returns_verified_name_and_drawing(self, client: TestClient) -> None:
        """Test a normal conversion."""
        response = client.post("/api/structure-to-name", json={"smiles": "CCC(C)C(C)CC"})

        assert response.status_code == 200
        result = response.json()
        assert "<svg" in result.pop("svg")
        assert result == {
            "name": "3,4-dimethylhexane",
            "source": "tool",
            "smiles": "CCC(C)C(C)CC",
            "inchikey": "RNTWWGNZUXGTAX-UHFFFAOYSA-N",
        }

    def test_long_name_fits_into_the_other_endpoint(self, client: TestClient) -> None:
        """Test with a chain of 40 amino acids."""
        smiles = "N" + "[C@@H](C)C(=O)N" * 40 + "C"
        there = client.post("/api/structure-to-name", json={"smiles": smiles}).json()
        assert len(there["name"]) > 1000

        back = client.post("/api/name-to-structure", json={"name": there["name"]}).json()
        assert back["smiles"] == there["smiles"]

    @pytest.mark.parametrize(
        ("smiles", "error_code"),
        [
            ("aspirin", "INVALID_SMILES"),
            ("   ", "INVALID_SMILES"),
            ("C" * 501, "STRUCTURE_TOO_LARGE"),
            ("*CC", "NO_VERIFIED_NAME"),
        ],
    )
    def test_structures_without_a_result_return_422(
        self, client: TestClient, smiles: str, error_code: str
    ) -> None:
        """Test that a problem with the structure is reported as one, with the reason."""
        response = client.post("/api/structure-to-name", json={"smiles": smiles})

        assert response.status_code == 422
        error = response.json()["detail"]
        assert error["error_code"] == error_code
        assert error["message"]

    @pytest.mark.parametrize("engine", [naming.reader, naming.namer], ids=["reader", "namer"])
    def test_broken_engine_returns_503(self, client: TestClient, engine: Engine) -> None:
        """Test that a problem on our side is not blamed on the structure."""
        with patch.object(engine, "ask", side_effect=EngineUnavailableError()):
            response = client.post("/api/structure-to-name", json={"smiles": "CCO"})

        assert response.status_code == 503
        assert response.json()["detail"]["error_code"] == "ENGINE_UNAVAILABLE"

    def test_validation_empty_smiles(self, client: TestClient) -> None:
        """Test that empty SMILES fails validation."""
        response = client.post(
            "/api/structure-to-name",
            json={"smiles": ""},
        )

        assert response.status_code == 422


class TestImageToStructure:
    """Tests for image-to-structure endpoint."""

    def test_returns_501_not_implemented(self, client: TestClient) -> None:
        """Test that image-to-structure returns 501."""
        # Create a minimal PNG file (1x1 transparent pixel)
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
            b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )

        response = client.post(
            "/api/image-to-structure",
            files={"image": ("test.png", png_bytes, "image/png")},
        )

        assert response.status_code == 501
        data = response.json()
        assert "detail" in data
        error = data["detail"]
        assert error["error_code"] == "NOT_IMPLEMENTED"
        assert "correlation_id" in error

    def test_invalid_image_type(self, client: TestClient) -> None:
        """Test that invalid image types are rejected."""
        response = client.post(
            "/api/image-to-structure",
            files={"image": ("test.txt", b"not an image", "text/plain")},
        )

        assert response.status_code == 400
        data = response.json()
        assert "detail" in data
        error = data["detail"]
        assert error["error_code"] == "INVALID_IMAGE_TYPE"

    def test_file_too_large_returns_413(self, client: TestClient) -> None:
        """Test that files exceeding max upload size return 413."""
        # Create a PNG that exceeds 10MB (the default max_upload_size)
        png_header = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        )
        oversized_bytes = png_header + b"\x00" * (10 * 1024 * 1024 + 1)

        response = client.post(
            "/api/image-to-structure",
            files={"image": ("big.png", oversized_bytes, "image/png")},
        )

        assert response.status_code == 413
        data = response.json()
        assert "detail" in data
        error = data["detail"]
        assert error["error_code"] == "FILE_TOO_LARGE"

    def test_spoofed_content_type_returns_400(self, client: TestClient) -> None:
        """Test that files with spoofed content-type (wrong magic bytes) are rejected."""
        # Send a text file claiming to be image/png
        response = client.post(
            "/api/image-to-structure",
            files={"image": ("fake.png", b"this is not a real image", "image/png")},
        )

        assert response.status_code == 400
        data = response.json()
        assert "detail" in data
        error = data["detail"]
        assert error["error_code"] == "INVALID_IMAGE_DATA"

    def test_valid_jpeg_magic_bytes(self, client: TestClient) -> None:
        """Test that valid JPEG magic bytes are accepted."""
        # Minimal JPEG-like bytes (will still get 501 since OCSR is not implemented)
        jpeg_bytes = b"\xff\xd8\xff\xe0" + b"\x00" * 100

        response = client.post(
            "/api/image-to-structure",
            files={"image": ("test.jpg", jpeg_bytes, "image/jpeg")},
        )

        # Should pass validation and hit 501 (not implemented)
        assert response.status_code == 501


class TestCorrelationId:
    """Tests for correlation ID handling."""

    def test_correlation_id_in_response_headers(self, client: TestClient) -> None:
        """Test that correlation ID is returned in response headers."""
        response = client.get("/health")

        assert "X-Correlation-ID" in response.headers
        assert len(response.headers["X-Correlation-ID"]) > 0

    def test_correlation_id_persists_from_request(self, client: TestClient) -> None:
        """Test that correlation ID from request is preserved."""
        test_id = "test-correlation-id-12345"

        response = client.get(
            "/health",
            headers={"X-Correlation-ID": test_id},
        )

        assert response.headers["X-Correlation-ID"] == test_id
