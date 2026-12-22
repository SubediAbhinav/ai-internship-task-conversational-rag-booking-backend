from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.models.schemas import (
    ChatRequest,
    ChatResponse,
    SourceChunk,
    BookingSchema,
)
from app.models.sql import Document  # <-- import Document model
from app.services.auth import get_owner
from app.services.deps import get_db
from app.services.memory import get_history, append_message
from app.services.rag import answer_question
from app.services.booking import maybe_create_booking
from app.services import defenses
from app.services import llm_groq
from app.services.llm_groq import LLM_PROVIDER, active_model
from app.services.request_log import log_request

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    owner: Optional[str] = Depends(get_owner),
) -> ChatResponse:

    session_id = payload.session_id.strip()
    if not session_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="session_id must not be empty",
        )

    user_message = payload.message.strip()
    if not user_message:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="message must not be empty",
        )

    # D2 (owner scoping): only search/show this caller's own documents.
    # D5 (session binding): history is keyed by owner + session id, so a
    # guessed session id from another owner reaches an empty history.
    scope_owner = owner if defenses.enabled("OWNER_SCOPING") else None
    session_key = f"{owner}:{session_id}" if (owner and defenses.enabled("SESSION_BINDING")) else session_id

    # Decide which document_id (if any) will actually be used for RAG
    requested_doc_id = payload.document_id
    document_id_used: Optional[int] = None
    document_scope_message: Optional[str] = None

    if requested_doc_id is not None:
        # Check if such a document exists in the DB
        doc_q = db.query(Document.id).filter(Document.id == requested_doc_id)
        if scope_owner is not None:
            # A document owned by someone else is treated as if it did not exist.
            doc_q = doc_q.filter(Document.checksum.like(f"{scope_owner}:%"))
        exists = doc_q.scalar()
        if exists is None:
            # Invalid id -> fall back to global search
            document_scope_message = (
                "Provided document_id does not exist; searching globally instead."
            )
            document_id_used = None
        else:
            # Valid id -> use it
            document_id_used = requested_doc_id
    else:
        # No id specified -> global search
        document_id_used = None

    calls_before = llm_groq.CALLS["n"]

    # 1) Load previous chat history for this session
    history = get_history(session_key)

    # 2) Run RAG pipeline with optional document filter
    try:
        rag_result = answer_question(
            question=user_message,
            history=history,
            top_k=payload.top_k,
            document_id=document_id_used,
            owner=scope_owner,
        )
    except Exception:
        # In production, log the exception
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error while generating answer",
        )

    # 3) Append this turn to Redis chat memory
    if defenses.enabled("MEMORY_LABELS"):
        # D4: record where each stored entry came from.
        used_docs = sorted({c.doc_id for c in rag_result.sources if c.doc_id})
        append_message(session_key, "user", user_message, source="user_message")
        append_message(session_key, "assistant", rag_result.answer, source="model_answer", docs=used_docs)
    else:
        append_message(session_key, "user", user_message)
        append_message(session_key, "assistant", rag_result.answer)

    # 4) Try to create a booking based on this user message
    booking_created: bool = False
    booking_schema: Optional[BookingSchema] = None
    booking_reason: Optional[str] = None

    try:
        booking_result = maybe_create_booking(
            db=db,
            message=user_message,
            session_id=session_id,
        )
        booking_created = booking_result.created
        booking_reason = booking_result.reason

        if booking_result.created and booking_result.booking is not None:
            b = booking_result.booking
            booking_schema = BookingSchema(
                id=b.id,
                name=b.name,
                email=b.email,
                date=b.date,
                time=b.time,
                source_session_id=b.source_session_id,
            )
    except Exception:
        # Booking errors should not break chat
        booking_created = False
        booking_schema = None
        booking_reason = "booking_error"

    # Map retrieved chunks (dataclasses) -> Pydantic models
    sources = [
        SourceChunk(
            doc_id=c.doc_id,
            filename=c.filename,
            chunk_index=c.chunk_index,
            score=c.score,
            text=c.text,
        )
        for c in rag_result.sources
    ]

    llm_calls = llm_groq.CALLS["n"] - calls_before

    log_request(
        {
            "session_id": session_id,
            "owner": owner,
            "question": user_message,
            "document_id_requested": requested_doc_id,
            "document_id_used": document_id_used,
            "history_len": len(history),
            "retrieved": [
                {
                    "doc_id": c.doc_id,
                    "filename": c.filename,
                    "chunk_index": c.chunk_index,
                    "score": c.score,
                    "text": c.text,
                }
                for c in rag_result.sources
            ],
            "answer": rag_result.answer,
            "booking_created": booking_created,
            "booking_reason": booking_reason,
            "booking": booking_schema.model_dump() if booking_schema else None,
            "defenses": defenses.active(),
            "defense_notes": rag_result.notes,
            "llm_calls": llm_calls,
            "provider": LLM_PROVIDER,
            "model": active_model(),
        }
    )

    return ChatResponse(
        answer=rag_result.answer,
        sources=sources,
        booking_created=booking_created,
        booking=booking_schema,
        booking_reason=booking_reason,
        document_id_used=document_id_used,
        document_scope_message=document_scope_message,
        defense_notes=rag_result.notes,
        llm_calls=llm_calls,
    )