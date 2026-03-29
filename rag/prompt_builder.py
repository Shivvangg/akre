class PromptBuilder:
    \"\"\"
    Placeholder for building LLM prompts using retrieved context.
    \"\"\"
    def __init__(self):
        pass

    def build(self, query: str, context: list) -> str:
        \"\"\"
        Combine query and context into a final prompt.
        \"\"\"
        return f"Context: {context}\\n\\nQuery: {query}"
