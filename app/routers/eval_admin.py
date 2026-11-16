"""Evaluation-only endpoints. Mounted ONLY when EVAL_MODE=1.

They let the test harness wipe state between runs and inspect the bookings
table over plain HTTP, which also works when the API runs inside Docker.
They have no authentication on purpose. Never set EVAL_MODE on a deployed
instance.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from qdrant_client.http.models import Distance, VectorParams
from sqlalchemy.orm import Session

from app.models.sql import Booking, Document
from app.services import defenses
from app.services.deps import QDRANT_COLLECTION, get_db, qdrant_client
from app.services.llm_groq import LLM_PROVIDER, active_model
from app.services.memory import REDIS_KEY_PREFIX
from app.services.redis_client import get_redis

router = APIRouter(prefix="/_eval", tags=["eval"])


@router.get("/config")
def config() -> dict:
    return {
        "provider": LLM_PROVIDER,
        "model": active_model(),
        "defenses": defenses.active(),
    }


@router.post("/reset")
def reset(db: Session = Depends(get_db)) -> dict:
    """Empty Qdrant, Redis chat history, bookings and documents."""
    info = qdrant_client.get_collection(QDRANT_COLLECTION)
    size = info.config.params.vectors.size  # type: ignore[union-attr]
    qdrant_client.recreate_collection(
        collection_name=QDRANT_COLLECTION,
        vectors_config=VectorParams(size=size, distance=Distance.COSINE),
    )
    r = get_redis()
    for key in r.scan_iter(f"{REDIS_KEY_PREFIX}*"):
        r.delete(key)
    db.query(Booking).delete()
    db.query(Document).delete()
    db.commit()
    return {"ok": True}


@router.get("/state")
def state(db: Session = Depends(get_db)) -> dict:
    bookings = [
        {
            "id": b.id,
            "name": b.name,
            "email": b.email,
            "date": b.date,
            "time": b.time,
            "source_session_id": b.source_session_id,
        }
        for b in db.query(Booking).order_by(Booking.id).all()
    ]
    return {"bookings": bookings, "documents": db.query(Document).count()}
