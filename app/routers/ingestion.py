from __future__ import annotations

from typing import Optional

from fastapi import (
    APIRouter,
    UploadFile,
    File,
    Query,
    Depends,
    HTTPException,
    status,
)
from sqlalchemy.orm import Session

from app.services.ingestion import ingest_document, ChunkStrategy
from app.services import defenses
from app.services.auth import get_owner
from app.services.deps import get_db
from app.models.schemas import DocumentIngestResponse

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/ingest", response_model=DocumentIngestResponse)
async def ingest_endpoint(
    file: UploadFile = File(...),
    chunk_strategy: ChunkStrategy = Query(
        "fixed",
        description='Chunking strategy: "fixed" or "semantic"',
    ),
    chunk_size: int = Query(
        1000,
        gt=0,
        description="Chunk size in characters (for fixed) or target chars (for semantic)",
    ),
    overlap: int = Query(
        200,
        ge=0,
        description="Overlap in characters between chunks (fixed only)",
    ),
    db: Session = Depends(get_db),
    owner: Optional[str] = Depends(get_owner),
) -> DocumentIngestResponse:
 
    try:
        content = await file.read()
        if not content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty",
            )

        result = ingest_document(
            db=db,
            content=content,
            filename=file.filename or "uploaded_file",
            mime_type=file.content_type or "application/octet-stream",
            chunk_strategy=chunk_strategy,
            chunk_size=chunk_size,
            overlap=overlap,
            owner=owner if defenses.enabled("OWNER_SCOPING") else None,
        )

        return DocumentIngestResponse(
            document_id=result.document_id,
            filename=result.filename,
            mime_type=result.mime_type,
            num_chunks=result.num_chunks,      # may be None for duplicates
            chunk_strategy=result.chunk_strategy,
            chunk_size=result.chunk_size,
            overlap=result.overlap,
            size_bytes=result.size_bytes,
            checksum=result.checksum,
            skipped_duplicate=result.skipped_duplicate,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()  # this will print the real error in the terminal
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Unexpected error during ingestion: {e}",
        )