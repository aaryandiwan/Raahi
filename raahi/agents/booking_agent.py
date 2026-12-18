"""Validate human approval and issue a simulated booking reference."""

from uuid import NAMESPACE_URL, uuid5

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from raahi.journey_times import fits_return
from raahi.models import validate_date
from raahi.state import State, event


def bookable_option(row: dict) -> bool:
    return (row["price"] is not None and row.get("available_seats") != 0
            and row.get("fare_kind") not in {"sample", "estimated"})


def within_booking_budget(outbound: dict, inbound: dict | None, trip: dict) -> bool:
    budget = trip.get("budget")
    return budget is None or outbound["price"] + (inbound["price"] if inbound else 0) <= budget


def book(state: State, config: RunnableConfig) -> dict:
    options = {row["option_id"]: row for row in state["ranked"] if bookable_option(row) and within_booking_budget(row, None, state["trip"])}
    return_options = {row["option_id"]: row for row in state.get("return_options", []) if bookable_option(row)}
    decision = interrupt({
        "message": "Select an option and explicitly authorize the simulated booking.",
        "option_ids": list(options),
        "return_option_ids": list(return_options),
    })
    if not isinstance(decision, dict) or decision.get("approved") is not True:
        return {"trace": [event("Booking", "Declined", "Approval was not provided.")]}
    option_id = decision.get("option_id")
    if not isinstance(option_id, str) or option_id not in options:
        error = "Select a current search result before confirming."
        return {"error": error, "trace": [event("Booking", "Rejected", error)]}
    try:
        travel_date = validate_date(state["trip"]["travel_date"] or decision.get("travel_date"))
    except ValueError as exc:
        error = str(exc)
        return {"error": error, "trace": [event("Booking", "Rejected", error)]}
    option = options[option_id]
    inbound = None
    if state["trip"].get("return_date"):
        return_id = decision.get("return_option_id")
        if isinstance(return_id, str):
            inbound = return_options.get(return_id)
        if not inbound or not fits_return(option, inbound, state["trip"]):
            error = "Select a return departure after your outbound arrival."
            return {"error": error, "trace": [event("Booking", "Rejected", error)]}
    if not within_booking_budget(option, inbound, state["trip"]):
        error = "The selected trip exceeds your budget."
        return {"error": error, "trace": [event("Booking", "Rejected", error)]}
    thread_id = config["configurable"]["thread_id"]
    reference = uuid5(NAMESPACE_URL, f"raahi:{thread_id}:{option_id}:{inbound['option_id'] if inbound else ''}").hex[:10].upper()
    return {
        "booking": {
            "reference": f"RAAHI-{reference}", "option": option, "travel_date": travel_date.isoformat(),
            "return_option": inbound, "return_date": state["trip"].get("return_date"),
            "total_price": option["price"] + (inbound["price"] if inbound else 0),
        },
        "trace": [event("Booking", "Confirmed", "Created one simulated reference after approval.")],
    }
