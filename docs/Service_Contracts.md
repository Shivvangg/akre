# Service_Contracts.md — AKRE Backend Service Contract Specification

**Document:** Service Contract Specification  
**System:** Astrology Knowledge Retrieval Engine (AKRE)  
**Repository:** ml-practice  
**Version:** 1.0  
**Status:** Approved — AI agents must follow these contracts without deviation  
**Last Updated:** March 2026  
**Audience:** AI coding agents, backend engineers, API consumers, code reviewers

---

> **Purpose of this document:** Every service boundary, API contract, data ownership rule, and interaction pattern for the AKRE backend is defined here. When AI agents implement services, this document is the authoritative source of truth for what each service does, what APIs it exposes, and what data it owns. It eliminates architectural conflicts during AI-Driven Development by making implicit contracts explicit.

---

## Table of Contents

1. [Purpose of Service Contracts](#1-purpose-of-service-contracts)
2. [Service Architecture Overview](#2-service-architecture-overview)
3. [Service Interaction Model](#3-service-interaction-model)
4. [Standard API Contract](#4-standard-api-contract)
5. [Auth Service Contract](#5-auth-service-contract)
6. [Ingestion Service Contract](#6-ingestion-service-contract)
7. [Retrieval Service Contract](#7-retrieval-service-contract)
8. [Query Service Contract](#8-query-service-contract)
9. [Evaluation Service Contract](#9-evaluation-service-contract)
10. [Worker Task Contracts](#10-worker-task-contracts)
11. [Data Ownership Rules](#11-data-ownership-rules)
12. [Error Handling Contracts](#12-error-handling-contracts)
13. [Versioning Strategy](#13-versioning-strategy)
14. [Service Dependency Rules](#14-service-dependency-rules)
15. [Security Contracts](#15-security-contracts)
16. [Observability Requirements](#16-observability-requirements)
17. [Service Expansion Strategy](#17-service-expansion-strategy)

---

## 1. Purpose of Service Contracts

### 1.1 What Is a Service Contract?

A service contract is a written agreement defining:
- **What a service is responsible for** — its bounded domain
- **What APIs it exposes** — exact endpoints, request schemas, response schemas
- **What data it owns** — which database tables and storage objects it controls
- **What it must never do** — explicit prohibitions that prevent cross-service coupling

In a microservice-style architecture, services are developed independently — often by different agents or engineers in different sessions. Without explicit contracts, independently developed services drift: one service queries another service's tables directly, two services implement the same logic differently, or a new service breaks an existing one by changing shared infrastructure.

### 1.2 Why Contracts Are Critical for AI-Driven Development

AI agents have no memory across sessions. A contract makes implicit agreements explicit. An agent implementing the Ingestion Service cannot accidentally reach into the Query Service's responsibilities, because this document clearly delineates each service's domain.

Contracts enable:

| Benefit | How |
|---------|-----|
| **Clear responsibility** | Each service knows exactly what it owns and what it doesn't |
| **Consistent APIs** | All agents follow the same endpoint patterns, status codes, and schemas |
| **Safe integration** | Services know what to expect from each other before implementation begins |
| **Conflict prevention** | Two agents cannot simultaneously claim ownership of the same data or logic |
| **Reviewability** | Code review can verify implementation matches the contract |

### 1.3 Enforcement

Contracts are enforced by:
1. This document — read before implementing any service
2. `AI_Development_Guidelines.md` — architectural rules that complement contracts
3. Pull request review checklist (`AI_Development_Guidelines.md §15`)
4. CI/CD pipeline — contract violations detectable via linting and type checking

---

## 2. Service Architecture Overview

### 2.1 Service Map

```
External API Consumers (mobile apps, integrations, admin tooling)
    │
    │  HTTPS through API Gateway
    │
    ├── query_service   (port 8001)   ← Text query answering
    ├── image_service   (port 8002)   ← Image/OCR query answering
    └── ingestion_service (port 8003) ← Knowledge base management (admin)
         └── ingestion_worker (Celery) ← Async document processing

Shared Infrastructure (not services — accessed via core/ libraries)
    ├── PostgreSQL      ← Relational data (books, jobs, chunks, logs, keys)
    ├── Pinecone        ← Vector embeddings (ANN search)
    ├── Redis           ← Embedding cache + Celery broker/backend
    └── AWS S3          ← Binary file storage (PDFs, images, chunk text)
```

### 2.2 Service Responsibilities at a Glance

| Service | Primary Domain | Who Uses It |
|---------|---------------|-------------|
| **query_service** | Accept user questions, orchestrate RAG pipeline, return grounded answers | External API consumers (query scope) |
| **image_service** | Accept image uploads, run OCR, feed extracted text into RAG pipeline | External API consumers (query scope) |
| **ingestion_service** | Admin API for uploading books, tracking ingestion jobs, managing books | Admin API consumers only |
| **ingestion_worker** | Async execution of the ingestion pipeline stages (OCR, chunk, embed, index) | Invoked by ingestion_service via Celery |

> **Note on Auth:** Authentication in AKRE is stateless API-key-based, enforced via the `core/auth/middleware.py` dependency in every service. There is no separate Auth Service process — auth logic is a shared library, not a deployed service.

### 2.3 Service File Locations

```
backend/
  services/
    query_service/      # POST /v1/query, GET /v1/query/{id}, GET /v1/health
    image_service/      # POST /v1/query/image, GET /v1/health
    ingestion_service/  # POST /v1/admin/ingest, GET /v1/admin/jobs, etc.
  workers/
    celery_app.py       # Celery instance
    ingest_task.py      # @task: ingest_book()
    pipeline/           # Stage implementations (pdf_extractor, ocr, chunk, embed, index)
```

---

## 3. Service Interaction Model

### 3.1 Communication Rules

**[MUST]** Services communicate with external consumers via their REST APIs (HTTP/JSON).

**[MUST]** Services communicate with the ingestion worker via Celery task queues (Redis broker).

**[NEVER]** Service A calls Service B's internal API (e.g., query_service does not call ingestion_service's REST API). Services interact only through shared infrastructure (PostgreSQL, Pinecone, Redis, S3) accessed via `core/` library functions.

**[NEVER]** A service imports from another service's `services/` directory. `query_service` must not `from services.ingestion_service import ...`.

**[NEVER]** A service queries a PostgreSQL table owned by another service. `query_service` reads `query_logs` (its own table) and `chunk_metadata` (for source attribution) but never modifies `books` or `ingestion_jobs` — those are owned by `ingestion_service`.

### 3.2 Infrastructure Interaction Rules

```
Service ──── reads/writes ────► PostgreSQL
    Access via: core/database/ + repositories/ only
    Rule: No raw SQL outside repositories/

Service ──── reads/writes ────► Pinecone
    Access via: rag/retrieval/vector_store.py (AbstractVectorStore) only
    Rule: Never call Pinecone SDK directly outside vector_store.py

Service ──── reads/writes ────► Redis
    Access via: core/ or rag/embedding/cache.py only
    Rule: Never call Redis client directly in a router or task

Service ──── reads/writes ────► S3
    Access via: core/ storage module only
    Rule: Never call boto3/s3 directly in a router

ingestion_service ── enqueues ──► Celery queue (Redis broker)
    Access via: task.delay() or task.apply_async() only
    Rule: Never call worker code directly (synchronous) from service
```

### 3.3 Interaction Diagram

```
External Consumer
    │
    │ POST /v1/query
    ▼
query_service (FastAPI)
    │                          reads chunk text for attribution
    ├── repositories/ ─────────────────────────────── PostgreSQL (chunk_metadata)
    │                                                  PostgreSQL (query_logs — writes)
    │
    ├── rag/pipeline.py
    │       ├── rag/embedding/ ─────────────────────── Redis (embedding cache)
    │       │                  ─────────────────────── GPU embedding endpoint (HTTP)
    │       ├── rag/retrieval/ ─────────────────────── Pinecone (ANN search)
    │       ├── rag/reranking/ ─────────────────────── GPU reranker endpoint (HTTP)
    │       └── rag/generation/ ────────────────────── OpenAI API (HTTP)
    │
    └── Response → External Consumer


External Admin
    │
    │ POST /v1/admin/ingest (multipart: PDF + metadata)
    ▼
ingestion_service (FastAPI)
    │
    ├── S3 upload ─────────────────────────────────── S3
    ├── repositories/ ─────────────────────────────── PostgreSQL (books, ingestion_jobs — writes)
    └── ingest_book.delay() ────────────────────────► Redis queue (Celery)
                                                           │
                                                     ingestion_worker picks up
                                                           │
                                                           ├── S3 (read PDF)
                                                           ├── PaddleOCR (local)
                                                           ├── GPU embedding (HTTP)
                                                           ├── Pinecone (upsert vectors)
                                                           └── PostgreSQL (chunk_metadata, jobs — writes)
```

---

## 4. Standard API Contract

### 4.1 Base URL Structure

```
Production:   https://api.akre.example.com/v1/{resource}
Staging:      https://api-staging.akre.example.com/v1/{resource}
Development:  http://localhost:{port}/v1/{resource}
```

All endpoints are prefixed with `/v1/`. See §13 for versioning rules.

### 4.2 Universal Request Requirements

```http
Content-Type: application/json         # Required for JSON endpoints
X-API-Key: akre_<key>                  # Required on all endpoints except /metrics and /v1/health*
X-Request-ID: <uuid>                   # Optional; server generates one if absent
```

### 4.3 Success Response Structure

Every successful response is a **typed Pydantic model** serialised to JSON. The schema varies per endpoint but always follows these rules:

- Field names are `snake_case`
- Timestamps are ISO 8601 UTC strings: `"2026-03-14T12:00:00Z"`
- UUIDs are lowercase hyphenated strings: `"550e8400-e29b-41d4-a716-446655440000"`
- Optional absent values are `null`, never omitted
- Empty collections are `[]`, never `null`
- Enum values are lowercase strings: `"vedic"`, `"completed"`, `"high"`

**Example — query response:**

```json
{
    "query_id":        "q_7f3a9b2c-d4e5-6f7a-8b9c-0d1e2f3a4b5c",
    "answer":          "Saturn in the 7th house indicates delays in marriage...",
    "sources":         [
        {
            "chunk_id":       "550e8400-e29b-41d4-a716-446655440001",
            "book_title":     "Brihat Parasara Hora Shastra",
            "section_title":  "Effects of Saturn in Houses",
            "page_number":    187,
            "text_preview":   "When Saturn occupies the seventh house...",
            "relevance_score": 0.94
        }
    ],
    "confidence":      "high",
    "fallback":        false,
    "sources_count":   1,
    "latency_ms":      2840,
    "citation_warning": false
}
```

### 4.4 Error Response Structure

All errors from all services use this exact envelope. No service may use a different error shape:

```json
{
    "error": {
        "code":       "VALIDATION_ERROR",
        "message":    "Request validation failed.",
        "request_id": "req_abc123",
        "detail":     [
            {"field": "query", "issue": "String should have at least 3 characters", "input": "hi"}
        ]
    }
}
```

```python
# core/errors/exceptions.py — the canonical definition

class ErrorDetail(BaseModel):
    code:       str           # UPPER_SNAKE_CASE
    message:    str           # Human-readable; safe to expose to API consumers
    request_id: str           # From X-Request-ID header
    detail:     object | None # Field errors, retry info, etc.

class ErrorResponse(BaseModel):
    error: ErrorDetail
```

### 4.5 Standard Response Headers

Every response from every service includes:

```http
Content-Type: application/json; charset=utf-8
X-Request-ID: <uuid>
X-Response-Time-Ms: <integer>
X-API-Version: 1.0.0
```

Rate-limited responses additionally include:

```http
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 0
Retry-After: 45
```

---

## 5. Auth Service Contract

### 5.1 Architecture Note

AKRE does not run a separate Auth Service process. Authentication is **stateless API-key-based**, implemented as a reusable FastAPI dependency in `core/auth/middleware.py`. This dependency is consumed by every service's routers.

This design was chosen because:
- A separate auth service would add a network hop to every request
- Stateless key-based auth does not require session management
- Embedding auth logic in `core/` makes it consistent across all services

### 5.2 Auth Responsibility Boundary

| Responsibility | Owner | Location |
|---------------|-------|----------|
| Generate API key | `ingestion_service` admin endpoint | `POST /v1/admin/keys` |
| Store key hash | PostgreSQL `api_keys` table | Owned by `ingestion_service` |
| Validate key on request | Shared middleware | `core/auth/middleware.py` |
| Rate limit per key | Shared middleware | `core/auth/middleware.py` + Redis |
| Revoke key | `ingestion_service` admin endpoint | `DELETE /v1/admin/keys/{id}` |

### 5.3 API Key Lifecycle Endpoints

These endpoints are part of `ingestion_service` (admin scope required):

#### POST /v1/admin/keys — Create API Key

```http
POST /v1/admin/keys
Content-Type: application/json
X-API-Key: akre_<admin_key>

{
    "label":                "Production iOS App",
    "scope":                "query",
    "rate_limit_per_minute": 100
}
```

**Response 201:**

```json
{
    "api_key_id":           "550e8400-e29b-41d4-a716-446655440000",
    "raw_key":              "akre_AbCdEfGh...",
    "key_prefix":           "akre_AbC",
    "scope":                "query",
    "rate_limit_per_minute": 100,
    "created_at":           "2026-03-14T12:00:00Z",
    "warning":              "Save this key now. It will not be shown again."
}
```

> `raw_key` is returned **once only** at creation. It is never stored and never returned again.

#### GET /v1/admin/keys — List Keys

```http
GET /v1/admin/keys?scope=query&is_active=true&limit=20&offset=0
X-API-Key: akre_<admin_key>
```

**Response 200:**

```json
{
    "items": [
        {
            "api_key_id":   "550e8400-...",
            "key_prefix":   "akre_AbC",
            "scope":        "query",
            "label":        "Production iOS App",
            "is_active":    true,
            "last_used_at": "2026-03-14T11:58:00Z",
            "created_at":   "2026-03-01T09:00:00Z",
            "revoked_at":   null
        }
    ],
    "total": 12,
    "limit": 20,
    "offset": 0,
    "pages": 1
}
```

#### DELETE /v1/admin/keys/{api_key_id} — Revoke Key

```http
DELETE /v1/admin/keys/550e8400-e29b-41d4-a716-446655440000
X-API-Key: akre_<admin_key>
```

**Response 200:**

```json
{
    "api_key_id": "550e8400-...",
    "status":     "revoked",
    "revoked_at": "2026-03-14T12:05:00Z"
}
```

### 5.4 Authentication Middleware Contract

```python
# core/auth/middleware.py — shared across all services

def require_api_key(required_scope: str = "query"):
    """
    FastAPI dependency factory for API key validation.
    Returns the APIKeyRecord if valid; raises AKREException otherwise.

    Usage in routers:
        key: APIKeyRecord = Depends(require_api_key("query"))
        key: APIKeyRecord = Depends(require_api_key("admin"))
    """

# Behaviour:
# 1. Read X-API-Key header → compute SHA-256 hash
# 2. Query api_keys WHERE key_hash=hash AND is_active=True
# 3. If not found → raise AuthError (401 INVALID_API_KEY)
# 4. If scope mismatch → raise ScopeError (403 INSUFFICIENT_SCOPE)
# 5. Check rate limit in Redis → raise RateLimitError (429) if exceeded
# 6. Update last_used_at async (fire-and-forget; does not block request)
# 7. Return APIKeyRecord for use in handler
```

---

## 6. Ingestion Service Contract

### 6.1 Responsibilities

The `ingestion_service` is the **sole owner** of the knowledge base management surface. It is the only service that:

- Accepts book uploads from admin clients
- Creates and tracks ingestion jobs
- Triggers asynchronous processing via Celery
- Exposes job status and book listing for admin monitoring
- Deletes books and their associated vector data

### 6.2 Endpoint Inventory

| Method | Path | Description | Scope |
|--------|------|-------------|-------|
| POST | `/v1/admin/ingest` | Upload book, queue ingestion | admin |
| GET | `/v1/admin/jobs/{job_id}` | Get job status | admin |
| GET | `/v1/admin/jobs` | List recent jobs | admin |
| GET | `/v1/admin/books` | List books with pagination | admin |
| GET | `/v1/admin/books/{book_id}` | Get book detail | admin |
| DELETE | `/v1/admin/books/{book_id}` | Soft-delete book + queue cleanup | admin |
| POST | `/v1/admin/books/{book_id}/reingest` | Re-trigger ingestion | admin |
| POST | `/v1/admin/keys` | Create API key | admin |
| GET | `/v1/admin/keys` | List API keys | admin |
| DELETE | `/v1/admin/keys/{id}` | Revoke API key | admin |
| GET | `/v1/health` | Liveness probe | none |
| GET | `/v1/health/ready` | Readiness probe | none |

### 6.3 POST /v1/admin/ingest — Upload Book

**Request:** `multipart/form-data`

| Field | Type | Required | Constraints |
|-------|------|----------|-------------|
| `file` | File | Yes | `application/pdf`; max 500MB; validated with python-magic |
| `title` | string | Yes | 1–500 chars |
| `tradition` | string | Yes | `vedic`\|`western`\|`chinese`\|`hellenistic`\|`tamil`\|`arabic`\|`tibetan` |
| `author` | string | No | max 500 chars |
| `language` | string | No | ISO 639-1 two-letter code; default `"en"` |
| `source_type` | string | No | `book`\|`manuscript`\|`article`\|`commentary`; default `"book"` |
| `publication_year` | integer | No | -5000 to 2030 |
| `description` | string | No | max 2000 chars |
| `tags` | JSON string | No | JSON array of strings |

**Response 202 Accepted:**

```json
{
    "job_id":           "job_550e8400-e29b-41d4-a716-446655440000",
    "book_id":          "book_6ba7b810-9dad-11d1-80b4-00c04fd430c8",
    "status":           "queued",
    "estimated_pages":  420,
    "message":          "Book uploaded. Ingestion started asynchronously.",
    "links": {
        "job_status":   "/v1/admin/jobs/job_550e8400-...",
        "book_detail":  "/v1/admin/books/book_6ba7b810-..."
    }
}
```

**Error Responses:**

| Status | Code | Condition |
|--------|------|-----------|
| 401 | `INVALID_API_KEY` | Missing or invalid key |
| 403 | `INSUFFICIENT_SCOPE` | Non-admin key |
| 413 | `FILE_TOO_LARGE` | PDF > 500MB |
| 415 | `UNSUPPORTED_FILE_TYPE` | Not a PDF |
| 422 | `VALIDATION_ERROR` | Missing required fields |

### 6.4 GET /v1/admin/jobs/{job_id} — Job Status

**Response 200:**

```json
{
    "job_id":                    "job_550e8400-...",
    "book_id":                   "book_6ba7b810-...",
    "status":                    "running",
    "stage":                     "embedding",
    "progress_percentage":       72.5,
    "pages_total":               420,
    "pages_processed":           304,
    "chunks_created":            1240,
    "vectors_upserted":          1100,
    "error_message":             null,
    "error_stage":               null,
    "retry_count":               0,
    "worker_id":                 "celery@worker-pod-abc123",
    "started_at":                "2026-03-14T12:00:00Z",
    "finished_at":               null,
    "created_at":                "2026-03-14T11:59:45Z",
    "estimated_remaining_seconds": 180
}
```

**Job status values:** `queued` | `running` | `completed` | `failed` | `cancelled`

**Stage values:** `upload` | `extraction` | `cleaning` | `chunking` | `embedding` | `indexing` | `completed` | `null` (when queued)

### 6.5 GET /v1/admin/books — List Books

**Query Parameters:**

| Parameter | Type | Default | Options |
|-----------|------|---------|---------|
| `tradition` | string | all | any valid tradition value |
| `status` | string | all | `pending`\|`processing`\|`completed`\|`failed` |
| `language` | string | all | ISO 639-1 code |
| `limit` | integer | 20 | 1–100 |
| `offset` | integer | 0 | ≥ 0 |
| `sort_by` | string | `created_at` | `created_at`\|`title`\|`chunk_count` |
| `sort_dir` | string | `desc` | `asc`\|`desc` |

**Response 200:**

```json
{
    "items": [
        {
            "id":               "book_6ba7b810-...",
            "title":            "Brihat Parasara Hora Shastra",
            "author":           "Parasara",
            "tradition":        "vedic",
            "language":         "en",
            "source_type":      "manuscript",
            "publication_year": -200,
            "page_count":       420,
            "chunk_count":      1684,
            "ingestion_status": "completed",
            "tags":             ["classical", "predictive"],
            "created_at":       "2026-03-14T11:59:45Z",
            "updated_at":       "2026-03-14T12:08:32Z"
        }
    ],
    "total":  47,
    "limit":  20,
    "offset": 0,
    "pages":  3
}
```

### 6.6 DELETE /v1/admin/books/{book_id} — Delete Book

**Response 200 (soft delete accepted):**

```json
{
    "book_id":                   "book_6ba7b810-...",
    "status":                    "deletion_queued",
    "message":                   "Book soft-deleted. Vector and file cleanup running asynchronously.",
    "cleanup_job_id":            "cleanup_7c9e6679-...",
    "hard_delete_scheduled_at":  "2026-04-13T12:08:32Z"
}
```

**Response 409 Conflict (active job running):**

```json
{
    "error": {
        "code":       "RESOURCE_LOCKED",
        "message":    "Book cannot be deleted while an ingestion job is running.",
        "request_id": "req_abc123",
        "detail":     {"active_job_id": "job_550e8400-..."}
    }
}
```

---

## 7. Retrieval Service Contract

### 7.1 Architecture Note

There is no separate **Retrieval Service process** in AKRE v1. Retrieval logic lives in `rag/retrieval/` and is consumed directly by `query_service` and `image_service` via `RAGPipeline.run()`. This avoids an extra network hop for every user query.

This contract defines the **internal interface** of the retrieval module — used by AI agents implementing the `rag/retrieval/` package and by services that consume it.

### 7.2 Retrieval Module Responsibilities

- Accept a query vector and optional metadata filters
- Execute ANN search against the appropriate Pinecone namespace(s)
- Return top-K candidate chunks with vector similarity scores
- Pass candidates to the reranker (not part of retrieval — see §8)
- Translate `QueryFilters` Pydantic model into Pinecone filter dict

### 7.3 AbstractVectorStore Interface Contract

```python
# rag/retrieval/vector_store.py

class AbstractVectorStore(ABC):
    """
    Every vector store implementation must implement all three methods.
    No service or module may call the Pinecone SDK directly outside this class.
    """

    @abstractmethod
    async def search(
        self,
        vector:    list[float],
        top_k:     int = 20,
        filters:   dict | None = None,
        namespace: str | None = None,
    ) -> list[ScoredChunk]:
        """
        Execute ANN search. Returns up to top_k ScoredChunk objects
        sorted by vector_score descending.

        Args:
            vector:    L2-normalised 1024-dim query embedding.
            top_k:     Maximum candidates to return (pre-reranking pool).
            filters:   Pinecone metadata filter dict from build_pinecone_filter().
            namespace: Pinecone namespace (tradition). None = fan-out all.

        Returns:
            List of ScoredChunk sorted by vector_score descending.
        """

    @abstractmethod
    async def upsert_batch(
        self,
        chunks:    list[EmbeddedChunk],
        namespace: str,
    ) -> int:
        """
        Upsert embedded chunks. Returns count of successfully upserted vectors.
        Called only by ingestion_worker — never by query/image services.
        """

    @abstractmethod
    async def delete_by_book(
        self,
        book_id:   str,
        namespace: str,
    ) -> None:
        """
        Delete all vectors for a book from a namespace.
        Called only by ingestion_worker during book deletion/re-ingestion.
        """
```

### 7.4 Metadata Filter Contract

```python
# rag/retrieval/filters.py

class QueryFilters(BaseModel):
    """Metadata filters applied at Pinecone search layer."""
    tradition:  str | None       = None   # Routes to namespace
    planet:     list[str] | None = None   # ["saturn", "mars"]
    house:      list[str] | None = None   # ["7", "10"] — strings not ints
    sign:       list[str] | None = None   # ["capricorn", "scorpio"]
    topic:      list[str] | None = None   # ["marriage", "career"]
    book_name:  str | None       = None


def build_pinecone_filter(filters: QueryFilters | None) -> dict | None:
    """
    Translate QueryFilters into Pinecone metadata filter dict.
    Returns None if no filters are specified.
    Multi-value fields use $in operator.
    Single-value fields use $eq operator.
    Multiple clauses combined with $and.
    """
```

---

## 8. Query Service Contract

### 8.1 Responsibilities

The `query_service` is the **primary consumer-facing service**. It:

- Accepts natural language astrology questions from authenticated API consumers
- Orchestrates the full RAG pipeline via `RAGPipeline.run()`
- Returns grounded answers with source attribution
- Stores every query in `query_logs` for analytics and evaluation
- Retrieves past query results by `query_id`

The `query_service` **does not** implement any RAG logic directly. It delegates entirely to `rag/pipeline.py`.

### 8.2 Endpoint Inventory

| Method | Path | Description | Scope |
|--------|------|-------------|-------|
| POST | `/v1/query` | Submit text query | query |
| GET | `/v1/query/{query_id}` | Retrieve past query result | query |
| GET | `/v1/health` | Liveness probe | none |
| GET | `/v1/health/ready` | Readiness probe | none |
| GET | `/metrics` | Prometheus metrics | none |

### 8.3 POST /v1/query — Submit Text Query

**Request Body Schema: `QueryRequest`**

```json
{
    "query":           "What does Saturn in the 7th house indicate for marriage?",
    "filters": {
        "tradition":   "vedic",
        "planet":      ["saturn"],
        "house":       ["7"],
        "topic":       ["marriage"]
    },
    "top_k":           5,
    "include_sources": true
}
```

**Field Constraints:**

| Field | Type | Required | Constraints |
|-------|------|----------|-------------|
| `query` | string | Yes | 3–2000 chars; ≥3 alphabetic chars; whitespace stripped |
| `filters` | object | No | All filter fields optional; see §7.4 |
| `top_k` | integer | No | 1–20; default 5 |
| `include_sources` | boolean | No | default true |

**Response 200: `QueryResponse`**

```json
{
    "query_id":        "q_7f3a9b2c-d4e5-6f7a-8b9c-0d1e2f3a4b5c",
    "answer":          "Saturn in the 7th house from the ascendant indicates delays...",
    "sources": [
        {
            "chunk_id":        "550e8400-e29b-41d4-a716-446655440001",
            "book_title":      "Brihat Parasara Hora Shastra",
            "author":          "Parasara",
            "tradition":       "vedic",
            "section_title":   "Effects of Saturn in Houses",
            "page_number":     187,
            "text_preview":    "When Saturn occupies the seventh house...",
            "relevance_score": 0.94
        }
    ],
    "confidence":      "high",
    "fallback":        false,
    "sources_count":   1,
    "latency_ms":      2840,
    "citation_warning": false
}
```

**Confidence Values:** `high` | `medium` | `low` | `not_found`

**Fallback Response (confidence = not_found):**

```json
{
    "query_id":     "q_3c9d2e1a-...",
    "answer":       "The answer to this question is not available in the knowledge base.",
    "sources":      [],
    "confidence":   "not_found",
    "fallback":     true,
    "sources_count": 0,
    "latency_ms":   620,
    "citation_warning": false
}
```

> **Important:** HTTP 200 is correct for fallback responses. A fallback is a valid API response — the system successfully determined the answer is not in the knowledge base. HTTP 404 would be incorrect (the endpoint exists; the knowledge does not).

**Error Responses:**

| Status | Code | Condition |
|--------|------|-----------|
| 401 | `INVALID_API_KEY` | Missing/invalid key |
| 422 | `VALIDATION_ERROR` | query < 3 chars, top_k out of range |
| 429 | `RATE_LIMIT_EXCEEDED` | Per-minute limit exceeded |
| 503 | `LLM_UNAVAILABLE` | GPT-4o unreachable after retries |
| 503 | `VECTOR_DB_UNAVAILABLE` | Pinecone unreachable |

### 8.4 GET /v1/query/{query_id} — Retrieve Past Query

**Response 200:** Same shape as `QueryResponse` or `ImageQueryResponse`.

**Response 404:**

```json
{
    "error": {
        "code":       "RESOURCE_NOT_FOUND",
        "message":    "Query 'q_3c9d2e1a-...' not found or older than 90 days.",
        "request_id": "req_abc123",
        "detail":     null
    }
}
```

> Queries are retained for 90 days (see `Data_Model.md §17`). Requests for older IDs return 404.

### 8.5 GET /v1/health/ready — Readiness Probe

```json
{
    "status":  "ready",
    "service": "query-service",
    "version": "1.0.0",
    "checks": {
        "pinecone":          "ok",
        "redis":             "ok",
        "embedding_service": "ok"
    },
    "timestamp": "2026-03-14T12:00:00Z"
}
```

Returns 503 with `"status": "not_ready"` if any check is `"error"`.

---

## 9. Image Service Contract

### 9.1 Responsibilities

The `image_service` extends query capabilities to image inputs:

- Accepts uploaded images (PNG, JPEG, WEBP, TIFF) or image-format PDFs
- Runs the OCR pipeline (ImagePreprocessor → PaddleOCR → Postprocessor)
- Combines OCR-extracted text with optional text_hint
- Feeds combined text into the standard RAG pipeline via `RAGPipeline.run()`
- Returns `ImageQueryResponse` with OCR metadata and the RAG answer

### 9.2 Endpoint Inventory

| Method | Path | Description | Scope |
|--------|------|-------------|-------|
| POST | `/v1/query/image` | Submit image query | query |
| GET | `/v1/health` | Liveness probe | none |
| GET | `/v1/health/ready` | Readiness probe | none |
| GET | `/metrics` | Prometheus metrics | none |

### 9.3 POST /v1/query/image — Submit Image Query

**Request:** `multipart/form-data`

| Field | Type | Required | Constraints |
|-------|------|----------|-------------|
| `image_file` | File | Yes | Max 10MB; PNG/JPEG/WEBP/TIFF/PDF; validated with python-magic |
| `text_hint` | string | No | Max 500 chars; appended to OCR text |
| `filters` | JSON string | No | JSON-encoded QueryFilters |
| `top_k` | integer | No | 1–20; default 5 |

**Response 200: `ImageQueryResponse`**

```json
{
    "query_id":        "q_8e4b1d5f-...",
    "answer":          "Saturn in the 7th bhava causes delays in marriage...",
    "sources":         [...],
    "confidence":      "high",
    "fallback":        false,
    "sources_count":   2,
    "latency_ms":      9240,
    "citation_warning": false,

    "extracted_text":  "Sat urn 7th bhava Shani effects marriage delays spouse",
    "cleaned_text":    "Saturn 7th bhava Shani effects marriage delays spouse",
    "ocr_confidence":  0.83,
    "low_ocr_quality": false,
    "text_hint_used":  true,
    "ocr_latency_ms":  2150
}
```

**OCR Confidence Rules:**

| `ocr_confidence` | `low_ocr_quality` | Behaviour |
|-----------------|-------------------|-----------|
| ≥ 0.70 | false | Normal |
| 0.50–0.69 | false | Normal; logged at WARNING |
| 0.30–0.49 | true | Proceeds; flagged in response |
| < 0.30 (all blocks) | — | Returns 422 `OCR_FAILED` |

### 9.4 GET /v1/health/ready — Image Service Readiness

```json
{
    "status":  "ready",
    "service": "image-service",
    "checks": {
        "pinecone":          "ok",
        "redis":             "ok",
        "embedding_service": "ok",
        "ocr_engine":        "ok"
    }
}
```

---

## 10. Worker Task Contracts

### 10.1 Master Ingestion Task

**Task name:** `ingestion.ingest_book`  
**Queue:** `akre-ingestion`  
**Defined in:** `workers/ingest_task.py`

```python
@celery_app.task(bind=True, name="ingestion.ingest_book", ...)
def ingest_book(
    self,
    job_id:    str,   # UUID string of IngestionJobORM record
    book_id:   str,   # UUID string of BookORM record
    s3_path:   str,   # S3 URI: "s3://akre-documents/books/{book_id}/original.pdf"
    tradition: str,   # Pinecone namespace target
    language:  str,   # ISO 639-1 language code
) -> dict:
    """Returns {"status": "completed", "chunks": int, "vectors": int} on success."""
```

**Idempotency contract:** If `job_id` already has `status == "completed"`, the task logs and returns without repeating any work.

**Progress contract:** Updates `ingestion_jobs.progress_percentage` and `stage` at every pipeline stage boundary.

**Failure contract:** On `max_retries` exhausted, sets `status = "failed"`, `error_message`, `error_stage`, `finished_at`.

### 10.2 Pipeline Stage Contracts

Each pipeline stage is a pure function in `workers/pipeline/`:

#### Stage: PDF Extraction (`pdf_extractor.py`)

```python
def detect_pdf_type(pdf_bytes: bytes) -> Literal["digital", "scanned"]:
    """Samples first 5 pages. Returns "digital" if ≥50% have >50 text chars."""

def extract_digital_pdf(pdf_bytes: bytes) -> list[PageText]:
    """PyMuPDF primary, pdfplumber fallback. Per-page error isolation."""

def rasterise_page(pdf_bytes: bytes, page_number: int, dpi: int = 300) -> bytes:
    """Returns PNG bytes for one page at specified DPI."""
```

#### Stage: OCR (`ocr_processor.py`)

```python
def ocr_page(image_bytes: bytes, page_number: int) -> OCRPageResult:
    """
    Full OCR pipeline: preprocess → PaddleOCR → reading order assembly.
    Returns OCRPageResult with text, blocks, avg_confidence, low_quality flag.
    """
```

#### Stage: Text Cleaning (`text_cleaner.py`)

```python
def clean(
    pages: list[PageText],
    language: str,
    book_metadata: dict,
) -> CleanedDocument:
    """
    Removes headers/footers, OCR artifacts, normalises Unicode,
    handles Sanskrit terms, detects chapter boundaries.
    Returns CleanedDocument with full_text and chapter_boundaries.
    """
```

#### Stage: Chunking (`chunker.py`)

```python
def chunk(doc: CleanedDocument) -> list[ChunkText]:
    """
    Token-based splitting (512t / 128t overlap) with chapter boundary enforcement.
    No cross-chapter overlap. Special handling for tables, verses, numbered rules.
    Returns list of ChunkText, minimum 100 tokens each.
    """
```

#### Stage: Metadata Tagging (`metadata_tagger.py`)

```python
def tag(
    chunks: list[ChunkText],
    book_id: UUID,
    book_metadata: dict,
) -> list[TaggedChunk]:
    """
    Rule-based extraction of planets, houses, signs, topics.
    Pre-assigns chunk_id UUIDs (same values used as Pinecone vector IDs).
    Writes chunk_metadata records to PostgreSQL.
    """
```

### 10.3 Book Cleanup Task

**Task name:** `ingestion.cleanup_book`  
**Queue:** `akre-ingestion`

```python
@celery_app.task(name="ingestion.cleanup_book", ...)
def cleanup_book(book_id: str, tradition: str) -> dict:
    """
    Called after soft delete. Deletes Pinecone vectors and S3 files.
    Idempotent — safe to re-run if interrupted.
    Returns {"vectors_deleted": int, "s3_objects_deleted": int}
    """
```

---

## 11. Data Ownership Rules

### 11.1 Ownership Table

Data ownership means: **only the owning service may write to this data**. Other services may read but never modify.

| Data | PostgreSQL Table | Owning Service | May Read |
|------|-----------------|----------------|---------|
| Books | `books` | `ingestion_service` | `query_service` (title for attribution) |
| Ingestion jobs | `ingestion_jobs` | `ingestion_worker` | `ingestion_service` (for status API) |
| Chunk metadata | `chunk_metadata` | `ingestion_worker` | `query_service` (for attribution) |
| Query logs | `query_logs` | `query_service` | eval pipeline |
| Image query logs | `image_query_logs` | `image_service` | eval pipeline |
| API keys | `api_keys` | `ingestion_service` | `core/auth/` (read hash for validation) |
| System metrics | `system_metrics` | all services (write own metrics) | eval pipeline, dashboard |

**Pinecone ownership:** `ingestion_worker` is the sole writer of vectors. `query_service` and `image_service` are read-only consumers of vectors.

**S3 ownership:**
- `ingestion_service`: writes `books/{book_id}/original.pdf`
- `ingestion_worker`: writes `books/{book_id}/pages/`, `books/{book_id}/chunks/`, `books/{book_id}/text/`
- `image_service`: writes `images/{image_query_id}/`

### 11.2 Why Ownership Matters

If two services write to the same table without coordination, concurrent writes cause data corruption, race conditions, and orphaned records. By assigning clear ownership:

- The owning service is the only one that applies business rules to mutations
- Cross-service reads are always safe (no mutation risk)
- Debugging is simpler: data inconsistency is always traceable to one service

**[NEVER]** `query_service` updates `books.chunk_count` or `books.ingestion_status` — those fields are owned by `ingestion_worker`.

**[NEVER]** `ingestion_service` reads `query_logs` to answer user-facing requests — those logs are analytics data owned by `query_service`.

---

## 12. Error Handling Contracts

### 12.1 Universal Error Contract

All services use the error envelope defined in §4.4. No service may use a different format.

### 12.2 Service-Specific Error Codes

In addition to the universal error codes in `AI_Development_Guidelines.md §7`, these codes are service-specific:

**ingestion_service:**

| Code | HTTP | Condition |
|------|------|-----------|
| `RESOURCE_LOCKED` | 409 | Book has active ingestion job; cannot delete |
| `JOB_NOT_FOUND` | 404 | `job_id` does not exist |
| `EXTRACTION_FAILED` | 422 | PDF extraction yielded zero pages |
| `OCR_FAILED` | 422 | OCR produced zero readable text blocks |

**query_service / image_service:**

| Code | HTTP | Condition |
|------|------|-----------|
| `NOT_FOUND_IN_KB` | 200 | Confidence below fallback threshold; answer not in corpus |
| `LLM_UNAVAILABLE` | 503 | OpenAI API unreachable after retries |
| `VECTOR_DB_UNAVAILABLE` | 503 | Pinecone unreachable |
| `EMBEDDING_UNAVAILABLE` | 503 | GPU embedding endpoint unreachable |

### 12.3 Error Propagation Contract

```
External call fails (OpenAI, Pinecone, S3)
    │
    ▼
Caught as vendor exception in rag/ or workers/pipeline/
    │
    ▼
Re-raised as AKREException subclass (LLMError, StorageError, etc.)
    │
    ▼
Propagates to router (never caught mid-stack with swallowed exceptions)
    │
    ▼
Caught by register_exception_handlers() in core/errors/exceptions.py
    │
    ▼
Returns ErrorResponse JSON with correct HTTP status + safe message
    (stack trace is logged server-side, never in response)
```

**[NEVER]** Swallow exceptions with empty `except: pass`. **[NEVER]** re-raise as a different exception type without `from exc` (traceback chain must be preserved).

---

## 13. Versioning Strategy

### 13.1 URL Versioning

All endpoints are prefixed with `/v1/`. Version is part of the URL path — never a header or query parameter.

```
/v1/query              ← Current stable
/v2/query              ← Future breaking change
```

### 13.2 Stability Guarantee

Once any `/v1/` endpoint is released to production:
- **Adding** optional request fields: safe, deploy immediately
- **Adding** optional response fields: safe, deploy immediately
- **Adding** new endpoints: safe, deploy immediately
- **Removing** response fields: **breaking** — requires `/v2/` + 6-month deprecation
- **Changing** field types: **breaking** — requires `/v2/`
- **Changing** error codes: **breaking** — requires 3-month deprecation notice

### 13.3 Deprecation Protocol

When a `/v1/` feature is deprecated:
1. Add `X-Deprecated: true` header to responses from deprecated endpoint
2. Add deprecation notice to OpenAPI `description` field
3. Log `WARNING` for every request to deprecated endpoint
4. Maintain for minimum 6 months before removal
5. Remove in `/v2/` — never remove from `/v1/`

### 13.4 Future v2 Candidates

```
/v2/query         Streaming response (SSE) — reduces perceived latency
/v2/query/batch   Batch query submission
/v2/retrieval     Direct retrieval endpoint with hybrid BM25+dense search
/v2/admin/eval    Inline evaluation endpoint
```

---

## 14. Service Dependency Rules

### 14.1 Dependency Graph

```
query_service    →  rag/             (consumes)
                 →  repositories/    (consumes)
                 →  core/            (consumes)
                 →  schemas/         (consumes)

image_service    →  rag/             (consumes)
                 →  workers/pipeline/ocr_processor.py (consumes)
                 →  repositories/    (consumes)
                 →  core/            (consumes)
                 →  schemas/         (consumes)

ingestion_service → repositories/   (consumes)
                  → core/            (consumes)
                  → schemas/         (consumes)
                  → workers/         (enqueues tasks only — never imports task logic)

ingestion_worker  → rag/             (consumes)
                  → workers/pipeline/ (consumes)
                  → repositories/    (consumes)
                  → core/            (consumes)
                  → schemas/         (consumes)

rag/             →  core/            (consumes)
                 →  schemas/         (consumes)

repositories/    →  models/          (consumes)
                 →  core/database/   (consumes)
```

### 14.2 Dependency Rules

**[MUST]** Services import only from: their own service directory, `rag/`, `repositories/`, `schemas/`, `models/`, `workers/` (for Celery task references), and `core/`.

**[NEVER]** `services/query_service/` imports from `services/ingestion_service/`.

**[NEVER]** `rag/` imports from `services/` or `workers/`.

**[NEVER]** `repositories/` imports from `services/`, `rag/`, or `workers/`.

**Why:** Circular imports cause `ImportError` at runtime. Dependency directionality — services depend on core libraries, never on each other — is the fundamental principle that keeps the codebase modular and independently deployable.

---

## 15. Security Contracts

### 15.1 Authentication Requirements by Endpoint

| Service | Endpoint Pattern | Required | Notes |
|---------|-----------------|----------|-------|
| query_service | `POST /v1/query` | query or admin scope | |
| query_service | `GET /v1/query/{id}` | query or admin scope | |
| image_service | `POST /v1/query/image` | query or admin scope | |
| ingestion_service | `POST /v1/admin/*` | admin scope only | |
| All services | `GET /v1/health` | none | Liveness probe — no auth |
| All services | `GET /v1/health/ready` | none | Readiness probe — no auth |
| All services | `GET /metrics` | none | Prometheus — network-restricted |

### 15.2 File Upload Security Requirements

All file upload endpoints must:
1. Validate MIME type from file header bytes using `python-magic` (not `Content-Type` header)
2. Check file size against limit before processing
3. Store uploaded files in S3 immediately — never process directly from memory beyond validation
4. Delete temporary files and in-memory buffers after S3 upload completes

### 15.3 Input Validation Requirements

All services must:
1. Apply `sanitise_text()` to all user-provided text before it enters the RAG pipeline
2. Use Pydantic `Field(min_length=..., max_length=...)` for length constraints
3. Validate enum values at the API boundary — not inside business logic
4. Apply rate limiting per API key using Redis sliding window

---

## 16. Observability Requirements

### 16.1 Required Log Events Per Service

**query_service:**

```
query.received      INFO  → query_length, has_filters, api_key_id
query.completed     INFO  → query_id, confidence, latency_ms, fallback
query.fallback      INFO  → query_id, top_reranker_score
```

**image_service:**

```
image.received      INFO  → file_size_bytes, mime_type
ocr.completed       INFO  → page_count, avg_confidence, latency_ms
ocr.low_quality     WARNING → avg_confidence, page_count
image.completed     INFO  → query_id, ocr_latency_ms, total_latency_ms
```

**ingestion_service:**

```
ingest.upload_received  INFO  → title, tradition, file_size_bytes
ingest.job_created      INFO  → job_id, book_id
```

**ingestion_worker:**

```
ingest.started          INFO  → job_id, book_id, tradition
ingest.stage_complete   INFO  → job_id, stage, progress_percentage
ingest.completed        INFO  → job_id, chunks, vectors, duration_seconds
ingest.failed           ERROR → job_id, error, stage, retry_count, exc_info=True
ingest.page_failed      WARNING → job_id, page_number, error
```

### 16.2 Prometheus Metrics Requirements

Every service exposes `GET /metrics` with at minimum:

```python
# Required metrics per service
http_requests_total          # Counter: by method, path, status_code
http_request_duration_seconds # Histogram: by method, path
```

**Additional required metrics for query_service:**

```python
akre_query_total                    # Counter: by confidence_level
akre_query_fallback_total           # Counter
akre_embedding_cache_hit_total      # Counter
akre_retrieval_duration_seconds     # Histogram
akre_llm_generation_duration_seconds # Histogram
```

**Additional for ingestion_worker:**

```python
akre_ingestion_jobs_total           # Counter: by status
akre_ingestion_duration_seconds     # Histogram
akre_chunks_created_total           # Counter
akre_vectors_upserted_total         # Counter
```

### 16.3 Health Check Requirements

**Liveness** (`GET /v1/health`): Must return 200 if the process is alive and the event loop is running. No dependency checks.

**Readiness** (`GET /v1/health/ready`): Must check all critical dependencies. Returns 200 only if all checks pass. Kubernetes stops routing traffic to a pod that returns non-200 readiness.

| Service | Readiness Checks |
|---------|-----------------|
| query_service | pinecone, redis, embedding_service |
| image_service | pinecone, redis, embedding_service, ocr_engine |
| ingestion_service | postgres, redis, s3, celery |

---

## 17. Service Expansion Strategy

### 17.1 Adding a New Endpoint to an Existing Service

1. **Read** `API_Spec.md` to verify the endpoint is not already defined elsewhere
2. **Define** the Pydantic request/response schemas in `services/{svc}/schemas.py`
3. **Implement** the required repository methods in `repositories/` if DB access is needed
4. **Implement** the core logic in `rag/` if RAG pipeline changes are needed
5. **Add** the route handler in `services/{svc}/routers/{resource}.py` following §3.2
6. **Register** the router in `services/{svc}/main.py` if it's a new router file
7. **Write** unit tests for the schema + core logic
8. **Write** integration tests for the endpoint
9. **Update** `API_Spec.md` with the new endpoint specification
10. **Update** `Service_Contracts.md` §6, §7, §8, or §9 with the new endpoint

### 17.2 Adding a New Celery Worker Task

1. **Read** `Ingestion_Pipeline.md` to understand the pipeline context
2. **Implement** the task in `workers/{resource}_task.py` with the standard retry configuration from `AI_Development_Guidelines.md §8.1`
3. **Ensure** the task is idempotent (§8.2)
4. **Register** the task module in `workers/celery_app.py` includes list
5. **Write** unit tests mocking external calls at their boundaries
6. **Update** `Ingestion_Pipeline.md` with the new task
7. **Update** §10 of this document with the new task contract

### 17.3 Adding a New Service

A new service is warranted when a new bounded domain emerges that doesn't belong in any existing service. Steps:

1. **Create** the service directory under `services/{new_service}/` following the exact structure in `AI_Development_Guidelines.md §2.1`
2. **Implement** `main.py` with `create_app()` factory
3. **Implement** `config.py` with `{ServiceName}Settings(CoreSettings)`
4. **Implement** `dependencies.py` with `lifespan` initialisation
5. **Define** all endpoints in `routers/`
6. **Add** a Dockerfile and `requirements.txt` with exact pinned versions
7. **Add** Kubernetes manifests in `infra/k8s/base/`
8. **Add** health endpoints (`/v1/health` and `/v1/health/ready`)
9. **Write** a complete service contract section in this document (§5–§9 as a template)
10. **Update** §2 and §3 of this document with the new service

### 17.4 Adding New Infrastructure

When adding a new infrastructure component (new database, new external API, new queue):

1. **Create** or extend an abstraction in `core/` or `rag/` that hides the vendor SDK
2. **Add** the vendor SDK to `requirements.txt` with an exact pinned version
3. **Add** configuration to `CoreSettings` using `SecretStr` for credentials
4. **Add** the connection check to affected services' readiness probes
5. **Document** in `Architecture_Spec.md`
6. **Update** `Data_Model.md` if new data storage is involved
7. **Update** §3 of this document with the new interaction pattern

---

## Appendix A: Service Contract Quick Reference

| Service | Port | Auth Scope | Key Endpoints |
|---------|------|-----------|---------------|
| query_service | 8001 | query/admin | POST /v1/query, GET /v1/query/{id} |
| image_service | 8002 | query/admin | POST /v1/query/image |
| ingestion_service | 8003 | admin | POST /v1/admin/ingest, GET /v1/admin/jobs/{id} |
| ingestion_worker | N/A (Celery) | — | ingest_book, cleanup_book |

## Appendix B: Data Ownership at a Glance

| Table | Owner (writes) | Readers |
|-------|----------------|---------|
| `books` | ingestion_service | query_service (attribution) |
| `ingestion_jobs` | ingestion_worker | ingestion_service (status API) |
| `chunk_metadata` | ingestion_worker | query_service (attribution) |
| `query_logs` | query_service | eval pipeline |
| `image_query_logs` | image_service | eval pipeline |
| `api_keys` | ingestion_service | core/auth/ (validation) |
| Pinecone vectors | ingestion_worker | query_service, image_service (read-only) |
| S3 book files | ingestion_service/worker | ingestion_worker (processing) |
| S3 image uploads | image_service | image_service (OCR processing) |

---

*End of Service_Contracts.md*
