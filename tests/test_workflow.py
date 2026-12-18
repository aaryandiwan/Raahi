from datetime import timedelta
from unittest.mock import Mock

import pytest
from langgraph.types import Command

from raahi.flight_network import find_air_path
from raahi.journey_times import journey_times
from raahi.locations import area_places, find_places
from raahi.models import Intent, RecommendationChoice, today_ist
from raahi.providers import ProviderError, demo_extract, gemini_functions
from raahi.travel_tools import load_catalog, search_buses, search_flights, search_trains
from raahi.workflow import build_graph


DATE = (today_ist() + timedelta(days=7)).isoformat()


def request(suffix="", destination="Mumbai", budget=5000):
    return f"Travel from Delhi to {destination} on {DATE} with a budget of INR {budget}. {suffix}"


def run(text, *, extract=demo_extract, choose=None):
    graph = build_graph(extract, choose)
    config = {"configurable": {"thread_id": "test-trip"}}
    return graph, config, graph.invoke({"request": text}, config)


@pytest.mark.parametrize(("suffix", "agents"), [
    ("Flight only.", {"Flight"}),
    ("Train only.", {"Train"}),
    ("Bus only.", {"Bus"}),
    ("Compare all options.", {"Flight", "Train", "Bus"}),
])
def test_conditional_workers_and_aggregation(suffix, agents):
    _, _, result = run(request(suffix))
    assert result["__interrupt__"]
    assert {row["mode"].title() for row in result["ranked"]} == agents
    assert {item["agent"] for item in result["trace"]} == {"Supervisor", "Comparison"} | agents
    assert sum(item["agent"] == "Comparison" for item in result["trace"]) == 1
    assert result["ranked"][0]["option_id"] == result["recommendation"]["option_id"]


def test_mocked_model_grounded_choice_and_fallback():
    extract = Mock(return_value=Intent(
        source="new delhi", destination="bombay", travel_date=DATE, budget=5000, compare_all=True
    ))
    choose = Mock(return_value=RecommendationChoice(option_id="F11"))
    _, _, result = run("Find me a journey.", extract=extract, choose=choose)
    extract.assert_called_once_with("Find me a journey.")
    assert {row["option_id"] for row in choose.call_args.args[0]} <= {
        row["option_id"] for row in result["ranked"]
    }
    assert result["recommendation"]["method"] == "Gemini shortlist selection"
    assert result["ranked"][0]["option_id"] == "F11"
    choose.return_value = RecommendationChoice(option_id="fabricated")
    _, _, result = run("Find me a journey.", extract=extract, choose=choose)
    assert result["trace"][-1]["status"] == "Fallback"
    assert all(row["option_id"] != "fabricated" for row in result["ranked"])


def test_budget_priority_and_aliases():
    _, _, result = run(request("Compare cheapest options.", destination="Bombay", budget=1600))
    assert all(row["price"] <= 1600 for row in result["ranked"])
    assert result["ranked"][0]["price"] == min(row["price"] for row in result["ranked"] if row["available_seats"] != 0)
    _, _, result = run(request("Compare fastest options."))
    assert result["ranked"][0]["duration_minutes"] == min(row["duration_minutes"] for row in result["ranked"] if row["available_seats"] != 0)


@pytest.mark.parametrize(("query", "expected"), [
    ("  ", "Enter a travel request"),
    (request(destination="Delhi"), "must be different"),
    (request().replace(DATE, "2099-02-30"), "valid travel date"),
    (request().replace(DATE, "2000-01-01"), "valid travel date"),
    (request(budget=-4), "Enter a budget"),
])
def test_validation_and_empty_results(query, expected):
    _, _, result = run(query)
    assert expected in result["error"]
    assert "__interrupt__" not in result
    assert "booking" not in result


@pytest.mark.parametrize("decision", [
    {"approved": False, "option_id": "F11"},
    {"approved": "true", "option_id": "F11"},
    {"approved": True, "option_id": "fake"},
    {"approved": True, "option_id": ["F11"]},
])
def test_booking_rejects_missing_approval_and_invalid_selection(decision):
    graph, config, paused = run(request("Compare options."))
    assert "booking" not in paused
    result = graph.invoke(Command(resume=decision), config)
    assert "booking" not in result
    assert not graph.get_state(config).next


def test_approval_generates_one_simulated_booking():
    graph, config, paused = run(request("Compare options."))
    selected = paused["ranked"][0]["option_id"]
    result = graph.invoke(Command(resume={"approved": True, "option_id": selected}), config)
    assert result["booking"]["reference"].startswith("RAAHI-")
    assert result["booking"]["option"]["option_id"] == selected
    assert result["booking"]["travel_date"] == DATE
    assert not graph.get_state(config).next
    assert sum(row["agent"] == "Booking" for row in result["trace"]) == 1


@pytest.mark.parametrize(("extract", "message"), [
    (Mock(side_effect=ProviderError("Gemini quota or rate limit reached.")), "rate limit"),
    (Mock(return_value={"budget": "nonsense"}), "invalid travel requirements"),
])
def test_provider_failure_does_not_dispatch_workers(extract, message):
    _, _, result = run(request(), extract=extract)
    assert message in result["error"]
    assert [item["agent"] for item in result["trace"]] == ["Supervisor"]


@pytest.mark.parametrize(("error", "message"), [
    ("API_KEY_INVALID secret-value", "rejected the key"),
    ("429 secret-value", "rate limit"),
    ("404 secret-value", "model is unavailable"),
    ("Connection timeout secret-value", "could not be reached"),
    ("Invalid output secret-value", "valid structured response"),
])
def test_gemini_adapter_sanitizes_errors(monkeypatch, error, message):
    model = Mock()
    model.with_structured_output.return_value.invoke.side_effect = RuntimeError(error)
    factory = Mock(return_value=model)
    monkeypatch.setattr("raahi.providers.ChatGoogleGenerativeAI", factory)
    extract, _ = gemini_functions("test-key")
    with pytest.raises(ProviderError) as exc:
        extract("sample request")
    assert message in str(exc.value)
    assert "secret-value" not in str(exc.value)
    assert factory.call_args.kwargs["vertexai"] is False


def test_catalog_ids_and_dedicated_tool():
    options = [row for mode in ("flight", "train", "bus") for row in load_catalog(mode)]
    assert len(options) >= 100
    assert len({row.option_id for row in options}) == len(options)
    data = search_flights.invoke({"source": "NEW   DELHI", "destination": "bombay", "budget": 5000})
    assert data["matching"] == 13
    assert [row["option_id"] for row in data["options"]] == ["F11"]


def test_short_route_and_later_date_for_booking():
    graph, config, result = run("Train from Patna to Delhi")
    assert result["trip"]["budget"] is None
    assert result["trip"]["travel_date"] is None
    result = graph.invoke(
        Command(resume={"approved": True, "option_id": "T71", "travel_date": DATE}), config
    )
    assert result["booking"]["travel_date"] == DATE


def test_reverse_word_order_and_common_month_typo():
    year = today_ist().year + 1
    _, _, result = run(f"I want to book a train ticket to Delhi from Patna on 25th decemeber {year} and my budget is 3000 rupees")
    trip = result["trip"]
    assert (trip["source"], trip["destination"], trip["travel_date"], trip["budget"]) == (
        "Patna", "Delhi", f"{year}-12-25", 3000
    )
    assert all(row["price"] <= 3000 for row in result["ranked"])


def test_destination_only_keeps_other_requirements_for_clarification():
    graph, _, result = run("Cheap train to Delhi tomorrow under 3k")
    assert result["city_questions"] == {"source": []}
    clarified = {**result["intent"], "source": "Patna"}
    result = graph.invoke(
        {"request": result["request"], "intent": clarified},
        {"configurable": {"thread_id": "clarified-trip"}},
    )
    assert result["trip"]["budget"] == 3000
    assert result["trip"]["modes"] == ["train"]
    assert result["ranked"][0]["mode"] == "train"

@pytest.mark.parametrize("query", [
    "I want to go to Bangalore from Patna on December 25th {year}",
    "Patna se Bangalore jaana hai 25 December {year} ko",
])
def test_unspecified_transport_waits_then_dispatches_only_the_selected_worker(query):
    year = today_ist().year + 1
    graph, _, pending = run(query.format(year=year))
    assert pending["transport_choices"] == ["flight", "train", "bus"]
    assert pending["intent"]["travel_date"] == f"{year}-12-25"
    assert [row["agent"] for row in pending["trace"]] == ["Supervisor"]
    assert not pending["options"]
    result = graph.invoke(
        {"request": pending["request"], "intent": {**pending["intent"], "modes": ["train"]}},
        {"configurable": {"thread_id": "selected-train"}},
    )
    assert [row["agent"] for row in result["trace"]] == ["Supervisor", "Train", "Comparison"]
    assert result["ranked"]


def test_intercontinental_flight_returns_dated_simulated_inventory():
    graph, _, pending = run(f"I want to go to London from Patna on {DATE}")
    assert pending["transport_choices"] == ["flight"]
    result = graph.invoke(
        {"request": pending["request"], "intent": {**pending["intent"], "modes": ["flight"]}},
        {"configurable": {"thread_id": "selected-flight"}},
    )
    assert [row["agent"] for row in result["trace"]] == ["Supervisor", "Flight", "Comparison"]
    assert result["ranked"] and result["__interrupt__"]
    for row in result["ranked"]:
        assert row["source"] == "Patna"
        assert row["destination"] == "London"
        assert row["service_date"] == DATE
        assert row["available_seats"] is not None
    available = [row for row in result["ranked"] if row["available_seats"] > 0]
    assert result["cheapest_flight"]["price"] == min(row["price"] for row in available)
    _, _, mismatched = run(f"Train to London from Patna on {DATE}")
    assert not mismatched["ranked"]
    assert [item["agent"] for item in mismatched["trace"]] == ["Supervisor", "Train", "Comparison"]


def test_no_sample_fares_does_not_offer_a_booking():
    _, _, result = run(request("Bus only.", destination="London"))
    assert result["ranked"] == []
    assert "__interrupt__" not in result


def test_patna_to_italy_prompts_for_city_and_flight_date():
    graph, _, result = run("Suggest me flight tickets from Patna to Italy")
    assert any(city.startswith("Rome,") for city in result["city_questions"]["destination"])
    intent = {**result["intent"], "destination": "Rome, Lazio, Italy"}
    pending = graph.invoke(
        {"request": result["request"], "intent": intent},
        {"configurable": {"thread_id": "city-confirmed"}},
    )
    assert pending["needs_date"]
    assert [row["agent"] for row in pending["trace"]] == ["Supervisor"]
    assert not pending["options"]
    _, _, ready = run(f"Flight from Patna to Rome on {DATE}")
    assert ready["cheapest_flight"]["available_seats"] > 0


def test_flight_schedule_changes_by_weekday_and_stays_stable_on_repeat():
    monday = today_ist() + timedelta(days=(7 - today_ist().weekday()) % 7)
    tuesday = monday + timedelta(days=1)
    args = {"source": "Patna", "destination": "Rome"}
    first = search_flights.invoke({**args, "travel_date": monday.isoformat()})
    repeat = search_flights.invoke({**args, "travel_date": monday.isoformat()})
    next_day = search_flights.invoke({**args, "travel_date": tuesday.isoformat()})
    assert first == repeat
    assert {row["option_id"] for row in first["options"]} == {"G1", "G2", "G3"}
    assert {row["option_id"] for row in next_day["options"]} == {"G1", "G2", "G4"}
    assert all(row["service_date"] == tuesday.isoformat() for row in next_day["options"])


def test_sold_out_flight_is_visible_but_not_recommended_or_bookable(monkeypatch):
    def sample_seats(route, service_id, day, minimum):
        return 0 if service_id == "G1" else 4

    monkeypatch.setattr("raahi.sample_flights.seats_for", sample_seats)
    graph, config, result = run(f"Flight from Patna to Rome on {DATE}")
    assert result["cheapest_flight"]["option_id"] != "G1"
    assert next(row for row in result["ranked"] if row["option_id"] == "G1")["available_seats"] == 0
    assert "G1" not in result["__interrupt__"][0].value["option_ids"]
    resumed = graph.invoke(Command(resume={"approved": True, "option_id": "G1"}), config)
    assert "booking" not in resumed


def test_place_coverage_and_state_disambiguation():
    assert {find_places(name)[0].continent for name in
            ("Patna", "London", "Austin, Texas", "Cape Town", "Buenos Aires", "Melbourne")} == {
                "AS", "EU", "NA", "AF", "SA", "OC"
            }
    assert find_places("Springfield, Illinois")[0].region == "Illinois"
    _, _, result = run("Flight from London to Springfield")
    assert "destination" in result["city_questions"]
    assert len(result["city_questions"]["destination"]) > 1


def test_exact_ticket_phrasing_in_screenshot():
    year = today_ist().year + 1
    _, _, result = run(f"train ticket patna to bangalore on december 25th {year}")
    assert result["trip"]["travel_date"] == f"{year}-12-25"
    assert result["ranked"][0]["mode"] == "train"

@pytest.mark.parametrize(("name", "expected"), [
    ("DEL", "Delhi"), ("D-E-L", "Delhi"), ("blr", "Bengaluru"),
    ("BOM", "Mumbai"), ("PAT", "Patna"), ("LHR", "London"),
    ("JFK", "New York City"), ("DXB", "Dubai"), ("CDG", "Paris"),
    ("Bengaluru, KA, IND", "Bengaluru"), ("Mumbai, MH", "Mumbai"),
    ("Patna, BR", "Patna"), ("Austin TX USA", "Austin"), ("London, GBR", "London"),
])
def test_place_codes_and_qualified_aliases(name, expected):
    places = find_places(name)
    assert len(places) == 1
    assert places[0].name == expected


def test_state_and_country_codes_offer_a_choice_of_cities():
    assert any(city.name == "Bengaluru" for city in area_places("KA"))
    assert any(city.name == "Patna" for city in area_places("IN-BR"))
    assert any(city.name == "Rome" for city in area_places("ITA"))
    assert all(city.region == "Texas" for city in area_places("TX, USA"))
    assert area_places("TX, USA")


def test_requested_domestic_corridor_covers_multiple_named_carriers():
    data = search_flights.invoke({"source": "DEL", "destination": "BLR", "travel_date": "2026-12-23"})
    flights = data["options"]
    assert len(flights) == 16
    assert len({row["departure"] for row in flights}) == 16
    counts = {airline: sum(row["operator"] == airline for row in flights) for airline in
              ("IndiGo", "Air India", "Akasa Air", "Air India Express", "Emirates")}
    assert counts == {"IndiGo": 5, "Air India": 5, "Akasa Air": 3, "Air India Express": 3, "Emirates": 0}
    assert all(row["service_date"] == "2026-12-23" for row in flights)


@pytest.mark.parametrize(("source", "destination", "minimum"), [
    ("PAT", "DEL", 8), ("BOM", "DEL", 12), ("BOM", "PAT", 6),
])
def test_domestic_corridors_have_multiple_sample_departures(source, destination, minimum):
    data = search_flights.invoke({"source": source, "destination": destination, "travel_date": "2026-12-23"})
    assert len(data["options"]) >= minimum
    assert {"IndiGo", "Air India"} <= {row["operator"] for row in data["options"]}


def test_emirates_used_on_dubai_service_and_dubai_connection():
    direct = search_flights.invoke({"source": "DXB", "destination": "BLR", "travel_date": "2026-12-23"})
    assert direct["options"]
    assert {row["operator"] for row in direct["options"]} == {"Emirates"}
    london = search_flights.invoke({"source": "BLR", "destination": "LHR", "travel_date": "2026-12-23"})
    assert any(row["operator"] == "Emirates" and row["itinerary"] == "Via Dubai" for row in london["options"])

@pytest.mark.parametrize(("source", "destination", "operator"), [
    ("SIN", "BLR", "Singapore Airlines"),
    ("DEL", "FRA", "Lufthansa"),
    ("LHR", "DEL", "British Airways"),
    ("IST", "BOM", "Turkish Airlines"),
    ("DEL", "SYD", "Air India"),
    ("BOM", "PAT", "SpiceJet"),
    ("BLR", "NDC", "Star Air"),
])
def test_broader_airline_samples(source, destination, operator):
    result = search_flights.invoke({"source": source, "destination": destination, "travel_date": DATE})
    assert operator in {row["operator"] for row in result["options"]}


def test_snapshot_uses_direct_and_connecting_airport_paths():
    direct = find_air_path(find_places("DEL")[0], find_places("BLR")[0])
    assert direct.airports == ("DEL", "BLR")
    connecting = find_air_path(find_places("PAT")[0], find_places("LHR")[0])
    assert connecting.airports[0] == "PAT" and connecting.airports[-1] in {"LHR", "LGW"}
    assert len(connecting.airports) > 2


@pytest.mark.parametrize(("origin", "destination", "operator"), [
    ("Patna", "Delhi", "Northern Express"),
    ("Paris, France", "Brussels", "Eurostar"),
    ("New York", "Washington, DC", "Amtrak"),
    ("Nairobi", "Mombasa", "Madaraka Express"),
    ("Sydney", "Melbourne", "NSW TrainLink"),
    ("Buenos Aires", "Mar del Plata", "Trenes Argentinos"),
    ("Tokyo", "Osaka", "Tokaido Shinkansen"),
])
def test_dated_rail_corridors_across_regions(origin, destination, operator):
    result = search_trains.invoke({"source": origin, "destination": destination, "travel_date": DATE})
    assert operator in {row["operator"] for row in result["options"]}
    assert all(row["service_date"] == DATE and row["available_seats"] is not None for row in result["options"])


def test_bus_dated_domestic_and_cross_border():
    for origin, destination in [("PAT", "DEL"), ("Paris, France", "Brussels")]:
        result = search_buses.invoke({"source": origin, "destination": destination, "travel_date": DATE})
        assert len(result["options"]) >= 2
        assert all(row["service_date"] == DATE and row["mode"] == "bus" for row in result["options"])
    impossible = search_buses.invoke({"source": "PAT", "destination": "LHR", "travel_date": DATE})
    assert not impossible["options"]

def test_arrival_uses_local_timezones_and_next_day():
    trip = {"source_label": find_places("DEL")[0].label, "destination_label": find_places("LHR")[0].label}
    departure, arrival = journey_times(
        {"service_date": "2026-12-23", "departure": "23:00", "duration_minutes": 570}, trip
    )
    assert departure.isoformat() == "2026-12-23T23:00:00+05:30"
    assert arrival.isoformat() == "2026-12-24T03:00:00+00:00"


def test_round_trip_search_reverses_cities_and_rejects_invalid_date():
    outbound = (today_ist() + timedelta(days=7)).isoformat()
    inbound = (today_ist() + timedelta(days=9)).isoformat()
    graph = build_graph(demo_extract)
    config = {"configurable": {"thread_id": "round-trip"}}
    base = {"source": "DEL", "destination": "BLR", "travel_date": outbound, "modes": ["flight"]}
    invalid = graph.invoke({"request": "Delhi to Bangalore", "intent": {
        **base, "return_date": today_ist().isoformat(),
    }}, config)
    assert "return date on or after" in invalid["error"]
    result = graph.invoke({"request": "Delhi to Bangalore", "intent": {
        **base, "return_date": inbound, "cabin": "Premium economy",
    }}, {"configurable": {"thread_id": "another-trip"}})
    assert {row["service_date"] for row in result["ranked"]} == {outbound}
    assert {row["source"] for row in result["return_options"]} == {"Bengaluru"}
    assert {row["service_date"] for row in result["return_options"]} == {inbound}
    assert all(row["category"] == "Premium economy" for row in result["return_options"])
    assert result["__interrupt__"]


def test_flight_cabin_prices_differ():
    args = {"source": "DEL", "destination": "BLR", "travel_date": DATE}
    economy = search_flights.invoke(args)["options"]
    business = search_flights.invoke({**args, "cabin": "Business"})["options"]
    assert len(economy) == len(business)
    assert all(premium["price"] > base["price"] for base, premium in zip(economy, business))
