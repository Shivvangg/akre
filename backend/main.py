from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.config.settings import settings
from core.logging.logging_config import setup_logging
from core.errors.error_handler import setup_exception_handlers
from backend.api_router import api_router


def create_app() -> FastAPI:
    """Application factory for the AKRE FastAPI instance."""
    setup_logging()

    app = FastAPI(
        title=settings.APP_NAME,
        description="Astrology Knowledge Retrieval Engine — Backend API",
        version="0.1.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Restrict in production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    setup_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")

    @app.get("/")
    async def root():
        """Root endpoint — confirms the API is reachable."""
        return {"message": "Welcome to the AKRE Backend API"}

    return app


app = create_app()
