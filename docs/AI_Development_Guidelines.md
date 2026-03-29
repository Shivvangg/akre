# AI_Development_Guidelines.md — AKRE AI-Driven Development Rules

**Document:** AI Agent Development Guidelines  
**System:** Astrology Knowledge Retrieval Engine (AKRE)  
**Version:** 1.0  
**Status:** Enforced — All AI agents must follow these rules without exception  
**Last Updated:** March 2026  
**Audience:** AI coding agents, human engineers, code reviewers

---

> **How to use this document:** Read every section before writing any code for AKRE. Rules marked **[MUST]** block code review if violated. Rules marked **[NEVER]** are absolute prohibitions. Rules marked **[SHOULD]** require explicit written justification if not followed.

---

## Table of Contents

1. [Purpose of AI Development Guidelines](#1-purpose)
2. [Repository Structure Rules](#2-repository-structure-rules)
3. [Service Architecture Rules](#3-service-architecture-rules)
4. [API Development Rules](#4-api-development-rules)
5. [Database Access Rules](#5-database-access-rules)
6. [Logging Rules](#6-logging-rules)
7. [Error Handling Standards](#7-error-handling-standards)
8. [Background Worker Rules](#8-background-worker-rules)
9. [RAG System Coding Rules](#9-rag-system-coding-rules)
10. [Configuration Management](#10-configuration-management)
11. [Security Guidelines](#11-security-guidelines)
12. [Testing Requirements](#12-testing-requirements)
13. [Code Style Guidelines](#13-code-style-guidelines)
14. [AI Agent Development Workflow](#14-ai-agent-development-workflow)
15. [Code Review Requirements](#15-code-review-requirements)
16. [Deployment Safety Rules](#16-deployment-safety-rules)
17. [Continuous Integration Rules](#17-continuous-integration-rules)
18. [Documentation Requirements](#18-documentation-requirements)

---

## 1. Purpose

### 1.1 Why These Guidelines Exist

AKRE is built using **AI-Driven Development (AIDD)** — a workflow where AI coding agents generate the majority of implementation code guided by this documentation suite. This dramatically accelerates delivery but introduces risks that do not exist in human-only development.

**AI agents have no persistent memory across sessions.** Each new session begins with no knowledge of prior decisions. Without written rules, consecutive sessions contradict each other: one adds SQL directly in a route handler, the next correctly uses a repository layer, and a third imports from the wrong package. The result is an internally inconsistent codebase that accumulates technical debt faster than a human team ever could.

**AI agents optimise locally, not globally.** Asked to implement a single endpoint, an agent produces correct code for that endpoint while violating patterns established in surrounding code it wasn't shown. Multiply this across dozens of sessions and hundreds of files.

**AI agents cannot infer intent from silence.** If a rule is not written down, the agent guesses. This document eliminates guesswork by specifying every significant architectural decision explicitly and unambiguously.

### 1.2 Risks of Unstructured AI-Generated Code

| Risk | Production Consequence |
|------|----------------------|
| SQL in route handlers | Untestable, unmaintainable; business logic and persistence mixed |
| Inconsistent error shapes | API consumers cannot reliably handle errors across endpoints |
| `os.environ.get()` direct calls | `KeyError` at runtime instead of `ValidationError` at startup |
| Missing type hints | mypy cannot validate; bugs propagate silently across refactors |
| `print()` instead of `logger` | Zero observability in production; no trace IDs; no search |
| Stack traces in API responses | Internal paths, SQL, class names exposed to API consumers |
| No retry in Celery tasks | Transient failures cause permanent data loss |
| No test file for new module | Regressions detected only in production |
| Direct Pinecone SDK calls outside vector_store.py | Impossible to swap implementations; no local dev alternative |
| Hardcoded prompt strings | Prompt versions untracked; A/B testing impossible |

### 1.3 Scope

These rules apply to **all code written for AKRE** — by AI agents and human engineers alike. Enforcement is via pre-commit hooks, CI pipeline gates, and the pull request review checklist in Section 15. A rule violation blocks the PR.

---

## 2. Repository Structure Rules

### 2.1 Canonical Directory Layout

This structure is **fixed and immutable**. Do not create top-level directories not listed here. Do not reorganise existing directories without an approved Architecture Decision Record.

```
backend/                                  # All backend source code
│
├── core/                                 # Shared cross-cutting libraries (not services)
│   ├── config/
│   │   └── settings.py                  # CoreSettings (pydantic-settings BaseSettings)
│   ├── database/
│   │   ├── base.py                       # DeclarativeBase, async engine factory
│   │   └── migrations/                   # Alembic migration scripts
│   ├── logging/
│   │   └── logger.py                     # get_logger() — structlog setup
│   ├── errors/
│   │   └── exceptions.py                 # AKREException hierarchy + FastAPI handlers
│   ├── auth/
│   │   └── middleware.py                 # require_api_key() FastAPI dependency
│   └── health/
│       └── checks.py                     # Reusable readiness check helpers
│
├── services/                             # Deployable FastAPI microservices
│   ├── query_service/
│   │   ├── main.py                       # create_app() factory ONLY
│   │   ├── config.py                     # QueryServiceSettings(CoreSettings)
│   │   ├── dependencies.py               # FastAPI DI: get_pipeline(), get_db()
│   │   ├── schemas.py                    # API-layer Pydantic request/response models
│   │   └── routers/
│   │       ├── query.py                  # POST /v1/query
│   │       └── health.py                 # GET /v1/health, /v1/health/ready
│   │
│   ├── image_service/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── dependencies.py
│   │   ├── schemas.py
│   │   └── routers/
│   │       ├── image_query.py            # POST /v1/query/image
│   │       └── health.py
│   │
│   └── ingestion_service/
│       ├── main.py
│       ├── config.py
│       ├── dependencies.py
│       ├── schemas.py
│       └── routers/
│           ├── ingest.py                 # POST /v1/admin/ingest
│           ├── jobs.py                   # GET /v1/admin/jobs/{id}
│           ├── books.py                  # GET/DELETE /v1/admin/books
│           └── health.py
│
├── models/                               # SQLAlchemy ORM models (shared)
│   ├── book.py
│   ├── ingestion_job.py
│   ├── chunk_metadata.py
│   ├── query_log.py
│   └── api_key.py
│
├── schemas/                              # Pydantic domain models (shared)
│   ├── query.py                          # QueryRequest, QueryResponse, QueryFilters
│   ├── chunk.py                          # Chunk, ScoredChunk, PineconeMetadata
│   ├── book.py                           # BookMetadata, BookSummary
│   └── enums.py                          # Tradition, Confidence, JobStatus, PipelineStage
│
├── repositories/                         # All database access — one class per ORM model
│   ├── book_repository.py
│   ├── job_repository.py
│   ├── chunk_repository.py
│   └── query_log_repository.py
│
├── rag/                                  # RAG pipeline implementation
│   ├── pipeline.py                       # RAGPipeline — the only public entry point
│   ├── embedding/
│   │   ├── embedder.py                   # EmbeddingService
│   │   └── cache.py                      # EmbeddingCache (Redis-backed)
│   ├── retrieval/
│   │   ├── vector_store.py               # AbstractVectorStore + implementations
│   │   └── filters.py                    # build_pinecone_filter()
│   ├── reranking/
│   │   ├── reranker.py                   # RerankerService
│   │   └── confidence.py                 # ConfidenceScorer, FallbackGate
│   ├── generation/
│   │   ├── prompt_builder.py             # PromptBuilder
│   │   └── llm_client.py                 # LLMClient
│   └── prompts/                          # Versioned prompt text files
│       ├── grounding_v1.txt
│       └── answer_instructions_v1.txt
│
├── workers/                              # Celery task definitions
│   ├── celery_app.py                     # Celery instance and configuration
│   ├── ingest_task.py                    # @task: ingest_book()
│   └── pipeline/                         # Ingestion pipeline stage implementations
│       ├── pdf_extractor.py
│       ├── ocr_processor.py
│       ├── text_cleaner.py
│       ├── chunker.py
│       └── metadata_tagger.py
│
├── tests/
│   ├── conftest.py                       # Shared fixtures (mock pipeline, test client)
│   ├── unit/                             # One test file per source module
│   └── integration/                      # API-level tests using AsyncClient
│
├── eval/                                 # RAG evaluation (see Evaluation_Framework.md)
│   ├── datasets/
│   ├── metrics/
│   ├── pipeline/
│   └── results/
│
├── scripts/                              # Developer and ops one-off scripts
├── docs/                                 # Architecture decision records
├── requirements.txt                      # Exact pinned versions only
├── pyproject.toml                        # Tooling config (black, ruff, mypy, pytest)
├── docker-compose.yml                    # Local development stack
└── .env.example                          # All env vars documented with types
```

### 2.2 Placement Rules

**[MUST]** Every new source file is placed in the directory matching its function per §2.1. A file in the wrong location blocks the PR.

**[MUST]** Every Python package directory contains `__init__.py`. A directory with `.py` files and no `__init__.py` is an error.

**[MUST]** Service-level code (routers, service schemas, dependencies) lives in `services/`. Business logic shared across services lives in `rag/`, `repositories/`, `schemas/`, or `core/`.

**[NEVER]** Create `utils.py`. Utilities belong in specific modules: `core/logging/`, `core/errors/`, etc. A catch-all utility file is a symptom of unplaced code.

**[NEVER]** Create directories named `helpers/`, `misc/`, `common/` inside a service. Cross-service utilities belong in `core/`.

**[NEVER]** Import from one service's directory into another service's directory. `query_service` must never import from `ingestion_service`.

---

## 3. Service Architecture Rules

### 3.1 Mandatory Layers

Every FastAPI service has exactly these layers in this order:

```
HTTP Request
    │
    ▼
Router (services/{svc}/routers/*.py)
    Validate input → call one core function → return typed response
    CONTAINS: route decorators, Pydantic binding, one function call, two log lines
    NEVER CONTAINS: SQL, business logic, if/else decisions, direct infrastructure calls
    │
    ▼
Core Library (rag/ or repositories/)
    All business logic, AI pipeline, domain rules
    CONTAINS: embedding, retrieval, reranking, generation, repository calls
    NEVER CONTAINS: FastAPI imports, HTTP concerns
    │
    ▼
Repository (repositories/*.py)
    All PostgreSQL queries — the only layer that writes SQL
    CONTAINS: SQLAlchemy select/insert/update/delete
    NEVER CONTAINS: business logic, HTTP concerns, Pinecone calls
    │
    ▼
Infrastructure (PostgreSQL / Pinecone / Redis / S3)
    Never accessed directly from routers or task files
```

### 3.2 Router Rules

```python
# CORRECT — thin router
@router.post("/query", response_model=QueryResponseSchema, status_code=200,
             summary="Submit astrology query", operation_id="submit_text_query",
             tags=["Query"],
             responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse},
                        429: {"model": ErrorResponse}, 503: {"model": ErrorResponse}})
async def handle_query(
    body:     QueryRequestSchema,
    pipeline: RAGPipeline  = Depends(get_pipeline),
    key:      APIKeyRecord = Depends(require_api_key("query")),
) -> QueryResponseSchema:
    logger.info("query.received", query_length=len(body.query))
    result = await pipeline.run(query=body.query, filters=body.filters)
    logger.info("query.completed", confidence=result.confidence, latency_ms=result.latency_ms)
    return QueryResponseSchema.model_validate(result.model_dump())

# WRONG — business logic, SQL, and infrastructure in router (multiple violations)
@router.post("/query")
async def handle_query(body, db=Depends(get_db)):
    vector = embed(body.query)                                    # RAG logic in router
    chunks = db.execute(select(ChunkMetadataORM).where(...))      # SQL in router
    answer = call_openai(build_prompt(body.query, chunks))        # Generation in router
    return {"answer": answer}                                     # Untyped dict response
```

### 3.3 Application Factory

**[MUST]** Every service uses the `create_app()` factory. Never instantiate `app = FastAPI()` at module level outside a factory.

```python
# services/query_service/main.py — exact required pattern
from contextlib import asynccontextmanager
from fastapi import FastAPI
from core.errors.exceptions import register_exception_handlers
from core.logging.logger import get_logger
from .dependencies import init_pipeline
from .routers import query, health

logger = get_logger("query-service")

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_pipeline(app)                    # Initialise singletons at startup
    logger.info("service.started", service="query-service")
    yield
    logger.info("service.stopping", service="query-service")

def create_app() -> FastAPI:
    app = FastAPI(title="AKRE Query API", version="1.0.0", lifespan=lifespan,
                  docs_url="/docs", redoc_url="/redoc")
    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(TimingMiddleware)
    app.include_router(query.router,  prefix="/v1")
    app.include_router(health.router, prefix="/v1")
    register_exception_handlers(app)
    return app

app = create_app()
```

---

## 4. API Development Rules

### 4.1 Unified Response Envelope

**[MUST]** All responses — success and error — use a consistent JSON envelope:

```python
# Successful response structure (typed Pydantic model, not raw dict)
{
    "query_id":    "q_7f3a9b2c",
    "answer":      "Saturn in the 7th house indicates...",
    "confidence":  "high",
    "sources":     [...],
    "fallback":    false,
    "latency_ms":  2840
}

# Error response structure (always this exact shape)
{
    "error": {
        "code":       "VALIDATION_ERROR",
        "message":    "Request validation failed.",
        "request_id": "req_abc123",
        "detail":     [{"field": "query", "issue": "min_length is 3"}]
    }
}
```

**[NEVER]** Return a raw Python `dict` from a router. Always return a typed Pydantic model.

**[NEVER]** Return a different error envelope shape from any endpoint. All errors use the `ErrorResponse` model from `core/errors/exceptions.py`.

### 4.2 Route Decorator Requirements

Every `@router.{method}(...)` decorator must include all of:

```python
@router.post(
    "/query",
    response_model=QueryResponseSchema,     # [MUST] Typed output
    status_code=200,                         # [MUST] Explicit status
    summary="Submit astrology text query",   # [MUST] Short OpenAPI label
    description="Full markdown description", # [MUST] Complete description
    tags=["Query"],                          # [MUST] OpenAPI grouping
    operation_id="submit_text_query",        # [MUST] Unique snake_case ID
    responses={                              # [MUST] All non-200 documented
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
```

### 4.3 HTTP Status Code Rules

| Condition | Status | Error Code |
|-----------|--------|-----------|
| Success (including fallback not-found) | 200 | — |
| Async job accepted | 202 | — |
| Validation failure | 422 | `VALIDATION_ERROR` |
| Missing or invalid API key | 401 | `INVALID_API_KEY` |
| Insufficient scope | 403 | `INSUFFICIENT_SCOPE` |
| Resource not found | 404 | `RESOURCE_NOT_FOUND` |
| File too large | 413 | `FILE_TOO_LARGE` |
| Wrong file type | 415 | `UNSUPPORTED_FILE_TYPE` |
| Rate limit exceeded | 429 | `RATE_LIMIT_EXCEEDED` |
| Upstream service unavailable | 503 | `SERVICE_UNAVAILABLE` |
| Unhandled exception | 500 | `INTERNAL_SERVER_ERROR` |

**[NEVER]** Use HTTP 200 for errors. **[NEVER]** use HTTP 500 for client errors (validation, auth, rate limit).

### 4.4 Pydantic Schema Rules

**[MUST]** All request and response schemas extend `pydantic.BaseModel`. Never use `TypedDict`, plain `dict`, or `dataclass` for API contracts.

**[MUST]** All fields include `Field(description=..., examples=[...])`.

**[MUST]** Request schemas set `model_config = {"str_strip_whitespace": True}`.

**[MUST]** Use Python 3.11+ union syntax: `str | None`, `list[str]`, `dict[str, int]`. Never `Optional[str]`, `List[str]`, `Dict[str, int]`.

---

## 5. Database Access Rules

### 5.1 Repository Pattern

**[MUST]** Every PostgreSQL query lives inside a class in `repositories/`. No exceptions.

**[NEVER]** Write `select()`, `insert()`, `update()`, or `delete()` in router files, Celery task files, or `rag/` modules.

**[NEVER]** Import `AsyncSession` or `Session` in router files. Sessions are injected via `Depends(get_db)` and passed as constructor arguments to repositories.

```python
# repositories/book_repository.py — the only place SQL lives
class BookRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, book_id: UUID) -> BookORM | None:
        result = await self._session.execute(
            select(BookORM).where(BookORM.id == book_id)
        )
        return result.scalar_one_or_none()

    async def list_completed(
        self, limit: int = 20, offset: int = 0
    ) -> tuple[list[BookORM], int]:
        count = await self._session.scalar(
            select(func.count()).select_from(BookORM)
            .where(BookORM.ingestion_status == "completed")
        )
        items = (await self._session.execute(
            select(BookORM).where(BookORM.ingestion_status == "completed")
            .offset(offset).limit(limit)
        )).scalars().all()
        return list(items), count or 0
```

### 5.2 Session Management

**FastAPI services:** `AsyncSession` via `async with session_factory() as session: yield session` in `dependencies.py`.

**Celery workers:** Synchronous `Session` with `NullPool` (prevents connection sharing across forked processes):

```python
# workers/ingest_task.py — correct worker session pattern
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

def _get_worker_session() -> Session:
    engine = create_engine(
        settings.postgres_dsn.replace("+asyncpg", "+psycopg2"),
        poolclass=NullPool,
    )
    return Session(engine)
```

### 5.3 Migration Rules

**[MUST]** Every schema change is an Alembic migration. Never run schema SQL manually.

**[MUST]** Migration naming: `{YYYYMMDD}_{HHMM}_{seq}_{hash}_{slug}.py`

**[MUST]** Every migration includes both `upgrade()` and `downgrade()`.

**[MUST]** New non-nullable columns require a `server_default` or a two-step migration.

**[MUST]** `alembic check` runs in CI. Drift between models and migrations blocks the PR.

---

## 6. Logging Rules

### 6.1 Logger Setup

**[MUST]** Every module that logs declares a module-level logger:

```python
from core.logging.logger import get_logger
logger = get_logger("query-service")   # service name, not __name__
```

**[NEVER]** Use `import logging; logging.getLogger(...)`. **[NEVER]** use `print()` anywhere.

### 6.2 Log Call Format

**[MUST]** All log calls use keyword arguments only. No f-strings or `%s` formatting:

```python
# CORRECT
logger.info("query.completed",
    query_id=str(result.query_id),
    confidence=result.confidence.value,
    latency_ms=result.latency_ms,
    fallback=result.fallback,
)
logger.error("llm.call_failed",
    query_id=query_id,
    error=str(exc),
    retry_count=retries,
    exc_info=True,          # Stack trace in JSON — ERROR level only
)

# WRONG
logger.info(f"Query {query_id} completed in {elapsed}ms")    # no f-strings
logger.error("Query failed: %s", str(exc))                    # no % formatting
```

### 6.3 Log Levels

| Level | When to Use |
|-------|------------|
| `DEBUG` | Development detail, suppressed in production |
| `INFO` | Normal milestones: request received, job started, query completed |
| `WARNING` | Recoverable unexpected state: OCR low quality, retry triggered |
| `ERROR` | Failed operation, requires investigation; always use `exc_info=True` |
| `CRITICAL` | Service cannot start or continue; immediate action required |

**[NEVER]** log `ERROR` for expected business results (not-found, invalid key). Use `WARNING` or `INFO`.

### 6.4 Standard Event Name Catalogue

Use `{resource}.{action}` format. Use these or follow the same convention:

```
query.received          query.completed         query.fallback
image.received          ocr.completed           ocr.low_quality
ingest.started          ingest.stage_complete   ingest.completed    ingest.failed
embed.cache_hit         embed.cache_miss        embed.completed
retrieval.completed     rerank.completed
llm.call_started        llm.call_completed      llm.call_failed
auth.invalid_key        auth.scope_denied       ratelimit.exceeded
service.started         service.stopping
```

---

## 7. Error Handling Standards

### 7.1 Exception Hierarchy

**[MUST]** All application exceptions extend `AKREException` from `core/errors/exceptions.py`:

```python
# core/errors/exceptions.py

class AKREException(Exception):
    http_status: int = 500
    code:        str = "INTERNAL_SERVER_ERROR"
    message:     str = "An unexpected error occurred."
    detail:      object = None

    def __init__(self, message: str | None = None, detail: object = None) -> None:
        self.message = message or self.__class__.message
        self.detail  = detail
        super().__init__(self.message)

class NotFoundInKBError(AKREException):
    http_status = 200          # Intentional: valid response, not a failure
    code        = "NOT_FOUND_IN_KB"

class LLMError(AKREException):
    http_status = 503
    code        = "LLM_UNAVAILABLE"

class RateLimitError(AKREException):
    http_status = 429
    code        = "RATE_LIMIT_EXCEEDED"

class AuthError(AKREException):
    http_status = 401
    code        = "INVALID_API_KEY"

class ScopeError(AKREException):
    http_status = 403
    code        = "INSUFFICIENT_SCOPE"

class StorageError(AKREException):
    http_status = 503
    code        = "STORAGE_UNAVAILABLE"

class ResourceNotFoundError(AKREException):
    http_status = 404
    code        = "RESOURCE_NOT_FOUND"

class OCRFailedError(AKREException):
    http_status = 422
    code        = "OCR_FAILED"
```

### 7.2 External Service Error Wrapping

**[MUST]** Every call to an external service (OpenAI, Pinecone, Redis, S3) is wrapped in try/except that catches vendor exceptions and re-raises as `AKREException` subclasses:

```python
async def _call_openai(self, messages: list[dict]) -> str:
    try:
        response = await self._client.chat.completions.create(
            model=self._model, messages=messages, temperature=0.1
        )
        return response.choices[0].message.content or ""
    except openai.RateLimitError as exc:
        raise LLMError("LLM rate limit exceeded.", detail=str(exc)) from exc
    except openai.APITimeoutError as exc:
        raise LLMError("LLM request timed out.") from exc
    except openai.APIError as exc:
        raise LLMError("LLM API error.", detail=str(exc)) from exc
```

### 7.3 Global Handler Registration

**[MUST]** Every service calls `register_exception_handlers(app)` inside `create_app()`. This is defined in `core/errors/exceptions.py` and handles `AKREException`, `RequestValidationError`, and bare `Exception`. Never register handlers manually per-service.

**[NEVER]** Include internal error messages, file paths, SQL, or stack traces in API responses. Log them server-side; return only a safe `message` string.

---

## 8. Background Worker Rules

### 8.1 Task Declaration

**[MUST]** All Celery tasks are declared in `workers/*_task.py` files. Never define tasks in routers or pipeline stage files.

**[MUST]** Every task uses this exact configuration pattern:

```python
@celery_app.task(
    bind=True,
    name="ingestion.ingest_book",               # [MUST] Explicit dotted name
    autoretry_for=(                              # [MUST] Transient exceptions
        httpx.TimeoutException,
        StorageError,
        SQLAlchemyError,
    ),
    dont_autoretry_for=(                         # [MUST] Permanent failures
        ExtractionFailedError,
        UnsupportedFileTypeError,
    ),
    retry_backoff=True,                          # [MUST] Exponential backoff
    retry_backoff_max=120,                       # [MUST] Cap at 2 minutes
    max_retries=3,                               # [MUST] Limit retries
    acks_late=True,                              # [MUST] Ack after completion
    reject_on_worker_lost=True,                  # [MUST] Requeue on crash
)
def ingest_book(self, job_id: str, book_id: str, s3_path: str) -> dict:
    ...
```

### 8.2 Idempotency

**[MUST]** Every task is idempotent. Running with the same arguments twice produces the same final state.

**[MUST]** Check job status at task start. If already `COMPLETED`, log and return without repeating work:

```python
def ingest_book(self, job_id: str, ...):
    session = _get_worker_session()
    job = session.get(IngestionJobORM, job_id)
    if job is None:
        logger.error("ingest.job_not_found", job_id=job_id)
        return
    if job.status == "completed":
        logger.warning("ingest.already_completed", job_id=job_id)
        return
    ...
```

### 8.3 Progress Reporting

**[MUST]** Long-running tasks write progress to PostgreSQL at every stage boundary. Updates are atomic commits, not tied to the main transaction.

**[MUST]** Progress percentage values follow the stage table in `Ingestion_Pipeline.md §4.2`.

---

## 9. RAG System Coding Rules

### 9.1 Isolation of RAG Logic

**[MUST]** All RAG logic (embedding, retrieval, reranking, generation) lives in `rag/`. Services are consumers, not implementors.

**[NEVER]** Implement embedding, retrieval, reranking, or generation in service routers, Celery tasks, or repository files.

**[MUST]** `RAGPipeline.run(query, filters, top_k)` in `rag/pipeline.py` is the sole entry point for the full pipeline. Services call exactly this method.

### 9.2 Prompt File Management

**[MUST]** Prompt text lives in versioned `.txt` files in `rag/prompts/`. Never hardcode prompt strings in Python source files.

**[MUST]** Naming convention: `grounding_v1.txt`, `grounding_v2.txt`. Never overwrite a versioned file — always create a new version.

**[MUST]** `PROMPT_REGISTRY` in `rag/generation/prompt_builder.py` is the single version-to-file mapping. Update it when adding a new prompt version.

**[NEVER]** Modify an active production prompt file without following `Prompt_Design.md §11`.

### 9.3 Vector Store Rules

**[MUST]** `AbstractVectorStore` (with `search()`, `upsert_batch()`, `delete_by_book()`) is used everywhere. Never call the Pinecone SDK directly outside `rag/retrieval/vector_store.py`.

**[MUST]** Development uses `QdrantVectorStore` (local Docker). Production uses `PineconeVectorStore`. Controlled by `AKRE_ENV` via `VectorStoreFactory.create(settings)`.

### 9.4 Embedding Rules

**[MUST]** `EmbeddingService` is a singleton initialised in `lifespan()`. Never instantiated per-request.

**[MUST]** All vectors are L2-normalised immediately after generation. This step is never optional.

**[MUST]** Instruction prefixes are constants in `embedder.py`:

```python
QUERY_PREFIX   = "Represent this astrology question for retrieval: "
PASSAGE_PREFIX = "Represent this astrology passage: "
```

### 9.5 Fallback Handling

**[MUST]** `FallbackGate.check(chunks)` is called after reranking, before `PromptBuilder.build()`. If it raises `NotFoundInKBError`, the LLM is never called.

**[MUST]** The fallback phrase is a constant, never modified:

```python
# rag/generation/llm_client.py
FALLBACK_PHRASE = "The answer to this question is not available in the knowledge base."
```

---

## 10. Configuration Management

### 10.1 Settings Classes

**[MUST]** All configuration loaded through `CoreSettings` or a service subclass:

```python
# core/config/settings.py
from pydantic import SecretStr, AnyHttpUrl, RedisDsn, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Literal

class CoreSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    akre_env:             Literal["development", "staging", "production"]
    pinecone_api_key:     SecretStr
    openai_api_key:       SecretStr
    redis_url:            RedisDsn
    postgres_dsn:         PostgresDsn
    embedding_model_url:  AnyHttpUrl
    rerank_top_n:         int   = 5
    rerank_fallback_threshold: float = 0.40
    akre_mock_llm:        bool  = False
    akre_enable_reranking: bool = True
```

**[NEVER]** Call `os.environ.get()`, `os.environ[]`, or `os.getenv()` in application code.

**[MUST]** All secrets use `SecretStr`. Raw value accessed only at the point of use with `.get_secret_value()`.

**[MUST]** Settings instantiated with `@lru_cache(maxsize=1)`:

```python
from functools import lru_cache

@lru_cache(maxsize=1)
def get_settings() -> CoreSettings:
    return CoreSettings()
```

### 10.2 Environment File Rules

**[MUST]** `.env.example` updated when any new environment variable is added.

**[NEVER]** Commit `.env` with real credentials. Only `.env.example` is committed.

**[MUST]** `AKRE_MOCK_LLM=true` is only set in CI and development. Any production deployment with this flag set is a blocking violation.

---

## 11. Security Guidelines

### 11.1 Input Sanitisation

**[MUST]** All text inputs passed to the LLM are sanitised in `rag/generation/prompt_builder.py` before building prompts:

```python
import re

BLOCKED_UNICODE = re.compile(r"[\u202e\u202b\u200f\u200e\x00-\x08\x0b\x0c\x0e-\x1f]")

def sanitise_text(text: str) -> str:
    """Remove control characters and Unicode bidirectional override marks."""
    return BLOCKED_UNICODE.sub("", text).strip()
```

### 11.2 File Upload Security

**[MUST]** File MIME validation uses `python-magic` on file header bytes. Never trust the `Content-Type` multipart header:

```python
import magic

detected_mime = magic.from_buffer(content[:2048], mime=True)
if detected_mime not in ALLOWED_MIMES:
    raise HTTPException(415, ...)

# WRONG: trusting client-declared type
if file.content_type not in ALLOWED_MIMES:    # ← spoofable
    raise HTTPException(415, ...)
```

### 11.3 API Key Security

**[MUST]** Keys stored as SHA-256 hashes. Raw key never persisted or logged.

**[MUST]** Key comparison uses `hmac.compare_digest()` for constant-time comparison.

**[MUST]** Admin endpoints (`/v1/admin/*`) require `scope="admin"`. A query-scope key returns 403.

### 11.4 Dependency Security

**[MUST]** `pip-audit` runs in CI. Any HIGH or CRITICAL CVE blocks the PR.

**[MUST]** All dependencies use exact version pins (`==`). No `>=`, `~=`, or `^` specifiers.

---

## 12. Testing Requirements

### 12.1 Test File Co-location

**[MUST]** Every module has a corresponding test file mirroring the source path:

```
rag/embedding/embedder.py          → tests/unit/rag/test_embedder.py
services/query_service/routers/    → tests/integration/test_query_router.py
repositories/book_repository.py    → tests/unit/test_book_repository.py
```

**[MUST]** Test file is committed in the same PR as the implementation. A PR adding a module without a test is rejected.

### 12.2 Coverage Requirements

**[MUST]** Per-package coverage ≥ 80%:

```toml
[tool.pytest.ini_options]
addopts        = "--cov=. --cov-fail-under=80 --cov-report=term-missing"
asyncio_mode   = "auto"
testpaths      = ["tests"]
```

**[MUST]** These always have 100% coverage: `AKREException` hierarchy, `require_api_key()`, `sanitise_text()`, `is_fallback_response()`, all repository `create/get/update` methods.

### 12.3 Mocking Rules

**Mock at external boundaries only.** Never mock internal business logic.

```python
# CORRECT: mock the pipeline (external to the router)
@pytest.fixture
def mock_pipeline():
    pipeline = MagicMock(spec=RAGPipeline)
    pipeline.run = AsyncMock(return_value=QueryResponse(
        answer="Saturn in the 7th house...",
        confidence="high", fallback=False,
        query_id="test-id", latency_ms=100,
        sources=[], sources_count=0, citation_warning=False,
    ))
    return pipeline

async def test_query_valid_request_returns_200(client, mock_pipeline):
    response = await client.post(
        "/v1/query",
        json={"query": "What does Saturn in 7th house mean?"},
        headers={"X-API-Key": "test-key"},
    )
    assert response.status_code == 200
    assert "answer" in response.json()

async def test_query_missing_key_returns_401(client):
    response = await client.post("/v1/query", json={"query": "test question?"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_API_KEY"
```

**[MUST]** Test naming: `test_{function}_{scenario}_{expected_result}`.

**[MUST]** Each test verifies exactly one behaviour.

**[MUST]** Async tests use `async def` with `asyncio_mode = "auto"`. Never use `asyncio.run()` in tests.

---

## 13. Code Style Guidelines

### 13.1 Tool Configuration

```toml
# pyproject.toml — root level — these settings are enforced by pre-commit + CI

[tool.black]
line-length    = 100
target-version = ["py311"]

[tool.ruff]
line-length    = 100
target-version = "py311"
select         = ["E","W","F","I","N","UP","ANN","S","B","C4"]
ignore         = ["ANN101","ANN102"]

[tool.isort]
profile           = "black"
line_length       = 100
known_first_party = ["core","services","rag","repositories","schemas","workers"]

[tool.mypy]
python_version        = "3.11"
strict                = true
disallow_untyped_defs = true
warn_return_any       = true
```

### 13.2 Type Hints

**[MUST]** All functions and methods — including private `_` methods — have complete type annotations.

**[MUST]** `mypy --strict` passes on every commit.

**[MUST]** Use Python 3.11+ native syntax: `str | None`, `list[str]`, `dict[str, int]`.

**[NEVER]** Use `typing.Any` except in JSON parsing utilities or Pydantic `model_validator` returns. Both require an inline comment justifying the usage.

### 13.3 Naming Conventions

| Artefact | Convention | Example |
|----------|-----------|---------|
| Modules / files | `snake_case.py` | `rag_pipeline.py` |
| Classes | `PascalCase` | `RAGPipeline`, `EmbeddingService` |
| Functions / methods | `snake_case` | `embed_query()` |
| Private methods | `_snake_case` | `_call_model()` |
| Constants | `UPPER_SNAKE_CASE` | `FALLBACK_PHRASE` |
| Celery task names | `module.task_name` | `"ingestion.ingest_book"` |

### 13.4 Docstring Requirements

**[MUST]** All public classes and functions have Google-style docstrings with `Args:`, `Returns:`, `Raises:`.

**[MUST]** Every module begins with a module-level docstring.

**[NEVER]** Commit commented-out code. **[NEVER]** write `TODO` without an issue reference: `# TODO(#123): description`.

### 13.5 Import Order

```python
# 1. Standard library
import os
import uuid

# 2. Third-party
import httpx
from fastapi import APIRouter, Depends

# 3. Internal (core, rag, repositories, schemas, workers)
from core.logging.logger import get_logger
from rag.pipeline import RAGPipeline

# 4. Local service (relative)
from ..dependencies import get_pipeline
from ..schemas import QueryRequestSchema
```

---

## 14. AI Agent Development Workflow

### 14.1 Pre-Implementation Checklist (Mandatory)

Before writing any code, complete these steps in order:

```
STEP 1 — LOCATE THE STORY
  Read Stories.md → identify Story ID, Epic ID, Acceptance Criteria, Technical Notes

STEP 2 — READ REFERENCED DOCUMENTS
  API endpoint work    → API_Spec.md (relevant endpoint)
  RAG logic           → RAG_Design.md (relevant section)
  Data model changes  → Data_Model.md (relevant entity)
  Ingestion changes   → Ingestion_Pipeline.md (relevant stage)
  Prompt changes      → Prompt_Design.md
  Always read         → AI_Development_Guidelines.md §2, §3 (structure + architecture)

STEP 3 — LIST AFFECTED FILES
  Name every file to be created or modified
  Verify each belongs in the correct directory per §2.1
  Confirm no existing patterns are violated

STEP 4 — STATE CONSTRAINTS
  Which guidelines from this document apply?
  Are there file uploads, external API calls, DB writes?

STEP 5 — WRITE IMPLEMENTATION ORDER
  List functions/classes in dependency order (schemas → repo → rag → router → tests)
  Note which existing interfaces are consumed
```

### 14.2 Implementation Order

**[MUST]** Always implement in this order — never implement a consumer before its dependency exists:

```
1. Pydantic schema / domain model     (schemas/*.py)
2. SQLAlchemy ORM model if new        (models/*.py + migration)
3. Repository method                  (repositories/*.py)
4. Core / RAG function                (rag/**/*.py)
5. FastAPI dependency if new          (services/{svc}/dependencies.py)
6. Router handler                     (services/{svc}/routers/*.py)
7. Unit tests                         (tests/unit/...)
8. Integration tests                  (tests/integration/...)
```

### 14.3 Self-Verification Before Declaring Complete

```
□ All type hints present on all functions (mypy --strict would pass)
□ Module-level docstring present
□ All public functions have Google-style docstrings
□ No print() statements anywhere
□ All log calls use keyword arguments only
□ No os.environ access
□ No SQL outside repositories/
□ No business logic in router handler
□ Response is a typed Pydantic model, not a dict
□ Error cases raise AKREException subclasses
□ External calls wrapped in try/except → AKREException
□ Test file created with one test per Acceptance Criterion
□ Imports follow §13.5 order
□ File is in the correct directory per §2.1
□ If schema changed: Alembic migration present with downgrade()
□ If new env var: .env.example updated
```

---

## 15. Code Review Requirements

### 15.1 Automated Gates (All Must Pass Before Human Review)

```bash
black --check .                          # Formatting
ruff check .                             # Linting
isort --check-only .                     # Import order
mypy --strict .                          # Type checking
pytest --cov=. --cov-fail-under=80       # Tests + coverage
alembic check                            # Migration drift
pip-audit --requirement requirements.txt # CVE scanning
```

### 15.2 Human Reviewer Checklist

**Architecture:**
- [ ] New files in correct directories (§2.1)
- [ ] No SQL in router or task files
- [ ] `create_app()` factory used
- [ ] Singletons initialised in `lifespan()`, not per-request

**API Contract:**
- [ ] Responses are typed Pydantic models, not dicts
- [ ] All errors use `ErrorResponse` envelope
- [ ] HTTP status codes follow §4.3 table
- [ ] Route decorator has `summary`, `operation_id`, `responses`

**Security:**
- [ ] No secrets in source or `.env`
- [ ] File uploads validated with `python-magic`
- [ ] Admin endpoints use `require_api_key("admin")`
- [ ] No stack traces in error responses

**Observability:**
- [ ] All logs use keyword arguments
- [ ] No `print()` statements
- [ ] `exc_info=True` on ERROR logs
- [ ] Event names follow catalogue (§6.4)

**Testing:**
- [ ] Test file exists for every new module
- [ ] Mocks at external boundaries only
- [ ] Test names follow `test_{fn}_{scenario}_{result}` pattern

**Database:**
- [ ] Migration present if schema changed
- [ ] Migration has both `upgrade()` and `downgrade()`
- [ ] No new non-nullable columns without `server_default`

### 15.3 Blocking vs Non-Blocking

**Blocking (PR cannot merge):**
SQL in router; stack trace in response; missing type hints on public functions; no test file; `os.environ` direct access; `print()` in production code; hardcoded secret; missing `downgrade()` in migration

**Non-blocking (follow-up PR required within 48h):**
Missing docstring on private method; test coverage 75–79%; log event not in catalogue

---

## 16. Deployment Safety Rules

### 16.1 Migration Safety

**[MUST]** Before any migration deployment:
1. Run `alembic check` — no drift allowed
2. Test `alembic upgrade head` on a DB copy
3. Test `alembic downgrade -1` — rollback must work
4. Review SQL: `alembic upgrade head --sql > preview.sql`

**[MUST]** Data backfill migrations deploy in two steps: (1) deploy nullable column + code supporting old and new schema, (2) run backfill, (3) deploy NOT NULL constraint.

**[NEVER]** Drop a column in the same deployment that removes code using it.

### 16.2 API Backward Compatibility

**[MUST]** Adding optional response fields is safe (additive).

**[NEVER]** Change an existing response field type in a `/v1/` endpoint.

**[MUST]** Breaking changes go to `/v2/`. The `/v1/` surface is immutable after release.

### 16.3 Feature Flags

Risky changes must be gated by a feature flag in `CoreSettings`:

```python
akre_enable_new_reranker: bool = False  # Start disabled; enable after staging validation
```

Feature flags allow instant rollback without redeployment.

### 16.4 Deployment Order

```
1. Database migrations first
2. Shared library updates (core/, rag/, repositories/)
3. Workers (no public traffic — lowest risk)
4. ingestion_service (admin traffic only)
5. image_service
6. query_service last (highest user traffic)
```

---

## 17. Continuous Integration Rules

### 17.1 Required CI Jobs

```yaml
# .github/workflows/ci.yml — all jobs must pass to merge

jobs:
  lint-and-type-check:
    steps:
      - run: black --check .
      - run: ruff check .
      - run: isort --check-only .
      - run: mypy --strict .

  test:
    services:
      postgres: {image: postgres:16, env: {POSTGRES_PASSWORD: test, POSTGRES_DB: akre_test}}
      redis:    {image: redis:7}
    steps:
      - run: pytest --cov=. --cov-fail-under=80
      - run: alembic check

  security:
    steps:
      - run: pip-audit --requirement requirements.txt
      - uses: trufflesecurity/trufflehog@main       # Secret scanning

  fast-eval:
    if: github.ref == 'refs/heads/main'
    steps:
      - run: python eval/pipeline/run_eval.py --sample 50 --layers retrieval
      - run: python eval/pipeline/check_regression.py
```

### 17.2 Branch Protection

**[MUST]** `main` branch: direct push disabled; all CI jobs must pass; ≥1 human approval; linear history (squash or rebase only).

**[NEVER]** Force-push to `main`. **[NEVER]** approve a PR with failing CI.

---

## 18. Documentation Requirements

### 18.1 Mandatory Documentation Updates

Every PR with these changes **must** include documentation updates in the same PR:

| Change | Documentation Update Required |
|--------|-------------------------------|
| New API endpoint | `API_Spec.md` — add endpoint spec |
| Changed response schema | `API_Spec.md` — update schema definition |
| New database entity | `Data_Model.md` — add entity section |
| Modified DB schema | `Data_Model.md` — update field table + migration note |
| New environment variable | `.env.example` — add with type comment |
| New Celery task | `Ingestion_Pipeline.md` — add pipeline stage |
| Prompt file change | `Prompt_Design.md` — update `CHANGELOG.md` |
| New RAG stage | `RAG_Design.md` — update flow diagram |
| Changed acceptance criteria | `Stories.md` — update story card |

### 18.2 In-Code Documentation Requirements

**[MUST]** Module docstring on every new module:

```python
"""
EmbeddingService wrapping BAAI/bge-large-en-v1.5 GPU inference.

Generates L2-normalised 1024-dim embeddings for queries (cached via Redis)
and passages (batch, ingestion only). Uses bge instruction prefixes.

Usage:
    service = EmbeddingService(config=CoreSettings())
    vector = await service.embed_query("What does Saturn in 7th house mean?")
"""
```

**[MUST]** Architecture Decision Records in `docs/` when: choosing between two architectural approaches; adding a new external dependency; changing a data model in a breaking way.

---

## Appendix A: Hard Rule Quick Reference

```
NEVER: SQL outside repositories/
NEVER: Business logic in route handlers
NEVER: print() in application code
NEVER: os.environ[] or os.getenv() in application code
NEVER: Stack traces in API responses
NEVER: Secrets in source files or .env
NEVER: Float or wildcard version pins in requirements.txt
NEVER: Raw API key in database (SHA-256 hash only)
NEVER: Modify a versioned prompt file — create a new version
NEVER: Import from one service's directory into another
NEVER: Mock internal business logic in tests

MUST: get_logger("service-name") at module level in every logging module
MUST: Type hints on every function including private _ methods
MUST: Pydantic v2 BaseModel for all API contracts
MUST: require_api_key("admin") on all /v1/admin/* routes
MUST: python-magic for file MIME validation (not Content-Type header)
MUST: L2-normalise all embedding vectors before storage
MUST: FallbackGate before PromptBuilder — LLM never called on NOT_FOUND
MUST: Test file in same PR as implementation
MUST: alembic downgrade() for every upgrade()
MUST: Read design docs before implementing any story
```

## Appendix B: Where Does New Code Go?

```
New RAG logic (embed/retrieve/rerank/generate)?  → rag/{embedding|retrieval|reranking|generation}/
New OCR logic?                                    → workers/pipeline/ocr_processor.py
New storage abstraction?                          → (add to relevant rag/ or workers/pipeline/ file)
New cross-cutting utility?                        → core/{auth|errors|logging|health}/
New query API endpoint?                           → services/query_service/routers/
New image API endpoint?                           → services/image_service/routers/
New admin API endpoint?                           → services/ingestion_service/routers/
New ingestion pipeline stage?                     → workers/pipeline/{stage_name}.py
New shared domain model?                          → schemas/
New API-layer schema (one service only)?          → services/{svc}/schemas.py
New ORM model?                                    → models/ + Alembic migration
New environment variable?                         → core/config/settings.py + .env.example
New prompt file?                                  → rag/prompts/grounding_v{N+1}.txt
                                                    + PROMPT_REGISTRY in prompt_builder.py
                                                    + Prompt_Design.md CHANGELOG.md updated
```

---

*End of AI_Development_Guidelines.md*
