from datetime import timedelta
import re

from streamlit.testing.v1 import AppTest

from raahi.models import today_ist
from raahi.travel_tools import search_flights


def widget(app, label):
    return next(button for button in app.button if button.label == label)


def find_tickets(app, origin, destination, departure, mode="flight"):
    app.button_group(key="travel_mode").set_value(mode)
    app.text_input(key="origin").set_value(origin)
    app.text_input(key="destination").set_value(destination)
    app.date_input(key="departure").set_value(departure)
    return widget(app, "Find tickets").click().run()


def journey_list(app):
    return next(element.proto.body for element in app.get("html")
                if 'class="journey-list"' in element.proto.body)


def test_blank_search_and_static_suggestions():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    assert not app.exception
    assert len(app.sidebar) == 0
    assert not app.text_area
    assert app.text_input(key="origin").value == ""
    assert app.text_input(key="destination").value == ""
    assert app.date_input(key="departure").value is None
    suggestions = next(item.proto.body for item in app.get("html") if "route-ideas" in item.proto.body
                       and "Patna" in item.proto.body)
    assert "Patna → Bengaluru" in suggestions
    assert "Bengaluru → London" in suggestions
    assert "<a" not in suggestions.replace("<aside", "") and "<button" not in suggestions
    widget(app, "Find tickets").click().run()
    assert any("Enter both cities and a departure date" in item.value for item in app.warning)


def test_search_shows_every_dated_sample_flight_in_departure_order():
    departure = today_ist() + timedelta(days=7)
    app = AppTest.from_file("app.py", default_timeout=20).run()
    find_tickets(app, "PAT", "LHR", departure)
    assert not app.exception
    assert not app.radio
    assert not app.expander
    assert any(item.value == "Patna → London" for item in app.subheader)
    html = journey_list(app)
    expected = search_flights.invoke({"source": "Patna", "destination": "London", "travel_date": departure.isoformat()})
    assert html.count('class="journey-card"') == len(expected["options"])
    shown_times = re.findall(r'<div class="journey-time">\s*<strong>(\d{2}:\d{2})</strong>', html)
    assert shown_times == sorted(row["departure"] for row in expected["options"])
    assert not app.get("link_button")


def test_country_resolution_preserves_date_and_booking_requires_approval():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    find_tickets(app, "Patna", "Italy", today_ist())
    assert any("Choose a city" in item.value for item in app.subheader)
    app.selectbox(key="clarify_destination").select("Rome, Lazio, Italy")
    widget(app, "Use selected city").click().run()
    assert not app.exception
    assert any(item.value == "Patna → Rome" for item in app.subheader)
    assert len(app.date_input) == 1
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
    assert not app.expander
