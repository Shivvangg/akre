from core.config.settings import get_settings


def load_config():
    """Helper to manually trigger config loading outside FastAPI DI."""
    return get_settings()
