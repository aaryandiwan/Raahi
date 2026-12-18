"""Raahi's one-way ticket search and simulated booking interface."""

from datetime import date
from html import escape
from pathlib import Path
from uuid import uuid4

import streamlit as st
from langgraph.types import Command

from raahi.journey_times import fits_return, journey_times
from raahi.locations import location_choices
from raahi.models import CABINS, Cabin, Intent, Mode, today_ist
from raahi.providers import demo_extract
from raahi.workflow import build_graph

STYLE = Path(__file__).with_name("ui.css")
MODES = {"flight": "Flights", "train": "Trains", "bus": "Buses"}
SORT = {
    "Departure time": lambda row: (row["departure"], row["option_id"]),
    "Lowest fare": lambda row: (row["price"], row["departure"], row["option_id"]),
    "Shortest journey": lambda row: (row["duration_minutes"], row["departure"], row["option_id"]),
}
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
    with st.spinner("Finding sample tickets…"):
        st.session_state.result = graph.invoke(payload, config)
    st.session_state.thread = config


def start_search(
    origin: str, destination: str, departure: date, mode: Mode, return_date: date | None, cabin: Cabin,
) -> None:
    for field in ("result", "thread", "selected", "selected_return", "approved", "booking_warning",
                  "clarify_source", "clarify_destination", "result_sort", "seats_only", "nonstop_only"):
        st.session_state.pop(field, None)
    st.session_state.graph = build_graph(demo_extract)
    run_search(Intent(
        source=origin.strip(), destination=destination.strip(),
        travel_date=departure.isoformat(), return_date=return_date.isoformat() if return_date else None,
        modes=[mode], cabin=cabin,
    ))


def clarify_route(result: dict) -> None:
    intent = result["intent"]
    st.subheader("Choose a city")
    with st.form("clarify"):
        for field, choices in result["city_questions"].items():
            label = "From city" if field == "source" else "To city"
            key = f"clarify_{field}"
            if choices:
                st.selectbox(label, choices, index=None, placeholder="", key=key)
            else:
                st.selectbox(label, list(location_choices(intent["modes"][0])), index=None, placeholder="", key=key)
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
        choices = location_choices(result["intent"]["modes"][0])
        canonical = {field: choices.get(value, value) for field, value in answers.items()}
        run_search(Intent.model_validate({**result["intent"], **canonical}))


def journey_card(row: dict, trip: dict, *, returning: bool = False) -> str:
    seats = row["available_seats"]
    availability = "Sold out" if seats == 0 else f"{seats} sample {'seat' if seats == 1 else 'seats'}"
    seat_style = "sold-out" if seats == 0 else "available"
    departure, arrival = journey_times(row, trip, returning=returning)
    offset = (arrival.date() - departure.date()).days
    arrival_day = f" <small>{offset:+d}d</small>" if offset else ""
    itinerary = row["itinerary"]
    if itinerary in {"Nonstop sample", "Sample nonstop"}:
        itinerary = "Nonstop"
    extra = f" · {itinerary}" if itinerary and itinerary != row["category"] else ""
    service_details = escape(row["category"] + extra)
    return f"""
<article class="journey-card" aria-label="{escape(row['operator'])} {escape(row['option_id'])}">
  <div class="journey-service">
    <strong>{escape(row['operator'])}</strong>
    <span>{service_details}</span>
  </div>
  <div class="journey-time journey-departure">
    <strong>{departure:%H:%M}</strong>
    <span>{escape(row['source'])}</span>
  </div>
  <div class="journey-duration">
    <strong>{duration(row['duration_minutes'])}</strong>
    <span>Journey time</span>
  </div>
  <div class="journey-time">
    <strong>{arrival:%H:%M}{arrival_day}</strong>
    <span>{escape(row['destination'])}</span>
  </div>
  <div class="journey-fare">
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
    return_id = st.session_state.get("selected_return")
    if approved and (not option or st.session_state.get("approved") is not True):
        st.session_state.booking_warning = "Select a departure and check the approval box to continue."
        return
    if approved and result["trip"].get("return_date"):
        outbound = next((row for row in result["ranked"] if row["option_id"] == option), None)
        inbound = next((row for row in result["return_options"] if row["option_id"] == return_id), None)
        if not inbound or not outbound or not fits_return(outbound, inbound, result["trip"]):
            st.session_state.booking_warning = "Select a return departure after your outbound arrival."
            return
    st.session_state.pop("booking_warning", None)
    graph, config = st.session_state.graph, st.session_state.thread
    if graph.get_state(config).next == ("booking",):
        st.session_state.result = graph.invoke(Command(resume={"approved": approved, "option_id": option, "return_option_id": return_id}), config)


def booking_choice(label: str, rows: list[dict], key: str) -> None:
    options = {row["option_id"]: row for row in rows if row["available_seats"] != 0}
    st.selectbox(
        label, list(options), index=None, key=key,
        format_func=lambda option: (
            f"{options[option]['departure']} · {options[option]['operator']} · ₹{options[option]['price']:,}"
        ),
    )


def show_booking(result: dict, rows: list[dict], inbound: list[dict]) -> None:
    if result.get("__interrupt__"):
        available = [row for row in rows if row["available_seats"] > 0]
        if not available:
            return
        if result["trip"].get("return_date") and not any(
            fits_return(outbound, back, result["trip"])
            for outbound in available for back in inbound if back["available_seats"] > 0
        ):
            st.caption("Adjust the filters to choose a compatible outbound and return departure.")
            return
        st.subheader("Simulate a booking")
        with st.form("booking"):
            booking_choice("Outbound departure" if result["trip"].get("return_date") else "Departure", rows, "selected")
            if result["trip"].get("return_date"):
                booking_choice("Return departure", inbound, "selected_return")
            st.checkbox("I approve this simulated booking", key="approved")
            confirm, cancel = st.columns(2)
            confirm.form_submit_button("Confirm simulation", type="primary", on_click=resume_booking, args=(True,))
            cancel.form_submit_button("Decline", on_click=resume_booking, args=(False,))
        if warning := st.session_state.get("booking_warning"):
            st.warning(warning)
    elif booking := result.get("booking"):
        row = booking["option"]
        summary = f"{row['operator']} · {date_label(booking['travel_date'])} · {row['departure']} local"
        if back := booking.get("return_option"):
            summary += f"  \nReturn · {back['operator']} · {date_label(booking['return_date'])} · {back['departure']} local"
        st.success(
            f"**Simulated booking · {booking['reference']}**  \n{summary}  \nTotal · ₹{booking.get('total_price', row['price']):,}"
        )


def show_leg(
    rows: list[dict], trip: dict, mode: Mode, only_available: bool, *, returning: bool = False, nonstop: bool = False,
) -> None:
    route = (trip["destination"], trip["source"]) if returning else (trip["source"], trip["destination"])
    day = trip["return_date"] if returning else trip["travel_date"]
    count = len(rows)
    available = sum(row["available_seats"] > 0 for row in rows)
    st.subheader(" → ".join(route))
    st.caption(
        f"{date_label(day)} · {count} sample {mode if count == 1 else MODES[mode].lower()}"
        + (f" · {available} with seats" if count else "")
    )
    if not rows:
        st.info(f"No {'nonstop ' if nonstop else ''}sample {MODES[mode].lower()} for this route and date.")
        return
    visible = [row for row in rows if not only_available or row["available_seats"] > 0]
    if visible:
        cards = "".join(journey_card(row, trip, returning=returning) for row in visible)
        st.html(f'<div class="journey-list">{cards}</div>')
    else:
        st.info("All sample departures are sold out. Turn off the seats filter to view the schedule.")


def show_results(result: dict) -> None:
    if result.get("city_questions"):
        clarify_route(result)
        return
    if result.get("error"):
        st.error(result["error"])
    if "ranked" not in result:
        return

    trip = result["trip"]
    mode = trip["modes"][0]
    rows, inbound = result["ranked"], result.get("return_options", [])
    if rows or inbound:
        order_col, availability_col, nonstop_col = st.columns([1.2, 1, 1], vertical_alignment="bottom")
        order = order_col.selectbox("Sort departures", list(SORT), key="result_sort")
        only_available = availability_col.toggle("Seats available only", key="seats_only")
        nonstop = mode == "flight" and nonstop_col.toggle("Nonstop only", key="nonstop_only")
        rows = sorted(rows, key=SORT[order])
        inbound = sorted(inbound, key=SORT[order])
        st.caption("Sample schedule · Local times · Simulated fares and seats")
    else:
        only_available = nonstop = False
    shown = [row for row in rows if not nonstop or "nonstop" in (row["itinerary"] or "").lower()]
    shown_return = [row for row in inbound if not nonstop or "nonstop" in (row["itinerary"] or "").lower()]
    if trip["return_date"]:
        out_tab, back_tab = st.tabs(["Outbound", "Return"])
        with out_tab:
            show_leg(shown, trip, mode, only_available, nonstop=nonstop)
        with back_tab:
            show_leg(shown_return, trip, mode, only_available, returning=True, nonstop=nonstop)
        if rows and inbound and not (result.get("__interrupt__") or result.get("booking") or result.get("error")):
            st.caption("Try different dates if these departures do not form a bookable round trip.")
    else:
        show_leg(shown, trip, mode, only_available, nonstop=nonstop)
    show_booking(result, shown, shown_return)


def main() -> None:
    st.set_page_config(page_title="Raahi · Ticket search", page_icon="✈️", layout="wide")
    st.html(STYLE)
    st.html("""
<header class="brand">
    <h1>Raahi</h1>
    <p>Multi-Agent Travel Planning Assistant</p>
    <p class="tagline">Many agents. One journey.</p>
</header>
""")
    with st.container(border=True, key="search_panel"):
        mode = st.segmented_control(
            "Travel mode", list(MODES), default="flight", required=True,
            format_func=MODES.__getitem__, key="travel_mode", label_visibility="collapsed",
        )
        locations = location_choices(mode)
        previous_mode = st.session_state.get("previous_mode")
        if previous_mode and previous_mode != mode:
            old_choices = location_choices(previous_mode)
            labels = {value: label for label, value in locations.items()}
            for field in ("origin", "destination"):
                previous = old_choices.get(st.session_state.get(field))
                if previous:
                    st.session_state[field] = labels.get(previous)
        st.session_state.previous_mode = mode
        with st.form("ticket_search", border=False):
            origin_col, destination_col, date_col, return_col = st.columns([1.25, 1.25, 0.9, 0.9])
            origin = origin_col.selectbox("From", list(locations), index=None, placeholder="", key="origin")
            destination = destination_col.selectbox("To", list(locations), index=None, placeholder="", key="destination")
            departure = date_col.date_input(
                "Departure date", value=None, min_value=today_ist(), format="DD/MM/YYYY", key="departure"
            )
            return_date = return_col.date_input(
                "Return (optional)", value=None, min_value=today_ist(), format="DD/MM/YYYY", key="return_date"
            )
            if mode == "flight":
                cabin_col, action = st.columns([1, 3], vertical_alignment="bottom")
                cabin = cabin_col.selectbox("Cabin class", CABINS, key="cabin")
            else:
                action = st
                cabin = "Economy"
            submitted = action.form_submit_button("Find tickets", type="primary")
    st.html(
        '<aside class="route-ideas"><p>Where would you like to go?</p><div>'
        + "".join(f"<span>{route}</span>" for route in ROUTE_IDEAS) + "</div></aside>"
    )
    if submitted:
        if origin and destination and departure:
            start_search(locations[origin], locations[destination], departure, mode, return_date, cabin)
        else:
            st.session_state.pop("result", None)
            st.warning("Enter both cities and a departure date.")
    if "result" in st.session_state:
        show_results(st.session_state.result)


if __name__ == "__main__":
    main()
