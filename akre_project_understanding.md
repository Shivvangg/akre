# AKRE — Astrology Knowledge Retrieval Engine

## Complete Functional & Technical Understanding

---

## 1. What is AKRE?

AKRE (**Astrology Knowledge Retrieval Engine**) is a **backend-only REST API** that answers astrology questions by retrieving and synthesising information exclusively from a curated corpus of ingested classical and modern astrology books. It is **not** a general-purpose AI chatbot — it is a **knowledge retrieval system** where every answer must be traceable to a specific passage in the indexed book corpus.

> [!IMPORTANT]
> **Core Promise:** Zero hallucination. Every answer is grounded in retrieved source texts with explicit citations. If the knowledge base doesn't contain the answer, the system returns a fixed fallback phrase rather than guessing.

---

## 2. Functional Overview

### 2.1 What AKRE Does (User-Facing Capabilities)

| Capability | Description |
|------------|-------------|
| **Text Query Answering** | Users submit natural language astrology questions (e.g., *"What does Saturn in the 7th house indicate for marriage?"*) and receive grounded, cited answers |
| **Image Query Answering** | Users upload images of astrology charts/text → OCR extracts text → RAG pipeline answers the question |
| **Metadata Filtering** | Queries can be filtered by tradition (Vedic, Western, Chinese, Hellenistic, etc.), planet, house, zodiac sign, topic, or specific book |
| **Source Attribution** | Every answer includes the source book title, chapter, page number, and a text preview of the source passage |
| **Confidence Scoring** | Answers carry a confidence level: `high`, `medium`, `low`, or `not_found` |
| **Graceful Fallback** | When the knowledge base lacks the answer, a fixed phrase is returned — the LLM is never called |
| **Book Ingestion** | Admins upload PDF books (digital or scanned manuscripts), which are automatically processed into searchable knowledge |
| **Job Tracking** | Admins can track the progress of book ingestion in real-time (stage, percentage, pages processed, chunks created) |
| **Knowledge Base Management** | Admins can list, view, delete, and re-ingest books |
| **API Key Management** | Admins can create, list, and revoke API keys with scoped permissions |

### 2.2 What AKRE Does NOT Do

- ❌ No birth chart calculation or transits
- ❌ No personalised horoscopes
- ❌ No multi-turn conversational memory
- ❌ No astrology predictions or forecasts
- ❌ No frontend/UI — it is a pure backend API
- ❌ No WebSockets or streaming (v1)

### 2.3 Supported Astrology Traditions

| Tradition | Namespace | Example Books |
|-----------|-----------|---------------|
| Vedic/Jyotish | `vedic` | Brihat Parasara Hora Shastra, Jataka Parijata, Phala Deepika |
| Western/Tropical | `western` | Ptolemy's Tetrabiblos, Lilly's Christian Astrology |
| Chinese/Four Pillars | `chinese` | Zi Wei Dou Shu, Ba Zi classics |
| Hellenistic | `hellenistic` | Vettius Valens, Firmicus Maternus |
| Tamil | `tamil` | Tamil astrology texts |
| Arabic | `arabic` | Arabic astrology texts |
| Tibetan | `tibetan` | Tibetan astrology texts |

---

## 3. Technical Architecture

### 3.1 High-Level System Diagram

```mermaid
graph TB
    subgraph "External Consumers"
        C1[Mobile Apps]
        C2[Third-party Integrations]
        C3[Admin Tools]
    end
    
    subgraph "API Gateway"
        GW[AWS API Gateway / Kong]
    end
    
    subgraph "FastAPI Microservices"
        QS["query_service<br/>(port 8001)"]
        IS["image_service<br/>(port 8002)"]
        INS["ingestion_service<br/>(port 8003)"]
    end
    
    subgraph "Core Libraries"
        RAG["rag/ - RAG Pipeline"]
        REPO["repositories/ - DB Access"]
        CORE["core/ - Shared Infra"]
    end
    
    subgraph "Workers"
        CW["Celery Worker<br/>(ingestion pipeline)"]
    end
    
    subgraph "Infrastructure"
        PG[(PostgreSQL)]
        PC[(Pinecone)]
        RD[(Redis)]
        S3[(AWS S3)]
        GPU["GPU Endpoint<br/>(Embeddings + Reranker)"]
        OAI["OpenAI GPT-4o"]
    end
    
    C1 & C2 --> GW
    C3 --> GW
    GW --> QS & IS & INS
    
    QS --> RAG
    IS --> RAG
    RAG --> REPO
    RAG --> PC
    RAG --> RD
    RAG --> GPU
    RAG --> OAI
    
    INS --> S3
    INS --> REPO
    INS -->|Celery task| RD
    RD -->|Picks up| CW
    
    CW --> S3
    CW --> PG
    CW --> PC
    CW --> GPU
    
    REPO --> PG
```

### 3.2 Technology Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **API Framework** | FastAPI (Python, async) | REST API endpoints |
| **Task Queue** | Celery + Redis (broker & backend) | Async book ingestion processing |
| **Relational DB** | PostgreSQL | Source of truth for books, jobs, chunks, query logs, API keys |
| **Vector DB** | Pinecone (prod) / Qdrant (dev) | Semantic similarity search over chunk embeddings |
| **Cache** | Redis | Embedding cache (query embeddings, TTL 1 hour) |
| **Object Storage** | AWS S3 | PDF storage, page images, chunk text files |
| **Embedding Model** | BAAI/bge-large-en-v1.5 (1024-dim, self-hosted GPU) | Text-to-vector conversion |
| **Reranker** | Cross-encoder model (GPU hosted) | Second-pass precision scoring |
| **LLM** | OpenAI GPT-4o (temperature=0.1) | Answer generation from retrieved context |
| **OCR** | PaddleOCR PP-OCRv4 + OpenCV | Scanned document text extraction |
| **PDF Extraction** | PyMuPDF + pdfplumber | Digital PDF text extraction |
| **Chunking** | LangChain RecursiveCharacterTextSplitter + tiktoken | Token-based text chunking |
| **ORM** | SQLAlchemy (async) | Database access layer |
| **Migrations** | Alembic | Schema version control |
| **Config** | Pydantic Settings | Typed configuration from environment |
| **Logging** | structlog (JSON) | Structured observability |

### 3.3 Three Microservices

```
┌──────────────────────────┐ ┌──────────────────────────┐ ┌──────────────────────────┐
│     query_service        │ │     image_service        │ │   ingestion_service      │
│     Port: 8001           │ │     Port: 8002           │ │     Port: 8003           │
│                          │ │                          │ │                          │
│  POST /v1/query          │ │  POST /v1/query/image    │ │  POST /v1/admin/ingest   │
│  GET  /v1/query/{id}     │ │  GET  /v1/health         │ │  GET  /v1/admin/jobs/{id}│
│  GET  /v1/health         │ │  GET  /v1/health/ready   │ │  GET  /v1/admin/books    │
│  GET  /v1/health/ready   │ │                          │ │  DELETE /v1/admin/books  │
│                          │ │                          │ │  POST .../reingest       │
│  Scope: query or admin   │ │  Scope: query or admin   │ │  POST /v1/admin/keys     │
│                          │ │                          │ │  Scope: admin only       │
└──────────────────────────┘ └──────────────────────────┘ └──────────────────────────┘
```

---

## 4. The Two Core Flows

### 4.1 Query Flow (User asks a question)

```mermaid
graph LR
    A["User Query"] --> B["Auth + Rate Limit"]
    B --> C["Input Validation<br/>(Pydantic)"]
    C --> D["Embed Query<br/>(bge-large, Redis cache)"]
    D --> E["Vector Search<br/>(Pinecone ANN, top-20)"]
    E --> F["Rerank<br/>(Cross-encoder, top-5)"]
    F --> G{"Fallback Gate<br/>top_score < 0.40?"}
    G -->|Yes| H["Return fallback phrase<br/>(skip LLM)"]
    G -->|No| I["Build Prompt<br/>(system + context + instructions)"]
    I --> J["LLM Generate<br/>(GPT-4o, temp=0.1)"]
    J --> K["Post-validation<br/>(citations, patterns)"]
    K --> L["Return QueryResponse<br/>(answer + sources + confidence)"]
```

**Key details:**
- Initial retrieval fetches **20 candidates** from Pinecone
- **Cross-encoder reranker** narrows to top-5 (Precision@5 goes from ~0.65 to ~0.87)
- **Fallback gate** checks if top reranker score < 0.40 → returns fixed phrase without calling LLM (saves cost & prevents hallucination)
- Context budget: **5,000 tokens** for retrieved chunks, ~800 for system prompt, 1,500 for answer
- Embedding cache in Redis (SHA-256 of normalised query → cached vector, TTL 1 hour)
- **P95 latency target:** < 5 seconds for text queries, < 12 seconds for image queries

### 4.2 Ingestion Flow (Admin uploads a book)

```mermaid
graph TB
    A["Admin uploads PDF<br/>POST /v1/admin/ingest"] --> B["Validate file<br/>(MIME via python-magic, size)"]
    B --> C["Upload to S3"]
    C --> D["Create book + job records<br/>(PostgreSQL)"]
    D --> E["Enqueue Celery task<br/>(returns 202 immediately)"]
    E --> F["Worker picks up job"]
    
    F --> G{"PDF Type Detection<br/>Has text layer?"}
    G -->|Digital| H["PyMuPDF + pdfplumber<br/>text extraction"]
    G -->|Scanned| I["Rasterize pages<br/>→ PaddleOCR PP-OCRv4"]
    
    H & I --> J["Text Cleaning<br/>(headers, OCR artifacts,<br/>Unicode normalisation,<br/>Sanskrit terms)"]
    J --> K["Chunking<br/>(512 tokens, 128 overlap,<br/>chapter-boundary aware)"]
    K --> L["Metadata Tagging<br/>(planet, house, sign, topic)"]
    L --> M["Write chunk_metadata<br/>to PostgreSQL"]
    M --> N["Embed chunks<br/>(bge-large, batch=32, GPU)"]
    N --> O["Upsert to Pinecone<br/>(batch=100, namespace=tradition)"]
    O --> P["Validation<br/>(chunk count = vector count)"]
    P --> Q["Mark job COMPLETED"]
```

**Key details:**
- Upload is **synchronous** (S3 + DB records), processing is **fully async** (Celery)
- Supports both **digital PDFs** (text extraction) and **scanned manuscripts** (OCR)
- **Token-based chunking** (512 tokens, 128 overlap) — not character-based
- **Chapter-boundary enforcement** — no cross-chapter chunks
- Special handling for tables, Sanskrit verses, and structured astrology formulas
- Progress is tracked at every stage (0% → 100%) in PostgreSQL
- **Idempotent** — running same job twice produces same state
- **Auto-retry** with exponential backoff (max 3 retries, cap 2 min)

---

## 5. Data Architecture

### 5.1 Four Storage Layers

| Layer | Technology | What's Stored | Access Pattern |
|-------|-----------|--------------|----------------|
| **Relational** | PostgreSQL | Books, ingestion jobs, chunk metadata, query logs, API keys, system metrics | CRUD, joins, aggregations |
| **Vector** | Pinecone | 1024-dim embeddings + metadata per chunk | ANN cosine similarity + metadata filter |
| **Cache** | Redis | Query embedding cache, Celery broker/backend, rate limit counters | Key-value GET/SET |
| **Object** | AWS S3 | Original PDFs, page images, raw/clean text, individual chunk text files | PUT/GET by key |

### 5.2 PostgreSQL Tables

| Table | Record Volume (MVP) | Purpose |
|-------|-------|---------|
| `books` | 10–500 | Root entity — every chunk traces back to a book |
| `ingestion_jobs` | 10–500 | Pipeline state machine (stage, progress, errors) |
| `chunk_metadata` | 50K–2M | Source of truth for chunk identity; JOIN bridge to Pinecone |
| `query_logs` | 100–10K/day | Every query and response logged for analytics |
| `image_query_logs` | 10–1K/day | Image query audit trail |
| `api_keys` | 5–100 | SHA-256 hashed keys with scopes |
| `system_metrics` | 1K–100K/day | Performance metrics |

### 5.3 Pinecone Metadata Per Vector

Each vector carries: `chunk_id`, `book_id`, `book_name`, `author`, `tradition`, `chapter`, `page`, `planet[]`, `house[]`, `sign[]`, `topic[]`, `has_table`, `has_verse`, `language`, `text_preview`, `search_terms[]`, `s3_path`

### 5.4 Key Relationship

```
PostgreSQL chunk_metadata.chunk_id ←═══ SAME UUID ═══→ Pinecone vector ID
```

PostgreSQL is the **authoritative record**. Pinecone is a **derived index**. If Pinecone is lost, vectors can be regenerated from PostgreSQL + S3. The reverse is not true.

---

## 6. RAG Pipeline Deep Dive

### 6.1 Embedding Strategy

- **Model:** BAAI/bge-large-en-v1.5 (1024 dimensions)
- **Deployment:** Self-hosted on A10G GPU (24GB VRAM) — avoids per-token costs
- **Query prefix:** `"Represent this astrology question for retrieval: {query}"`
- **Passage prefix:** `"Represent this astrology passage: {passage}"`
- Omitting prefixes degrades Recall@10 from 0.91 → 0.78
- All vectors L2-normalised after generation
- Query embeddings cached in Redis (TTL 1 hour)

### 6.2 Prompt Design (Grounding System)

The LLM is constrained by **7 mandatory rules:**

1. **SOURCE FIDELITY** — Answer ONLY from provided excerpts
2. **FALLBACK REQUIREMENT** — Exact fallback phrase when context insufficient
3. **MANDATORY CITATION** — `[Book Title, Chapter/Section]` format for every claim
4. **NO SPECULATION** — No "generally speaking", "typically", etc.
5. **TRADITION SEPARATION** — Multi-tradition answers get separate headings
6. **TERMINOLOGY PRESERVATION** — Use source terms (e.g., "Shani (Saturn)")
7. **COMPLETENESS** — No truncation, no filler padding

### 6.3 Post-Generation Validation

After every LLM response:
- **Phantom citation detection** — cited books must exist in retrieved context
- **Prohibited pattern detection** — phrases like "generally", "as an AI", "I think"
- **Orphan number detection** — specific values in answer not found in context
- **Citation warning flag** — set if validation issues detected

---

## 7. Evaluation Framework

### 7.1 Three-Layer Evaluation

| Layer | What's Measured | Key Metrics |
|-------|----------------|-------------|
| **Retrieval** | Are the right chunks being retrieved? | Precision@5 ≥ 0.85, Recall@5 ≥ 0.80, MRR, NDCG@5 |
| **Generation** | Does the answer faithfully reflect context? | Faithfulness ≥ 0.95, Citation accuracy, Hallucination rate ≤ 0.05 |
| **End-to-End** | Complete answer quality | Answer correctness, P95 latency ≤ 5s, Fallback precision ≥ 0.80 |

### 7.2 Benchmark Dataset

- **210 queries** total: 80 factual (Vedic), 30 (Western), 10 (Hellenistic), 20 comparative, 20 definitional, 10 procedural, 40 out-of-scope
- Expert-validated with ground-truth answers and relevant chunk IDs
- Uses **RAGAS framework** for LLM-as-judge evaluation

---

## 8. Security Architecture

| Concern | Implementation |
|---------|---------------|
| **Authentication** | API key in `X-API-Key` header, SHA-256 hashed storage, never logged |
| **Authorization** | Two scopes: `query` (consumer) and `admin` (full access) |
| **Rate Limiting** | Redis sliding window: 100 req/min (query), 20 req/min (admin) |
| **File Validation** | MIME type validated from file header bytes via `python-magic`, not Content-Type header |
| **Input Sanitisation** | Unicode control chars and BiDi overrides stripped before LLM input |
| **Error Safety** | No stack traces, SQL, or internal paths in API responses |
| **Config Security** | All secrets as `SecretStr` via Pydantic Settings; no `os.environ` calls |

---

## 9. Repository Structure

```
akre/
├── backend/
│   ├── core/               # Shared: config, database, logging, errors, auth, health
│   ├── services/           # 3 FastAPI microservices
│   │   ├── query_service/
│   │   ├── image_service/
│   │   └── ingestion_service/
│   ├── models/             # SQLAlchemy ORM models
│   ├── schemas/            # Pydantic domain models
│   ├── repositories/       # All PostgreSQL access (repository pattern)
│   ├── rag/                # RAG pipeline (embedding, retrieval, reranking, generation, prompts)
│   ├── workers/            # Celery tasks + pipeline stages
│   ├── tests/              # Unit + integration tests
│   ├── eval/               # Evaluation framework (datasets, metrics, pipeline)
│   └── scripts/            # Dev/ops scripts
├── docs/                   # 14 architecture & specification documents
├── requirements.txt
├── pyproject.toml
└── .env.example
```

> [!TIP]
> **Key architectural rule:** Services never import from each other. Cross-service logic lives in `rag/`, `repositories/`, `schemas/`, or `core/`. No `utils.py`, no `helpers/`, no `common/`.

---

## 10. Development Methodology

AKRE is built using **AI-Driven Development (AIDD)** — AI coding agents generate the majority of implementation code, guided by the comprehensive 14-document specification suite. Key enforcements:

- **[MUST]** rules block PRs if violated
- **[NEVER]** rules are absolute prohibitions
- All SQL in `repositories/` only, never in routers
- All infrastructure access through abstraction layers
- Structured logging (structlog JSON), never `print()`
- Type hints on every function
- `mypy --strict` compliance
- Test file required for every source module

---

## 11. Performance Targets

| Metric | Target |
|--------|--------|
| Text query P95 latency | < 5 seconds |
| Image query P95 latency | < 12 seconds |
| Embedding latency | < 100ms (P95, with cache) |
| Vector search latency | ~100–150ms |
| Reranking latency | ~300–500ms |
| System availability | ≥ 99.5% |
| Embedding cache hit rate | > 40% |
