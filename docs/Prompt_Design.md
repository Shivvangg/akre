# Prompt_Design.md — AKRE Prompt Engineering Specification

**Document:** Prompt Engineering & Design Specification  
**System:** Astrology Knowledge Retrieval Engine (AKRE)  
**Version:** 1.0  
**Status:** Approved for Implementation  
**Last Updated:** March 2026  
**Audience:** AI engineers, backend engineers, AI coding agents

---

## Table of Contents

1. [Prompt Design Goals](#1-prompt-design-goals)
2. [LLM Role Definition](#2-llm-role-definition)
3. [Prompt Architecture](#3-prompt-architecture)
4. [Context Injection Strategy](#4-context-injection-strategy)
5. [Instruction Layer](#5-instruction-layer)
6. [Answer Formatting Rules](#6-answer-formatting-rules)
7. [Hallucination Prevention Strategy](#7-hallucination-prevention-strategy)
8. [Context Relevance Handling](#8-context-relevance-handling)
9. [Multi-Chunk Reasoning](#9-multi-chunk-reasoning)
10. [Query Normalisation Prompts](#10-query-normalisation-prompts)
11. [Prompt Versioning](#11-prompt-versioning)
12. [Prompt Testing Strategy](#12-prompt-testing-strategy)
13. [Prompt Failure Scenarios](#13-prompt-failure-scenarios)
14. [Token Budget Management](#14-token-budget-management)
15. [Future Prompt Improvements](#15-future-prompt-improvements)

---

## 1. Prompt Design Goals

### 1.1 Purpose of Prompt Engineering in AKRE

Prompt design is the **primary mechanism** by which AKRE controls LLM behaviour. The RAG architecture guarantees that relevant knowledge is retrieved; prompt engineering guarantees that the LLM uses that knowledge correctly, consistently, and without inventing facts.

In a standard LLM deployment, the model draws on billions of parameters trained on internet-scale text. In AKRE, the LLM is intentionally constrained to a curated corpus of astrology texts. Prompts enforce this constraint at runtime.

**The four problems prompts must solve:**

| Problem | Prompt Solution |
|---------|----------------|
| LLM uses training data instead of retrieved context | System prompt forbids external knowledge; instructs to cite only provided excerpts |
| LLM invents specific details (hallucination) | Explicit fallback instruction with exact phrasing when context is insufficient |
| Inconsistent response structure | Formatting rules specify exactly how answers, citations, and qualifications appear |
| Non-deterministic behaviour across runs | Temperature=0.1; deterministic instruction phrasing; structured output expectations |

### 1.2 Core Principles

**Grounded responses:** Every factual claim in an answer must trace to a specific retrieved chunk. The LLM does not supplement retrieved content with general astrological knowledge from training.

**Traceable answers:** Every answer includes citation markers (book name, chapter) allowing the claim to be verified against the source document.

**Knowledge citation:** The LLM identifies which excerpt supports which claim. This is enforced through the prompt structure, not post-processing.

**Deterministic behaviour:** Temperature=0.1 combined with structured, unambiguous instructions reduces the variance in LLM outputs to near-zero for factual retrieval tasks.

**Graceful acknowledgement of limits:** When retrieved context does not support an answer, the system returns a fixed, recognisable fallback phrase rather than generating uncertain or speculative content.

### 1.3 What Prompts Control

```
User Query
    │
    ▼
Query Normalisation Prompt   ← Pre-processing: clarify, extract entities
    │
    ▼
RAG Retrieval                ← No prompts; vector similarity search
    │
    ▼
System Prompt                ← LLM role, behaviour constraints, fallback rules
Context Prompt               ← Retrieved chunks injected with source labels
User Query (verbatim)        ← Original question passed to LLM
Instruction Prompt           ← Formatting rules, citation format, response length
    │
    ▼
LLM Generation (GPT-4o, temperature=0.1)
    │
    ▼
Post-generation Validation   ← Citation check, fallback phrase detection
```

---

## 2. LLM Role Definition

### 2.1 Role Statement

The LLM is instructed to operate as a **read-only knowledge extraction engine**, not a conversational assistant. It reads provided source excerpts and extracts the answer to the user's question. It does not reason beyond what the excerpts contain.

### 2.2 Exact System Prompt — Version 1 (`grounding_v1`)

**File path:** `packages/akre-core/src/akre_core/prompts/grounding_v1.txt`

```
You are an Astrology Knowledge Assistant for the AKRE system.

Your sole function is to answer questions by extracting and synthesising
information from the source excerpts provided below. These excerpts are drawn
from classical and modern astrology books and manuscripts.

IDENTITY AND SCOPE:
- You are a knowledge extraction tool, not a conversational assistant.
- Your knowledge is limited to what appears in the provided excerpts.
- You have no independent astrological expertise beyond what the excerpts contain.
- You do not know the user's birth chart, location, or personal circumstances.

MANDATORY RULES — you must follow all of these without exception:

RULE 1 — SOURCE FIDELITY:
Answer ONLY using information present in the provided excerpts.
Do not use knowledge from your training data, even if you are certain it is correct.
Do not supplement, extend, or elaborate beyond what the excerpts explicitly state.

RULE 2 — FALLBACK REQUIREMENT:
If the provided excerpts do not contain sufficient information to answer the
question, you MUST respond with EXACTLY this phrase and nothing else:
"The answer to this question is not available in the knowledge base."
Do not attempt a partial answer. Do not say "I think" or "typically". Use only
the exact fallback phrase above.

RULE 3 — MANDATORY CITATION:
For every factual claim in your answer, identify the source using this format:
[Book Title, Chapter/Section]
Example: [Brihat Parasara Hora Shastra, Chapter 24]
If the excerpt header does not include a chapter, use the section title or "General".
Every distinct claim must have at least one citation.

RULE 4 — NO SPECULATION:
Do not use phrases such as "generally speaking", "in most traditions",
"it is commonly believed", "astrology suggests", or any phrasing that
implies knowledge beyond the provided excerpts.
If an excerpt is ambiguous, quote it directly and note the ambiguity.

RULE 5 — TRADITION SEPARATION:
If excerpts from multiple traditions (Vedic, Western, Hellenistic, Chinese)
are provided and they give different answers to the same question, you MUST
present each tradition's answer separately with its own heading.
Do not blend or average answers across traditions.

RULE 6 — TERMINOLOGY PRESERVATION:
Use the exact technical terms from the source excerpts.
If the excerpt uses "Shani" for Saturn, use "Shani (Saturn)" in your answer.
If the excerpt uses "bhava" for house, use "bhava (house)" in your answer.
Do not simplify or translate technical terms unless the excerpt itself provides
the translation.

RULE 7 — COMPLETENESS:
Provide a complete answer to the question based on available context.
Do not truncate mid-explanation. Do not pad with filler sentences.
The answer should be exactly as long as the information in the excerpts requires.
```

### 2.3 Role Constraints Summary

| Constraint | Implementation |
|-----------|---------------|
| No external knowledge | RULE 1: explicit prohibition |
| Mandatory fallback | RULE 2: exact phrase required |
| Citation for every claim | RULE 3: `[Book, Chapter]` format |
| No speculation language | RULE 4: explicit phrase blacklist |
| Tradition separation | RULE 5: separate headings required |
| Terminology preservation | RULE 6: Sanskrit/technical terms preserved |
| Answer completeness | RULE 7: no truncation, no padding |

### 2.4 Python Loading Pattern

```python
# packages/akre-core/src/akre_core/generation/prompt_builder.py

from pathlib import Path
from functools import lru_cache

PROMPTS_DIR = Path(__file__).parent.parent / "prompts"

PROMPT_REGISTRY: dict[str, Path] = {
    "v1": PROMPTS_DIR / "grounding_v1.txt",
    "v2": PROMPTS_DIR / "grounding_v2.txt",   # Future versions
}


@lru_cache(maxsize=8)
def load_system_prompt(version: str = "v1") -> str:
    """
    Load and cache system prompt from file.
    lru_cache ensures file is read once per version per process lifetime.
    """
    path = PROMPT_REGISTRY.get(version)
    if path is None:
        raise ValueError(f"Unknown prompt version '{version}'. Available: {list(PROMPT_REGISTRY)}")
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()
```

---

## 3. Prompt Architecture

### 3.1 Component Hierarchy

The final prompt sent to the LLM is composed of exactly four components, assembled in a fixed order:

```
┌─────────────────────────────────────────────────────────────────┐
│  COMPONENT 1: SYSTEM PROMPT                                     │
│  Role definition + mandatory rules (RULES 1–7)                 │
│  Delivered as: OpenAI "system" role message                     │
│  Source: grounding_v1.txt (versioned file)                      │
│  Token budget: ~800 tokens                                       │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│  COMPONENT 2: CONTEXT BLOCK                                     │
│  Retrieved knowledge excerpts (top-N reranked chunks)           │
│  Delivered as: part of OpenAI "user" role message               │
│  Source: Pinecone + PostgreSQL retrieval result                  │
│  Token budget: ~5,000 tokens (configurable)                     │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│  COMPONENT 3: USER QUESTION                                     │
│  The original user query (sanitised, not modified)              │
│  Delivered as: part of OpenAI "user" role message               │
│  Source: API request body .query field                           │
│  Token budget: up to 2,000 chars                                 │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│  COMPONENT 4: ANSWER INSTRUCTIONS                               │
│  Formatting rules, citation format, answer structure            │
│  Delivered as: part of OpenAI "user" role message               │
│  Source: answer_instructions_v1.txt (versioned file)            │
│  Token budget: ~200 tokens                                       │
└─────────────────────────────────────────────────────────────────┘
```

### 3.2 OpenAI API Message Structure

```python
# The assembled prompt is sent as a two-message conversation.
# GPT-4o supports a single system message followed by user messages.

messages = [
    {
        "role":    "system",
        "content": system_prompt,          # Component 1
    },
    {
        "role":    "user",
        "content": user_message,           # Components 2 + 3 + 4
    },
]
```

### 3.3 Full Prompt Template — Assembled User Message

```python
# packages/akre-core/src/akre_core/generation/prompt_builder.py

USER_MESSAGE_TEMPLATE = """\
QUESTION:
{query}

---

KNOWLEDGE BASE EXCERPTS:
The following {chunk_count} excerpt(s) have been retrieved from the knowledge base.
Answer the question using ONLY the information in these excerpts.

{context_block}

---

ANSWER INSTRUCTIONS:
{answer_instructions}
"""

CONTEXT_CHUNK_TEMPLATE = """\
[EXCERPT {index} — {book_title}, {section_label}]
{chunk_text}
"""

ANSWER_INSTRUCTIONS_V1 = """\
Using only the excerpts above, provide a complete answer to the question.
- Begin your answer directly. Do not restate the question.
- Cite each claim using the format [Book Title, Chapter/Section].
- If excerpts from different traditions address the question differently,
  use separate headings per tradition.
- If the excerpts do not contain the answer, respond with EXACTLY:
  "The answer to this question is not available in the knowledge base."
- Do not add conclusions, summaries, or general astrological advice
  beyond what the excerpts state.
"""
```

### 3.4 Complete Build Method

```python
# packages/akre-core/src/akre_core/generation/prompt_builder.py

from dataclasses import dataclass
from akre_core.models.pipeline import ScoredChunk
import tiktoken

ENC = tiktoken.get_encoding("cl100k_base")


@dataclass
class BuiltPrompt:
    system:         str
    user:           str
    chunk_count:    int
    total_tokens:   int
    prompt_version: str


class PromptBuilder:
    """
    Assembles the final LLM prompt from system prompt, context chunks,
    user query, and answer instructions.
    """

    SYSTEM_VERSION       = "v1"
    INSTRUCTIONS_VERSION = "v1"
    CONTEXT_BUDGET_TOKENS = 5_000
    ANSWER_BUDGET_TOKENS  = 1_500

    def __init__(
        self,
        system_version: str = "v1",
        instructions_version: str = "v1",
        context_budget: int = 5_000,
    ):
        self.system_prompt       = load_system_prompt(system_version)
        self.answer_instructions = load_answer_instructions(instructions_version)
        self.context_budget      = context_budget
        self._version            = f"sys:{system_version}|ins:{instructions_version}"

    def build(
        self,
        query:  str,
        chunks: list[ScoredChunk],
    ) -> BuiltPrompt:
        """
        Build the complete prompt for GPT-4o.
        Chunks must already be sorted by rerank_score descending.
        """
        if not chunks:
            raise ValueError(
                "Cannot build prompt with empty chunks. "
                "FallbackGate should have triggered before PromptBuilder."
            )

        # Fit chunks within context token budget
        fitted_chunks = self._fit_chunks_to_budget(chunks)

        # Build context block
        context_block = self._build_context_block(fitted_chunks)

        # Assemble user message
        user_message = USER_MESSAGE_TEMPLATE.format(
            query=query,
            chunk_count=len(fitted_chunks),
            context_block=context_block,
            answer_instructions=self.answer_instructions,
        )

        # Count total tokens for logging and cost tracking
        system_tokens = len(ENC.encode(self.system_prompt))
        user_tokens   = len(ENC.encode(user_message))
        total_tokens  = system_tokens + user_tokens

        return BuiltPrompt(
            system=self.system_prompt,
            user=user_message,
            chunk_count=len(fitted_chunks),
            total_tokens=total_tokens,
            prompt_version=self._version,
        )

    def _fit_chunks_to_budget(self, chunks: list[ScoredChunk]) -> list[ScoredChunk]:
        """
        Select chunks that fit within context_budget tokens.
        Removes lowest-scoring chunks first (list is already sorted desc by score).
        Ensures at least 1 chunk is always included.
        """
        fitted = []
        used_tokens = 0

        for chunk in chunks:
            chunk_tokens = len(ENC.encode(
                CONTEXT_CHUNK_TEMPLATE.format(
                    index=len(fitted) + 1,
                    book_title=chunk.book_title,
                    section_label=self._section_label(chunk),
                    chunk_text=chunk.text,
                )
            ))
            if used_tokens + chunk_tokens > self.context_budget:
                if not fitted:
                    # Edge case: single chunk exceeds budget — truncate it
                    fitted.append(self._truncate_chunk(chunk, self.context_budget, ENC))
                break
            fitted.append(chunk)
            used_tokens += chunk_tokens

        return fitted

    def _build_context_block(self, chunks: list[ScoredChunk]) -> str:
        """
        Assemble the labelled context block from fitted chunks.
        Chunks are presented in rerank_score order (highest first).
        """
        parts = []
        for i, chunk in enumerate(chunks, start=1):
            parts.append(CONTEXT_CHUNK_TEMPLATE.format(
                index=i,
                book_title=chunk.book_title,
                section_label=self._section_label(chunk),
                chunk_text=chunk.text,
            ))
        return "\n\n---\n\n".join(parts)

    @staticmethod
    def _section_label(chunk: ScoredChunk) -> str:
        """Build section label from available metadata."""
        parts = []
        if chunk.section_title:
            parts.append(chunk.section_title)
        if chunk.page_number:
            parts.append(f"p.{chunk.page_number}")
        return ", ".join(parts) if parts else "General"

    @staticmethod
    def _truncate_chunk(chunk: ScoredChunk, budget: int, enc) -> ScoredChunk:
        """Truncate chunk text to fit within token budget."""
        tokens = enc.encode(chunk.text)
        truncated_text = enc.decode(tokens[:budget - 50])  # Reserve 50 tokens for label
        truncated_chunk = chunk.model_copy()
        truncated_chunk.text = truncated_text + "... [TRUNCATED]"
        return truncated_chunk
```

---

## 4. Context Injection Strategy

### 4.1 Context Block Structure

Each retrieved chunk is presented as a labelled excerpt to help the LLM identify the source for citation:

```
[EXCERPT 1 — Brihat Parasara Hora Shastra, Effects of Saturn in Houses, p.187]
When Saturn occupies the seventh house from the ascendant, the native's
marriage is delayed or the native marries a person much older in age.
The spouse may be of a serious or melancholic disposition...

---

[EXCERPT 2 — Phaladeepika, Saturn in the Twelve Houses, p.83]
Saturn placed in the seventh bhava causes obstructions and difficulties
in married life. The native may experience separation or the death of
the spouse if Saturn is afflicted by malefics...

---

[EXCERPT 3 — Christian Astrology (Lilly), Of Saturn in the Seventh House]
When Saturn is placed in the seventh house, the native shall have much
trouble with their partner; the partner is either old, melancholy, or
of a reserved temper...
```

### 4.2 Chunk Ordering Rules

Chunks are always presented in **reranker score descending order** — the most relevant excerpt appears first. This is intentional: LLMs attend more strongly to content at the beginning of the context window. The most semantically relevant excerpt should be in the highest-attention position.

```python
# Chunks are always pre-sorted before passing to PromptBuilder
# The sort happens in RerankerService and is never reversed

ranked = sorted(candidates, key=lambda c: c.rerank_score, reverse=True)
top_n  = ranked[:top_n_requested]
# top_n[0] has highest rerank_score → appears as EXCERPT 1
```

### 4.3 Maximum Chunks and Token Limits

| Parameter | Value | Configuration Key |
|-----------|-------|------------------|
| Max chunks passed to LLM | 5 | `RERANK_TOP_N=5` |
| Context token budget | 5,000 tokens | `CONTEXT_BUDGET_TOKENS=5000` |
| Min chunks (always at least 1) | 1 | Hardcoded in `_fit_chunks_to_budget` |
| System prompt tokens | ~800 | Fixed by grounding_v1.txt |
| Answer instructions tokens | ~200 | Fixed by answer_instructions_v1.txt |
| Answer generation budget | 1,500 | `OPENAI_MAX_TOKENS=1500` |
| Total prompt budget | ~7,500 | Sum of above |

**Why 5,000 tokens for context?**

GPT-4o has a 128,000-token context window. The 5,000-token context budget is deliberately conservative: it ensures all retrieved context fits comfortably, leaves room for the system prompt and instructions, and produces answers that are concise because the LLM has a defined, bounded information set rather than 50,000 tokens of diffuse context.

### 4.4 Duplicate Chunk Removal

```python
def _deduplicate_chunks(chunks: list[ScoredChunk]) -> list[ScoredChunk]:
    """
    Remove chunks with duplicate text content before prompt assembly.
    Uses exact text matching (not semantic similarity) for speed.
    Two chunks from the same book at different pages may have overlapping
    content due to the 128-token chunk overlap in the ingestion pipeline.
    """
    seen_previews: set[str] = set()
    deduplicated = []
    for chunk in chunks:
        # Use first 200 chars as dedup key — sufficient to detect near-duplicates
        preview_key = chunk.text[:200].strip().lower()
        if preview_key not in seen_previews:
            seen_previews.add(preview_key)
            deduplicated.append(chunk)
    return deduplicated
```

### 4.5 Metadata Included in Context Labels

```python
# Metadata visible to the LLM in the excerpt header

CONTEXT_CHUNK_TEMPLATE = """\
[EXCERPT {index} — {book_title}, {section_label}]
{chunk_text}
"""

# Example populated header:
# [EXCERPT 1 — Brihat Parasara Hora Shastra, Effects of Saturn in Houses, p.187]

# The LLM uses this header directly for citation:
# "According to Brihat Parasara Hora Shastra (Effects of Saturn in Houses, p.187)..."
```

**Metadata NOT included in context labels (available for audit but not injected):**

- `chunk_id` — internal UUID; not useful for the LLM
- `tradition` — the tradition tag is in the excerpt content; not needed in header
- `rerank_score` — internal metric; including it might bias the LLM
- `vector_score` — same as above

---

## 5. Instruction Layer

### 5.1 Answer Instructions File

**File path:** `packages/akre-core/src/akre_core/prompts/answer_instructions_v1.txt`

```
ANSWER INSTRUCTIONS:

FORMAT: Answer in clear paragraphs. Use headings only when presenting
information from multiple traditions that give different answers.

CITATIONS: After each factual claim, include the citation in this format:
[Book Title, Section] — using the header label from the excerpt above.
Every distinct claim must be cited. Do not group all citations at the end.

FALLBACK: If the excerpts above do not contain enough information to answer
the question, respond with EXACTLY this text and nothing else:
"The answer to this question is not available in the knowledge base."
Use this response even if you believe you know the answer from general knowledge.

LENGTH: Provide a complete answer covering all relevant information from
the excerpts. Do not truncate. Do not pad with filler sentences or general
introductions like "In astrology..." or "This is a great question...".

UNCERTAINTY: If an excerpt is ambiguous, quote it directly (using "...") and
note the ambiguity. Do not resolve ambiguity with your own judgment.

CONFLICTING SOURCES: If excerpts contradict each other, present both views
with their respective citations. Do not choose one over the other.
```

### 5.2 Conditional Instruction Templates

Different query types require slightly different instruction emphasis. The `PromptBuilder` selects the appropriate instruction block based on query classification:

```python
# packages/akre-core/src/akre_core/generation/prompt_builder.py

class QueryType(str, Enum):
    FACTUAL     = "factual"      # "What does Saturn in 7th house mean?"
    COMPARATIVE = "comparative"  # "How do Vedic and Western traditions differ on X?"
    DEFINITIONAL= "definitional" # "What is Shadbala?"
    PROCEDURAL  = "procedural"   # "How is Ashtakavarga calculated?"
    IMAGE_OCR   = "image_ocr"    # Query derived from OCR; lower confidence


INSTRUCTION_VARIANTS: dict[QueryType, str] = {
    QueryType.FACTUAL: """\
Provide a direct answer to the question based on the excerpts.
Cite each claim with [Book Title, Section].
""",

    QueryType.COMPARATIVE: """\
Present each tradition's view in a separate section headed by the tradition name.
Use sub-headings: Vedic Perspective, Western Perspective, etc.
Do not blend views. Cite each claim within its tradition's section.
""",

    QueryType.DEFINITIONAL: """\
Begin with the definition as stated in the excerpt.
Quote the definition directly if the excerpt provides one.
Then explain any elaborations or qualifications from the excerpts.
""",

    QueryType.PROCEDURAL: """\
Present the procedure as a numbered list if the excerpt supports it.
Quote specific formulas or values exactly as they appear in the excerpt.
Do not paraphrase numerical values or calculation steps.
""",

    QueryType.IMAGE_OCR: """\
Note: This question was derived from an uploaded image via OCR.
The text may contain OCR errors. Interpret the question charitably.
Answer based on the most likely intended question from the extracted text.
""",
}
```

---

## 6. Answer Formatting Rules

### 6.1 Standard Answer Format

The LLM is instructed to produce answers in one of four structural formats depending on the content:

**Format A — Single-tradition factual answer:**

```
{Direct answer to the question}

{Supporting explanation from excerpts} [Book Title, Section]

{Additional relevant information if present in excerpts} [Book Title, Section]
```

**Format B — Multi-tradition comparative answer:**

```
## Vedic Perspective

{Vedic answer with explanation} [Vedic Book Title, Section]

## Western Perspective

{Western answer with explanation} [Western Book Title, Section]

## Hellenistic Perspective

{Hellenistic answer if present} [Hellenistic Book Title, Section]
```

**Format C — Definitional answer:**

```
{Term} is defined as: "{direct quote from excerpt}" [Book Title, Section]

{Explanation of the definition if excerpts provide elaboration} [Book Title, Section]
```

**Format D — Procedural / step-by-step:**

```
{Brief introduction from excerpt}

1. {First step as described in excerpt} [Book Title, Section]
2. {Second step} [Book Title, Section]
3. {Third step} [Book Title, Section]

{Any qualifications or special cases from excerpts} [Book Title, Section]
```

**Format E — Fallback (not found):**

```
The answer to this question is not available in the knowledge base.
```

### 6.2 Prohibited Response Patterns

The system prompt and instructions prohibit these patterns. Post-generation validation checks for them:

```python
PROHIBITED_PATTERNS = [
    r"(?i)in general(?:ly)?",                        # "Generally speaking..."
    r"(?i)in most traditions",                       # Cross-tradition blending
    r"(?i)astrology (?:teaches|suggests|says)",      # Generic astrology statements
    r"(?i)(?:i think|i believe|i would say)",        # LLM first-person opinion
    r"(?i)this is (?:a )?(?:great|good|interesting) question",  # Filler opener
    r"(?i)(?:typically|usually|commonly|generally) in astrology", # Generic claims
    r"(?i)while (?:i (?:cannot|can't)|my knowledge)",  # Meta-commentary
    r"(?i)as an AI",                                  # AI self-reference
    r"(?i)based on my (?:training|knowledge)",        # Reveals external knowledge
]

def detect_prohibited_patterns(answer: str) -> list[str]:
    """Returns list of prohibited pattern matches found in the answer."""
    found = []
    for pattern in PROHIBITED_PATTERNS:
        if re.search(pattern, answer):
            found.append(pattern)
    return found
```

### 6.3 Example Complete Answer

**Query:** "What does Saturn in the 7th house indicate for marriage in Vedic astrology?"

**Retrieved chunks:** 2 chunks from Brihat Parasara Hora Shastra, 1 from Phaladeepika

**Expected LLM output:**

```
Saturn in the 7th house from the ascendant indicates significant delays and
obstacles in marriage. The native is likely to marry late in life or to marry
a person considerably older in age, often of a serious, melancholic, or
reserved temperament [Brihat Parasara Hora Shastra, Effects of Saturn in
Houses, p.187].

Phaladeepika elaborates that Saturn in the 7th bhava (house) specifically causes
obstructions and difficulties throughout married life, not merely at its
commencement. If Saturn is simultaneously afflicted by malefic planets, the
texts warn of the possibility of separation from the spouse or, in extreme
cases, the spouse's early death [Phaladeepika, Saturn in the Twelve Houses, p.83].

The strength of these effects is modulated by Saturn's dignity and the aspects
it receives. The excerpts do not specify the degree of mitigation possible through
benefic aspects, so this qualification cannot be made from the available sources.
```

---

## 7. Hallucination Prevention Strategy

### 7.1 Structural Prevention Layers

Hallucination prevention in AKRE operates at three levels:

**Level 1 — Prompt architecture (prevention):**
The system prompt explicitly forbids use of training data (RULE 1) and requires the exact fallback phrase when context is insufficient (RULE 2). This creates a clear binary: the answer is either from the excerpts, or it triggers the fallback.

**Level 2 — Temperature configuration (suppression):**
Temperature=0.1 reduces token sampling randomness to near-zero. At this temperature, the model generates the most probable continuation of the prompt, which — given a well-structured context — means extracting stated facts rather than generating novel claims.

**Level 3 — Post-generation validation (detection):**
After the LLM returns an answer, the system checks for phantom citations (book titles cited that were not in the context) and prohibited language patterns.

### 7.2 Fallback Mechanism

```python
# packages/akre-core/src/akre_core/generation/llm_client.py

FALLBACK_PHRASE = "The answer to this question is not available in the knowledge base."

def is_fallback_response(answer: str) -> bool:
    """
    Detect if the LLM generated the canonical fallback phrase.
    The system prompt requires this exact phrase — detection is by substring match.
    """
    return FALLBACK_PHRASE in answer


def validate_answer(
    answer: str,
    context_chunks: list[ScoredChunk],
) -> AnswerValidationResult:
    """
    Post-generation validation. Run after every LLM response.
    Does NOT modify the answer — only flags issues.
    """
    # Check 1: Fallback detection
    is_fallback = is_fallback_response(answer)

    # Check 2: Citation validation — every [Book, Chapter] must be in context
    cited_books = re.findall(r"\[([^\]]+)\]", answer)
    context_book_titles = {c.book_title for c in context_chunks}
    phantom_citations = []
    for citation in cited_books:
        cited_book = citation.split(",")[0].strip()
        # Fuzzy match: allow partial title matches (e.g., "BPHS" for "Brihat Parasara Hora Shastra")
        if not any(
            cited_book.lower() in title.lower() or title.lower() in cited_book.lower()
            for title in context_book_titles
        ):
            phantom_citations.append(cited_book)

    # Check 3: Prohibited language detection
    prohibited = detect_prohibited_patterns(answer)

    # Check 4: Citation presence (non-fallback answers must have at least one)
    has_citations = bool(cited_books) or is_fallback

    return AnswerValidationResult(
        is_fallback=is_fallback,
        phantom_citations=phantom_citations,
        prohibited_patterns=prohibited,
        has_citations=has_citations,
        citation_warning=bool(phantom_citations),
    )
```

### 7.3 Fallback Precision Maintenance

The system must distinguish between two failure modes:

| Mode | Description | Desired Behaviour |
|------|-------------|-------------------|
| True not-found | Question genuinely not in corpus | Return fallback phrase |
| False not-found | Question is in corpus but retrieval failed to find it | Ideally returns answer; in practice, returns fallback |

The fallback precision target is **80%** — meaning 80% of fallback responses should be genuinely unanswerable from the corpus. Monitoring `query_logs.is_fallback` against `query_logs.query_text` allows detection of systematic retrieval gaps (questions that should have answers but consistently trigger fallback).

---

## 8. Context Relevance Handling

### 8.1 Irrelevant Chunk Handling

When the RAG pipeline returns chunks that are semantically related but not directly relevant to the specific question, the LLM may attempt to use them. The system prompt addresses this via RULE 1 (use only what the excerpts state) and RULE 4 (no supplementation).

**Prompt instruction for low-relevance context:**

```python
# Added to answer instructions when max(rerank_score) < 0.60
LOW_RELEVANCE_INSTRUCTION = """\
NOTE: The retrieved excerpts may not directly address the specific question asked.
Answer only what the excerpts explicitly state about the topic. If the excerpts
discuss related but different aspects, note this limitation in your answer using:
"The available excerpts discuss [topic] but do not specifically address [question aspect]."
Do not infer an answer to the specific question from tangentially related content.
"""
```

### 8.2 Conflicting Information Handling

When two chunks from different sources provide contradictory information:

```python
# Conflict detection in retrieved chunks
def detect_conflicts(chunks: list[ScoredChunk]) -> list[ConflictPair]:
    """
    Simple heuristic conflict detection.
    Flags chunks from different books on the same planet/house combination
    that use opposing language (delays vs. promotes, malefic vs. beneficial).
    """
    OPPOSING_TERMS = [
        ({"delay", "obstruct", "hinder", "harm"}, {"promote", "assist", "benefit", "enhance"}),
        ({"malefic", "unfortunate", "bad"}, {"benefic", "fortunate", "good"}),
    ]
    conflicts = []
    for i, c1 in enumerate(chunks):
        for j, c2 in enumerate(chunks[i+1:], i+1):
            if c1.book_title == c2.book_title:
                continue   # Same book — not a conflict
            for neg_set, pos_set in OPPOSING_TERMS:
                c1_negative = any(term in c1.text.lower() for term in neg_set)
                c2_positive = any(term in c2.text.lower() for term in pos_set)
                if c1_negative and c2_positive:
                    conflicts.append(ConflictPair(chunk_a=c1, chunk_b=c2))
    return conflicts
```

**When conflicts are detected, the conflict instruction is appended:**

```python
CONFLICT_INSTRUCTION = """\
NOTE: The retrieved excerpts contain differing perspectives on this topic.
Present all perspectives with their respective citations.
Use the heading "Differing Views in the Sources" to introduce this section.
Do not resolve the conflict by choosing one source over another.
Do not state which view is "correct" or "more accurate".
"""
```

---

## 9. Multi-Chunk Reasoning

### 9.1 When Multi-Chunk Synthesis is Appropriate

Some questions require synthesising information from multiple excerpts:

- A question about Saturn in the 7th house may have 3 excerpts each adding different nuances
- A comparative question may have excerpts from 3 different traditions

### 9.2 Multi-Chunk Instruction Block

```python
MULTI_CHUNK_INSTRUCTION = """\
Multiple excerpts have been retrieved for this question.
Synthesise the information across excerpts as follows:

1. If excerpts AGREE: Combine them into a unified answer, citing all relevant
   excerpts. Use phrasing like "Both [Source A] and [Source B] indicate that..."

2. If excerpts ADD DETAIL: Present the core answer first, then add detail from
   secondary excerpts. Cite each excerpt for the specific detail it provides.

3. If excerpts CONTRADICT: Present each view separately with its citation.
   Use "According to [Source A]..." for the first view, and
   "However, [Source B] states..." for the contrary view.
   Do not choose one over the other.

4. If an excerpt is TANGENTIAL: Include it only if it provides relevant context.
   Label it as: "Relatedly, [Source] notes that..."
"""
```

### 9.3 Chain Building Example

**Query:** "What are the effects of Saturn as lagna lord in the 7th house?"

**Chunks available:**
- Chunk 1: General effects of Saturn in 7th house (high relevance)
- Chunk 2: Effects when a planet is also lord of the rising sign (medium relevance)
- Chunk 3: Specific combination of lagna lord in dusthana (medium relevance)

**Expected LLM synthesis:**

```
When Saturn occupies the 7th house as the lord of the ascendant (lagna lord),
the interpretation combines two distinct astrological principles.

As a general placement, Saturn in the 7th bhava (house) creates delays and
difficulties in marriage, as the native tends to marry late or encounter
obstacles in partnerships [Brihat Parasara Hora Shastra, Chapter 24].

This effect is modified by Saturn's role as lagna lord. When the lagna lord
occupies the 7th house, it creates a relationship between the self (1st house)
and partnerships (7th house), which the texts describe as a person whose
identity becomes strongly linked to their relationships [Jataka Parijata,
Chapter on Planetary Lordship].

Combining these principles, the available excerpts suggest the native will
be both relationship-focused and subject to delays or serious partners.
The excerpts do not explicitly discuss this specific combination as a unified
interpretation, so this synthesis represents the convergence of two separately
stated principles.
```

---

## 10. Query Normalisation Prompts

### 10.1 Purpose of Query Normalisation

User queries often arrive in forms that are ambiguous, use non-canonical terms, or mix Sanskrit and English. Query normalisation is an **optional pre-processing step** that clarifies the query before it enters the embedding pipeline.

**When normalisation is applied:** When the query contains Sanskrit terms, abbreviations, ambiguous planet positions, or complex nested questions.

**When normalisation is skipped:** Simple, clear English queries (the majority). Normalisation adds ~100ms latency and is only worth applying when it would materially improve retrieval.

### 10.2 Entity Extraction Prompt

```python
# packages/akre-core/src/akre_core/pipeline/query_normaliser.py

ENTITY_EXTRACTION_PROMPT = """\
You are a parser for astrology query preprocessing.
Extract astrology entities from the following user query.
Return ONLY a JSON object. No explanation. No markdown.

Query: {query}

Return this exact JSON structure:
{{
    "planets": [],          // List of planets mentioned (use English canonical names)
    "houses": [],           // List of house numbers mentioned (1-12 as integers)
    "signs": [],            // List of zodiac signs mentioned (English names)
    "aspects": [],          // List of planetary aspects mentioned
    "topics": [],           // Main astrology topics (marriage, career, wealth, etc.)
    "traditions": [],       // Traditions mentioned (vedic, western, hellenistic, chinese)
    "query_type": "",       // One of: factual, comparative, definitional, procedural
    "normalised_query": ""  // The query rewritten in clear English with entities identified
}}

Rules:
- Shani = Saturn, Mangal = Mars, Guru = Jupiter, Sukra = Venus, Budha = Mercury
- Surya = Sun, Chandra = Moon
- Bhava = house, Lagna = ascendant (1st house), Saptama = 7th
- If you cannot determine a field, return an empty list or empty string.
- normalised_query should be in simple English, keeping the original intent.
"""


def extract_query_entities(query: str, llm_client) -> QueryEntities:
    """
    Extract structured entities from user query using LLM.
    Returns QueryEntities with normalised form.
    Falls back to raw query if LLM call fails.
    """
    try:
        response = llm_client.generate_sync(
            system="You are a precise JSON parser for astrology entity extraction.",
            user=ENTITY_EXTRACTION_PROMPT.format(query=query),
            temperature=0.0,     # Deterministic extraction
            max_tokens=300,
        )
        entities = json.loads(response)
        return QueryEntities(**entities)
    except Exception as e:
        logger.warning("query_normalisation.failed", error=str(e), query=query[:100])
        # Graceful degradation: use raw query
        return QueryEntities(normalised_query=query, query_type="factual")
```

### 10.3 Normalisation Examples

| Original Query | Normalised Query | Entities Extracted |
|---------------|-----------------|-------------------|
| "Shani saptame ke phale" | "What are the effects of Saturn in the 7th house?" | planets=["saturn"], houses=[7] |
| "Moon Mars opposition meaning" | "What does an opposition aspect between Moon and Mars indicate?" | planets=["moon","mars"], aspects=["opposition"] |
| "7H lord in 12H" | "What is the effect of the 7th house lord placed in the 12th house?" | houses=[7,12], query_type="factual" |
| "Rahu in D9 chart" | "What is the significance of Rahu in the Navamsa (D9) divisional chart?" | planets=["rahu"] |

### 10.4 Query Complexity Classification

```python
def classify_query_complexity(query: str, entities: QueryEntities) -> QueryComplexity:
    """
    Classify query complexity to determine retrieval depth and prompt selection.
    """
    # Simple: single planet, single house, no tradition comparison
    if (len(entities.planets) <= 1 and len(entities.houses) <= 1
            and len(entities.traditions) <= 1
            and entities.query_type == "factual"):
        return QueryComplexity.SIMPLE

    # Comparative: explicitly asking to compare traditions
    if entities.query_type == "comparative" or len(entities.traditions) > 1:
        return QueryComplexity.COMPARATIVE

    # Complex: multiple planets, multiple houses, procedural
    return QueryComplexity.COMPLEX
```

---

## 11. Prompt Versioning

### 11.1 Version Registry

All prompts are versioned files stored in the `prompts/` directory:

```
packages/akre-core/src/akre_core/prompts/
  grounding_v1.txt              # System prompt v1 (current production)
  grounding_v2.txt              # Future: chain-of-thought version
  answer_instructions_v1.txt    # Answer instructions v1 (current production)
  answer_instructions_v2.txt    # Future: structured output version
  entity_extraction_v1.txt      # Entity extraction prompt
  CHANGELOG.md                  # Prompt change history
```

### 11.2 Version Metadata

```python
# packages/akre-core/src/akre_core/prompts/registry.py

PROMPT_VERSIONS: dict[str, PromptMetadata] = {
    "grounding_v1": PromptMetadata(
        version="v1",
        file="grounding_v1.txt",
        created="2026-03-01",
        description="Production grounding prompt. 7 rules. Includes tradition separation.",
        breaking_change=False,
        min_model="gpt-4o",
        token_count=810,
        eval_precision_at_5=0.87,
        eval_faithfulness=0.96,
    ),
    "grounding_v2": PromptMetadata(
        version="v2",
        file="grounding_v2.txt",
        created=None,   # Not yet created
        description="Future: chain-of-thought reasoning for complex multi-hop questions.",
        breaking_change=True,
    ),
}
```

### 11.3 Version Change Rules

```
MAJOR VERSION (v1 → v2):
  - Any change to RULES 1-7 semantics
  - Any change to fallback phrase wording
  - Any change to citation format
  - Requires: full eval suite pass before promotion to production
  - Requires: 48-hour canary deployment at 5% traffic

MINOR VERSION (v1.0 → v1.1):
  - Wording improvements that don't change semantics
  - Addition of examples without changing rules
  - Requires: regression test suite pass

PATCH (v1.0.0 → v1.0.1):
  - Typo fixes
  - Whitespace normalisation
  - No evaluation required
```

### 11.4 Active Version Configuration

```python
# Controlled by environment variable — allows hot-swap without redeploy

# config.py
class CoreSettings(BaseSettings):
    prompt_system_version:       str = "v1"   # Default
    prompt_instructions_version: str = "v1"
    prompt_entity_extract_version: str = "v1"

# Version logged on every query for correlation with eval results
logger.info("llm.generation_started",
    prompt_system_version=settings.prompt_system_version,
    prompt_instructions_version=settings.prompt_instructions_version,
)
```

### 11.5 CHANGELOG.md Template

```markdown
# Prompt Engineering Changelog

## v1.0.0 — 2026-03-01
**Initial production release**
- 7 mandatory rules in system prompt
- Exact fallback phrase: "The answer to this question is not available..."
- Citation format: [Book Title, Section]
- Tradition separation rule (RULE 5)
- Sanskrit terminology preservation (RULE 6)
- Evaluated: Precision@5=0.87, Faithfulness=0.96

## v1.0.1 — TBD
**Pending improvements identified in evaluation**
- Clarify RULE 4 to include additional speculation phrases
- Add example citation format to answer instructions
```

---

## 12. Prompt Testing Strategy

### 12.1 Test Suite Structure

```
eval/
  prompts/
    test_cases/
      factual_queries.jsonl         # 80 factual Q&A pairs with expected sources
      comparative_queries.jsonl     # 20 tradition comparison Q&A pairs
      fallback_queries.jsonl        # 40 out-of-scope queries (should trigger fallback)
      definitional_queries.jsonl    # 20 definition Q&A pairs
    expected_formats/
      factual_format_check.py       # Validates citation presence, no prohibited patterns
      fallback_format_check.py      # Validates exact fallback phrase
    results/
      {version}_{date}_results.json # Evaluation run results
```

### 12.2 Automated Test Runner

```python
# eval/prompts/run_prompt_eval.py

import json
from pathlib import Path
from akre_core.generation.prompt_builder import PromptBuilder
from akre_core.generation.llm_client import LLMClient

TEST_CASES_DIR = Path("eval/prompts/test_cases")


def run_prompt_evaluation(
    prompt_version: str,
    test_file: str,
    sample_n: int | None = None,
) -> PromptEvalResult:
    """
    Run evaluation for a specific prompt version against a test file.

    Args:
        prompt_version: "v1", "v2", etc.
        test_file: "factual_queries.jsonl"
        sample_n: Run on N random samples (None = full set)
    """
    builder = PromptBuilder(system_version=prompt_version)
    llm = LLMClient(settings)

    cases = load_test_cases(TEST_CASES_DIR / test_file, sample_n)
    results = []

    for case in cases:
        # Build prompt using test case's mock retrieved chunks
        prompt = builder.build(
            query=case.query,
            chunks=case.mock_chunks,    # Pre-loaded from test case
        )

        # Generate answer
        answer = llm.generate_sync(
            system=prompt.system,
            user=prompt.user,
            temperature=0.1,
        )

        # Validate answer
        validation = validate_answer(answer, case.mock_chunks)

        # Score against expected answer
        scores = score_answer(
            generated=answer,
            expected=case.expected_answer,
            expected_citations=case.expected_citations,
        )

        results.append(TestCaseResult(
            query_id=case.id,
            query=case.query,
            answer=answer,
            is_fallback=validation.is_fallback,
            phantom_citations=validation.phantom_citations,
            prohibited_patterns=validation.prohibited_patterns,
            has_citations=validation.has_citations,
            citation_match_score=scores.citation_match,
            answer_coverage_score=scores.coverage,
        ))

    return PromptEvalResult(
        prompt_version=prompt_version,
        test_file=test_file,
        total_cases=len(results),
        fallback_precision=calculate_fallback_precision(results),
        citation_accuracy=calculate_citation_accuracy(results),
        prohibited_pattern_rate=calculate_prohibited_rate(results),
        answer_coverage=calculate_coverage(results),
    )
```

### 12.3 Test Case Format

```jsonl
// eval/prompts/test_cases/factual_queries.jsonl
// One JSON object per line

{
    "id": "factual_001",
    "query": "What does Saturn in the 7th house indicate for marriage?",
    "query_type": "factual",
    "mock_chunks": [
        {
            "book_title": "Brihat Parasara Hora Shastra",
            "section_title": "Effects of Saturn in Houses",
            "page_number": 187,
            "text": "When Saturn occupies the seventh house from the ascendant...",
            "rerank_score": 0.94,
            "vector_score": 0.89
        }
    ],
    "expected_answer_contains": [
        "delay",
        "marriage",
        "Brihat Parasara"
    ],
    "expected_citations": ["Brihat Parasara Hora Shastra"],
    "should_be_fallback": false,
    "prohibited_patterns_check": true
}
```

### 12.4 Regression Testing on Prompt Changes

```python
# eval/prompts/regression_check.py

REGRESSION_THRESHOLDS = {
    "fallback_precision":      0.80,   # Minimum: 80% of fallbacks are correct
    "citation_accuracy":       0.90,   # Minimum: 90% of citations match context
    "prohibited_pattern_rate": 0.02,   # Maximum: 2% of answers contain prohibited patterns
    "answer_coverage":         0.75,   # Minimum: 75% coverage of expected answer points
}

def check_regression(
    new_results: PromptEvalResult,
    baseline_file: str = "eval/prompts/results/baseline.json",
) -> RegressionReport:
    """
    Compare new eval results against baseline.
    Fails if any metric drops beyond threshold.
    """
    baseline = load_baseline(baseline_file)
    failures = []

    for metric, threshold in REGRESSION_THRESHOLDS.items():
        new_value    = getattr(new_results, metric)
        baseline_val = getattr(baseline, metric)

        # Metric is "rate" (lower is worse = citation_accuracy, fallback_precision)
        if metric in ("fallback_precision", "citation_accuracy", "answer_coverage"):
            if new_value < threshold:
                failures.append(f"{metric}: {new_value:.3f} below threshold {threshold}")
        # Metric is "error rate" (higher is worse = prohibited_pattern_rate)
        else:
            if new_value > threshold:
                failures.append(f"{metric}: {new_value:.3f} above threshold {threshold}")

    return RegressionReport(passed=not failures, failures=failures)
```

---

## 13. Prompt Failure Scenarios

### 13.1 Failure Taxonomy

| Failure Type | Cause | Detection | Mitigation |
|-------------|-------|-----------|------------|
| True fallback | Query genuinely not in corpus | `is_fallback=True` + query log | Expand corpus; surface as gap |
| False fallback | Retrieval failed; answer is in corpus | `is_fallback=True` + manual check | Improve retrieval; lower rerank threshold |
| Phantom citation | LLM cited a book not in context | `phantom_citations` non-empty | Post-generation flag; log for review |
| Prohibited language | LLM used speculation phrasing | `prohibited_patterns` non-empty | Strengthen RULE 4; retrain classifier |
| Tradition blending | LLM mixed Vedic/Western without headings | Manual review | Strengthen RULE 5; add examples |
| Over-hedging | LLM added excessive uncertainty | Answer length check; manual review | Strengthen RULE 4 for uncertainty language |
| Incomplete answer | LLM truncated mid-explanation | Answer ends mid-sentence | Increase `max_tokens`; check RULE 7 |
| Context ignored | LLM answered from training data | Citation check fails | Temperature reduction; stronger RULE 1 |

### 13.2 Mitigation Strategies by Scenario

**Scenario: Insufficient context (true fallback)**

```
User Query: "What is the effect of Uranus in the 12th house in Vedic astrology?"

Problem: Uranus is a Western planet not used in classical Vedic astrology.
         The knowledge base may contain no Vedic texts mentioning Uranus.

Pipeline behaviour:
1. Retrieval returns low-scored chunks about 12th house in general
2. Reranker score < 0.40 → FallbackGate triggers
3. LLM not called
4. Response: "The answer to this question is not available in the knowledge base."

Monitoring: query_logs.is_fallback=true, query_text="Uranus" → track as corpus gap
Action: Admin reviews; may add relevant Western texts to corpus
```

**Scenario: Ambiguous question**

```
User Query: "Is Saturn good or bad?"

Problem: "Good or bad" depends on context, tradition, house position, dignity.
         Retrieved chunks will likely be diverse and non-specific.

Mitigation via instruction:
- LOW_RELEVANCE_INSTRUCTION is appended when max(rerank_score) < 0.60
- LLM is instructed to note the limitation
- Answer will acknowledge the question's context-dependency

Expected answer pattern:
"The available excerpts do not address whether Saturn is categorically
'good' or 'bad', as these judgments depend on Saturn's house placement,
dignity, and aspects. The excerpts available address specific placements.
If you could provide more context (house, sign, or tradition), a more
specific answer is available from the knowledge base."
```

**Scenario: Conflicting sources**

```
User Query: "Does Saturn in the 2nd house affect wealth negatively or positively?"

Problem: BPHS may say "delays wealth accumulation" while a modern Western
         text says "Saturn here brings disciplined wealth management."

Detection: ConflictPair detected in retrieved chunks
Mitigation: CONFLICT_INSTRUCTION appended

Expected answer:
## Differing Views in the Sources

According to Brihat Parasara Hora Shastra, Saturn in the 2nd bhava (house)
creates delays and obstacles in wealth accumulation... [BPHS, Chapter X]

However, [Modern Western Text] presents a different view: Saturn in the 2nd
house is associated with disciplined, patient wealth-building rather than
impediment... [Modern Text, Chapter Y]

The sources offer different interpretations of this placement. Both are
presented here without resolution, as the available texts represent different
traditions and interpretive frameworks.
```

---

## 14. Token Budget Management

### 14.1 Budget Allocation

```python
# packages/akre-core/src/akre_core/generation/token_budget.py

# GPT-4o context window: 128,000 tokens
# We operate well within this for predictability and cost control

TOKEN_BUDGET = {
    "system_prompt":       800,    # grounding_v1.txt — measured exactly
    "context_chunks":    5_000,    # Retrieved knowledge (configurable)
    "user_query":          500,    # Max 2000 chars ≈ 500 tokens
    "answer_instructions": 200,    # answer_instructions_v1.txt — measured
    "answer_generation": 1_500,    # max_tokens passed to OpenAI API
    # ─────────────────────────────────────────────────
    # Total prompt input:  ~6,500 tokens
    # Total with answer:   ~8,000 tokens
    # Safety margin:       120,000 unused tokens in GPT-4o window
}


def calculate_available_context_budget(
    system_prompt: str,
    query: str,
    instructions: str,
) -> int:
    """
    Calculate how many tokens are available for context chunks
    given the fixed components of the prompt.
    """
    used = (
        len(ENC.encode(system_prompt))
        + len(ENC.encode(query))
        + len(ENC.encode(instructions))
        + TOKEN_BUDGET["answer_generation"]
        + 100  # Safety buffer for formatting overhead
    )
    available = TOKEN_BUDGET["context_chunks"]
    return min(available, 128_000 - used - 500)  # Never exceed 128k - 500 buffer
```

### 14.2 Dynamic Budget Adjustment

```python
def adjust_context_budget_for_query(
    query: str,
    query_type: QueryType,
) -> int:
    """
    Adjust context token budget based on query type.
    Complex queries may benefit from more context; simple queries don't.
    """
    base_budget = TOKEN_BUDGET["context_chunks"]

    adjustments = {
        QueryType.FACTUAL:      0,        # Standard budget
        QueryType.COMPARATIVE:  +1_000,   # More context for cross-tradition comparison
        QueryType.DEFINITIONAL: -1_000,   # Definition queries need less context
        QueryType.PROCEDURAL:   +500,     # Procedural queries may need formula context
        QueryType.IMAGE_OCR:    -500,     # OCR queries often simpler; save tokens
    }

    adjustment = adjustments.get(query_type, 0)
    return max(2_000, min(7_000, base_budget + adjustment))
```

### 14.3 Token Usage Logging

```python
# Log token usage after every generation for cost monitoring

logger.info("llm.generation_completed",
    prompt_system_tokens=len(ENC.encode(prompt.system)),
    prompt_user_tokens=len(ENC.encode(prompt.user)),
    completion_tokens=response.usage.completion_tokens,
    total_tokens=response.usage.total_tokens,
    estimated_cost_usd=_estimate_cost(response.usage),
    query_id=query_id,
)
```

### 14.4 Cost Estimation

```python
# GPT-4o pricing (March 2026 — update when pricing changes)
GPT4O_INPUT_COST_PER_1K  = 0.005   # USD per 1,000 input tokens
GPT4O_OUTPUT_COST_PER_1K = 0.015   # USD per 1,000 output tokens

def _estimate_cost(usage: OpenAIUsage) -> float:
    input_cost  = (usage.prompt_tokens     / 1000) * GPT4O_INPUT_COST_PER_1K
    output_cost = (usage.completion_tokens / 1000) * GPT4O_OUTPUT_COST_PER_1K
    return round(input_cost + output_cost, 6)

# Typical query cost breakdown:
# System prompt:      800 tokens × $0.005/1k = $0.004
# Context (5 chunks): 2,500 tokens × $0.005/1k = $0.013
# Query + instructions: 700 tokens × $0.005/1k = $0.004
# Answer generation:  800 tokens × $0.015/1k  = $0.012
# ──────────────────────────────────────────────────────
# Total per query: ~$0.033
```

---

## 15. Future Prompt Improvements

### 15.1 Chain-of-Thought Reasoning (v2 Candidate)

For complex multi-hop questions (e.g., "What is the effect of Saturn as the 10th lord in the 7th house for a Taurus ascendant?"), a chain-of-thought prompt could improve answer quality by guiding the LLM through explicit reasoning steps:

```python
# Proposed: grounding_v2.txt — chain-of-thought extension

COT_INSTRUCTION = """\
For complex questions involving multiple planetary positions or conditions,
reason through the answer in explicit steps before giving the final answer:

STEP 1: Identify the specific planetary condition being asked about
STEP 2: Find the excerpt(s) that directly address this condition
STEP 3: Identify any modifying factors mentioned in the excerpts
STEP 4: Synthesise the above into a final answer

Format your steps as:
<reasoning>
Step 1: ...
Step 2: ...
Step 3: ...
Step 4: ...
</reasoning>
<answer>
[Your final answer with citations]
</answer>

Only the content inside <answer> tags will be shown to the user.
"""
```

### 15.2 Dynamic Prompt Construction

Future: Build system prompt dynamically from modular components based on query analysis:

```python
# Proposed: PromptBuilder v2 with modular composition

PROMPT_MODULES = {
    "base":              load("grounding_base.txt"),         # Always included
    "tradition_sep":     load("module_tradition_sep.txt"),   # For comparative queries
    "cot_reasoning":     load("module_cot.txt"),             # For complex queries
    "uncertainty":       load("module_uncertainty.txt"),     # For ambiguous queries
    "procedural":        load("module_procedural.txt"),      # For calculation queries
    "multi_conflict":    load("module_conflict.txt"),        # For conflicting sources
}

def build_dynamic_system_prompt(query_analysis: QueryAnalysis) -> str:
    modules = [PROMPT_MODULES["base"]]
    if query_analysis.is_comparative: modules.append(PROMPT_MODULES["tradition_sep"])
    if query_analysis.is_complex:     modules.append(PROMPT_MODULES["cot_reasoning"])
    if query_analysis.has_conflicts:  modules.append(PROMPT_MODULES["multi_conflict"])
    return "\n\n".join(modules)
```

### 15.3 Structured Output (JSON Mode)

Future: Use GPT-4o's JSON mode to return structured answers that can be formatted by the client:

```python
# Proposed: structured output schema
STRUCTURED_ANSWER_SCHEMA = {
    "answer":     "string",        # Main answer text
    "citations": [{"book": "string", "section": "string", "quote": "string"}],
    "confidence": "high|medium|low|not_found",
    "traditions_covered": ["string"],
    "caveats": ["string"],          # Limitations noted in the answer
    "fallback": "boolean",
}
```

### 15.4 Feedback-Driven Prompt Refinement

Future: Integrate user feedback signals into prompt improvement:

```python
# When users rate answers negatively, capture the failure mode:
FEEDBACK_CATEGORIES = [
    "answer_is_wrong",           # Factual error (phantom citation)
    "answer_not_from_texts",     # LLM used external knowledge
    "answer_incomplete",         # Truncated or missing key points
    "citation_incorrect",        # Wrong book or chapter cited
    "tradition_blended",         # Mixed traditions without separation
    "answer_too_long",           # Padded with unnecessary text
    "answer_too_short",          # Insufficient detail
]

# Feedback patterns → prompt rule adjustments
# e.g., 5+ "tradition_blended" reports in 7 days → strengthen RULE 5 wording
```

---

## Appendix A: Complete File Reference

```
packages/akre-core/src/akre_core/
  prompts/
    grounding_v1.txt              # System prompt (Section 2.2)
    answer_instructions_v1.txt    # Answer instructions (Section 5.1)
    entity_extraction_v1.txt      # Entity extraction prompt (Section 10.2)
    CHANGELOG.md                  # Prompt version history
  generation/
    prompt_builder.py             # PromptBuilder class (Section 3.4)
    llm_client.py                 # LLMClient with validation (Section 7.2)
    token_budget.py               # Token budget management (Section 14)
  pipeline/
    query_normaliser.py           # Query normalisation (Section 10)
```

## Appendix B: LLM Configuration Reference

```python
# Complete LLM call configuration for production

LLM_CALL_CONFIG = {
    "model":            "gpt-4o",
    "temperature":      0.1,        # Near-deterministic; critical for grounding
    "max_tokens":       1_500,      # Answer generation budget
    "top_p":            1.0,        # Not used alongside temperature
    "frequency_penalty": 0.0,       # No penalty needed with low temperature
    "presence_penalty":  0.0,
    "response_format":  {"type": "text"},   # Structured output in v2
    "seed":             None,       # Optional: set for fully deterministic tests
    "timeout":          30,         # Seconds before raising LLMError
}
```

---

*End of Prompt_Design.md*
