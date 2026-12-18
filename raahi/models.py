"""Schemas shared by the supervisor, workers, and interface."""

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from raahi.locations import Place

Mode = Literal["flight", "train", "bus"]
Cabin = Literal["Economy", "Premium economy", "Business"]
CABINS = ("Economy", "Premium economy", "Business")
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
def today_ist() -> date:
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def canonical_city(value: str) -> str | None:
    return ALIASES.get(" ".join(value.casefold().split()))


class Intent(BaseModel):
    source: str | None = None
    destination: str | None = None
    travel_date: str | None = Field(default=None, description="ISO date YYYY-MM-DD")
    return_date: str | None = Field(default=None, description="Optional return date in YYYY-MM-DD")
    cabin: Cabin = "Economy"
    budget: int | None = Field(default=None, description="Whole INR")
    modes: list[Mode] = Field(default_factory=list)
    priority: Priority = "balanced"
    compare_all: bool = False


class Trip(BaseModel):
    source: str
    destination: str
    source_label: str
    destination_label: str
    source_country: str
    destination_country: str
    travel_date: date | None
    return_date: date | None = None
    cabin: Cabin = "Economy"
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
    service_date: date | None = None
    available_seats: int | None = Field(default=None, ge=0)
    itinerary: str | None = None
    source_country: str = Field(default="IN", exclude=True)
    destination_country: str = Field(default="IN", exclude=True)
    operating_days: list[Annotated[int, Field(ge=0, le=6)]] | None = Field(default=None, exclude=True)


class RecommendationChoice(BaseModel):
    option_id: str


def validate_trip(intent: Intent, source: Place, destination: Place, modes: list[Mode]) -> Trip:
    if source == destination:
        raise ValueError("Departure and destination must be different.")
    travel_date = validate_date(intent.travel_date) if intent.travel_date is not None else None
    return_date = validate_date(intent.return_date) if intent.return_date is not None else None
    if return_date and (travel_date is None or return_date < travel_date):
        raise ValueError("Choose a return date on or after your departure date.")
    if intent.budget is not None and not 0 < intent.budget <= 10_000_000:
        raise ValueError("Enter a budget between ₹1 and ₹1,00,00,000.")
    return Trip(
        source=source.name, destination=destination.name, source_label=source.label,
        destination_label=destination.label, source_country=source.country_code,
        destination_country=destination.country_code, travel_date=travel_date,
        return_date=return_date, cabin=intent.cabin, budget=intent.budget, modes=modes, priority=intent.priority,
    )


def validate_date(value: str) -> date:
    try:
        travel_date = date.fromisoformat(value)
        if travel_date.isoformat() != value or travel_date < today_ist():
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Enter a valid travel date today or later.") from None
    return travel_date
