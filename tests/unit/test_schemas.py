"""Tests for schemas.query — validates Chunk 1.2 acceptance criteria."""

import pytest
from pydantic import ValidationError

from schemas.enums import ConfidenceLevel
from schemas.query import QueryRequest, QueryResponse, SourceSnippet


# ────────────────────────── ConfidenceLevel ──────────────────────────


class TestConfidenceLevel:
    def test_enum_values(self):
        assert ConfidenceLevel.HIGH == "high"
        assert ConfidenceLevel.MEDIUM == "medium"
        assert ConfidenceLevel.LOW == "low"
        assert ConfidenceLevel.NOT_FOUND == "not_found"

    def test_enum_count(self):
        assert len(ConfidenceLevel) == 4


# ──────────────────────────── QueryRequest ───────────────────────────


class TestQueryRequest:
    def test_valid_query(self):
        req = QueryRequest(query="What does Saturn in the 7th house mean?")
        assert req.query == "What does Saturn in the 7th house mean?"
        assert req.tradition is None

    def test_valid_query_with_tradition(self):
        req = QueryRequest(query="Saturn effects", tradition="vedic")
        assert req.tradition == "vedic"

    def test_rejects_empty_string(self):
        with pytest.raises(ValidationError):
            QueryRequest(query="")

    def test_rejects_whitespace_only(self):
        with pytest.raises(ValidationError):
            QueryRequest(query="     ")

    def test_rejects_newlines_only(self):
        with pytest.raises(ValidationError):
            QueryRequest(query="\n\n\t")

    def test_strips_surrounding_whitespace(self):
        req = QueryRequest(query="  Saturn in 7th house  ")
        assert req.query == "Saturn in 7th house"

    def test_rejects_missing_query(self):
        with pytest.raises(ValidationError):
            QueryRequest()  # type: ignore[call-arg]


# ────────────────────────── SourceSnippet ────────────────────────────


class TestSourceSnippet:
    def test_full_snippet(self):
        s = SourceSnippet(
            title="BPHS",
            chapter="Chapter 10",
            page=42,
            text_preview="Saturn placed in the seventh...",
        )
        assert s.title == "BPHS"
        assert s.chapter == "Chapter 10"
        assert s.page == 42

    def test_minimal_snippet(self):
        s = SourceSnippet(title="BPHS", text_preview="Saturn...")
        assert s.chapter is None
        assert s.page is None


# ────────────────────────── QueryResponse ────────────────────────────


class TestQueryResponse:
    def test_full_response(self):
        resp = QueryResponse(
            answer="Saturn in the 7th house indicates...",
            sources=[
                SourceSnippet(
                    title="BPHS",
                    chapter="Ch 10",
                    page=42,
                    text_preview="Saturn placed...",
                )
            ],
            confidence=ConfidenceLevel.HIGH,
        )
        assert resp.answer == "Saturn in the 7th house indicates..."
        assert len(resp.sources) == 1
        assert resp.confidence == ConfidenceLevel.HIGH

    def test_response_with_no_sources(self):
        resp = QueryResponse(
            answer="The information was not found.",
            sources=[],
            confidence=ConfidenceLevel.NOT_FOUND,
        )
        assert resp.sources == []
        assert resp.confidence == "not_found"

    def test_response_json_shape(self):
        resp = QueryResponse(
            answer="Test",
            sources=[],
            confidence=ConfidenceLevel.LOW,
        )
        data = resp.model_dump()
        assert set(data.keys()) == {"answer", "sources", "confidence"}
