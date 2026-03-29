# API_Spec.md — AKRE External API Contract Specification

**Document:** API Contract Specification  
**System:** Astrology Knowledge Retrieval Engine (AKRE)  
**Version:** 1.0  
**Status:** Approved for Implementation  
**Last Updated:** March 2026  
**Audience:** Backend engineers, AI coding agents, API consumers

---

## Table of Contents

1. [API Design Overview](#1-api-design-overview)
2. [Base API Configuration](#2-base-api-configuration)
3. [Authentication & Authorization](#3-authentication--authorization)
4. [Global Error Handling](#4-global-error-handling)
5. [Request Validation Rules](#5-request-validation-rules)
6. [Query Service APIs](#6-query-service-apis)
7. [Image Query APIs](#7-image-query-apis)
8. [Ingestion Service APIs](#8-ingestion-service-apis)
9. [Rate Limiting](#9-rate-limiting)
10. [Response Formatting Rules](#10-response-formatting-rules)
11. [Pagination Strategy](#11-pagination-strategy)
12. [Observability & Logging](#12-observability--logging)
13. [Security Considerations](#13-security-considerations)
14. [Versioning Strategy](#14-versioning-strategy)
15. [OpenAPI Specification](#15-openapi-specification)
16. [Future API Extensions](#16-future-api-extensions)
17. [Appendix A: FastAPI Implementation Patterns](#appendix-a-fastapi-implementation-patterns)
18. [Appendix B: Complete Endpoint Reference](#appendix-b-complete-endpoint-reference)

---

## 1. API Design Overview

### 1.1 Philosophy

AKRE exposes a **backend-only REST API**. There is no frontend, no SSR layer, and no session management. Every capability of the system is accessible exclusively through versioned HTTP endpoints. Client applications — mobile apps, third-party integrations, internal tooling — consume these APIs directly.

The API design is governed by the following principles:

| Principle | Implementation |
|-----------|---------------|
| REST-based | Resource-oriented URLs, HTTP verbs carry semantic meaning |
| Stateless | No server-side session; every request is self-contained |
| JSON-first | All request and response bodies are `application/json` except multipart uploads |
| Versioned | All endpoints are prefixed with `/v1/` |
| Schema-validated | Every request body is validated by Pydantic before handler execution |
| Key-authenticated | All endpoints require a valid `X-API-Key` header |
| Consistent errors | All errors use the same JSON error envelope format |
| Self-documenting | FastAPI auto-generates OpenAPI 3.1 documentation at `/docs` and `/redoc` |

### 1.2 Service-to-Endpoint Mapping

The system exposes three FastAPI services, each handling a distinct domain:

| Service | Base Port | Endpoint Prefix | Scope Required |
|---------|-----------|-----------------|----------------|
| `query-service` | 8001 | `/v1/query`, `/v1/health` | `query` or `admin` |
| `image-service` | 8002 | `/v1/query/image`, `/v1/health` | `query` or `admin` |
| `ingestion-service` | 8003 | `/v1/admin/*` | `admin` only |

All three services are accessed externally through a single API Gateway (AWS API Gateway or Kong) that handles routing, TLS termination, and infrastructure-level rate limiting. Consumers see a unified base URL and are unaware of the service boundary.

### 1.3 Design Constraints

- **No GraphQL.** All endpoints are REST with predictable URL patterns.
- **No WebSockets in v1.** All responses are synchronous request-response. Streaming is deferred to v2.
- **No HTML responses.** Every endpoint returns `application/json` (or accepts `multipart/form-data` for uploads).
- **Async-first.** All FastAPI route handlers are `async def`. No blocking I/O in handlers.
- **Thin routers.** Route handlers validate input, call a service/pipeline function, and return a typed response. Business logic lives in `akre-core`, not in routers.

---

## 2. Base API Configuration

### 2.1 URL Structure

```
Production:  https://api.akre.example.com/v1/{resource}
Staging:     https://api-staging.akre.example.com/v1/{resource}
Development: http://localhost:8001/v1/{resource}  (query-service)
             http://localhost:8002/v1/{resource}  (image-service)
             http://localhost:8003/v1/{resource}  (ingestion-service)
```

### 2.2 Endpoint Inventory

```
Query Service (query-service):
  POST   /v1/query                        Submit text query
  GET    /v1/query/{query_id}             Retrieve past query result
  GET    /v1/health                       Liveness probe
  GET    /v1/health/ready                 Readiness probe
  GET    /metrics                         Prometheus metrics (no auth)

Image Service (image-service):
  POST   /v1/query/image                  Submit image query
  GET    /v1/health                       Liveness probe
  GET    /v1/health/ready                 Readiness probe
  GET    /metrics                         Prometheus metrics (no auth)

Ingestion Service (ingestion-service):
  POST   /v1/admin/ingest                 Upload book for ingestion
  GET    /v1/admin/jobs/{job_id}          Get job status
  GET    /v1/admin/books                  List all books
  GET    /v1/admin/books/{book_id}        Get single book details
  DELETE /v1/admin/books/{book_id}        Delete book and vectors
  POST   /v1/admin/books/{book_id}/reingest  Re-trigger ingestion
  GET    /v1/health                       Liveness probe
  GET    /v1/health/ready                 Readiness probe
```

### 2.3 Global Request Requirements

```http
Content-Type: application/json          # Required for all JSON endpoints
Accept: application/json                # Recommended; server always returns JSON
X-API-Key: <key>                        # Required on all endpoints except /metrics
X-Request-ID: <uuid>                    # Optional; generated by server if not provided
```

**Multipart endpoints** (`POST /v1/query/image`, `POST /v1/admin/ingest`) use `Content-Type: multipart/form-data`. Do not set this header manually — the HTTP client sets it with the correct boundary.

### 2.4 Request Size Limits

| Endpoint | Max Request Size | Enforced By |
|----------|-----------------|-------------|
| `POST /v1/query` | 64 KB (body) | Nginx / API gateway |
| `POST /v1/query/image` | 10 MB (file) | Application-level validation |
| `POST /v1/admin/ingest` | 500 MB (PDF) | Application-level validation |
| All other endpoints | 64 KB | Nginx / API gateway |

### 2.5 FastAPI App Factory Configuration

```python
# services/query-service/src/query_service/main.py

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

def create_app() -> FastAPI:
    app = FastAPI(
        title="AKRE Query API",
        description="Astrology Knowledge Retrieval Engine — Text Query Service",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        # Disable automatic 422 Unprocessable Entity HTML page
        default_response_class=JSONResponse,
        # Global response headers
        responses={
            401: {"model": ErrorResponse, "description": "Invalid or missing API key"},
            429: {"model": ErrorResponse, "description": "Rate limit exceeded"},
            500: {"model": ErrorResponse, "description": "Internal server error"},
        },
    )
    # Middleware applied in reverse order (last registered = first executed)
    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(TimingMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[],       # No CORS — backend-only system
        allow_credentials=False,
        allow_methods=[],
        allow_headers=[],
    )
    return app
```

---

## 3. Authentication & Authorization

### 3.1 API Key Format

All requests (except `GET /metrics` and `GET /v1/health*`) must include an API key in the request header:

```http
X-API-Key: akre_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abc
```

Key characteristics:
- **Format:** `akre_` prefix followed by 43 URL-safe base64 characters (total: ~48 chars)
- **Generation:** `f"akre_{secrets.token_urlsafe(32)}"`
- **Storage:** Only SHA-256 hash stored in PostgreSQL. Raw key never persisted.
- **Delivery:** Returned exactly once at creation in `POST /v1/admin/keys`. Never returned again.

### 3.2 Scopes

| Scope | Value | Accessible Endpoints |
|-------|-------|---------------------|
| Query | `"query"` | `POST /v1/query`, `GET /v1/query/{id}`, `POST /v1/query/image`, `GET /v1/health*` |
| Admin | `"admin"` | All query endpoints + all `/v1/admin/*` endpoints |

### 3.3 Authentication Middleware Implementation

```python
# packages/akre-common/src/akre_common/auth.py

import hashlib
from fastapi import Header, Depends, HTTPException
from fastapi.security import APIKeyHeader
from sqlalchemy.ext.asyncio import AsyncSession
from .errors import AuthError, ScopeError

API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(required_scope: str = "query"):
    """
    FastAPI dependency factory for API key validation.

    Usage:
        @router.post("/query")
        async def handle_query(
            _: None = Depends(require_api_key(scope="query")),
        ):

    Raises:
        AuthError (401): Missing header, key not found, key inactive.
        ScopeError (403): Key scope insufficient for endpoint.
    """
    async def _dependency(
        x_api_key: str | None = Depends(API_KEY_HEADER),
        db: AsyncSession = Depends(get_db),
    ) -> APIKeyRecord:
        if not x_api_key:
            raise AuthError(
                code="MISSING_API_KEY",
                message="X-API-Key header is required.",
            )

        key_hash = hashlib.sha256(x_api_key.encode("utf-8")).hexdigest()

        key_record = await APIKeyRepository(db).get_active_by_hash(key_hash)
        if key_record is None:
            raise AuthError(
                code="INVALID_API_KEY",
                message="API key not found or has been revoked.",
            )

        if required_scope == "admin" and key_record.scope != "admin":
            raise ScopeError(
                code="INSUFFICIENT_SCOPE",
                message="This endpoint requires admin scope.",
            )

        # Update last_used_at asynchronously (fire-and-forget, does not block)
        asyncio.create_task(
            APIKeyRepository(db).update_last_used(key_record.api_key_id)
        )

        return key_record

    return _dependency
```

### 3.4 Authentication Error Responses

```http
HTTP/1.1 401 Unauthorized
Content-Type: application/json
X-Request-ID: req_abc123

{
    "error": {
        "code": "INVALID_API_KEY",
        "message": "API key not found or has been revoked.",
        "request_id": "req_abc123"
    }
}
```

```http
HTTP/1.1 403 Forbidden
Content-Type: application/json
X-Request-ID: req_abc123

{
    "error": {
        "code": "INSUFFICIENT_SCOPE",
        "message": "This endpoint requires admin scope.",
        "request_id": "req_abc123"
    }
}
```

### 3.5 Rate Limiting by API Key

Rate limits are enforced at the application layer using Redis sliding window counters. Infrastructure-level limits (API Gateway) act as a secondary ceiling.

| Scope | Per-Minute Limit | Per-Day Limit | Burst Tolerance |
|-------|-----------------|---------------|-----------------|
| `query` | 100 req/min | 10,000 req/day | Up to 120 in 1 min (20% burst) |
| `admin` | 20 req/min | 500 req/day | No burst tolerance |
| Health endpoints | Unlimited | Unlimited | Unlimited |
| Metrics endpoint | Unlimited | Unlimited | Unlimited |

Rate limit exceeded response:

```http
HTTP/1.1 429 Too Many Requests
Content-Type: application/json
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1710000060
Retry-After: 45

{
    "error": {
        "code": "RATE_LIMIT_EXCEEDED",
        "message": "Rate limit of 100 requests per minute exceeded.",
        "request_id": "req_abc123",
        "detail": {
            "limit": 100,
            "window": "1 minute",
            "retry_after_seconds": 45
        }
    }
}
```

---

## 4. Global Error Handling

### 4.1 Error Response Envelope

Every error response — regardless of HTTP status code — uses this exact JSON structure:

```typescript
// TypeScript-style type definition for documentation purposes
interface ErrorResponse {
    error: {
        code: string;           // UPPER_SNAKE_CASE error code
        message: string;        // Human-readable description. Safe to surface to end users.
        request_id: string;     // UUID from X-Request-ID header or server-generated
        detail?: any;           // Optional: field-level errors, retry info, etc.
    }
}
```

**Examples:**

```json
// 400 — Validation error with field details
{
    "error": {
        "code": "VALIDATION_ERROR",
        "message": "Request validation failed.",
        "request_id": "req_7f3a9b2c",
        "detail": [
            {
                "field": "query",
                "issue": "String should have at least 3 characters",
                "input": "hi"
            },
            {
                "field": "top_k",
                "issue": "Input should be less than or equal to 20",
                "input": 25
            }
        ]
    }
}

// 401 — Authentication failure
{
    "error": {
        "code": "INVALID_API_KEY",
        "message": "API key not found or has been revoked.",
        "request_id": "req_8e4b1d5f"
    }
}

// 404 — Resource not found
{
    "error": {
        "code": "RESOURCE_NOT_FOUND",
        "message": "Job with ID '550e8400-e29b-41d4-a716-446655440000' not found.",
        "request_id": "req_3c9d2e1a"
    }
}

// 413 — File too large
{
    "error": {
        "code": "FILE_TOO_LARGE",
        "message": "Uploaded file exceeds the maximum allowed size.",
        "request_id": "req_9a2c4f8b",
        "detail": {
            "max_bytes": 10485760,
            "received_bytes": 15728640
        }
    }
}

// 415 — Unsupported media type
{
    "error": {
        "code": "UNSUPPORTED_FILE_TYPE",
        "message": "File type 'image/bmp' is not supported.",
        "request_id": "req_1b5d7e3f",
        "detail": {
            "received_type": "image/bmp",
            "allowed_types": ["image/png", "image/jpeg", "image/webp", "image/tiff", "application/pdf"]
        }
    }
}

// 429 — Rate limited
{
    "error": {
        "code": "RATE_LIMIT_EXCEEDED",
        "message": "Rate limit of 100 requests per minute exceeded.",
        "request_id": "req_2d6a8c0e",
        "detail": {
            "limit": 100,
            "window": "1 minute",
            "retry_after_seconds": 45
        }
    }
}

// 503 — Upstream service unavailable
{
    "error": {
        "code": "SERVICE_UNAVAILABLE",
        "message": "LLM service is temporarily unavailable. Please retry.",
        "request_id": "req_4f8b2e6a",
        "detail": {
            "retry_after_seconds": 5
        }
    }
}

// 500 — Unexpected internal error
{
    "error": {
        "code": "INTERNAL_SERVER_ERROR",
        "message": "An unexpected error occurred. Our team has been notified.",
        "request_id": "req_6a0c4d8f"
    }
}
```

**Security rule:** Internal exception messages, stack traces, module paths, and database error details MUST NEVER appear in error responses. Log them server-side only.

### 4.2 Error Code Reference

| HTTP Status | Error Code | Trigger Condition |
|-------------|-----------|-------------------|
| 400 | `VALIDATION_ERROR` | Pydantic validation failed on request body |
| 400 | `INVALID_REQUEST` | Logically invalid request (e.g., both `query` and `image` missing) |
| 401 | `MISSING_API_KEY` | `X-API-Key` header absent |
| 401 | `INVALID_API_KEY` | Key hash not found in DB or key is inactive |
| 403 | `INSUFFICIENT_SCOPE` | Key scope cannot access endpoint (`query` key on admin endpoint) |
| 404 | `RESOURCE_NOT_FOUND` | `job_id` or `book_id` does not exist |
| 408 | `REQUEST_TIMEOUT` | Request processing exceeded server timeout |
| 413 | `FILE_TOO_LARGE` | Upload exceeds size limit |
| 415 | `UNSUPPORTED_FILE_TYPE` | MIME type not in allowed list |
| 422 | `OCR_FAILED` | OCR produced no extractable text from image |
| 422 | `EXTRACTION_FAILED` | PDF text extraction failed (corrupt file) |
| 429 | `RATE_LIMIT_EXCEEDED` | Per-minute or per-day limit exceeded |
| 500 | `INTERNAL_SERVER_ERROR` | Unhandled exception; catch-all |
| 503 | `LLM_UNAVAILABLE` | OpenAI API unreachable or timed out after retries |
| 503 | `VECTOR_DB_UNAVAILABLE` | Pinecone unreachable |
| 503 | `SERVICE_UNAVAILABLE` | Embedding service or reranker unreachable |

### 4.3 FastAPI Global Exception Handler Registration

```python
# packages/akre-common/src/akre_common/errors.py

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


def register_exception_handlers(app: FastAPI) -> None:

    @app.exception_handler(AKREException)
    async def akre_exception_handler(request: Request, exc: AKREException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "unknown")
        if exc.http_status >= 500:
            logger.error(
                "unhandled.akre_exception",
                code=exc.code,
                message=exc.message,
                request_id=request_id,
                exc_info=True,
            )
        return JSONResponse(
            status_code=exc.http_status,
            content={"error": {
                "code":       exc.code,
                "message":    exc.message,
                "request_id": request_id,
                "detail":     exc.detail,
            }},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "unknown")
        field_errors = [
            {
                "field":  ".".join(str(loc) for loc in e["loc"][1:]),
                "issue":  e["msg"],
                "input":  e.get("input"),
            }
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"error": {
                "code":       "VALIDATION_ERROR",
                "message":    "Request validation failed.",
                "request_id": request_id,
                "detail":     field_errors,
            }},
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "unknown")
        logger.error("unhandled.exception", error=str(exc), request_id=request_id, exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"error": {
                "code":       "INTERNAL_SERVER_ERROR",
                "message":    "An unexpected error occurred. Our team has been notified.",
                "request_id": request_id,
                "detail":     None,
            }},
        )
```

---

## 5. Request Validation Rules

### 5.1 Text Input Rules

| Field | Min Length | Max Length | Other Rules |
|-------|-----------|-----------|-------------|
| `query` (text query) | 3 chars | 2,000 chars | Must contain ≥3 alphabetic characters |
| `text_hint` (image query) | 0 chars | 500 chars | Optional; whitespace-stripped |
| `title` (book ingest) | 1 char | 500 chars | Required |
| `author` (book ingest) | 0 chars | 500 chars | Optional |
| `description` (book ingest) | 0 chars | 2,000 chars | Optional |

### 5.2 File Upload Rules

| Parameter | Rule | Error Code |
|-----------|------|-----------|
| Image file max size | 10 MB (10,485,760 bytes) | `FILE_TOO_LARGE` |
| Image MIME types | `image/png`, `image/jpeg`, `image/webp`, `image/tiff`, `application/pdf` | `UNSUPPORTED_FILE_TYPE` |
| PDF max size | 500 MB (524,288,000 bytes) | `FILE_TOO_LARGE` |
| PDF MIME type | `application/pdf` | `UNSUPPORTED_FILE_TYPE` |
| MIME validation method | Read first 2,048 bytes; check with `python-magic` | — |

**MIME validation must use file header bytes, not the `Content-Type` header of the multipart field.** The `Content-Type` header can be spoofed by clients.

### 5.3 Numeric Range Rules

| Field | Min | Max | Default |
|-------|-----|-----|---------|
| `top_k` | 1 | 20 | 5 |
| `publication_year` | -5,000 | 2,030 | null |
| Pagination `limit` | 1 | 100 | 20 |
| Pagination `offset` | 0 | — | 0 |

### 5.4 Enum Validation

```python
# Valid values for tradition field
VALID_TRADITIONS = Literal[
    "vedic", "western", "chinese", "hellenistic",
    "tamil", "arabic", "tibetan"
]

# Valid values for language field
VALID_LANGUAGES = r"^[a-z]{2}$"   # ISO 639-1 two-letter code

# Valid values for source_type field
VALID_SOURCE_TYPES = Literal["book", "manuscript", "article", "commentary"]
```

### 5.5 Pydantic Validator Implementation

```python
# packages/akre-core/src/akre_core/models/requests.py

from pydantic import BaseModel, Field, field_validator
import re

class QueryRequest(BaseModel):
    model_config = {"str_strip_whitespace": True}

    query: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        description="Natural language astrology question.",
        examples=["What does Saturn in the 7th house indicate for marriage?"],
    )
    filters: QueryFilters | None = Field(default=None)
    top_k: int = Field(default=5, ge=1, le=20)
    include_sources: bool = Field(default=True)

    @field_validator("query")
    @classmethod
    def query_must_contain_alpha(cls, v: str) -> str:
        if sum(1 for c in v if c.isalpha()) < 3:
            raise ValueError(
                "Query must contain at least 3 alphabetic characters. "
                "Pure punctuation or numeric queries are not supported."
            )
        # Sanitise: strip control characters and RTL override marks
        sanitised = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u202e\u202b\u200f]", "", v)
        return sanitised
```

---

## 6. Query Service APIs

**Service:** `query-service` (port 8001)  
**Base prefix:** `/v1/`  
**Required scope:** `query` or `admin`

---

### 6.1 POST /v1/query — Submit Text Query

#### Purpose

Accept a natural language astrology question and return a knowledge-base-grounded answer retrieved via the RAG pipeline. This is the primary endpoint of the AKRE system.

#### Request

```http
POST /v1/query
Content-Type: application/json
X-API-Key: akre_<key>
X-Request-ID: req_7f3a9b2c   (optional)
```

**Request Body Schema: `QueryRequest`**

```typescript
interface QueryRequest {
    query:           string;          // REQUIRED. 3–2000 chars. Natural language question.
    filters?:        QueryFilters;    // OPTIONAL. Metadata filters for retrieval.
    top_k?:          number;          // OPTIONAL. 1–20. Default: 5. Sources returned.
    include_sources?: boolean;        // OPTIONAL. Default: true. Include sources[] in response.
}

interface QueryFilters {
    tradition?:  "vedic" | "western" | "chinese" | "hellenistic" | "tamil" | "arabic" | "tibetan";
    planet?:     string[];  // ["saturn", "mars"]  — lowercase canonical names
    house?:      string[];  // ["7", "10"]         — house numbers as strings
    sign?:       string[];  // ["capricorn"]       — lowercase zodiac sign names
    topic?:      string[];  // ["marriage", "career"]
    book_name?:  string;    // Restrict to specific book title
}
```

**Example request — minimal:**

```json
{
    "query": "What does Saturn in the 7th house indicate for marriage?"
}
```

**Example request — with filters:**

```json
{
    "query": "What does Saturn in the 7th house indicate for marriage?",
    "filters": {
        "tradition": "vedic",
        "planet": ["saturn"],
        "house": ["7"],
        "topic": ["marriage"]
    },
    "top_k": 3,
    "include_sources": true
}
```

#### Response

**HTTP 200 OK** — Answer found or fallback returned (both use 200; see `fallback` field)

**Response Body Schema: `QueryResponse`**

```typescript
interface QueryResponse {
    query_id:          string;         // UUID. Use for audit and GET /v1/query/{id}.
    answer:            string;         // Generated answer text. Grounded in sources.
                                       // If confidence=="not_found": fixed fallback phrase.
    sources:           SourceChunk[];  // Retrieved source chunks. Empty if fallback=true.
    confidence:        "high" | "medium" | "low" | "not_found";
    fallback:          boolean;        // true = not found in KB; LLM was not called.
    sources_count:     number;         // len(sources)
    latency_ms:        number;         // Total wall-clock latency in milliseconds.
    citation_warning:  boolean;        // true if LLM cited non-retrieved source.
}

interface SourceChunk {
    chunk_id:        string;          // UUID of the chunk record.
    book_title:      string;          // Full title of the source book.
    author:          string;          // Author or "Unknown".
    tradition:       string;          // Astrology tradition.
    section_title?:  string;          // Chapter/section title if available.
    page_number?:    number;          // Source page number if available.
    text_preview:    string;          // First ~300 chars of the chunk text.
    relevance_score: number;          // 0.0–1.0. Sigmoid-normalised reranker score.
}
```

**Example response — successful answer:**

```json
{
    "query_id": "q_7f3a9b2c-d4e5-6f7a-8b9c-0d1e2f3a4b5c",
    "answer": "Saturn in the 7th house from the ascendant indicates delays and obstacles in marriage. According to Brihat Parasara Hora Shastra (Chapter 24), the native may marry late in life or marry a person of serious and melancholic temperament [Brihat Parasara Hora Shastra, Chapter 24]. Phaladeepika further states that if Saturn is afflicted by malefics, separation or widowhood is possible [Phaladeepika, Chapter 12].",
    "sources": [
        {
            "chunk_id": "550e8400-e29b-41d4-a716-446655440001",
            "book_title": "Brihat Parasara Hora Shastra",
            "author": "Parasara",
            "tradition": "vedic",
            "section_title": "Effects of Saturn in Houses",
            "page_number": 187,
            "text_preview": "When Saturn occupies the seventh house from the ascendant, the native's marriage is delayed or the native marries a person much older in age...",
            "relevance_score": 0.94
        },
        {
            "chunk_id": "550e8400-e29b-41d4-a716-446655440002",
            "book_title": "Phaladeepika",
            "author": "Mantreswara",
            "tradition": "vedic",
            "section_title": "Saturn in the Twelve Houses",
            "page_number": 83,
            "text_preview": "Saturn placed in the seventh bhava causes obstructions and difficulties in married life...",
            "relevance_score": 0.81
        }
    ],
    "confidence": "high",
    "fallback": false,
    "sources_count": 2,
    "latency_ms": 2840,
    "citation_warning": false
}
```

**Example response — fallback (not found in KB):**

```json
{
    "query_id": "q_3c9d2e1a-b5f6-7d8e-9f0a-1b2c3d4e5f6a",
    "answer": "The answer to this question is not available in the knowledge base.",
    "sources": [],
    "confidence": "not_found",
    "fallback": true,
    "sources_count": 0,
    "latency_ms": 620,
    "citation_warning": false
}
```

#### Error Responses

| Status | Error Code | Condition |
|--------|-----------|-----------|
| 401 | `INVALID_API_KEY` | Missing or invalid `X-API-Key` |
| 422 | `VALIDATION_ERROR` | `query` too short, `top_k` out of range, etc. |
| 429 | `RATE_LIMIT_EXCEEDED` | Per-minute limit exceeded |
| 503 | `LLM_UNAVAILABLE` | GPT-4o unreachable after retries |
| 503 | `VECTOR_DB_UNAVAILABLE` | Pinecone unreachable |
| 500 | `INTERNAL_SERVER_ERROR` | Unexpected error |

#### FastAPI Router Implementation

```python
# services/query-service/src/query_service/routers/query.py

from fastapi import APIRouter, Depends
from akre_common.auth import require_api_key
from akre_common.logging import get_logger
from akre_core.pipeline.rag_pipeline import RAGPipeline
from ..dependencies import get_pipeline
from ..schemas import QueryRequestSchema, QueryResponseSchema

router = APIRouter(tags=["Query"])
logger = get_logger("query-service")


@router.post(
    "/query",
    response_model=QueryResponseSchema,
    status_code=200,
    summary="Submit astrology text query",
    description=(
        "Submit a natural language astrology question and receive a knowledge-base-grounded answer. "
        "All answers cite their source books. If the answer is not in the knowledge base, "
        "the response contains confidence='not_found' and fallback=true."
    ),
    responses={
        200: {"model": QueryResponseSchema, "description": "Answer returned (including fallback)"},
        401: {"model": ErrorResponse, "description": "Invalid or missing API key"},
        422: {"model": ErrorResponse, "description": "Request validation failed"},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded"},
        503: {"model": ErrorResponse, "description": "LLM or vector DB unavailable"},
    },
    operation_id="submit_text_query",
)
async def handle_query(
    body: QueryRequestSchema,
    pipeline: RAGPipeline = Depends(get_pipeline),
    key_record: APIKeyRecord = Depends(require_api_key(required_scope="query")),
) -> QueryResponseSchema:
    logger.info(
        "query.received",
        query_length=len(body.query),
        has_filters=body.filters is not None,
        top_k=body.top_k,
        api_key_id=str(key_record.api_key_id),
    )
    result = await pipeline.run(
        query=body.query,
        filters=body.filters,
        top_k=body.top_k,
    )
    logger.info(
        "query.completed",
        query_id=result.query_id,
        confidence=result.confidence,
        latency_ms=result.latency_ms,
        fallback=result.fallback,
    )
    return QueryResponseSchema.model_validate(result.model_dump())
```

---

### 6.2 GET /v1/query/{query_id} — Retrieve Past Query Result

#### Purpose

Retrieve a previously submitted query result by its ID. Useful for auditing, debugging, and building interfaces that display query history.

#### Request

```http
GET /v1/query/{query_id}
X-API-Key: akre_<key>
```

**Path Parameters:**

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `query_id` | UUID string | Yes | The `query_id` returned from `POST /v1/query` |

#### Response

**HTTP 200 OK** — Returns the same `QueryResponse` or `ImageQueryResponse` as when originally submitted.

**HTTP 404 Not Found:**

```json
{
    "error": {
        "code": "RESOURCE_NOT_FOUND",
        "message": "Query with ID 'q_3c9d2e1a-...' not found.",
        "request_id": "req_abc123"
    }
}
```

**Retention note:** Query logs are retained for 90 days. Requests for older query IDs return 404.

---

### 6.3 GET /v1/health — Liveness Probe

#### Purpose

Kubernetes liveness probe. Returns 200 if the service process is alive and the FastAPI event loop is running. Does NOT check external dependencies.

#### Request

```http
GET /v1/health
```

No authentication required.

#### Response

**HTTP 200 OK:**

```json
{
    "status": "healthy",
    "service": "query-service",
    "version": "1.0.0",
    "timestamp": "2026-03-14T12:00:00Z"
}
```

**HTTP 503 Service Unavailable** — Only if the service itself is shutting down.

---

### 6.4 GET /v1/health/ready — Readiness Probe

#### Purpose

Kubernetes readiness probe. Returns 200 only when ALL external dependencies (Pinecone, Redis, embedding service) are reachable. Returns 503 if any dependency is unhealthy. Kubernetes will stop routing traffic to the pod if this returns non-200.

#### Request

```http
GET /v1/health/ready
```

No authentication required.

#### Response

**HTTP 200 OK — All dependencies healthy:**

```json
{
    "status": "ready",
    "service": "query-service",
    "version": "1.0.0",
    "checks": {
        "pinecone": "ok",
        "redis": "ok",
        "embedding_service": "ok"
    },
    "timestamp": "2026-03-14T12:00:00Z"
}
```

**HTTP 503 Service Unavailable — At least one dependency unhealthy:**

```json
{
    "status": "not_ready",
    "service": "query-service",
    "version": "1.0.0",
    "checks": {
        "pinecone": "ok",
        "redis": "error",
        "embedding_service": "ok"
    },
    "timestamp": "2026-03-14T12:00:00Z"
}
```

---

## 7. Image Query APIs

**Service:** `image-service` (port 8002)  
**Base prefix:** `/v1/`  
**Required scope:** `query` or `admin`

---

### 7.1 POST /v1/query/image — Submit Image Query

#### Purpose

Accept an uploaded image containing astrology content (Kundli chart, scanned book page, handwritten notes, astrology diagram) and return a knowledge-base-grounded answer. The image is first processed through the OCR pipeline to extract text, which is then fed into the standard RAG retrieval pipeline.

#### Request

```http
POST /v1/query/image
Content-Type: multipart/form-data
X-API-Key: akre_<key>
```

**Multipart Form Fields:**

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `image_file` | File | Yes | Max 10MB; PNG, JPEG, WEBP, TIFF, PDF | Image to process |
| `text_hint` | String | No | Max 500 chars | Text context to supplement OCR output |
| `filters` | JSON string | No | Same as QueryFilters | Metadata filters for retrieval |
| `top_k` | Integer | No | 1–20, default 5 | Number of sources to retrieve |

**Example request (curl):**

```bash
curl -X POST https://api.akre.example.com/v1/query/image \
  -H "X-API-Key: akre_<key>" \
  -F "image_file=@/path/to/kundli_chart.png" \
  -F "text_hint=Saturn in 7th house effects" \
  -F 'filters={"tradition": "vedic"}' \
  -F "top_k=5"
```

**Example request (Python httpx):**

```python
import httpx

with open("kundli_chart.png", "rb") as f:
    response = httpx.post(
        "https://api.akre.example.com/v1/query/image",
        headers={"X-API-Key": "akre_<key>"},
        files={"image_file": ("kundli_chart.png", f, "image/png")},
        data={
            "text_hint": "Saturn in 7th house effects",
            "filters": '{"tradition": "vedic"}',
            "top_k": "5",
        },
    )
```

#### Response

**HTTP 200 OK — OCR succeeded and answer generated:**

**Response Body Schema: `ImageQueryResponse`** (extends `QueryResponse`)

```typescript
interface ImageQueryResponse extends QueryResponse {
    // All QueryResponse fields, plus:
    extracted_text:   string;   // Raw OCR text (before cleaning).
    cleaned_text:     string;   // OCR text after cleaning and spell correction.
    ocr_confidence:   number;   // 0.0–1.0. Average confidence across OCR text blocks.
    low_ocr_quality:  boolean;  // true if ocr_confidence < 0.50.
    text_hint_used:   boolean;  // true if text_hint was appended to cleaned_text.
    ocr_latency_ms:   number;   // Total OCR pipeline time (preprocessing + OCR + postprocessing).
}
```

**Example response — successful:**

```json
{
    "query_id": "q_8e4b1d5f-a6b7-8c9d-0e1f-2a3b4c5d6e7f",
    "extracted_text": "Sat urn 7th bhava  Shani effects marriage delays spouse",
    "cleaned_text": "Saturn 7th bhava Shani effects marriage delays spouse",
    "ocr_confidence": 0.83,
    "low_ocr_quality": false,
    "text_hint_used": true,
    "ocr_latency_ms": 2150,
    "answer": "Saturn in the 7th bhava causes delays in marriage and difficulties with the spouse...",
    "sources": [
        {
            "chunk_id": "550e8400-e29b-41d4-a716-446655440001",
            "book_title": "Brihat Parasara Hora Shastra",
            "author": "Parasara",
            "tradition": "vedic",
            "section_title": "Effects of Saturn in Houses",
            "page_number": 187,
            "text_preview": "When Saturn occupies the seventh house...",
            "relevance_score": 0.91
        }
    ],
    "confidence": "high",
    "fallback": false,
    "sources_count": 1,
    "latency_ms": 9240,
    "citation_warning": false
}
```

**Example response — low OCR quality (still proceeds):**

```json
{
    "query_id": "q_5f2a8c4b-...",
    "extracted_text": "S@turn  7th hous3  m@rr!age",
    "cleaned_text": "Saturn 7th house marriage",
    "ocr_confidence": 0.41,
    "low_ocr_quality": true,
    "text_hint_used": false,
    "ocr_latency_ms": 3100,
    "answer": "Saturn in the 7th house...",
    "sources": [...],
    "confidence": "medium",
    "fallback": false,
    "sources_count": 2,
    "latency_ms": 11500,
    "citation_warning": false
}
```

#### OCR Confidence Handling

| `ocr_confidence` Range | `low_ocr_quality` | Behaviour |
|------------------------|-------------------|-----------|
| 0.70 – 1.00 | `false` | Normal processing |
| 0.50 – 0.69 | `false` | Normal processing; note in logs |
| 0.30 – 0.49 | `true` | Processing continues; `low_ocr_quality: true` in response |
| 0.00 – 0.29 | `true` | If zero valid blocks → `OCR_FAILED` 422 error |

#### Error Responses

| Status | Error Code | Condition |
|--------|-----------|-----------|
| 401 | `INVALID_API_KEY` | Missing or invalid key |
| 413 | `FILE_TOO_LARGE` | Image file > 10MB |
| 415 | `UNSUPPORTED_FILE_TYPE` | MIME type not in allowed list |
| 422 | `OCR_FAILED` | Image produces zero readable text blocks |
| 422 | `VALIDATION_ERROR` | `text_hint` too long, `top_k` invalid |
| 429 | `RATE_LIMIT_EXCEEDED` | Rate limit exceeded |
| 503 | `SERVICE_UNAVAILABLE` | OCR service, embedding, or LLM unavailable |

---

### 7.2 GET /v1/health — Image Service Liveness

Identical to query-service health endpoint. Returns `"service": "image-service"`.

### 7.3 GET /v1/health/ready — Image Service Readiness

```json
{
    "status": "ready",
    "service": "image-service",
    "checks": {
        "pinecone":          "ok",
        "redis":             "ok",
        "embedding_service": "ok",
        "ocr_engine":        "ok"
    }
}
```

The `ocr_engine` check verifies that PaddleOCR is loaded and can process a 1-pixel test image within 500ms.

---

## 8. Ingestion Service APIs

**Service:** `ingestion-service` (port 8003)  
**Base prefix:** `/v1/admin/`  
**Required scope:** `admin` (ALL endpoints in this section)

---

### 8.1 POST /v1/admin/ingest — Upload Book

#### Purpose

Upload a new astrology book or manuscript for ingestion into the knowledge base. The upload triggers an asynchronous Celery pipeline that processes the document through: OCR → text extraction → cleaning → chunking → embedding → Pinecone indexing.

**The endpoint returns immediately** with a `job_id`. Processing happens asynchronously. Use `GET /v1/admin/jobs/{job_id}` to track progress.

#### Request

```http
POST /v1/admin/ingest
Content-Type: multipart/form-data
X-API-Key: akre_<admin_key>
```

**Multipart Form Fields:**

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `file` | File | Yes | Max 500MB; `application/pdf` | PDF document to ingest |
| `title` | String | Yes | 1–500 chars | Full title of the book |
| `author` | String | No | Max 500 chars | Author name |
| `tradition` | String | Yes | Enum (see §5.4) | Astrology tradition |
| `language` | String | No | ISO 639-1, default `"en"` | Document language |
| `source_type` | String | No | `book`\|`manuscript`\|`article`\|`commentary` | Default: `"book"` |
| `publication_year` | Integer | No | -5000 to 2030 | Year of composition |
| `description` | String | No | Max 2000 chars | Optional abstract |
| `tags` | JSON string | No | Array of strings | Classification tags |

**Example request (curl):**

```bash
curl -X POST https://api.akre.example.com/v1/admin/ingest \
  -H "X-API-Key: akre_<admin_key>" \
  -F "file=@/path/to/brihat_parasara.pdf" \
  -F "title=Brihat Parasara Hora Shastra" \
  -F "author=Parasara" \
  -F "tradition=vedic" \
  -F "language=en" \
  -F "source_type=manuscript" \
  -F "publication_year=-200" \
  -F 'tags=["classical", "predictive", "graha"]'
```

#### Response

**HTTP 202 Accepted** — File uploaded, job queued:

```json
{
    "job_id": "job_550e8400-e29b-41d4-a716-446655440000",
    "book_id": "book_6ba7b810-9dad-11d1-80b4-00c04fd430c8",
    "status": "queued",
    "estimated_pages": 420,
    "message": "Book uploaded successfully. Ingestion started asynchronously.",
    "links": {
        "job_status": "/v1/admin/jobs/job_550e8400-e29b-41d4-a716-446655440000",
        "book_detail": "/v1/admin/books/book_6ba7b810-9dad-11d1-80b4-00c04fd430c8"
    }
}
```

`estimated_pages` is derived from file size (`bytes / 50000`) as a rough estimate before processing begins.

#### Error Responses

| Status | Error Code | Condition |
|--------|-----------|-----------|
| 401 | `INVALID_API_KEY` | Missing or invalid key |
| 403 | `INSUFFICIENT_SCOPE` | Non-admin key used |
| 413 | `FILE_TOO_LARGE` | PDF > 500MB |
| 415 | `UNSUPPORTED_FILE_TYPE` | Not a PDF |
| 422 | `VALIDATION_ERROR` | Missing required fields, invalid tradition |
| 429 | `RATE_LIMIT_EXCEEDED` | Rate limit exceeded |

---

### 8.2 GET /v1/admin/jobs/{job_id} — Get Job Status

#### Purpose

Poll the status of an asynchronous ingestion job. Returns current stage, progress percentage, counters, and error information if the job has failed.

#### Request

```http
GET /v1/admin/jobs/{job_id}
X-API-Key: akre_<admin_key>
```

**Path Parameters:**

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `job_id` | UUID string | Yes | The `job_id` from `POST /v1/admin/ingest` |

#### Response

**HTTP 200 OK — Job found:**

**Response Schema: `IngestionJobResponse`**

```typescript
interface IngestionJobResponse {
    job_id:              string;          // Job UUID.
    book_id:             string;          // Associated book UUID.
    status:              "queued" | "running" | "completed" | "failed" | "cancelled";
    stage:               "upload" | "extraction" | "cleaning" | "chunking" |
                         "embedding" | "indexing" | "completed" | null;
    progress_percentage: number;          // 0.0–100.0.
    pages_total:         number | null;   // Known after extraction stage.
    pages_processed:     number;          // Updated every 50 pages.
    chunks_created:      number;          // Cumulative during indexing stage.
    vectors_upserted:    number;          // Cumulative during indexing stage.
    error_message:       string | null;   // Populated when status="failed".
    error_stage:         string | null;   // Stage where failure occurred.
    retry_count:         number;          // Celery retry attempts consumed.
    worker_id:           string | null;   // Celery worker hostname.
    started_at:          string | null;   // ISO 8601 UTC. Null if still queued.
    finished_at:         string | null;   // ISO 8601 UTC. Null if not finished.
    created_at:          string;          // ISO 8601 UTC.
    estimated_remaining_seconds: number | null;  // Runtime estimate. Null if unknown.
}
```

**Example — job running:**

```json
{
    "job_id": "job_550e8400-e29b-41d4-a716-446655440000",
    "book_id": "book_6ba7b810-9dad-11d1-80b4-00c04fd430c8",
    "status": "running",
    "stage": "embedding",
    "progress_percentage": 72.5,
    "pages_total": 420,
    "pages_processed": 304,
    "chunks_created": 1240,
    "vectors_upserted": 1100,
    "error_message": null,
    "error_stage": null,
    "retry_count": 0,
    "worker_id": "celery@ingestion-worker-pod-abc123",
    "started_at": "2026-03-14T12:00:00Z",
    "finished_at": null,
    "created_at": "2026-03-14T11:59:45Z",
    "estimated_remaining_seconds": 180
}
```

**Example — job completed:**

```json
{
    "job_id": "job_550e8400-e29b-41d4-a716-446655440000",
    "book_id": "book_6ba7b810-9dad-11d1-80b4-00c04fd430c8",
    "status": "completed",
    "stage": "completed",
    "progress_percentage": 100.0,
    "pages_total": 420,
    "pages_processed": 420,
    "chunks_created": 1684,
    "vectors_upserted": 1684,
    "error_message": null,
    "error_stage": null,
    "retry_count": 0,
    "worker_id": "celery@ingestion-worker-pod-abc123",
    "started_at": "2026-03-14T12:00:00Z",
    "finished_at": "2026-03-14T12:08:32Z",
    "created_at": "2026-03-14T11:59:45Z",
    "estimated_remaining_seconds": null
}
```

**Example — job failed:**

```json
{
    "job_id": "job_550e8400-e29b-41d4-a716-446655440000",
    "book_id": "book_6ba7b810-9dad-11d1-80b4-00c04fd430c8",
    "status": "failed",
    "stage": "embedding",
    "progress_percentage": 45.0,
    "pages_total": 420,
    "pages_processed": 189,
    "chunks_created": 756,
    "vectors_upserted": 600,
    "error_message": "Embedding service returned 503 after 3 retry attempts.",
    "error_stage": "embedding",
    "retry_count": 3,
    "worker_id": "celery@ingestion-worker-pod-abc123",
    "started_at": "2026-03-14T12:00:00Z",
    "finished_at": "2026-03-14T12:04:15Z",
    "created_at": "2026-03-14T11:59:45Z",
    "estimated_remaining_seconds": null
}
```

---

### 8.3 GET /v1/admin/books — List All Books

#### Purpose

Return a paginated list of all books in the system with their ingestion status and metadata.

#### Request

```http
GET /v1/admin/books?tradition=vedic&status=completed&limit=20&offset=0
X-API-Key: akre_<admin_key>
```

**Query Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `tradition` | string | No | all | Filter by tradition |
| `status` | string | No | all | Filter: `pending`, `processing`, `completed`, `failed` |
| `language` | string | No | all | Filter by ISO 639-1 language code |
| `limit` | integer | No | 20 | 1–100. Records per page. |
| `offset` | integer | No | 0 | Pagination offset. |
| `sort_by` | string | No | `created_at` | `created_at`, `title`, `chunk_count` |
| `sort_dir` | string | No | `desc` | `asc` or `desc` |

#### Response

**HTTP 200 OK:**

```json
{
    "items": [
        {
            "id": "book_6ba7b810-9dad-11d1-80b4-00c04fd430c8",
            "title": "Brihat Parasara Hora Shastra",
            "author": "Parasara",
            "tradition": "vedic",
            "language": "en",
            "source_type": "manuscript",
            "publication_year": -200,
            "page_count": 420,
            "chunk_count": 1684,
            "ingestion_status": "completed",
            "tags": ["classical", "predictive", "graha"],
            "created_at": "2026-03-14T11:59:45Z",
            "updated_at": "2026-03-14T12:08:32Z"
        }
    ],
    "total": 47,
    "limit": 20,
    "offset": 0,
    "pages": 3
}
```

---

### 8.4 GET /v1/admin/books/{book_id} — Get Single Book

#### Purpose

Return full details for a single book including ingestion history.

#### Request

```http
GET /v1/admin/books/{book_id}
X-API-Key: akre_<admin_key>
```

#### Response

**HTTP 200 OK:**

```json
{
    "id": "book_6ba7b810-9dad-11d1-80b4-00c04fd430c8",
    "title": "Brihat Parasara Hora Shastra",
    "author": "Parasara",
    "tradition": "vedic",
    "language": "en",
    "source_type": "manuscript",
    "publication_year": -200,
    "description": "A foundational text of Vedic astrology attributed to the sage Parasara...",
    "page_count": 420,
    "chunk_count": 1684,
    "ingestion_status": "completed",
    "file_s3_path": "s3://akre-documents/books/6ba7b810-.../original.pdf",
    "file_size_bytes": 8750000,
    "tags": ["classical", "predictive", "graha"],
    "latest_job": {
        "job_id": "job_550e8400-...",
        "status": "completed",
        "started_at": "2026-03-14T12:00:00Z",
        "finished_at": "2026-03-14T12:08:32Z"
    },
    "created_at": "2026-03-14T11:59:45Z",
    "updated_at": "2026-03-14T12:08:32Z"
}
```

---

### 8.5 DELETE /v1/admin/books/{book_id} — Delete Book

#### Purpose

Soft-delete a book and trigger asynchronous cleanup of its vector data from Pinecone and file data from S3.

**Soft delete:** The book record is marked `is_deleted=true` immediately. Pinecone vector deletion and S3 cleanup are queued as Celery tasks. The book becomes unsearchable immediately upon soft delete.

**Hard delete:** Scheduled 30 days after soft delete via maintenance task. Permanently removes PostgreSQL records.

#### Request

```http
DELETE /v1/admin/books/{book_id}
X-API-Key: akre_<admin_key>
```

#### Response

**HTTP 200 OK** — Soft delete accepted:

```json
{
    "book_id": "book_6ba7b810-9dad-11d1-80b4-00c04fd430c8",
    "status": "deletion_queued",
    "message": "Book has been soft-deleted. Vector and file cleanup is running asynchronously.",
    "cleanup_job_id": "cleanup_7c9e6679-...",
    "hard_delete_scheduled_at": "2026-04-13T12:08:32Z"
}
```

**HTTP 404 Not Found** — `book_id` does not exist.

**HTTP 409 Conflict** — Book is currently being ingested:

```json
{
    "error": {
        "code": "RESOURCE_LOCKED",
        "message": "Book cannot be deleted while an ingestion job is running. Cancel the job first.",
        "request_id": "req_abc123",
        "detail": {
            "active_job_id": "job_550e8400-..."
        }
    }
}
```

---

### 8.6 POST /v1/admin/books/{book_id}/reingest — Re-trigger Ingestion

#### Purpose

Re-trigger the ingestion pipeline for an existing book. Useful after an ingestion failure or when re-processing with updated pipeline parameters (e.g., new chunking strategy, new embedding model).

Re-ingestion:
1. Cancels any existing active job for this book
2. Deletes all existing `chunk_metadata` records for this book
3. Deletes all existing Pinecone vectors for this book
4. Creates a new `IngestionJob` and enqueues it

**The original uploaded file in S3 is reused — no re-upload required.**

#### Request

```http
POST /v1/admin/books/{book_id}/reingest
X-API-Key: akre_<admin_key>
```

**Request Body (optional):**

```json
{
    "force": true,
    "reason": "Updated chunking strategy to v2"
}
```

#### Response

**HTTP 202 Accepted:**

```json
{
    "job_id": "job_new_abc123-...",
    "book_id": "book_6ba7b810-...",
    "status": "queued",
    "message": "Re-ingestion queued. Previous chunks and vectors will be replaced.",
    "previous_job_id": "job_old_def456-..."
}
```

---

### 8.7 Ingestion Service Health Endpoints

**GET /v1/health** — Liveness probe.

**GET /v1/health/ready** — Readiness probe:

```json
{
    "status": "ready",
    "service": "ingestion-service",
    "checks": {
        "postgres":   "ok",
        "redis":      "ok",
        "s3":         "ok",
        "celery":     "ok"
    }
}
```

The `celery` check verifies the Celery broker (Redis) is accepting connections and at least one worker is registered.

---

## 9. Rate Limiting

### 9.1 Rate Limit Configuration

```python
# packages/akre-common/src/akre_common/rate_limit.py

RATE_LIMITS = {
    "query":  {"per_minute": 100, "per_day": 10_000},
    "admin":  {"per_minute": 20,  "per_day": 500},
}

RATE_LIMIT_EXEMPT_PATHS = {
    "/v1/health",
    "/v1/health/ready",
    "/metrics",
}
```

### 9.2 Redis Sliding Window Algorithm

```python
# Rate limit implementation using Redis atomic INCR + EXPIRE

async def check_rate_limit(
    redis: Redis,
    api_key_id: str,
    scope: str,
    path: str,
) -> None:
    if path in RATE_LIMIT_EXEMPT_PATHS:
        return

    # 1-minute sliding window bucket
    unix_minute = int(time.time() // 60)
    minute_key = f"rl:{api_key_id}:min:{unix_minute}"

    # Atomic increment
    current_count = await redis.incr(minute_key)

    # Set expiry only on first increment (avoid resetting TTL)
    if current_count == 1:
        await redis.expire(minute_key, 120)  # 2-minute TTL for cleanup headroom

    limit = RATE_LIMITS[scope]["per_minute"]
    if current_count > limit:
        # Calculate seconds remaining in current window
        retry_after = 60 - (int(time.time()) % 60)
        raise RateLimitError(
            code="RATE_LIMIT_EXCEEDED",
            message=f"Rate limit of {limit} requests per minute exceeded.",
            detail={
                "limit": limit,
                "window": "1 minute",
                "retry_after_seconds": retry_after,
            },
            retry_after=retry_after,
        )
```

### 9.3 Response Headers on Rate-Limited Requests

All requests (not just rate-limited ones) include rate limit headers:

```http
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 73
X-RateLimit-Reset: 1710000060      # Unix timestamp when window resets
Retry-After: 45                    # Only present on 429 responses
```

---

## 10. Response Formatting Rules

### 10.1 Rules

| Rule | Detail |
|------|--------|
| Format | JSON only. `Content-Type: application/json; charset=utf-8` |
| Encoding | UTF-8. Required for Sanskrit, Chinese, Arabic characters in book titles and answers. |
| Field naming | `snake_case` for all JSON fields. No camelCase. |
| Timestamps | ISO 8601 UTC. Format: `"2026-03-14T12:00:00Z"`. Never Unix timestamps in responses. |
| UUIDs | String format: `"550e8400-e29b-41d4-a716-446655440000"`. Never raw bytes. |
| Nulls | Use JSON `null` for optional missing values. Never omit optional fields from response. |
| Booleans | JSON `true`/`false`. Never `"true"`/`"false"` strings. |
| Numbers | Standard JSON numbers. Floats use `.` decimal separator. `0.94` not `"0.94"`. |
| Empty arrays | `[]` not `null` for empty lists. |
| Enum values | Lowercase strings: `"vedic"` not `"VEDIC"` or `"Vedic"`. |

### 10.2 FastAPI Response Model Configuration

```python
# Ensure consistent null handling and no extra fields in responses

class QueryResponse(BaseModel):
    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "query_id": "q_7f3a9b2c-...",
                "answer": "Saturn in the 7th house...",
                # ... full example
            }
        }
    }
```

---

## 11. Pagination Strategy

### 11.1 Offset-Based Pagination

All list endpoints use **offset-based pagination** for v1. Cursor-based pagination is planned for v2 when lists exceed 10,000 items.

**Parameters:**

| Parameter | Type | Default | Max | Description |
|-----------|------|---------|-----|-------------|
| `limit` | integer | 20 | 100 | Records per page |
| `offset` | integer | 0 | — | Starting position (0-indexed) |
| `sort_by` | string | varies | — | Sort column name |
| `sort_dir` | string | `desc` | — | `asc` or `desc` |

**Paginated response envelope:**

```json
{
    "items": [ ... ],
    "total": 47,
    "limit": 20,
    "offset": 0,
    "pages": 3
}
```

**`pages` calculation:** `math.ceil(total / limit)`

**Fetching all pages:**

```python
# Client-side pattern for fetching all books
offset = 0
limit = 100
all_books = []
while True:
    response = client.get(f"/v1/admin/books?limit={limit}&offset={offset}")
    data = response.json()
    all_books.extend(data["items"])
    if offset + limit >= data["total"]:
        break
    offset += limit
```

### 11.2 Endpoints Supporting Pagination

| Endpoint | Default Limit | Max Limit | Sort Options |
|----------|--------------|-----------|--------------|
| `GET /v1/admin/books` | 20 | 100 | `created_at`, `title`, `chunk_count`, `tradition` |

---

## 12. Observability & Logging

### 12.1 Request ID Propagation

Every request is assigned a unique `request_id`:
1. **Client-provided:** If `X-Request-ID` header is present in the request, it is used as-is.
2. **Server-generated:** If absent, the server generates a UUID4.

The `request_id` is:
- Injected into all structured log events for the lifetime of the request
- Returned in every response via the `X-Request-ID` header
- Included in all error response bodies

```python
# packages/akre-common/src/akre_common/middleware.py

class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        structlog.contextvars.bind_contextvars(request_id=request_id)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        structlog.contextvars.clear_contextvars()
        return response
```

### 12.2 Structured Request Log Events

```python
# Logged at the start of every request
logger.info(
    "http.request",
    method=request.method,
    path=request.url.path,
    query_string=str(request.query_params),
    client_ip=request.client.host,
    user_agent=request.headers.get("user-agent"),
    api_key_id=str(key_record.api_key_id) if key_record else None,
)

# Logged at the end of every request
logger.info(
    "http.response",
    method=request.method,
    path=request.url.path,
    status_code=response.status_code,
    latency_ms=elapsed_ms,
    response_size_bytes=int(response.headers.get("content-length", 0)),
)
```

### 12.3 OpenTelemetry Trace Context

All requests carry distributed trace context via the W3C `traceparent` header:

```http
traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
```

The `RequestIDMiddleware` propagates this context to all downstream service calls (Pinecone, OpenAI, Redis). Traces are visible in Jaeger (development) and AWS X-Ray (staging/production).

### 12.4 Response Headers

Every response includes:

```http
X-Request-ID: req_7f3a9b2c-d4e5-6f7a-8b9c-0d1e2f3a4b5c
X-Response-Time-Ms: 2840
X-API-Version: 1.0.0
Content-Type: application/json; charset=utf-8
```

---

## 13. Security Considerations

### 13.1 API Key Security

```python
# Key generation: cryptographically secure
import secrets
raw_key = f"akre_{secrets.token_urlsafe(32)}"

# Storage: only SHA-256 hash
import hashlib
key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

# Comparison: constant-time to prevent timing attacks
import hmac
def verify_key(raw_key: str, stored_hash: str) -> bool:
    computed_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    return hmac.compare_digest(computed_hash, stored_hash)
```

### 13.2 Input Sanitisation

**Query text sanitisation:**

```python
import re

BLOCKED_UNICODE = re.compile(
    r"[\u202e\u202b\u200f\u200e\u2066\u2067\u2068\u2069"
    r"\x00-\x08\x0b\x0c\x0e-\x1f]"
)

def sanitise_text(text: str) -> str:
    """Remove control characters and Unicode bidirectional override marks."""
    return BLOCKED_UNICODE.sub("", text).strip()
```

**File upload sanitisation:**

```python
import magic

ALLOWED_MIMES = frozenset([
    "image/png", "image/jpeg", "image/webp",
    "image/tiff", "application/pdf",
])

async def validate_upload(content: bytes, max_bytes: int) -> str:
    if len(content) > max_bytes:
        raise FileTooLargeError(max_bytes=max_bytes, received_bytes=len(content))
    detected_mime = magic.from_buffer(content[:2048], mime=True)
    if detected_mime not in ALLOWED_MIMES:
        raise UnsupportedFileTypeError(
            received_type=detected_mime,
            allowed_types=list(ALLOWED_MIMES),
        )
    return detected_mime
```

### 13.3 Prompt Injection Mitigation

```python
# 1. User input is never concatenated directly into the system prompt.
#    The system prompt is a hardcoded versioned file.
# 2. User input appears only in the "user" message role, after context chunks.
# 3. Context chunks are labelled: "[Book Title, Chapter]: {text}"
#    This semantic distance reduces injection effectiveness.
# 4. Temperature=0.1 reduces model creativity and resistance to override attempts.
# 5. Sanitise RTL override characters before passing to LLM.

def build_user_message(query: str, chunks: list[ScoredChunk]) -> str:
    # Sanitise query before injection
    safe_query = sanitise_text(query)

    context = "\n\n---\n\n".join(
        f"[{c.book_title}, {c.section_title or 'Unknown Section'}]:\n{c.text}"
        for c in chunks
    )
    return f"Question: {safe_query}\n\n{context}\n\nAnswer using only the excerpts above:"
```

### 13.4 TLS and Transport Security

- All external endpoints are served over HTTPS (TLS 1.3 minimum, TLS 1.2 as fallback)
- HTTP is rejected at the API gateway level with a 301 redirect to HTTPS
- HTTP Strict Transport Security (HSTS) header is set: `Strict-Transport-Security: max-age=31536000; includeSubDomains`
- Self-signed certificates are never used in staging or production
- Internal service-to-service traffic within the Kubernetes cluster uses mTLS (Istio service mesh) in production

### 13.5 CORS Policy

AKRE is a backend-only system. The API does not serve web browsers directly. CORS is disabled:

```python
# CORSMiddleware is configured with empty allow_origins — no cross-origin access
app.add_middleware(
    CORSMiddleware,
    allow_origins=[],
    allow_credentials=False,
    allow_methods=[],
    allow_headers=[],
)
```

If a web frontend is added in the future, CORS should be configured with an explicit allowlist, never `allow_origins=["*"]`.

---

## 14. Versioning Strategy

### 14.1 URL Versioning

All endpoints are prefixed with `/v1/`. The version number is part of the URL path — not a header or query parameter.

```
/v1/query          ← Current stable
/v2/query          ← Future; introduced when breaking changes are needed
```

**Header-based versioning is NOT used** — URL versioning is explicit, cacheable, and visible in server logs.

### 14.2 Breaking vs Non-Breaking Changes

| Change Type | v1 Stability Impact | Procedure |
|------------|--------------------|-|
| Adding optional request field | Non-breaking | Deploy directly to v1 |
| Adding optional response field | Non-breaking | Deploy directly to v1 |
| Adding new endpoint | Non-breaking | Deploy directly to v1 |
| Removing response field | **Breaking** | Introduce in v2; deprecate v1 field first |
| Changing field type or semantics | **Breaking** | Introduce in v2 |
| Removing endpoint | **Breaking** | 6-month deprecation notice; remove in v2 |
| Changing error codes | **Breaking** | 3-month deprecation notice; update in v2 |

### 14.3 Deprecation Process

1. Add `X-Deprecated: true` response header to deprecated endpoints
2. Add deprecation notice to OpenAPI description
3. Log a warning for every request to deprecated endpoints
4. Notify API consumers via changelog
5. Remove after minimum 6-month notice period

### 14.4 v1 Stability Commitment

Once AKRE v1.0 is released, the `/v1/` endpoints will remain stable and backward-compatible indefinitely. New features are added as optional fields. Breaking changes always go to `/v2/`.

---

## 15. OpenAPI Specification

### 15.1 Auto-Generated Documentation

FastAPI generates a fully compliant OpenAPI 3.1 specification automatically from route decorators, Pydantic models, and docstrings. Documentation is served at:

| Environment | Swagger UI | ReDoc | OpenAPI JSON |
|-------------|-----------|-------|--------------|
| Development | `http://localhost:8001/docs` | `http://localhost:8001/redoc` | `http://localhost:8001/openapi.json` |
| Staging | `https://api-staging.akre.example.com/docs` | `/redoc` | `/openapi.json` |
| Production | Disabled (access via IP allowlist only) | Disabled | Disabled |

**Production docs are disabled** for security. The OpenAPI JSON is exported during CI and served internally via an internal documentation portal.

### 15.2 Endpoint Documentation Requirements

Every route decorator must include:

```python
@router.post(
    "/query",
    response_model=QueryResponseSchema,
    status_code=200,
    summary="Submit astrology text query",              # Short; appears in sidebar
    description=(                                       # Markdown; appears in expanded view
        "Submit a natural language astrology question...\n\n"
        "**Note:** Responses always include `confidence` and `fallback` fields..."
    ),
    tags=["Query"],                                     # Groups endpoints in docs sidebar
    operation_id="submit_text_query",                   # Unique; used for client SDK generation
    responses={                                         # Non-200 responses documented
        200: {"model": QueryResponseSchema},
        401: {"model": ErrorResponse, "description": "Invalid or missing API key"},
        422: {"model": ErrorResponse, "description": "Validation failed"},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded"},
        503: {"model": ErrorResponse, "description": "LLM or vector DB unavailable"},
    },
)
```

### 15.3 Pydantic Field Documentation Requirements

All Pydantic model fields must include `description=` and `examples=`:

```python
query: str = Field(
    ...,
    min_length=3,
    max_length=2000,
    description="Natural language astrology question. Must contain at least 3 alphabetic characters.",
    examples=["What does Saturn in the 7th house indicate for marriage?"],
)
```

### 15.4 OpenAPI Tags Configuration

```python
# services/query-service/src/query_service/main.py

app = FastAPI(
    openapi_tags=[
        {
            "name": "Query",
            "description": "Submit text queries to the astrology knowledge base.",
        },
        {
            "name": "Health",
            "description": "Service health and readiness probes for Kubernetes.",
        },
    ]
)
```

---

## 16. Future API Extensions

### 16.1 Feedback API

Allow consumers to rate the quality of answers. This data feeds into the evaluation pipeline and reranker fine-tuning:

```
POST /v1/feedback
{
    "query_id": "q_7f3a9b2c-...",
    "rating": 1,                   // 1=helpful, 0=not helpful, -1=incorrect
    "comment": "Answer was accurate but missed the timing aspect",
    "source_ids_helpful": ["550e8400-..."],    // Specific sources that helped
    "source_ids_unhelpful": []
}
```

### 16.2 Evaluation API

Internal endpoints for triggering and retrieving evaluation runs:

```
POST /v1/internal/eval/run          // Trigger evaluation on a dataset
GET  /v1/internal/eval/results      // List evaluation run results
GET  /v1/internal/eval/results/{id} // Get single evaluation result
```

### 16.3 Knowledge Graph API (v2)

Query the concept relationship graph built from corpus analysis:

```
GET /v2/graph/concepts/{concept}         // Get relationships for a concept
GET /v2/graph/path?from=saturn&to=marriage  // Find concept path
POST /v2/graph/expand                    // Expand query using graph traversal
```

### 16.4 Streaming Response API (v2)

Stream LLM tokens as they are generated — reduces perceived latency for interactive use cases:

```
POST /v2/query/stream
Content-Type: application/json
Accept: text/event-stream

// Response: Server-Sent Events
data: {"token": "Saturn "}
data: {"token": "in the "}
data: {"token": "7th house "}
...
data: {"sources": [...], "confidence": "high", "done": true}
```

### 16.5 Batch Query API (v2)

Submit multiple queries in a single request for bulk processing:

```
POST /v2/query/batch
{
    "queries": [
        {"query": "Saturn 7th house", "filters": {"tradition": "vedic"}},
        {"query": "Jupiter 9th house", "filters": {"tradition": "vedic"}}
    ]
}
```

### 16.6 Knowledge Base Statistics API

Expose corpus coverage metrics:

```
GET /v1/admin/stats
{
    "total_books": 47,
    "total_chunks": 84520,
    "total_vectors": 84520,
    "traditions": {
        "vedic":       {"books": 28, "chunks": 62000},
        "western":     {"books": 12, "chunks": 15000},
        "hellenistic": {"books": 7,  "chunks": 7520}
    },
    "last_ingestion": "2026-03-14T12:08:32Z"
}
```

---

## Appendix A: FastAPI Implementation Patterns

### A.1 Complete Router Pattern

```python
# services/{service}/src/{service}/routers/{resource}.py

from fastapi import APIRouter, Depends, Path, Query
from akre_common.auth import require_api_key, APIKeyRecord
from akre_common.logging import get_logger
from ..dependencies import get_pipeline, get_db
from ..schemas import RequestSchema, ResponseSchema

router = APIRouter(
    prefix="",        # Prefix added in main.py via include_router(router, prefix="/v1")
    tags=["Query"],   # OpenAPI grouping
)
logger = get_logger("{service-name}")


@router.post(
    "/query",
    response_model=ResponseSchema,
    status_code=200,
    summary="...",
    description="...",
    operation_id="...",
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def handle_resource(
    body: RequestSchema,                          # Pydantic auto-validates
    pipeline = Depends(get_pipeline),              # DI singleton
    key: APIKeyRecord = Depends(require_api_key("query")),  # Auth
) -> ResponseSchema:
    # 1. Log incoming request (structured, no PII)
    logger.info("event.received", field=body.some_field)
    # 2. Call service/pipeline (business logic NOT in router)
    result = await pipeline.run(body.field, body.other_field)
    # 3. Log completion
    logger.info("event.completed", result_field=result.some_field)
    # 4. Return typed response
    return ResponseSchema.model_validate(result.model_dump())
```

### A.2 Dependency Injection Pattern

```python
# services/{service}/src/{service}/dependencies.py

from functools import lru_cache
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from akre_core.pipeline.rag_pipeline import RAGPipeline
from .config import ServiceSettings

_pipeline: RAGPipeline | None = None


def get_settings() -> ServiceSettings:
    # lru_cache on the call site — call get_settings() each time, cached result
    return ServiceSettings()


async def get_pipeline() -> RAGPipeline:
    """Module-level singleton. Instantiated once in lifespan, reused per request."""
    global _pipeline
    if _pipeline is None:
        raise RuntimeError("Pipeline not initialised. Check lifespan startup.")
    return _pipeline


async def get_db() -> AsyncSession:
    """Per-request DB session. Closed after handler returns."""
    async with session_factory() as session:
        yield session
```

---

## Appendix B: Complete Endpoint Reference

| Method | Path | Service | Auth Scope | Description |
|--------|------|---------|-----------|-------------|
| `POST` | `/v1/query` | query-service | query | Submit text query |
| `GET` | `/v1/query/{query_id}` | query-service | query | Retrieve past query |
| `GET` | `/v1/health` | query-service | none | Liveness probe |
| `GET` | `/v1/health/ready` | query-service | none | Readiness probe |
| `GET` | `/metrics` | query-service | none | Prometheus metrics |
| `POST` | `/v1/query/image` | image-service | query | Submit image query |
| `GET` | `/v1/health` | image-service | none | Liveness probe |
| `GET` | `/v1/health/ready` | image-service | none | Readiness probe |
| `GET` | `/metrics` | image-service | none | Prometheus metrics |
| `POST` | `/v1/admin/ingest` | ingestion-service | admin | Upload book |
| `GET` | `/v1/admin/jobs/{job_id}` | ingestion-service | admin | Get job status |
| `GET` | `/v1/admin/books` | ingestion-service | admin | List books |
| `GET` | `/v1/admin/books/{book_id}` | ingestion-service | admin | Get book detail |
| `DELETE` | `/v1/admin/books/{book_id}` | ingestion-service | admin | Delete book |
| `POST` | `/v1/admin/books/{book_id}/reingest` | ingestion-service | admin | Re-ingest book |
| `GET` | `/v1/health` | ingestion-service | none | Liveness probe |
| `GET` | `/v1/health/ready` | ingestion-service | none | Readiness probe |
| `GET` | `/metrics` | ingestion-service | none | Prometheus metrics |

**Total endpoints: 19** (17 application endpoints + 2 per service × 3 services for health)

---

*End of API_Spec.md*

