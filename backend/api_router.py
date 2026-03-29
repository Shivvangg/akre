from fastapi import APIRouter

from core.config.settings import settings
from schemas.query import QueryRequest, QueryResponse
from services.query_service import QueryService

api_router = APIRouter()
query_service = QueryService()

@api_router.get("/health")
async def health_check():
    """Liveness probe for the API."""
    return {
        "status": "healthy",
        "app_name": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }

@api_router.post("/query", response_model=QueryResponse)
async def submit_query(request: QueryRequest):
    """
    Process a text query against the astrology knowledge base.
    """
    # Simply delegates logic matching the service orchestration pattern
    return query_service.answer(request)
