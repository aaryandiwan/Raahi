"""Local catalog lookups exposed as LangChain tools."""

import json
from datetime import date
from functools import cache
from pathlib import Path

from langchain_core.tools import tool

from raahi.flight_network import india_route_carriers
from raahi.locations import find_places
from raahi.models import Cabin, TravelOption, canonical_city
from raahi.sample_flights import generated_flights, seats_for
from raahi.sample_ground import generated_ground

DATA = Path(__file__).resolve().parent.parent / "data"
FILES = {"flight": "flights.json", "train": "trains.json", "bus": "buses.json"}


@cache
def load_catalog(mode: str) -> tuple[TravelOption, ...]:
    rows = json.loads((DATA / FILES[mode]).read_text(encoding="utf-8"))
    return tuple(TravelOption.model_validate(row) for row in rows)


def _find(mode: str, source: str, destination: str, budget: int | None) -> dict:
    start, end = canonical_city(source), canonical_city(destination)
    matching = [
        option for option in load_catalog(mode)
        if option.source == start and option.destination == end
    ]
    return {
        "matching": len(matching),
        "options": [option.model_dump() for option in matching if budget is None or option.price <= budget],
    }


def _apply_cabin(options: list[TravelOption], cabin: Cabin) -> list[TravelOption]:
    if cabin == "Economy":
        return options
    multiplier = 1.55 if cabin == "Premium economy" else 2.8
    seat_fraction = 2 if cabin == "Premium economy" else 3
    return [
        row.model_copy(update={
            "category": cabin, "price": round(row.price * multiplier / 50) * 50,
            "available_seats": None if row.available_seats is None else (row.available_seats + seat_fraction - 1) // seat_fraction,
        })
        for row in options
    ]


@tool
def search_flights(
    source: str, destination: str, budget: int | None = None, travel_date: date | None = None,
    cabin: Cabin = "Economy",
) -> dict:
    """Find simulated flight services, fares and seat counts for a route and date."""
    origins, destinations = find_places(source), find_places(destination)
    if len(origins) != 1 or len(destinations) != 1:
        return {"matching": 0, "options": []}
    origin, target = origins[0], destinations[0]
    route = f"{origin.label}|{target.label}"
    fixtures = [
        option for option in load_catalog("flight")
        if (option.source_country, option.destination_country) == (origin.country_code, target.country_code)
        and (option.source, option.destination) == (origin.name, target.name)
    ]
    if travel_date is None:
        options = fixtures
    elif fixtures:
        options = [
            row.model_copy(update={
                "service_date": travel_date,
                "available_seats": seats_for(route, row.option_id, travel_date, minimum=1 if index == 0 else 0),
                "itinerary": row.itinerary or "Nonstop sample",
            })
            for index, row in enumerate(fixtures)
            if row.operating_days is None or travel_date.weekday() in row.operating_days
        ]
    else:
        options = generated_flights(origin, target, travel_date)
    if travel_date:
        names = india_route_carriers(origin, target)
        if names:
            templates = generated_flights(origin, target, travel_date) if fixtures else options
            if fixtures:
                names = [carrier for carrier in names if carrier not in {option.operator for option in options}]
                limit = len(names)
            else:
                limit = max(len(templates), len(names))
                options = []
            for index in range(limit):
                options.append(templates[index % len(templates)].model_copy(update={
                    "option_id": f"INT-{index + 1:02}", "operator": names[index % len(names)],
                    "itinerary": "Sample nonstop",
                }))
    options = _apply_cabin(options, cabin)
    return {
        "matching": len(options),
        "options": [row.model_dump(mode="json") for row in options if budget is None or row.price <= budget],
    }


def _search_ground(mode: str, source: str, destination: str, budget: int | None, travel_date: date | None) -> dict:
    if travel_date is None:
        return _find(mode, source, destination, budget)
    origins, destinations = find_places(source), find_places(destination)
    if len(origins) != 1 or len(destinations) != 1:
        return {"matching": 0, "options": []}
    origin, target = origins[0], destinations[0]
    fixtures = [row for row in load_catalog(mode)
                if origin.country_code == target.country_code == "IN"
                and (row.source, row.destination) == (origin.name, target.name)]
    if fixtures:
        route = f"{mode}|{origin.label}|{target.label}"
        options = [
            row.model_copy(update={
                "service_date": travel_date, "itinerary": row.category,
                "available_seats": seats_for(route, row.option_id, travel_date, minimum=1 if index == 0 else 0),
            })
            for index, row in enumerate(fixtures)
        ]
    else:
        options = generated_ground(mode, origin, target, travel_date)
    return {
        "matching": len(options),
        "options": [row.model_dump(mode="json") for row in options if budget is None or row.price <= budget],
    }


@tool
def search_trains(
    source: str, destination: str, budget: int | None = None, travel_date: date | None = None,
) -> dict:
    """Find dated sample train services, fares and seat counts."""
    return _search_ground("train", source, destination, budget, travel_date)


@tool
def search_buses(
    source: str, destination: str, budget: int | None = None, travel_date: date | None = None,
) -> dict:
    """Find dated sample bus services, fares and seat counts."""
    return _search_ground("bus", source, destination, budget, travel_date)


SEARCH_TOOLS = {"flight": search_flights, "train": search_trains, "bus": search_buses}
