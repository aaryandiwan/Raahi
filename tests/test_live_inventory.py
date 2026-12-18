"""Live integration contracts. No tests make paid or external requests."""

from datetime import timedelta

import pytest
from streamlit.testing.v1 import AppTest

from raahi import live_inventory
from raahi.locations import find_places, location_choices
from raahi.models import today_ist
from raahi.providers import demo_extract
from raahi.workflow import build_graph


@pytest.fixture(autouse=True)
def local_credentials(monkeypatch, tmp_path):
    monkeypatch.setattr(live_inventory, "ENV_PATH", tmp_path / ".env")
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    monkeypatch.delenv("RAILRADAR_API_KEY", raising=False)


def flight_payload(day):
    first = {
        "flights": [{
            "airline": "IndiGo", "flight_number": "6E 6012", "travel_class": "Economy",
            "departure_airport": {"id": "BLR", "time": f"{day} 08:25"},
            "arrival_airport": {"id": "MAA", "time": f"{day} 09:30"},
        }],
        "price": 4675, "total_duration": 65,
    }
    return {"search_metadata": {"status": "Success"}, "best_flights": [first],
            "other_flights": [{**first, "price": 4895}]}


def test_flight_uses_fresh_unfiltered_provider_quotes(monkeypatch):
    date = today_ist() + timedelta(days=7)
    seen = {}

    def fetch(url, params, provider):
        seen.update(params)
        return flight_payload(date)

    monkeypatch.setenv("SERPAPI_API_KEY", "local-test-key")
    monkeypatch.setattr(live_inventory, "get_json", fetch)
    graph = build_graph(demo_extract, live=True)
    result = graph.invoke({"request": "BLR to MAA", "intent": {
        "source": "BLR", "destination": "MAA", "modes": ["flight"], "travel_date": date.isoformat(),
    }}, {"configurable": {"thread_id": "test-live-flight"}})
    assert result["live"] is True
    assert (seen["departure_id"], seen["arrival_id"]) == ("BLR", "MAA")
    assert seen["no_cache"] == seen["deep_search"] == "true"
    assert "include_airlines" not in seen
    assert len(result["ranked"]) == 1
    row = result["ranked"][0]
    assert row["service_number"] == "6E 6012"
    assert row["departure"] == "08:25" and row["arrival_at"].startswith(f"{date}T09:30")
    assert row["price"] == 4675 and row["available_seats"] is None


def test_rail_preserves_provider_times_and_quotes_on_request(monkeypatch):
    date = today_ist() + timedelta(days=4)
    seen = []

    def fetch(url, params, provider, *, headers):
        seen.append((url, params))
        if url.endswith("/fare"):
            return {"success": True, "data": {"breakdown": {"totalFare": "1225.50"}}}
        if url.endswith("/seats"):
            return {"success": True, "data": {"calendar": [
                {"date": date.isoformat(), "status": "AVAILABLE 7", "availableSeats": 7},
            ]}}
        return {"success": True, "data": {"trains": [{
            "train": {"number": "12028", "name": "Shatabdi Express", "type": "Shatabdi"},
            "from": {"code": "SBC", "name": "Bengaluru", "departure": "21:00", "day": 1},
            "to": {"code": "MAS", "name": "Chennai", "arrival": "01:30", "day": 2},
            "duration": 270,
        }]}}

    monkeypatch.setenv("RAILRADAR_API_KEY", "local-test-key")
    monkeypatch.setattr(live_inventory, "get_json", fetch)
    rows = live_inventory.search_live_trains.invoke({
        "source": find_places("BLR")[0].label, "destination": find_places("MAA")[0].label,
        "travel_date": date.isoformat(),
    })
    assert rows[0]["arrival_at"].startswith(f"{date + timedelta(days=1)}T01:30")
    assert rows[0]["price"] is None and rows[0]["available_seats"] is None
    assert seen[0][0].endswith("/between/SBC/MAS") and seen[0][1]["live"] == "true"
    quote = live_inventory.train_quote(rows[0], "CC")
    assert quote == {"price": 1225.50, "status": "AVAILABLE 7", "seats": 7}


@pytest.mark.parametrize("mode, expected", [
    ("flight", "SERPAPI_API_KEY"), ("train", "RAILRADAR_API_KEY"), ("bus", "Live bus inventory is unavailable"),
])
def test_live_graph_never_falls_back_without_inventory(mode, expected):
    graph = build_graph(demo_extract, live=True)
    result = graph.invoke({"request": "BLR to MAA", "intent": {
        "source": "BLR", "destination": "MAA", "modes": [mode],
        "travel_date": today_ist().isoformat(),
    }}, {"configurable": {"thread_id": mode}})
    assert expected in result["inventory_errors"][0]
    assert not result["ranked"]
    assert "__interrupt__" not in result


def test_public_form_uses_live_mode_and_clears_places_on_switch():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    choices = location_choices("flight")
    for field, code in (("origin", "BLR"), ("destination", "MAA")):
        value = find_places(code)[0].label
        app.selectbox(key=field).select(next(label for label, target in choices.items() if target == value))
    app.date_input(key="departure").set_value(today_ist() + timedelta(days=7))
    next(button for button in app.button if button.label == "Find tickets").click().run()
    assert not app.exception
    assert any("SERPAPI_API_KEY" in item.value for item in app.info)
    assert not any("Sample Saver" in item.proto.body for item in app.get("html"))
    app.button_group(key="travel_mode").set_value("train").run()
    assert app.selectbox(key="origin").value is None
    assert app.selectbox(key="destination").value is None
    assert "result" not in app.session_state


def test_live_recommendation_rejects_unretrieved_or_over_budget_ids():
    from raahi.locations import find_places
    from raahi.models import Intent, validate_trip
    from raahi.agents.comparison_agent import compare_live

    trip = validate_trip(Intent(budget=5000), find_places("Delhi")[0], find_places("Mumbai")[0], ["flight"])
    rows = [
        {"option_id": "actual", "price": 4500, "duration_minutes": 140, "mode": "flight", "operator": "Carrier", "departure": "10:00"},
        {"option_id": "expensive", "price": 5500, "duration_minutes": 100, "mode": "flight", "operator": "Carrier", "departure": "11:00"},
    ]
    state = {"trip": trip.model_dump(mode="json"), "options": rows}
    for option_id in ("actual", "invented", "expensive"):
        seen = []
        def choose(candidates):
            seen.extend(candidates)
            return {"option_id": option_id}
        result = compare_live(state, choose)
        assert [row["option_id"] for row in seen] == ["actual"]
        assert result["recommendation"]["option_id"] == "actual"
        assert result["trace"][0]["status"] == ("Gemini selection validated" if option_id == "actual" else "Fallback")
