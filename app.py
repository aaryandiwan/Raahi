"""Raahi's one-way flight search and simulated booking interface."""

from datetime import date
from html import escape
from pathlib import Path
from uuid import uuid4

import streamlit as st
from langgraph.types import Command

from raahi.models import Intent, today_ist
from raahi.providers import demo_extract
from raahi.workflow import build_graph

STYLE = Path(__file__).with_name("ui.css")
ROUTE_IDEAS = (
    "Patna → Delhi", "Delhi → Patna", "Delhi → Bengaluru", "Patna → Bengaluru",
    "Patna → London", "Delhi → London", "Bengaluru → London",
)


def duration(minutes: int) -> str:
    hours, remainder = divmod(minutes, 60)
    return f"{hours}h {remainder:02d}m"


def date_label(value: str) -> str:
    departure = date.fromisoformat(value)
    return f"{departure:%a}, {departure.day} {departure:%b %Y}"


def run_search(intent: Intent) -> None:
    payload = {"request": f"{intent.source} → {intent.destination}", "intent": intent.model_dump()}
    config = {"configurable": {"thread_id": str(uuid4())}}
    graph = st.session_state.graph
    with st.spinner("Finding sample flights…"):
        st.session_state.result = graph.invoke(payload, config)
    st.session_state.thread = config


def start_search(origin: str, destination: str, departure: date) -> None:
    for field in ("result", "thread", "selected", "approved", "booking_warning",
                  "clarify_source", "clarify_destination"):
        st.session_state.pop(field, None)
    st.session_state.graph = build_graph(demo_extract)
    run_search(Intent(
        source=origin.strip(), destination=destination.strip(),
        travel_date=departure.isoformat(), modes=["flight"],
    ))


def clarify_route(result: dict) -> None:
    intent = result["intent"]
    st.subheader("Choose a city")
    with st.form("clarify"):
        for field, choices in result["city_questions"].items():
            label = "From city" if field == "source" else "To city"
            key = f"clarify_{field}"
            if choices:
                st.selectbox(label, choices, index=None, placeholder="Select a city", key=key)
            else:
                st.text_input(label, placeholder="City, state or country", key=key, max_chars=150)
                if name := intent.get(field):
                    st.caption(f"Couldn't match “{name}”. Try adding a state or country.")
        st.form_submit_button("Use selected city", type="primary", on_click=continue_search)


def continue_search() -> None:
    result = st.session_state.result
    answers = {
        field: (st.session_state.get(f"clarify_{field}") or "").strip()
        for field in result["city_questions"]
    }
    if all(answers.values()):
        run_search(Intent.model_validate({**result["intent"], **answers}))


def flight_card(row: dict) -> str:
    seats = row["available_seats"]
    availability = "Sold out" if seats == 0 else f"{seats} sample {'seat' if seats == 1 else 'seats'}"
    seat_style = "sold-out" if seats == 0 else "available"
    route_type = escape(row["itinerary"] or "Economy")
    return f"""
<article class="flight-card" aria-label="{escape(row['operator'])} {escape(row['option_id'])}">
  <div class="flight-time">
    <strong>{escape(row['departure'])}</strong>
    <span>Local departure</span>
  </div>
  <div class="flight-service">
    <strong>{escape(row['operator'])}</strong>
    <span>Sample {escape(row['option_id'])} · {route_type}</span>
  </div>
  <div class="flight-duration">
    <strong>{duration(row['duration_minutes'])}</strong>
    <span>Journey time</span>
  </div>
  <div class="flight-fare">
    <strong>₹{row['price']:,}</strong>
    <span class="{seat_style}">{availability}</span>
  </div>
</article>
"""


def resume_booking(approved: bool) -> None:
    result = st.session_state.result
    if not result.get("__interrupt__"):
        return
    option = st.session_state.get("selected")
    if approved and (not option or st.session_state.get("approved") is not True):
        st.session_state.booking_warning = "Select a flight and check the approval box to continue."
        return
    st.session_state.pop("booking_warning", None)
    graph, config = st.session_state.graph, st.session_state.thread
    if graph.get_state(config).next == ("booking",):
        st.session_state.result = graph.invoke(Command(resume={"approved": approved, "option_id": option}), config)


def show_booking(result: dict, rows: list[dict]) -> None:
    if result.get("__interrupt__"):
        st.subheader("Simulate a booking")
        st.caption("Choose a sample flight and approve to create a demo reference.")
        options = {row["option_id"]: row for row in rows if row["available_seats"] != 0}
        with st.form("booking"):
            st.selectbox(
                "Flight", list(options), index=None, key="selected",
                format_func=lambda option: (
                    f"{options[option]['departure']} · {options[option]['operator']} · "
                    f"₹{options[option]['price']:,}"
                ),
            )
            st.checkbox("I approve this simulated booking", key="approved")
            confirm, cancel = st.columns(2)
            confirm.form_submit_button("Confirm simulation", type="primary", on_click=resume_booking, args=(True,))
            cancel.form_submit_button("Decline", on_click=resume_booking, args=(False,))
        if warning := st.session_state.get("booking_warning"):
            st.warning(warning)
    elif booking := result.get("booking"):
        row = booking["option"]
        st.success(
            f"**Simulated booking · {booking['reference']}**  \n"
            f"{row['operator']} · {date_label(booking['travel_date'])} · "
            f"{row['departure']} local · ₹{row['price']:,}"
        )


def show_results(result: dict) -> None:
    if result.get("city_questions"):
        clarify_route(result)
        return
    if result.get("error"):
        st.error(result["error"])
    if "ranked" not in result:
        return

    trip = result["trip"]
    rows = sorted(result["ranked"], key=lambda row: (row["departure"], row["option_id"]))
    count = len(rows)
    available = sum(row["available_seats"] > 0 for row in rows)
    st.subheader(f"{trip['source']} → {trip['destination']}")
    st.caption(
        f"{date_label(trip['travel_date'])} · {count} sample {'flight' if count == 1 else 'flights'}"
        + (f" · {available} with seats" if count else "")
    )
    if rows:
        st.caption("Sample schedule only. Departure times, fares, and seats are simulated.")
        st.html('<div class="flight-list">' + "".join(flight_card(row) for row in rows) + "</div>")
        show_booking(result, rows)
    else:
        st.info("No sample flights were found for this search.")

    with st.expander("Agent activity"):
        for item in result["trace"]:
            st.write(f"**{item['agent']} Agent · {item['status']}** · {item['detail']}")
        if result.get("__interrupt__"):
            st.write("**Booking Agent · Awaiting approval**")


def main() -> None:
    st.set_page_config(page_title="Raahi · Flight search", page_icon="✈️", layout="wide")
    st.html(STYLE)
    st.html("""
<header class="brand">
    <h1>Raahi</h1>
    <p>Multi-Agent Travel Planning Assistant</p>
    <p class="tagline">Many agents. One journey.</p>
</header>
""")
    with st.form("flight_search"):
        st.markdown("### Flight search")
        origin_col, destination_col, date_col = st.columns([1, 1, 0.88])
        origin = origin_col.text_input("From", placeholder="City or airport code", max_chars=150, key="origin")
        destination = destination_col.text_input("To", placeholder="City or airport code", max_chars=150, key="destination")
        departure = date_col.date_input(
            "Departure date", value=None, min_value=today_ist(),
            format="DD/MM/YYYY", key="departure",
        )
        submitted = st.form_submit_button("Show flights", type="primary")
    st.html(
        '<aside class="route-ideas"><p>Where would you like to go?</p><div>'
        + "".join(f"<span>{route}</span>" for route in ROUTE_IDEAS) + "</div></aside>"
    )
    if submitted:
        if origin.strip() and destination.strip() and departure:
            start_search(origin, destination, departure)
        else:
            st.session_state.pop("result", None)
            st.warning("Enter both cities and a departure date.")
    if "result" in st.session_state:
        show_results(st.session_state.result)


if __name__ == "__main__":
    main()
