from rag.retriever import Retriever
from rag.prompt_builder import PromptBuilder
from rag.generator import Generator

class RAGPipeline:
    \"\"\"
    Placeholder orchestrator for the complete Retrieval Augmented Generation flow.
    \"\"\"
    def __init__(self):
        self.retriever = Retriever()
        self.prompt_builder = PromptBuilder()
        self.generator = Generator()

    def run(self, query: str) -> str:
        \"\"\"
        Execute the RAG pipeline end-to-end.
        \"\"\"
        context = self.retriever.retrieve(query)
        prompt = self.prompt_builder.build(query, context)
        response = self.generator.generate(prompt)
        return response
