from __future__ import annotations

from typing import Generator
import os

from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.models.sql import SessionLocal
from app.services.embeddings_fastembed import FastEmbedder
from app.services.vectorstore_qdrant import QdrantStore


# Configuration (from environment variables) 

# Qdrant configuration (defaults match your local Docker run)
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "documents")


# Shared singletons: embedder + Qdrant client/store 

# One FastEmbed model for the whole app
embedder = FastEmbedder()

# Qdrant HTTP client
qdrant_client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)

# Wrapper that ensures the collection exists with the right vector dim
qdrant_store = QdrantStore(
    client=qdrant_client,
    collection=QDRANT_COLLECTION,
    dim=embedder.dim(),
)


# DB session dependency for FastAPI routes 

def get_db() -> Generator[Session, None, None]:
    """
    Yields a SQLAlchemy Session, and closes it after the request.
    Use in routes as: db: Session = Depends(get_db)
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()