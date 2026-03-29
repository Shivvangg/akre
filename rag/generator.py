from schemas.query import SourceSnippet
from schemas.enums import ConfidenceLevel

class Generator:
    """Simple deterministic grounded generator for Phase 1.
    Replaces LLM call with strict source-backed formatting.
    """
    
    def generate(self, scored_snippets: list[tuple[SourceSnippet, float]]) -> tuple[str, ConfidenceLevel]:
        """
        Generate grounded answer strictly from snippets relying on retrieved context.
        Returns: answer_text, confidence_level
        """
        if not scored_snippets:
            return (
                "I could not find an answer to that question in the current knowledge base.",
                ConfidenceLevel.NOT_FOUND
            )
            
        # Determine confidence explicitly based on the top retrieval normalized overlap
        top_score = scored_snippets[0][1]
        
        # Exact explicit thresholds mapped directly to overlap score
        if top_score >= 0.7:
            confidence = ConfidenceLevel.HIGH
        elif top_score >= 0.4:
            confidence = ConfidenceLevel.MEDIUM
        else:
            confidence = ConfidenceLevel.LOW
            
        # Strip internal score tuples mapped to response boundaries
        snippets = [s for s, _ in scored_snippets]
        
        # Strictly grounded presentation preventing any unauthorized synthesis 
        if len(snippets) == 1:
            snippet = snippets[0]
            answer = f"Found 1 source:\n- {snippet.title} ({snippet.chapter}): \"{snippet.text_preview}\""
        else:
            answer_parts = [f"Found {len(snippets)} sources:"]
            for snippet in snippets:
                # Do not invent synthesis; just list sources strictly grounded exactly as fetched
                answer_parts.append(f"- {snippet.title} ({snippet.chapter}): \"{snippet.text_preview}\"")
            answer = "\n".join(answer_parts)
            
        return answer, confidence
