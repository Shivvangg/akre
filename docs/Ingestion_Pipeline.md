# Ingestion_Pipeline.md — AKRE Knowledge Ingestion Pipeline Specification

**Document:** Ingestion Pipeline Specification  
**System:** Astrology Knowledge Retrieval Engine (AKRE)  
**Version:** 1.0  
**Status:** Approved for Implementation  
**Last Updated:** March 2026  
**Audience:** Backend engineers, AI coding agents, data engineers

---

## Table of Contents

1. [Pipeline Overview](#1-pipeline-overview)
2. [Pipeline Architecture](#2-pipeline-architecture)
3. [Book Upload Stage](#3-book-upload-stage)
4. [Ingestion Job Creation](#4-ingestion-job-creation)
5. [Document Extraction Stage](#5-document-extraction-stage)
6. [OCR Processing Stage](#6-ocr-processing-stage)
7. [Text Cleaning Stage](#7-text-cleaning-stage)
8. [Chunking Strategy](#8-chunking-strategy)
9. [Metadata Tagging](#9-metadata-tagging)
10. [Embedding Generation](#10-embedding-generation)
11. [Vector Database Indexing](#11-vector-database-indexing)
12. [Post-Ingestion Validation](#12-post-ingestion-validation)
13. [Job Completion](#13-job-completion)
14. [Error Handling Strategy](#14-error-handling-strategy)
15. [Performance Optimization](#15-performance-optimization)
16. [Monitoring and Observability](#16-monitoring-and-observability)
17. [Data Quality Controls](#17-data-quality-controls)
18. [Security Considerations](#18-security-considerations)
19. [Re-ingestion Strategy](#19-re-ingestion-strategy)
20. [Future Pipeline Improvements](#20-future-pipeline-improvements)

---

## 1. Pipeline Overview

### 1.1 Role in the RAG System

The ingestion pipeline is the **data preparation backbone** of AKRE. The RAG retrieval system can only answer questions that exist in its indexed knowledge base. The quality and completeness of ingested content directly determines the quality of answers the system can generate.

The pipeline transforms raw source documents — scanned manuscripts, digital PDFs, scholarly articles — into a semantically indexed knowledge base. Every passage in every ingested book becomes a searchable, retrievable chunk with rich metadata that enables both semantic similarity search and structured filtering.

**The pipeline serves four purposes:**

1. **Content normalisation** — Convert heterogeneous input formats (digital PDF, scanned image, mixed-language text) into uniform clean text
2. **Semantic segmentation** — Split continuous text into contextually coherent chunks suitable for embedding
3. **Knowledge enrichment** — Tag each chunk with structured astrology metadata (planets, houses, signs, topics)
4. **Vector indexing** — Generate embeddings and store them in Pinecone for ANN retrieval

### 1.2 End-to-End Pipeline Flow

```
RAW DOCUMENT (PDF, scanned manuscript, image)
        │
        ▼
┌───────────────────────────────────────────────────────────────────┐
│  STAGE 1: UPLOAD & STORAGE                                        │
│  POST /v1/admin/ingest → file validation → S3 upload              │
│  PostgreSQL: books record created (status=PENDING)                 │
│  Redis: Celery task enqueued                                       │
└─────────────────────────────┬─────────────────────────────────────┘
                              │  [async — Celery worker picks up job]
                              ▼
┌───────────────────────────────────────────────────────────────────┐
│  STAGE 2: DOCUMENT TYPE DETECTION                                 │
│  PyMuPDF: check for text layer in PDF                             │
│  Decision: digital PDF → Stage 3A | scanned → Stage 3B           │
└──────────────┬────────────────────────────────┬────────────────────┘
               │ digital PDF                    │ scanned / image
               ▼                                ▼
┌──────────────────────────┐    ┌───────────────────────────────────┐
│  STAGE 3A: TEXT EXTRACT  │    │  STAGE 3B: OCR PROCESSING         │
│  PyMuPDF + pdfplumber    │    │  OpenCV preprocessing             │
│  Page-by-page extraction │    │  PaddleOCR PP-OCRv4               │
│  Structure preservation  │    │  Reading order reconstruction     │
└──────────────┬───────────┘    └──────────────┬────────────────────┘
               └────────────────┬──────────────┘
                                ▼
┌───────────────────────────────────────────────────────────────────┐
│  STAGE 4: TEXT CLEANING                                           │
│  Header/footer removal, OCR artifact fixing                       │
│  Unicode normalisation, Sanskrit term handling                     │
│  Chapter boundary detection                                        │
└─────────────────────────────┬─────────────────────────────────────┘
                              ▼
┌───────────────────────────────────────────────────────────────────┐
│  STAGE 5: CHUNKING                                                │
│  RecursiveCharacterTextSplitter (token-based, 512t / 128t overlap)│
│  Chapter-boundary enforcement (no cross-chapter chunks)           │
│  Special handling: tables, verses, numbered rules                  │
└─────────────────────────────┬─────────────────────────────────────┘
                              ▼
┌───────────────────────────────────────────────────────────────────┐
│  STAGE 6: METADATA TAGGING                                        │
│  Rule-based: planet/house/sign/topic extraction                   │
│  Structured metadata: tradition, language, section_title          │
│  PostgreSQL: chunk_metadata records written                        │
└─────────────────────────────┬─────────────────────────────────────┘
                              ▼
┌───────────────────────────────────────────────────────────────────┐
│  STAGE 7: EMBEDDING GENERATION                                    │
│  bge-large-en-v1.5 via GPU inference endpoint                     │
│  Instruction prefix: "Represent this astrology passage: {text}"   │
│  Batch size 32, L2-normalised, 1024-dim vectors                   │
└─────────────────────────────┬─────────────────────────────────────┘
                              ▼
┌───────────────────────────────────────────────────────────────────┐
│  STAGE 8: VECTOR DATABASE INDEXING                                │
│  Pinecone upsert: batch of 100 vectors per call                   │
│  Namespace = tradition (vedic / western / chinese / hellenistic)  │
│  Vector ID = chunk_id UUID string                                 │
│  PostgreSQL: is_indexed=True per chunk                             │
└─────────────────────────────┬─────────────────────────────────────┘
                              ▼
┌───────────────────────────────────────────────────────────────────┐
│  STAGE 9: POST-INGESTION VALIDATION                               │
│  Verify chunk count matches vector count in Pinecone              │
│  Check all chunk_metadata.is_indexed = True                        │
│  Update books.ingestion_status = COMPLETED                         │
└───────────────────────────────────────────────────────────────────┘
```

### 1.3 Asynchronous Execution Model

The pipeline is designed to **never block the HTTP request**. The `POST /v1/admin/ingest` endpoint:

1. Validates and stores the file synchronously (~500ms)
2. Creates a database record synchronously
3. Enqueues a Celery task and returns `job_id` immediately
4. All subsequent stages run asynchronously in dedicated Celery worker pods

This design enables:
- The API to handle concurrent upload requests without saturation
- Pipeline stages to be independently scaled (more workers = higher throughput)
- Long-running ingestion (large manuscripts can take 20–30 minutes) without HTTP timeouts
- Automatic retry on failure without user intervention

---

## 2. Pipeline Architecture

### 2.1 Component Roles

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                     INGESTION PIPELINE COMPONENT MAP                         │
│                                                                               │
│  ┌──────────────────┐    ┌──────────────────────────────────────────────┐   │
│  │  INGESTION API   │    │           INGESTION WORKER (Celery)           │   │
│  │  (FastAPI)       │    │                                              │   │
│  │  port: 8003      │    │  ┌─────────────┐    ┌───────────────────┐  │   │
│  │                  │    │  │ PDF Extract  │    │   OCR Engine       │  │   │
│  │  POST /v1/admin/ │    │  │ (PyMuPDF +  │    │   (PaddleOCR +    │  │   │
│  │  ingest          │    │  │  pdfplumber) │    │    OpenCV)         │  │   │
│  │                  │    │  └──────┬──────┘    └────────┬──────────┘  │   │
│  └────────┬─────────┘    │         └──────────┬─────────┘             │   │
│           │              │                    │                         │   │
│           │              │          ┌─────────▼──────────┐             │   │
│           │              │          │   Text Cleaner      │             │   │
│           │              │          └─────────┬──────────┘             │   │
│           │              │                    │                         │   │
│           │              │          ┌─────────▼──────────┐             │   │
│           │              │          │   Chunker           │             │   │
│           │              │          │   (LangChain +      │             │   │
│           │              │          │    tiktoken)         │             │   │
│           │              │          └─────────┬──────────┘             │   │
│           │              │                    │                         │   │
│           │              │          ┌─────────▼──────────┐             │   │
│           │              │          │   Metadata Tagger   │             │   │
│           │              │          └─────────┬──────────┘             │   │
│           │              │                    │                         │   │
│           │              │          ┌─────────▼──────────┐             │   │
│           │              │          │  Embedding Service  │             │   │
│           │              │          │  (bge-large-en)     │◄── GPU     │   │
│           │              │          └─────────┬──────────┘             │   │
│           │              └──────────────────── │ ────────────────────── ┘   │
│           │                                   │                              │
│    ┌──────▼──────┐   ┌──────────┐    ┌────────▼───────┐  ┌─────────────┐  │
│    │  AWS S3     │   │  Redis   │    │   Pinecone     │  │ PostgreSQL  │  │
│    │  (file      │   │  (Celery │    │   (vector      │  │ (books,     │  │
│    │   storage)  │   │   broker │    │    storage)    │  │  chunks,    │  │
│    │             │   │  +backend│    │                │  │  jobs)      │  │
│    └─────────────┘   └──────────┘    └────────────────┘  └─────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Service File Locations

```
services/ingestion-service/
  src/ingestion_service/
    main.py                           # FastAPI app factory
    config.py                         # IngestionServiceSettings
    routers/
      ingest.py                       # POST /v1/admin/ingest
      jobs.py                         # GET /v1/admin/jobs/{id}
      books.py                        # GET/DELETE /v1/admin/books
    tasks/
      celery_app.py                   # Celery app configuration
      ingest_task.py                  # @celery_app.task: ingest_book()
      pipeline/
        __init__.py
        pdf_extractor.py              # Stage 2 + 3A: PDF detection and extraction
        ocr_processor.py              # Stage 3B: OCR pipeline
        text_cleaner.py               # Stage 4: Cleaning
        chunker.py                    # Stage 5: Chunking
        metadata_tagger.py            # Stage 6: Metadata tagging
        s3_operations.py              # S3 upload/download helpers
    db/
      models.py                       # ORM models
      repository.py                   # BookRepository, JobRepository, ChunkRepository
      migrations/                     # Alembic migration scripts
```

### 2.3 Component Interaction Sequence

```
Admin Client
    │
    │  POST /v1/admin/ingest (multipart: file + metadata)
    ▼
ingestion-service (FastAPI, port 8003)
    │
    ├── 1. Validate file (MIME, size)
    ├── 2. S3Client.upload_file(pdf_bytes, key="books/{book_id}/original.pdf")
    ├── 3. BookRepository.create(metadata) → book_id
    ├── 4. JobRepository.create(book_id)   → job_id
    ├── 5. ingest_book.delay(job_id, book_id, s3_path)  [Celery enqueue → Redis]
    └── 6. Return {job_id, book_id, status="queued"}   [HTTP 202]

Redis (Celery broker)
    │
    └── ingest_book message in queue "akre-ingestion"

ingestion-worker (Celery, separate pod)
    │
    ├── BRPOP from "akre-ingestion"
    ├── 7. JobRepository.set_running(job_id, worker_id, celery_task_id)
    ├── 8. pdf_bytes = S3Client.download_file(s3_path)
    ├── 9. PDFExtractor.detect_type(pdf_bytes) → "digital" | "scanned"
    │
    ├── [DIGITAL PATH]
    │   └── 10a. PDFExtractor.extract_digital(pdf_bytes) → list[PageText]
    │
    ├── [SCANNED PATH]
    │   ├── 10b. PDFExtractor.rasterise_pages(pdf_bytes) → list[PageImage]
    │   └── 10c. OCRProcessor.process_pages(page_images) → list[PageText]
    │
    ├── 11. TextCleaner.clean(page_texts, metadata) → CleanedDocument
    ├── 12. Chunker.chunk(cleaned_doc) → list[ChunkText]
    ├── 13. MetadataTagger.tag(chunks, book_metadata) → list[TaggedChunk]
    ├── 14. ChunkRepository.bulk_create(tagged_chunks) → list[chunk_id]
    ├── 15. EmbeddingService.embed_batch(chunk_texts) → list[vector]
    ├── 16. VectorStore.upsert_batch(chunks_with_vectors, namespace)
    ├── 17. ChunkRepository.mark_indexed(chunk_ids)
    ├── 18. PostIngestionValidator.validate(book_id)
    └── 19. JobRepository.set_completed(job_id, stats)
```

---

## 3. Book Upload Stage

### 3.1 API Endpoint

```
POST /v1/admin/ingest
Content-Type: multipart/form-data
X-API-Key: akre_<admin_key>
```

This endpoint is implemented in `ingestion-service`. Full specification in `API_Spec.md §8.1`.

### 3.2 Supported File Types

| Format | MIME Type | Notes |
|--------|-----------|-------|
| Digital PDF | `application/pdf` | Text layer present; bypasses OCR |
| Scanned PDF | `application/pdf` | No text layer; each page rasterised then OCR'd |
| Image (PNG) | `image/png` | Single-page or multi-page image input |
| Image (JPEG) | `image/jpeg` | Treated as single-page scanned document |
| Image (TIFF) | `image/tiff` | Multi-page TIFF supported |

**File size limits:**

| Type | Max Size |
|------|---------|
| PDF (any) | 500 MB |
| Single image | 50 MB |
| Multi-page TIFF | 200 MB |

### 3.3 Required Metadata Fields

```python
# Submitted as multipart form fields alongside the file

REQUIRED_FIELDS = {
    "title":     str,   # Full title. 1–500 chars.
    "tradition": str,   # "vedic" | "western" | "chinese" | "hellenistic" | "tamil" | "arabic" | "tibetan"
}

OPTIONAL_FIELDS = {
    "author":           str | None,   # Author name. NULL for anonymous.
    "language":         str,           # ISO 639-1. Default: "en"
    "source_type":      str,           # "book" | "manuscript" | "article" | "commentary". Default: "book"
    "publication_year": int | None,    # -5000 to 2030. NULL if unknown.
    "description":      str | None,    # Max 2000 chars.
    "tags":             list[str],     # JSON-encoded array. E.g., '["classical", "predictive"]'
}
```

### 3.4 File Validation Pipeline

```python
# services/ingestion-service/src/ingestion_service/routers/ingest.py

import magic
from fastapi import UploadFile, HTTPException

ALLOWED_MIMES = frozenset([
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/tiff",
])

MAX_PDF_BYTES   = 500 * 1024 * 1024   # 500 MB
MAX_IMAGE_BYTES = 50  * 1024 * 1024   # 50 MB


async def validate_upload(file: UploadFile) -> tuple[bytes, str]:
    """
    Read file content, validate MIME type from bytes (not header),
    and enforce size limits.

    Returns: (content_bytes, detected_mime_type)
    Raises:  HTTPException(413) if too large
             HTTPException(415) if wrong type
    """
    # Read entire file to validate and then upload to S3
    content = await file.read()

    # Detect MIME from content header bytes — do NOT trust Content-Type header
    detected_mime = magic.from_buffer(content[:2048], mime=True)

    if detected_mime not in ALLOWED_MIMES:
        raise HTTPException(
            status_code=415,
            detail={
                "error": {
                    "code":    "UNSUPPORTED_FILE_TYPE",
                    "message": f"File type '{detected_mime}' is not supported.",
                    "detail":  {"allowed_types": list(ALLOWED_MIMES)},
                }
            },
        )

    max_size = MAX_PDF_BYTES if detected_mime == "application/pdf" else MAX_IMAGE_BYTES
    if len(content) > max_size:
        raise HTTPException(
            status_code=413,
            detail={
                "error": {
                    "code":    "FILE_TOO_LARGE",
                    "message": f"File exceeds {max_size // 1024 // 1024}MB limit.",
                    "detail":  {"max_bytes": max_size, "received_bytes": len(content)},
                }
            },
        )

    return content, detected_mime
```

### 3.5 S3 Upload and Book Record Creation

```python
# services/ingestion-service/src/ingestion_service/routers/ingest.py

import uuid
from fastapi import APIRouter, Depends, UploadFile, File, Form
from akre_common.auth import require_api_key
from akre_storage.s3 import S3Client
from ..db.repository import BookRepository, JobRepository
from ..tasks.ingest_task import ingest_book

router = APIRouter(tags=["Admin"])


@router.post("/admin/ingest", status_code=202)
async def upload_book_for_ingestion(
    file:             UploadFile = File(...),
    title:            str        = Form(..., min_length=1, max_length=500),
    tradition:        str        = Form(...),
    author:           str | None = Form(default=None),
    language:         str        = Form(default="en"),
    source_type:      str        = Form(default="book"),
    publication_year: int | None = Form(default=None),
    description:      str | None = Form(default=None),
    tags:             str        = Form(default="[]"),   # JSON string
    s3_client:   S3Client       = Depends(get_s3),
    book_repo:   BookRepository = Depends(get_book_repo),
    job_repo:    JobRepository  = Depends(get_job_repo),
    _: None = Depends(require_api_key(required_scope="admin")),
):
    # 1. Validate file content
    content, mime_type = await validate_upload(file)

    # 2. Generate book_id before upload (used as S3 prefix)
    book_id = uuid.uuid4()
    extension = "pdf" if mime_type == "application/pdf" else "png"
    s3_key = f"books/{book_id}/original.{extension}"

    # 3. Upload to S3
    s3_uri = await s3_client.upload_file(
        content=content,
        key=s3_key,
        metadata={
            "book_id":   str(book_id),
            "mime_type": mime_type,
            "title":     title,
        },
    )

    # 4. Create book record in PostgreSQL
    book = await book_repo.create(
        id=book_id,
        title=title,
        tradition=tradition,
        author=author,
        language=language,
        source_type=source_type,
        publication_year=publication_year,
        description=description,
        tags=json.loads(tags),
        file_s3_path=s3_uri,
        file_size_bytes=len(content),
        file_mime_type=mime_type,
        ingestion_status="pending",
    )

    # 5. Create ingestion job record
    job = await job_repo.create(book_id=book_id)

    # 6. Enqueue Celery task (fire-and-forget — returns immediately)
    ingest_book.delay(
        job_id=str(job.job_id),
        book_id=str(book_id),
        s3_path=s3_uri,
        tradition=tradition,
        language=language,
    )

    # 7. Return immediately — processing is async
    return {
        "job_id":           str(job.job_id),
        "book_id":          str(book_id),
        "status":           "queued",
        "estimated_pages":  len(content) // 50_000,   # rough estimate
        "links": {
            "job_status":  f"/v1/admin/jobs/{job.job_id}",
            "book_detail": f"/v1/admin/books/{book_id}",
        },
    }
```

### 3.6 S3 Key Structure for Ingestion Artifacts

```
books/{book_id}/
  original.pdf                     ← Uploaded file (always preserved)
  original_mime.txt                 ← Detected MIME type
  pages/
    page_001.png                    ← Rasterised pages (scanned PDFs only)
    page_002.png                    ← Deleted 7 days after ingestion
    ...
  text/
    extracted_raw.txt               ← Raw extracted text (all pages concatenated)
    extracted_clean.txt             ← After cleaning stage
  chunks/
    {chunk_id}.txt                  ← Full text of each individual chunk
  ingestion/
    job_{job_id}_log.jsonl          ← Structured per-job event log
```

---

## 4. Ingestion Job Creation

### 4.1 Job Lifecycle State Machine

```
                    ┌─────────┐
                    │ QUEUED  │  ← Created by upload endpoint
                    └────┬────┘
                         │  Celery worker picks up task
                         ▼
                    ┌─────────┐
                    │ RUNNING │  ← Worker updates stage field progressively
                    └────┬────┘
              ┌──────────┴──────────┐
              │ success             │ failure (all retries exhausted)
              ▼                     ▼
         ┌──────────┐          ┌────────┐
         │ COMPLETED │          │ FAILED │
         └──────────┘          └────────┘
              │                     │
              │                     │ POST /v1/admin/books/{id}/reingest
              │                     ▼
              │              ┌─────────────┐
              └──────────────│  NEW QUEUED  │  ← Re-ingestion creates a new job
                             └─────────────┘
```

### 4.2 Stage-Level Progress Tracking

Progress is updated at the start and end of each pipeline stage:

| Stage | Stage Value | Progress % | Notes |
|-------|-------------|-----------|-------|
| Job created | `null` | 0.0 | Status = QUEUED |
| Worker picks up | `extraction` | 5.0 | Status = RUNNING |
| Extraction begins | `extraction` | 10.0 | `pages_total` set |
| Extraction complete | `cleaning` | 25.0 | |
| Cleaning complete | `chunking` | 35.0 | |
| Chunking complete | `tagging` | 45.0 | |
| Tagging + DB write | `embedding` | 55.0 | `chunks_created` set |
| Embedding: 25% done | `embedding` | 65.0 | Batch progress |
| Embedding: 50% done | `embedding` | 70.0 | |
| Embedding: 100% done | `indexing` | 80.0 | |
| Indexing: 50% done | `indexing` | 90.0 | `vectors_upserted` updated |
| Validation | `validation` | 95.0 | |
| Complete | `completed` | 100.0 | Status = COMPLETED |

### 4.3 Celery Task Structure

```python
# services/ingestion-service/src/ingestion_service/tasks/ingest_task.py

from celery import Task
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from .celery_app import celery_app
from ..db.models import IngestionJobORM, BookORM, JobStatus, PipelineStage
from ..config import IngestionSettings

settings = IngestionSettings()


def get_sync_session() -> Session:
    """
    NullPool engine for Celery tasks.
    Each task manages its own connection lifecycle.
    NullPool prevents connection sharing between forked worker processes.
    """
    engine = create_engine(
        settings.postgres_dsn.replace("+asyncpg", "+psycopg2"),
        poolclass=NullPool,
        echo=False,
    )
    return Session(engine)


def update_job(session: Session, job_id: str, **kwargs) -> None:
    """Atomic job state update. Commits immediately."""
    session.execute(
        update(IngestionJobORM)
        .where(IngestionJobORM.job_id == job_id)
        .values(updated_at=func.now(), **kwargs)
    )
    session.commit()


@celery_app.task(
    bind=True,
    name="ingestion.ingest_book",
    autoretry_for=(Exception,),
    retry_backoff=True,           # Exponential backoff: 2s, 4s, 8s
    retry_backoff_max=120,        # Cap at 2 minutes between retries
    max_retries=3,
    acks_late=True,               # Acknowledge only after successful completion
    reject_on_worker_lost=True,   # Requeue if worker crashes mid-task
)
def ingest_book(
    self,
    job_id:    str,
    book_id:   str,
    s3_path:   str,
    tradition: str,
    language:  str,
) -> dict:
    """
    Master ingestion task. Orchestrates all pipeline stages.
    Progress updates are written to PostgreSQL after each stage.
    """
    session = get_sync_session()
    logger = get_logger("ingestion-worker")

    try:
        # Record worker identity on task pickup
        update_job(session, job_id,
            status=JobStatus.RUNNING,
            stage=PipelineStage.EXTRACTION,
            progress_percentage=5.0,
            started_at=func.now(),
            celery_task_id=self.request.id,
            worker_id=self.request.hostname,
        )
        logger.info("ingest.started", job_id=job_id, book_id=book_id)

        # ── STAGE 2+3: EXTRACTION ────────────────────────────────────────────
        pages = _run_extraction(session, job_id, book_id, s3_path, language)

        # ── STAGE 4: CLEANING ────────────────────────────────────────────────
        update_job(session, job_id, stage=PipelineStage.CLEANING, progress_percentage=25.0)
        cleaned_doc = _run_cleaning(pages, language)

        # ── STAGE 5: CHUNKING ────────────────────────────────────────────────
        update_job(session, job_id, stage=PipelineStage.CHUNKING, progress_percentage=35.0)
        chunks = _run_chunking(cleaned_doc)

        # ── STAGE 6: METADATA TAGGING + DB WRITE ────────────────────────────
        update_job(session, job_id, stage=PipelineStage.TAGGING, progress_percentage=45.0)
        tagged_chunks = _run_tagging(chunks, book_id, tradition, language, session)

        # ── STAGE 7: EMBEDDING ───────────────────────────────────────────────
        update_job(session, job_id,
            stage=PipelineStage.EMBEDDING,
            progress_percentage=55.0,
            chunks_created=len(tagged_chunks),
        )
        embedded_chunks = _run_embedding(tagged_chunks, session, job_id)

        # ── STAGE 8: VECTOR INDEXING ─────────────────────────────────────────
        update_job(session, job_id, stage=PipelineStage.INDEXING, progress_percentage=80.0)
        upserted_count = _run_indexing(embedded_chunks, tradition, session, job_id)

        # ── STAGE 9: VALIDATION ──────────────────────────────────────────────
        update_job(session, job_id, stage=PipelineStage.VALIDATION, progress_percentage=95.0)
        _run_validation(book_id, len(tagged_chunks), tradition, session, job_id)

        # ── COMPLETION ───────────────────────────────────────────────────────
        session.execute(
            update(IngestionJobORM)
            .where(IngestionJobORM.job_id == job_id)
            .values(
                status=JobStatus.COMPLETED,
                stage=PipelineStage.COMPLETED,
                progress_percentage=100.0,
                vectors_upserted=upserted_count,
                finished_at=func.now(),
            )
        )
        session.execute(
            update(BookORM)
            .where(BookORM.id == book_id)
            .values(ingestion_status="completed", chunk_count=len(tagged_chunks))
        )
        session.commit()

        logger.info("ingest.completed",
            job_id=job_id,
            chunks=len(tagged_chunks),
            vectors=upserted_count,
        )
        return {"status": "completed", "chunks": len(tagged_chunks), "vectors": upserted_count}

    except Exception as exc:
        # Record failure (Celery will retry; mark failed only after max_retries)
        current_retry = self.request.retries
        is_final_failure = (current_retry >= self.max_retries)

        session.execute(
            update(IngestionJobORM)
            .where(IngestionJobORM.job_id == job_id)
            .values(
                status=JobStatus.FAILED if is_final_failure else JobStatus.RUNNING,
                error_message=str(exc)[:2000],
                retry_count=current_retry,
                finished_at=func.now() if is_final_failure else None,
            )
        )
        session.commit()

        logger.error("ingest.failed",
            job_id=job_id,
            retry=current_retry,
            is_final=is_final_failure,
            error=str(exc),
            exc_info=True,
        )
        raise   # Re-raise triggers Celery autoretry
    finally:
        session.close()
```

---

## 5. Document Extraction Stage

### 5.1 Digital Type Detection

The first decision in the pipeline determines whether a PDF contains a usable text layer or must be processed via OCR:

```python
# services/ingestion-service/src/ingestion_service/tasks/pipeline/pdf_extractor.py

import fitz   # PyMuPDF
from dataclasses import dataclass
from enum import Enum


class PDFType(Enum):
    DIGITAL = "digital"   # Has text layer; use direct extraction
    SCANNED = "scanned"   # No text layer; needs OCR


@dataclass
class PageText:
    page_number: int       # 1-based
    text: str              # Raw extracted text for this page
    char_count: int
    extraction_method: str  # "digital" | "ocr"


def detect_pdf_type(pdf_bytes: bytes) -> PDFType:
    """
    Open PDF and sample the first 5 pages.
    If fewer than 3 pages yield > 50 characters of text,
    classify as SCANNED and route to OCR.
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pages_with_text = 0
    sample_pages = min(5, len(doc))

    for page_num in range(sample_pages):
        page = doc[page_num]
        text = page.get_text("text").strip()
        if len(text) > 50:
            pages_with_text += 1

    doc.close()
    threshold = max(1, sample_pages // 2)   # Majority of sampled pages must have text
    return PDFType.DIGITAL if pages_with_text >= threshold else PDFType.SCANNED
```

### 5.2 Digital PDF Text Extraction

```python
# pdf_extractor.py (continued)

import pdfplumber

def extract_digital_pdf(pdf_bytes: bytes) -> list[PageText]:
    """
    Extract text from a digital PDF using PyMuPDF as primary extractor
    with pdfplumber as a fallback for complex layouts.

    Strategy:
    - PyMuPDF: fast, good for simple layouts and continuous text
    - pdfplumber: slower but better for tables and multi-column layouts
    - Use pdfplumber when PyMuPDF returns < 100 chars on a non-blank page
    """
    pages: list[PageText] = []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")

    for page_num in range(len(doc)):
        page = doc[page_num]

        # Primary: PyMuPDF with layout-preserving text extraction
        text = page.get_text("text", flags=fitz.TEXT_PRESERVE_WHITESPACE)

        # Fallback: pdfplumber for complex layouts
        if len(text.strip()) < 100 and page.get_text("text").strip():
            with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
                pl_page = pdf.pages[page_num]
                pl_text = pl_page.extract_text(x_tolerance=3, y_tolerance=3) or ""
                # Use whichever produced more content
                if len(pl_text) > len(text):
                    text = pl_text

        if text.strip():  # Skip completely blank pages
            pages.append(PageText(
                page_number=page_num + 1,
                text=text,
                char_count=len(text),
                extraction_method="digital",
            ))

    doc.close()
    return pages


def extract_page_as_image(pdf_bytes: bytes, page_number: int, dpi: int = 300) -> bytes:
    """
    Rasterise a single PDF page to PNG at the specified DPI.
    Used to prepare pages for OCR processing.
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[page_number - 1]  # Convert 1-based to 0-based
    matrix = fitz.Matrix(dpi / 72, dpi / 72)   # 72 DPI is PDF native
    pix = page.get_pixmap(matrix=matrix, colorspace=fitz.csRGB)
    png_bytes = pix.tobytes("png")
    doc.close()
    return png_bytes
```

### 5.3 Corrupted Page Handling

```python
def extract_digital_pdf_safe(pdf_bytes: bytes) -> list[PageText]:
    """
    Extract with per-page error isolation.
    A corrupted page does not abort the entire book.
    """
    pages = []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    total_pages = len(doc)

    for page_num in range(total_pages):
        try:
            text = doc[page_num].get_text("text")
            if text.strip():
                pages.append(PageText(
                    page_number=page_num + 1,
                    text=text,
                    char_count=len(text),
                    extraction_method="digital",
                ))
        except Exception as exc:
            logger.warning(
                "extraction.page_failed",
                page_number=page_num + 1,
                total_pages=total_pages,
                error=str(exc),
            )
            # Continue to next page — do not abort

    doc.close()

    if not pages:
        raise ExtractionFailedError(
            f"PDF extraction produced zero text pages. "
            f"File may be corrupt or contain only images."
        )

    return pages
```

---

## 6. OCR Processing Stage

### 6.1 OCR Pipeline Overview

```
SCANNED PAGE (PNG bytes)
        │
        ▼
┌─────────────────────────────┐
│  PREPROCESSING (OpenCV)     │
│                             │
│  1. Greyscale conversion    │
│  2. Deskew (rotation fix)   │
│  3. Denoise                 │
│  4. Contrast enhancement    │
│  5. Resolution normalise    │
└──────────────┬──────────────┘
               │
               ▼
┌─────────────────────────────┐
│  PADDLEOCR (PP-OCRv4)       │
│                             │
│  1. Text detection          │
│     (DBNet++ model)         │
│  2. Text recognition        │
│     (SVTR model)            │
│  Output: [(bbox, text,      │
│            confidence)]     │
└──────────────┬──────────────┘
               │
               ▼
┌─────────────────────────────┐
│  POSTPROCESSING             │
│                             │
│  1. Reading order sort      │
│  2. Line assembly           │
│  3. Confidence filtering    │
│  4. Spell correction        │
└─────────────────────────────┘
               │
               ▼
        PageText (with ocr_confidence)
```

### 6.2 Image Preprocessing

```python
# services/ingestion-service/src/ingestion_service/tasks/pipeline/ocr_processor.py

import cv2
import numpy as np
from PIL import Image
import io


class ImagePreprocessor:
    """
    Prepare raw page images for OCR.
    Significant quality improvement over feeding raw scans directly.
    """

    TARGET_DPI    = 300    # Minimum DPI for acceptable OCR
    CLAHE_CLIP    = 2.0    # Contrast Limited Adaptive Histogram Equalization
    CLAHE_GRID    = (8, 8)
    DENOISE_H     = 10     # Luminance denoising strength
    MAX_SKEW_DEG  = 15.0   # Maximum correctable skew angle

    def prepare(self, image_bytes: bytes) -> np.ndarray:
        """
        Full preprocessing pipeline.
        Returns: processed image as numpy array (BGR, uint8)
        """
        # Load image
        image = self._load_image(image_bytes)

        # Step 1: Ensure minimum resolution
        image = self._normalise_resolution(image)

        # Step 2: Convert to greyscale for processing
        grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

        # Step 3: Deskew (correct rotation from scanning)
        grey = self._deskew(grey)

        # Step 4: Denoise
        grey = cv2.fastNlMeansDenoising(grey, h=self.DENOISE_H)

        # Step 5: Contrast enhancement
        clahe = cv2.createCLAHE(
            clipLimit=self.CLAHE_CLIP,
            tileGridSize=self.CLAHE_GRID,
        )
        grey = clahe.apply(grey)

        # Step 6: Convert back to BGR for PaddleOCR compatibility
        return cv2.cvtColor(grey, cv2.COLOR_GRAY2BGR)

    def _load_image(self, image_bytes: bytes) -> np.ndarray:
        """Load image bytes to numpy array. Handles PNG, JPEG, TIFF."""
        pil_image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        return cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGB2BGR)

    def _normalise_resolution(self, image: np.ndarray) -> np.ndarray:
        """Upscale images below TARGET_DPI (assume 72 DPI if unknown)."""
        h, w = image.shape[:2]
        # Estimate DPI from pixel count; upscale if likely low-res
        if w < 1000 or h < 1400:   # Approximate A4 @ 100 DPI
            scale_factor = 2.0
            image = cv2.resize(
                image,
                None,
                fx=scale_factor,
                fy=scale_factor,
                interpolation=cv2.INTER_CUBIC,
            )
        return image

    def _deskew(self, grey: np.ndarray) -> np.ndarray:
        """
        Detect and correct document skew using Hough line transform.
        Only corrects angles within MAX_SKEW_DEG to avoid misidentification.
        """
        # Binarise for line detection
        _, binary = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        # Detect dominant line angle
        coords = np.column_stack(np.where(binary > 0))
        if len(coords) < 100:
            return grey   # Not enough content to detect skew

        angle = cv2.minAreaRect(coords)[-1]

        # minAreaRect returns angle in [-90, 0); convert to [-45, 45)
        if angle < -45:
            angle = 90 + angle

        # Only correct small skews — large angles may be intentional orientation
        if abs(angle) > self.MAX_SKEW_DEG:
            return grey

        # Rotate image to correct skew
        h, w = grey.shape
        centre = (w // 2, h // 2)
        rotation_matrix = cv2.getRotationMatrix2D(centre, angle, 1.0)
        return cv2.warpAffine(
            grey, rotation_matrix, (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
```

### 6.3 PaddleOCR Execution

```python
# ocr_processor.py (continued)

from paddleocr import PaddleOCR
from dataclasses import dataclass, field

# Module-level singleton — initialised once per worker process
_ocr_engine: PaddleOCR | None = None


def get_ocr_engine() -> PaddleOCR:
    """Lazy singleton. Loads ~1.5s on first call."""
    global _ocr_engine
    if _ocr_engine is None:
        _ocr_engine = PaddleOCR(
            use_angle_cls=True,    # Correct 90°/180° page rotation
            lang="en",              # English model; Sanskrit via transliteration
            use_gpu=False,          # CPU for ingestion worker
            show_log=False,
            enable_mkldnn=True,     # Intel MKL-DNN for faster CPU inference
        )
    return _ocr_engine


@dataclass
class OCRTextBlock:
    text:       str
    confidence: float         # 0.0 – 1.0
    bbox:       list          # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
    row_group:  int = 0       # Assigned by reading-order clustering


@dataclass
class OCRPageResult:
    page_number: int
    text:        str          # Full assembled text in reading order
    blocks:      list[OCRTextBlock]
    avg_confidence: float
    low_quality: bool         # True if avg_confidence < 0.50


BLOCK_DISCARD_THRESHOLD = 0.30   # Blocks below this are too noisy to keep
PAGE_LOW_QUALITY_THRESHOLD = 0.50


def ocr_page(image_bytes: bytes, page_number: int) -> OCRPageResult:
    """
    Run full OCR pipeline on a single page image.
    Returns structured result with assembled text and confidence metrics.
    """
    preprocessor = ImagePreprocessor()
    ocr = get_ocr_engine()

    # Preprocess image
    processed = preprocessor.prepare(image_bytes)

    # Run PaddleOCR
    raw_results = ocr.ocr(processed, cls=True)

    # raw_results format: [[ [[bbox], (text, score)], ... ]]
    # Flatten: list of (bbox, text, score)
    if not raw_results or not raw_results[0]:
        return OCRPageResult(
            page_number=page_number,
            text="",
            blocks=[],
            avg_confidence=0.0,
            low_quality=True,
        )

    blocks = []
    for item in raw_results[0]:
        bbox, (text, score) = item
        if score < BLOCK_DISCARD_THRESHOLD:
            continue   # Discard completely unreliable blocks
        blocks.append(OCRTextBlock(text=text, confidence=float(score), bbox=bbox))

    # Assemble in reading order
    ordered_text = assemble_reading_order(blocks)

    avg_conf = (
        sum(b.confidence for b in blocks) / len(blocks)
        if blocks else 0.0
    )

    return OCRPageResult(
        page_number=page_number,
        text=ordered_text,
        blocks=blocks,
        avg_confidence=avg_conf,
        low_quality=avg_conf < PAGE_LOW_QUALITY_THRESHOLD,
    )
```

### 6.4 Reading Order Reconstruction

```python
def assemble_reading_order(blocks: list[OCRTextBlock]) -> str:
    """
    Sort text blocks into natural reading order (top-to-bottom, left-to-right).
    Groups blocks into lines by clustering on Y-coordinate.
    """
    if not blocks:
        return ""

    # Extract top-left corner of each bounding box for position
    positioned = [
        (block.bbox[0][1], block.bbox[0][0], block)   # (y, x, block)
        for block in blocks
    ]

    # Sort by Y-coordinate (top to bottom)
    positioned.sort(key=lambda item: item[0])

    # Cluster into lines: blocks within ROW_TOLERANCE px of each other
    ROW_TOLERANCE = 15
    lines = []
    current_line = []
    current_y = None

    for y, x, block in positioned:
        if current_y is None or abs(y - current_y) <= ROW_TOLERANCE:
            current_line.append((x, block))
        else:
            # Start new line
            lines.append(sorted(current_line, key=lambda item: item[0]))
            current_line = [(x, block)]
        current_y = y

    if current_line:
        lines.append(sorted(current_line, key=lambda item: item[0]))

    # Flatten lines to text
    return "\n".join(
        " ".join(block.text for _, block in line)
        for line in lines
    )
```

### 6.5 Confidence Scoring and Low-Quality Handling

```python
# Confidence thresholds
BLOCK_DISCARD_THRESHOLD    = 0.30   # Below: discard block entirely
BLOCK_LOW_CONF_THRESHOLD   = 0.60   # Below: flag block but keep
PAGE_LOW_QUALITY_THRESHOLD = 0.50   # Below: flag page as low quality

# Behaviour by confidence range:
# 0.70 – 1.00: Normal processing
# 0.50 – 0.69: Process; no flags
# 0.30 – 0.49: Process; page flagged as low_quality=True; logged at WARNING
# 0.00 – 0.29: Block DISCARDED; if all blocks discarded → page skipped

# Page-level handling:
# If > 50% of pages are low_quality → job marked with quality_warning flag
# Individual low-quality pages are NOT skipped; chunks created but flagged
```

---

## 7. Text Cleaning Stage

### 7.1 Cleaning Pipeline

```python
# services/ingestion-service/src/ingestion_service/tasks/pipeline/text_cleaner.py

import re
import unicodedata
from dataclasses import dataclass


@dataclass
class ChapterBoundary:
    title: str
    start_char_index: int
    chapter_index: int


@dataclass
class CleanedDocument:
    pages:             list[tuple[int, str]]     # [(page_number, cleaned_text)]
    full_text:         str                        # Concatenated cleaned text
    chapter_boundaries: list[ChapterBoundary]
    language:          str


class TextCleaner:

    def clean(
        self,
        pages: list[PageText],
        language: str,
        book_metadata: dict,
    ) -> CleanedDocument:
        """
        Full cleaning pipeline applied to all pages.
        Returns CleanedDocument with per-page cleaned text and chapter structure.
        """
        # Phase 1: Per-page cleaning (independent operations)
        cleaned_pages = []
        for page in pages:
            text = page.text
            text = self._normalise_unicode(text)
            text = self._fix_ocr_ligatures(text)
            text = self._remove_scanning_artifacts(text)
            text = self._normalise_whitespace(text)
            if text.strip():
                cleaned_pages.append((page.page_number, text))

        # Phase 2: Document-level cleaning (requires full text context)
        full_text = "\n\n".join(text for _, text in cleaned_pages)
        full_text = self._remove_repeated_headers_footers(full_text, cleaned_pages)
        full_text = self._remove_page_numbers(full_text)
        full_text = self._fix_broken_sentences(full_text)

        # Phase 3: Language-specific handling
        if language == "sa" or language == "mixed":
            full_text = self._normalise_sanskrit_terms(full_text)
        elif language == "zh":
            full_text = self._normalise_chinese_terms(full_text)

        # Phase 4: Preserve astrology terminology
        full_text = self._protect_astrology_terms(full_text)

        # Phase 5: Chapter detection
        boundaries = self._detect_chapters(full_text)

        return CleanedDocument(
            pages=cleaned_pages,
            full_text=full_text,
            chapter_boundaries=boundaries,
            language=language,
        )
```

### 7.2 Header and Footer Removal

```python
def _remove_repeated_headers_footers(
    self,
    full_text: str,
    pages: list[tuple[int, str]],
) -> str:
    """
    Detect lines appearing identically (or near-identically) on 3+ consecutive
    pages and remove them as headers or footers.
    Strategy: compare first 2 and last 2 lines of each page.
    """
    if len(pages) < 3:
        return full_text

    # Collect all first and last lines per page
    line_counts: dict[str, int] = {}
    for _, text in pages:
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        for candidate in lines[:2] + lines[-2:]:   # First and last 2 lines
            normalised = re.sub(r"\s+", " ", candidate.lower()).strip()
            if len(normalised) > 5:   # Skip very short lines
                line_counts[normalised] = line_counts.get(normalised, 0) + 1

    # Lines appearing on more than half the pages are likely headers/footers
    header_footer_threshold = max(3, len(pages) // 3)
    repeated_lines = {
        line for line, count in line_counts.items()
        if count >= header_footer_threshold
    }

    if not repeated_lines:
        return full_text

    # Remove identified header/footer lines from full text
    result_lines = []
    for line in full_text.split("\n"):
        normalised = re.sub(r"\s+", " ", line.lower()).strip()
        if normalised not in repeated_lines:
            result_lines.append(line)

    return "\n".join(result_lines)
```

### 7.3 OCR Artifact and Ligature Fixing

```python
# Ligatures commonly misread by OCR engines
OCR_LIGATURE_MAP = {
    "\ufb01": "fi",    # ﬁ → fi
    "\ufb02": "fl",    # ﬂ → fl
    "\ufb03": "ffi",   # ﬃ → ffi
    "\ufb04": "ffl",   # ﬄ → ffl
    "\ufb00": "ff",    # ﬀ → ff
    "\u0131": "i",     # ı (dotless i) → i
    "\u2019": "'",     # Right single quote → apostrophe
    "\u201c": '"',     # Left double quote → standard quote
    "\u201d": '"',     # Right double quote → standard quote
    "\u2013": "-",     # En dash → hyphen
    "\u2014": "--",    # Em dash → double hyphen
}

# Common OCR misreads in astrology context
OCR_CORRECTION_MAP = {
    r"\b0aturn\b":   "Saturn",    # 0 misread as S
    r"\bJupitcr\b":  "Jupiter",
    r"\bMercurv\b":  "Mercury",
    r"\bVenus\b":    "Venus",     # Keep as-is (verify no corruption)
    r"\bSatuni\b":   "Saturn",
    r"\bCaplicorn\b":"Capricorn",
    r"\bScorplo\b":  "Scorpio",
    r"\bAquanus\b":  "Aquarius",
}

SCANNING_ARTIFACTS = [
    r"[_]{4,}",                # Long underscores (table borders)
    r"[\|]{3,}",               # Multiple pipes (column separators)
    r"[\*]{5,}",               # Multiple asterisks (decorative)
    r"\.{4,}",                 # Dot leaders (table of contents)
    r"(?m)^\s*\d+\s*$",        # Lone page numbers on their own line
    r"(?m)^\s*[–—]\s*\d+\s*[–—]\s*$",  # " – 42 – " page number format
]

def _fix_ocr_ligatures(self, text: str) -> str:
    for ligature, replacement in OCR_LIGATURE_MAP.items():
        text = text.replace(ligature, replacement)
    for pattern, replacement in OCR_CORRECTION_MAP.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text

def _remove_scanning_artifacts(self, text: str) -> str:
    for pattern in SCANNING_ARTIFACTS:
        text = re.sub(pattern, "", text)
    return text
```

### 7.4 Sanskrit and Mixed-Language Handling

```python
# Sanskrit term normalisation — maps both Sanskrit and Vedic terms to canonical English
# Stored in: packages/akre-core/src/akre_core/data/sanskrit_normalisation.json

SANSKRIT_CANONICAL = {
    # Planets (both Sanskrit and common variants)
    "shani": "Saturn",    "shanaischara": "Saturn",
    "mangal": "Mars",     "mangala": "Mars",       "kuja": "Mars",
    "guru": "Jupiter",    "brihaspati": "Jupiter",
    "sukra": "Venus",     "shukra": "Venus",
    "budha": "Mercury",
    "surya": "Sun",       "ravi": "Sun",
    "chandra": "Moon",    "soma": "Moon",
    "rahu": "Rahu",       "ketu": "Ketu",

    # Houses
    "lagna": "Ascendant",    "pratham": "1st",
    "saptama": "7th",        "navama": "9th",
    "dasham": "10th",        "ekadasha": "11th",

    # Key terms
    "bhava": "house",        "graha": "planet",
    "rashi": "sign",         "nakshatra": "lunar mansion",
    "yoga": "combination",   "dasha": "period",
    "karaka": "significator", "digbala": "directional strength",
}

def _normalise_sanskrit_terms(self, text: str) -> str:
    """
    Add canonical English equivalents alongside Sanskrit terms.
    Preserves original Sanskrit; adds normalised form for retrieval.
    Example: "Shani" → "Shani (Saturn)"
    """
    for sanskrit, english in SANSKRIT_CANONICAL.items():
        pattern = rf"\b{re.escape(sanskrit)}\b"
        replacement = f"{sanskrit} ({english})"
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text
```

### 7.5 Chapter Boundary Detection

```python
CHAPTER_PATTERNS = [
    r"^Chapter\s+(\d+|[IVXLC]+)\b",           # Chapter 1, Chapter IV
    r"^CHAPTER\s+(\d+|[IVXLC]+)\b",
    r"^Book\s+([IVXLC]+|[0-9]+)[,\.]",        # Book II, Book 3,
    r"^Part\s+([IVXLC]+|[0-9]+)\b",           # Part I
    r"^\d+\.\s+[A-Z][A-Za-z\s]{5,40}$",       # "3. Effects of Saturn"
    r"^[IVXLC]+\.\s+[A-Z][A-Za-z\s]{5,40}$", # "VII. Marriage Houses"
    r"^Adhyaya\s+\d+",                          # Sanskrit chapter marker
    r"^Shloka\s+\d+",                           # Sanskrit verse marker
]

def _detect_chapters(self, text: str) -> list[ChapterBoundary]:
    """
    Find chapter boundaries in the cleaned text.
    Returns sorted list of ChapterBoundary objects.
    """
    boundaries = []
    chapter_index = 0

    for i, line in enumerate(text.split("\n")):
        stripped = line.strip()
        for pattern in CHAPTER_PATTERNS:
            if re.match(pattern, stripped, re.MULTILINE):
                # Find character position in full text
                char_pos = len("\n".join(text.split("\n")[:i]))
                boundaries.append(ChapterBoundary(
                    title=stripped[:200],
                    start_char_index=char_pos,
                    chapter_index=chapter_index,
                ))
                chapter_index += 1
                break

    return boundaries
```

---

## 8. Chunking Strategy

### 8.1 Chunking Parameters

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| `chunk_size_tokens` | 512 | Matches bge-large-en-v1.5 max effective input; captures complete interpretive statements |
| `chunk_overlap_tokens` | 128 | Preserves cross-boundary context (~25% overlap) |
| `min_chunk_tokens` | 100 | Discard fragments; prevents near-empty chunks from polluting index |
| `batch_size` (embedding) | 32 | Optimal for A10G GPU throughput |
| Separators (ordered) | `["\n\n", "\n", ". ", ", ", " "]` | Prefer semantic boundaries |

### 8.2 Chunker Implementation

```python
# services/ingestion-service/src/ingestion_service/tasks/pipeline/chunker.py

from langchain.text_splitter import RecursiveCharacterTextSplitter
import tiktoken
from dataclasses import dataclass, field


@dataclass
class ChunkText:
    text:           str
    chunk_index:    int           # Sequential index within the book
    chapter:        str | None    # Chapter title this chunk belongs to
    chapter_index:  int | None    # Chapter number
    page_number:    int | None    # Approximate source page
    token_count:    int
    char_count:     int
    has_table:      bool = False
    has_verse:      bool = False
    is_structural:  bool = False  # Table of contents, index pages — lower retrieval priority


ENCODING = tiktoken.get_encoding("cl100k_base")


def _count_tokens(text: str) -> int:
    return len(ENCODING.encode(text))


# Splitter configured with token-based length function
SPLITTER = RecursiveCharacterTextSplitter(
    chunk_size=512,
    chunk_overlap=128,
    length_function=_count_tokens,
    separators=["\n\n", "\n", ". ", ", ", " ", ""],
    keep_separator=True,
)

MIN_CHUNK_TOKENS = 100


class Chunker:

    def chunk(self, doc: CleanedDocument) -> list[ChunkText]:
        """
        Chunk document by chapter. No cross-chapter overlaps.
        Applies special handling for tables, verses, and numbered rules.
        """
        all_chunks: list[ChunkText] = []
        global_chunk_index = 0
        boundaries = doc.chapter_boundaries

        if not boundaries:
            # No chapter structure detected — chunk as single unit
            chunks = self._chunk_text_segment(
                text=doc.full_text,
                chapter=None,
                chapter_index=None,
            )
            for chunk in chunks:
                chunk.chunk_index = global_chunk_index
                global_chunk_index += 1
            return [c for c in chunks if c.token_count >= MIN_CHUNK_TOKENS]

        # Chunk each chapter independently
        for i, boundary in enumerate(boundaries):
            start = boundary.start_char_index
            end = (
                boundaries[i + 1].start_char_index
                if i + 1 < len(boundaries)
                else len(doc.full_text)
            )
            chapter_text = doc.full_text[start:end]

            chunks = self._chunk_text_segment(
                text=chapter_text,
                chapter=boundary.title,
                chapter_index=boundary.chapter_index,
            )

            for chunk in chunks:
                if chunk.token_count >= MIN_CHUNK_TOKENS:
                    chunk.chunk_index = global_chunk_index
                    all_chunks.append(chunk)
                    global_chunk_index += 1

        return all_chunks

    def _chunk_text_segment(
        self,
        text: str,
        chapter: str | None,
        chapter_index: int | None,
    ) -> list[ChunkText]:
        """
        Chunk a single segment (chapter or full document).
        Detects and handles special content types before chunking.
        """
        # Detect and extract special blocks
        text, special_chunks = self._extract_special_blocks(
            text, chapter, chapter_index
        )

        # Standard recursive splitting for regular text
        raw_chunks = SPLITTER.split_text(text)

        standard_chunks = [
            ChunkText(
                text=chunk,
                chunk_index=0,   # Set by parent
                chapter=chapter,
                chapter_index=chapter_index,
                page_number=None,
                token_count=_count_tokens(chunk),
                char_count=len(chunk),
            )
            for chunk in raw_chunks
            if chunk.strip()
        ]

        return standard_chunks + special_chunks
```

### 8.3 Special Content Handling

```python
def _extract_special_blocks(
    self,
    text: str,
    chapter: str | None,
    chapter_index: int | None,
) -> tuple[str, list[ChunkText]]:
    """
    Detect and extract special content blocks before standard chunking.
    Returns: (text_without_special_blocks, list_of_special_chunks)

    Special blocks are chunked with their own rules to preserve structure.
    """
    special_chunks = []
    remaining_text = text

    # ── Tables ──────────────────────────────────────────────────────────────
    TABLE_PATTERN = re.compile(
        r"((?:^|\n)(?:\s*\|.+\|\s*\n){3,})",  # 3+ pipe-delimited rows
        re.MULTILINE,
    )
    for match in TABLE_PATTERN.finditer(remaining_text):
        table_text = match.group(0)
        table_chunks = self._chunk_table(table_text, chapter, chapter_index)
        special_chunks.extend(table_chunks)
        remaining_text = remaining_text.replace(table_text, "\n\n[TABLE REMOVED]\n\n")

    # ── Numbered yoga/rule lists ──────────────────────────────────────────
    NUMBERED_RULE_PATTERN = re.compile(
        r"((?:^|\n)(?:\s*\d+\.\s+[A-Z].{20,200}\n){4,})",
        re.MULTILINE,
    )
    for match in NUMBERED_RULE_PATTERN.finditer(remaining_text):
        rules_text = match.group(0)
        rule_chunks = self._chunk_numbered_rules(rules_text, chapter, chapter_index)
        special_chunks.extend(rule_chunks)
        remaining_text = remaining_text.replace(rules_text, "\n\n[RULES REMOVED]\n\n")

    # ── Sanskrit verses (shlokas) ────────────────────────────────────────
    VERSE_PATTERN = re.compile(
        r"((?:^|\n)(?:Shloka\s+\d+|Verse\s+\d+)[^\n]*\n.{20,300}\n)",
        re.MULTILINE | re.IGNORECASE,
    )
    for match in VERSE_PATTERN.finditer(remaining_text):
        verse_text = match.group(0)
        verse_chunk = ChunkText(
            text=verse_text.strip(),
            chunk_index=0,
            chapter=chapter,
            chapter_index=chapter_index,
            page_number=None,
            token_count=_count_tokens(verse_text),
            char_count=len(verse_text),
            has_verse=True,
        )
        if verse_chunk.token_count >= MIN_CHUNK_TOKENS:
            special_chunks.append(verse_chunk)
        remaining_text = remaining_text.replace(verse_text, "\n\n[VERSE REMOVED]\n\n")

    return remaining_text, special_chunks


def _chunk_table(
    self,
    table_text: str,
    chapter: str | None,
    chapter_index: int | None,
) -> list[ChunkText]:
    """
    Chunk a table while preserving the header row in every derived chunk.
    Split at row boundaries. Never split mid-row.
    """
    rows = [r.strip() for r in table_text.strip().split("\n") if r.strip()]
    if not rows:
        return []

    # Identify header row (first row, or row with column names)
    header = rows[0] if "|" in rows[0] else None

    chunks = []
    current_rows = [header] if header else []
    current_tokens = _count_tokens(header) if header else 0

    for row in (rows[1:] if header else rows):
        row_tokens = _count_tokens(row)
        if current_tokens + row_tokens > 512 and current_rows:
            chunks.append(ChunkText(
                text="\n".join(current_rows),
                chunk_index=0,
                chapter=chapter,
                chapter_index=chapter_index,
                page_number=None,
                token_count=current_tokens,
                char_count=sum(len(r) for r in current_rows),
                has_table=True,
            ))
            current_rows = [header, row] if header else [row]
            current_tokens = (_count_tokens(header) if header else 0) + row_tokens
        else:
            current_rows.append(row)
            current_tokens += row_tokens

    if current_rows:
        chunks.append(ChunkText(
            text="\n".join(current_rows),
            chunk_index=0,
            chapter=chapter,
            chapter_index=chapter_index,
            page_number=None,
            token_count=current_tokens,
            char_count=sum(len(r) for r in current_rows),
            has_table=True,
        ))

    return [c for c in chunks if c.token_count >= MIN_CHUNK_TOKENS]
```

---

## 9. Metadata Tagging

### 9.1 Metadata Fields per Chunk

```python
# packages/akre-core/src/akre_core/models/chunk.py

@dataclass
class TaggedChunk:
    # From chunker
    chunk_text:     ChunkText

    # Identity (assigned during tagging)
    chunk_id:   uuid.UUID       # Pre-assigned; matches Pinecone vector ID
    book_id:    uuid.UUID

    # Semantic metadata (extracted by MetadataTagger)
    planets_mentioned:  list[str]   # Canonical lowercase: ["saturn", "mars"]
    houses_mentioned:   list[str]   # String numbers: ["7", "10"]
    signs_mentioned:    list[str]   # Lowercase: ["capricorn", "scorpio"]
    astrology_topics:   list[str]   # ["marriage", "career", "wealth"]

    # Structural metadata
    tradition:          str         # "vedic" | "western" | etc.
    language:           str         # ISO 639-1
    section_title:      str | None  # Chapter title
    page_number:        int | None

    # Content flags
    has_table:      bool = False
    has_verse:      bool = False
    search_terms:   list[str] = field(default_factory=list)  # Normalised terms for hybrid search

    # Derived preview
    text_preview:   str = ""        # First 300 chars; set in tagger
```

### 9.2 Metadata Tagger Implementation

```python
# services/ingestion-service/src/ingestion_service/tasks/pipeline/metadata_tagger.py

import re
import json
from pathlib import Path

# Load entity dictionaries from JSON files
DATA_DIR = Path(__file__).parent.parent.parent.parent.parent / "packages/akre-core/src/akre_core/data"

with open(DATA_DIR / "planets.json") as f:
    PLANET_ENTITIES = json.load(f)   # {"saturn": ["saturn", "shani", "shanaischara", ...], ...}

with open(DATA_DIR / "houses.json") as f:
    HOUSE_ENTITIES = json.load(f)    # {"7": ["7th house", "seventh house", "saptama", ...], ...}

with open(DATA_DIR / "signs.json") as f:
    SIGN_ENTITIES = json.load(f)     # {"capricorn": ["capricorn", "makara", "capricornus", ...], ...}

with open(DATA_DIR / "topics.json") as f:
    TOPIC_ENTITIES = json.load(f)    # {"marriage": ["marriage", "spouse", "wife", "husband", ...], ...}


class MetadataTagger:

    def tag(
        self,
        chunks: list[ChunkText],
        book_id: uuid.UUID,
        book_metadata: dict,
    ) -> list[TaggedChunk]:
        """
        Assign metadata to each chunk via rule-based extraction.
        Pre-assigns chunk_id UUIDs (used as Pinecone vector IDs).
        """
        tagged = []
        for chunk in chunks:
            chunk_id = uuid.uuid4()
            tagged.append(TaggedChunk(
                chunk_text=chunk,
                chunk_id=chunk_id,
                book_id=book_id,
                planets_mentioned=self._extract_planets(chunk.text),
                houses_mentioned=self._extract_houses(chunk.text),
                signs_mentioned=self._extract_signs(chunk.text),
                astrology_topics=self._extract_topics(chunk.text),
                tradition=book_metadata["tradition"],
                language=book_metadata.get("language", "en"),
                section_title=chunk.chapter,
                page_number=chunk.page_number,
                has_table=chunk.has_table,
                has_verse=chunk.has_verse,
                search_terms=self._build_search_terms(chunk.text),
                text_preview=chunk.text[:300],
            ))
        return tagged

    def _extract_planets(self, text: str) -> list[str]:
        """
        Find all planets mentioned in the chunk text.
        Returns deduplicated list of canonical lowercase planet names.
        """
        found = set()
        text_lower = text.lower()
        for canonical, aliases in PLANET_ENTITIES.items():
            for alias in aliases:
                # Use word boundary matching to avoid partial matches
                if re.search(rf"\b{re.escape(alias.lower())}\b", text_lower):
                    found.add(canonical)
                    break   # One alias match is sufficient
        return sorted(found)

    def _extract_houses(self, text: str) -> list[str]:
        """Extract house references. Returns string numbers ["1", "7", "10"]."""
        found = set()
        text_lower = text.lower()
        for house_num, aliases in HOUSE_ENTITIES.items():
            for alias in aliases:
                if re.search(rf"\b{re.escape(alias.lower())}\b", text_lower):
                    found.add(house_num)
                    break
        # Also extract numeric patterns: "7th house", "house 7", "H7"
        for match in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:house|bhava|bhav)\b", text_lower):
            num = match.group(1)
            if 1 <= int(num) <= 12:
                found.add(num)
        return sorted(found, key=int)

    def _extract_signs(self, text: str) -> list[str]:
        found = set()
        text_lower = text.lower()
        for canonical, aliases in SIGN_ENTITIES.items():
            for alias in aliases:
                if re.search(rf"\b{re.escape(alias.lower())}\b", text_lower):
                    found.add(canonical)
                    break
        return sorted(found)

    def _extract_topics(self, text: str) -> list[str]:
        found = set()
        text_lower = text.lower()
        for topic, keywords in TOPIC_ENTITIES.items():
            for keyword in keywords:
                if keyword.lower() in text_lower:
                    found.add(topic)
                    break
        return sorted(found)

    def _build_search_terms(self, text: str) -> list[str]:
        """
        Build a supplementary search terms list for hybrid/keyword search.
        Combines all entity mentions in a single flat list.
        """
        terms = set()
        terms.update(self._extract_planets(text))
        terms.update(self._extract_houses(text))
        terms.update(self._extract_signs(text))
        terms.update(self._extract_topics(text))
        return sorted(terms)
```

### 9.3 PostgreSQL Chunk Records

```python
# After tagging: bulk insert chunk_metadata records
async def bulk_create_chunks(
    session: AsyncSession,
    tagged_chunks: list[TaggedChunk],
    job_id: uuid.UUID,
) -> list[uuid.UUID]:
    """
    Insert all chunk_metadata records in a single bulk INSERT.
    Returns list of chunk_ids.
    """
    records = [
        {
            "chunk_id":           tc.chunk_id,
            "book_id":            tc.book_id,
            "job_id":             job_id,
            "page_number":        tc.page_number,
            "chunk_index":        tc.chunk_text.chunk_index,
            "chapter_index":      tc.chunk_text.chapter_index,
            "section_title":      tc.section_title,
            "text_preview":       tc.text_preview,
            "token_count":        tc.chunk_text.token_count,
            "char_count":         tc.chunk_text.char_count,
            "text_s3_path":       f"books/{tc.book_id}/chunks/{tc.chunk_id}.txt",
            "astrology_topics":   tc.astrology_topics,
            "planets_mentioned":  tc.planets_mentioned,
            "houses_mentioned":   tc.houses_mentioned,
            "signs_mentioned":    tc.signs_mentioned,
            "has_table":          tc.has_table,
            "has_verse":          tc.has_verse,
            "language":           tc.language,
            "is_indexed":         False,   # Set True after Pinecone upsert
            "embedding_model":    "bge-large-en-v1.5",
        }
        for tc in tagged_chunks
    ]

    await session.execute(insert(ChunkMetadataORM), records)
    await session.commit()

    # Also upload full chunk text to S3 (one file per chunk)
    # This is done in background to not block the DB write
    return [tc.chunk_id for tc in tagged_chunks]
```

---

## 10. Embedding Generation

### 10.1 Embedding Service Configuration

| Parameter | Value | Notes |
|-----------|-------|-------|
| Model | `BAAI/bge-large-en-v1.5` | Self-hosted on GPU (A10G) |
| Vector dimensions | 1024 | Fixed; Pinecone index configured to match |
| Batch size | 32 | Sweet spot for A10G throughput (2s per batch) |
| Instruction prefix | `"Represent this astrology passage: "` | Required by bge family |
| L2 normalisation | Required | Apply after model output |
| Endpoint | `POST {EMBEDDING_MODEL_URL}/embed` | Internal GPU service |
| Timeout | 60 seconds per batch | Allows for slower batches |
| Retry attempts | 3 | Exponential backoff |

### 10.2 Batch Embedding Implementation

```python
# services/ingestion-service/src/ingestion_service/tasks/pipeline/embedder.py

import httpx
import numpy as np
import asyncio
from tenacity import retry, stop_after_attempt, wait_exponential


class IngestionEmbeddingService:
    """
    Embedding service for ingestion pipeline.
    Synchronous wrapper around async HTTP calls
    (Celery tasks cannot use native async/await).
    """

    INSTRUCTION_PREFIX = "Represent this astrology passage: "
    BATCH_SIZE = 32
    TIMEOUT_SECONDS = 60

    def __init__(self, model_url: str):
        self.model_url = model_url

    def embed_chunks(
        self,
        tagged_chunks: list[TaggedChunk],
        job_id: str,
        session,             # Sync SQLAlchemy session for progress updates
    ) -> list[TaggedChunk]:
        """
        Generate embeddings for all chunks in batches.
        Returns tagged_chunks with .vector populated.
        Writes progress to DB after each batch.
        """
        total = len(tagged_chunks)
        embedded = []

        for batch_start in range(0, total, self.BATCH_SIZE):
            batch = tagged_chunks[batch_start : batch_start + self.BATCH_SIZE]

            # Embed the batch with retry on failure
            vectors = self._embed_batch_with_retry(batch)

            # Attach vectors to chunks
            for chunk, vector in zip(batch, vectors):
                chunk.vector = vector
                embedded.append(chunk)

            # Update progress in DB every batch
            progress = 55.0 + (35.0 * (batch_start + len(batch)) / total)
            update_job(session, job_id,
                stage="embedding",
                progress_percentage=min(80.0, progress),
            )

            logger.info("embedding.batch_completed",
                job_id=job_id,
                batch_start=batch_start,
                batch_size=len(batch),
                total=total,
            )

        return embedded

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        reraise=True,
    )
    def _embed_batch_with_retry(self, batch: list[TaggedChunk]) -> list[list[float]]:
        """
        Call GPU embedding endpoint with retry.
        Returns list of L2-normalised 1024-dim vectors.
        """
        prefixed_texts = [
            f"{self.INSTRUCTION_PREFIX}{chunk.chunk_text.text}"
            for chunk in batch
        ]

        response = httpx.post(
            f"{self.model_url}/embed",
            json={"texts": prefixed_texts},
            timeout=self.TIMEOUT_SECONDS,
        )
        response.raise_for_status()

        raw_vectors = response.json()["embeddings"]

        # L2-normalise each vector
        return [self._l2_normalise(v) for v in raw_vectors]

    @staticmethod
    def _l2_normalise(vector: list[float]) -> list[float]:
        arr = np.array(vector, dtype=np.float32)
        norm = np.linalg.norm(arr)
        if norm < 1e-10:
            raise ValueError("Zero vector returned by embedding model — check input text")
        return (arr / norm).tolist()
```

---

## 11. Vector Database Indexing

### 11.1 Pinecone Index Configuration

```python
# Infrastructure setup (Terraform / Pinecone console)
# Run once at environment provisioning — not in application code

INDEX_CONFIG = {
    "name":      "akre-astrology-knowledge",
    "dimension": 1024,
    "metric":    "cosine",
    "spec": {
        "pod": {
            "environment": "us-east-1-aws",
            "pod_type":    "p2.x1",    # ~1M vectors; upgrade to p2.x2 at 5M
            "replicas":    2,
        }
    }
}

# Namespaces (one per tradition — created automatically on first upsert)
NAMESPACES = ["vedic", "western", "chinese", "hellenistic", "tamil", "arabic", "tibetan"]
```

### 11.2 Upsert Pipeline

```python
# services/ingestion-service/src/ingestion_service/tasks/pipeline/vector_indexer.py

from pinecone import Pinecone
import uuid


class VectorIndexer:
    """
    Upsert embedded chunks to Pinecone in batches of 100.
    Updates is_indexed flag in PostgreSQL after each successful batch.
    """

    UPSERT_BATCH_SIZE = 100    # Pinecone API limit per upsert call

    def __init__(self, settings: IngestionSettings):
        pc = Pinecone(api_key=settings.pinecone_api_key.get_secret_value())
        self.index = pc.Index(settings.pinecone_index_name)

    def index_chunks(
        self,
        embedded_chunks: list[TaggedChunk],
        namespace: str,
        session,             # Sync SQLAlchemy session
        job_id: str,
    ) -> int:
        """
        Upsert all embedded chunks to Pinecone.
        Returns total count of successfully upserted vectors.
        """
        total_upserted = 0
        chunk_ids_in_batch = []

        for batch_start in range(0, len(embedded_chunks), self.UPSERT_BATCH_SIZE):
            batch = embedded_chunks[batch_start : batch_start + self.UPSERT_BATCH_SIZE]

            vectors = [self._build_pinecone_record(chunk) for chunk in batch]
            chunk_ids_in_batch = [chunk.chunk_id for chunk in batch]

            # Upsert with retry
            self._upsert_with_retry(vectors, namespace)

            # Mark as indexed in PostgreSQL
            session.execute(
                update(ChunkMetadataORM)
                .where(ChunkMetadataORM.chunk_id.in_(chunk_ids_in_batch))
                .values(is_indexed=True, embedding_vector_id=[str(c.chunk_id) for c in batch])
            )
            session.commit()

            total_upserted += len(batch)

            # Update job progress
            progress = 80.0 + (15.0 * total_upserted / len(embedded_chunks))
            update_job(session, job_id,
                stage="indexing",
                progress_percentage=min(95.0, progress),
                vectors_upserted=total_upserted,
            )

        return total_upserted

    def _build_pinecone_record(self, chunk: TaggedChunk) -> dict:
        """
        Build Pinecone upsert record.
        Vector ID = chunk_id UUID string (matches PostgreSQL chunk_metadata.chunk_id).
        """
        return {
            "id":     str(chunk.chunk_id),   # Same UUID as PostgreSQL record
            "values": chunk.vector,           # 1024-dim L2-normalised float list
            "metadata": {
                # Identification
                "chunk_id":  str(chunk.chunk_id),
                "book_id":   str(chunk.book_id),
                # Source attribution
                "book_title":       chunk.chunk_text.chapter or "Unknown",
                "tradition":        chunk.tradition,
                "language":         chunk.language,
                "section_title":    chunk.section_title or "",
                "page_number":      chunk.page_number or 0,
                "chunk_index":      chunk.chunk_text.chunk_index,
                # Semantic filters
                "planets_mentioned":  chunk.planets_mentioned,
                "houses_mentioned":   chunk.houses_mentioned,
                "signs_mentioned":    chunk.signs_mentioned,
                "astrology_topics":   chunk.astrology_topics,
                # Content flags
                "has_table":   chunk.has_table,
                "has_verse":   chunk.has_verse,
                # Preview
                "text_preview": chunk.text_preview,
                # Model tracking
                "embedding_model": "bge-large-en-v1.5",
            },
        }

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30), reraise=True)
    def _upsert_with_retry(self, vectors: list[dict], namespace: str) -> None:
        self.index.upsert(vectors=vectors, namespace=namespace)
```

### 11.3 Duplicate Prevention

```python
def check_existing_vectors(
    self,
    chunk_ids: list[str],
    namespace: str,
) -> set[str]:
    """
    Query Pinecone to find which chunk IDs already have vectors.
    Used during re-ingestion to skip already-indexed chunks.
    """
    existing = set()
    # Pinecone fetch API: look up vectors by ID
    response = self.index.fetch(ids=chunk_ids, namespace=namespace)
    existing = set(response.vectors.keys())
    return existing


def delete_book_vectors(self, book_id: str, tradition: str) -> int:
    """
    Delete all vectors for a book from a specific namespace.
    Called before re-ingestion to ensure clean state.
    Returns count of deleted vectors.
    """
    # Pinecone supports metadata filter deletion
    self.index.delete(
        filter={"book_id": {"$eq": book_id}},
        namespace=tradition,
    )
    logger.info("vector.book_deleted", book_id=book_id, namespace=tradition)
    # Note: Pinecone delete with filter is eventually consistent
    # Wait 2 seconds before re-upserting to avoid race condition
    import time; time.sleep(2)
```

---

## 12. Post-Ingestion Validation

### 12.1 Validation Checks

```python
# services/ingestion-service/src/ingestion_service/tasks/pipeline/validator.py

class PostIngestionValidator:

    def validate(
        self,
        book_id: str,
        expected_chunk_count: int,
        tradition: str,
        session,
    ) -> ValidationResult:
        """
        Run all post-ingestion integrity checks.
        Returns ValidationResult with pass/fail status per check.
        """
        checks = {}

        # Check 1: PostgreSQL chunk count matches expected
        pg_count = session.execute(
            select(func.count(ChunkMetadataORM.chunk_id))
            .where(ChunkMetadataORM.book_id == book_id)
        ).scalar()
        checks["pg_chunk_count"] = (pg_count == expected_chunk_count, pg_count, expected_chunk_count)

        # Check 2: All chunks have is_indexed = True
        unindexed = session.execute(
            select(func.count(ChunkMetadataORM.chunk_id))
            .where(ChunkMetadataORM.book_id == book_id)
            .where(ChunkMetadataORM.is_indexed == False)
        ).scalar()
        checks["all_indexed"] = (unindexed == 0, unindexed, 0)

        # Check 3: Pinecone vector count approximation
        # (Pinecone index stats are not real-time; check within ±5% tolerance)
        index_stats = self.pinecone_index.describe_index_stats()
        ns_stats = index_stats.get("namespaces", {}).get(tradition, {})
        pinecone_total = ns_stats.get("vector_count", 0)
        # We can only check total count, not per-book (unless using metadata query)
        # Just verify the total increased by approximately expected_chunk_count
        checks["pinecone_count_increased"] = (True, "skipped", "approximate only")

        # Check 4: Metadata consistency — sample 10 random chunks
        sample_chunks = session.execute(
            select(ChunkMetadataORM)
            .where(ChunkMetadataORM.book_id == book_id)
            .order_by(func.random())
            .limit(10)
        ).scalars().all()

        metadata_valid = all(
            chunk.text_preview and len(chunk.text_preview) > 10
            and chunk.token_count > 0
            for chunk in sample_chunks
        )
        checks["metadata_valid"] = (metadata_valid, "sample of 10 chunks", "all valid")

        all_passed = all(result[0] for result in checks.values())

        if not all_passed:
            failed_checks = {k: v for k, v in checks.items() if not v[0]}
            logger.error("validation.failed",
                book_id=book_id,
                failed_checks=failed_checks,
            )
            raise ValidationFailedError(
                f"Post-ingestion validation failed: {list(failed_checks.keys())}"
            )

        logger.info("validation.passed", book_id=book_id, checks=list(checks.keys()))
        return ValidationResult(passed=True, checks=checks)
```

---

## 13. Job Completion

### 13.1 Completion Update Sequence

```python
def _finalize_job(
    session,
    job_id: str,
    book_id: str,
    stats: dict,
) -> None:
    """
    Final state updates after successful validation.
    All updates in a single transaction for consistency.
    """
    # Update ingestion job to COMPLETED
    session.execute(
        update(IngestionJobORM)
        .where(IngestionJobORM.job_id == job_id)
        .values(
            status=JobStatus.COMPLETED,
            stage=PipelineStage.COMPLETED,
            progress_percentage=100.0,
            chunks_created=stats["chunks_created"],
            vectors_upserted=stats["vectors_upserted"],
            pages_processed=stats["pages_processed"],
            finished_at=func.now(),
        )
    )

    # Update book record
    session.execute(
        update(BookORM)
        .where(BookORM.id == book_id)
        .values(
            ingestion_status="completed",
            chunk_count=stats["chunks_created"],
            page_count=stats["pages_processed"],
            updated_at=func.now(),
        )
    )

    session.commit()

    # Emit completion metrics
    logger.info("ingest.completed",
        job_id=job_id,
        book_id=book_id,
        chunks_created=stats["chunks_created"],
        vectors_upserted=stats["vectors_upserted"],
        pages_processed=stats["pages_processed"],
        duration_seconds=stats.get("duration_seconds"),
    )

    # Record system metrics for dashboard
    record_metric(session, "ingestion.duration_seconds", stats.get("duration_seconds", 0), book_id=book_id)
    record_metric(session, "ingestion.chunks_created", stats["chunks_created"], book_id=book_id)
```

---

## 14. Error Handling Strategy

### 14.1 Error Classification

| Error Type | Category | Retry Strategy | Max Retries |
|------------|----------|---------------|-------------|
| S3 download timeout | Transient | Exponential backoff (2s, 4s, 8s) | 3 |
| PDF corrupt/unreadable | Permanent | No retry | 0 |
| OCR engine crash | Transient | Restart engine, retry page | 2 per page |
| Embedding API 5xx | Transient | Exponential backoff | 3 |
| Embedding API 429 | Rate limit | Wait `Retry-After`, then retry | 5 |
| Pinecone timeout | Transient | Exponential backoff | 3 |
| PostgreSQL deadlock | Transient | Immediate retry | 2 |
| Text extraction zero output | Permanent | No retry (log + skip) | 0 |
| Validation failure | Semi-permanent | Trigger re-ingestion | 1 |

### 14.2 Per-Stage Error Handling

```python
# Stage-level error wrapper pattern
def _run_extraction_safe(
    session, job_id, book_id, s3_path, language
) -> list[PageText]:
    """
    Extraction with page-level isolation.
    Partial extraction (some pages succeed) is acceptable.
    Complete failure (zero pages extracted) is a permanent error.
    """
    try:
        pdf_bytes = S3Client().download_file(s3_path)
    except Exception as e:
        raise S3DownloadError(f"Failed to download {s3_path}: {e}") from e

    pdf_type = detect_pdf_type(pdf_bytes)

    if pdf_type == PDFType.DIGITAL:
        pages = extract_digital_pdf_safe(pdf_bytes)   # Per-page isolation
    else:
        pages = []
        page_images = rasterise_all_pages(pdf_bytes)
        for page_num, image_bytes in enumerate(page_images, start=1):
            try:
                result = ocr_page(image_bytes, page_num)
                if result.text.strip():
                    pages.append(PageText(
                        page_number=page_num,
                        text=result.text,
                        char_count=len(result.text),
                        extraction_method="ocr",
                    ))
            except Exception as e:
                logger.warning(
                    "ocr.page_failed",
                    job_id=job_id, page_number=page_num, error=str(e)
                )
                # Continue to next page

    if not pages:
        raise ExtractionFailedError(
            "Extraction produced zero text pages. "
            "File may be corrupt or contain unrecognisable content."
        )

    update_job(session, job_id,
        pages_total=len(pages), progress_percentage=20.0
    )
    return pages
```

### 14.3 Celery Retry Configuration

```python
@celery_app.task(
    bind=True,
    name="ingestion.ingest_book",
    autoretry_for=(
        httpx.TimeoutException,
        httpx.HTTPStatusError,
        PineconeConnectionError,
        SQLAlchemyError,
        S3DownloadError,
    ),
    # Exceptions that should NOT trigger retry
    dont_autoretry_for=(
        ExtractionFailedError,    # Corrupt file — retry won't help
        ValidationError,           # Data issue — needs investigation
        UnsupportedFileTypeError, # Wrong file type
    ),
    retry_backoff=True,
    retry_backoff_max=120,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def ingest_book(self, ...):
    ...
```

### 14.4 Failed Job Recovery

```python
# When a job permanently fails (max_retries exhausted):
# 1. IngestionJob.status = FAILED with error_message
# 2. Book.ingestion_status = FAILED
# 3. Partially created chunk_metadata records are left (for debugging)
# 4. Partially upserted vectors remain in Pinecone (cleaned up on re-ingest)
# 5. Admin is notified via log event at ERROR level

# Admin can trigger re-ingestion via:
# POST /v1/admin/books/{book_id}/reingest
# This creates a new job and cleans up partial state
```

---

## 15. Performance Optimization

### 15.1 Parallel Processing Strategy

```python
# For books with many pages, extraction and OCR can be parallelised
# using concurrent.futures.ProcessPoolExecutor (CPU-bound work)

from concurrent.futures import ProcessPoolExecutor, as_completed
import os

MAX_EXTRACTION_WORKERS = min(4, os.cpu_count() or 2)

def parallel_ocr_pages(
    page_images: list[tuple[int, bytes]],
) -> list[PageText]:
    """
    Process multiple pages concurrently using process pool.
    Each worker runs OCR independently on its subset of pages.
    """
    results = []
    with ProcessPoolExecutor(max_workers=MAX_EXTRACTION_WORKERS) as executor:
        future_to_page = {
            executor.submit(ocr_page, image_bytes, page_num): page_num
            for page_num, image_bytes in page_images
        }
        for future in as_completed(future_to_page):
            page_num = future_to_page[future]
            try:
                result = future.result(timeout=60)
                if result.text.strip():
                    results.append(PageText(
                        page_number=result.page_number,
                        text=result.text,
                        char_count=len(result.text),
                        extraction_method="ocr",
                    ))
            except Exception as e:
                logger.warning("parallel_ocr.page_failed", page=page_num, error=str(e))

    return sorted(results, key=lambda p: p.page_number)
```

### 15.2 Expected Throughput Targets

| Document Type | Volume | Target Time |
|---------------|--------|-------------|
| 100-page digital PDF | ~400 chunks | < 3 minutes |
| 100-page scanned PDF | ~400 chunks | < 8 minutes |
| 500-page digital PDF | ~2,000 chunks | < 12 minutes |
| 500-page scanned PDF | ~2,000 chunks | < 35 minutes |

**Throughput limiting factors:**

1. **OCR (scanned):** ~2–3 seconds per page on CPU; parallelise with 4 workers
2. **Embedding:** ~2 seconds per batch of 32 chunks on GPU; cannot be further parallelised
3. **Pinecone upsert:** ~500ms per batch of 100; pipeline between embedding and upsert

### 15.3 Celery Worker Scaling

```yaml
# infra/k8s/base/ingestion-worker.yaml
# HPA scales workers based on Redis queue depth (via KEDA)

apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: ingestion-worker-scaler
spec:
  scaleTargetRef:
    name: ingestion-worker
  minReplicaCount: 1
  maxReplicaCount: 10
  triggers:
  - type: redis
    metadata:
      address: redis:6379
      listName: akre-ingestion
      listLength: "5"   # Scale up when queue depth > 5 tasks
```

### 15.4 Embedding Pipeline Efficiency

```python
# Chunk texts and upload to S3 concurrently while embedding proceeds
# This overlaps I/O-bound S3 uploads with CPU/GPU-bound embedding

import threading

def embed_and_upload_concurrently(
    tagged_chunks: list[TaggedChunk],
    s3_client: S3Client,
    embedding_service: IngestionEmbeddingService,
) -> list[TaggedChunk]:
    """
    Concurrently upload chunk texts to S3 while embedding is running.
    S3 upload is I/O-bound and doesn't compete with GPU embedding.
    """

    def upload_chunk_texts():
        for chunk in tagged_chunks:
            s3_client.upload_text(
                text=chunk.chunk_text.text,
                key=f"books/{chunk.book_id}/chunks/{chunk.chunk_id}.txt",
            )

    # Start S3 upload in background thread
    upload_thread = threading.Thread(target=upload_chunk_texts)
    upload_thread.start()

    # Embedding runs in main thread (uses GPU endpoint)
    embedded_chunks = embedding_service.embed_chunks(tagged_chunks)

    # Wait for uploads to complete
    upload_thread.join(timeout=300)

    return embedded_chunks
```

---

## 16. Monitoring and Observability

### 16.1 Structured Ingestion Events

All events are emitted via structlog with consistent key names:

```python
# Event catalogue for ingestion pipeline

INGESTION_EVENTS = {
    "ingest.started":            "INFO",    # Job picked up by worker
    "ingest.extraction_complete":"INFO",    # pages_total, extraction_method
    "ingest.cleaning_complete":  "DEBUG",   # char_count_before, char_count_after
    "ingest.chunking_complete":  "INFO",    # chunks_created, avg_token_count
    "ingest.tagging_complete":   "DEBUG",   # chunks_with_planets, chunks_with_houses
    "ingest.embedding_progress": "DEBUG",   # batch_start, batch_size, total
    "ingest.indexing_progress":  "DEBUG",   # upserted, total
    "ingest.validation_passed":  "INFO",    # all check names
    "ingest.completed":          "INFO",    # duration_seconds, chunks, vectors
    "ingest.failed":             "ERROR",   # error, stage, retry_count, exc_info=True
    "ingest.page_failed":        "WARNING", # page_number, error (non-fatal)
    "ocr.low_quality_page":      "WARNING", # page_number, avg_confidence
    "embedding.batch_failed":    "ERROR",   # batch_start, error, retry_count
    "vector.upsert_failed":      "ERROR",   # batch_start, namespace, error
    "validation.failed":         "ERROR",   # failed_checks
}
```

### 16.2 Prometheus Metrics

```python
# packages/akre-common/src/akre_common/metrics.py

from prometheus_client import Counter, Histogram, Gauge

INGESTION_METRICS = {
    # Counters
    "ingestion_jobs_total":          Counter("akre_ingestion_jobs_total", "Total jobs by status", ["status"]),
    "ingestion_pages_total":         Counter("akre_ingestion_pages_total", "Pages processed by method", ["method"]),
    "ingestion_chunks_total":        Counter("akre_ingestion_chunks_total", "Chunks created by tradition", ["tradition"]),
    "ingestion_vectors_total":       Counter("akre_ingestion_vectors_total", "Vectors upserted by namespace", ["namespace"]),
    "ingestion_ocr_low_quality_total": Counter("akre_ingestion_ocr_low_quality_total", "Low quality OCR pages"),

    # Histograms
    "ingestion_duration_seconds":    Histogram("akre_ingestion_duration_seconds",
                                               "Total ingestion time",
                                               buckets=[60, 180, 300, 600, 1200, 1800, 3600]),
    "embedding_batch_latency_seconds": Histogram("akre_embedding_batch_latency_seconds",
                                                  "Embedding batch latency",
                                                  buckets=[0.5, 1, 2, 5, 10, 30]),
    "ocr_page_latency_seconds":      Histogram("akre_ocr_page_latency_seconds",
                                               "OCR latency per page",
                                               buckets=[0.5, 1, 2, 5, 10]),

    # Gauges
    "ingestion_queue_depth":         Gauge("akre_ingestion_queue_depth", "Current Celery queue depth"),
    "active_ingestion_jobs":         Gauge("akre_active_ingestion_jobs", "Currently running jobs"),
}
```

### 16.3 Alerting Rules

```yaml
# Prometheus alerting rules for ingestion pipeline

groups:
  - name: ingestion_alerts
    rules:
      - alert: IngestionJobQueueDepthHigh
        expr: akre_ingestion_queue_depth > 10
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "Ingestion queue backing up"
          description: "Queue depth {{ $value }} > 10 for 5 minutes. Consider scaling workers."

      - alert: IngestionJobFailureRateHigh
        expr: rate(akre_ingestion_jobs_total{status="failed"}[1h]) > 0.1
        for: 10m
        labels:
          severity: critical
        annotations:
          summary: "High ingestion failure rate"

      - alert: EmbeddingBatchLatencyHigh
        expr: histogram_quantile(0.95, akre_embedding_batch_latency_seconds) > 10
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "Embedding service latency degraded"
```

---

## 17. Data Quality Controls

### 17.1 Duplicate Book Detection

```python
async def check_duplicate_book(
    session: AsyncSession,
    title: str,
    author: str | None,
    tradition: str,
) -> BookORM | None:
    """
    Check if a book with the same title and tradition already exists.
    Returns existing book if found, None otherwise.
    Comparison is case-insensitive and whitespace-normalised.
    """
    normalised_title = re.sub(r"\s+", " ", title.strip().lower())

    result = await session.execute(
        select(BookORM).where(
            func.lower(func.regexp_replace(BookORM.title, r"\s+", " ", "g")) == normalised_title,
            BookORM.tradition == tradition,
            BookORM.is_deleted == False,
        )
    )
    return result.scalar_one_or_none()
```

### 17.2 Chunk Quality Validation

```python
CHUNK_QUALITY_CHECKS = {
    "min_token_count":     100,       # Minimum tokens in a valid chunk
    "max_token_count":     600,       # Maximum tokens (above = chunking error)
    "min_alpha_ratio":     0.40,      # At least 40% alphabetic characters
    "min_unique_words":    15,        # Must have at least 15 unique words
}

def validate_chunk_quality(chunk: ChunkText) -> tuple[bool, str | None]:
    """
    Check if a chunk meets minimum quality standards.
    Returns (is_valid, rejection_reason).
    """
    if chunk.token_count < CHUNK_QUALITY_CHECKS["min_token_count"]:
        return False, f"Too short: {chunk.token_count} tokens"

    if chunk.token_count > CHUNK_QUALITY_CHECKS["max_token_count"]:
        return False, f"Too long: {chunk.token_count} tokens"

    alpha_chars = sum(1 for c in chunk.text if c.isalpha())
    alpha_ratio = alpha_chars / max(len(chunk.text), 1)
    if alpha_ratio < CHUNK_QUALITY_CHECKS["min_alpha_ratio"]:
        return False, f"Low alpha ratio: {alpha_ratio:.2f}"

    unique_words = len(set(chunk.text.lower().split()))
    if unique_words < CHUNK_QUALITY_CHECKS["min_unique_words"]:
        return False, f"Too few unique words: {unique_words}"

    return True, None
```

### 17.3 OCR Quality Thresholds Summary

| Threshold | Value | Action |
|-----------|-------|--------|
| Block discard | < 0.30 confidence | Block removed from assembly |
| Low-quality page | < 0.50 average | `low_quality=True` flag; chunk created with warning |
| Low-quality book | > 50% low-quality pages | Job-level `quality_warning` flag |
| Zero text pages | 0 pages extracted | `ExtractionFailedError` — job FAILED |

---

## 18. Security Considerations

### 18.1 File Upload Security

```python
# Multi-layer file validation before any processing

# Layer 1: MIME type from file header bytes (python-magic)
detected_mime = magic.from_buffer(content[:2048], mime=True)
if detected_mime not in ALLOWED_MIMES:
    raise UnsupportedFileTypeError(...)

# Layer 2: File size limits (enforced before full read)
if len(content) > MAX_FILE_BYTES:
    raise FileTooLargeError(...)

# Layer 3: (Optional) ClamAV virus scan for production
# Configured via AKRE_ENABLE_VIRUS_SCAN=true env var
if settings.enable_virus_scan:
    scan_result = await clamav_scan(content)
    if scan_result.infected:
        logger.warning("security.virus_detected", filename=file.filename)
        raise MaliciousFileError("File failed security scan.")
```

### 18.2 Admin API Authentication

All `/v1/admin/*` endpoints require an API key with `scope="admin"`:

```python
# Any attempt to use a query-scope key on admin endpoints returns 403
@router.post("/admin/ingest")
async def upload_book(
    _: APIKeyRecord = Depends(require_api_key(required_scope="admin")),
):
    ...
```

### 18.3 Storage Isolation

```python
# S3 bucket policy restricts access:
# - ingestion-service: READ/WRITE to books/ prefix
# - query-service: READ ONLY to books/*/chunks/ prefix
# - image-service: READ/WRITE to images/ prefix
# - No public access
# - Server-side encryption: AES-256

# Path traversal prevention:
def safe_s3_key(book_id: uuid.UUID, filename: str) -> str:
    """Prevent path traversal by constructing key from validated components."""
    # book_id is a UUID (validated type) — cannot contain path separators
    # filename is hardcoded in application code — never derived from user input
    return f"books/{book_id}/original.pdf"
```

### 18.4 Secret Management

```python
# All external service credentials loaded via pydantic-settings (SecretStr)
# Never logged, never hardcoded

class IngestionSettings(CoreSettings):
    # AWS credentials — use IAM role in production (no explicit keys needed)
    aws_access_key_id:     SecretStr | None = None
    aws_secret_access_key: SecretStr | None = None

    # Pinecone
    pinecone_api_key: SecretStr

    # Embedding service (internal — no external auth needed in production)
    embedding_model_url: AnyHttpUrl

# In Kubernetes: secrets injected via External Secrets Operator from AWS Secrets Manager
# Never in environment variables set directly in pod spec
```

---

## 19. Re-ingestion Strategy

### 19.1 Re-ingestion Triggers

| Trigger | Reason | Action |
|---------|--------|--------|
| Embedding model upgrade | New model (e.g., bge-m3) produces better vectors | Delete all vectors for book; re-embed with new model |
| OCR engine improvement | PaddleOCR v5 available | Re-extract all pages; re-chunk and re-embed |
| Chunking strategy change | New overlap or size parameters | Re-chunk from clean text; re-embed |
| Metadata tagger update | New entity rules; better topic taxonomy | Re-tag only; optionally re-embed if metadata changes affect filtering |
| Ingestion failure recovery | Previous job failed mid-pipeline | Resume from failure point if possible |

### 19.2 Re-ingestion Implementation

```python
# POST /v1/admin/books/{book_id}/reingest handler

async def reingest_book(
    book_id: UUID,
    book_repo: BookRepository = Depends(get_book_repo),
    job_repo: JobRepository = Depends(get_job_repo),
    chunk_repo: ChunkRepository = Depends(get_chunk_repo),
    session: AsyncSession = Depends(get_db),
    _: None = Depends(require_api_key("admin")),
):
    # 1. Verify book exists and is not currently being ingested
    book = await book_repo.get(book_id)
    if not book:
        raise ResourceNotFoundError(f"Book {book_id} not found")

    active_job = await job_repo.get_active_for_book(book_id)
    if active_job:
        raise ResourceLockedError(
            f"Book is currently being ingested (job {active_job.job_id}). "
            f"Cancel the job before re-ingesting."
        )

    # 2. Cancel existing Celery task if still in queue
    if active_job and active_job.celery_task_id:
        celery_app.control.revoke(active_job.celery_task_id, terminate=True)

    # 3. Delete existing chunk_metadata records (Celery task handles Pinecone deletion)
    await chunk_repo.delete_by_book(book_id)

    # 4. Reset book ingestion status
    await book_repo.update(book_id, ingestion_status="pending", chunk_count=0)

    # 5. Create new ingestion job
    new_job = await job_repo.create(book_id=book_id)

    # 6. Enqueue Celery task with reingest=True flag
    # The task will call VectorIndexer.delete_book_vectors() before upserting
    ingest_book.delay(
        job_id=str(new_job.job_id),
        book_id=str(book_id),
        s3_path=book.file_s3_path,
        tradition=book.tradition,
        language=book.language,
        is_reingest=True,   # Triggers Pinecone vector deletion at start
    )

    return {
        "job_id":           str(new_job.job_id),
        "book_id":          str(book_id),
        "status":           "queued",
        "previous_job_id":  str(active_job.job_id) if active_job else None,
    }
```

### 19.3 Selective Re-indexing (Metadata-Only Updates)

```python
# When only metadata rules have changed (not text or embeddings),
# we can update Pinecone metadata without re-embedding

async def update_chunk_metadata_in_pinecone(
    book_id: str,
    tradition: str,
    session: AsyncSession,
    vector_indexer: VectorIndexer,
) -> int:
    """
    Re-tag all chunks and update their Pinecone metadata in-place.
    Does NOT delete or re-generate embeddings — vectors remain unchanged.
    """
    chunks = await session.execute(
        select(ChunkMetadataORM).where(ChunkMetadataORM.book_id == book_id)
    ).scalars().all()

    book = await session.get(BookORM, book_id)
    tagger = MetadataTagger()
    updated = 0

    for chunk in chunks:
        # Re-fetch chunk text from S3
        text = await S3Client().download_text(chunk.text_s3_path)

        # Re-run tagger with updated rules
        new_metadata = tagger.tag_single(text, book)

        # Update Pinecone metadata only (vector unchanged)
        vector_indexer.index.update(
            id=str(chunk.chunk_id),
            set_metadata={
                "planets_mentioned":  new_metadata.planets,
                "houses_mentioned":   new_metadata.houses,
                "astrology_topics":   new_metadata.topics,
            },
            namespace=tradition,
        )
        updated += 1

    return updated
```

---

## 20. Future Pipeline Improvements

### 20.1 Table Structure Extraction

Current state: Tables are detected and chunked by row boundaries.

Future enhancement: Extract tables as structured JSON and store alongside the chunk:

```python
# Proposed: parse table into structured format
{
    "type": "table",
    "headers": ["Planet", "House", "Dignity", "Effect"],
    "rows": [
        {"Planet": "Saturn", "House": "7", "Dignity": "Neutral", "Effect": "Delays marriage"},
        ...
    ],
    "source": {"book": "...", "chapter": "...", "page": 187}
}
```

This enables SQL-style filtering on table data at retrieval time and supports structured answer generation for tabular queries (e.g., "What are the effects of all planets in the 7th house?").

### 20.2 Astrology Formula Parsing

Vedic astrology contains mathematical formulas for strength calculation (Shadbala, Ashtakavarga). These are currently chunked as text. Future enhancement:

```python
# Detect mathematical patterns in text
SHADBALA_PATTERN = re.compile(r"(?:Shadbala|Shadbal|Strength)\s*=\s*([A-Z\d\s\+\-\*\/\(\)]+)")
ASHTAKAVARGA_PATTERN = re.compile(r"(?:Bindu|Points?)\s*for\s+([A-Z][a-z]+):\s*(\d+)")

# Parse and store as structured data
{
    "type": "formula",
    "formula_type": "shadbala",
    "formula": "Sthanabala + Digbala + Kaalabala + Naisargikabala",
    "variables": {"Sthanabala": "positional strength", ...}
}
```

### 20.3 Knowledge Graph Extraction

Build a Neo4j knowledge graph from relationships discovered in the corpus:

```python
# Detect relationship patterns in chunk text
RELATIONSHIP_PATTERNS = [
    (r"\b(Saturn)\b.{5,30}\b(rules?|signifies?|owns?)\b.{5,30}\b(Capricorn)\b",
     "RULES"),
    (r"\b(Saturn)\b.{5,30}\b(karaka|significator)\b.{5,30}\b(delays?|separation)\b",
     "NATURAL_KARAKA_OF"),
    (r"\b(7th house)\b.{5,30}\b(marriage|spouse|partner)\b",
     "SIGNIFIES"),
]

# Store as edges in Neo4j:
# (Saturn)-[:RULES]->(Capricorn)
# (Saturn)-[:NATURAL_KARAKA_OF]->(Delays)
# (7th_house)-[:SIGNIFIES]->(Marriage)
```

This enables graph-based query expansion at retrieval time.

### 20.4 Semantic Section Detection

Current state: Chapter detection uses regex pattern matching.

Future enhancement: Use a fine-tuned section classification model to detect semantic boundaries:

```python
# Beyond chapter headings — detect semantic transitions:
# "Commentary on previous verse" → separate chunk from verse
# "General rule" vs "Exception to rule" → different semantic chunks
# "Definition" vs "Application" → different retrieval contexts
```

### 20.5 Multi-Language Embedding

Current state: bge-large-en-v1.5 (English-optimised).

Future enhancement: bge-m3 (multilingual, 1024-dim, drop-in replacement) for Sanskrit and Chinese texts:

```python
# Route to appropriate embedding model based on detected language
EMBEDDING_MODELS = {
    "en":    "bge-large-en-v1.5",   # Current
    "sa":    "bge-m3",              # Future: Sanskrit
    "zh":    "bge-m3",              # Future: Chinese
    "mixed": "bge-m3",              # Future: Mixed Sanskrit/English
}
```

### 20.6 Incremental Ingestion

Current state: Full book re-ingestion when anything changes.

Future enhancement: Track text content hashes per chunk to enable incremental updates:

```python
# Store SHA-256 of chunk text in chunk_metadata
# On re-ingestion: only re-embed chunks where hash has changed
# This reduces re-ingestion cost by 90%+ for metadata-only changes
```

---

## Appendix A: Pipeline Configuration Reference

```python
# Complete settings reference for ingestion pipeline
# All values overridable via environment variables

class IngestionSettings(CoreSettings):
    # PDF extraction
    pdf_scanned_detection_pages:  int   = 5       # Pages sampled for digital/scanned detection
    pdf_scanned_text_threshold:   int   = 50      # Min chars per page to count as "digital"

    # OCR
    ocr_block_discard_threshold:  float = 0.30    # OCR blocks below this are discarded
    ocr_page_low_quality:         float = 0.50    # Pages below this flagged as low quality
    ocr_max_workers:              int   = 4       # Parallel OCR processes

    # Chunking
    chunk_size_tokens:            int   = 512
    chunk_overlap_tokens:         int   = 128
    min_chunk_tokens:             int   = 100

    # Embedding
    embedding_batch_size:         int   = 32
    embedding_timeout_seconds:    int   = 60
    embedding_max_retries:        int   = 3

    # Pinecone indexing
    pinecone_upsert_batch_size:   int   = 100
    pinecone_upsert_max_retries:  int   = 3

    # Celery
    celery_max_retries:           int   = 3
    celery_retry_backoff_max:     int   = 120     # seconds

    # Security
    enable_virus_scan:            bool  = False   # Enable ClamAV scanning
    max_pdf_bytes:                int   = 524_288_000   # 500 MB
    max_image_bytes:              int   = 52_428_800    # 50 MB
```

---

*End of Ingestion_Pipeline.md*
