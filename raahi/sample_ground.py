"""Dated rail and bus simulations on regional corridors."""

import json
from datetime import date
from functools import cache
from pathlib import Path

from raahi.locations import Place, route_distance
from raahi.models import Mode, TravelOption
from raahi.sample_flights import seats_for

CORRIDORS = Path(__file__).resolve().parent.parent / "data" / "ground_corridors.json"
ISLAND_REGIONS = {
    "IN": {"Andaman and Nicobar", "Andaman and Nicobar Islands", "Lakshadweep"},
    "GB": {"Northern Ireland", "Orkney Islands", "Shetland Islands"},
    "US": {"Hawaii", "Alaska"},
    "AU": {"Tasmania"},
    "JP": {"Okinawa"},
    "PT": {"Azores", "Madeira"},
    "ES": {"Canary Islands", "Balearic Islands"},
    "EC": {"Galápagos"},
}
LIMITS = {"train": 2800, "bus": 2500}
TRAIN_SPEEDS = {
    "Tokaido Shinkansen": 215, "Eurostar": 208, "Renfe AVE": 200,
    "KTX": 185, "Trenitalia Frecciarossa": 180, "DB–SNCF sample": 150,
    "Amtrak": 92, "NSW TrainLink": 90, "VIA Rail": 100,
}
DEPARTURES = {
    "train": (("06:30", "Seating", 1.15), ("15:45", "Standard", 1.0), ("21:05", "Sleeper", 1.35)),
    "bus": (("07:15", "Seater", 1.0), ("16:40", "AC coach", 1.15), ("20:30", "Sleeper coach", 1.28)),
}


@cache
def _corridors() -> dict:
    rows = json.loads(CORRIDORS.read_text(encoding="utf-8"))
    return {frozenset((tuple(row["from"]), tuple(row["to"]))): row for row in rows}


def _operator(mode: Mode, source: Place, destination: Place, distance: int) -> str | None:
    key = frozenset(((source.country_code, source.name), (destination.country_code, destination.name)))
    if operator := _corridors().get(key, {}).get(mode):
        return operator
    if source.country_code != destination.country_code or not 15 <= distance <= LIMITS[mode]:
        return None
    country = source.country_code
    if source.region != destination.region and (
        {source.region, destination.region} & ISLAND_REGIONS.get(country, set())
        or country in {"ID", "PH", "NZ", "FJ"}
    ):
        return None
    if mode == "train":
        return "Indian Railways sample" if country == "IN" else None
    return "Regional coach sample"


def generated_ground(mode: Mode, source: Place, destination: Place, day: date) -> list[TravelOption]:
    distance = route_distance(source, destination)
    operator = _operator(mode, source, destination, distance)
    if not operator:
        return []
    regional_rate = {
        ("IN", "train"): 1.25, ("IN", "bus"): 1.5,
        ("EU", "train"): 5.2, ("EU", "bus"): 3.0,
        ("NA", "train"): 5.0, ("NA", "bus"): 3.4,
    }
    continent = "IN" if source.country_code == "IN" else source.continent
    fare_rate = regional_rate.get((continent, mode), 2.5)
    nominal_speed = TRAIN_SPEEDS.get(operator, 68) if mode == "train" else 49
    minutes = round((distance * 1.18 / nominal_speed) * 60)
    route = f"{mode}|{source.label}|{destination.label}"
    results = []
    for index, (departure, category, multiplier) in enumerate(DEPARTURES[mode], start=1):
        if index == 3 and (minutes < 300 or day.weekday() == 1):
            continue
        option_id = f"{mode[0].upper()}S{index}"
        results.append(TravelOption(
            option_id=option_id, mode=mode, operator=operator,
            source=source.name, destination=destination.name,
            departure=departure, duration_minutes=max(45, minutes + (index - 1) * 20),
            price=max(150, round((100 + distance * fare_rate) * multiplier / 10) * 10),
            category=category, service_date=day,
            available_seats=seats_for(route, option_id, day, minimum=1 if index == 1 else 0),
            itinerary=category,
        ))
    return results
