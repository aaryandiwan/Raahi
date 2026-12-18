from datetime import timedelta
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest
from langgraph.types import Command

from raahi.locations import find_places
from raahi.models import Intent, RecommendationChoice, today_ist
from raahi.providers import ProviderError, demo_extract, gemini_functions
from raahi.travel_tools import load_catalog, search_flights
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
    assert result["ranked"][0]["price"] == min(row["price"] for row in result["ranked"])
    _, _, result = run(request("Compare fastest options."))
    assert result["ranked"][0]["duration_minutes"] == min(row["duration_minutes"] for row in result["ranked"])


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
    assert len(options) == 48
    assert len({row.option_id for row in options}) == len(options)
    data = search_flights.invoke({"source": "NEW   DELHI", "destination": "bombay", "budget": 5000})
    assert data["matching"] == 2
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
    link = result["ticket_links"][0]
    assert link["mode"] == "train"
    assert f"{year}-12-25" in parse_qs(urlsplit(link["url"]).query)["q"][0]


def test_intercontinental_suggests_flight_and_reports_search_without_sample_inventory():
    graph, _, pending = run(f"I want to go to London from Patna on {DATE}")
    assert pending["transport_choices"] == ["flight"]
    result = graph.invoke(
        {"request": pending["request"], "intent": {**pending["intent"], "modes": ["flight"]}},
        {"configurable": {"thread_id": "selected-flight"}},
    )
    assert [row["agent"] for row in result["trace"]] == ["Supervisor", "Flight", "Comparison"]
    assert result["ranked"] == []
    assert "__interrupt__" not in result
    link = result["ticket_links"][0]
    query = parse_qs(urlsplit(link["url"]).query)["q"][0]
    assert urlsplit(link["url"]).path == "/travel/flights"
    assert all(value in query for value in ["Patna", "London", DATE])
    _, _, mismatched = run(f"Train to London from Patna on {DATE}")
    assert mismatched["transport_choices"] == ["flight"]
    assert not mismatched["ticket_links"]


def test_no_sample_fares_keeps_date_specific_ticket_search():
    _, _, result = run(request("Bus only.", destination="Bangalore"))
    assert result["ranked"] == []
    assert result["ticket_links"][0]["mode"] == "bus"
    assert "__interrupt__" not in result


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
