"""Deterministic bus search worker."""

from raahi.agents._search import search_sample, unavailable
from raahi.models import Trip
from raahi.state import State
from raahi.travel_tools import search_buses


def search_bus(state: State, *, live: bool = False) -> dict:
    trip = Trip.model_validate(state["trip"])
    if live:
        return unavailable("bus", "Live bus inventory is unavailable. A live bus provider is still needed.")
    return search_sample(trip, "bus", search_buses)
