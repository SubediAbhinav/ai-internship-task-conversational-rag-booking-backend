from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, List, Optional, cast

import hashlib
from sqlalchemy.orm import Session

from app.models.sql import Document
from app.services.parsing_pdf import extract_text_from_pdf
from app.services.chunking import chunk_fixed, chunk_semantic
from app.services.deps import embedder, qdrant_store


ChunkStrategy = Literal["fixed", "semantic"]


@dataclass
class IngestResult:
    """
    Summary of what happened during ingestion.
    If skipped_duplicate is True, no new embeddings/vectors were created.
    """
    document_id: int
    filename: str
    mime_type: str
    num_chunks: Optional[int]  # may be None for duplicates
    chunk_strategy: ChunkStrategy
    chunk_size: int
    overlap: int
    size_bytes: int
    checksum: str
    skipped_duplicate: bool = False  # True if an existing Document was reused


def _extract_text_by_type(content: bytes, filename: str, mime_type: str) -> str:

    lname = filename.lower()

    if mime_type == "application/pdf" or lname.endswith(".pdf"):
        text = extract_text_from_pdf(content)
    elif mime_type == "text/plain" or lname.endswith(".txt"):
        # Assumes UTF-8-ish text; 'ignore' avoids hard failures on odd bytes
        text = content.decode("utf-8", errors="ignore")
    else:
        raise ValueError(f"Unsupported file type: {mime_type} (filename={filename})")

    text = text.strip()
    if not text:
        raise ValueError("Extracted text is empty")

    return text


def _chunk_text(
    text: str,
    strategy: ChunkStrategy,
    chunk_size: int,
    overlap: int,
) -> List[str]:
    """
    Apply either fixed-size or semantic chunking.
    For semantic chunking, `chunk_size` is treated as target characters per chunk.
    """
    if strategy == "fixed":
        return chunk_fixed(text, chunk_size=chunk_size, overlap=overlap)
    elif strategy == "semantic":
        # Re-use the global embedder to get sentence embeddings
        return chunk_semantic(
            text=text,
            embed_fn=embedder.embed_np,
            target_chars=chunk_size,
        )
    else:
        raise ValueError(f"Unknown chunking strategy: {strategy}")


def ingest_document(
    db: Session,
    *,
    content: bytes,
    filename: str,
    mime_type: str,
    chunk_strategy: ChunkStrategy = "fixed",
    chunk_size: int = 1000,
    overlap: int = 200,
    owner: Optional[str] = None,
) -> IngestResult:

    # Basic file metadata
    size_bytes = len(content)
    checksum = hashlib.sha256(content).hexdigest()
    if owner is not None:
        # Owner-scoped: the same file uploaded by two owners is two documents,
        # and the stored checksum records who owns it ("owner:sha256").
        checksum = f"{owner}:{checksum}"

    # --- Duplicate detection: reuse existing Document if checksum matches ---
    existing = db.query(Document).filter_by(checksum=checksum).first()
    if existing is not None:
        # Reuse existing metadata; no new Qdrant upserts.
        existing_strategy = cast(ChunkStrategy, existing.chunk_strategy)

        return IngestResult(
            document_id=existing.id,
            filename=existing.filename,
            mime_type=existing.mime_type,
            num_chunks=None,  # not recomputed; you could store this in DB if needed
            chunk_strategy=existing_strategy,
            chunk_size=existing.chunk_size,
            overlap=existing.overlap,
            size_bytes=existing.size_bytes,
            checksum=existing.checksum,
            skipped_duplicate=True,
        )

    # 1) Extract text from PDF or TXT
    text = _extract_text_by_type(content, filename=filename, mime_type=mime_type)

    # 2) Chunk text according to selected strategy
    chunks = _chunk_text(
        text=text,
        strategy=chunk_strategy,
        chunk_size=chunk_size,
        overlap=overlap,
    )
    if not chunks:
        raise ValueError("No chunks produced from text")

    # 3) Embed chunks using FastEmbedder (shared instance)
    vectors = embedder.embed_documents(chunks)  # List[List[float]]

    # 4) Create Document row in SQLite
    doc = Document(
        filename=filename,
        mime_type=mime_type,
        checksum=checksum,
        size_bytes=size_bytes,
        chunk_strategy=chunk_strategy,
        chunk_size=chunk_size,
        overlap=overlap,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)  # get generated ID

    # 5) Upsert chunk vectors into Qdrant with doc_id as payload reference
    qdrant_store.upsert_chunks(
        doc_id=str(doc.id),
        chunks=chunks,
        vectors=vectors,
        filename=filename,
        owner=owner,
    )

    # 6) Return summary
    return IngestResult(
        document_id=doc.id,
        filename=filename,
        mime_type=mime_type,
        num_chunks=len(chunks),
        chunk_strategy=chunk_strategy,
        chunk_size=chunk_size,
        overlap=overlap,
        size_bytes=size_bytes,
        checksum=checksum,
        skipped_duplicate=False,
    )