import time
import uuid

from schemas.query import QueryRequest, QueryResponse
from rag.retriever import Retriever
from rag.generator import Generator
from core.logging.query_logger import log_query

class QueryService:
    """Orchestrates the retrieval and generation pipeline."""
    
    def __init__(self):
        self.retriever = Retriever()
        self.generator = Generator()
    
    def answer(self, request: QueryRequest) -> QueryResponse:
        """Process the incoming textual RAG query."""
        start_time = time.time()
        request_id = str(uuid.uuid4())
        
        # 1. Retrieve knowledge containing snippet and term-overlapp score
        scored_snippets = self.retriever.retrieve(
            query=request.query, 
            tradition=request.tradition
        )
        
        # 2. Generate grounded answer and compute score-based confidence
        answer_text, confidence = self.generator.generate(scored_snippets)
        
        # 3. Strip scores and construct response mapping 
        final_snippets = [snippet for snippet, score in scored_snippets]
        
        response = QueryResponse(
            answer=answer_text,
            sources=final_snippets,
            confidence=confidence
        )
        
        # 4. Log telemetry
        latency_ms = int((time.time() - start_time) * 1000)
        log_query(
            request_id=request_id,
            query=request.query,
            tradition=request.tradition,
            confidence=confidence,
            latency_ms=latency_ms,
            snippets_count=len(final_snippets)
        )
        
        return response
