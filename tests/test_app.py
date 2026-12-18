from datetime import timedelta
import re

import pytest

from streamlit.testing.v1 import AppTest

from core.locations import find_places, location_choices
from core.models import today_ist
from core.travel_tools import search_flights
from core import workflow


@pytest.fixture(autouse=True)
def offline_regression_graph(monkeypatch):
    """Exercise the demo-only presentation without replacing the public default."""
    build = workflow.build_graph
    monkeypatch.setattr(workflow, "build_graph", lambda extract, choose=None, **kwargs: build(extract, choose))


def widget(app, label):
    return next(button for button in app.button if button.label == label)


def find_tickets(app, origin, destination, departure, mode="flight", return_date=None, cabin="Economy"):
    if app.button_group(key="travel_mode").value != mode:
        app.button_group(key="travel_mode").set_value(mode).run()
    choices = location_choices(mode)
    for field, value in [("origin", origin), ("destination", destination)]:
        resolved = find_places(value)
        canonical = resolved[0].label if len(resolved) == 1 else value
        label = next(label for label, target in choices.items() if target == canonical)
        app.selectbox(key=field).select(label)
    app.date_input(key="departure").set_value(departure)
    app.date_input(key="return_date").set_value(return_date)
    if mode == "flight":
        app.selectbox(key="cabin").select(cabin)
    return widget(app, "Find my journey").click().run()


def journey_list(app):
    return next(element.proto.body for element in app.get("html")
                if 'class="journey-list"' in element.proto.body)


def test_blank_search_and_generic_planner():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    next(button for button in app.button if button.label == "Plan my journey").click().run()
    assert not app.exception
    assert len(app.sidebar) == 0
    assert not app.text_area
    assert app.selectbox(key="origin").value is None
    assert app.selectbox(key="origin").proto.placeholder.strip() == ""
    assert any("DEL" in label and "Delhi, India" in label for label in app.selectbox(key="origin").options)
    assert app.selectbox(key="destination").value is None
    assert app.selectbox(key="destination").proto.placeholder.strip() == ""
    assert app.date_input(key="departure").value is None
    html = [item.proto.body for item in app.get("html")]
    assert any('data-scene="hero"' in body for body in html)
    assert all("route-ideas" not in body and "Where would you like to go?" not in body for body in html)
    widget(app, "Find my journey").click().run()
    assert any("Enter both cities and a departure date" in item.value for item in app.warning)


def test_search_shows_every_dated_sample_flight_in_departure_order():
    departure = today_ist() + timedelta(days=7)
    app = AppTest.from_file("app.py", default_timeout=20).run()
    next(button for button in app.button if button.label == "Plan my journey").click().run()
    find_tickets(app, "PAT", "LHR", departure)
    assert not app.exception
    assert not app.radio
    assert [panel.label for panel in app.expander] == ["Agent execution"]
    assert any(item.value == "Patna → London" for item in app.subheader)
    html = journey_list(app)
    expected = search_flights.invoke({"source": "Patna", "destination": "London", "travel_date": departure.isoformat()})
    assert html.count('class="journey-card"') == len(expected["options"])
    shown_times = re.findall(r'<div class="journey-time journey-departure">\s*<strong>(\d{2}:\d{2})</strong>', html)
    assert shown_times == sorted(row["departure"] for row in expected["options"])
    assert not app.get("link_button")


def test_country_resolution_preserves_date_and_booking_requires_approval():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    next(button for button in app.button if button.label == "Plan my journey").click().run()
    find_tickets(app, "Patna", "Italy", today_ist())
    assert any("Choose a city" in item.value for item in app.subheader)
    app.selectbox(key="clarify_destination").select("Rome, Lazio, Italy")
    widget(app, "Use selected city").click().run()
    assert not app.exception
    assert any(item.value == "Patna → Rome" for item in app.subheader)
    assert len(app.date_input) == 2
    assert 'class="journey-card"' in journey_list(app)
    widget(app, "Confirm simulation").click().run()
    assert any("check the approval box" in item.value for item in app.warning)
    app.selectbox(key="selected").select("G1")
    app.checkbox(key="approved").check()
    widget(app, "Confirm simulation").click().run()
    assert not app.exception
    assert any("RAAHI-" in item.value for item in app.success)
    assert all(button.label != "Confirm simulation" for button in app.button)

def test_switch_transport_and_filter_sample_tickets():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    next(button for button in app.button if button.label == "Plan my journey").click().run()
    departure = today_ist() + timedelta(days=7)
    find_tickets(app, "PAT", "DEL", departure, "train")
    assert not app.exception
    assert any("sample trains" in item.value for item in app.caption)
    assert "Northern Express" in journey_list(app)
    find_tickets(app, "PAT", "DEL", departure, "bus")
    assert not app.exception
    assert any("sample buses" in item.value for item in app.caption)
    app.selectbox(key="result_sort").select("Lowest fare").run()
    html = journey_list(app)
    amounts = [int(raw.replace(",", "")) for raw in re.findall(r"₹([\d,]+)", html)]
    assert amounts and amounts == sorted(amounts)
    app.toggle(key="seats_only").set_value(True).run()
    assert "Sold out" not in journey_list(app)
    app.selectbox(key="selected").select("B71")
    app.checkbox(key="approved").check()
    widget(app, "Confirm simulation").click().run()
    assert not app.exception
    assert any("RAAHI-" in item.value for item in app.success)
    assert [panel.label for panel in app.expander] == ["Agent execution"]

def test_round_trip_cabin_sorts_and_approves_both_directions():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    next(button for button in app.button if button.label == "Plan my journey").click().run()
    departure = today_ist() + timedelta(days=7)
    inbound = departure + timedelta(days=3)
    find_tickets(app, "DEL", "BLR", departure, return_date=inbound, cabin="Business")
    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["Outbound", "Return"]
    html = [element.proto.body for element in app.get("html") if 'class="journey-list"' in element.proto.body]
    assert len(html) == 2 and all("Business" in block for block in html)
    result = app.session_state.result
    first = next(row for row in result["ranked"] if row["available_seats"] > 0)
    second = next(row for row in result["return_options"] if row["available_seats"] > 0)
    app.selectbox(key="selected").select(first["option_id"])
    app.checkbox(key="approved").check()
    widget(app, "Confirm simulation").click().run()
    assert any("Select a return departure" in item.value for item in app.warning)
    app.selectbox(key="selected_return").select(second["option_id"])
    widget(app, "Confirm simulation").click().run()
    assert not app.exception
    assert any(f"Total · ₹{first['price'] + second['price']:,}" in item.value for item in app.success)


def test_train_dropdown_offers_station_abbreviations():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    next(button for button in app.button if button.label == "Plan my journey").click().run()
    app.button_group(key="travel_mode").set_value("train").run()
    assert any("PNBE" in label for label in app.selectbox(key="origin").options)
    assert any("NDLS" in label for label in app.selectbox(key="destination").options)
    assert not any(widget.key == "cabin" for widget in app.selectbox)

def test_switching_modes_clears_both_endpoints_and_previous_results():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    next(button for button in app.button if button.label == "Plan my journey").click().run()
    departure = today_ist() + timedelta(days=7)
    for current, following in [("flight", "train"), ("train", "bus"), ("bus", "flight")]:
        find_tickets(app, "Bengaluru", "Chennai", departure, mode=current)
        assert app.selectbox(key="origin").value
        assert app.selectbox(key="destination").value
        app.button_group(key="travel_mode").set_value(following).run()
        assert not app.exception
        assert app.selectbox(key="origin").value is None
        assert app.selectbox(key="destination").value is None
        assert "result" not in app.session_state

def test_ai_form_invokes_extractor_and_routes_workers(monkeypatch):
    from core import providers
    from core.models import Intent

    requests = []

    def extract(request):
        requests.append(request)
        return Intent(source="Patna", destination="Delhi", modes=["flight", "train"],
                      travel_date=(today_ist() + timedelta(days=7)).isoformat())

    monkeypatch.setattr(providers, "gemini_key", lambda: "test-key")
    monkeypatch.setattr(providers, "gemini_functions", lambda _: (extract, None))
    app = AppTest.from_file("app.py").run()
    next(button for button in app.button if button.label == "Plan my journey").click().run()
    app.button_group(key="search_type").set_value("AI-assisted").run()
    app.text_area[0].set_value("Compare flights and trains from Patna to Delhi")
    app.radio[0].set_value("Sample")
    widget(app, "Ask Raahi").click().run()
    assert not app.exception
    assert requests == ["Compare flights and trains from Patna to Delhi"]
    result = app.session_state.result
    assert {entry["agent"] for entry in result["trace"]} == {"Supervisor", "Flight", "Train", "Comparison"}
    assert result["__interrupt__"]
    assert not result.get("booking")


@pytest.mark.parametrize("destination", ["Manali", "Goa", "Jaipur", "Kerala", "Udaipur", "Varanasi", "Kashmir", "Japan"])
def test_home_destination_handoff(destination):
    app = AppTest.from_file("app.py").run()
    assert any('href="#destinations"' in element.proto.body for element in app.get("html"))
    assert not app.selectbox
    widget(app, f"Plan for {destination}").click().run()
    assert not app.exception
    assert any(f'data-scene="{destination.lower()}"' in item.proto.body for item in app.get("html"))
    assert app.selectbox(key="origin").value is None
    assert app.date_input(key="departure").value is None
    field = app.selectbox(key="destination")
    if destination in {"Manali", "Goa", "Kerala", "Kashmir", "Japan"}:
        region = {"Manali": "Himachal Pradesh", "Kashmir": "Jammu and Kashmir"}.get(destination, destination)
        assert field.value is None
        picker = next(box for box in app.selectbox if box.label == f"Choose an arrival city in {region}")
        picker.select(picker.options[0])
        widget(app, "Use arrival city").click().run()
        assert app.selectbox(key="destination").value is not None
    else:
        assert destination in field.value
    edited = next(option for option in field.options if "Delhi, Delhi, India" in option)
    app.selectbox(key="destination").select(edited).run()
    assert app.selectbox(key="destination").value == edited
    assert any('data-scene="hero"' in item.proto.body for item in app.get("html"))
    assert "result" not in app.session_state


@pytest.mark.parametrize("mood", ["Mountain escape", "Beach getaway", "City adventure", "A spontaneous trip"])
def test_home_mood_requires_an_arrival_before_search(mood, monkeypatch):
    from core import providers

    def unexpected_key_lookup():
        pytest.fail("Homepage interactions must not start an AI search")

    monkeypatch.setattr(providers, "gemini_key", unexpected_key_lookup)
    app = AppTest.from_file("app.py").run()
    widget(app, mood).click().run()
    assert not app.exception
    assert app.button_group(key="search_type").value == "AI-assisted"
    assert app.text_area(key="trip_request").value
    assert app.selectbox(key="mood_destination").value is None
    widget(app, "Ask Raahi").click().run()
    assert any("Choose an arrival city" in warning.value for warning in app.warning)
    app.text_area(key="trip_request").set_value("My edited trip")
    app.run()
    assert app.text_area(key="trip_request").value == "My edited trip"
    widget(app, "Back to Raahi home").click().run()
    widget(app, "Plan my journey").click().run()
    assert app.button_group(key="search_type").value == "Standard search"
    assert not app.text_area
    assert "result" not in app.session_state


@pytest.mark.parametrize(("first", "second", "scene", "region"), [
    ("Plan for Manali", "Plan my journey", "hero", None),
    ("Plan for Goa", "Plan my journey", "hero", None),
    ("Plan for Jaipur", "Plan for Kerala", "kerala", "Kerala"),
    ("Plan for Kerala", "Plan for Manali", "manali", "Himachal Pradesh"),
])
def test_home_handoffs_replace_previous_destination(first, second, scene, region):
    app = AppTest.from_file("app.py").run()
    widget(app, first).click().run()
    for box in app.selectbox:
        if box.label.startswith("Choose an arrival city"):
            box.select(box.options[0])
            widget(app, "Use arrival city").click().run()
            break
    assert app.selectbox(key="destination").value is not None
    widget(app, "Back to Raahi home").click().run()
    widget(app, second).click().run()
    assert not app.exception
    assert any(f'data-scene="{scene}"' in item.proto.body for item in app.get("html"))
    assert app.selectbox(key="origin").value is None
    assert app.selectbox(key="destination").value is None
    pickers = [box for box in app.selectbox if box.label.startswith("Choose an arrival city")]
    assert [box.label for box in pickers] == ([f"Choose an arrival city in {region}"] if region else [])
    assert all(box.value is None for box in pickers)
    assert "result" not in app.session_state


def test_general_entry_clears_trip_but_input_edits_preserve_other_fields():
    app = AppTest.from_file("app.py").run()
    widget(app, "Plan my journey").click().run()
    origin = next(label for label in app.selectbox(key="origin").options if "PAT" in label and "Patna," in label)
    destination = next(label for label in app.selectbox(key="destination").options if "JAI" in label and "Jaipur," in label)
    departure = today_ist() + timedelta(days=7)
    app.selectbox(key="origin").select(origin).run()
    app.date_input(key="departure").set_value(departure).run()
    app.selectbox(key="destination").select(destination).run()
    assert app.selectbox(key="origin").value == origin
    assert app.date_input(key="departure").value == departure
    assert app.selectbox(key="destination").value == destination
    assert "result" not in app.session_state
    widget(app, "Back to Raahi home").click().run()
    widget(app, "Plan my journey").click().run()
    assert app.selectbox(key="origin").value is None
    assert app.selectbox(key="destination").value is None
    assert app.date_input(key="departure").value is None


def test_general_entry_clears_previous_results_trace_and_pending_booking():
    app = AppTest.from_file("app.py").run()
    widget(app, "Plan for Jaipur").click().run()
    find_tickets(app, "Delhi", "Jaipur", today_ist() + timedelta(days=7), mode="train")
    assert app.session_state.result["__interrupt__"]
    assert any(panel.label == "Agent execution" for panel in app.expander)
    app.checkbox(key="approved").check().run()
    widget(app, "Back to Raahi home").click().run()
    widget(app, "Plan my journey").click().run()
    assert all(key not in app.session_state for key in ("result", "thread", "graph", "approved", "selected"))
    assert not app.expander


def test_native_theme_and_rerun_have_one_matching_canvas_style():
    import tomllib
    from pathlib import Path

    with Path(".streamlit/config.toml").open("rb") as config:
        assert tomllib.load(config)["theme"]["backgroundColor"].lower() == "#f8f5ef"
    app = AppTest.from_file("app.py").run()
    for label in ("Plan my journey", "Back to Raahi home", "Plan my journey"):
        widget(app, label).click().run()
        sheets = [item.proto.body for item in app.get("html") if 'var(--background-color, #f8f5ef)' in item.proto.body]
        assert len(sheets) == 1


def test_home_credits_are_an_unobtrusive_document_link():
    from pathlib import Path
    app = AppTest.from_file("app.py").run()
    assert not any(panel.label == "Photography credits" for panel in app.expander)
    assert any("IMAGE_CREDITS.md" in item.value for item in app.caption)
    credits = Path("docs/IMAGE_CREDITS.md").read_text(encoding="utf-8")
    assert "Simon-and-you" in credits and "CC BY-SA 3.0" in credits
