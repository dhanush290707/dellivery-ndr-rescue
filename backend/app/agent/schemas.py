from datetime import date, datetime, timedelta, timezone
from typing import Literal
from pydantic import BaseModel, Field

IST = timezone(timedelta(hours=5, minutes=30))


def ist_today() -> date:
    return datetime.now(IST).date()


def next_valid_ist_date(start: date | None = None) -> date:
    d = start or ist_today()
    while d.weekday() == 6:  # Sunday
        d += timedelta(days=1)
    return d


def resolve_ist_delivery_date(
    day_offset: int | None = None,
    date_str: str | None = None,
    base_date: date | None = None,
) -> tuple[str | None, str | None]:
    """
    Validates requested re-attempt date against TMS business rules:
    - Must be between today and today + 3 days in IST (inclusive)
    - Must NOT be a Sunday (weekday == 6)
    Returns (iso_date, error_code).
    """
    today = base_date or ist_today()
    target: date | None = None

    if date_str:
        try:
            target = date.fromisoformat(date_str.strip())
        except ValueError:
            return None, "invalid_date_format"
    elif day_offset is not None:
        target = today + timedelta(days=day_offset)
    else:
        # Default to tomorrow if non-Sunday, else day after
        candidate = today + timedelta(days=1)
        if candidate.weekday() == 6:
            candidate += timedelta(days=1)
        target = candidate

    if target < today or target > today + timedelta(days=3):
        return None, "date_out_of_range"
    if target.weekday() == 6:
        return None, "sunday_not_allowed"
    return target.isoformat(), None


class AgentDecision(BaseModel):
    intent: Literal[
        "reattempt",
        "address_update",
        "prepaid",
        "rto",
        "eta_status",
        "redirect",
        "no_promise",
        "clarify",
        "confirm",
    ]
    language: Literal["en", "hinglish", "hi", "ta"] = "en"
    day_offset: int | None = Field(default=None, ge=0, le=14)
    date_str: str | None = None
    slot: Literal["morning", "afternoon", "evening"] | None = None
    line1: str | None = None
    landmark: str | None = None
    city: str | None = None
    pincode: str | None = None
    rto_reason: str | None = None
    confirmed: bool = False
    reply_text: str = ""
