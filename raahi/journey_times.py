"""Local journey times shared by result cards and round-trip approval."""

from datetime import date, datetime, time, timedelta, timezone
from functools import cache
from zoneinfo import ZoneInfo

from raahi.locations import find_places


@cache
def city_timezone(label: str) -> ZoneInfo:
    return ZoneInfo(find_places(label)[0].timezone)


def journey_times(row: dict, trip: dict, *, returning: bool = False) -> tuple[datetime, datetime]:
    if row.get("departure_at") and row.get("arrival_at"):
        return datetime.fromisoformat(row["departure_at"]), datetime.fromisoformat(row["arrival_at"])
    first, last = ("destination_label", "source_label") if returning else ("source_label", "destination_label")
    departure = datetime.combine(
        date.fromisoformat(row["service_date"]), time.fromisoformat(row["departure"]),
        tzinfo=city_timezone(trip[first]),
    )
    arrival = (departure.astimezone(timezone.utc) + timedelta(minutes=row["duration_minutes"])).astimezone(
        city_timezone(trip[last])
    )
    return departure, arrival


def fits_return(outbound: dict, inbound: dict, trip: dict) -> bool:
    _, arrival = journey_times(outbound, trip)
    reverse_departure, _ = journey_times(inbound, trip, returning=True)
    return reverse_departure.astimezone(timezone.utc) >= arrival.astimezone(timezone.utc)
