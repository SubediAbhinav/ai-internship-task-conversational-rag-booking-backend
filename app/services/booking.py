from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, List

from sqlalchemy.orm import Session

from app.models.sql import Booking
from app.services.llm_groq import extract_booking_intent


@dataclass
class BookingInfo:
 
    id: int
    name: str
    email: str
    date: str  # ISO date string, e.g., "2025-01-31"
    time: str  # 24h time string, e.g., "15:30"
    source_session_id: str


@dataclass
class BookingResult:
  
    created: bool
    booking: Optional[BookingInfo]
    reason: Optional[str] = None   # e.g. "no_intent", "missing_fields", "slot_unavailable"


def _missing_fields(data: dict) -> List[str]:
  
    required = ["name", "email", "date", "time"]
    missing: List[str] = []
    for f in required:
        if not str(data.get(f, "")).strip():
            missing.append(f)
    return missing


def maybe_create_booking(
    db: Session,
    *,
    message: str,
    session_id: str,
) -> BookingResult:

    extracted = extract_booking_intent(message)

    # 1) Check intent
    if extracted["intent"] != "book_interview":
        return BookingResult(created=False, booking=None, reason="no_intent")

    # 2) Check for missing fields
    missing = _missing_fields(extracted)
    if missing:
        # Could be used by the chat layer to ask follow-up questions
        return BookingResult(
            created=False,
            booking=None,
            reason=f"missing_fields: {', '.join(missing)}",
        )

    # Normalize date/time from extraction
    date = str(extracted["date"]).strip()
    time = str(extracted["time"]).strip()

    # 3) Validate slot availability: prevent double-booking same date+time
    existing = (
        db.query(Booking)
        .filter(Booking.date == date, Booking.time == time)
        .first()
    )
    if existing is not None:
        # Slot is already taken by some booking (any session/name/email)
        return BookingResult(
            created=False,
            booking=None,
            reason="slot_unavailable",
        )

    # 4) All good -> persist to DB
    booking_row = Booking(
        name=extracted["name"],
        email=extracted["email"],
        date=date,
        time=time,
        source_session_id=session_id,
    )
    db.add(booking_row)
    db.commit()
    db.refresh(booking_row)

    info = BookingInfo(
        id=booking_row.id,
        name=booking_row.name,
        email=booking_row.email,
        date=booking_row.date,
        time=booking_row.time,
        source_session_id=booking_row.source_session_id,
    )

    return BookingResult(created=True, booking=info, reason=None)