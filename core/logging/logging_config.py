import logging
import sys
from core.config.settings import settings


def setup_logging():
    """Initialize centralized logging configuration."""
    log_format = (
        "%(asctime)s | %(levelname)-8s | "
        f"%(name)s[{settings.APP_NAME}] | "
        "%(message)s"
    )

    logging.basicConfig(
        level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
        format=log_format,
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
        ],
    )

    # Suppress verbose third-party loggers
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

    logger = logging.getLogger(__name__)
    logger.debug("Logging has been initialized.")
