"""Build the travel graph and coordinate the session-scoped booking approval."""

from operator import add
from typing import Annotated, TypedDict
from uuid import NAMESPACE_URL, uuid5

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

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
    missing_cities: list[str]
    trip: dict
    options: Annotated[list[dict], add]
    trace: Annotated[list[Event], add]
    error: str
    ranked: list[dict]
    recommendation: dict
    booking: dict


def event(agent: str, status: str, detail: str) -> Event:
    return {"agent": agent, "status": status, "detail": detail}


def supervise(state: State, extract: Extract) -> dict:
    request = state['request']
    if not request.strip() or len(request) > 1200:
        error = "Enter a travel request of 1–1,200 characters."
        return {"error": error, "trace": [event("Supervisor", "Needs input", error)]}
    try:
        extracted = state['intent'] if 'intent' in state else extract(request)
    except ProviderError as exc:
        error = str(exc)
        return {"error": error, "trace": [event("Supervisor", "Failed", error)]}
    try:
        intent = Intent.model_validate(extracted)
    except ValueError:
        error = "The provider returned invalid travel requirements. Try rephrasing."
        return {"error": error, "trace": [event("Supervisor", "Failed", error)]}
    missing = [field for field in ("source", "destination") if not getattr(intent, field)]
    if missing:
        question = {
            ("source",): "Where are you leaving from?",
            ("destination",): "Where would you like to go?",
            ("source", "destination"): "Where are you leaving from, and where would you like to go?",
        }[tuple(missing)]
        return {"missing_cities": missing, "intent": intent.model_dump(),
                "trace": [event("Supervisor", "Needs input", question)]}
    try:
        trip = validate_trip(intent)
    except ValueError as exc:
        error = str(exc)
        return {"error": error, "trace": [event("Supervisor", "Needs input", error)]}
    modes = ", ".join(trip.modes)
    detail = f"Validated {trip.source} → {trip.destination}. Dispatched {modes} searches."
    return {"trip": trip.model_dump(mode="json"), "trace": [event("Supervisor", "Completed", detail)]}


def route_searches(state: State) -> list[str]:
    return [END] if "trip" not in state else state["trip"]["modes"]


def search_worker(state: State, mode: str) -> dict:
    trip = Trip.model_validate(state["trip"])
    tool = SEARCH_TOOLS[mode]
    label = mode.title()
    try:
        result = tool.invoke({"source": trip.source, "destination": trip.destination, "budget": trip.budget})
    except (OSError, ValueError):
        detail = f"{tool.name} could not read its sample catalog."
        return {"trace": [event(label, "Failed", detail)]}
    count = len(result["options"])
    filter_note = " within budget" if trip.budget is not None else ""
    detail = f"{tool.name} returned {count}{filter_note} from {result['matching']} route matches."
    return {"options": result["options"], "trace": [event(label, "Completed", detail)]}


def compare(state: State, choose: Choose | None) -> dict:
    trip = Trip.model_validate(state["trip"])
    options = [TravelOption.model_validate(row) for row in state.get("options", [])]
    if not options:
        failed = any(item["status"] == "Failed" for item in state["trace"])
        message = "No options were returned by the available sample searches." if failed else (
            "No sample options matched your search. Try another mode or a higher budget." if trip.budget is not None else
            "No sample schedules matched your route and transport choices."
        )
        return {"error": message, "trace": [event("Comparison", "No results", message)]}

    cheapest = min(options, key=lambda item: (item.price, item.duration_minutes, item.option_id))
    fastest = min(options, key=lambda item: (item.duration_minutes, item.price, item.option_id))
    # Equal weight on relative cost and duration, normalized against the best observed values.
    ordered = sorted(options, key=lambda item: (
        item.price / cheapest.price + item.duration_minutes / fastest.duration_minutes,
        item.price, item.option_id,
    ))
    best = {"fastest": fastest, "cheapest": cheapest, "balanced": ordered[0]}[trip.priority]
    method = {"fastest": "Shortest duration", "cheapest": "Lowest fare", "balanced": "Balanced score"}[trip.priority]
    status = "Completed"
    if trip.priority == "balanced" and choose is not None and cheapest != fastest:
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
    return {
        "ranked": [item.model_dump() for item in [best] + [item for item in ordered if item != best]],
        "recommendation": {
            "option_id": best.option_id, "method": method,
            "explanation": f"{best.operator} · ₹{best.price:,} · {duration}. {explanation}",
        },
        "trace": [event("Comparison", status, detail)],
    }


def book(state: State, config: RunnableConfig) -> dict:
    options = {row["option_id"]: row for row in state["ranked"]}
    decision = interrupt({
        "message": "Select an option and explicitly authorize the simulated booking.",
        "option_ids": list(options),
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
    thread_id = config["configurable"]["thread_id"]
    reference = uuid5(NAMESPACE_URL, f"raahi:{thread_id}:{option_id}").hex[:10].upper()
    return {
        "booking": {"reference": f"RAAHI-{reference}", "option": options[option_id],
                    "travel_date": travel_date.isoformat()},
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
    graph.add_conditional_edges(
        "comparison", lambda state: END if state.get("error") else "booking", [END, "booking"]
    )
    graph.add_node("booking", book)
    graph.add_edge("booking", END)
    return graph.compile(checkpointer=InMemorySaver())
