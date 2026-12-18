"""Streamlit entry point for Raahi."""

from uuid import uuid4

import streamlit as st
from langgraph.types import Command

from raahi.models import today_ist
from raahi.providers import demo_extract, gemini_functions, gemini_key
from raahi.workflow import build_graph


def duration(minutes: int) -> str:
    return f"{minutes // 60}h {minutes % 60:02d}m"


def start_search(request: str, provider: str, key: str) -> None:
    for field in ("result", "graph", "thread", "selected", "approved", "booking_warning",
                  "booking_date", "clarify_source", "clarify_destination", "transport_choice", "search_date", "transport_warning", "flight_date", "clarify_date"):
        st.session_state.pop(field, None)
    if provider == "Google Gemini" and not key:
        st.session_state.result = {"error": "Enter a Gemini API key or configure GEMINI_API_KEY."}
        return
    with st.spinner("Planning your trip…"):
        if provider == "Google Gemini":
            try:
                extract, choose = gemini_functions(key)
            except Exception:
                st.session_state.result = {
                    "error": "Gemini setup failed. Check the API key and model configuration."
                }
                return
        else:
            extract, choose = demo_extract, None
        graph = build_graph(extract, choose)
        st.session_state.graph = graph
        st.session_state.provider_used = provider
        run_search({"request": request})


def run_search(payload: dict) -> None:
    config = {"configurable": {"thread_id": str(uuid4())}}
    st.session_state.result = st.session_state.graph.invoke(payload, config)
    st.session_state.thread = config


def clarify_route(result: dict) -> None:
    st.subheader(result["trace"][-1]["detail"])
    with st.form("clarify"):
        for field, choices in result["city_questions"].items():
            label = "Leaving from" if field == "source" else "Going to"
            key = f"clarify_{field}"
            if choices:
                st.selectbox(label, choices, index=None, key=key)
            else:
                st.text_input(label, value="", placeholder="City, state or country", key=key)
                if name := result["intent"].get(field):
                    st.caption(f"Couldn't match “{name}”. Try a nearby city or include its state or country.")
        if "flight" in result["intent"]["modes"] and not result["intent"]["travel_date"]:
            st.date_input("Departure date", value=None, min_value=today_ist(), key="clarify_date")
        st.form_submit_button("Continue", on_click=continue_search)


def continue_search() -> None:
    result = st.session_state.result
    answers = {
        field: (st.session_state.get(f"clarify_{field}") or "").strip()
        for field in result["city_questions"]
    }
    if all(answers.values()):
        intent = {**result["intent"], **answers}
        if date := st.session_state.get("clarify_date"):
            intent["travel_date"] = intent["travel_date"] or date.isoformat()
        run_search({"request": result["request"], "intent": intent})


MODE_LABELS = {"flight": "Flight", "train": "Train", "bus": "Bus", "compare": "Compare all suggested modes"}


def ask_transport(result: dict) -> None:
    intent = result["intent"]
    st.subheader("How would you like to travel?")
    st.write(f"{intent['source']} → {intent['destination']}")
    st.caption(result["routing_note"])
    choices = result["transport_choices"]
    with st.form("transport"):
        st.radio(
            "Transport", [*choices, "compare"] if len(choices) > 1 else choices,
            index=0 if len(choices) == 1 else None,
            format_func=MODE_LABELS.__getitem__, key="transport_choice",
        )
        if intent["travel_date"]:
            st.caption(f"Travel date · {intent['travel_date']}")
        else:
            st.date_input("Travel date (optional)", value=None, min_value=today_ist(), key="search_date")
        st.form_submit_button("Find tickets", type="primary", on_click=continue_transport)
    if st.session_state.get("transport_warning"):
        st.warning("Choose a transport option to continue.")


def continue_transport() -> None:
    result = st.session_state.result
    chosen = st.session_state.get("transport_choice")
    if not chosen:
        st.session_state.transport_warning = True
        return
    st.session_state.pop("transport_warning", None)
    date = st.session_state.get("search_date")
    intent = {
        **result["intent"], "modes": result["transport_choices"] if chosen == "compare" else [chosen],
        "compare_all": False,
        "travel_date": result["intent"]["travel_date"] or (date.isoformat() if date else None),
    }
    run_search({"request": result["request"], "intent": intent})


def ask_flight_date(result: dict) -> None:
    intent = result["intent"]
    st.subheader("When would you like to fly?")
    st.write(f"{intent['source']} → {intent['destination']}")
    with st.form("flight_date_form"):
        date = st.date_input("Departure date", value=None, min_value=today_ist(), key="flight_date")
        submitted = st.form_submit_button("Show sample flights", type="primary")
    if submitted and not date:
        st.warning("Choose a departure date to see sample flights.")
    elif submitted:
        run_search({"request": result["request"], "intent": {**intent, "travel_date": date.isoformat()}})
        st.rerun()


def resume_booking(approved: bool) -> None:
    result = st.session_state.result
    if not result.get("__interrupt__"):
        return
    option_id = st.session_state.get("selected")
    travel_date = st.session_state.get("booking_date")
    if approved and (not option_id or st.session_state.get("approved") is not True):
        st.session_state.booking_warning = "Select an option and check the approval box to continue."
        return
    if approved and not (result["trip"]["travel_date"] or travel_date):
        st.session_state.booking_warning = "Choose a travel date to simulate the booking."
        return
    st.session_state.pop("booking_warning", None)
    graph, config = st.session_state.graph, st.session_state.thread
    if graph.get_state(config).next == ("booking",):
        st.session_state.result = graph.invoke(
            Command(resume={"approved": approved, "option_id": option_id,
                            "travel_date": travel_date.isoformat() if travel_date else None}), config
        )


def show_results(result: dict) -> None:
    if result.get("city_questions"):
        clarify_route(result)
        return
    if result.get("transport_choices"):
        ask_transport(result)
        return
    if result.get("needs_date"):
        ask_flight_date(result)
        return
    if result.get("error"):
        st.error(result["error"])
    if not result.get("trace"):
        return
    if trip := result.get("trip"):
        st.subheader(f"{trip['source']} → {trip['destination']}")
        st.caption(f"{trip['source_label']} → {trip['destination_label']}")
        if trip["travel_date"]:
            st.write(f"Travel date · {trip['travel_date']}")
    st.caption(f"Search ran with {st.session_state.provider_used}.")
    with st.expander("Agent execution trace"):
        for item in result["trace"]:
            st.write(f"**{item['agent']} Agent · {item['status']}** — {item['detail']}")
        if result.get("__interrupt__"):
            st.write(f"**Booking Agent · Awaiting approval** — {result['__interrupt__'][0].value['message']}")

    if "ranked" not in result:
        return
    st.markdown("#### Sample tickets")
    st.caption("Simulated fares, schedules, and seat counts in Raahi. Prices are in INR.")
    if not result["ranked"]:
        message = result["trace"][-1]["detail"]
        st.info(message + " Try another mode or adjust your search.")
        return

    flight_search = "flight" in trip["modes"]
    if cheapest := result.get("cheapest_flight"):
        st.success(
            f"**Cheapest available sample flight · ₹{cheapest['price']:,}**  \n"
            f"{cheapest['operator']} · Departs {cheapest['departure']} local · "
            f"{duration(cheapest['duration_minutes'])} · {cheapest['itinerary']}"
        )
    if rec := result.get("recommendation"):
        if not cheapest or cheapest["option_id"] != rec["option_id"]:
            st.success(f"**Recommended · {rec['option_id']}**  \n{rec['explanation']}  \n_{rec['method']}_")
    else:
        st.info("All matching sample flights are sold out for this date in the simulation.")
    if trip["budget"] is not None:
        st.metric("Budget", f"₹{trip['budget']:,}")

    rows = []
    for row in result["ranked"]:
        display = {"Option": row["option_id"], "Mode": row["mode"].title(),
                   "Service": row["operator"], "Departs (local)": row["departure"],
                   "Duration": duration(row["duration_minutes"]), "Fare (₹)": row["price"]}
        if flight_search:
            display["Itinerary"] = row["itinerary"] or "—"
            seats = row["available_seats"]
            display["Sample availability"] = "—" if seats is None else (f"{seats} seats" if seats else "Sold out")
        rows.append(display)
    st.dataframe(rows, hide_index=True, width="stretch")
    by_id = {row["option_id"]: row for row in result["ranked"] if row["available_seats"] != 0}

    if result.get("__interrupt__"):
        st.subheader("Simulate a booking")
        with st.form("booking"):
            st.selectbox(
                "Travel option", list(by_id), index=None, key="selected",
                format_func=lambda option: (
                    f"{by_id[option]['operator']} · {option} · ₹{by_id[option]['price']:,} · "
                    f"{duration(by_id[option]['duration_minutes'])}"
                ),
            )
            if not trip["travel_date"]:
                st.date_input("Travel date", value=None, min_value=today_ist(), key="booking_date")
            st.checkbox("I approve this simulated booking", key="approved")
            confirm_col, cancel_col = st.columns(2)
            confirm_col.form_submit_button(
                "Confirm simulation", type="primary", on_click=resume_booking, args=(True,)
            )
            cancel_col.form_submit_button("Decline", on_click=resume_booking, args=(False,))
        if st.session_state.get("booking_warning"):
            st.warning(st.session_state.booking_warning)
    elif booking := result.get("booking"):
        row = booking["option"]
        st.success(
            f"**Simulated booking · {booking['reference']}**  \n"
            f"{row['operator']} · {row['mode'].title()} · {booking['travel_date']} "
            f"at {row['departure']} local · ₹{row['price']:,}"
        )


def reset_search() -> None:
    for field in ("request", "result", "graph", "thread", "selected", "approved",
                  "provider_used", "booking_warning", "booking_date", "clarify_source", "clarify_destination", "transport_choice", "search_date", "transport_warning", "flight_date", "clarify_date"):
        st.session_state.pop(field, None)


def main() -> None:
    st.set_page_config(page_title="Raahi · Travel Planning", page_icon="🧭", layout="wide")
    st.title("Raahi")
    st.subheader("Multi-Agent Travel Planning Assistant")
    st.markdown("*Many agents. One journey.*")
    st.write("Tell Raahi where you want to go. Find and compare sample tickets for your trip right here.")
    configured_key = gemini_key()
    with st.sidebar:
        st.header("Settings")
        provider = st.selectbox(
            "Planning mode", ["Google Gemini", "Offline demo"], index=0 if configured_key else 1
        )
        key = st.text_input("Gemini API key", type="password") if provider == "Google Gemini" else ""
        if provider == "Google Gemini":
            st.caption("Gemini receives the travel request and, when used, shortlist prices and durations.")
        else:
            st.caption("Offline demo understands common routes, dates, and budget phrasing.")
        with st.expander("City coverage"):
            st.write("Raahi looks up cities across the globe. Add a state or country if a city name is shared.")
        st.button("Reset search", on_click=reset_search)

    with st.form("search"):
        request = st.text_area(
            "Where would you like to go?", value="Suggest me flight tickets from Patna to Italy", max_chars=1200, key="request",
            help="Start with a route or destination. Add a date, budget, or transport preference if you have one.",
        )
        search = st.form_submit_button("Plan my trip", type="primary")
    if search:
        start_search(request, provider, key.strip() or configured_key)
    if "result" in st.session_state:
        show_results(st.session_state.result)


if __name__ == "__main__":
    main()
