"""Compare retrieved options with an optional grounded LLM recommendation."""

from datetime import datetime, timezone

from agents.booking_agent import bookable_option
from core.models import RecommendationChoice, TravelOption, Trip
from core.providers import Choose, ProviderError
from core.state import State, event


def compare_live(state: State, choose: Choose | None = None) -> dict:
    trip = Trip.model_validate(state["trip"])
    rows = state.get("options", [])
    candidates = [row for row in rows if bookable_option(row)
                  and (trip.budget is None or row["price"] <= trip.budget)]
    status = "Completed"
    explanation = ""
    best = min(candidates, key=lambda row: (
        row["duration_minutes"] if trip.priority == "fastest" else row["price"],
        row["price"], row["option_id"],
    ), default={})
    if choose is not None and candidates:
        cheapest = min(candidates, key=lambda row: row["price"])
        fastest = min(candidates, key=lambda row: row["duration_minutes"])
        shortest = sorted(candidates, key=lambda row: row["duration_minutes"])
        lowest = sorted(candidates, key=lambda row: row["price"])
        shortlist = {row["option_id"]: row for row in lowest[:6] + shortest[:6]}
        best = fastest if trip.priority == "fastest" else cheapest
        try:
            choice = RecommendationChoice.model_validate(choose([
                {**{key: row[key] for key in ("option_id", "price", "duration_minutes", "mode", "operator")},
                 "priority": trip.priority, "budget_inr": trip.budget}
                for row in shortlist.values()
            ]))
            selected = shortlist[choice.option_id]
            if trip.priority == "cheapest" and selected["price"] != cheapest["price"]:
                raise ValueError("Fare is not lowest")
            if trip.priority == "fastest" and selected["duration_minutes"] != fastest["duration_minutes"]:
                raise ValueError("Duration is not shortest")
            best = selected
            status = "Gemini selection validated"
        except (KeyError, ProviderError, ValueError):
            status = "Fallback"
        explanation = (f"Among comparable priced results. Outbound recommendation: {best['operator']} at {best['departure']}. "
                       f"Quoted fare INR {best['price']:,.2f}, duration {best['duration_minutes']} minutes. "
                       f"Lowest eligible fare INR {cheapest['price']:,.2f}, "
                       f"shortest eligible journey {fastest['duration_minutes']} minutes.")
    if best and not explanation:
        explanation = (f"Deterministic comparison selected {best['operator']} from eligible retrieved prices "
                       f"using {trip.priority} priority. Fare INR {best['price']:,.2f}, "
                       f"duration {best['duration_minutes']} minutes.")
    if explanation and any(row["price"] is None for row in rows):
        explanation += " Some departures had no reported fare."
    detail = f"Compared {len(rows)} outbound results, with {len(candidates)} eligible priced options."
    if choose is not None and not candidates:
        detail += " No priced result met the recommendation criteria."

    return {
        "live": True, "checked_at": datetime.now(timezone.utc).isoformat(),
        "ranked": rows, "recommendation": best, "explanation": explanation,
        "recommendation_method": "Gemini shortlist selection" if status == "Gemini selection validated"
                                 else "Deterministic comparison" + (" - Gemini fallback" if status == "Fallback" else ""),
        "trace": [event("Comparison", status, detail)],
    }


def compare(state: State, choose: Choose | None) -> dict:
    trip = Trip.model_validate(state["trip"])
    all_options = [TravelOption.model_validate(row) for row in state.get("options", [])]
    options = [item for item in all_options if item.available_seats != 0]
    unavailable = sorted((item for item in all_options if item.available_seats == 0),
                         key=lambda item: (item.departure, item.option_id))
    if not options:
        message = ("The sample search returned no fares within your budget." if trip.budget is not None
                   else "There are no sample schedules for the selected route and modes.")
        if unavailable:
            message = "All matching sample services are sold out in the simulation."
        return {"ranked": [item.model_dump(mode="json") for item in unavailable],
                "trace": [event("Comparison", "No available options", message)]}

    cheapest = min(options, key=lambda item: (item.price, item.duration_minutes, item.option_id))
    fastest = min(options, key=lambda item: (item.duration_minutes, item.price, item.option_id))
    # Equal weight on relative cost and duration, normalized against the best observed values.
    ordered = sorted(options, key=lambda item: (
        item.price / cheapest.price + item.duration_minutes / fastest.duration_minutes,
        item.price, item.option_id,
    ))
    priority = "cheapest" if trip.modes == ["flight"] and trip.priority == "balanced" else trip.priority
    best = {"fastest": fastest, "cheapest": cheapest, "balanced": ordered[0]}[priority]
    method = {"fastest": "Shortest duration", "cheapest": "Lowest fare", "balanced": "Balanced score"}[priority]
    status = "Completed"
    if priority == "balanced" and choose is not None and cheapest != fastest:
        candidates = {item.option_id: item for item in (best, cheapest, fastest)}
        try:
            choice = RecommendationChoice.model_validate(choose([
                {"option_id": item.option_id, "price_inr": item.price, "duration_minutes": item.duration_minutes}
                for item in candidates.values()
            ]))
            if choice.option_id not in candidates:
                raise ValueError("Unknown option")
            best = candidates[choice.option_id]
            method = "Gemini shortlist selection"
        except (ProviderError, ValueError):
            status = "Fallback"
    duration = f"{best.duration_minutes // 60}h {best.duration_minutes % 60:02d}m"
    if best == cheapest and best == fastest:
        explanation = "It is both the cheapest and fastest option in these results."
    elif best == cheapest:
        explanation = f"It costs the least. The fastest option saves {best.duration_minutes - fastest.duration_minutes} minutes."
    elif best == fastest:
        explanation = f"It is the fastest and costs ₹{best.price - cheapest.price:,} more than the cheapest option."
    else:
        explanation = (
            f"It saves {cheapest.duration_minutes - best.duration_minutes} minutes compared with the cheapest option "
            f"and costs ₹{fastest.price - best.price:,} less than the fastest."
        )
    detail = f"Compared {len(options)} affordable options. {method}."
    if status == "Fallback":
        detail += " Gemini selection was unavailable or invalid."
    flight_options = [item for item in options if item.mode == "flight"]
    cheapest_flight = min(flight_options, key=lambda item: (item.price, item.departure, item.option_id), default=None)
    return {
        "ranked": [item.model_dump(mode="json")
                   for item in [best] + [item for item in ordered if item != best] + unavailable],
        "cheapest_flight": cheapest_flight.model_dump(mode="json") if cheapest_flight else {},
        "recommendation": {
            "option_id": best.option_id, "method": method,
            "explanation": f"{best.operator} · ₹{best.price:,} · {duration}. {explanation}",
        },
        "trace": [event("Comparison", status, detail)],
    }
