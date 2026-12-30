"""Pydantic models for request/response validation."""

from typing import Any, Literal

from pydantic import BaseModel, Field


# Health
class HealthResponse(BaseModel):
    """Health check response."""

    status: Literal["ok"] = Field(description="Health status")


# Errors
class ErrorResponse(BaseModel):
    """Standard error response."""

    error_code: str = Field(description="Machine-readable error code")
    message: str = Field(description="Human-readable error message")
    details: dict[str, Any] | None = Field(default=None, description="Additional error details")
    correlation_id: str = Field(description="Request correlation ID for tracking")


class ErrorBody(BaseModel):
    """How the conversion endpoints send an error."""

    detail: ErrorResponse


class InvalidRequestItem(BaseModel):
    """One thing that is wrong with a request."""

    type: str
    loc: list[str | int] = Field(description="Where the problem is, such as body and name")
    msg: str


class InvalidRequestBody(BaseModel):
    """Response to a request that does not fit the schema."""

    detail: list[InvalidRequestItem]


# Name to Structure
class NameToStructureRequest(BaseModel):
    """Request to convert IUPAC name to SMILES."""

    name: str = Field(
        description="Chemical name",
        min_length=1,
        max_length=5000,  # Structure to Name gives names of up to about 2,000 characters
        examples=["isopentane", "3,4-dimethylhexane"],
    )


class SynonymMatch(BaseModel):
    """The database entry that a name was matched to."""

    id: str = Field(description="Identifier of the entry", examples=["CHEBI:15365"])
    name: str = Field(description="Main name of the entry", examples=["acetylsalicylic acid"])
    url: str = Field(description="Web page of the entry")


class StructureResponse(BaseModel):
    """Response containing a molecular structure."""

    smiles: str = Field(description="Canonical SMILES notation of the molecule")
    inchikey: str | None = Field(
        description="InChIKey, or null if InChI cannot describe the molecule"
    )
    svg: str = Field(description="Drawing of the molecule, as an SVG document")
    warnings: list[str] = Field(
        default_factory=list, description="Reasons to check the result with extra care"
    )
    source: Literal["ml", "tool", "synonym"] = Field(
        description="How it was found: a trained model (ml), a rule-based program (tool), "
        "or a list of everyday and trade names (synonym)"
    )
    synonym: SynonymMatch | None = Field(
        default=None, description="The matched entry, if the source is synonym"
    )


# Structure to Name
class StructureToNameRequest(BaseModel):
    """Request to convert SMILES to a systematic name."""

    smiles: str = Field(
        description="SMILES notation",
        min_length=1,
        max_length=1000,
        examples=["CC(C)CC", "CCCCCC"],
    )


class NameResponse(BaseModel):
    """Response containing a name that was read back as the same molecule."""

    name: str = Field(description="Systematic name. OPSIN reads it as exactly this molecule")
    source: Literal["ml", "tool"] = Field(
        description="How it was found: a trained model (ml) or a rule-based program (tool)"
    )
    smiles: str = Field(description="Canonical SMILES notation of the molecule")
    inchikey: str | None = Field(
        description="InChIKey, or null if InChI cannot describe the molecule"
    )
    svg: str = Field(description="Drawing of the molecule, as an SVG document")
