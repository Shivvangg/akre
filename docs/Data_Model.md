# Data_Model.md — AKRE Data Architecture & Schema Specification

**Document:** Data Model Specification  
**System:** Astrology Knowledge Retrieval Engine (AKRE)  
**Version:** 1.0  
**Status:** Approved for Implementation  
**Last Updated:** March 2026  
**Audience:** Backend engineers, AI coding agents, data engineers

---

## Table of Contents

1. [Data Model Overview](#1-data-model-overview)
2. [Relational Database Overview (PostgreSQL)](#2-relational-database-overview-postgresql)
3. [Core Entities Summary](#3-core-entities-summary)
4. [Book Entity](#4-book-entity)
5. [IngestionJob Entity](#5-ingestionjob-entity)
6. [ChunkMetadata Entity](#6-chunkmetadata-entity)
7. [Vector Database Metadata Schema (Pinecone)](#7-vector-database-metadata-schema-pinecone)
8. [QueryLog Entity](#8-querylog-entity)
9. [ImageQueryLog Entity](#9-imagequerylog-entity)
10. [APIKey Entity](#10-apikey-entity)
11. [SystemMetrics Entity](#11-systemmetrics-entity)
12. [Redis Data Structures](#12-redis-data-structures)
13. [S3 Storage Structure](#13-s3-storage-structure)
14. [Pydantic Models](#14-pydantic-models)
15. [Data Relationships](#15-data-relationships)
16. [Indexing Strategy](#16-indexing-strategy)
17. [Data Retention Strategy](#17-data-retention-strategy)
18. [Migration Strategy](#18-migration-strategy)
19. [Data Consistency Strategy](#19-data-consistency-strategy)
20. [Observability Data](#20-observability-data)
21. [Future Schema Extensions](#21-future-schema-extensions)

---

## 1. Data Model Overview

### 1.1 Role of Data Models in AKRE

AKRE is a multi-storage system. No single database can serve all its requirements efficiently. The data architecture spans four persistence layers, each optimised for a specific class of access pattern:

| Layer | Technology | Primary Role | Access Pattern |
|-------|-----------|--------------|----------------|
| Relational | PostgreSQL | Source of truth for all structured entities | CRUD, joins, aggregations |
| Vector | Pinecone | Semantic search over chunk embeddings | ANN similarity search + metadata filter |
| Cache / Queue | Redis | Low-latency caching and async task coordination | Key-value GET/SET, list LPUSH/BRPOP |
| Object Storage | AWS S3 | Binary file storage (PDFs, images) | PUT/GET by key |

### 1.2 Data Flow Across the Architecture

```
INGESTION FLOW
══════════════

[Admin uploads PDF]
        │
        ▼
S3: books/{book_id}/original.pdf          ← Binary stored in S3
        │
        ▼
PostgreSQL: books ← status=PENDING        ← Book registry created
        │
        ▼
Redis: celery:queue:ingestion ← job_msg   ← Job enqueued
        │
        ▼
Celery Worker picks up job
  │
  ├─ PostgreSQL: ingestion_jobs ← stage updates
  ├─ S3: books/{book_id}/pages/*.png       ← OCR page images (if scanned)
  ├─ PostgreSQL: chunk_metadata ← per chunk
  └─ Pinecone: vectors upserted            ← Embeddings stored


QUERY FLOW
══════════

[API Client sends query]
        │
        ▼
Redis: emb:q:{hash} → cache check         ← Embedding cache
        │
        ▼
Pinecone: ANN search + metadata filter    ← Vector retrieval
        │
        ▼
PostgreSQL: chunk_metadata ← JOIN         ← Source attribution
        │
        ▼
GPT-4o: answer generation
        │
        ▼
PostgreSQL: query_logs ← INSERT           ← Logged for analytics
```

### 1.3 Why Both Relational and Vector Storage Are Required

**Relational storage (PostgreSQL) is required for:**
- Enforcing referential integrity (a chunk cannot exist without a book)
- Tracking mutable state (ingestion job status changes, book updates)
- Supporting structured queries (find all books of tradition='vedic' ingested this month)
- Providing audit trails (query history, ingestion history)
- Authentication and authorisation (API keys, scopes)

**Vector storage (Pinecone) is required for:**
- Approximate Nearest Neighbour (ANN) search — PostgreSQL pgvector could handle this, but at 10M+ vectors Pinecone outperforms on query latency
- Native metadata filtering on dense vectors without full-table scans
- Namespace-based partitioning by tradition without join complexity
- Managed scalability without operational overhead

**The two systems are intentionally separated.** PostgreSQL is the authoritative record. Pinecone is a derived, queryable index. If Pinecone is lost or corrupted, vectors can be regenerated from PostgreSQL chunk records + S3 chunk text files. The reverse is not true.

---

## 2. Relational Database Overview (PostgreSQL)

### 2.1 Database Responsibilities

PostgreSQL serves as the primary system of record for all structured data. It is NOT used for vector similarity search. Its responsibilities are:

| Responsibility | Tables Involved |
|---------------|-----------------|
| Book registry | `books` |
| Ingestion pipeline tracking | `ingestion_jobs` |
| Chunk metadata registry | `chunk_metadata` |
| Query analytics and debugging | `query_logs`, `image_query_logs` |
| Authentication | `api_keys` |
| System observability | `system_metrics` |

### 2.2 How Relational Data Interacts with the Vector Database

The relationship between PostgreSQL and Pinecone is **one-directional with explicit reference**:

```
PostgreSQL: chunk_metadata.chunk_id  ←──── serves as ────→  Pinecone: vector id
PostgreSQL: chunk_metadata.book_id   ←──── joins with  ────→  Pinecone: metadata.book_id
```

During ingestion:
1. A `chunk_metadata` record is written to PostgreSQL **before** the vector is upserted to Pinecone
2. The Pinecone vector ID is set to the same `chunk_id` UUID string
3. Pinecone metadata contains a subset of `chunk_metadata` fields for filtering

During query serving:
1. Pinecone returns a list of vector IDs (chunk IDs) with their metadata
2. For source attribution, the query service looks up full `chunk_metadata` records from PostgreSQL using those chunk IDs
3. This join is fast because `chunk_id` is indexed

### 2.3 Entity Relationship Description

```
┌─────────────────────────────────────────────────────────────────────┐
│                    ENTITY RELATIONSHIP OVERVIEW                      │
│                                                                       │
│  ┌──────────┐  1     N  ┌──────────────────┐                         │
│  │   books  │────────── │  ingestion_jobs  │                         │
│  │          │           │                  │                         │
│  │    id    │──┐        │  job_id          │                         │
│  └──────────┘  │        │  book_id (FK)    │                         │
│                │        └──────────────────┘                         │
│                │                                                      │
│                │  1     N  ┌───────────────────────┐                 │
│                └────────── │    chunk_metadata      │                 │
│                            │                        │◄── Pinecone ID │
│                            │  chunk_id (PK)         │    references  │
│                            │  book_id (FK)          │    same UUID   │
│                            └───────────────────────┘                 │
│                                           │                          │
│                                           │  N     N (via JSON refs) │
│                                           ▼                          │
│                            ┌───────────────────────┐                 │
│                            │      query_logs        │                 │
│                            │                        │                 │
│                            │  query_id (PK)         │                 │
│                            │  sources_used (JSON)   │                 │
│                            └───────────────────────┘                 │
│                                                                       │
│  ┌────────────────┐         ┌──────────────────────┐                 │
│  │    api_keys    │         │   system_metrics      │                 │
│  │                │         │                        │                │
│  │  api_key_id    │         │  metric_id             │                │
│  │  key_hash      │         │  metric_name           │                │
│  └────────────────┘         └──────────────────────┘                 │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.4 Database Configuration

```python
# PostgreSQL connection configuration
# Database: akre_production (prod), akre_staging (staging), akre_dev (dev)

DATABASE_CONFIG = {
    "pool_size":         10,
    "max_overflow":      20,
    "pool_timeout":      30,
    "pool_recycle":      1800,
    "echo":              False,   # True in development only
    "connect_args": {
        "server_settings": {
            "jit": "off",         # Disable JIT for short OLTP queries
            "application_name":   "akre-backend",
        }
    }
}
```

---

## 3. Core Entities Summary

| Entity | Table Name | Primary Key Type | Record Volume (MVP) |
|--------|-----------|-----------------|---------------------|
| Book | `books` | UUID | 10–500 |
| IngestionJob | `ingestion_jobs` | UUID | 10–500 (1:1 with books) |
| ChunkMetadata | `chunk_metadata` | UUID | 50,000–2,000,000 |
| QueryLog | `query_logs` | UUID | 100–10,000/day |
| ImageQueryLog | `image_query_logs` | UUID | 10–1,000/day |
| APIKey | `api_keys` | UUID | 5–100 |
| SystemMetrics | `system_metrics` | UUID | 1,000–100,000/day |

---

## 4. Book Entity

### 4.1 Description

The `books` table is the root entity of the AKRE system. Every chunk, every ingestion job, and every source attribution traces back to a book record. A book represents any ingested document — a scanned manuscript, a digital PDF, an article, or a translated text.

### 4.2 SQLAlchemy Model

```python
# services/ingestion-service/src/ingestion_service/db/models/book.py

import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Integer, Text, DateTime, Enum as SAEnum,
    Boolean, func, Index
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from ..base import Base
import enum


class Tradition(str, enum.Enum):
    VEDIC       = "vedic"
    WESTERN     = "western"
    CHINESE     = "chinese"
    HELLENISTIC = "hellenistic"
    TAMIL       = "tamil"
    ARABIC      = "arabic"
    TIBETAN     = "tibetan"


class SourceType(str, enum.Enum):
    BOOK        = "book"
    MANUSCRIPT  = "manuscript"
    ARTICLE     = "article"
    COMMENTARY  = "commentary"


class IngestionStatus(str, enum.Enum):
    PENDING     = "pending"
    PROCESSING  = "processing"
    COMPLETED   = "completed"
    FAILED      = "failed"
    ARCHIVED    = "archived"


class BookORM(Base):
    __tablename__ = "books"

    # ── Primary Key ──────────────────────────────────────────────────────────
    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
        comment="Unique book identifier. Also used as S3 path prefix.",
    )

    # ── Bibliographic Fields ──────────────────────────────────────────────────
    title = Column(
        String(500),
        nullable=False,
        comment="Full title of the book or manuscript.",
    )
    author = Column(
        String(500),
        nullable=True,
        comment="Author name. NULL for anonymous or unknown authorship.",
    )
    tradition = Column(
        SAEnum(Tradition, name="tradition_enum", create_type=True),
        nullable=False,
        comment="Astrology tradition. Drives Pinecone namespace routing.",
    )
    language = Column(
        String(10),
        nullable=False,
        default="en",
        comment="ISO 639-1 language code. 'en', 'sa', 'zh', 'ar'.",
    )
    publication_year = Column(
        Integer,
        nullable=True,
        comment="Year of publication or composition. Negative values indicate BCE.",
    )
    source_type = Column(
        SAEnum(SourceType, name="source_type_enum", create_type=True),
        nullable=False,
        default=SourceType.BOOK,
        comment="Classification of the source document.",
    )

    # ── Storage ───────────────────────────────────────────────────────────────
    file_s3_path = Column(
        String(2000),
        nullable=True,
        comment="S3 URI of original file. Example: s3://akre-docs/books/{id}/original.pdf",
    )
    file_size_bytes = Column(
        Integer,
        nullable=True,
        comment="Original file size in bytes.",
    )
    file_mime_type = Column(
        String(100),
        nullable=True,
        comment="Detected MIME type of the original file.",
    )

    # ── Content Metadata ──────────────────────────────────────────────────────
    page_count = Column(
        Integer,
        nullable=True,
        comment="Total pages in document. Populated after extraction stage.",
    )
    chunk_count = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Number of chunks created. Updated after indexing stage.",
    )
    description = Column(
        Text,
        nullable=True,
        comment="Optional description or abstract of the book.",
    )
    tags = Column(
        JSONB,
        nullable=False,
        default=list,
        comment="Admin-assigned tags. Example: [\"planetary\", \"predictive\", \"classical\"]",
    )

    # ── Ingestion State ───────────────────────────────────────────────────────
    ingestion_status = Column(
        SAEnum(IngestionStatus, name="ingestion_status_enum", create_type=True),
        nullable=False,
        default=IngestionStatus.PENDING,
        comment="Overall ingestion lifecycle state.",
    )
    is_deleted = Column(
        Boolean,
        nullable=False,
        default=False,
        comment="Soft delete flag. Deleted books remain for audit; chunks removed from Pinecone.",
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Record creation timestamp (UTC).",
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        comment="Last modification timestamp (UTC).",
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    ingestion_jobs = relationship(
        "IngestionJobORM",
        back_populates="book",
        cascade="all, delete-orphan",
        lazy="select",
    )
    chunks = relationship(
        "ChunkMetadataORM",
        back_populates="book",
        cascade="all, delete-orphan",
        lazy="dynamic",  # Dynamic for large collections (millions of chunks)
    )

    # ── Table Constraints & Indexes ───────────────────────────────────────────
    __table_args__ = (
        Index("ix_books_tradition",        "tradition"),
        Index("ix_books_ingestion_status", "ingestion_status"),
        Index("ix_books_language",         "language"),
        Index("ix_books_is_deleted",       "is_deleted"),
        Index("ix_books_created_at",       "created_at"),
        # Composite: admin list queries filtering by tradition + status
        Index("ix_books_tradition_status", "tradition", "ingestion_status"),
    )
```

### 4.3 Migration Script

```python
# alembic/versions/001_create_books_table.py

def upgrade() -> None:
    # Create enum types first
    op.execute("CREATE TYPE tradition_enum AS ENUM ('vedic','western','chinese','hellenistic','tamil','arabic','tibetan')")
    op.execute("CREATE TYPE source_type_enum AS ENUM ('book','manuscript','article','commentary')")
    op.execute("CREATE TYPE ingestion_status_enum AS ENUM ('pending','processing','completed','failed','archived')")

    op.create_table(
        "books",
        sa.Column("id",               postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("title",            sa.String(500),  nullable=False),
        sa.Column("author",           sa.String(500),  nullable=True),
        sa.Column("tradition",        sa.Enum("tradition_enum", create_type=False), nullable=False),
        sa.Column("language",         sa.String(10),   nullable=False, server_default="en"),
        sa.Column("publication_year", sa.Integer,      nullable=True),
        sa.Column("source_type",      sa.Enum("source_type_enum", create_type=False), nullable=False),
        sa.Column("file_s3_path",     sa.String(2000), nullable=True),
        sa.Column("file_size_bytes",  sa.Integer,      nullable=True),
        sa.Column("file_mime_type",   sa.String(100),  nullable=True),
        sa.Column("page_count",       sa.Integer,      nullable=True),
        sa.Column("chunk_count",      sa.Integer,      nullable=False, server_default="0"),
        sa.Column("description",      sa.Text,         nullable=True),
        sa.Column("tags",             postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("ingestion_status", sa.Enum("ingestion_status_enum", create_type=False), nullable=False),
        sa.Column("is_deleted",       sa.Boolean,      nullable=False, server_default="false"),
        sa.Column("created_at",       sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at",       sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()),
    )
    op.create_index("ix_books_tradition",        "books", ["tradition"])
    op.create_index("ix_books_ingestion_status", "books", ["ingestion_status"])
    op.create_index("ix_books_language",         "books", ["language"])
    op.create_index("ix_books_is_deleted",       "books", ["is_deleted"])
    op.create_index("ix_books_created_at",       "books", ["created_at"])
    op.create_index("ix_books_tradition_status", "books", ["tradition", "ingestion_status"])


def downgrade() -> None:
    op.drop_table("books")
    op.execute("DROP TYPE IF EXISTS ingestion_status_enum")
    op.execute("DROP TYPE IF EXISTS source_type_enum")
    op.execute("DROP TYPE IF EXISTS tradition_enum")
```

### 4.4 Field Constraints

| Field | Constraint | Reason |
|-------|-----------|--------|
| `title` | NOT NULL, max 500 chars | Required for source attribution |
| `tradition` | NOT NULL, ENUM | Drives Pinecone namespace routing |
| `language` | NOT NULL, default 'en' | Drives OCR model selection |
| `ingestion_status` | NOT NULL | Required for pipeline state machine |
| `is_deleted` | NOT NULL, default false | Soft delete — never hard delete |
| `publication_year` | Nullable | Many classical texts have unknown dates |
| `file_s3_path` | Nullable | Set after upload completes |

---

## 5. IngestionJob Entity

### 5.1 Description

The `ingestion_jobs` table tracks the state machine of the ingestion pipeline for each book. A book has exactly one active ingestion job at a time, but may have multiple historical jobs (re-ingestion creates a new job record rather than updating the old one).

### 5.2 Pipeline Stage State Machine

```
PENDING → RUNNING[upload] → RUNNING[extraction] → RUNNING[cleaning]
        → RUNNING[chunking] → RUNNING[embedding] → RUNNING[indexing]
        → COMPLETED

At any RUNNING state: → FAILED (with error_message)
FAILED → PENDING (when re-ingestion is triggered, creates new job)
```

### 5.3 SQLAlchemy Model

```python
# services/ingestion-service/src/ingestion_service/db/models/ingestion_job.py

import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Float, Text, DateTime,
    Enum as SAEnum, ForeignKey, func, Index
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from ..base import Base
import enum


class JobStatus(str, enum.Enum):
    PENDING   = "pending"
    RUNNING   = "running"
    COMPLETED = "completed"
    FAILED    = "failed"
    CANCELLED = "cancelled"


class PipelineStage(str, enum.Enum):
    UPLOAD     = "upload"
    EXTRACTION = "extraction"
    CLEANING   = "cleaning"
    CHUNKING   = "chunking"
    EMBEDDING  = "embedding"
    INDEXING   = "indexing"
    COMPLETED  = "completed"


class IngestionJobORM(Base):
    __tablename__ = "ingestion_jobs"

    # ── Primary Key ──────────────────────────────────────────────────────────
    job_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
    )

    # ── Foreign Keys ──────────────────────────────────────────────────────────
    book_id = Column(
        UUID(as_uuid=True),
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
        comment="Parent book being ingested.",
    )

    # ── State ─────────────────────────────────────────────────────────────────
    status = Column(
        SAEnum(JobStatus, name="job_status_enum", create_type=True),
        nullable=False,
        default=JobStatus.PENDING,
        comment="Top-level job lifecycle status.",
    )
    stage = Column(
        SAEnum(PipelineStage, name="pipeline_stage_enum", create_type=True),
        nullable=True,
        comment="Current pipeline stage. NULL when status=PENDING.",
    )
    progress_percentage = Column(
        Float,
        nullable=False,
        default=0.0,
        comment="0.0 to 100.0. Updated by Celery worker at each stage boundary.",
    )

    # ── Progress Counters ─────────────────────────────────────────────────────
    pages_total = Column(
        Integer,
        nullable=True,
        comment="Total page count discovered during extraction.",
    )
    pages_processed = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Pages successfully processed so far.",
    )
    chunks_created = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Chunks created and indexed so far.",
    )
    vectors_upserted = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Vectors successfully upserted to Pinecone.",
    )

    # ── Error Tracking ────────────────────────────────────────────────────────
    error_message = Column(
        Text,
        nullable=True,
        comment="Last error message. Populated when status=FAILED.",
    )
    error_stage = Column(
        SAEnum(PipelineStage, name="pipeline_stage_enum", create_type=False),
        nullable=True,
        comment="Stage where failure occurred.",
    )
    retry_count = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Number of Celery retry attempts consumed.",
    )

    # ── Worker Identity ───────────────────────────────────────────────────────
    celery_task_id = Column(
        String(200),
        nullable=True,
        comment="Celery task UUID. Used for task revocation and status lookup.",
    )
    worker_id = Column(
        String(200),
        nullable=True,
        comment="Celery worker hostname. Example: celery@worker-pod-abc123",
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    started_at = Column(
        DateTime(timezone=True),
        nullable=True,
        comment="When Celery worker picked up this job.",
    )
    finished_at = Column(
        DateTime(timezone=True),
        nullable=True,
        comment="When job reached COMPLETED or FAILED status.",
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    book = relationship("BookORM", back_populates="ingestion_jobs")

    # ── Indexes ───────────────────────────────────────────────────────────────
    __table_args__ = (
        Index("ix_ingestion_jobs_book_id",   "book_id"),
        Index("ix_ingestion_jobs_status",    "status"),
        Index("ix_ingestion_jobs_celery_id", "celery_task_id"),
        Index("ix_ingestion_jobs_created_at","created_at"),
        # Composite: admin dashboard query — latest job per book
        Index("ix_ingestion_jobs_book_created", "book_id", "created_at"),
    )
```

### 5.4 How Celery Workers Update This Record

The Celery worker uses a synchronous SQLAlchemy session (NullPool — no connection sharing between processes) to update job state at each stage transition:

```python
# services/ingestion-service/src/ingestion_service/tasks/ingest_task.py

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

def _get_sync_session() -> Session:
    """
    Celery tasks use NullPool — each task creates and closes its own connections.
    This prevents connection pool state from leaking across forked worker processes.
    """
    engine = create_engine(settings.postgres_dsn, poolclass=NullPool)
    return Session(engine)


def _update_job_stage(
    session: Session,
    job_id: str,
    stage: PipelineStage,
    progress: float,
    **kwargs: Any,
) -> None:
    """
    Atomic stage update. Called at each pipeline boundary.
    kwargs can include: pages_processed, chunks_created, vectors_upserted.
    """
    session.execute(
        update(IngestionJobORM)
        .where(IngestionJobORM.job_id == job_id)
        .values(
            stage=stage,
            status=JobStatus.RUNNING,
            progress_percentage=progress,
            updated_at=func.now(),
            **kwargs,
        )
    )
    session.commit()


@celery_app.task(
    bind=True,
    name="ingestion.ingest_book",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def ingest_book(self, job_id: str, book_id: str, s3_path: str) -> dict:
    session = _get_sync_session()
    try:
        # Update worker identity on task pickup
        session.execute(
            update(IngestionJobORM)
            .where(IngestionJobORM.job_id == job_id)
            .values(
                started_at=func.now(),
                celery_task_id=self.request.id,
                worker_id=self.request.hostname,
                status=JobStatus.RUNNING,
                stage=PipelineStage.EXTRACTION,
            )
        )
        session.commit()

        # --- Stage: EXTRACTION ---
        _update_job_stage(session, job_id, PipelineStage.EXTRACTION, 10.0)
        pages = extract_text(s3_path)
        _update_job_stage(session, job_id, PipelineStage.EXTRACTION, 20.0, pages_total=len(pages))

        # --- Stage: CHUNKING ---
        _update_job_stage(session, job_id, PipelineStage.CHUNKING, 30.0)
        chunks = chunk_pages(pages)

        # --- Stage: EMBEDDING ---
        _update_job_stage(session, job_id, PipelineStage.EMBEDDING, 50.0)
        embedded = embed_chunks(chunks)  # Calls GPU endpoint in batches

        # --- Stage: INDEXING ---
        _update_job_stage(session, job_id, PipelineStage.INDEXING, 80.0)
        upserted = index_to_pinecone(embedded)

        # --- COMPLETED ---
        session.execute(
            update(IngestionJobORM)
            .where(IngestionJobORM.job_id == job_id)
            .values(
                status=JobStatus.COMPLETED,
                stage=PipelineStage.COMPLETED,
                progress_percentage=100.0,
                vectors_upserted=upserted,
                finished_at=func.now(),
            )
        )
        session.commit()

    except Exception as exc:
        session.execute(
            update(IngestionJobORM)
            .where(IngestionJobORM.job_id == job_id)
            .values(
                status=JobStatus.FAILED,
                error_message=str(exc),
                error_stage=get_current_stage(),
                finished_at=func.now(),
                retry_count=self.request.retries,
            )
        )
        session.commit()
        raise  # Re-raise triggers Celery autoretry
    finally:
        session.close()
```

---

## 6. ChunkMetadata Entity

### 6.1 Description

The `chunk_metadata` table stores one record per text chunk created during ingestion. This table serves two purposes: it is the source of truth for chunk identity and attribution, and it provides the JOIN bridge between Pinecone vector IDs and the PostgreSQL book registry.

At scale (2M+ chunks), this table requires careful indexing. The `text_preview` field is stored here to avoid fetching from S3 for source attribution in query responses.

### 6.2 SQLAlchemy Model

```python
# services/ingestion-service/src/ingestion_service/db/models/chunk_metadata.py

import uuid
from sqlalchemy import (
    Column, String, Integer, Text, Boolean,
    DateTime, Float, func, Index, UniqueConstraint, ForeignKey
)
from sqlalchemy.dialects.postgresql import UUID, ARRAY, JSONB
from sqlalchemy.orm import relationship
from ..base import Base


class ChunkMetadataORM(Base):
    __tablename__ = "chunk_metadata"

    # ── Primary Key ──────────────────────────────────────────────────────────
    chunk_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
        comment="Unique chunk ID. This exact value is used as the Pinecone vector ID.",
    )

    # ── Foreign Keys ──────────────────────────────────────────────────────────
    book_id = Column(
        UUID(as_uuid=True),
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
        comment="Parent book.",
    )
    job_id = Column(
        UUID(as_uuid=True),
        ForeignKey("ingestion_jobs.job_id", ondelete="SET NULL"),
        nullable=True,
        comment="Ingestion job that created this chunk.",
    )

    # ── Source Location ───────────────────────────────────────────────────────
    page_number = Column(
        Integer,
        nullable=True,
        comment="Source page number in original document. NULL for non-paginated texts.",
    )
    chunk_index = Column(
        Integer,
        nullable=False,
        comment="Zero-based sequential index within the book. Chunk 0, 1, 2, ...",
    )
    chapter_index = Column(
        Integer,
        nullable=True,
        comment="Zero-based chapter index within the book.",
    )
    section_title = Column(
        String(500),
        nullable=True,
        comment="Detected chapter or section title for this chunk.",
    )

    # ── Content ───────────────────────────────────────────────────────────────
    text_preview = Column(
        String(500),
        nullable=False,
        comment="First 500 characters of chunk text. Used for source attribution without S3 fetch.",
    )
    token_count = Column(
        Integer,
        nullable=False,
        comment="Token count measured by tiktoken cl100k_base.",
    )
    char_count = Column(
        Integer,
        nullable=False,
        comment="Character count.",
    )
    text_s3_path = Column(
        String(2000),
        nullable=True,
        comment="S3 URI for full chunk text. Example: s3://akre-docs/books/{book_id}/chunks/{chunk_id}.txt",
    )

    # ── Semantic Metadata (Populated by MetadataTagger) ───────────────────────
    astrology_topics = Column(
        ARRAY(String),
        nullable=False,
        default=list,
        comment="Detected astrology topics. Example: ['marriage', 'saturn', 'delays']",
    )
    planets_mentioned = Column(
        ARRAY(String),
        nullable=False,
        default=list,
        comment="Canonical planet names. Example: ['saturn', 'mars']",
    )
    houses_mentioned = Column(
        ARRAY(String),
        nullable=False,
        default=list,
        comment="House numbers as strings. Example: ['7', '10']",
    )
    signs_mentioned = Column(
        ARRAY(String),
        nullable=False,
        default=list,
        comment="Zodiac sign names. Example: ['capricorn', 'scorpio']",
    )

    # ── Content Flags ─────────────────────────────────────────────────────────
    has_table = Column(
        Boolean,
        nullable=False,
        default=False,
        comment="True if chunk contains tabular data.",
    )
    has_verse = Column(
        Boolean,
        nullable=False,
        default=False,
        comment="True if chunk contains Sanskrit shloka or verse.",
    )
    language = Column(
        String(10),
        nullable=False,
        default="en",
        comment="Detected language of this specific chunk.",
    )

    # ── Vector Reference ──────────────────────────────────────────────────────
    embedding_model = Column(
        String(100),
        nullable=True,
        default="bge-large-en-v1.5",
        comment="Model used to generate this chunk's vector.",
    )
    embedding_vector_id = Column(
        String(200),
        nullable=True,
        comment="Pinecone vector ID. Equals str(chunk_id) for consistency.",
    )
    is_indexed = Column(
        Boolean,
        nullable=False,
        default=False,
        comment="True after successful Pinecone upsert.",
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    book = relationship("BookORM", back_populates="chunks")

    # ── Constraints & Indexes ─────────────────────────────────────────────────
    __table_args__ = (
        UniqueConstraint("book_id", "chunk_index", name="uq_chunk_book_index"),
        Index("ix_chunk_book_id",          "book_id"),
        Index("ix_chunk_job_id",           "job_id"),
        Index("ix_chunk_page_number",      "page_number"),
        Index("ix_chunk_is_indexed",       "is_indexed"),
        Index("ix_chunk_embedding_id",     "embedding_vector_id"),
        Index("ix_chunk_planets",          "planets_mentioned", postgresql_using="gin"),
        Index("ix_chunk_topics",           "astrology_topics",   postgresql_using="gin"),
        # Composite: fast sequential chunk retrieval within a book
        Index("ix_chunk_book_chunk_index", "book_id", "chunk_index"),
    )
```

### 6.3 Chunk ID as Pinecone Vector ID

The `chunk_id` UUID is used directly as the Pinecone vector ID (as a string):

```python
# During ingestion — the two IDs are always the same value
chunk_orm.chunk_id          = uuid.uuid4()
pinecone_vector_id          = str(chunk_orm.chunk_id)   # Same value, string format
chunk_orm.embedding_vector_id = pinecone_vector_id

# During query — look up PostgreSQL record using Pinecone result
pinecone_results = index.query(vector=query_vector, top_k=20)
chunk_ids = [UUID(match.id) for match in pinecone_results.matches]
chunks = session.query(ChunkMetadataORM).filter(
    ChunkMetadataORM.chunk_id.in_(chunk_ids)
).all()
```

---

## 7. Vector Database Metadata Schema (Pinecone)

### 7.1 Overview

Pinecone metadata is a flat key-value store attached to each vector. It enables pre-filtering before ANN search (reducing the candidate pool) and provides source attribution without requiring a PostgreSQL join during retrieval.

**Critical constraint:** Pinecone metadata is limited to **40KB per vector**. The schema below produces ~2-4KB per chunk. Do not store full chunk text in Pinecone metadata — use `text_preview` only.

### 7.2 Complete Metadata Schema

```python
# packages/akre-core/src/akre_core/models/chunk.py

from pydantic import BaseModel, Field
from typing import Literal
import uuid


class PineconeMetadata(BaseModel):
    """
    Flat metadata attached to each Pinecone vector.
    Keys are snake_case strings. Values must be str, int, float, bool, or list[str].
    Pinecone does NOT support nested objects — all metadata is flat.
    """

    # ── Identification ────────────────────────────────────────────────────────
    chunk_id: str = Field(
        description="UUID string. Equals the Pinecone vector ID.",
        example="550e8400-e29b-41d4-a716-446655440000",
    )
    book_id: str = Field(
        description="UUID string of parent book.",
        example="6ba7b810-9dad-11d1-80b4-00c04fd430c8",
    )

    # ── Source Attribution ────────────────────────────────────────────────────
    book_title: str = Field(
        description="Full title for source citation.",
        example="Brihat Parasara Hora Shastra",
    )
    author: str = Field(
        default="Unknown",
        description="Author name or 'Unknown'.",
    )
    tradition: Literal["vedic", "western", "chinese", "hellenistic", "tamil", "arabic", "tibetan"] = Field(
        description="Astrology tradition. Matches Pinecone namespace.",
    )
    language: str = Field(
        default="en",
        description="ISO 639-1 language code of this chunk.",
    )
    publication_year: int | None = Field(
        default=None,
        description="Year of composition/publication. Negative for BCE.",
    )

    # ── Navigation ────────────────────────────────────────────────────────────
    chapter_index: int | None = Field(
        default=None,
        description="Zero-based chapter index within the book.",
    )
    section_title: str | None = Field(
        default=None,
        description="Chapter or section title.",
        example="Effects of Saturn in Houses",
    )
    page_number: int | None = Field(
        default=None,
        description="Source page number. NULL for non-paginated texts.",
    )
    chunk_index: int = Field(
        description="Sequential chunk index within the book. Used for context window ordering.",
    )

    # ── Semantic Filters (Critical for retrieval filtering) ───────────────────
    planets_mentioned: list[str] = Field(
        default_factory=list,
        description="Canonical lowercase planet names. Used for $in metadata filter.",
        example=["saturn", "mars"],
    )
    houses_mentioned: list[str] = Field(
        default_factory=list,
        description="House numbers as strings. Used for $in metadata filter.",
        example=["7", "10"],
    )
    signs_mentioned: list[str] = Field(
        default_factory=list,
        description="Lowercase zodiac sign names.",
        example=["capricorn", "scorpio"],
    )
    astrology_topics: list[str] = Field(
        default_factory=list,
        description="Semantic topic tags.",
        example=["marriage", "delays", "karaka"],
    )

    # ── Content Flags ─────────────────────────────────────────────────────────
    has_table: bool = Field(default=False)
    has_verse: bool = Field(default=False)

    # ── Preview ───────────────────────────────────────────────────────────────
    text_preview: str = Field(
        description="First 300 characters of chunk text. Used for response snippets.",
        max_length=300,
    )

    # ── Embedding Metadata ────────────────────────────────────────────────────
    embedding_model: str = Field(
        default="bge-large-en-v1.5",
        description="Model that generated this vector. Enables model version tracking.",
    )
```

### 7.3 Pinecone Upsert Format

```python
# packages/akre-core/src/akre_core/retrieval/vector_store.py

def _build_pinecone_record(
    chunk: ChunkORM,
    vector: list[float],
    metadata: PineconeMetadata,
) -> dict:
    """Convert a chunk and its embedding into a Pinecone upsert record."""
    return {
        "id":       str(chunk.chunk_id),    # Vector ID = chunk_id UUID string
        "values":   vector,                  # 1024-dim L2-normalised float list
        "metadata": metadata.model_dump(    # Flat dict; exclude None values
            exclude_none=True,
            mode="json",                     # Ensures UUID and Enum serialised as str
        ),
    }
```

### 7.4 Namespace Strategy

| Namespace | Content | Example Pinecone Query |
|-----------|---------|----------------------|
| `vedic` | Vedic/Jyotish texts | `index.query(vector=v, namespace="vedic")` |
| `western` | Western/Tropical texts | `index.query(vector=v, namespace="western")` |
| `chinese` | Chinese astrology texts | `index.query(vector=v, namespace="chinese")` |
| `hellenistic` | Hellenistic texts | `index.query(vector=v, namespace="hellenistic")` |
| `tamil` | Tamil astrology texts | `index.query(vector=v, namespace="tamil")` |

**Fan-out query (no tradition filter):**

```python
# When user does not specify tradition, search all namespaces
NAMESPACES = ["vedic", "western", "chinese", "hellenistic", "tamil"]
results = []
for ns in NAMESPACES:
    ns_results = index.query(vector=query_vector, top_k=5, namespace=ns, filter=metadata_filter)
    results.extend(ns_results.matches)
# Merge and re-sort by score
results.sort(key=lambda m: m.score, reverse=True)
top_20 = results[:20]
```

### 7.5 Metadata Filtering Examples

```python
# Filter: Saturn in 7th house, Vedic tradition
filter_dict = {
    "$and": [
        {"planets_mentioned": {"$in": ["saturn"]}},
        {"houses_mentioned":  {"$in": ["7"]}},
        {"tradition":         {"$eq": "vedic"}},
    ]
}

# Filter: Marriage topics in any tradition
filter_dict = {"astrology_topics": {"$in": ["marriage", "spouse", "partnership"]}}

# Filter: Specific book only
filter_dict = {"book_id": {"$eq": "550e8400-e29b-41d4-a716-446655440000"}}

# No filter (None = unrestricted ANN search)
filter_dict = None
```

---

## 8. QueryLog Entity

### 8.1 Description

The `query_logs` table persists every query served by the system. Query logs serve three purposes:
1. **Debugging**: Trace exactly what was retrieved and generated for a specific query
2. **Analytics**: Measure system performance, identify popular topics, track fallback rates
3. **Evaluation**: Build labelled datasets for offline retrieval and faithfulness evaluation

### 8.2 SQLAlchemy Model

```python
# services/query-service/src/query_service/db/models/query_log.py

import uuid
from sqlalchemy import (
    Column, String, Text, Integer, Float,
    Boolean, DateTime, func, Index
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from ..base import Base


class QueryLogORM(Base):
    __tablename__ = "query_logs"

    # ── Primary Key ──────────────────────────────────────────────────────────
    query_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
        comment="Query ID. Returned in API response for client-side tracing.",
    )

    # ── Request ───────────────────────────────────────────────────────────────
    query_text = Column(
        Text,
        nullable=False,
        comment="Original query text as submitted by the client.",
    )
    query_text_hash = Column(
        String(64),
        nullable=False,
        comment="SHA-256 of normalised query text. Used for cache hit analysis.",
    )
    filters_applied = Column(
        JSONB,
        nullable=True,
        comment="Metadata filters submitted with the query. NULL if no filters.",
    )
    top_k_requested = Column(
        Integer,
        nullable=False,
        default=5,
        comment="Number of sources requested by the client.",
    )
    api_key_id = Column(
        UUID(as_uuid=True),
        nullable=True,
        comment="API key used for this request. NULL for anonymous (dev).",
    )

    # ── Pipeline Latencies ────────────────────────────────────────────────────
    embedding_latency_ms = Column(
        Integer,
        nullable=True,
        comment="Time to generate query embedding (or serve from cache).",
    )
    embedding_cache_hit = Column(
        Boolean,
        nullable=False,
        default=False,
        comment="True if embedding was served from Redis cache.",
    )
    retrieval_latency_ms = Column(
        Integer,
        nullable=True,
        comment="Time for Pinecone ANN search.",
    )
    candidates_retrieved = Column(
        Integer,
        nullable=True,
        comment="Number of candidates returned by ANN search (pre-rerank).",
    )
    rerank_latency_ms = Column(
        Integer,
        nullable=True,
        comment="Time for cross-encoder reranking.",
    )
    generation_latency_ms = Column(
        Integer,
        nullable=True,
        comment="Time for GPT-4o generation. NULL for fallback responses.",
    )
    total_latency_ms = Column(
        Integer,
        nullable=True,
        comment="Wall-clock time from request receipt to response sent.",
    )

    # ── Result ────────────────────────────────────────────────────────────────
    final_answer = Column(
        Text,
        nullable=True,
        comment="Generated answer text. NULL for fallback responses.",
    )
    sources_used = Column(
        JSONB,
        nullable=False,
        default=list,
        comment="""
            JSON array of source chunk references used in answer.
            Schema: [{"chunk_id": str, "book_title": str, "chapter": str,
                      "relevance_score": float, "page": int|null}]
        """,
    )
    sources_count = Column(
        Integer,
        nullable=False,
        default=0,
        comment="Count of source chunks used.",
    )
    confidence_score = Column(
        Float,
        nullable=True,
        comment="Sigmoid-normalised top reranker score. Range: 0.0–1.0.",
    )
    confidence_level = Column(
        String(20),
        nullable=False,
        default="not_found",
        comment="Confidence enum value: 'high', 'medium', 'low', 'not_found'.",
    )
    is_fallback = Column(
        Boolean,
        nullable=False,
        default=False,
        comment="True if no answer found in knowledge base.",
    )

    # ── LLM Metadata ──────────────────────────────────────────────────────────
    prompt_tokens = Column(
        Integer,
        nullable=True,
        comment="OpenAI prompt token count.",
    )
    completion_tokens = Column(
        Integer,
        nullable=True,
        comment="OpenAI completion token count.",
    )
    llm_model = Column(
        String(50),
        nullable=True,
        default="gpt-4o",
        comment="LLM model used for generation.",
    )

    # ── Timestamp ─────────────────────────────────────────────────────────────
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # ── Indexes ───────────────────────────────────────────────────────────────
    __table_args__ = (
        Index("ix_query_log_created_at",     "created_at"),
        Index("ix_query_log_api_key",        "api_key_id"),
        Index("ix_query_log_confidence",     "confidence_level"),
        Index("ix_query_log_is_fallback",    "is_fallback"),
        Index("ix_query_log_query_hash",     "query_text_hash"),
        # Composite: time-series analytics queries
        Index("ix_query_log_key_time",       "api_key_id", "created_at"),
    )
```

### 8.3 Why Query Logging is Important for Evaluation

```
Query Log → Evaluation Pipeline
════════════════════════════════

Step 1: Select sample from query_logs WHERE created_at > NOW() - INTERVAL '7 days'
Step 2: Filter WHERE is_fallback = false AND confidence_level IN ('high', 'medium')
Step 3: For each sampled query, call LLM-as-judge to evaluate faithfulness
Step 4: Compare confidence_score vs actual faithfulness to calibrate thresholds
Step 5: Analyse latency percentiles: P50/P95/P99 by query type
Step 6: Track fallback_rate over time to detect corpus coverage gaps
Step 7: Build labelled eval dataset from high-quality logged queries
```

---

## 9. ImageQueryLog Entity

### 9.1 Description

The `image_query_logs` table is a specialised log for queries where the user uploads an image (Kundli chart, scanned page, etc.). It extends the query log concept with OCR-specific fields and retains the S3 path to the uploaded image for debugging.

### 9.2 SQLAlchemy Model

```python
# services/image-service/src/image_service/db/models/image_query_log.py

import uuid
from sqlalchemy import (
    Column, String, Text, Integer, Float,
    Boolean, DateTime, func, Index, ForeignKey
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from ..base import Base


class ImageQueryLogORM(Base):
    __tablename__ = "image_query_logs"

    # ── Primary Key ──────────────────────────────────────────────────────────
    image_query_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
    )

    # ── Link to Standard Query Log (optional, set after RAG pipeline runs) ───
    query_id = Column(
        UUID(as_uuid=True),
        nullable=True,
        comment="References query_logs.query_id after RAG pipeline completes.",
    )

    # ── OCR Input ─────────────────────────────────────────────────────────────
    image_s3_path = Column(
        String(2000),
        nullable=False,
        comment="S3 URI of uploaded image. Example: s3://akre-uploads/images/{image_query_id}/original.png",
    )
    image_mime_type = Column(
        String(100),
        nullable=True,
        comment="Detected MIME type of the uploaded image.",
    )
    image_size_bytes = Column(
        Integer,
        nullable=True,
        comment="File size of the uploaded image in bytes.",
    )

    # ── OCR Results ───────────────────────────────────────────────────────────
    extracted_text = Column(
        Text,
        nullable=True,
        comment="Full OCR-extracted text before cleaning.",
    )
    cleaned_text = Column(
        Text,
        nullable=True,
        comment="OCR text after cleaning and spell correction.",
    )
    text_hint = Column(
        Text,
        nullable=True,
        comment="Optional text hint provided by the client alongside the image.",
    )
    final_query_used = Column(
        Text,
        nullable=True,
        comment="Combined text fed into retrieval pipeline: cleaned_text + text_hint.",
    )
    ocr_confidence = Column(
        Float,
        nullable=True,
        comment="Average confidence across all OCR text blocks. Range: 0.0–1.0.",
    )
    ocr_blocks_total = Column(
        Integer,
        nullable=True,
        comment="Total text blocks detected by PaddleOCR.",
    )
    ocr_blocks_discarded = Column(
        Integer,
        nullable=True,
        comment="Blocks discarded due to confidence below BLOCK_DISCARD_THRESHOLD (0.30).",
    )
    low_ocr_quality = Column(
        Boolean,
        nullable=False,
        default=False,
        comment="True if avg_confidence < PAGE_CONFIDENCE_THRESHOLD (0.50).",
    )

    # ── OCR Pipeline Timing ───────────────────────────────────────────────────
    preprocessing_latency_ms = Column(
        Integer,
        nullable=True,
        comment="Time for OpenCV preprocessing (deskew, denoise, contrast).",
    )
    ocr_latency_ms = Column(
        Integer,
        nullable=True,
        comment="Time for PaddleOCR text detection and recognition.",
    )
    postprocessing_latency_ms = Column(
        Integer,
        nullable=True,
        comment="Time for reading-order assembly and spell correction.",
    )

    # ── Answer ────────────────────────────────────────────────────────────────
    answer = Column(
        Text,
        nullable=True,
        comment="Final generated answer after full RAG pipeline.",
    )
    confidence_level = Column(
        String(20),
        nullable=True,
        comment="Confidence enum value from RAG pipeline.",
    )

    # ── Timestamp ─────────────────────────────────────────────────────────────
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # ── Indexes ───────────────────────────────────────────────────────────────
    __table_args__ = (
        Index("ix_image_query_created_at",   "created_at"),
        Index("ix_image_query_low_ocr",      "low_ocr_quality"),
        Index("ix_image_query_query_id",     "query_id"),
    )
```

### 9.3 Relation to OCR Pipeline

```
IMAGE UPLOAD → image_query_logs record created with image_s3_path
                    │
                    ▼
              OCR Pipeline runs
                    │
                    ├── extracted_text populated
                    ├── ocr_confidence populated
                    ├── low_ocr_quality set
                    └── preprocessing/ocr/postprocessing latencies recorded
                    │
                    ▼
              RAG Pipeline runs (uses final_query_used)
                    │
                    ├── query_id linked to query_logs table
                    └── answer populated
```

**Image retention policy:** Images uploaded for query purposes (not ingestion) are stored in S3 for 30 days then deleted. The `image_s3_path` remains in the log record but the file is gone. The `extracted_text` and `cleaned_text` columns preserve the content indefinitely for debugging.

---

## 10. APIKey Entity

### 10.1 Description

The `api_keys` table stores authentication credentials for all API consumers. Raw API keys are **never stored** — only the SHA-256 hash of the key is persisted. The raw key is returned exactly once at creation and never again.

### 10.2 SQLAlchemy Model

```python
# packages/akre-common/src/akre_common/db/models/api_key.py

import uuid
import hashlib
from sqlalchemy import (
    Column, String, Integer, Boolean,
    DateTime, Text, func, Index, UniqueConstraint,
    Enum as SAEnum
)
from sqlalchemy.dialects.postgresql import UUID
from ..base import Base
import enum


class KeyScope(str, enum.Enum):
    QUERY = "query"    # Can access: POST /v1/query, POST /v1/query/image, GET /v1/health
    ADMIN = "admin"    # Can access: all query endpoints + all /v1/admin/* endpoints


class APIKeyORM(Base):
    __tablename__ = "api_keys"

    # ── Primary Key ──────────────────────────────────────────────────────────
    api_key_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
        comment="Internal key identifier. Returned in API responses for audit.",
    )

    # ── Security ──────────────────────────────────────────────────────────────
    key_hash = Column(
        String(64),
        nullable=False,
        unique=True,
        comment="SHA-256 hex digest of the raw API key. Raw key never stored.",
    )
    key_prefix = Column(
        String(8),
        nullable=False,
        comment="First 8 characters of the raw key for identification (e.g., 'akre_abc'). Not a secret.",
    )

    # ── Authorisation ─────────────────────────────────────────────────────────
    scope = Column(
        SAEnum(KeyScope, name="key_scope_enum", create_type=True),
        nullable=False,
        default=KeyScope.QUERY,
        comment="Access scope. 'admin' required for ingestion endpoints.",
    )
    rate_limit_per_minute = Column(
        Integer,
        nullable=False,
        default=100,
        comment="Max requests per minute. Enforced by Redis sliding window.",
    )

    # ── Metadata ──────────────────────────────────────────────────────────────
    label = Column(
        String(200),
        nullable=True,
        comment="Human-readable label. Example: 'Production iOS App', 'Internal Admin'.",
    )
    created_by = Column(
        String(200),
        nullable=True,
        comment="Identifier of the admin who created this key.",
    )
    notes = Column(
        Text,
        nullable=True,
        comment="Optional notes about this key's purpose or owner.",
    )

    # ── Lifecycle ─────────────────────────────────────────────────────────────
    is_active = Column(
        Boolean,
        nullable=False,
        default=True,
        comment="Set to false to deactivate without deleting (preserves audit trail).",
    )
    last_used_at = Column(
        DateTime(timezone=True),
        nullable=True,
        comment="Last time this key successfully authenticated. Updated async.",
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    revoked_at = Column(
        DateTime(timezone=True),
        nullable=True,
        comment="Populated when key is deactivated. NULL for active keys.",
    )

    # ── Constraints & Indexes ─────────────────────────────────────────────────
    __table_args__ = (
        UniqueConstraint("key_hash", name="uq_api_key_hash"),
        Index("ix_api_key_hash",      "key_hash"),      # Primary lookup path
        Index("ix_api_key_is_active", "is_active"),
        Index("ix_api_key_scope",     "scope"),
        Index("ix_api_key_prefix",    "key_prefix"),    # Admin listing by prefix
    )


# ── Key Generation Utility ────────────────────────────────────────────────────

def generate_api_key() -> tuple[str, str, str]:
    """
    Generate a new API key.
    Returns: (raw_key, key_hash, key_prefix)
    The raw_key must be returned to the caller exactly once and then discarded.
    """
    import secrets
    raw_key    = f"akre_{secrets.token_urlsafe(32)}"
    key_hash   = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    key_prefix = raw_key[:8]
    return raw_key, key_hash, key_prefix
```

### 10.3 Security Practices

```python
# ── Authentication flow ──────────────────────────────────────────────────────

# 1. Client sends: X-API-Key: akre_abc123...
# 2. Server computes: incoming_hash = sha256(raw_key)
# 3. Server queries: SELECT * FROM api_keys WHERE key_hash = incoming_hash AND is_active = true
# 4. Server checks scope for admin endpoints
# 5. Server updates last_used_at ASYNCHRONOUSLY (does not block request)

# NEVER:
# - Log the raw API key at any log level
# - Return the raw API key in any API response after creation
# - Store the raw key in any field other than a temporary in-memory variable
# - Include the raw key in error messages

# Rate limit Redis key pattern:
# "rl:{api_key_id}:{unix_minute}"  e.g. "rl:550e8400-...:28125600"
# Value: integer count incremented per request, TTL=120s
```

---

## 11. SystemMetrics Entity

### 11.1 Description

The `system_metrics` table provides a time-series store for operational metrics that need SQL-queryable history. This supplements Prometheus (real-time) with persistent data for trend analysis and SLA reporting.

### 11.2 SQLAlchemy Model

```python
# packages/akre-common/src/akre_common/db/models/system_metrics.py

import uuid
from sqlalchemy import (
    Column, String, Float, Integer,
    DateTime, func, Index
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from ..base import Base


class SystemMetricsORM(Base):
    __tablename__ = "system_metrics"

    metric_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # ── Metric Identity ───────────────────────────────────────────────────────
    metric_name = Column(
        String(100),
        nullable=False,
        comment="""
            Dotted metric name. Examples:
            - query.latency_p95_ms
            - ingestion.duration_seconds
            - retrieval.precision_at_5
            - embedding.cache_hit_rate
        """,
    )
    service_name = Column(
        String(50),
        nullable=False,
        comment="Service that emitted this metric: 'query-service', 'ingestion-worker', etc.",
    )

    # ── Value ─────────────────────────────────────────────────────────────────
    value = Column(Float, nullable=False, comment="Numeric metric value.")
    unit = Column(String(20), nullable=True, comment="Unit: 'ms', 'seconds', 'count', 'ratio'.")
    tags = Column(
        JSONB,
        nullable=False,
        default=dict,
        comment="Key-value tags for dimensionality. Example: {'tradition': 'vedic', 'namespace': 'vedic'}",
    )

    # ── Timestamp ─────────────────────────────────────────────────────────────
    recorded_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_metrics_name",        "metric_name"),
        Index("ix_metrics_service",     "service_name"),
        Index("ix_metrics_recorded_at", "recorded_at"),
        Index("ix_metrics_name_time",   "metric_name", "recorded_at"),
    )
```

---

## 12. Redis Data Structures

### 12.1 Overview

Redis serves three distinct functions in AKRE: embedding cache, Celery task broker/backend, and rate limiting. These functions use different Redis databases to avoid key collisions:

| Redis DB | Purpose | Max Memory |
|----------|---------|-----------|
| DB 0 | Application cache (embeddings, query results) | 4GB |
| DB 1 | Celery broker + task results | 2GB |
| DB 2 | Rate limiting counters | 256MB |

### 12.2 Embedding Cache

```python
# Key pattern: emb:q:{sha256_of_normalised_query}
# Value: JSON-serialised list[float] (1024 floats ≈ 8KB per entry)
# TTL: 3600 seconds (1 hour)
# Redis DB: 0

KEY_FORMAT     = "emb:q:{sha256}"
VALUE_FORMAT   = json.dumps(vector)   # list[float], 1024 elements
TTL_SECONDS    = 3600
MAX_ENTRIES    = 500_000              # ~4GB at 8KB each; evict with allkeys-lru

# Operations:
# GET  emb:q:{hash}     → b'[0.1, 0.2, ...]'  or None
# SET  emb:q:{hash}     b'[...]'  EX 3600
# INCR metrics:embedding_cache_hits   (counter for Prometheus)
```

### 12.3 Query Result Cache (Future)

```python
# Key pattern: query:cache:{sha256_of_query_and_filters}
# Value: JSON-serialised QueryResponse
# TTL: 300 seconds (5 minutes) — invalidated on book update
# Redis DB: 0

KEY_FORMAT   = "query:cache:{sha256}"  # sha256(f"{query}|{sorted_filters}")
VALUE_FORMAT = query_response.model_dump_json()
TTL_SECONDS  = 300

# Invalidation: when a book's ingestion completes, delete all cached entries
# in the affected namespace using SCAN + DELETE pattern:
# SCAN 0 MATCH query:cache:* COUNT 100  → iterate and delete
```

### 12.4 Celery Task Queue

```python
# Broker: redis://redis:6379/1
# Backend: redis://redis:6379/1
# Queue name: akre-ingestion

# Key patterns (managed by Celery — do not manipulate directly):
# celery:queue:akre-ingestion         → List of pending task messages
# celery-task-meta-{task_id}          → Task result JSON (TTL: 86400s)

# Celery configuration:
CELERY_CONFIG = {
    "broker_url":            "redis://redis:6379/1",
    "result_backend":        "redis://redis:6379/1",
    "task_default_queue":    "akre-ingestion",
    "task_routes": {
        "ingestion.ingest_book": {"queue": "akre-ingestion"},
    },
    "task_serializer":       "json",
    "result_serializer":     "json",
    "accept_content":        ["json"],
    "result_expires":        86400,    # 24 hours
    "task_acks_late":        True,     # Ack after completion, not receipt
    "worker_prefetch_multiplier": 1,   # One task at a time per worker (CPU-bound work)
}
```

### 12.5 Rate Limiting

```python
# Key pattern: rl:{api_key_id}:{unix_minute}
# Value: integer request count
# TTL: 120 seconds (2-minute TTL ensures cleanup)
# Redis DB: 2

KEY_FORMAT = "rl:{api_key_id}:{unix_minute}"  # unix_minute = int(time.time() // 60)
# Example: "rl:550e8400-e29b-41d4-a716-446655440000:28125600"

# Check + increment in one atomic operation:
# INCR rl:{key_id}:{minute}  → returns new count
# EXPIRE rl:{key_id}:{minute} 120  (only on first call when count == 1)
# If count > limit: raise RateLimitError

# Separate tracking for health endpoint (no rate limit):
# /v1/health and /metrics are exempt from rate limiting
```

### 12.6 Complete Redis Key Registry

```
Redis DB 0 (Application Cache)
══════════════════════════════
emb:q:{sha256}                    Embedding vector (TTL: 3600s)
query:cache:{sha256}              Full QueryResponse (TTL: 300s) [FUTURE]
book:meta:{book_id}               Book metadata cache (TTL: 600s) [FUTURE]

Redis DB 1 (Celery)
═══════════════════
celery:queue:akre-ingestion       Task queue (List)
celery-task-meta-{task_id}        Task result (TTL: 86400s)
_kombu.binding.akre-ingestion     Celery binding key

Redis DB 2 (Rate Limiting)
══════════════════════════
rl:{api_key_id}:{unix_minute}     Request counter (TTL: 120s)
metrics:embedding_cache_hits      Cache hit counter (no TTL)
metrics:embedding_cache_misses    Cache miss counter (no TTL)
metrics:fallback_total            Fallback response counter (no TTL)
```

---

## 13. S3 Storage Structure

### 13.1 Bucket Layout

```
S3 Bucket: akre-documents (production) / akre-documents-staging (staging)
════════════════════════════════════════════════════════════════════════════

books/
  {book_id}/
    original.pdf                  ← Uploaded original file (any format)
    original_mime.txt             ← Detected MIME type (e.g., "application/pdf")
    metadata.json                 ← BookMetadata at time of upload
    pages/
      page_001.png                ← Rasterised pages (scanned PDFs only)
      page_002.png
      ...
    text/
      extracted_raw.txt           ← Raw text before cleaning
      extracted_clean.txt         ← Cleaned text after TextCleaner
    chunks/
      {chunk_id}.txt              ← Full text of individual chunks
      ...
    ingestion/
      job_{job_id}_log.jsonl      ← Structured log for this ingestion run


S3 Bucket: akre-uploads (upload staging — short retention)
══════════════════════════════════════════════════════════
images/
  {image_query_id}/
    original.{ext}                ← User-uploaded image for image query
    preprocessed.png              ← After OpenCV preprocessing (debug only)


S3 Bucket: akre-eval (evaluation data — long retention)
══════════════════════════════════════════════════════
eval/
  datasets/
    baseline_200q.jsonl           ← Labelled evaluation dataset
    results_{date}.json           ← Evaluation run results
  exports/
    query_logs_{date}.parquet     ← Exported query logs for offline analysis
```

### 13.2 Key Naming Conventions

| Object Type | S3 Key Pattern | Example |
|-------------|---------------|---------|
| Original book file | `books/{book_id}/original.pdf` | `books/550e8400-e29b-41d4-a716-446655440000/original.pdf` |
| Book page image | `books/{book_id}/pages/page_{n:03d}.png` | `books/.../pages/page_042.png` |
| Chunk text | `books/{book_id}/chunks/{chunk_id}.txt` | `books/.../chunks/6ba7b810-9dad-....txt` |
| Query image | `images/{image_query_id}/original.{ext}` | `images/7c9e6679-7425-.../original.png` |
| Ingestion log | `books/{book_id}/ingestion/job_{job_id}_log.jsonl` | `books/.../ingestion/job_abc123_log.jsonl` |

### 13.3 Lifecycle Policies

```yaml
# S3 Lifecycle Rules (applied per bucket prefix)

akre-documents:
  books/*/pages/*.png:
    # Page images only needed during ingestion; delete after job completes
    Expiration: 7 days after object creation
    # Exception: retain if is_scanned=true and book is re-ingested within 30 days

  books/*/text/extracted_raw.txt:
    # Raw extraction preserved for debugging (30 days)
    Expiration: 30 days

  books/*/text/extracted_clean.txt:
    # Clean text retained indefinitely (source of re-embedding)
    Expiration: Never

  books/*/chunks/*.txt:
    # Chunk text retained indefinitely (authoritative text source)
    Expiration: Never

  books/*/ingestion/*.jsonl:
    # Ingestion logs retained for compliance (1 year)
    Expiration: 365 days

akre-uploads:
  images/*:
    # Query images retained for debugging (30 days)
    Expiration: 30 days
    # Images are never retained beyond this for privacy
```

### 13.4 S3 Access Patterns

```python
# Path construction utilities
# packages/akre-storage/src/akre_storage/s3_paths.py

from uuid import UUID

def book_original_path(book_id: UUID, extension: str = "pdf") -> str:
    return f"books/{book_id}/original.{extension}"

def book_page_path(book_id: UUID, page_number: int) -> str:
    return f"books/{book_id}/pages/page_{page_number:03d}.png"

def chunk_text_path(book_id: UUID, chunk_id: UUID) -> str:
    return f"books/{book_id}/chunks/{chunk_id}.txt"

def image_query_path(image_query_id: UUID, extension: str) -> str:
    return f"images/{image_query_id}/original.{extension}"

def ingestion_log_path(book_id: UUID, job_id: UUID) -> str:
    return f"books/{book_id}/ingestion/job_{job_id}_log.jsonl"
```

---

## 14. Pydantic Models

### 14.1 Request Models

```python
# packages/akre-core/src/akre_core/models/requests.py

from __future__ import annotations
from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Literal
import uuid


class QueryFilters(BaseModel):
    """Optional metadata filters applied at Pinecone search layer."""
    model_config = {"str_strip_whitespace": True}

    planet: list[str] | None = Field(
        default=None,
        description="Filter by planets mentioned. Values are lowercase canonical names.",
        examples=[["saturn", "mars"]],
    )
    house: list[str] | None = Field(
        default=None,
        description="Filter by house numbers as strings.",
        examples=[["7", "10"]],
    )
    sign: list[str] | None = Field(
        default=None,
        description="Filter by zodiac signs (lowercase).",
        examples=[["capricorn"]],
    )
    topic: list[str] | None = Field(
        default=None,
        description="Filter by astrology topic tags.",
        examples=[["marriage", "delays"]],
    )
    book_name: str | None = Field(
        default=None,
        description="Restrict results to a specific book title.",
        examples=["Brihat Parasara Hora Shastra"],
    )
    tradition: Literal["vedic", "western", "chinese", "hellenistic", "tamil", "arabic", "tibetan"] | None = Field(
        default=None,
        description="Restrict results to a specific tradition (routes to Pinecone namespace).",
    )

    @field_validator("planet", "sign", "topic", mode="before")
    @classmethod
    def lowercase_list(cls, v: list[str] | None) -> list[str] | None:
        if v is not None:
            return [item.lower().strip() for item in v]
        return v


class QueryRequest(BaseModel):
    """POST /v1/query request body."""
    model_config = {"str_strip_whitespace": True}

    query: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        description="Natural language astrology question.",
        examples=["What does Saturn in the 7th house indicate for marriage?"],
    )
    filters: QueryFilters | None = Field(
        default=None,
        description="Optional metadata filters to narrow retrieval scope.",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Number of source chunks to include in response.",
    )
    include_sources: bool = Field(
        default=True,
        description="Whether to include source chunk details in response.",
    )

    @field_validator("query")
    @classmethod
    def query_must_contain_alpha(cls, v: str) -> str:
        alpha_count = sum(1 for c in v if c.isalpha())
        if alpha_count < 3:
            raise ValueError("Query must contain at least 3 alphabetic characters.")
        return v


class IngestBookRequest(BaseModel):
    """Metadata submitted with POST /v1/admin/ingest multipart upload."""

    title: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Full title of the book or manuscript.",
    )
    author: str | None = Field(
        default=None,
        max_length=500,
        description="Author name. Leave null for anonymous texts.",
    )
    tradition: Literal["vedic", "western", "chinese", "hellenistic", "tamil", "arabic", "tibetan"] = Field(
        ...,
        description="Astrology tradition. Determines Pinecone namespace.",
    )
    language: str = Field(
        default="en",
        pattern=r"^[a-z]{2}$",
        description="ISO 639-1 two-letter language code.",
    )
    publication_year: int | None = Field(
        default=None,
        ge=-5000,
        le=2030,
        description="Year of composition. Negative for BCE. Null if unknown.",
    )
    source_type: Literal["book", "manuscript", "article", "commentary"] = Field(
        default="book",
    )
    description: str | None = Field(
        default=None,
        max_length=2000,
    )
    tags: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="Admin-assigned classification tags.",
    )
```

### 14.2 Response Models

```python
# packages/akre-core/src/akre_core/models/responses.py

from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Literal
from datetime import datetime


class SourceChunk(BaseModel):
    """A retrieved source chunk included in query response."""

    chunk_id: str = Field(description="UUID of the chunk.")
    book_title: str = Field(description="Title of the source book.")
    author: str = Field(description="Author of the source book.")
    tradition: str = Field(description="Astrology tradition of the source.")
    section_title: str | None = Field(default=None, description="Chapter or section title.")
    page_number: int | None = Field(default=None, description="Source page number.")
    text_preview: str = Field(description="First ~300 characters of the chunk text.")
    relevance_score: float = Field(
        ge=0.0, le=1.0,
        description="Sigmoid-normalised reranker score.",
    )


class QueryResponse(BaseModel):
    """POST /v1/query response body."""

    query_id: str = Field(description="UUID for this query. Use for debugging and audit.")
    answer: str = Field(description="Generated answer. Fixed fallback phrase if confidence=not_found.")
    sources: list[SourceChunk] = Field(
        default_factory=list,
        description="Source chunks used in answer generation. Empty for fallback responses.",
    )
    confidence: Literal["high", "medium", "low", "not_found"] = Field(
        description="Confidence level based on reranker score.",
    )
    fallback: bool = Field(
        description="True when answer not found in knowledge base. LLM was not called.",
    )
    sources_count: int = Field(description="Number of source chunks returned.")
    latency_ms: int = Field(description="Total wall-clock latency in milliseconds.")
    citation_warning: bool = Field(
        default=False,
        description="True if LLM cited a book not present in retrieved context (phantom citation).",
    )


class ImageQueryResponse(QueryResponse):
    """POST /v1/query/image response body. Extends QueryResponse."""

    extracted_text: str = Field(
        description="Raw OCR-extracted text from the uploaded image.",
    )
    cleaned_text: str = Field(
        description="OCR text after cleaning and spell correction.",
    )
    ocr_confidence: float = Field(
        ge=0.0, le=1.0,
        description="Average OCR confidence across all text blocks.",
    )
    low_ocr_quality: bool = Field(
        description="True if average OCR confidence below 0.50 threshold.",
    )
    text_hint_used: bool = Field(
        description="True if text_hint was provided and appended to OCR text.",
    )
    ocr_latency_ms: int = Field(
        description="Time taken for complete OCR pipeline (preprocessing + OCR + postprocessing).",
    )


class IngestionJobResponse(BaseModel):
    """Response for POST /v1/admin/ingest and GET /v1/admin/jobs/{job_id}."""

    job_id: str
    book_id: str
    status: Literal["pending", "running", "completed", "failed", "cancelled"]
    stage: Literal["upload", "extraction", "cleaning", "chunking", "embedding", "indexing", "completed"] | None
    progress_percentage: float = Field(ge=0.0, le=100.0)
    pages_total: int | None
    pages_processed: int
    chunks_created: int
    vectors_upserted: int
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class BookListResponse(BaseModel):
    """Response for GET /v1/admin/books."""

    items: list[BookSummary]
    total: int
    page: int
    pages: int
    page_size: int


class BookSummary(BaseModel):
    """Single book summary in list response."""

    id: str
    title: str
    author: str | None
    tradition: str
    language: str
    page_count: int | None
    chunk_count: int
    ingestion_status: str
    created_at: datetime


class HealthResponse(BaseModel):
    """GET /v1/health response."""
    status: Literal["ok", "degraded", "down"]
    service: str
    version: str


class ReadinessResponse(HealthResponse):
    """GET /v1/health/ready response."""
    checks: dict[str, Literal["ok", "error"]] = Field(
        description="Per-dependency health: {'pinecone': 'ok', 'redis': 'ok', 'postgres': 'ok'}",
    )
```

### 14.3 Internal Pipeline Models

```python
# packages/akre-core/src/akre_core/models/pipeline.py

from pydantic import BaseModel, Field
from uuid import UUID


class ChunkText(BaseModel):
    """Intermediate model produced by the Chunker. Not persisted directly."""

    text: str = Field(description="Full chunk text (≤512 tokens).")
    chapter: str | None = Field(default=None)
    chapter_index: int | None = Field(default=None)
    page_number: int | None = Field(default=None)
    chunk_index: int = Field(description="Sequential index within the book.")
    token_count: int = Field(description="Measured by tiktoken cl100k_base.")
    has_table: bool = Field(default=False)
    has_verse: bool = Field(default=False)


class EmbeddedChunk(BaseModel):
    """ChunkText with vector attached. Passed to Pinecone upsert."""

    chunk: ChunkText
    vector: list[float] = Field(description="L2-normalised 1024-dim embedding.")
    chunk_id: UUID = Field(description="Pre-assigned UUID. Also used as Pinecone vector ID.")


class ScoredChunk(BaseModel):
    """A retrieved chunk with both ANN and reranker scores."""

    chunk_id: str
    book_id: str
    book_title: str
    author: str
    tradition: str
    section_title: str | None = None
    page_number: int | None = None
    chunk_index: int
    text: str = Field(description="Full chunk text fetched from S3 or chunk_metadata.text_preview.")
    vector_score: float = Field(description="Raw cosine similarity from Pinecone.")
    rerank_score: float | None = Field(
        default=None,
        description="Sigmoid-normalised cross-encoder score. Set after reranking.",
    )


class OCRResult(BaseModel):
    """Output of akre_ocr.engine.OCREngine.extract()."""

    text: str = Field(description="Full assembled OCR text in reading order.")
    blocks: list[OCRTextBlock]
    avg_confidence: float = Field(ge=0.0, le=1.0)
    low_quality: bool = Field(description="True if avg_confidence < 0.50.")
    discarded_blocks: int = Field(description="Blocks below 0.30 confidence threshold.")
    preprocessing_latency_ms: int
    ocr_latency_ms: int
    postprocessing_latency_ms: int


class OCRTextBlock(BaseModel):
    """Individual text block from PaddleOCR."""

    text: str
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: list[list[int]] = Field(
        description="Bounding box: [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]",
    )
    row_group: int = Field(description="Cluster group index for reading order assembly.")
```

---

## 15. Data Relationships

### 15.1 Complete Relationship Map

```
books (1) ──────────────────────── (N) ingestion_jobs
  │                                         │
  │  ON DELETE CASCADE                      │  ON DELETE SET NULL
  │                                         ▼
  │                                   (tracks pipeline
  │                                    state for book)
  │
  └──────────────────────────────── (N) chunk_metadata
                                            │
                                            │  chunk_id referenced as
                                            │  Pinecone vector ID (string)
                                            ▼
                                      Pinecone Index
                                      (vedic / western /
                                       chinese namespaces)
                                            │
                                            │  Pinecone returns chunk_ids
                                            │  → SQL JOIN on chunk_metadata
                                            ▼
                                       query_logs
                                     (sources_used JSONB
                                      contains chunk_id refs)

api_keys ──── (authenticates) ──→  query_logs.api_key_id
api_keys ──── (authenticates) ──→  image_query_logs (via query_id)

image_query_logs ──── (links to) ──→  query_logs.query_id (nullable)
```

### 15.2 Relationship Constraints and Cascade Behaviour

| Relationship | Constraint | On Parent Delete |
|-------------|-----------|-----------------|
| `books` → `ingestion_jobs` | FK with CASCADE | All ingestion jobs deleted |
| `books` → `chunk_metadata` | FK with CASCADE | All chunks deleted |
| `chunk_metadata` → `ingestion_jobs` | FK with SET NULL | Job reference nulled |
| `image_query_logs` → `query_logs` | No FK (loose coupling) | No action |
| `query_logs` → `api_keys` | No FK (preserve analytics) | No action |

**Why `query_logs` has no FK to `api_keys`:** Query logs are analytics data. When an API key is revoked, its historical query logs should be preserved. Using a FK with SET NULL would lose the key association. Instead, the `api_key_id` is a plain UUID column with an index but no FK constraint.

### 15.3 Book Deletion Cascade

```python
# When an admin deletes a book, the following cascade occurs:

# 1. books.is_deleted = True (soft delete — immediate, synchronous)
# 2. Celery task: delete_book_vectors.delay(book_id, namespace)
#    → Pinecone: index.delete(filter={"book_id": {"$eq": book_id}}, namespace=ns)
#    → Repeat for all namespaces
# 3. Celery task: delete_book_s3_data.delay(book_id)
#    → S3: delete all objects under books/{book_id}/
# 4. Hard delete from PostgreSQL (scheduled 30 days after soft delete):
#    → chunk_metadata CASCADE DELETE
#    → ingestion_jobs CASCADE DELETE
#    → books DELETE
```

---

## 16. Indexing Strategy

### 16.1 PostgreSQL Index Design

```sql
-- books table indexes
CREATE INDEX ix_books_tradition        ON books (tradition);
CREATE INDEX ix_books_ingestion_status ON books (ingestion_status);
CREATE INDEX ix_books_language         ON books (language);
CREATE INDEX ix_books_is_deleted       ON books (is_deleted);
CREATE INDEX ix_books_created_at       ON books (created_at DESC);
CREATE INDEX ix_books_tradition_status ON books (tradition, ingestion_status);

-- ingestion_jobs table indexes
CREATE INDEX ix_ingestion_jobs_book_id    ON ingestion_jobs (book_id);
CREATE INDEX ix_ingestion_jobs_status     ON ingestion_jobs (status);
CREATE INDEX ix_ingestion_jobs_celery_id  ON ingestion_jobs (celery_task_id);
CREATE INDEX ix_ingestion_jobs_created_at ON ingestion_jobs (created_at DESC);
CREATE INDEX ix_ingestion_jobs_book_time  ON ingestion_jobs (book_id, created_at DESC);

-- chunk_metadata table indexes (most critical for performance)
CREATE INDEX ix_chunk_book_id     ON chunk_metadata (book_id);
CREATE INDEX ix_chunk_job_id      ON chunk_metadata (job_id);
CREATE INDEX ix_chunk_is_indexed  ON chunk_metadata (is_indexed);
CREATE INDEX ix_chunk_embed_id    ON chunk_metadata (embedding_vector_id);
CREATE INDEX ix_chunk_book_index  ON chunk_metadata (book_id, chunk_index);

-- GIN indexes for array columns (for PostgreSQL-side filtering)
CREATE INDEX ix_chunk_planets ON chunk_metadata USING GIN (planets_mentioned);
CREATE INDEX ix_chunk_topics  ON chunk_metadata USING GIN (astrology_topics);

-- query_logs table indexes
CREATE INDEX ix_query_created_at    ON query_logs (created_at DESC);
CREATE INDEX ix_query_api_key       ON query_logs (api_key_id);
CREATE INDEX ix_query_confidence    ON query_logs (confidence_level);
CREATE INDEX ix_query_is_fallback   ON query_logs (is_fallback);
CREATE INDEX ix_query_hash          ON query_logs (query_text_hash);
CREATE INDEX ix_query_key_time      ON query_logs (api_key_id, created_at DESC);

-- api_keys table indexes
CREATE UNIQUE INDEX uq_api_key_hash ON api_keys (key_hash);
CREATE INDEX ix_api_key_is_active   ON api_keys (is_active);
CREATE INDEX ix_api_key_scope       ON api_keys (scope);

-- system_metrics table indexes
CREATE INDEX ix_metrics_name      ON system_metrics (metric_name);
CREATE INDEX ix_metrics_name_time ON system_metrics (metric_name, recorded_at DESC);
```

### 16.2 Performance Considerations

**`chunk_metadata` table is the hottest table** at scale (up to 2M rows). Indexes on this table must be carefully managed:

| Query Pattern | Index Used | Expected Latency |
|--------------|-----------|-----------------|
| Look up chunks by Pinecone IDs | `ix_chunk_embed_id` | < 10ms for 20 lookups |
| Count chunks for a book | `ix_chunk_book_id` | < 5ms |
| Find un-indexed chunks (recovery) | `ix_chunk_is_indexed` | < 50ms for full table |
| Sequential chunk fetch for re-embed | `ix_chunk_book_index` | < 20ms |

**Partial index optimisation for `is_indexed=false`:**

```sql
-- Only a small fraction of chunks are unindexed (during/after failed ingestion)
-- A partial index reduces index size by ~99%
CREATE INDEX ix_chunk_not_indexed
    ON chunk_metadata (book_id, chunk_index)
    WHERE is_indexed = false;
```

**`query_logs` table grows unboundedly** — partition by month for tables > 100M rows:

```sql
-- Enable monthly range partitioning (PostgreSQL 12+)
CREATE TABLE query_logs (
    query_id     UUID         NOT NULL,
    created_at   TIMESTAMPTZ  NOT NULL,
    -- ... other columns
) PARTITION BY RANGE (created_at);

CREATE TABLE query_logs_2026_03 PARTITION OF query_logs
    FOR VALUES FROM ('2026-03-01') TO ('2026-04-01');
```

---

## 17. Data Retention Strategy

### 17.1 Retention Policy Table

| Data Type | Storage | Retention | Reason |
|-----------|---------|-----------|--------|
| Books (metadata) | PostgreSQL | Indefinite (soft delete) | Audit trail |
| Chunk metadata | PostgreSQL | As long as book exists | Source of truth |
| Ingestion job logs | PostgreSQL | Indefinite | Operations history |
| Query logs | PostgreSQL | 90 days | Analytics window; GDPR compliance |
| Image query logs | PostgreSQL | 90 days | Same as query logs |
| System metrics | PostgreSQL | 365 days | SLA reporting (1 year) |
| API keys (revoked) | PostgreSQL | Indefinite (is_active=false) | Security audit |
| Book original files | S3 | Indefinite | Re-ingestion source |
| Book page images | S3 | 7 days after ingestion | OCR scratch space |
| Chunk text files | S3 | Indefinite | Re-embedding source |
| Query images | S3 | 30 days | Debugging; privacy |
| Embedding cache | Redis | 3600s TTL | Cache freshness |
| Rate limit counters | Redis | 120s TTL | Auto-cleanup |

### 17.2 Implementing Retention

```python
# Scheduled Celery task running daily
# services/ingestion-service/src/ingestion_service/tasks/maintenance.py

@celery_app.task(name="maintenance.purge_old_logs")
def purge_old_logs() -> dict:
    """
    Delete query_logs and image_query_logs older than RETENTION_DAYS.
    Runs daily at 02:00 UTC.
    """
    session = _get_sync_session()
    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=QUERY_LOG_RETENTION_DAYS)

    deleted_query_logs = session.execute(
        delete(QueryLogORM).where(QueryLogORM.created_at < cutoff)
    ).rowcount

    deleted_image_logs = session.execute(
        delete(ImageQueryLogORM).where(ImageQueryLogORM.created_at < cutoff)
    ).rowcount

    session.commit()

    # Hard-delete soft-deleted books older than 30 days
    book_cutoff = datetime.now(tz=timezone.utc) - timedelta(days=30)
    deleted_books = session.execute(
        delete(BookORM)
        .where(BookORM.is_deleted == True)
        .where(BookORM.updated_at < book_cutoff)
    ).rowcount
    session.commit()

    return {
        "deleted_query_logs":  deleted_query_logs,
        "deleted_image_logs":  deleted_image_logs,
        "deleted_books":       deleted_books,
    }
```

---

## 18. Migration Strategy

### 18.1 Alembic Configuration

```python
# alembic.ini (relative to services/ingestion-service)
[alembic]
script_location  = src/ingestion_service/db/migrations
file_template    = %%(year)d%%(month)02d%%(day)02d_%%(hour)02d%%(minute)02d_%%(rev)s_%%(slug)s
prepend_sys_path = .
timezone         = UTC

[loggers]
keys = root,sqlalchemy,alembic

# env.py — using async SQLAlchemy
from alembic import context
from sqlalchemy.ext.asyncio import async_engine_from_config

def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        context.config.get_section(context.config.config_ini_section),
        prefix="sqlalchemy.",
        future=True,
    )
    # ... standard async migration runner
```

### 18.2 Versioning Strategy

```
migrations/
  versions/
    20260301_0900_001_abc123_create_enum_types.py
    20260301_0901_002_def456_create_books_table.py
    20260301_0902_003_ghi789_create_ingestion_jobs_table.py
    20260301_0903_004_jkl012_create_chunk_metadata_table.py
    20260301_0904_005_mno345_create_query_logs_table.py
    20260301_0905_006_pqr678_create_image_query_logs_table.py
    20260301_0906_007_stu901_create_api_keys_table.py
    20260301_0907_008_vwx234_create_system_metrics_table.py
    20260301_0908_009_yza567_create_all_indexes.py
```

**File naming:** `{YYYYMMDD}_{HHMM}_{sequence}_{revision_hash}_{slug}.py`

### 18.3 Migration Rules

```python
# MUST follow in every migration:

# 1. Always include both upgrade() and downgrade() functions
# 2. downgrade() must exactly reverse upgrade() — test both paths in CI
# 3. Never alter a column that has data without a backfill strategy
# 4. Use explicit type creation for PostgreSQL ENUM types (not SQLAlchemy auto-create)
# 5. Never rename columns in production — add new column, backfill, drop old column
# 6. Column additions must be nullable OR have a server_default
# 7. Large table migrations use batch operations with LIMIT to avoid table locks:

# Example: Adding a non-nullable column to chunk_metadata (2M rows)
def upgrade() -> None:
    # Step 1: Add nullable first
    op.add_column("chunk_metadata", sa.Column("language", sa.String(10), nullable=True))
    # Step 2: Backfill in batches (done in application code, not migration)
    # Step 3: Add NOT NULL constraint after backfill
    op.alter_column("chunk_metadata", "language", nullable=False, server_default="en")
```

### 18.4 Migration CI/CD Pipeline

```bash
# Run in GitHub Actions on every PR that touches db/models/

# 1. Apply migrations to fresh test DB
alembic upgrade head

# 2. Run downgrade test
alembic downgrade base

# 3. Run upgrade again (verify idempotency)
alembic upgrade head

# 4. Check for un-tracked model changes (fails if models diverge from migrations)
alembic check

# 5. Run all integration tests against migrated schema
pytest tests/integration/ -v
```

---

## 19. Data Consistency Strategy

### 19.1 PostgreSQL → Pinecone Consistency

The two databases can diverge. The consistency strategy handles this with a clear ownership model:

**PostgreSQL is the source of truth.** Pinecone is a derived index. If they diverge, PostgreSQL wins.

**Consistency mechanisms:**

```python
# Pattern 1: Write PostgreSQL BEFORE Pinecone
# During ingestion, chunk_metadata is written and committed BEFORE upsert to Pinecone.
# If Pinecone upsert fails, chunk is marked is_indexed=False and can be retried.

# Pattern 2: Reconciliation query
# Periodically check for chunks where is_indexed=False:

async def reconcile_unindexed_chunks(session: AsyncSession) -> int:
    """Find chunks not in Pinecone and re-embed + re-upsert them."""
    unindexed = await session.execute(
        select(ChunkMetadataORM)
        .where(ChunkMetadataORM.is_indexed == False)
        .where(ChunkMetadataORM.created_at < func.now() - timedelta(hours=1))
        .limit(1000)
    )
    # Re-embed and upsert each chunk to Pinecone
    # ...
    return upserted_count

# Pattern 3: Book deletion consistency
# When book.is_deleted = True:
# 1. Synchronously: set is_deleted=True in PostgreSQL
# 2. Asynchronously (Celery): delete vectors from Pinecone by book_id filter
# 3. Confirm: after Pinecone deletion, log confirmation
# 4. S3 cleanup: separate Celery task for S3 object deletion

# Pattern 4: Vector namespace integrity
# After ingestion completes, verify vector count in Pinecone matches chunks_created:
async def verify_ingestion_integrity(job: IngestionJobORM) -> bool:
    pinecone_count = index.describe_index_stats()["namespaces"][tradition]["vector_count"]
    pg_count = await count_indexed_chunks(job.book_id)
    if abs(pinecone_count_delta - pg_count) > 10:  # Allow small discrepancy
        logger.warning("ingestion.integrity_mismatch", job_id=str(job.job_id), ...)
        return False
    return True
```

### 19.2 Handling Partial Ingestion Failures

```
FAILED INGESTION RECOVERY
══════════════════════════

Scenario: Ingestion fails at EMBEDDING stage after 500/1000 chunks processed.

State:
  - PostgreSQL: chunk_metadata has 500 rows with is_indexed=False
  - Pinecone: 0 vectors (embedding stage failed before any upserts)
  - ingestion_jobs: status=FAILED, stage=EMBEDDING, chunks_created=500

Recovery (triggered by POST /v1/admin/books/{book_id}/reingest):
  1. Create new IngestionJob record (new job_id)
  2. Set old job status to CANCELLED
  3. Delete existing chunk_metadata rows for this book (fresh start)
  4. Queue new Celery task from scratch
  5. New task re-processes from extraction stage
```

---

## 20. Observability Data

### 20.1 Metrics Emitted to PostgreSQL

The `system_metrics` table receives structured data points for SQL-queryable trend analysis:

```python
# packages/akre-common/src/akre_common/metrics.py

RECORDED_METRICS = {
    # Ingestion metrics (recorded after each job completion)
    "ingestion.duration_seconds":    "Total wall-clock time for a book ingestion run.",
    "ingestion.pages_per_second":    "Average pages processed per second.",
    "ingestion.chunks_created":      "Total chunks created per ingestion run.",
    "ingestion.ocr_error_rate":      "Fraction of pages with OCR quality < 0.50.",

    # Query metrics (aggregated every 5 minutes by background task)
    "query.p50_latency_ms":          "50th percentile query latency.",
    "query.p95_latency_ms":          "95th percentile query latency.",
    "query.p99_latency_ms":          "99th percentile query latency.",
    "query.fallback_rate":           "Fraction of queries returning not_found.",
    "query.embedding_cache_hit_rate":"Fraction of queries using cached embedding.",
    "query.count":                   "Total queries in aggregation window.",

    # Retrieval quality metrics (recorded per query for sampling)
    "retrieval.top_reranker_score":  "Sigmoid-normalised top reranker score per query.",
    "retrieval.candidates_retrieved":"ANN candidates before reranking.",

    # LLM cost metrics (recorded per generation call)
    "llm.prompt_tokens":             "Input tokens per generation call.",
    "llm.completion_tokens":         "Output tokens per generation call.",
    "llm.total_cost_usd":            "Estimated cost per generation call.",
}
```

### 20.2 Dashboard Queries

```sql
-- Query success rate over the last 24 hours
SELECT
    DATE_TRUNC('hour', created_at)   AS hour,
    COUNT(*)                         AS total_queries,
    COUNT(*) FILTER (WHERE NOT is_fallback) AS successful_queries,
    ROUND(100.0 * COUNT(*) FILTER (WHERE NOT is_fallback) / COUNT(*), 2) AS success_rate_pct,
    PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY total_latency_ms) AS p95_latency_ms
FROM query_logs
WHERE created_at > NOW() - INTERVAL '24 hours'
GROUP BY 1
ORDER BY 1;

-- Average ingestion duration by tradition
SELECT
    b.tradition,
    AVG(EXTRACT(EPOCH FROM (j.finished_at - j.started_at))) AS avg_duration_seconds,
    AVG(b.chunk_count)                                      AS avg_chunks,
    COUNT(*)                                                AS jobs_completed
FROM ingestion_jobs j
JOIN books b ON j.book_id = b.id
WHERE j.status = 'completed'
  AND j.finished_at > NOW() - INTERVAL '30 days'
GROUP BY b.tradition;

-- Top fallback query patterns (corpus coverage gaps)
SELECT
    query_text,
    COUNT(*) AS fallback_count,
    MAX(created_at) AS last_seen
FROM query_logs
WHERE is_fallback = true
  AND created_at > NOW() - INTERVAL '7 days'
GROUP BY query_text
ORDER BY fallback_count DESC
LIMIT 20;
```

---

## 21. Future Schema Extensions

### 21.1 Multi-Language Support

```python
# Future: Add translated_content to chunk_metadata
# Requires: separate Pinecone namespaces per language + tradition combination

# Namespace naming: "{tradition}_{language}"
# "vedic_en", "vedic_sa", "vedic_hi", "western_en", "western_de"

# New column in chunk_metadata:
translated_chunks = Column(
    JSONB,
    nullable=True,
    comment="""
        Translations of this chunk. Schema:
        {"hi": {"text": "...", "embedding_id": "..."}, "sa": {"text": "...", "embedding_id": "..."}}
    """,
)
```

### 21.2 Knowledge Graph Relationships

```python
# Future: concept_relationships table for entity graph
class ConceptRelationshipORM(Base):
    __tablename__ = "concept_relationships"

    relationship_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_concept  = Column(String(100), nullable=False)   # "Saturn"
    relationship    = Column(String(50),  nullable=False)   # "RULES", "SIGNIFIES", "NATURAL_KARAKA_OF"
    target_concept  = Column(String(100), nullable=False)   # "Capricorn"
    tradition       = Column(String(20),  nullable=False)
    source_chunk_id = Column(UUID(as_uuid=True), ForeignKey("chunk_metadata.chunk_id"))
    confidence      = Column(Float, nullable=False, default=1.0)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())

# This enables graph traversal for query expansion:
# "What does Saturn mean for marriage?"
# → Graph expansion: Saturn → NATURAL_KARAKA_OF → "delays"
#                    Saturn → RULES → "Capricorn"
#                    "7th house" → SIGNIFIES → "marriage"
# → Expanded query includes these related concepts
```

### 21.3 User Accounts and Personalisation

```python
# Future: user accounts for personalised experience
class UserORM(Base):
    __tablename__ = "users"

    user_id      = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email        = Column(String(500), nullable=False, unique=True)
    tradition_preference = Column(SAEnum(Tradition), nullable=True)
    saved_queries        = Column(JSONB, default=list)
    created_at           = Column(DateTime(timezone=True), server_default=func.now())

# Link query_logs to users (currently uses api_key_id only)
# query_logs.user_id FK → users.user_id
```

### 21.4 Expert Annotation Layer

```python
# Future: Allow astrology experts to annotate chunk quality
class ChunkAnnotationORM(Base):
    __tablename__ = "chunk_annotations"

    annotation_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    chunk_id      = Column(UUID(as_uuid=True), ForeignKey("chunk_metadata.chunk_id"))
    annotator_id  = Column(String(200), nullable=False)    # Expert identifier
    annotation_type = Column(String(50), nullable=False)   # "quality", "topic", "correction"
    annotation_value = Column(JSONB, nullable=False)       # Flexible annotation payload
    is_verified   = Column(Boolean, default=False)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())

    # Annotations feed into:
    # 1. Retrieval quality scoring (high-quality chunks get boosted rank)
    # 2. Fine-tuning dataset construction (for embedding/reranker improvement)
    # 3. Eval dataset labelling (expert-verified relevant chunks)
```

### 21.5 A/B Testing Infrastructure

```python
# Future: Support A/B testing of retrieval strategies
class ExperimentORM(Base):
    __tablename__ = "experiments"

    experiment_id   = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name            = Column(String(200), nullable=False)        # "reranker_threshold_test"
    variant         = Column(String(50), nullable=False)         # "control" | "treatment"
    config_override = Column(JSONB, nullable=False)              # {"rerank_fallback_threshold": 0.35}
    is_active       = Column(Boolean, default=False)
    traffic_pct     = Column(Float, nullable=False, default=0.0) # 0.0-1.0 fraction of traffic

# query_logs.experiment_variant records which experiment variant served each query
# Enables statistical comparison of retrieval metrics across variants
```

---

## Appendix A: SQLAlchemy Base Configuration

```python
# packages/akre-storage/src/akre_storage/postgres.py

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
    pass


def create_async_session_factory(dsn: str) -> async_sessionmaker[AsyncSession]:
    """
    Create async session factory for FastAPI dependency injection.
    Use NullPool only for Celery workers (separate processes).
    """
    engine = create_async_engine(
        dsn,
        pool_size=10,
        max_overflow=20,
        pool_timeout=30,
        pool_recycle=1800,
        echo=False,
    )
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


def create_sync_engine_for_celery(dsn: str):
    """NullPool engine for Celery worker tasks."""
    from sqlalchemy import create_engine
    sync_dsn = dsn.replace("postgresql+asyncpg://", "postgresql+psycopg2://")
    return create_engine(sync_dsn, poolclass=NullPool)
```

## Appendix B: Complete Migration Command Reference

```bash
# Create a new migration
alembic revision --autogenerate -m "add_user_accounts_table"

# Apply all pending migrations
alembic upgrade head

# Rollback one migration
alembic downgrade -1

# Rollback to specific revision
alembic downgrade 001_abc123

# Show current migration state
alembic current

# Show migration history
alembic history --verbose

# Check for model/migration drift (CI)
alembic check

# Generate SQL without executing (dry run)
alembic upgrade head --sql > migration_preview.sql
```

---

*End of Data_Model.md*

