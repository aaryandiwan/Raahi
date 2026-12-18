"""Local catalog lookups exposed as LangChain tools."""

import json
from functools import cache
from pathlib import Path

from langchain_core.tools import tool

from raahi.models import TravelOption, canonical_city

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
def search_flights(source: str, destination: str, budget: int | None = None) -> dict:
    """Search illustrative flights for a directed route with an optional INR budget."""
    return _find("flight", source, destination, budget)


@tool
def search_trains(source: str, destination: str, budget: int | None = None) -> dict:
    """Search illustrative trains for a directed route with an optional INR budget."""
    return _find("train", source, destination, budget)


@tool
def search_buses(source: str, destination: str, budget: int | None = None) -> dict:
    """Search illustrative buses for a directed route with an optional INR budget."""
    return _find("bus", source, destination, budget)


SEARCH_TOOLS = {"flight": search_flights, "train": search_trains, "bus": search_buses}
