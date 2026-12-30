"""Conversion endpoints for molecular structure and naming."""

import uuid
from collections.abc import Callable
from typing import Any, TypeVar

import structlog
from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.rate_limit import limiter
from app.models.schemas import (
    ErrorBody,
    ErrorResponse,
    InvalidRequestBody,
    NameResponse,
    NameToStructureRequest,
    StructureResponse,
    StructureToNameRequest,
)
from app.services import naming, ocsr
from app.services.errors import ConversionError

logger = structlog.get_logger()
router = APIRouter()

T = TypeVar("T")

# Image magic bytes
_PNG_MAGIC = b"\x89PNG"
_JPEG_MAGIC = b"\xff\xd8"


def _get_correlation_id() -> str:
    """Get current correlation ID from context."""
    ctx_vars = structlog.contextvars.get_contextvars()
    correlation_id = ctx_vars.get("correlation_id")
    return str(correlation_id) if correlation_id is not None else str(uuid.uuid4())


async def _handle_conversion(
    operation: str,
    convert_fn: Callable[[], T],
    log_context: dict[str, str],
) -> T:
    """Run a conversion in a worker thread, and turn what goes wrong into an HTTP error.

    Args:
        operation: Operation name for the logs and error messages.
        convert_fn: Callable that performs the conversion. It may block.
        log_context: Additional context for structured logging.
    """
    try:
        result = await run_in_threadpool(convert_fn)
    except ConversionError as e:
        logger.warning(f"{operation}_no_result", **log_context, error_code=e.error_code)
        raise _http_error(e.status_code, e.error_code, e.message, e.details) from e
    except Exception as e:
        logger.error(f"{operation}_error", **log_context, error=str(e))
        raise _http_error(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "CONVERSION_ERROR",
            f"Failed to perform {operation}",
        ) from e

    logger.info(f"{operation}_success", **log_context)
    return result


def _http_error(
    status_code: int, error_code: str, message: str, details: dict[str, Any] | None = None
) -> HTTPException:
    """Create an error in our standard format."""
    error = ErrorResponse(
        error_code=error_code,
        message=message,
        details=details,
        correlation_id=_get_correlation_id(),
    )
    return HTTPException(status_code=status_code, detail=error.model_dump())


def _validate_image_magic_bytes(image_bytes: bytes) -> None:
    """Validate that image bytes match expected magic bytes for PNG or JPEG."""
    if not (image_bytes[:4] == _PNG_MAGIC or image_bytes[:2] == _JPEG_MAGIC):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": "INVALID_IMAGE_DATA",
                "message": "File content does not match a valid PNG or JPEG image",
                "correlation_id": _get_correlation_id(),
            },
        )


@router.post(
    "/name-to-structure",
    response_model=StructureResponse,
    responses={
        422: {
            "model": ErrorBody | InvalidRequestBody,
            "description": "The name has no result, or the request is not valid",
        },
        503: {"model": ErrorBody, "description": "The name reader is not available"},
    },
)
async def name_to_structure(request: NameToStructureRequest) -> StructureResponse:
    """
    Convert a chemical name to a structure.

    Works for systematic (IUPAC) names and some everyday ones. OPSIN reads the name; RDKit checks the
    result and draws it. A name can be read wrongly without a warning, so compare the drawing with
    the molecule you meant.
    """
    logger.info("name_to_structure_request", name=request.name)

    return await _handle_conversion(
        operation="name_to_structure",
        convert_fn=lambda: naming.name_to_structure(request.name),
        log_context={"name": request.name},
    )


@router.post(
    "/structure-to-name",
    response_model=NameResponse,
    responses={
        422: {
            "model": ErrorBody | InvalidRequestBody,
            "description": "The structure has no result, or the request is not valid",
        },
        503: {"model": ErrorBody, "description": "The naming programs are not available"},
    },
)
async def structure_to_name(request: StructureToNameRequest) -> NameResponse:
    """
    Convert SMILES notation to a systematic name.

    The answer is a name that OPSIN reads back as exactly the same molecule. It is not always the
    preferred IUPAC name. Without such a name, the endpoint returns 422.
    """
    logger.info("structure_to_name_request", smiles=request.smiles)

    return await _handle_conversion(
        operation="structure_to_name",
        convert_fn=lambda: naming.structure_to_name(request.smiles),
        log_context={"smiles": request.smiles},
    )


@router.post(
    "/image-to-structure",
    response_model=StructureResponse,
    responses={
        422: {"model": InvalidRequestBody, "description": "The request is not valid"},
        501: {"model": ErrorBody, "description": "Not available yet"},
    },
)
@limiter.limit("10/minute")
async def image_to_structure(request: Request, image: UploadFile = File(...)) -> StructureResponse:
    """
    Read a molecule from an image (OCSR).

    Checks the upload, but the conversion is not available yet: valid images return 501.
    """
    logger.info(
        "image_to_structure_request", filename=image.filename, content_type=image.content_type
    )

    # Validate content type
    if image.content_type not in ["image/png", "image/jpeg"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": "INVALID_IMAGE_TYPE",
                "message": "Only PNG and JPEG images are supported",
                "correlation_id": _get_correlation_id(),
            },
        )

    # Enforce upload size limit via chunked read to prevent memory exhaustion
    chunks: list[bytes] = []
    total_size = 0
    while True:
        chunk = await image.read(64 * 1024)  # 64KB chunks
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > settings.max_upload_size:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail={
                    "error_code": "FILE_TOO_LARGE",
                    "message": f"Image exceeds maximum upload size of {settings.max_upload_size} bytes",
                    "correlation_id": _get_correlation_id(),
                },
            )
        chunks.append(chunk)
    image_bytes = b"".join(chunks)

    # Validate magic bytes match actual image format
    _validate_image_magic_bytes(image_bytes)

    return await _handle_conversion(
        operation="image_to_structure",
        convert_fn=lambda: ocsr.image_to_structure(image_bytes),
        log_context={"filename": image.filename or "unknown"},
    )
