from enum import Enum


class ConfidenceLevel(str, Enum):
    """Confidence level assigned to a query response by the RAG pipeline."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NOT_FOUND = "not_found"
