"""Date-specific simulated flight schedules for the in-app comparison."""

import json
from datetime import date
from functools import cache
from hashlib import blake2b
from pathlib import Path

from raahi.locations import Place, route_distance
from raahi.models import TravelOption

PROFILES = Path(__file__).resolve().parent.parent / "data" / "sample_flight_profiles.json"
HUBS = {"IN": "Delhi", "GB": "London", "US": "New York", "AE": "Dubai", "FR": "Paris"}


@cache
def profiles() -> list[dict]:
    return json.loads(PROFILES.read_text(encoding="utf-8"))


def seats_for(route: str, service_id: str, day: date, minimum: int = 0) -> int:
    key = f"{route}|{service_id}|{day.isoformat()}".encode()
    simulated = int.from_bytes(blake2b(key, digest_size=2).digest(), "big") % 11
    return max(minimum, simulated if simulated > 2 else 0)


def generated_flights(source: Place, destination: Place, day: date) -> list[TravelOption]:
    """Build only the scheduled demo services for this route and weekday."""
    distance = route_distance(source, destination)
    international = source.country_code != destination.country_code
    route = f"{source.label}|{destination.label}"
    hub = None
    if international and distance > 2500:
        hub = HUBS.get(source.country_code) or HUBS.get(destination.country_code)
        if hub in {source.name, destination.name}:
            hub = None
    base_fare = max(2400, 2800 + distance * (4.6 if international else 2.6))
    weekend_factor = 1.12 if day.weekday() >= 4 else 1.0
    airborne_minutes = max(45, round(distance / 12.5)) + 35
    connection_minutes = 135 if international and distance > 2500 else 0
    return [
        TravelOption(
            option_id=profile["id"], mode="flight", operator=profile["operator"],
            source=source.name, destination=destination.name, departure=profile["departure"],
            duration_minutes=airborne_minutes + connection_minutes + profile["extra_minutes"],
            price=round(base_fare * profile["fare_factor"] * weekend_factor / 50) * 50,
            category="Economy", service_date=day,
            available_seats=seats_for(route, profile["id"], day, profile["seat_floor"]),
            itinerary=(f"Via {hub}" if hub else "1 simulated connection" if connection_minutes else "Sample nonstop"),
        )
        for profile in profiles()
        if day.weekday() in profile["weekdays"]
    ]
