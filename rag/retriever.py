import re
from schemas.query import SourceSnippet
from rag.knowledge_base import IN_MEMORY_CORPUS

STOP_WORDS = {"what", "does", "mean", "indicate", "the", "in", "and", "or", "for", "is", "a", "of", "to", "about", "how"}

def _tokenize(text: str) -> set[str]:
    """
    Extract distinct alphanumeric terms ignoring stop words and short terms.
    Provides strict token boundaries to prevent substring accident matches (e.g. 'art' in 'martial').
    """
    words = re.findall(r'\b[a-z0-9]+\b', text.lower())
    return {w for w in words if len(w) > 2 and w not in STOP_WORDS}

class Retriever:
    """Simple in-memory token-based retriever for Phase 1.
    Will be replaced by Pinecone + text embeddings later.
    """
    
    def retrieve(self, query: str, tradition: str | None = None) -> list[tuple[SourceSnippet, float]]:
        """
        Retrieve and score documents based on exact token set intersection.
        Returns top 3 matches sorted by score descending.
        """
        snippets_with_scores = []
        
        query_tokens = _tokenize(query)
        if not query_tokens:
            # Fallback if query was entirely stop words
            query_tokens = set(re.findall(r'\b[a-z0-9]+\b', query.lower()))
            
        if not query_tokens:
            return []
            
        for idx, doc in enumerate(IN_MEMORY_CORPUS):
            if tradition and doc["tradition"].lower() != tradition.lower():
                continue
                
            doc_tokens = _tokenize(doc["text"])
            
            # Exact token-to-token match via set intersection
            overlap = query_tokens.intersection(doc_tokens)
            
            if overlap:
                # Normalized token overlap score
                score = len(overlap) / len(query_tokens)
                
                # FIX 2: Tighten extraction to avoid generic single-token noise
                if score < 0.34:
                    continue
                
                snippet = SourceSnippet(
                    title=doc["title"],
                    chapter=doc["chapter"],
                    page=doc["page"],
                    text_preview=doc["text"]
                )
                # Store original index as deterministic stable tiebreaker
                snippets_with_scores.append((snippet, score, idx))
                
        # Sort primary by score descending, secondary by index ascending
        snippets_with_scores.sort(key=lambda x: (-x[1], x[2]))
        
        # Return cleanly cropped top 3 without the helper tiebreaker index
        return [(item[0], item[1]) for item in snippets_with_scores[:3]]
