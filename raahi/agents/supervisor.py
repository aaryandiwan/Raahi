"""Resolve and validate trip intent, optionally using an LLM extractor."""

from raahi.locations import area_places, find_places, suggested_transport
from raahi.models import Intent, validate_trip
from raahi.providers import Extract, ProviderError
from raahi.state import State, event


def supervise(state: State, extract: Extract, *, require_date: bool = False) -> dict:
    request = state["request"]
    if not request.strip() or len(request) > 1200:
        error = "Enter a travel request of 1–1,200 characters."
        return {"error": error, "trace": [event("Supervisor", "Needs input", error)]}
    try:
        extracted = state["intent"] if "intent" in state else extract(request)
    except ProviderError as exc:
        error = str(exc)
        return {"error": error, "trace": [event("Supervisor", "Failed", error)]}
    try:
        intent = Intent.model_validate(extracted)
    except ValueError:
        error = "The provider returned invalid travel requirements. Try rephrasing."
        return {"error": error, "trace": [event("Supervisor", "Failed", error)]}
    cities = {}
    questions = {}
    for field in ("source", "destination"):
        name = getattr(intent, field) or ""
        matches = find_places(name)
        if len(matches) == 1:
            cities[field] = matches[0]
        else:
            questions[field] = [city.label for city in (matches or area_places(name))]
    if questions:
        question = "Confirm departure and destination cities." if len(questions) == 2 else (
            "Where are you leaving from?" if "source" in questions else "Where would you like to go?"
        )
        return {"city_questions": questions, "intent": intent.model_dump(),
                "trace": [event("Supervisor", "Needs input", question)]}

    source, destination = cities["source"], cities["destination"]
    suggestions, routing_note = suggested_transport(source, destination)
    selected = intent.modes
    if intent.compare_all and not intent.modes:
        selected = suggestions
    try:
        trip = validate_trip(intent, source, destination, selected)
    except ValueError as exc:
        error = str(exc)
        return {"error": error, "trace": [event("Supervisor", "Needs input", error)]}
    if not selected:
        return {
            "transport_choices": suggestions, "routing_note": routing_note,
            "intent": intent.model_copy(update={"source": source.label, "destination": destination.label}).model_dump(),
            "trace": [event("Supervisor", "Needs input", "Waiting for your transport choice.")],
        }
    if (require_date or "flight" in selected) and trip.travel_date is None:
        return {
            "needs_date": True,
            "intent": intent.model_copy(update={"source": source.label, "destination": destination.label,
                                                 "modes": selected}).model_dump(),
            "trace": [event("Supervisor", "Needs input", "Waiting for the departure date.")],
        }
    modes = ", ".join(trip.modes)
    detail = f"Validated {trip.source} → {trip.destination}. Dispatched {modes} searches."
    if "intent" not in state:
        detail = "Interpreted the travel request. " + detail
    return {"trip": trip.model_dump(mode="json"), "trace": [event("Supervisor", "Completed", detail)]}
