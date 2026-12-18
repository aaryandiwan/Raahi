"""Raahi's one-way ticket search and simulated booking interface."""

from datetime import date, datetime
from html import escape
from pathlib import Path
from uuid import uuid4

import streamlit as st
from langgraph.types import Command

from agents.booking_agent import bookable_option, within_booking_budget
from core.journey_times import fits_return, journey_times
from agents.train_agent import check_train_fare
from core.live_inventory import LiveInventoryError, RAIL_CLASSES
from core.locations import location_choices
from core.models import CABINS, Cabin, Intent, Mode, today_ist
from core.providers import demo_extract, gemini_functions, gemini_key
from core.workflow import build_graph
from core.execution import execution_rows
from homepage import show_homepage
from planner_ui import planner_header

STYLE = Path(__file__).with_name("ui.css")
MODES = {"flight": "Flights", "train": "Trains", "bus": "Buses"}
SORT = {
    "Departure time": lambda row: (row["departure"], row["option_id"]),
    "Lowest fare": lambda row: (row["price"] is None, row["price"] or 0, row["departure"], row["option_id"]),
    "Shortest journey": lambda row: (row["duration_minutes"], row["departure"], row["option_id"]),
}
TRANSPORT_LABELS = {"flight": "✈︎  Flights", "train": "🚆︎  Trains", "bus": "🚌︎  Buses"}


def planner_quote() -> None:
    st.html('<p class="planner-quote">The journey is part of the story.</p>')



def duration(minutes: int) -> str:
    hours, remainder = divmod(minutes, 60)
    return f"{hours}h {remainder:02d}m"


def date_label(value: str) -> str:
    departure = date.fromisoformat(value)
    return f"{departure:%a}, {departure.day} {departure:%b %Y}"


def run_search(intent: Intent | str) -> None:
    payload = {"request": intent} if isinstance(intent, str) else {
        "request": f"{intent.source} → {intent.destination}", "intent": intent.model_dump()
    }
    config = {"configurable": {"thread_id": str(uuid4())}}
    graph = st.session_state.graph
    with st.spinner("Checking live inventory…"):
        st.session_state.result = graph.invoke(payload, config)
    st.session_state.thread = config


def clear_results() -> None:
    for field in ("result", "graph", "thread", "selected", "selected_return", "approved", "booking_warning",
                  "clarify_source", "clarify_destination", "result_sort", "seats_only", "nonstop_only",
                  "quote_train_outbound", "quote_train_return"):
        st.session_state.pop(field, None)


def change_transport() -> None:
    st.session_state.origin = None
    st.session_state.destination = None
    clear_results()


def start_search(
    origin: str, destination: str, departure: date, mode: Mode, return_date: date | None, cabin: Cabin,
) -> None:
    clear_results()
    st.session_state.graph = build_graph(demo_extract, live=True)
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
                st.selectbox(label, list(location_choices((intent["modes"] or ["flight"])[0])), index=None, placeholder="", key=key)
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
        choices = location_choices((result["intent"]["modes"] or ["flight"])[0])
        canonical = {field: choices.get(value, value) for field, value in answers.items()}
        run_search(Intent.model_validate({**result["intent"], **canonical}))


def fare_label(price: float | None) -> str:
    if price is None:
        return "Fare not quoted"
    return "₹" + f"{price:,.2f}".removesuffix(".00")


def journey_card(row: dict, trip: dict, *, returning: bool = False) -> str:
    seats = row["available_seats"]
    if seats is None:
        availability = "" if row.get("provider") == "RailRadar" else "Seat availability unknown"
    elif seats == 0:
        availability = "Sold out"
    else:
        qualifier = "" if row.get("provider") else "sample "
        availability = f"{seats} {qualifier}{'seat' if seats == 1 else 'seats'}"
    seat_style = "unknown" if seats is None else ("sold-out" if seats == 0 else "available")
    departure, arrival = journey_times(row, trip, returning=returning)
    offset = (arrival.date() - departure.date()).days
    arrival_day = f" <small>{offset:+d}d</small>" if offset else ""
    itinerary = row["itinerary"]
    if itinerary in {"Nonstop sample", "Sample nonstop"}:
        itinerary = "Nonstop"
    extra = f" · {itinerary}" if itinerary and itinerary != row["category"] else ""
    number = f"{row['service_number']} · " if row.get("service_number") else ""
    service_details = escape(number + row["category"] + extra)
    fare = fare_label(row["price"])
    if row.get("provider") == "RailRadar" and row["price"] is None:
        fare = "Check current fare on IRCTC"
    if row.get("fare_kind") in {"listed", "estimated", "sample"} and row["price"] is not None:
        fare = f"{row['fare_kind'].title()} {fare}"
    source_badge = escape(row.get("provider") or "Sample inventory")
    provenance = ""

    if row.get("provider") == "Yaanmitra":
        freshness = {"snapshot": "Stored snapshot", "live": "Provider search result"}.get(row.get("data_kind"), "")
        provenance = escape(" | ".join(filter(None, [
            "Data via Yaanmitra", row.get("source_name"), freshness, row.get("read_at"), row.get("fare_note"),
        ])))
    links = " ".join(
        f'<a href="{escape(link["url"])}" target="_blank" rel="noopener noreferrer">{escape(link["label"])}</a>'
        for link in row.get("booking_links", [])
    )
    train_action = ""
    if row["mode"] == "train":
        text = "\n".join([
            f"Train: {row.get('service_number') or 'Not reported'} | {row['operator']}",
            f"From: {row.get('departure_code') or row['source']}",
            f"To: {row.get('arrival_code') or row['destination']}",
            f"Travel date: {departure:%Y-%m-%d} | Departure: {departure:%H:%M}",
            f"Arrival: {arrival:%Y-%m-%d %H:%M}",
            f"Class: {row.get('selected_class') or 'Choose on IRCTC'}",
        ])
        train_action = f"""
<div class="train-booking">
<a class="irctc-action" href="https://www.irctc.co.in/nget/train-search" target="_blank" rel="noopener noreferrer">Check fare &amp; book on IRCTC</a>
<details><summary>Train details for booking</summary>
<pre>{escape(text)}</pre><button type="button" class="copy-train" data-details="{escape(text, quote=True)}">Copy train details</button>
</details>
</div>"""
    return f"""
<article class="journey-card" aria-label="{escape(row['operator'])} {escape(row['option_id'])}">
  <div class="journey-service">
    <strong>{escape(row['operator'])}</strong>
    <span>{service_details}</span>
    <span class="journey-source">{source_badge}</span>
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
    <strong>{escape(fare)}</strong>
    {f"<span>{provenance}</span>" if provenance else ""}
    {f"<span>{links}</span>" if links else ""}
    <span class="{seat_style}">{availability}</span>
  </div>
  {train_action}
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
    options = {row["option_id"]: row for row in rows if bookable_option(row)}
    st.selectbox(
        label, list(options), index=None, key=key,
        format_func=lambda option: (
            f"{options[option]['departure']} · {options[option]['operator']} · {fare_label(options[option]['price'])}"
        ),
    )


def show_booking(result: dict, rows: list[dict], inbound: list[dict]) -> None:
    if result.get("__interrupt__"):
        trip = result["trip"]
        rows = [row for row in rows if bookable_option(row) and within_booking_budget(row, None, trip)]
        available = rows
        if not available:
            return
        if result["trip"].get("return_date") and not any(
            fits_return(outbound, back, trip) and within_booking_budget(outbound, back, trip)
            for outbound in available for back in inbound if bookable_option(back)
        ):
            st.caption("Adjust the filters to choose a compatible outbound and return departure.")
            return
        st.subheader("Simulate a booking")
        st.caption("Simulated booking — demonstration only.")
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
            f"**Simulated booking · {booking['reference']}**  \n{summary}  \nTotal · {fare_label(booking.get('total_price', row['price']))}"
        )


def show_leg(
    rows: list[dict], trip: dict, mode: str, only_available: bool, *, returning: bool = False, nonstop: bool = False,
) -> None:
    route = (trip["destination"], trip["source"]) if returning else (trip["source"], trip["destination"])
    day = trip["return_date"] if returning else trip["travel_date"]
    live = bool(rows and rows[0].get("provider"))
    count = len(rows)
    available = sum((row["available_seats"] or 0) > 0 for row in rows)
    known_seats = any(row["available_seats"] is not None for row in rows)
    kind = "services" if mode == "mixed" else MODES[mode].lower()
    st.subheader(" → ".join(route))
    st.caption(
        f"{date_label(day) if day else "Date flexible"} · {count} {'' if live else 'sample '}{kind}"
        + (f" · {available} with seats" if known_seats else "")
    )
    if not rows:
        st.info(f"No {'nonstop ' if nonstop else ''}{kind} returned for this route and date.")
        return
    visible = [row for row in rows if not only_available or (row["available_seats"] or 0) > 0]
    if visible:
        cards = "".join(journey_card(row, trip, returning=returning) for row in visible)
        st.html(f'<div class="journey-list">{cards}</div>')
        if any(row["mode"] == "train" for row in visible):
            st.html(Path(__file__).with_name("train_cards.html"), unsafe_allow_javascript=True)
    else:
        st.info("All sample departures are sold out. Turn off the seats filter to view the schedule.")


def show_train_quote(rows: list[dict], key: str) -> None:
    if not rows:
        return
    st.markdown("**Train fare and availability**")
    st.caption("RailRadar schedules do not include fares. Select a train and coach class to request a quote. The configured free account currently cannot access RailRadar fare or seat endpoints.")
    choices = {row["option_id"]: row for row in rows}
    row = st.selectbox(
        "Train departure", list(choices), index=None, key=f"quote_train_{key}",
        format_func=lambda code: f"{choices[code]['departure']} | {choices[code]['service_number']} | {choices[code]['operator']}",
    )
    if row is None:
        return
    selected = choices[row]
    classes = selected.get("travel_classes") or list(RAIL_CLASSES)
    with st.form(f"train_quote_{key}"):
        category = st.selectbox("Train class", classes, format_func=lambda code: f"{code} - {RAIL_CLASSES[code]}")
        inspect = st.form_submit_button("Check fare and availability")
    if inspect:
        try:
            quote = check_train_fare.invoke({"row": selected, "travel_class": category})
        except LiveInventoryError as exc:
            st.info(str(exc))
        else:
            st.caption(f"RailRadar | {selected['service_number']} | {category} | General quota")
            errors = quote.get("errors", {})
            if quote["price"] is not None:
                st.write(f"**{fare_label(quote['price'])}**")
                st.caption(f"Verified provider fare | {category} | Checked {quote['verified_fare']['checked_at']}")
            else:
                st.info(f"Fare unavailable. {errors.get('fare', 'RailRadar did not supply a fare.')}")
            if quote["status"] or quote["seats"] is not None:
                detail = quote["status"] or "Availability reported"
                st.write(f"{detail} | {quote['seats']} seats" if quote["seats"] is not None else detail)
            else:
                st.info(f"Availability unknown. {errors.get('seats', 'RailRadar did not report availability for this date.')}")
            st.caption("RailRadar reservation data is advisory. This check does not reserve a seat.")


def show_results(result: dict) -> None:
    if result.get("city_questions"):
        clarify_route(result)
        return
    if result.get("error"):
        st.error(result["error"])
    if result.get("transport_choices") or result.get("needs_date"):
        intent = Intent.model_validate(result["intent"])
        with st.form("complete_trip"):
            modes = st.multiselect("Transport", result.get("transport_choices", intent.modes),
                                   default=intent.modes, format_func=MODES.__getitem__)
            departure = st.date_input("Trip departure", value=None, min_value=today_ist())
            if st.form_submit_button("Continue") and modes:
                updated = {"modes": modes}
                if departure:
                    updated["travel_date"] = departure.isoformat()
                run_search(intent.model_copy(update=updated))
                st.rerun()
    if "ranked" not in result:
        return
    if messages := result.get("inventory_errors"):
        for message in messages:
            st.info(message)
        if not (result.get("ranked") or result.get("return_options")):
            return
    live = result.get("live", False)
    if live and "train" in result["trip"]["modes"]:
        st.info("Live train fares and seat availability can be checked on IRCTC. Booking is completed securely on the official website.")

    trip = result["trip"]
    explanation = result.get("explanation") or result.get("recommendation", {}).get("explanation")
    recommended = result.get("recommendation", {})
    option = next((row for row in result.get("ranked", []) if row["option_id"] == recommended.get("option_id")), None)
    if option:
        st.subheader("Raahi recommends")
        st.write(f"**{MODES[option['mode']]} | {option['operator']} | {fare_label(option['price'])}**")
        st.caption(f"{option['departure']} departure | {duration(option['duration_minutes'])} | {option.get('provider') or 'Sample travel data - demonstration mode'}")
        st.caption(recommended.get("method", result.get("recommendation_method", "Deterministic comparison")))
    if explanation:
        st.success(explanation)
    modes = trip["modes"]
    mode = modes[0] if len(modes) == 1 else "mixed"
    rows, inbound = result["ranked"], result.get("return_options", [])
    if rows or inbound:
        order_col, availability_col, nonstop_col = st.columns([1.2, 1, 1], vertical_alignment="bottom")
        order = order_col.selectbox("Sort departures", list(SORT), key="result_sort")
        show_seat_filter = any(row["available_seats"] is not None for row in rows + inbound)
        only_available = show_seat_filter and availability_col.toggle("Seats available only", key="seats_only")
        nonstop = mode == "flight" and nonstop_col.toggle("Nonstop only", key="nonstop_only")
        rows = sorted(rows, key=SORT[order])
        inbound = sorted(inbound, key=SORT[order])
        if live:
            checked = datetime.fromisoformat(result["checked_at"])
            st.caption(f"{', '.join(sorted({row['provider'] for row in rows + inbound if row.get('provider')})) or 'Sample inventory'} · Checked {checked:%H:%M} UTC · Local departure and arrival times")
            if mode == "flight" and trip["return_date"]:
                st.caption("Outbound and return prices are separate one-way quotes.")
        else:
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
        if (not live or mode == "flight") and rows and inbound and not (result.get("__interrupt__") or result.get("booking") or result.get("error")):
            st.caption("Try different dates if these departures do not form a bookable round trip.")
    else:
        show_leg(shown, trip, mode, only_available, nonstop=nonstop)
    show_booking(result, [row for row in shown if not (live and row["mode"] == "train")],
                 [row for row in shown_return if not (live and row["mode"] == "train")])


def show_trace(result: dict) -> None:
    if not result.get("trace"):
        return
    st.subheader("Behind your journey")
    st.caption("See how Raahi's agents work together to plan your trip.")
    with st.expander("Agent execution", expanded=True):
        for row in execution_rows(result):
            st.write(f"**{row['agent']} Agent | {row['status']}**")
            st.caption(row["responsibility"])
            st.text(row["detail"])


def apply_discovery() -> None:
    selection = st.session_state.pop("discovery", None)
    if selection is None:
        return
    destination, region, mood = selection
    clear_results()
    for key in ("origin", "destination", "departure", "return_date", "regional_city",
                "trip_request", "mood_destination"):
        st.session_state.pop(key, None)
    st.session_state.discovery_region = region
    st.session_state.discovery_mood = mood is not None
    if mood:
        st.session_state.search_type = "AI-assisted"
        st.session_state.trip_request = mood
    else:
        st.session_state.search_type = "Standard search"
        if destination is None:
            return
        places = location_choices(st.session_state.get("travel_mode", "flight"))
        st.session_state.destination = next(
            (label for label, city in places.items() if destination and city.startswith(f"{destination},")), None
        )
        if destination and st.session_state.destination is None:
            st.session_state.trip_request = f"I would like to travel to {destination}."
            st.session_state.search_type = "AI-assisted"


def use_regional_arrival() -> None:
    if arrival := st.session_state.get("regional_city"):
        st.session_state.destination = arrival
        st.session_state.discovery_region = None


def return_home() -> None:
    st.session_state.page = "home"


def render_page() -> None:
    st.set_page_config(page_title="Raahi · Journey planner", page_icon="✈️", layout="wide")
    if not st.session_state.get("live_ui"):
        clear_results()
        st.session_state.live_ui = True
    st.html(STYLE)
    for key in ("search_type", "travel_mode", "origin", "destination", "departure", "return_date",
                "cabin", "trip_request", "inventory", "mood_destination", "selected", "selected_return", "approved"):
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]
    if st.session_state.get("page", "home") == "home":
        show_homepage()
        return
    apply_discovery()
    with st.container(key="planner_navigation"):
        st.button("Back to Raahi home", on_click=return_home)
    mode_for_hero = st.session_state.get("travel_mode", "flight")
    arrival_for_hero = st.session_state.get("destination")
    if st.session_state.get("search_type") == "AI-assisted":
        mode_for_hero = "flight"
        arrival_for_hero = st.session_state.get("mood_destination")
    hero_locations = location_choices(mode_for_hero)
    st.html(planner_header(hero_locations.get(arrival_for_hero), st.session_state.get("discovery_region")))
    st.segmented_control("Search type", ["Standard search", "AI-assisted"],
                         default=None if "search_type" in st.session_state else "Standard search",
                         required=True, key="search_type", on_change=clear_results)
    if st.session_state.search_type == "AI-assisted":
        with st.container(border=True, key="assistant_panel"):
            request = st.text_area("Describe your trip", max_chars=1200, key="trip_request")
            mood = st.session_state.get("discovery_mood", False)
            arrival = None
            if mood:
                arrival = st.selectbox("Arrival city", list(location_choices("flight")),
                                       index=None, placeholder="Choose an arrival city", key="mood_destination")
            with st.form("assistant"):
                inventory = st.radio("Inventory", ["Live", "Sample"], horizontal=True, key="inventory")
                submitted = st.form_submit_button("Ask Raahi", type="primary")
        planner_quote()
        if submitted and mood and not arrival:
            st.warning("Choose an arrival city before searching.")
        elif submitted:
            clear_results()
            if key := gemini_key():
                extract, choose = gemini_functions(key)
                st.session_state.graph = build_graph(extract, choose, live=inventory == "Live")
                run_search(f"{request}\nDestination: {location_choices('flight')[arrival]}." if arrival else request)
            elif inventory == "Sample":
                st.info("AI assistance unavailable. Deterministic request parsing is active.")
                st.session_state.graph = build_graph(demo_extract)
                run_search(f"{request}\nDestination: {location_choices('flight')[arrival]}." if arrival else request)
            else:
                st.info("Set GEMINI_API_KEY in the local .env file to enable AI-assisted search.")
        if "result" in st.session_state:
            show_results(st.session_state.result)
            show_trace(st.session_state.result)
        return
    with st.container(border=True, key="search_panel"):
        mode = st.segmented_control(
            "Travel mode", list(MODES), required=True,
            default=None if "travel_mode" in st.session_state else "flight",
            format_func=TRANSPORT_LABELS.__getitem__, key="travel_mode", label_visibility="collapsed",
            on_change=change_transport,
        )
        locations = location_choices(mode)
        region = st.session_state.get("discovery_region")
        if region:
            arrivals = {label: city for label, city in locations.items() if (city.endswith(", Japan") if region == "Japan" else city.endswith(f", {region}, India"))}
            if arrivals:
                if region == "Himachal Pradesh":
                    st.caption("For Manali, choose a nearby arrival city in Himachal Pradesh.")
                with st.form("regional_arrival", border=False):
                    st.selectbox(f"Choose an arrival city in {region}", list(arrivals), index=None, key="regional_city")
                    st.form_submit_button("Use arrival city", on_click=use_regional_arrival)
            else:
                st.info(f"Choose a nearby arrival city for {region} in the destination field.")
        with st.container(key="ticket_fields"):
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
            submitted = action.button("Find my journey", type="primary")
    planner_quote()
    if submitted:
        if origin and destination and departure:
            start_search(locations[origin], locations[destination], departure, mode, return_date, cabin)
        else:
            st.session_state.pop("result", None)
            st.warning("Enter both cities and a departure date.")
    if "result" in st.session_state:
        show_results(st.session_state.result)
        show_trace(st.session_state.result)


def main() -> None:
    page = st.session_state.get("page", "home")
    slot = st.empty()
    if st.session_state.get("rendered_page") != page:
        slot.empty()
        st.session_state.rendered_page = page
    with slot.container():
        render_page()


if __name__ == "__main__":
    main()
