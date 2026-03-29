from sqlalchemy import create_engine
from core.config.settings import settings

# Create database engine with connection pooling enabled
engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,  # Check connection liveness on checkout
    pool_size=10,        # Number of connections to keep open
    max_overflow=20      # Max extra connections if the pool is full
)
