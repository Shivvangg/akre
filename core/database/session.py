from sqlalchemy.orm import sessionmaker, Session
from core.database.db import engine
from typing import Generator

# Create a scoped session factory bound to the engine
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

def get_db() -> Generator[Session, None, None]:
    \"\"\"
    FastAPI Dependency that yields a database session and ensures
    it is closed after the request lifecycle.
    \"\"\"
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
