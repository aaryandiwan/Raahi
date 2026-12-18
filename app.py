"""Streamlit entry point for Raahi."""

from uuid import uuid4

import streamlit as st
from langgraph.types import Command

from raahi.models import SUPPORTED_ROUTES, canonical_city, today_ist
from raahi.providers import demo_extract, gemini_functions, gemini_key
from raahi.workflow import build_graph


def duration(minutes: int) -> str:
    return f"{minutes // 60}h {minutes % 60:02d}m"


def start_search(request: str, provider: str, key: str) -> None:
    for field in ("result", "graph", "thread", "selected", "approved", "booking_warning",
                  "booking_date", "clarify_source", "clarify_destination"):
        st.session_state.pop(field, None)
    if provider == "Google Gemini" and not key:
        st.session_state.result = {"error": "Enter a Gemini API key or configure GEMINI_API_KEY."}
        return
    with st.spinner("Running travel agents…"):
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
    missing, intent = result["missing_cities"], result["intent"]
    st.info(result["trace"][-1]["detail"])
    with st.form("clarify"):
        for field in missing:
            is_source = field == "source"
            other = canonical_city(intent["destination" if is_source else "source"] or "")
            choices = sorted({
                source if is_source else destination for source, destination in SUPPORTED_ROUTES
                if not other or (destination if is_source else source) == other
            })
            st.selectbox("Leaving from" if is_source else "Going to", choices,
                         index=None, key=f"clarify_{field}")
        st.form_submit_button("Find options", on_click=continue_search)


def continue_search() -> None:
    result = st.session_state.result
    answers = {field: st.session_state.get(f"clarify_{field}") for field in result["missing_cities"]}
    if all(answers.values()):
        run_search({"request": result["request"], "intent": {**result["intent"], **answers}})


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
    if result.get("missing_cities"):
        clarify_route(result)
        return
    if result.get("error"):
        st.error(result["error"])
    if not result.get("trace"):
        return
    st.caption(f"Search ran with {st.session_state.provider_used}.")
    with st.expander("Agent execution trace", expanded=True):
        for item in result["trace"]:
            st.write(f"**{item['agent']} Agent · {item['status']}** — {item['detail']}")
        if result.get("__interrupt__"):
            st.write(f"**Booking Agent · Awaiting approval** — {result['__interrupt__'][0].value['message']}")

    if "ranked" not in result:
        return
    trip = result["trip"]
    st.subheader(f"{trip['source']} → {trip['destination']}")
    date_col, budget_col, count_col = st.columns(3)
    date_col.metric("Travel date", trip["travel_date"] or "Flexible")
    budget = trip["budget"]
    budget_col.metric("Budget", f"₹{budget:,}" if budget is not None else "Any budget")
    count_col.metric("Options within budget" if budget is not None else "Options", len(result["ranked"]))
    rec = result["recommendation"]
    st.success(f"**Recommended · {rec['option_id']}**  \n{rec['explanation']}  \n_{rec['method']}_")
    by_id = {row["option_id"]: row for row in result["ranked"]}
    st.dataframe(
        [
            {"Option": row["option_id"], "Mode": row["mode"].title(), "Operator": row["operator"],
             "Class": row["category"], "Departs (IST)": row["departure"],
             "Duration (min)": row["duration_minutes"], "Fare (₹)": row["price"]}
            for row in by_id.values()
        ],
        hide_index=True,
        width="stretch",
    )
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
            f"at {row['departure']} IST · ₹{row['price']:,}"
        )


def reset_search() -> None:
    for field in ("request", "result", "graph", "thread", "selected", "approved",
                  "provider_used", "booking_warning", "booking_date", "clarify_source", "clarify_destination"):
        st.session_state.pop(field, None)


def main() -> None:
    st.set_page_config(page_title="Raahi · Travel Planning", page_icon="🧭", layout="wide")
    st.title("Raahi")
    st.subheader("Multi-Agent Travel Planning Assistant")
    st.markdown("*Many agents. One journey.*")
    st.write("Compare sample flights, trains, and buses against your route, budget, and priorities.")
    st.info("Illustrative schedules and fares. Availability is independent of the requested date. All bookings are simulated.")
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
        with st.expander("Supported routes"):
            st.write("Delhi → Mumbai, Bengaluru, Hyderabad, Kolkata, Patna\n\nMumbai → Bengaluru\n\nPatna → Delhi")
        st.button("Reset search", on_click=reset_search)

    with st.form("search"):
        request = st.text_area(
            "Where would you like to go?", value="Delhi to Mumbai", max_chars=1200, key="request",
            help="Start with a route or destination. Add a date, budget, or transport preference if you have one.",
        )
        search = st.form_submit_button("Search travel options", type="primary")
    if search:
        start_search(request, provider, key.strip() or configured_key)
    if "result" in st.session_state:
        show_results(st.session_state.result)


if __name__ == "__main__":
    main()
