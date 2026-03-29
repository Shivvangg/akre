from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from core.errors.exceptions import AppException
from core.logging.logger import get_logger

logger = get_logger(__name__)


def setup_exception_handlers(app: FastAPI):
    """Register global exception handlers for the FastAPI app."""

    @app.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException):
        logger.error(f"AppException at {request.url}: {exc.message}")
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": True, "message": exc.message},
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.error(f"Unhandled Exception at {request.url}: {str(exc)}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"error": True, "message": "Internal Server Error"},
        )
