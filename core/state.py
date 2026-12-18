"""Shared graph state and execution events."""

from operator import add
from typing import Annotated, TypedDict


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
    live: bool
    checked_at: str
    inventory_errors: Annotated[list[str], add]
    ranked: list[dict]
    recommendation_method: str
    explanation: str
    recommendation: dict
    cheapest_flight: dict
    booking: dict


def event(agent: str, status: str, detail: str) -> Event:
    return {"agent": agent, "status": status, "detail": detail}
