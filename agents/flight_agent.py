"""Deterministic flight search worker."""

from agents._search import search_live, search_sample
from core.live_inventory import search_live_flights
from core.models import Trip
from core.state import State
from core.travel_tools import search_flights


def search_flight(state: State, *, live: bool = False) -> dict:
    trip = Trip.model_validate(state["trip"])
    if live:
        return search_live(trip, "flight", search_live_flights, cabin=trip.cabin)
    return search_sample(trip, "flight", search_flights, cabin=trip.cabin)
