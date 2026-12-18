"""Schemas shared by the supervisor, workers, and interface."""

from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field

Mode = Literal["flight", "train", "bus"]
Priority = Literal["balanced", "cheapest", "fastest"]
MODES = ("flight", "train", "bus")
ALIASES = {
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "hyderabad": "Hyderabad",
    "kolkata": "Kolkata",
    "calcutta": "Kolkata",
    "patna": "Patna",
}
SUPPORTED_ROUTES = {
    ("Delhi", "Mumbai"),
    ("Delhi", "Bengaluru"),
    ("Delhi", "Hyderabad"),
    ("Delhi", "Kolkata"),
    ("Delhi", "Patna"),
    ("Patna", "Delhi"),
    ("Mumbai", "Bengaluru"),
}


def today_ist() -> date:
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def canonical_city(value: str) -> str | None:
    return ALIASES.get(" ".join(value.casefold().split()))


class Intent(BaseModel):
    source: str | None = None
    destination: str | None = None
    travel_date: str | None = Field(default=None, description="ISO date YYYY-MM-DD")
    budget: int | None = Field(default=None, description="Whole INR")
    modes: list[Mode] = Field(default_factory=list)
    priority: Priority = "balanced"


class Trip(BaseModel):
    source: str
    destination: str
    travel_date: date | None
    budget: int | None = Field(gt=0, le=10_000_000)
    modes: list[Mode]
    priority: Priority


class TravelOption(BaseModel):
    option_id: str
    mode: Mode
    operator: str
    source: str
    destination: str
    departure: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    duration_minutes: int = Field(gt=0)
    price: int = Field(gt=0)
    category: str


class RecommendationChoice(BaseModel):
    option_id: str


def validate_trip(intent: Intent) -> Trip:
    if not intent.source or not intent.destination:
        raise ValueError("Choose a departure city and destination.")
    source = canonical_city(intent.source)
    destination = canonical_city(intent.destination)
    if source is None or destination is None:
        raise ValueError("A city is outside the sample network. Check the supported routes.")
    if source == destination:
        raise ValueError("Departure and destination must be different.")
    travel_date = validate_date(intent.travel_date) if intent.travel_date is not None else None
    if intent.budget is not None and not 0 < intent.budget <= 10_000_000:
        raise ValueError("Enter a budget between ₹1 and ₹1,00,00,000.")
    if (source, destination) not in SUPPORTED_ROUTES:
        raise ValueError("That direction is outside the sample network. Check the supported routes.")
    return Trip(
        source=source, destination=destination, travel_date=travel_date,
        budget=intent.budget, modes=[mode for mode in MODES if not intent.modes or mode in intent.modes],
        priority=intent.priority,
    )


def validate_date(value: str) -> date:
    try:
        travel_date = date.fromisoformat(value)
        if travel_date.isoformat() != value or travel_date < today_ist():
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Enter a valid travel date today or later.") from None
    return travel_date
