"""Deterministic bus search worker."""

from raahi.agents._search import search_live, search_sample
from raahi.live_inventory import search_live_buses
from raahi.models import Trip
from raahi.state import State, event
from raahi.travel_tools import search_buses


def search_bus(state: State, *, live: bool = False) -> dict:
    trip = Trip.model_validate(state["trip"])
    if live:
        result = search_live(trip, "bus", search_live_buses)
        if result.get("options") or result.get("return_options"):
            return result
        message = "Live bus inventory is unavailable for this route and date."
        fallback = search_sample(trip, "bus", search_buses)
        for row in fallback.get("options", []) + fallback.get("return_options", []):
            row["fare_kind"] = "sample"
        fallback["inventory_errors"] = result.get("inventory_errors", []) + [
            message + " Sample inventory - illustrative fares and schedules."
        ]
        fallback["trace"] = result["trace"] + [
            event("Bus", "Fallback", "Used the sample bus tool after the provider returned no usable departures.")
        ] + fallback["trace"]
        return fallback
    return search_sample(trip, "bus", search_buses)
