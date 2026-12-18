"""Strict validation of a train-specific provider quote."""

from datetime import datetime, timezone
from math import isfinite
from typing import Protocol


class FareProvider(Protocol):
    def __call__(self, request: dict) -> dict: ...


def validate_fare(payload: dict, request: dict, checked_at: datetime) -> dict | None:
    """Reject incomplete, mismatched, stale, or unpriced provider responses."""
    try:
        identity = {
            "trainNumber": str(request["trainNumber"]),
            "source": request["source"],
            "destination": request["destination"],
            "journeyDate": request["journeyDate"],
            "classCode": request["classCode"],
            "quotaCode": request["quotaCode"],
        }
        if any(str(payload.get(key)) != value for key, value in identity.items()):
            return None
        if payload.get("currency") != "INR":
            return None
        generated = datetime.fromisoformat(payload["generatedAt"].replace("Z", "+00:00"))
        age = (checked_at - generated.astimezone(timezone.utc)).total_seconds()
        if generated.tzinfo is None or not 0 <= age <= 120:
            return None
        amount = float(payload["breakdown"]["totalFare"])
        if not isfinite(amount) or amount <= 0:
            return None
        return {"price": amount, "provider": "RailRadar", "currency": "INR",
                "checked_at": checked_at.isoformat(), "fare_type": "provider total fare",
                "request": identity}
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
