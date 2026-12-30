# ADR 0003: Backend API Design and Error Handling

**Date**: 2025-01-15

**Status**: Accepted. Updated 2026-12-24 with the drawing, InChIKey and warnings, and the codes for names without a result, 2026-12-25 with everyday names, and 2026-12-30 with structure to name

## Context

The backend API needs to support three conversion operations with clear contracts, error handling, and future extensibility. We need a consistent approach to:
- Request/response formats
- Error messages
- Logging and observability
- Validation

## Decision

### API Endpoints

```
POST /api/name-to-structure
Request:  { "name": string }
Response: { "smiles": string, "inchikey": string|null, "svg": string, "warnings": string[], "source": "ml"|"tool"|"synonym",
            "synonym": { "id": string, "name": string, "url": string }|null }

POST /api/structure-to-name
Request:  { "smiles": string }
Response: { "name": string, "source": "ml"|"tool", "smiles": string, "inchikey": string|null, "svg": string }

POST /api/image-to-structure
Request:  multipart/form-data with "image" field
Response: { "smiles": string, "inchikey": string|null, "svg": string, "warnings": string[], "source": "ml"|"tool"|"synonym",
            "synonym": null }

GET /health
Response: { "status": "ok" }
```

### Error Format

All errors follow a standard shape:

```json
{
  "error_code": "NOT_IMPLEMENTED",
  "message": "Human-readable description",
  "details": { /* optional context */ },
  "correlation_id": "uuid-v4"
}
```

**Error Codes**:
- `NOT_IMPLEMENTED`: Not available yet (HTTP 501)
- `NAME_NOT_RECOGNIZED`, `NAME_AMBIGUOUS`, `INVALID_STRUCTURE`, `STRUCTURE_TOO_LARGE`, `NAME_TOO_COMPLEX`: This name has no result (HTTP 422)
- `INVALID_SMILES`, `NO_VERIFIED_NAME`, `STRUCTURE_TOO_COMPLEX`: This structure has no result (HTTP 422)
- `ENGINE_UNAVAILABLE`: The engine does not work (HTTP 503)
- `INVALID_IMAGE_TYPE`: Wrong file format (HTTP 400)
- `CONVERSION_ERROR`: Processing failed (HTTP 500)
- `VALIDATION_ERROR`: Invalid input (HTTP 422)
- `INTERNAL_ERROR`: Unexpected error (HTTP 500)

### Correlation IDs

Every request gets a correlation ID (UUID v4):
- Generated server-side if not provided
- Returned in `X-Correlation-ID` header
- Included in error responses
- Logged with all events for tracing

### Structured Logging

Use `structlog` for JSON logging:
```python
logger.info("name_to_structure_request", name=name, correlation_id=id)
logger.error("conversion_failed", error=str(e), correlation_id=id)
```

### Validation

Pydantic v2 models for all requests/responses:
- Automatic OpenAPI schema generation
- Type coercion and validation
- Clear error messages for invalid input

## Alternatives Considered

**GraphQL**: Overkill for simple CRUD-like operations

**gRPC**: Better for service-to-service, not web browser

**REST without standards**: Harder to maintain, inconsistent errors

**Custom error codes per endpoint**: More complex, harder to document

## Consequences

**Positive**:
- Predictable error handling for frontend
- Easy debugging with correlation IDs
- Automatic API documentation via OpenAPI
- Type safety with Pydantic
- Future-proof with `source` field

**Negative**:
- Slightly more verbose responses
- Need to thread correlation IDs through code

**Mitigations**:
- Middleware handles correlation ID injection
- Standard error response model reused everywhere
- Clear examples in documentation
