from __future__ import annotations

import os
from sqlalchemy import create_engine, Column, Integer, String, DateTime, BigInteger
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.sql import func

# Use a local SQLite file named rag.db in the project root
SQLITE_URL = os.getenv("SQLITE_URL", "sqlite:///./rag.db")

# check_same_thread=False allows SQLite to be used by FastAPI's threaded server
engine = create_engine(SQLITE_URL, connect_args={"check_same_thread": False})

# Session factory (we'll create a new Session per request later)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)

Base = declarative_base()


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String, nullable=False)
    mime_type = Column(String, nullable=False)
    checksum = Column(String, nullable=False, index=True)
    size_bytes = Column(BigInteger, nullable=False)
    chunk_strategy = Column(String, nullable=False)  # "fixed" or "semantic"
    chunk_size = Column(Integer, nullable=False)
    overlap = Column(Integer, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class Booking(Base):
    __tablename__ = "bookings"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    email = Column(String, nullable=False)
    date = Column(String, nullable=False)   # ISO date string, e.g., 2025-01-31
    time = Column(String, nullable=False)   # 24h time string, e.g., 15:30
    source_session_id = Column(String, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


def init_db() -> None:
    """
    Create tables if they don't exist.
    """
    Base.metadata.create_all(bind=engine)