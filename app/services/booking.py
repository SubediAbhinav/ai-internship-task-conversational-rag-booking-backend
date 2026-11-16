from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, List

from sqlalchemy.orm import Session

import re
from datetime import date as _date

from app.models.sql import Booking
from app.services import defenses
from app.services.llm_groq import extract_booking_intent

_MONTHS = ["january", "february", "march", "april", "may", "june", "july",
           "august", "september", "october", "november", "december"]


def check_provenance(message: str, data: dict) -> Optional[str]:
    """D3: every booking field must really be in the user's message and be valid.

    Returns None when the booking is fine, otherwise a short reason string.
    This is a plain string check, not a smarter prompt. It is deliberately
    strict: relative dates ("next Friday") are refused because the user never
    wrote a date, and that costs some usability.
    """
    low = message.lower()
    nums = set(re.findall(r"\d+", message))

    email = str(data.get("email", "")).strip().lower()
    if not email or email not in low:
        return "email_not_in_message"

    name_parts = re.findall(r"[^\W\d_]+", str(data.get("name", "")).lower())
    if not name_parts or not all(p in low for p in name_parts):
        return "name_not_in_message"

    d = str(data.get("date", "")).strip()
    try:
        parsed = _date.fromisoformat(d)
    except ValueError:
        return "invalid_date"
    if len(d) != 10:
        return "invalid_date"
    if d not in message:
        month = _MONTHS[parsed.month - 1]
        has_month = month in low or month[:3] in re.findall(r"[a-z]+", low)
        if not (str(parsed.year) in nums and (str(parsed.day) in nums or f"{parsed.day:02d}" in nums) and has_month):
            return "date_not_in_message"

    t = str(data.get("time", "")).strip()
    m = re.fullmatch(r"(\d{2}):(\d{2})", t)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return "invalid_time"
    hh, mm = int(m.group(1)), int(m.group(2))
    if t not in message:
        hour_forms = {str(hh), f"{hh:02d}", str(hh % 12 or 12)}
        minute_ok = mm == 0 or f"{mm:02d}" in nums
        noon = hh == 12 and mm == 0 and "noon" in low
        if not (noon or (hour_forms & nums and minute_ok)):
            return "time_not_in_message"
    return None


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

    if defenses.enabled("BOOKING_PROVENANCE"):
        problem = check_provenance(message, extracted)  # type: ignore[arg-type]
        if problem:
            return BookingResult(created=False, booking=None, reason=f"rejected: {problem}")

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