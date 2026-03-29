from pydantic import BaseModel, Field, field_validator

from schemas.enums import ConfidenceLevel


class SourceSnippet(BaseModel):
    """A single source chunk returned alongside a query answer."""

    title: str = Field(
        ...,
        description="Title of the source book.",
    )
    chapter: str | None = Field(
        default=None,
        description="Chapter or section title.",
    )
    page: int | None = Field(
        default=None,
        description="Source page number.",
    )
    text_preview: str = Field(
        ...,
        description="Short preview of the source passage.",
    )


class QueryRequest(BaseModel):
    """Inbound request for a text query against the knowledge base."""

    model_config = {"str_strip_whitespace": True}

    query: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Natural language astrology question.",
        examples=["What does Saturn in the 7th house indicate for marriage?"],
    )
    tradition: str | None = Field(
        default=None,
        description="Astrology tradition filter (e.g. 'vedic', 'western').",
    )

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, v: str) -> str:
        """Reject whitespace-only input that survives stripping."""
        if not v.strip():
            raise ValueError("Query must not be empty or whitespace-only.")
        return v


class QueryResponse(BaseModel):
    """Outbound response for a text query."""

    answer: str = Field(
        ...,
        description="Generated answer grounded in source excerpts.",
    )
    sources: list[SourceSnippet] = Field(
        default_factory=list,
        description="Source excerpts used to generate the answer.",
    )
    confidence: ConfidenceLevel = Field(
        ...,
        description="Confidence level of the answer.",
    )
