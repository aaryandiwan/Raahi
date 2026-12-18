"""Shared tool invocation, return-leg handling, and worker trace events."""

from langchain_core.tools import BaseTool

from raahi.live_inventory import LiveInventoryError
from raahi.models import Trip
from raahi.state import event


def search_sample(trip: Trip, mode: str, tool: BaseTool, **filters: str) -> dict:
    label = mode.title()
    args = {"source": trip.source_label, "destination": trip.destination_label,
            "budget": trip.budget, "travel_date": trip.travel_date.isoformat() if trip.travel_date else None}
    if trip.travel_date is None:
        args.update(source=trip.source, destination=trip.destination)
    args.update(filters)
    try:
        result = tool.invoke(args)
        inbound = tool.invoke({
            **args, "source": trip.destination_label, "destination": trip.source_label,
            "travel_date": trip.return_date.isoformat(),
        })["options"] if trip.return_date else []
    except (OSError, ValueError):
        return {"trace": [event(label, "Failed", f"{tool.name} could not load its sample data.")]}
    count = len(result["options"])
    filter_note = " within budget" if trip.budget is not None else ""
    detail = f"{tool.name} returned {count} sample services{filter_note} from {result['matching']} route matches."
    if trip.travel_date:
        detail += f" Checked simulated seats for {trip.travel_date.isoformat()}."
    if trip.return_date:
        detail += f" Returned {len(inbound)} sample services for the return on {trip.return_date}."
    return {"options": result["options"], "return_options": inbound, "trace": [event(label, "Completed", detail)]}


def search_live(trip: Trip, mode: str, tool: BaseTool, **filters: str) -> dict:
    try:
        if trip.travel_date is None:
            raise LiveInventoryError("Select a departure date to check live inventory.")
        args = {"source": trip.source_label, "destination": trip.destination_label,
                "travel_date": trip.travel_date.isoformat()}
        args.update(filters)
        rows = tool.invoke(args)
    except LiveInventoryError as exc:
        return unavailable(mode, str(exc))
    inbound, issues = [], []
    if trip.return_date:
        try:
            inbound = tool.invoke({**args, "source": trip.destination_label,
                                   "destination": trip.source_label,
                                   "travel_date": trip.return_date.isoformat()})
        except LiveInventoryError as exc:
            issues.append(f"Return search: {exc}")
    return {"options": rows, "return_options": inbound, "inventory_errors": issues,
            "trace": [event(mode.title(), "Completed", f"{tool.name} returned {len(rows)} outbound and {len(inbound)} return results.")]}


def unavailable(mode: str, message: str) -> dict:
    return {"inventory_errors": [message], "trace": [event(mode.title(), "Unavailable", message)]}
