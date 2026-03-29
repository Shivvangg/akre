import logging
from core.config.settings import settings


def get_logger(name: str) -> logging.Logger:
    """Return a logger configured for the given module name."""
    return logging.getLogger(name)


# Global default logger for generic use
logger = get_logger(settings.APP_NAME)
