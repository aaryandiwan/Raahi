"""Register graph nodes, route work, and compile the checkpointed workflow."""

from functools import partial

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from agents.booking_agent import book, bookable_option, within_booking_budget
from agents.bus_agent import search_bus
from agents.comparison_agent import compare, compare_live
from agents.flight_agent import search_flight
from agents.supervisor import supervise
from agents.train_agent import search_train
from core.journey_times import fits_return
from core.models import MODES
from core.providers import Choose, Extract
from core.state import State

WORKERS = {"flight": search_flight, "train": search_train, "bus": search_bus}


def route_searches(state: State) -> list[str]:
    return [END] if "trip" not in state else state["trip"]["modes"]


def route_to_booking(state: State) -> str:
    if state.get("live") and state.get("recommendation", {}).get("mode") == "train":
        return END
    if not state.get("recommendation"):
        return END
    trip = state["trip"]
    if not trip.get("return_date"):
        return "booking"
    if any(fits_return(outbound, inbound, trip) and within_booking_budget(outbound, inbound, trip)
           for outbound in state["ranked"] if bookable_option(outbound)
           for inbound in state["return_options"] if bookable_option(inbound)):
        return "booking"
    return END


def build_graph(extract: Extract, choose: Choose | None = None, *, live: bool = False):
    graph = StateGraph(State)
    graph.add_node("supervisor", lambda state: supervise(state, extract, require_date=live or choose is not None))
    graph.add_edge(START, "supervisor")
    for mode, worker in WORKERS.items():
        graph.add_node(mode, partial(worker, live=live))
        graph.add_edge(mode, "comparison")
    graph.add_conditional_edges("supervisor", route_searches, [*MODES, END])
    graph.add_node("comparison", lambda state: compare_live(state, choose) if live else compare(state, choose))
    graph.add_conditional_edges("comparison", route_to_booking, [END, "booking"])
    graph.add_node("booking", book)
    graph.add_edge("booking", END)
    return graph.compile(checkpointer=InMemorySaver())
