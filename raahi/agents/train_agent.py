"""Deterministic train search worker."""

from raahi.agents._search import search_live, search_sample
from raahi.live_inventory import search_live_trains
from raahi.models import Trip
from raahi.state import State
from raahi.travel_tools import search_trains


def search_train(state: State, *, live: bool = False) -> dict:
    trip = Trip.model_validate(state["trip"])
    if live:
        return search_live(trip, "train", search_live_trains)
    return search_sample(trip, "train", search_trains)
