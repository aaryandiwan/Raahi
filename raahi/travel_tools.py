"""Local catalog lookups exposed as LangChain tools."""

import json
from datetime import date
from functools import cache
from pathlib import Path

from langchain_core.tools import tool

from raahi.locations import find_places
from raahi.models import TravelOption, canonical_city
from raahi.sample_flights import generated_flights, seats_for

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


@tool
def search_flights(
    source: str, destination: str, budget: int | None = None, travel_date: date | None = None,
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
    return {
        "matching": len(options),
        "options": [row.model_dump(mode="json") for row in options if budget is None or row.price <= budget],
    }


@tool
def search_trains(source: str, destination: str, budget: int | None = None) -> dict:
    """Search illustrative trains for a directed route with an optional INR budget."""
    return _find("train", source, destination, budget)


@tool
def search_buses(source: str, destination: str, budget: int | None = None) -> dict:
    """Search illustrative buses for a directed route with an optional INR budget."""
    return _find("bus", source, destination, budget)


SEARCH_TOOLS = {"flight": search_flights, "train": search_trains, "bus": search_buses}
