"""Build the travel graph and coordinate the session-scoped booking approval."""

from operator import add
from typing import Annotated, TypedDict
from uuid import NAMESPACE_URL, uuid5

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from raahi.journey_times import fits_return
from raahi.locations import area_places, find_places, suggested_transport
from raahi.models import Intent, MODES, RecommendationChoice, TravelOption, Trip, validate_date, validate_trip
from raahi.providers import Choose, Extract, ProviderError
from raahi.travel_tools import SEARCH_TOOLS


class Event(TypedDict):
    agent: str
    status: str
    detail: str


class State(TypedDict, total=False):
    request: str
    intent: dict
    city_questions: dict[str, list[str]]
    transport_choices: list[str]
    routing_note: str
    needs_date: bool
    trip: dict
    options: Annotated[list[dict], add]
    return_options: Annotated[list[dict], add]
    trace: Annotated[list[Event], add]
    error: str
    ranked: list[dict]
    recommendation: dict
    cheapest_flight: dict
    booking: dict


def event(agent: str, status: str, detail: str) -> Event:
    return {"agent": agent, "status": status, "detail": detail}


def supervise(state: State, extract: Extract) -> dict:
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
    if "flight" in selected and trip.travel_date is None:
        return {
            "needs_date": True,
            "intent": intent.model_copy(update={"source": source.label, "destination": destination.label,
                                                 "modes": selected}).model_dump(),
            "trace": [event("Supervisor", "Needs input", "Waiting for the flight departure date.")],
        }
    modes = ", ".join(trip.modes)
    detail = f"Validated {trip.source} → {trip.destination}. Dispatched {modes} searches."
    return {"trip": trip.model_dump(mode="json"), "trace": [event("Supervisor", "Completed", detail)]}


def route_searches(state: State) -> list[str]:
    return [END] if "trip" not in state else state["trip"]["modes"]


def search_worker(state: State, mode: str) -> dict:
    trip = Trip.model_validate(state["trip"])
    tool = SEARCH_TOOLS[mode]
    label = mode.title()
    args = {"source": trip.source_label, "destination": trip.destination_label,
            "budget": trip.budget, "travel_date": trip.travel_date.isoformat() if trip.travel_date else None}
    if trip.travel_date is None:
        args.update(source=trip.source, destination=trip.destination)
    if mode == "flight":
        args["cabin"] = trip.cabin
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


def compare(state: State, choose: Choose | None) -> dict:
    trip = Trip.model_validate(state["trip"])
    all_options = [TravelOption.model_validate(row) for row in state.get("options", [])]
    options = [item for item in all_options if item.available_seats != 0]
    unavailable = sorted((item for item in all_options if item.available_seats == 0),
                         key=lambda item: (item.departure, item.option_id))
    if not options:
        message = ("The sample search returned no fares within your budget." if trip.budget is not None
                   else "There are no sample schedules for the selected route and modes.")
        if unavailable:
            message = "All matching sample services are sold out in the simulation."
        return {"ranked": [item.model_dump(mode="json") for item in unavailable],
                "trace": [event("Comparison", "No available options", message)]}

    cheapest = min(options, key=lambda item: (item.price, item.duration_minutes, item.option_id))
    fastest = min(options, key=lambda item: (item.duration_minutes, item.price, item.option_id))
    # Equal weight on relative cost and duration, normalized against the best observed values.
    ordered = sorted(options, key=lambda item: (
        item.price / cheapest.price + item.duration_minutes / fastest.duration_minutes,
        item.price, item.option_id,
    ))
    priority = "cheapest" if trip.modes == ["flight"] and trip.priority == "balanced" else trip.priority
    best = {"fastest": fastest, "cheapest": cheapest, "balanced": ordered[0]}[priority]
    method = {"fastest": "Shortest duration", "cheapest": "Lowest fare", "balanced": "Balanced score"}[priority]
    status = "Completed"
    if priority == "balanced" and choose is not None and cheapest != fastest:
        candidates = {item.option_id: item for item in (best, cheapest, fastest)}
        try:
            choice = RecommendationChoice.model_validate(choose([
                {"option_id": item.option_id, "price_inr": item.price, "duration_minutes": item.duration_minutes}
                for item in candidates.values()
            ]))
            if choice.option_id not in candidates:
                raise ValueError("Unknown option")
            best = candidates[choice.option_id]
            method = "Gemini shortlist selection"
        except (ProviderError, ValueError):
            status = "Fallback"
    duration = f"{best.duration_minutes // 60}h {best.duration_minutes % 60:02d}m"
    if best == cheapest and best == fastest:
        explanation = "It is both the cheapest and fastest option in these results."
    elif best == cheapest:
        explanation = f"It costs the least. The fastest option saves {best.duration_minutes - fastest.duration_minutes} minutes."
    elif best == fastest:
        explanation = f"It is the fastest and costs ₹{best.price - cheapest.price:,} more than the cheapest option."
    else:
        explanation = (
            f"It saves {cheapest.duration_minutes - best.duration_minutes} minutes compared with the cheapest option "
            f"and costs ₹{fastest.price - best.price:,} less than the fastest."
        )
    detail = f"Compared {len(options)} affordable options. {method}."
    if status == "Fallback":
        detail += " Gemini selection was unavailable or invalid."
    flight_options = [item for item in options if item.mode == "flight"]
    cheapest_flight = min(flight_options, key=lambda item: (item.price, item.departure, item.option_id), default=None)
    return {
        "ranked": [item.model_dump(mode="json")
                   for item in [best] + [item for item in ordered if item != best] + unavailable],
        "cheapest_flight": cheapest_flight.model_dump(mode="json") if cheapest_flight else {},
        "recommendation": {
            "option_id": best.option_id, "method": method,
            "explanation": f"{best.operator} · ₹{best.price:,} · {duration}. {explanation}",
        },
        "trace": [event("Comparison", status, detail)],
    }


def route_to_booking(state: State) -> str:
    if not state.get("recommendation"):
        return END
    trip = state["trip"]
    if not trip.get("return_date"):
        return "booking"
    if any(fits_return(outbound, inbound, trip)
           for outbound in state["ranked"] if outbound.get("available_seats") != 0
           for inbound in state["return_options"] if inbound.get("available_seats") != 0):
        return "booking"
    return END


def book(state: State, config: RunnableConfig) -> dict:
    options = {row["option_id"]: row for row in state["ranked"] if row.get("available_seats") != 0}
    return_options = {row["option_id"]: row for row in state.get("return_options", []) if row.get("available_seats") != 0}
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


def build_graph(extract: Extract, choose: Choose | None = None):
    graph = StateGraph(State)
    graph.add_node("supervisor", lambda state: supervise(state, extract))
    graph.add_edge(START, "supervisor")
    for mode in MODES:
        graph.add_node(mode, lambda state, selected_mode=mode: search_worker(state, selected_mode))
        graph.add_edge(mode, "comparison")
    graph.add_conditional_edges("supervisor", route_searches, [*MODES, END])
    graph.add_node("comparison", lambda state: compare(state, choose))
    graph.add_conditional_edges("comparison", route_to_booking, [END, "booking"])
    graph.add_node("booking", book)
    graph.add_edge("booking", END)
    return graph.compile(checkpointer=InMemorySaver())
